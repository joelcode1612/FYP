import 'dart:async';
import 'dart:convert';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart'
    show M2Draft, AppFailure, NetworkFailure, ResponseFormatFailure;

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/m2_presentation_groups.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_sample_guidance.dart';
// The four stage panels this file used to import (the BDJ objective proposals,
// the research candidate panel, the Stage 4 question review and the Stage 5
// questionnaire preview) were mounted only by the standalone branches removed
// above. The files themselves are untouched: ``research_workflow_panel.dart``
// keeps its own tests, and the other three are still mounted by the stage pages.
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart'
    show ActionButton;

/// PROJECT1 M2 research workflow surface.
///
/// Every value shown here comes from the authenticated FastAPI M2 router
/// (`/api/v1/m2/...`). Nothing is seeded from fixtures, and no step invents a
/// result when a call fails:
///
/// * questions and saved answers come from `GET /m2/assessments/{id}`
/// * answers are written by `PUT /m2/assessments/{id}/answers/{item_key}`
/// * confirmation is `POST /m2/assessments/{id}/review` then `.../confirm`
/// * subsequent research stages use the governed panels for objective proposals,
///   question review and questionnaire preview. Declaration confirmation does
///   not run BDJ or authorize question generation.
///
/// Activity History is a separate read-only surface and is linked, not
/// duplicated here.
class M2WorkflowPanel extends StatefulComponent {
  /// Optional deep link to one saved M2 assessment.
  final String assessmentId;

  /// DEF-11: when true the panel refuses to adopt any M2 assessment that was not
  /// named explicitly.
  ///
  /// Embedded in an assessment-specific workspace the "most recent assessment"
  /// fallback is wrong: it silently shows one assessment's answers under another
  /// assessment's heading.
  ///
  /// With this flag set and no [assessmentId], the panel renders an unbound
  /// notice and no editor, so an unlinked assessment cannot save M2 answers.
  final bool requireExplicitId;

  /// True when the panel is one section of the Assessment workspace.
  ///
  /// The standalone `/entrepreneur/m2-workflow` route was retired: the
  /// Assessment workspace is the only production surface, and it always mounts
  /// this panel embedded. The non-embedded branches below are therefore
  /// unreachable from the application; they are retained only until the owner
  /// decides whether their governed Stage 2/4/5 surfaces have a workspace
  /// equivalent. Nothing was deleted, and their services, records and
  /// permissions are untouched.
  final bool embedded;
  final String? marketplaceAssessmentId;
  final void Function()? onDeclarationChanged;

  /// Called only after the whole Stage 2 sequence succeeds: answers saved,
  /// confirmation current, BCB verified and the host's readiness guard passed.
  ///
  /// The panel never navigates itself and never calls this on a write receipt
  /// alone. The host owns navigation and re-checks readiness before opening
  /// Stage 3, so a failed confirmation or a held BCB leaves the owner here.
  final void Function()? onSubmittedToStage3;

  /// Reports the loaded instrument so the host can retire its older
  /// workspace-level Continue control on Restored V3. The panel remains the
  /// only Stage 2 submission surface for that instrument.
  final void Function(bool restoredV3)? onInstrumentResolved;

  /// Called when answers were stored but the declaration was **not** confirmed.
  ///
  /// A tick is a write, not a confirmation. Stage 2 completes on the
  /// confirmation alone, so the assessment record and the readiness envelope
  /// are unchanged by a saved answer -- firing [onDeclarationChanged] for one
  /// made a single radio tick re-read the whole assessment and remount the
  /// page around the form, which is what the owner saw as a page reload.
  final void Function()? onAnswerSaved;
  final void Function()? onDeclarationEditing;

  const M2WorkflowPanel({
    super.key,
    this.assessmentId = '',
    this.requireExplicitId = false,
    this.embedded = false,
    this.marketplaceAssessmentId,
    this.onDeclarationChanged,
    this.onSubmittedToStage3,
    this.onInstrumentResolved,
    this.onAnswerSaved,
    this.onDeclarationEditing,
  });

  @override
  State<M2WorkflowPanel> createState() => _M2WorkflowState();
}

class _M2WorkflowState extends State<M2WorkflowPanel> {
  bool busy = true;
  String? error;
  String notice = '';

  /// Announces a persisted change to the assessment this panel belongs to.
  ///
  /// This panel publishes and never subscribes, on purpose. It owns the owner's
  /// in-progress draft (`_editorState`, `_draft`), and reloading on an unrelated
  /// change — a question decision recorded elsewhere, an execution finishing —
  /// would discard answers the owner has typed but not yet saved. A declaration
  /// confirmation is announced so every *other* surface (the workspace count,
  /// the stage rail, Stage 3's readiness) re-reads immediately.
  void _announce(String reason) {
    final id = component.marketplaceAssessmentId;
    if (id == null || id.isEmpty) return;
    AssessmentChangeBus.instance.notify(id, reason: reason);
  }

  M2Draft? _draft;

  /// DEF-11: true when the panel is embedded and was given no verified M2 id.
  /// While set, no editor is rendered and therefore no answer can be saved.
  bool _unbound = false;

  // Per-item editor state: every item keeps its own state / codes / text so
  // switching between questions never loses an unsaved edit.
  final Map<String, String> _editorState = {};
  final Map<String, List<String>> _editorCodes = {};
  final Map<String, String> _editorText = {};

  /// COMPOSITE answers carry one value per declared field, so neither the
  /// single-code nor the single-text map can hold them. Values are stored in the
  /// shape the backend `value_schema` declares: String for ENUM/TEXT/AMOUNT_MYR,
  /// List&lt;String&gt; for MULTI, List&lt;Map&gt; for LIST. The schema, not this
  /// file, decides what exists — there is no second copy of the questionnaire.
  final Map<String, Map<String, dynamic>> _editorComposite = {};

  /// Questions the entrepreneur has actually touched in this session.
  ///
  /// Seeding an editor is not an edit. Without this, every unanswered question
  /// starts life as state ANSWERED while its stored state is empty, so a freshly
  /// opened assessment reported eleven dirty items and Save wrote eleven
  /// revisions of nothing.
  final Set<String> _touched = {};

  /// Autosave is enabled only for the assessment-embedded questionnaire.
  /// A generation token debounces rapid selections and text edits; requests are
  /// serialized by _saveAllDirty to preserve the M2 optimistic-revision contract.
  int _autoSaveTicket = 0;
  bool _autoSaveInFlight = false;
  bool _autoSaveQueued = false;
  bool _pauseReady = false;

  /// Which instrument item the question card shows. The instrument decides how
  /// many there are; this index is only the position on screen.
  int _guidedIndex = 0;
  bool _guidedReviewing = false;
  bool _switchReloadRequired = false;

  Map<String, dynamic>? _confirmation;

  /// The newest confirmation row, even when it is no longer current.
  ///
  /// `_confirmation` is only ever set for the revision currently saved. This
  /// field exists so the single Stage 2 action can tell "never confirmed" from
  /// "confirmed an earlier revision / confirmed then edited", which are the two
  /// states that must offer *re*confirmation rather than confirmation.
  Map<String, dynamic>? _latestConfirmation;


  int _request = 0;

  @override
  void initState() {
    super.initState();
    Future.microtask(_bootstrap);
  }

  // --- loading -------------------------------------------------------------

  Future<void> _bootstrap() async {
    final request = ++_request;
    setState(() { busy = true; error = null; notice = ''; });
    try {
      final marketplaceId = component.marketplaceAssessmentId;
      if (marketplaceId == null || marketplaceId.isEmpty ||
          component.assessmentId.isEmpty) {
        if (mounted && request == _request) setState(() => _unbound = true);
        return;
      }
      // Resolve the current owner-scoped link, not the newest assessment or
      // a potentially stale workspace cache after an explicit version switch.
      final link = await AppLocator.m2.linkForMarketplace(marketplaceId);
      if (!mounted || request != _request) return;
      final id = link?['m2_assessment_id'] as String? ?? '';
      if (id.isEmpty) {
        setState(() => _unbound = true);
        return;
      }
      await _openInternal(id, request);
    } catch (_) {
      if (mounted && request == _request) {
        setState(() => error = 'The linked business declaration could not be loaded.');
      }
    } finally {
      if (mounted && request == _request) setState(() => busy = false);
    }
  }

  Future<void> _switchToRestoredV3() async {
    final draft = _draft;
    if (!_isLegacyM2 || draft == null ||
        component.marketplaceAssessmentId == null ||
        busy ||
        _dirtyCount() > 0)
      return;
    setState(() => busy = true);
    try {
      final response = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/${draft.id}/restored-v3-switch',
        method: 'POST',
        body: {
          'marketplace_assessment_id': component.marketplaceAssessmentId,
          'expected_revision': draft.revision,
        },
      );
      final body = response['body'];
      if (response['ok'] != true ||
          body is! Map ||
          body['m2_assessment_id'] is! String) {
        throw StateError(
          'The versioned switch was not confirmed. Your existing questionnaire remains available.',
        );
      }
      if (!mounted) return;
      // The server has committed a new binding. Do not edit it under a host
      // that may still hold the old binding. A page reload resolves it again.
      ++_request;
      setState(() {
        _draft = null;
        _confirmation = null;
        _latestConfirmation = null;
        _switchReloadRequired = true;
        notice = 'Restored V3 was created. Reload this assessment to continue.';
      });
      component.onDeclarationChanged?.call();
      _announce('RESTORED_V3_VERSIONED_SWITCH');
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _openInternal(String id, int request) async {
    final draft = await AppLocator.m2.read(id);
    if (!mounted || request != _request) return;
    setState(() {
      _draft = draft;
      _confirmation = null;
      _latestConfirmation = null;
      _guidedIndex = 0;
      _guidedReviewing = false;
      _seedEditors(draft);
    });
    component.onInstrumentResolved?.call(_isRestoredV3);
    // Historical declarations are not active editors.
    if (!_isRestoredV3) return;
    try {
      // One read answers both questions: `latestConfirmation` keeps a stale row
      // that `currentConfirmation` would discard, so the action can offer
      // "Reconfirm" instead of "Confirm" after an answer moved the revision.
      final latest = await AppLocator.m2.latestConfirmation(draft.id);
      if (!mounted || request != _request) return;
      if (latest != null) {
        _latestConfirmation = latest;
        if (latest['is_current'] != false &&
            latest['assessment_revision'] == draft.revision) {
          _confirmation = latest;
          _guidedReviewing = true;
        }
      }
    } catch (_) {
      // No confirmation exists yet for this revision; the confirm button
      // remains the legitimate path. Nothing is fabricated.
    }
    if (mounted) setState(() {});
  }

  // --- active editor -------------------------------------------------------

  List<Map<String, dynamic>> get _items {
    final draft = _draft;
    if (draft == null) return const [];
    return [
      for (final raw in draft.items)
        if ((raw['answer_kind'] as String? ?? '') != 'ACTION' &&
            (!_isRestoredV3 || raw['applicable'] == true))
          raw,
    ];
  }

  /// UI-03: the server resolves conditional items (M2V1-05/10/11) and returns
  /// `effective_options` + `option_labels` + `applicable` at item level. The
  /// static `option_values.options` is EMPTY for those items, so reading it
  /// offered nothing (or a stale set) and the PUT was refused with 422
  /// "Answer must match one registered option value." The resolved view is
  /// authoritative; the static list is only a fallback for older payloads.
  List<Map<String, dynamic>> _options(Map<String, dynamic> item) {
    // DD-063: a GEO item is answered from the approved GEO_V1 catalogue, which
    // the server attaches as `effective_geography` when the stored definition
    // declares AUTHORITY_UNVERIFIED. The catalogue's own `area_ref` is the
    // option code and its jurisdiction name is the label; no area is invented.
    // When no catalogue is served the single "not decided" choice remains the
    // only authorized answer, because the backend would refuse anything else.
    if ((item['answer_kind'] as String? ?? '') == 'GEO') {
      final areas = _geography(item)?['areas'];
      final options = <Map<String, dynamic>>[
        for (final area in areas is List ? areas : const [])
          if (area is Map && area['area_ref'] is String)
            {
              'code': area['area_ref'] as String,
              'label': area['jurisdiction'] is String
                  ? area['jurisdiction'] as String
                  : area['area_ref'] as String,
            },
      ];
      if (options.isNotEmpty) {
        return [
          ...options,
          {'code': 'UNDECIDED', 'label': 'Not decided yet'},
        ];
      }
      return const [
        {'code': 'UNDECIDED', 'label': 'Not decided yet'},
      ];
    }
    final labels = item['option_labels'];
    final effective = item['effective_options'];
    if (effective is List) {
      return [
        for (final code in effective)
          if (code is String)
            {
              'code': code,
              'label': labels is Map && labels[code] is String
                  ? labels[code] as String
                  : code,
            },
      ];
    }
    final values = item['option_values'];
    if (values is! Map) return const [];
    final options = values['options'];
    if (options is! List) return const [];
    return [
      for (final raw in options)
        if (raw is Map && raw['code'] is String) raw.cast<String, dynamic>(),
    ];
  }

  /// Server authority on whether a conditional item currently accepts an answer.
  bool _applicable(Map<String, dynamic> item) => item['applicable'] != false;

  Map<String, dynamic> _rules(Map<String, dynamic> item) {
    final values = item['option_values'];
    if (values is Map && values['rules'] is Map) {
      return (values['rules'] as Map).cast<String, dynamic>();
    }
    return const {};
  }

  /// The verified geography catalogue for a GEO item, or null when none applies.
  ///
  /// DD-063: the server serves the approved GEO_V1 catalogue as
  /// `effective_geography` when the stored definition declares
  /// AUTHORITY_UNVERIFIED. A stored verified block is used when the server sends
  /// no overlay, so an instrument that ships its own catalogue keeps working.
  Map<String, dynamic>? _geography(Map<String, dynamic> item) {
    final served = item['effective_geography'];
    if (served is Map && served['status'] == 'VERIFIED') {
      return served.cast<String, dynamic>();
    }
    final stored = _rules(item)['geography'];
    if (stored is Map && stored['status'] == 'VERIFIED') {
      return stored.cast<String, dynamic>();
    }
    return null;
  }

  /// The question this one depends on, per the instrument's own rule.
  String? _parentKey(Map<String, dynamic> item) {
    final rules = _rules(item);
    final parent = rules['source_item'] ?? rules['requires_priority'];
    return parent is String ? parent : null;
  }

  /// Why a card looks the way it does.
  ///
  /// `applicable` alone is not enough: it is false both when the parent has not
  /// been answered yet and when the parent's answer genuinely excludes this
  /// question. Those are different situations for the entrepreneur, and an empty
  /// `effective_options` cannot tell them apart either — a conditional item with
  /// no eligible children is not the same as one waiting on its parent.
  // --- COMPOSITE items ------------------------------------------------------
  //
  // The instrument's `option_values.value_schema` is the single source of truth
  // for which fields exist, what type each holds, and which are conditionally
  // required. Nothing here restates a question or an option code.

  /// The declared field contract, or null when the item is not a usable composite.
  Map<String, dynamic>? _compositeSchema(Map<String, dynamic> item) {
    if ((item['answer_kind'] as String? ?? '') != 'COMPOSITE') return null;
    final options = item['option_values'];
    if (options is! Map) return null;
    final schema = options['value_schema'];
    if (schema is! Map) return null;
    final fields = schema['fields'];
    if (fields is! List || fields.isEmpty) return null;
    return {
      'fields': fields,
      'conditional_required': schema['conditional_required'],
    };
  }

  List<Map<String, dynamic>> _compositeFields(Map<String, dynamic> item) {
    final schema = _compositeSchema(item);
    if (schema == null) return const <Map<String, dynamic>>[];
    return [
      for (final field in schema['fields'] as List)
        if (field is Map) Map<String, dynamic>.from(field),
    ];
  }

  Map<String, dynamic>? _compositeRule(Map<String, dynamic> item, String name) {
    final rules = _compositeSchema(item)?['conditional_required'];
    if (rules is! List) return null;
    for (final rule in rules) {
      if (rule is Map && rule['field'] == name && rule['when'] is Map) {
        return Map<String, dynamic>.from(rule);
      }
    }
    return null;
  }

  /// Does a `when` clause hold for the values currently entered?
  bool _compositeConditionMet(
    Map<String, dynamic> when,
    Map<String, dynamic> values,
  ) {
    final actual = values['${when['field']}'];
    if (when.containsKey('equals')) return '$actual' == '${when['equals']}';
    if (when.containsKey('in')) {
      final allowed = when['in'];
      return allowed is List && allowed.map((e) => '$e').contains('$actual');
    }
    if (when.containsKey('non_empty')) {
      final filled = actual is List
          ? actual.isNotEmpty
          : actual is String && actual.trim().isNotEmpty;
      return filled;
    }
    if (when.containsKey('contains')) {
      final target = '${when['contains']}';
      return actual is List && actual.map((e) => '$e').contains(target);
    }
    return false;
  }

  /// Required either unconditionally, or because a conditional rule fires.
  /// A conditional rule must never make its field universally mandatory.
  bool _compositeFieldRequired(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Map<String, dynamic> values,
  ) {
    if (field['required'] == true) return true;
    final rule = _compositeRule(item, '${field['name']}');
    if (rule == null) return false;
    return _compositeConditionMet(
      Map<String, dynamic>.from(rule['when'] as Map),
      values,
    );
  }

  /// A conditionally-gated field is shown once its rule fires, or when it
  /// already holds a saved value — a stored answer is never hidden from view.
  /// The field's label as the form shows it.
  ///
  /// A declared `label` always wins. Otherwise the field name is humanised, with
  /// the one case the name alone would misread: `amount_myr` is money, and
  /// "Amount myr" tells the reader nothing about the unit.
  String _compositeFieldLabel(Map<String, dynamic> field) {
    final declared = field['label'];
    if (declared is String && declared.trim().isNotEmpty) return declared;
    if ('${field['type']}' == 'AMOUNT_MYR') return 'Amount (RM)';
    return _humanise('${field['name']}');
  }

  bool _compositeFilled(String type, Object? value) {
    if (type == 'MULTI' || type == 'LIST')
      return value is List && value.isNotEmpty;
    return value is String && value.trim().isNotEmpty;
  }

  /// The exact reason this composite cannot be saved yet, or null when valid.
  String? _compositeError(
    Map<String, dynamic> item,
    Map<String, dynamic> values,
  ) {
    for (final field in _compositeFields(item)) {
      final name = '${field['name']}';
      final type = '${field['type']}';
      // The message must name the field the way the form does, or the reader
      // has to translate an internal key back into a label they can see.
      final fieldLabel = _compositeFieldLabel(field);
      final value = values[name];
      if (!_compositeFilled(type, value)) {
        if (_compositeFieldRequired(item, field, values))
          return '$fieldLabel is required.';
        continue;
      }
      if (type == 'AMOUNT_MYR') {
        // Exact decimal text, never a double: the amount is money, and binary
        // floating point cannot represent 0.10 or 12.50 exactly.
        if (!RegExp(r'^\d{1,9}(\.\d{1,2})?$').hasMatch('$value'.trim())) {
          return '$fieldLabel must be an amount in RM with at most two decimals, '
              'for example 12.50.';
        }
      }
      final maxLength = field['max_length'];
      if (type == 'TEXT' &&
          maxLength is int &&
          value is String &&
          value.length > maxLength) {
        return '$fieldLabel must be $maxLength characters or fewer.';
      }
    }
    return null;
  }

  /// Serialise exactly the declared fields, omitting blanks. An absent optional
  /// field stays absent; it is never sent as an empty string.
  Map<String, dynamic> _compositeValue(
    Map<String, dynamic> item,
    Map<String, dynamic> values,
  ) {
    final out = <String, dynamic>{};
    for (final field in _compositeFields(item)) {
      final name = '${field['name']}';
      final type = '${field['type']}';
      final value = values[name];
      if (!_compositeFilled(type, value)) continue;
      if (type == 'MULTI') {
        out[name] = [for (final v in value as List) '$v'];
      } else if (type == 'LIST') {
        out[name] = [
          for (final row in value as List)
            if (row is Map)
              {
                for (final e in row.entries)
                  if ('${e.value}'.trim().isNotEmpty) '${e.key}': e.value,
              },
        ];
      } else if (type == 'AMOUNT_MYR') {
        out[name] = '$value'.trim();
      } else {
        out[name] = value;
      }
    }
    return out;
  }

  void _setComposite(Map<String, dynamic> item, String name, Object? value) {
    final key = item['item_key'] as String;
    setState(() {
      final current = _editorComposite[key] ?? <String, dynamic>{};
      _editorComposite[key] = {...current, name: value};
      if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
          key == 'V3_DETAILS' &&
          name == 'services') {
        _editorComposite[key] =
            reconcileV3OfferAfterServiceChange(_editorComposite[key]!);
      }
      _touched.add(key);
      // Editing a field IS an answer. Without this an item that had been
      // skipped (NOT_PROVIDED) kept that state through every keystroke, so the
      // Save control stayed disabled and the value could never be stored --
      // the owner saw a question they could not answer or save.
      if (_answerable(item)) _editorState[key] = 'ANSWERED';
    });
    _scheduleAutoSave(textInput: true);
  }

  String _humanise(String code) {
    final text = code.replaceAll('_', ' ').toLowerCase();
    return text.isEmpty ? code : text[0].toUpperCase() + text.substring(1);
  }

  String _cardMode(Map<String, dynamic> item) {
    if (_applicable(item)) {
      final kind = item['answer_kind'] as String? ?? '';
      final hasInput =
          kind == 'TEXT' || kind == 'COMPOSITE' || _options(item).isNotEmpty;
      return hasInput ? 'answerable' : 'no_input';
    }
    final parent = _parentKey(item);
    if (parent == null) return 'inapplicable';
    final answer = _draft?.answers[parent];
    final parentAnswered =
        answer != null && answer['answer_state'] == 'ANSWERED';
    return parentAnswered ? 'inapplicable' : 'waiting';
  }

  String _parentTitle(Map<String, dynamic> item) {
    final parent = _parentKey(item);
    if (parent == null) return 'the earlier question';
    for (final other in _draft?.items ?? const <Map<String, dynamic>>[]) {
      if (other['item_key'] == parent) {
        return '$parent — ${other['title'] ?? ''}'.trim();
      }
    }
    return parent;
  }

  String _cardStatusLabel(Map<String, dynamic> item, String mode) {
    final requiredness = item['requiredness'] as String? ?? '';
    switch (mode) {
      case 'waiting':
        return 'Waiting on an earlier answer';
      case 'inapplicable':
        return 'Not applicable';
      case 'no_input':
        return 'No options in this instrument version';
      default:
        if (requiredness == 'OPTIONAL') return 'Optional';
        if (requiredness == 'CONDITIONAL') return 'Required if it applies';
        return 'Required';
    }
  }

  /// A skip is only offered when the backend actually accepts NOT_PROVIDED.
  bool _canSkip(Map<String, dynamic> item) {
    final requiredness = item['requiredness'] as String? ?? '';
    if (requiredness == 'REQUIRED') return false;
    return _allowedStates(item).contains('NOT_PROVIDED');
  }

  List<String> _allowedStates(Map<String, dynamic> item) {
    final raw = item['allowed_states'];
    var states = raw is List
        ? [
            for (final s in raw)
              if (s is String) s,
          ]
        : <String>['ANSWERED', 'NOT_PROVIDED'];
    if (states.isEmpty) states = ['ANSWERED', 'NOT_PROVIDED'];
    if (!_applicable(item)) {
      // validate_m2_answer rejects ANSWERED on an inapplicable conditional item,
      // so only the two non-substantive states may be offered.
      final allowed = [
        for (final s in states)
          if (s == 'NOT_APPLICABLE' || s == 'NOT_PROVIDED') s,
      ];
      // Never expose ANSWERED here: it can only fail server validation. If the
      // instrument omits both non-substantive states, NOT_PROVIDED is the
      // universally legal fallback.
      return allowed.isEmpty ? const ['NOT_PROVIDED'] : allowed;
    }
    return states;
  }

  /// True when this card can still produce an ANSWERED record.
  ///
  /// A skip is a record, not a lock. `NOT_PROVIDED` and `SKIPPED_OPTIONAL`
  /// stay inside the item's allowed states precisely so the owner may change
  /// their mind, and M2V2-18's own rule says an unanswered hypothesis "is a
  /// valid outcome and is never treated as a defect" -- which only holds if
  /// answering it later is still possible. Keying the editor's `disabled` flag
  /// off `state == 'ANSWERED'` made a single click on "Not applicable"
  /// permanent: the fields greyed out and Save stayed disabled forever.
  bool _answerable(Map<String, dynamic> item) =>
      _editable(item) && _allowedStates(item).contains('ANSWERED');

  bool _editable(Map<String, dynamic> item) {
    if (!_applicable(item)) return false;
    final kind = item['answer_kind'] as String? ?? '';
    if (kind == 'TEXT') return true;
    if (kind == 'COMPOSITE') return _compositeSchema(item) != null;
    if (kind == 'GEO') return _options(item).isNotEmpty;
    if (kind != 'SINGLE' && kind != 'MULTI') return false;
    return _options(item).isNotEmpty;
  }

  /// Whether the item's *state* may be recorded even when its value cannot be
  /// edited. An inapplicable conditional item must still be recordable as
  /// NOT_APPLICABLE, otherwise the assessment can never be completed: the
  /// notice would name a state that no control can set.
  bool _stateRecordable(Map<String, dynamic> item) =>
      _applicable(item) ? _editable(item) : true;

  /// Seeds every item's editor from the server truth. A saved answer seeds
  /// its item's state and value (accepting either `value_json` or `value`,
  /// per UI-11); a dependent selection the current parent answers no longer
  /// allow is dropped instead of silently retained (UI-03).
  void _seedEditors(M2Draft draft, {Set<String> preserve = const <String>{}}) {
    // Saving one question must not throw away edits the entrepreneur has made to
    // another. `preserve` names the items whose editor state is kept verbatim;
    // everything else is re-seeded from the server's authoritative answer.
    final keepState = {..._editorState};
    final keepCodes = {..._editorCodes};
    final keepText = {..._editorText};
    final keepComposite = {
      for (final e in _editorComposite.entries) e.key: {...e.value},
    };
    final keepTouched = {..._touched};
    _touched.clear();
    _editorState.clear();
    _editorCodes.clear();
    _editorText.clear();
    _editorComposite.clear();
    for (final raw in draft.items) {
      if ((raw['answer_kind'] as String? ?? '') == 'ACTION') continue;
      final key = raw['item_key'] as String;
      if (preserve.contains(key)) {
        _editorState[key] = keepState[key] ?? 'ANSWERED';
        _editorCodes[key] = keepCodes[key] ?? const <String>[];
        _editorText[key] = keepText[key] ?? '';
        _editorComposite[key] = keepComposite[key] ?? <String, dynamic>{};
        if (keepTouched.contains(key)) _touched.add(key);
        continue;
      }
      var state = _applicable(raw) ? 'ANSWERED' : 'NOT_APPLICABLE';
      final codes = <String>[];
      var text = '';
      final answer = draft.answers[key];
      if (answer is Map) {
        final saved = answer['answer_state'];
        if (saved is String && saved.isNotEmpty) state = saved;
        final allowed = _options(raw).map((o) => o['code']).toSet();
        final value = answer['value_json'] ?? answer['value'];
        if (value is List) {
          for (final v in value) {
            if (allowed.isEmpty || allowed.contains('$v')) codes.add('$v');
          }
        } else if (value is String && value.isNotEmpty) {
          text = value;
          if (allowed.isEmpty || allowed.contains(value)) codes.add(value);
        } else if (value is Map &&
            (raw['answer_kind'] as String? ?? '') == 'GEO') {
          // DD-063: a stored GEO answer is the structured catalogue entry, while
          // the editor works in area references. Seed the selection from it so a
          // reload shows the area the entrepreneur already chose.
          final ref = value['area_ref'];
          if (ref is String && (allowed.isEmpty || allowed.contains(ref))) {
            codes.add(ref);
          }
        }
      }
      _editorState[key] = state;
      _editorCodes[key] = codes;
      _editorText[key] = text;
      if ((raw['answer_kind'] as String? ?? '') == 'COMPOSITE') {
        // Seeded verbatim from the server: an unseen field keeps whatever the
        // backend stored rather than being silently dropped.
        final stored = answer is Map
            ? (answer['value_json'] ?? answer['value'])
            : null;
        _editorComposite[key] = stored is Map
            ? {for (final e in stored.entries) '${e.key}': e.value}
            : <String, dynamic>{};
      }
    }
  }

  /// The exact value the API receives for the current editor state.
  ///
  /// DEF-UX-01: GEO used to be sent as a bare string like SINGLE, which fell
  /// through to the MULTI branch and sent `["UNDECIDED"]` — rejected by the
  /// backend, because `value == 'UNDECIDED'` is compared to a string. It is now
  /// serialized explicitly: `UNDECIDED` stays the literal string the validator
  /// accepts, and a selected area becomes the exact
  /// `{jurisdiction, area_ref, catalogue_version}` entry from the served GEO_V1
  /// catalogue (DD-063). One serializer, used by both the save and the dirty
  /// check, so the two can never disagree.
  Object? _editorValue(Map<String, dynamic> item, String state) {
    if (state != 'ANSWERED') return null;
    final kind = item['answer_kind'] as String? ?? '';
    final key = item['item_key'] as String;
    final codes = _editorCodes[key] ?? const <String>[];
    if (kind == 'TEXT') return (_editorText[key] ?? '').trim();
    if (kind == 'COMPOSITE') {
      return _compositeValue(
        item,
        _editorComposite[key] ?? const <String, dynamic>{},
      );
    }
    if (kind == 'GEO') {
      if (codes.isEmpty) return null;
      final code = codes.first;
      if (code == 'UNDECIDED') return 'UNDECIDED';
      final areas = _geography(item)?['areas'];
      for (final area in areas is List ? areas : const []) {
        if (area is Map && area['area_ref'] == code) {
          return {
            'jurisdiction': area['jurisdiction'],
            'area_ref': area['area_ref'],
            'catalogue_version': area['catalogue_version'],
          };
        }
      }
      // A code with no catalogue entry is not sendable; the backend refuses any
      // area that is not registered, so nothing is invented here.
      return null;
    }
    if (kind == 'SINGLE') {
      return codes.isEmpty ? null : codes.first;
    }
    return List<String>.unmodifiable(codes);
  }

  /// Mark an edited response for automatic persistence. The tick is rendered
  /// from server-acknowledged M2 answers, never optimistic local UI state.
  void _scheduleAutoSave({bool textInput = false}) {
    if (!_isRestoredV3 || !component.embedded) return;
    component.onDeclarationEditing?.call();
    _pauseReady = false;
    final ticket = ++_autoSaveTicket;
    Future<void>.delayed(
      Duration(milliseconds: textInput ? 900 : 450),
      () async {
        if (!mounted || ticket != _autoSaveTicket) return;
        if (busy || _autoSaveInFlight) {
          _autoSaveQueued = true;
          return;
        }
        _autoSaveInFlight = true;
        try {
          await _saveAllDirty();
        } finally {
          _autoSaveInFlight = false;
          if (mounted && _autoSaveQueued) {
            _autoSaveQueued = false;
            _scheduleAutoSave();
          }
        }
      },
    );
  }

  /// Pause is a non-destructive action. Autosaved answers remain in Dss and
  /// the assessment may be reopened later. Never mark M2 confirmed here.
  Future<void> _pauseForNow() async {
    if (!_isRestoredV3 || busy || _autoSaveInFlight || _draft == null) return;
    ++_autoSaveTicket; // Cancel a pending debounce before flushing.
    if (_dirtyCount() > 0) await _saveAllDirty();
    if (!mounted) return;
    if (_dirtyCount() > 0 || error != null) {
      setState(() {
        _pauseReady = false;
        error ??=
            'Some answers could not be saved. Please retry before leaving.';
      });
      return;
    }
    setState(() {
      _pauseReady = true;
      notice =
          'Your draft is saved. You can return to it later; this is not '
          'confirmation or permanent discard.';
    });
  }

  /// Does this card hold an edit the server has not accepted yet?
  bool _isDirty(Map<String, dynamic> item) {
    final draft = _draft;
    if (draft == null) return false;
    final key = item['item_key'] as String;
    // Nothing the entrepreneur has not touched can be an unsaved edit.
    if (!_touched.contains(key)) return false;
    final answer = draft.answers[key];
    final savedState = answer is Map
        ? (answer['answer_state'] as String? ?? '')
        : '';
    final state = _editorState[key] ?? savedState;
    if (state != savedState) return true;
    final saved = answer is Map
        ? (answer['value_json'] ?? answer['value'])
        : null;
    return !_sameValue(_editorValue(item, state), saved);
  }

  bool _sameValue(Object? a, Object? b) {
    if (a is Map && b is Map) {
      // DD-063: a GEO value is a structured entry. Dart prints a Map in insertion
      // order, so comparing their toString() would report a false dirty state
      // whenever the server returned the keys in a different order.
      if (a.length != b.length) return false;
      for (final key in a.keys) {
        if (!b.containsKey(key)) return false;
        if (!_sameValue(a[key], b[key])) return false;
      }
      return true;
    }
    if (a is List && b is List) {
      if (a.length != b.length) return false;
      for (var i = 0; i < a.length; i++) {
        if ('${a[i]}' != '${b[i]}') return false;
      }
      return true;
    }
    return '${a ?? ''}' == '${b ?? ''}';
  }

  Future<void> _saveAnswer(
    Map<String, dynamic> item, {
    String? overrideState,
  }) async {
    final draft = _draft;
    if (!_isRestoredV3 || draft == null || busy || _autoSaveInFlight) return;
    if (!_editable(item) && !_stateRecordable(item)) return;
    final key = item['item_key'] as String;
    final state =
        overrideState ??
        _editorState[key] ??
        (!_applicable(item) ? 'NOT_APPLICABLE' : 'ANSWERED');
    // A composite is validated here as well as in the button, because the
    // autosave path reaches this method without going through the button.
    if (state == 'ANSWERED' &&
        (item['answer_kind'] as String? ?? '') == 'COMPOSITE') {
      final problem = _compositeError(
        item,
        _editorComposite[key] ?? const <String, dynamic>{},
      );
      if (problem != null) {
        setState(() {
          // The card owns field-level messages, so the key is marked as being
          // edited: otherwise the save button is refused with the sentence
          // appearing only in the panel status line, away from the field.
          _touched.add(key);
          error = problem;
        });
        return;
      }
    }
    // UI-12 / DEF-UX-01: SINGLE and GEO are bare strings; MULTI is a list;
    // TEXT is its trimmed text.
    final Object? value = _editorValue(item, state);
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      // Capture unsaved work in OTHER cards before the draft is replaced.
      final preserved = <String>{
        for (final other in draft.items)
          if ((other['item_key'] as String? ?? '') != key && _isDirty(other))
            other['item_key'] as String,
      };
      final updated = await AppLocator.m2.save(
        draft,
        key,
        state,
        value,
        marketplaceAssessmentId: component.marketplaceAssessmentId,
      );
      if (!mounted) return;
      setState(() {
        _draft = updated;
        _confirmation = null;
        _seedEditors(updated, preserve: preserved);
        notice = preserved.isEmpty
            ? 'Answer saved successfully.'
            : 'Answer saved successfully. ${preserved.length} other unsaved '
                  'edit(s) were kept.';
      });
      if (_dirtyCount() == 0) component.onAnswerSaved?.call();
    } catch (_) {
      if (mounted) {
        setState(
          () => error =
              'The answer was not saved. A stale revision or an invalid value '
              'is rejected by the server; reload the assessment before retrying.',
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  // --- workflow ------------------------------------------------------------

  // The evaluation trigger and its handler moved to the research stage
  // (`Project1ResearchStagePanel._runBusinessReview`). Two buttons calling
  // `bdj/evaluate` meant two places could spend an authorization for the same
  // confirmed revision, and the one on this panel sat on the stage that does not
  // read the result. This panel keeps the findings display and the finding
  // decisions, which belong to the declaration review.

  /// Findings on the current worksheet that still lack a persisted
  /// `KEEP_ORIGINAL` decision. Confirmation is refused by the backend while any
  /// remain, so the control stays disabled rather than inviting a 409.
  /// Re-read the confirmation just written and adopt the persisted row.
  ///
  /// Returns true when the server reports a current confirmation at [draft]'s
  /// revision. The retry is bounded and identical in shape to the workspace's
  /// post-write readiness retry: the write is committed by the time the POST
  /// returns, but a read issued immediately afterwards can still race the
  /// transaction's visibility. A failed read is retried; it never unmakes the
  /// confirmation and it never becomes the user's problem to fix by reloading.
  Future<bool> _settleConfirmedRevision(M2Draft draft) async {
    for (var attempt = 0; attempt < 4; attempt++) {
      if (attempt > 0) {
        await Future<void>.delayed(Duration(milliseconds: 150 * attempt));
      }
      if (!mounted) return false;
      try {
        final persisted = await AppLocator.m2.currentConfirmation(draft.id);
        if (!mounted) return false;
        if (persisted == null ||
            persisted['assessment_revision'] != draft.revision) {
          continue;
        }
        M2Draft? current;
        try {
          current = await AppLocator.m2.read(draft.id);
        } catch (_) {
          current = null;
        }
        if (!mounted) return false;
        setState(() {
          _confirmation = persisted;
          if (current != null && current.revision == draft.revision) {
            _draft = current;
          }
        });
        return true;
      } catch (_) {
        // Retry. The confirmation stands; only the read failed.
      }
    }
    return false;
  }

  /// Required answers still outstanding for the Restored V3 questionnaire.
  ///
  /// The same schema-driven item list the editor renders is used here, so a
  /// conditional question that the server ruled inapplicable is not counted
  /// against the entrepreneur.
  List<String> _missingRestoredAnswers(M2Draft draft) => [
    for (final item in _items)
      if (item['effective_required'] == true &&
          draft.answers[item['item_key']]?['answer_state'] != 'ANSWERED')
        '${item['item_key']}',
  ];

  /// The three states of the single Stage 2 primary action.
  ///
  /// They are states of the *same* action, not three buttons: the owner sees
  /// one control whose label says what pressing it will do next.
  _Stage2Action get _stage2Action {
    final draft = _draft;
    if (draft == null) return _Stage2Action.confirm;
    final confirmation = _confirmation;
    if (confirmation != null &&
        confirmation['assessment_revision'] == draft.revision &&
        _dirtyCount() == 0) {
      return _Stage2Action.continueToObjectives;
    }
    // A confirmation exists but does not cover the saved answers — either the
    // revision moved after it, or an answer was edited after it. Both are
    // "reconfirm", and neither may be presented as a first confirmation.
    if (_latestConfirmation != null) return _Stage2Action.reconfirm;
    return _Stage2Action.confirm;
  }

  /// One bounded, server-authoritative Stage 2 submission.
  ///
  /// The order is deliberate: save -> review -> current confirmation -> BCB
  /// verification -> state refresh -> navigation. The confirmation is reused
  /// when it already exists, so a retry can never write a second snapshot.
  /// Navigation is the last step and is skipped on every held or failed BCB.
  ///
  /// Only authorized Restored V3 may submit and must verify its persisted BCB.
  Future<void> _submitStage2() async {
    final startDraft = _draft;
    if (!_isRestoredV3 || startDraft == null || busy || _autoSaveInFlight) {
      return;
    }
    // Nothing is unsaved once _saveAllDirty returns; cancelling the debounce
    // also stops a late autosave from moving the revision under the review.
    _autoSaveTicket++;
    if (_dirtyCount() > 0) await _saveAllDirty();
    if (!mounted) return;
    final draft = _draft;
    if (draft == null) return;
    final missing = _missingRestoredAnswers(draft);
    if (missing.isNotEmpty || error != null) {
      setState(() {
        error ??=
            'Complete and save every required answer before submitting '
            '(outstanding: ${missing.join(', ')}).';
      });
      return;
    }
    setState(() {
      busy = true;
      error = null;
      notice = 'Verifying answers, confirmation and business context…';
    });
    try {
      // Server-side review validation still runs on every submission. It is a
      // read/record step against this revision, not a confirmation.
      await AppLocator.m2.review(
        draft,
        marketplaceAssessmentId: component.marketplaceAssessmentId,
      );
      Map<String, dynamic> confirmation;
      Map<String, dynamic>? current;
      try {
        current = await AppLocator.m2.currentConfirmation(draft.id);
      } catch (_) {
        current = null;
      }
      if (current != null && current['assessment_revision'] == draft.revision) {
        confirmation = current;
      } else {
        try {
          confirmation = await AppLocator.m2.confirm(
            draft,
            const <String>[],
            marketplaceAssessmentId: component.marketplaceAssessmentId,
            // Declaration submission does not grant AI-processing permission.
            aiProcessing: null,
          );
        } on AppFailure catch (failure) {
          // A concurrent or earlier confirmation is not a failed submission.
          // Settle against the server instead of writing another snapshot.
          if (failure.backendCode != 'M2_ALREADY_CONFIRMED_OR_CHANGED') {
            rethrow;
          }
          final settled = await _settleConfirmedRevision(draft);
          final persisted = _confirmation;
          if (!settled ||
              persisted == null ||
              persisted['assessment_revision'] != draft.revision) {
            rethrow;
          }
          confirmation = persisted;
        }
      }
      if (confirmation['assessment_id'] != draft.id ||
          confirmation['assessment_revision'] != draft.revision) {
        throw const FormatException(
          'We could not verify confirmation of your latest answers. Review them before trying again.',
        );
      }
      await _verifyRestoredContext(draft, confirmation);
      if (!mounted) return;
      setState(() {
        _confirmation = confirmation;
        _latestConfirmation = confirmation;
        busy = false;
        notice = 'Your business details have been saved successfully. Opening Stage 3.';
      });
      component.onDeclarationChanged?.call();
      _announce('RESTORED_V3_SUBMITTED_BCB_PERSISTED');
      component.onSubmittedToStage3?.call();
    } catch (failure) {
      if (!mounted) return;
      setState(() => error = _stage2Error(failure));
    } finally {
      if (mounted && busy) setState(() => busy = false);
    }
  }

  /// Move to Stage 3 for a declaration that is already confirmed.
  ///
  /// Deliberately write-free: no review event, no confirmation snapshot, no
  /// context build. It re-reads the persisted context and refuses to navigate
  /// when that context is not current, because Stage 3 reads the context and a
  /// stale one would show the owner findings for answers they have since
  /// changed. Repeating the click is therefore harmless — the only thing this
  /// path can create is another read.
  Future<void> _continueToObjectives() async {
    final draft = _draft;
    final confirmation = _confirmation;
    if (!_isRestoredV3 || draft == null || busy || _autoSaveInFlight) return;
    if (confirmation == null ||
        confirmation['assessment_revision'] != draft.revision) {
      setState(
        () => error =
            'The saved answers changed after the declaration was confirmed. '
            'Reconfirm the declaration before continuing.',
      );
      return;
    }
    setState(() {
      busy = true;
      error = null;
      notice = 'Verifying the confirmed declaration…';
    });
    try {
      await _verifyRestoredContext(draft, confirmation);
      if (!mounted) return;
      setState(() {
        busy = false;
        notice = 'Your business details have been saved successfully. Opening Stage 3.';
      });
      component.onSubmittedToStage3?.call();
    } catch (failure) {
      if (!mounted) return;
      setState(() => error = _stage2Error(failure));
    } finally {
      if (mounted && busy) setState(() => busy = false);
    }
  }

  /// Verify that the confirmation has one current, compatible persisted BCB.
  ///
  /// The status endpoint supplies revision/currency/compatibility; the context
  /// read supplies identity, packet hash and authority. A missing context is
  /// recovered through the existing idempotent build route, which replays an
  /// existing immutable packet instead of creating a second confirmation.
  Future<Map<String, dynamic>> _verifyRestoredContext(
    M2Draft draft,
    Map<String, dynamic> confirmation,
  ) async {
    final confirmationId = confirmation['id'];
    if (confirmationId is! String || !_uuidPattern.hasMatch(confirmationId)) {
      throw const FormatException(
        'The confirmation carried no verifiable identity.',
      );
    }
    final receipt = confirmation['business_context'];
    String? expectedId;
    if (receipt is Map) {
      if (receipt['status'] == 'PERSISTED') {
        final id = receipt['context_id'];
        if (id is! String || !_uuidPattern.hasMatch(id)) {
          throw const FormatException(
            'The confirmation named an invalid business context id.',
          );
        }
        if (receipt['builder_version'] != _restoredContextVersion) {
          throw const FormatException(
            'The confirmation built a business context with another contract.',
          );
        }
        expectedId = id;
      } else if (receipt['status'] == 'HELD') {
        // A held build is still recoverable without re-confirming.
        expectedId = null;
      }
    }

    // `context_compatible` is computed by rebuilding the packet. A backend
    // process loaded before Restored V3 registration reports the known
    // contract as CONTRACT_UNREGISTERED even though the build row is PERSISTED
    // and points at the current immutable packet. That exact reason is accepted
    // from status; packet readback below is still attempted, and every other
    // incompatibility refuses navigation.
    bool current(Map<String, dynamic> status) =>
        status['status'] == 'PERSISTED' &&
        status['context_id'] is String &&
        status['source_is_current'] == true &&
        status['builder_version'] == _restoredContextVersion;

    Map<String, dynamic>? status;
    try {
      status = await AppLocator.m2.contextStatus(
        draft.id,
        confirmationId,
        draft.revision,
      );
    } catch (_) {
      status = null;
    }
    if (status == null ||
        !current(status) ||
        (expectedId != null && status['context_id'] != expectedId)) {
      // Same backend service as the confirm route, reached through its
      // existing idempotent route. It never writes a confirmation snapshot.
      final built = await AppLocator.m2.buildContext(
        draft.id,
        confirmationId,
        draft.revision,
      );
      expectedId = built.id;
      status = await AppLocator.m2.contextStatus(
        draft.id,
        confirmationId,
        draft.revision,
      );
      if (!current(status) || status['context_id'] != expectedId) {
        throw StateError(
          'The business context is not current and compatible after recovery.',
        );
      }
    }

    final contextId = status['context_id'] as String;
    final reason = status['context_incompatible_reason'];
    if (reason != null && reason != 'CONTRACT_UNREGISTERED') {
      throw StateError(
        'The persisted business context is incompatible ($reason).',
      );
    }
    var verification = 'PACKET_VERIFIED';
    Object? context;
    try {
      context = await AppLocator.m2.readContext(
        draft.id,
        confirmationId,
        draft.revision,
        contextId,
      );
      final data = (context as dynamic).data as Map<String, dynamic>;
      final packet = data['packet'];
      if (packet is! Map ||
          packet['schema_version'] != 'sitewise-business-context/1' ||
          packet['context_version'] != _restoredContextVersion ||
          data['context_id'] != contextId ||
          data['assessment_id'] != draft.id ||
          data['confirmation_id'] != confirmationId ||
          data['assessment_revision'] != draft.revision) {
        throw const FormatException(
          'We could not verify your saved business details. Please refresh and try again.',
        );
      }
    } on AppFailure catch (failure) {
      // Only the exact stale-process refusal is tolerated, and only when the
      // status row already names a current Restored V3 packet. Restarting 8090
      // is the owner's action; until then this is the honest, bounded fallback.
      if (failure.backendCode != 'BCB_CONTRACT_VERSION_UNSUPPORTED' ||
          reason != 'CONTRACT_UNREGISTERED') {
        rethrow;
      }
      verification = 'STATUS_VERIFIED_PACKET_READ_HELD_BY_STALE_PROCESS';
    }
    return {
      'context_id': contextId,
      'status': status,
      'context': context,
      'verification': verification,
    };
  }

  /// Actionable copy for a Stage 2 action that did not reach Stage 3.
  ///
  /// Every message answers the three questions an owner actually has when this
  /// fails, in this order, and never in jargon:
  ///
  /// 1. **Did it go through?** — "nothing was confirmed" / "it is unverified".
  /// 2. **Is my work safe?** — "your saved answers are kept".
  /// 3. **What do I do?** — the one action that resolves this state.
  ///
  /// A backend reference code is appended when the server sent one, so the same
  /// sentence can be quoted in a bug report. No branch says "held" without
  /// saying what was and was not written: "held" alone was the defect this
  /// replaced — a cause-less fallback that could only mean "the client could not
  /// classify what happened", while hiding the cause from whoever had to
  /// diagnose it.
  String _stage2Error(Object failure) {
    if (failure is AppFailure) {
      final String message;
      if (failure.statusCode == 401) {
        message =
            'You are signed out, so the submission was not sent: nothing was '
            'confirmed and your saved answers are unchanged. Sign in again, '
            'then press the button once.';
      } else if (failure.statusCode == 403 || failure.statusCode == 404) {
        message =
            'This assessment is not available to your account, so the '
            'submission was refused: nothing was confirmed. Reopen an '
            'assessment you own and try again.';
      } else if (failure.statusCode == 422) {
        message =
            'The server rejected one of the answers: it no longer matches the '
            'conditions the questionnaire asks, so nothing was confirmed. '
            'Review the flagged answer, save it, then press the button again.';
      } else if (failure.statusCode == 409) {
        message =
            'The server refused the submission because the saved answers and '
            'the confirmation it holds no longer agree. Nothing new was '
            'confirmed and your saved answers are kept. Reload the page, check '
            'the declaration, then press the button again.';
      } else if (failure is NetworkFailure) {
        message =
            'The page could not reach the service, so it does not know whether '
            'the confirmation was written. Your saved answers are kept. Reload '
            'before pressing again: the declaration may already be confirmed, '
            'and this page will then show "Continue to Stage 3".';
      } else if (failure is ResponseFormatFailure) {
        message =
            'The service answered with something this page could not verify, '
            'so nothing is treated as confirmed. Your saved answers are kept. '
            'Reload before pressing again.';
      } else {
        message =
            'The confirmation service failed on its side, so nothing was '
            'confirmed. Your saved answers are kept. Reload, then press the '
            'button again.';
      }
      final code = failure.backendCode;
      if (code != null && RegExp(r'^[A-Za-z0-9_.:-]{1,100}$').hasMatch(code)) {
        return '$message Reference: $code.';
      }
      return message;
    }
    if (failure is FormatException || failure is StateError) {
      // These are this client's own binding checks: the response parsed, but it
      // did not describe the assessment/revision/context it was asked about.
      // The check's own sentence is the cause, so it is shown — stripped of the
      // exception type, which tells the owner nothing.
      return 'The confirmation could not be verified: ${_sentenceOf(failure)} '
          'Nothing is treated as confirmed and your saved answers are kept. '
          'Reload before pressing the button again.';
    }
    return 'This page could not read the service\'s answer, so nothing was '
        'confirmed and your saved answers are kept. Reload before pressing the '
        'button again. Reference: UNEXPECTED_RESPONSE_SHAPE.';
  }

  /// The message of a thrown object as one readable sentence.
  ///
  /// `FormatException.toString()` is `FormatException: …` and
  /// `StateError.toString()` is `Bad state: …`. Neither prefix is information
  /// the owner can use, so only the sentence after it is kept, terminated once.
  String _sentenceOf(Object failure) {
    var text = failure.toString();
    final prefix = text.indexOf(': ');
    if (prefix != -1 && prefix < 24) text = text.substring(prefix + 2);
    text = text.trim();
    if (text.isEmpty) return 'the response did not match this assessment.';
    return text.endsWith('.') ? text : '$text.';
  }

  /// UI-01: persist one permitted finding decision through the existing route.
  ///
  /// The backend accepts exactly two codes. `KEEP_ORIGINAL` means the
  /// declaration stands as written — it is NOT scientific approval, NOT proof
  /// the declaration is correct, and NOT resolution of the uncertainty.
  /// `REVIEW_LATER` is recorded but never satisfies confirmation.
  Component _statusLine() {
    if (busy) {
      return p(classes: 'sr-muted', [Component.text('Working…')]);
    }
    if (error != null) {
      return p(classes: 'm1-error', [Component.text(error!)]);
    }
    if (notice.isNotEmpty) {
      return p(classes: 'm1-feedback', [Component.text(notice)]);
    }
    return p(classes: 'sr-muted', [
      Component.text('No action taken yet in this session.'),
    ]);
  }

  List<String> _compositeChoices(Map<String, dynamic> field) {
    final declared = field['values'];
    if (declared is List) return [for (final v in declared) '$v'];
    final source = field['values_from'];
    if (source is String) {
      final answer = _draft?.answers[source];
      final value = answer is Map
          ? (answer['value_json'] ?? answer['value'])
          : null;
      if (value is List) return [for (final v in value) '$v'];
    }
    return const <String>[];
  }

  /// The instrument version the declaration is being written against.
  ///
  /// Sample guidance is written for one instrument, so it is gated on this
  /// value rather than on the page or the assessment.
  String? get _instrumentVersion {
    final instrument = _draft?.data['instrument'];
    if (instrument is! Map) return null;
    final tag = instrument['version_tag'];
    return tag is String ? tag : null;
  }

  /// Active editing requires the authorized Restored V3 instrument.
  bool get _isRestoredV3 {
    final instrument = _draft?.data['instrument'];
    return instrument is Map &&
        instrument['code'] == 'M2V3_RESTORED' &&
        instrument['version_tag'] == 'M2V3-RESTORED-06c074e10dc6' &&
        instrument['approval_state'] == 'AUTHORIZED';
  }

  bool get _isLegacyM2 {
    final instrument = _draft?.data['instrument'];
    return instrument is Map &&
        (instrument['code'] == 'M2V1' || instrument['code'] == 'M2V2');
  }

  static const _restoredContextVersion = 'BCB-RESTORED-V3/1';
  static final RegExp _uuidPattern = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  );

  /// The option codes currently selected for another item.
  ///
  /// Unsaved edits win over the saved answer: an owner who has just ticked a
  /// category must see that category's product examples immediately, without
  /// waiting for a save round. Composite items keep their values elsewhere, so
  /// this reads both shapes.
  List<String> _selectedCodesOf(String itemKey) {
    final live = _editorCodes[itemKey];
    if (live != null && live.isNotEmpty) return live;
    final answer = _draft?.answers[itemKey];
    if (answer is! Map) return const <String>[];
    final value = answer['value_json'] ?? answer['value'];
    if (value is List) return [for (final v in value) '$v'];
    return const <String>[];
  }

  /// A clearly labelled example block, rendered outside the editable control.
  ///
  /// It is an `aside` so it is not mistaken for part of the form, and it
  /// carries no `for`, no input and no handler: nothing here can become a
  /// stored answer.
  Component _sampleGuidance(M2SampleGuidance guidance) => aside(
    classes: 'asw-sample',
    attributes: {'aria-label': 'Example guidance'},
    [
      p(classes: 'asw-sample__label', [Component.text(guidance.heading)]),
      for (final line in guidance.lines)
        p(classes: 'asw-sample__text', [Component.text(line)]),
      p(classes: 'asw-sample__note', [
        Component.text(
          'Example only. This information will not be saved as your answer or '
          'used as customer evidence.',
        ),
      ]),
    ],
  );

  Component _compositeEditor(Map<String, dynamic> item) {
    final key = item['item_key'] as String? ?? '';
    final values = _editorComposite[key] ?? const <String, dynamic>{};
    final state = _editorState[key] ?? 'ANSWERED';
    // Only complain about what the entrepreneur has actually started editing.
    final problem = _touched.contains(key)
        ? _compositeError(item, values)
        : null;
    return div(classes: 'asw-composite', [
      // Every declared field is rendered. The schema has one conditional idea —
      // `conditional_required` — and it governs requiredness, not existence:
      // hiding an optional field until its trigger fires made "details" (declared,
      // 4000 characters) impossible to write whenever the review was CONFIRMED.
      for (final field in _compositeFields(item))
        _compositeField(item, field, values, state),
      if (problem != null)
        p(
          classes: 'small',
          attributes: {'role': 'alert'},
          [Component.text(problem)],
        ),
      div(classes: 'row', [
        button(
          classes: 'sr-button sr-button--primary',
          attributes: {'type': 'button', 'id': 'm2-save-$key'},
          onClick: (busy || state != 'ANSWERED' || problem != null)
              ? null
              : () => _saveAnswer(item),
          [Component.text('Save answer')],
        ),
        if (_canSkip(item))
          button(
            classes: 'sr-button',
            attributes: {'type': 'button'},
            onClick: busy
                ? null
                : () => _saveAnswer(item, overrideState: 'NOT_PROVIDED'),
            [Component.text('Not applicable')],
          ),
      ]),
    ]);
  }

  Component _compositeField(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Map<String, dynamic> values,
    String state,
  ) {
    final key = item['item_key'] as String? ?? '';
    final name = '${field['name']}';
    final type = '${field['type']}';
    final fieldLabel = _compositeFieldLabel(field);
    final required = _compositeFieldRequired(item, field, values);
    final disabled = !_answerable(item);
    final value = values[name];
    final id = 'm2-$key-$name';
    if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
        key == 'V3_DETAILS') {
      if (['product', 'portion', 'price', 'fulfil', 'charges'].contains(name) &&
          values['exact'] != 'YES')
        return const Component.fragment([]);
      if (field['ui_checkbox'] == true)
        return div(classes: 'm2-exact-offer', [
          label([
            input<bool>(
              type: InputType.checkbox,
              checked: value == 'YES',
              disabled: disabled,
              events: events(
                onChange: (_) =>
                    _setComposite(item, name, value == 'YES' ? 'NO' : 'YES'),
              ),
            ),
            Component.text(fieldLabel),
          ]),
          if (name == 'exact')
            p(classes: 'small asw-muted', [
              Component.text(
                value == 'YES'
                    ? 'Complete offer terms enable exact-price acceptability '
                          'research (O03 validation). Enter the product, '
                          'quantity, price, service format and charge condition; '
                          'a spending range such as F4 is not an exact offer.'
                    : 'Pricing exploration (O03) remains available without an '
                          'exact offer: questions can ask which price and '
                          'charge information customers need before judging '
                          'value. Tick this only if you have decided a specific '
                          'priced offer.',
              ),
            ]),
        ]);
    }
    // A single-choice field stores one String; a multi-choice field stores a
    // List. Reading only the List form left every composite radio group
    // unselected when the item was reopened, so a saved `CONFIRMED` review or a
    // saved `PRICED` decision looked unanswered — and the example keyed to that
    // choice contradicted the control beside it.
    final selected = value is List
        ? [for (final v in value) '$v']
        : (value == null ? const <String>[] : ['$value']);

    Component choice(String code, bool multi) =>
        label(classes: 'asw-answer${selected.contains(code) ? ' is-on' : ''}', [
          input<bool>(
            type: multi ? InputType.checkbox : InputType.radio,
            name: id,
            // Each choice needs its own id: one shared id across a radio or
            // checkbox group is invalid HTML and leaves `for` pointing at
            // nothing, so a label click would not reliably toggle its input.
            attributes: {'id': '$id-${code.toLowerCase()}'},
            checked: selected.contains(code),
            disabled: disabled,
            events: events(
              onChange: (_) {
                if (multi) {
                  final next = [...selected];
                  if (next.contains(code)) {
                    next.remove(code);
                  } else {
                    next.add(code);
                  }
                  if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
                      key == 'V3_DETAILS') {
                    const exclusive = {'Not decided', 'None planned'};
                    if (exclusive.contains(code) && next.contains(code)) {
                      next
                        ..clear()
                        ..add(code);
                    } else if (!exclusive.contains(code)) {
                      next.removeWhere(exclusive.contains);
                    }
                  }
                  _setComposite(item, name, next);
                } else {
                  _setComposite(item, name, code);
                }
              },
            ),
          ),
          Component.text(_humanise(code)),
        ]);

    // `for` is only meaningful when the field renders one input carrying that
    // id. A choice group or a list has no single target, and pointing `for` at a
    // non-existent element is worse than having no `for` at all.
    final singleInput = type != 'ENUM' && type != 'MULTI' && type != 'LIST';
    return div(classes: 'asw-composite__field', [
      label(
        attributes: {if (singleInput) 'for': id},
        [Component.text(required ? '$fieldLabel *' : fieldLabel)],
      ),
      // The charge condition is the term owners most often leave ambiguous.
      // Naming the difference here keeps "I have not decided" from reading as
      // "no extra charge" — only the explicit declaration completes the offer.
      if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
          key == 'V3_DETAILS' &&
          name == 'charges')
        p(classes: 'small asw-muted', [
          Component.text(
            '“All charges included” declares the charge condition and completes '
            'the offer. “Additional charges not yet specified” and “Not '
            'decided” are honest answers, but the total price is still open, '
            'so exact-price validation stays held.',
          ),
        ]),
      if (type == 'ENUM' || type == 'MULTI')
        for (final code in _compositeChoices(field))
          choice(code, type == 'MULTI')
      else if (type == 'LIST')
        _compositeList(item, field, values, state)
      else if (type == 'AMOUNT_MYR')
        // Money stays a single-line numeric field: a newline is not part of an
        // amount, and the decimal keyboard hint only means something on an input.
        input<String>(
          type: InputType.text,
          value: value is String ? value : '',
          attributes: {
            'id': id,
            'aria-label': fieldLabel,
            'inputmode': 'decimal',
            'placeholder': '0.00',
          },
          events: events<String>(onInput: (v) => _setComposite(item, name, v)),
        )
      else
        // TEXT is arbitrary text. A single-line input silently drops newlines,
        // so a note the entrepreneur wrote on two lines came back as one — the
        // stored value must be what was typed, not what an <input> can hold.
        textarea(
          rows: field['max_length'] is int && (field['max_length'] as int) > 200
              ? 4
              : 1,
          classes: 'm1-textarea',
          attributes: {'id': id, 'aria-label': fieldLabel},
          events: events<String>(onInput: (v) => _setComposite(item, name, v)),
          [Component.text(value is String ? value : '')],
        ),
      // Guidance sits outside the control, so it stays readable while the owner
      // types and can never be mistaken for the value. It is shown only when an
      // example matches the decision and selections currently in force.
      if (m2SampleGuidance(
            instrumentVersion: _instrumentVersion,
            itemKey: key,
            fieldName: name,
            values: values,
            selectedCodes: _selectedCodesOf,
          )
          case final guidance?)
        _sampleGuidance(guidance),
    ]);
  }

  Component _compositeList(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Map<String, dynamic> values,
    String state,
  ) {
    final name = '${field['name']}';
    final raw = values[name];
    final rows = raw is List
        ? [
            for (final row in raw)
              if (row is Map) Map<String, dynamic>.from(row),
          ]
        : <Map<String, dynamic>>[];
    final itemFields = field['item_fields'] is List
        ? [
            for (final sub in field['item_fields'] as List)
              if (sub is Map) Map<String, dynamic>.from(sub),
          ]
        : <Map<String, dynamic>>[];
    final disabled = !_answerable(item);

    return div(classes: 'asw-composite__list', [
      for (var i = 0; i < rows.length; i++)
        div(classes: 'asw-composite__row', [
          for (final sub in itemFields)
            label([
              Component.text('${sub['label'] ?? _humanise('${sub['name']}')}'),
              input<String>(
                type: InputType.text,
                value: rows[i]['${sub['name']}'] is String
                    ? rows[i]['${sub['name']}'] as String
                    : '',
                attributes: {'aria-label': '${sub['name']} $i'},
                events: events<String>(
                  onInput: (v) {
                    final next = [
                      for (final row in rows) {...row},
                    ];
                    next[i] = {...next[i], '${sub['name']}': v};
                    _setComposite(item, name, next);
                  },
                ),
              ),
            ]),
          button(
            classes: 'sr-button',
            attributes: {'type': 'button'},
            onClick: disabled
                ? null
                : () {
                    final next = [
                      for (final row in rows) {...row},
                    ]..removeAt(i);
                    _setComposite(item, name, next);
                  },
            [Component.text('Remove')],
          ),
        ]),
      button(
        classes: 'sr-button',
        attributes: {'type': 'button'},
        onClick: disabled
            ? null
            : () {
                final next = [
                  for (final row in rows) {...row},
                  <String, dynamic>{},
                ];
                _setComposite(item, name, next);
              },
        [Component.text('Add ${_humanise(name)} entry')],
      ),
    ]);
  }

  Component _itemEditor(
    M2Draft draft,
    Map<String, dynamic> item,
    int index,
    int total,
  ) {
    final key = item['item_key'] as String? ?? '';
    final kind = item['answer_kind'] as String? ?? '';
    final options = _options(item);
    final editable = _editable(item);
    final multi = kind == 'MULTI';
    final codes = _editorCodes[key] ?? const <String>[];
    final saved = draft.answers.containsKey(key) && !_isDirty(item);
    final mode = _cardMode(item);
    return div(
      attributes: {'id': 'm2-item-$key'},
      [
        div(classes: 'asw-qcard__header', [
          span(classes: 'asw-qcard__position', [
            Component.text('Step ${index + 1} of $total'),
          ]),
          if (_isDirty(item))
            span(classes: 'small asw-muted', [
              Component.text(
                component.embedded
                    ? '· saving automatically…'
                    : '· unsaved changes',
              ),
            ]),
        ]),
        h2(classes: 'asw-qcard__prompt', [
          Component.text(item['question_text'] as String? ?? ''),
        ]),
        div(classes: 'asw-qcard__meta', [
          span(classes: 'asw-qcard__required', [
            Component.text(_cardStatusLabel(item, mode)),
          ]),
          span(classes: 'small asw-muted', [
            Component.text(
              mode == 'answerable'
                  ? (kind == 'COMPOSITE'
                        ? 'Complete the applicable details below.'
                        : multi ? 'Select all that apply.' : 'Choose one answer only.')
                  : '',
            ),
          ]),
        ]),
        if (mode == 'waiting')
          _infoNotice(
            'Answer ${_parentKey(item) ?? 'the earlier question'} first',
            'This question depends on ${_parentTitle(item)}. Its options appear '
                'once that answer is saved.',
          ),
        if (mode == 'inapplicable')
          _infoNotice(
            'Not applicable',
            'This question does not apply given your answer to '
                '${_parentTitle(item)}. You can move on.',
          ),
        if (mode == 'no_input')
          _infoNotice(
            'No answer set in this instrument version',
            'Nothing can be selected here. This is a property of the instrument, '
                'not a problem with your answer.',
          ),
        if (mode == 'inapplicable' && saved)
          _infoNotice(
            'A previous answer no longer applies',
            'You answered this before ${_parentTitle(item)} changed. It is not '
                'used while the question does not apply, and it has not been '
                'deleted.',
            action: (
              'Mark as not applicable',
              () => _saveAnswer(item, overrideState: 'NOT_APPLICABLE'),
            ),
          ),
        if (mode == 'answerable' && !editable)
          _infoNotice(
            'No answer set in this instrument version',
            'Nothing can be selected here.',
          ),
        div(classes: 'asw-qcard__answers', [
          if (mode == 'answerable' && kind == 'COMPOSITE')
            _compositeEditor(item)
          else if (mode == 'answerable' && kind == 'TEXT')
            textarea(
              rows: 5,
              classes: 'm1-textarea',
              attributes: {'aria-label': key},
              onInput: (value) {
                setState(() {
                  _editorText[key] = value;
                  _touched.add(key);
                });
                _scheduleAutoSave(textInput: true);
              },
              [Component.text(_editorText[key] ?? '')],
            )
          else if (mode == 'answerable')
            for (final option in options)
              label(
                classes:
                    'asw-answer${codes.contains(option['code']) ? ' is-on' : ''}',
                [
                  input<bool>(
                    type: multi ? InputType.checkbox : InputType.radio,
                    name: 'm2-$key',
                    checked: codes.contains(option['code']),
                    // A skipped single/multi item keeps ANSWERED among its
                    // allowed states, so the same rule applies here: the
                    // choice stays open and picking one re-opens the answer.
                    disabled: !_answerable(item),
                    events: events(
                      onChange: (_) {
                        setState(() {
                          final code = option['code'] as String;
                          final current = [
                            ...(_editorCodes[key] ?? const <String>[]),
                          ];
                          if (multi) {
                            current.contains(code)
                                ? current.remove(code)
                                : current.add(code);
                          } else {
                            current
                              ..clear()
                              ..add(code);
                          }
                          _editorCodes[key] = current;
                          _touched.add(key);
                          _editorState[key] = 'ANSWERED';
                        });
                        _scheduleAutoSave();
                      },
                    ),
                  ),
                  span(classes: 'asw-answer__label', [
                    Component.text('${option['label'] ?? option['code']}'),
                  ]),
                ],
              ),
        ]),
      ],
    );
  }

  Component _infoNotice(
    String title,
    String body, {
    (String, void Function())? action,
  }) => div(classes: 'notice', [
    p([Component.text(title)]),
    p(classes: 'small asw-muted', [Component.text(body)]),
    if (action != null)
      ActionButton(action.$1, variant: 'secondary', onClick: action.$2),
  ]);

  @override
  Component build(BuildContext context) => section(classes: 'stack stack--md', [
    _statusLine(),
    if (_switchReloadRequired)
      div(classes: 'm1-notice', [
        Component.text('Reload this assessment to open the new business declaration.'),
      ])
    else if (_unbound)
      _unboundNotice()
    else if (_draft != null && _isLegacyM2)
      _historicalInstrumentNotice()
    else if (_draft != null && _isRestoredV3)
      _guidedDeclaration()
    else if (_draft != null)
      div(classes: 'm1-error', [
        Component.text('The authorized current questionnaire is unavailable.'),
      ])
    else if (!busy && error == null)
      p([Component.text('No active business declaration was loaded.')]),
  ]);

  Component _historicalInstrumentNotice() => div(classes: 'm1-notice', [
    h3([Component.text('Historical business declaration')]),
    p([Component.text('This questionnaire is retired. Previous records remain '
        'preserved. Starting Restored V3 creates a new declaration; old answers '
        'are not copied. Existing downstream evidence remains historical.')]),
    if (component.marketplaceAssessmentId != null)
      ActionButton('Start new Restored V3 declaration',
        onClick: busy || _dirtyCount() > 0 ? null : _switchToRestoredV3),
  ]);

  // This is presentation only. The backend still determines applicability,
  // effective requiredness, adaptive ranking and the exact available options.
  Component _guidedDeclaration() {
    final draft = _draft!;
    final items = _items;
    final groups = m2PresentationGroups(
      _instrumentVersion, items.map((item) => '${item['item_key']}'),
    );
    final known = groups.expand((group) => group.itemKeys).toSet();
    final keys = items.map((item) => '${item['item_key']}').toSet();
    if (!keys.containsAll(const ['F1', 'F2', 'F3', 'F4', 'F5']) ||
        !known.containsAll(keys) || keys.length != items.length) {
      return div(classes: 'm1-error', [
        Component.text('The current questionnaire could not be verified. Reload before continuing.'),
      ]);
    }
    // Fixed questions first; optional business inputs before adaptive questions.
    // The relative order of adaptive questions is the server's own order.
    final ordered = <Map<String, dynamic>>[
      for (final item in items)
        if ('${item['item_key']}'.startsWith('F')) item,
      for (final item in items)
        if (item['item_key'] == 'V3_SETUP') item,
      for (final item in items)
        if (item['item_key'] == 'V3_DETAILS') item,
      for (final item in items)
        if ('${item['item_key']}'.startsWith('A') || item['item_key'] == 'D1') item,
    ];
    bool saved(Map<String, dynamic> item) => !_isDirty(item) &&
        draft.answers[item['item_key']]?['answer_state'] == 'ANSWERED';
    final required = ordered.where((item) => item['effective_required'] == true).toList();
    final answered = required.where(saved).length;
    final percent = required.isEmpty ? 0 : (answered * 100 / required.length).round();
    if (_guidedIndex >= ordered.length) _guidedIndex = ordered.length - 1;
    if (_guidedIndex < 0) _guidedIndex = 0;
    final item = ordered[_guidedIndex];
    final blocked = busy || _autoSaveInFlight || _dirtyCount() > 0;
    final canContinue = !blocked &&
        (item['effective_required'] != true || saved(item));
    final ready = !blocked && required.every(saved);
    return div(classes: 'm2-declaration', [
      div(classes: 'm2-declaration__main stack stack--md', [
        h2([Component.text('Tell us about your business')]),
        if (_guidedReviewing) ...[
          div(classes: 'asw-qcard', [
            h3([Component.text('Ready to submit')]),
            p([Component.text(ready
                ? 'All required answers are saved. Submit to prepare the research objectives.'
                : 'Some required answers are not yet saved. Return to the questions before submitting.')]),
            ActionButton('Return to questions', variant: 'secondary',
              onClick: blocked ? null : () => setState(() {
                final firstMissing = ordered.indexWhere((q) =>
                    q['effective_required'] == true && !saved(q));
                _guidedIndex = firstMissing < 0 ? 0 : firstMissing;
                _guidedReviewing = false;
              })),
          ]),
          if (ready) _stage2ActionSection(),
        ] else ...[
          div(classes: 'asw-qcard', [
            _itemEditor(draft, item, _guidedIndex, ordered.length),
            div(classes: 'asw-qcard__footer', [
              ActionButton('Previous', variant: 'secondary',
                onClick: blocked || _guidedIndex == 0 ? null :
                    () => setState(() => _guidedIndex--)),
              ActionButton(_guidedIndex == ordered.length - 1 ? 'Finish questions' : 'Continue',
                icon: 'arrow_forward', onClick: canContinue ? () => setState(() {
                  if (_guidedIndex == ordered.length - 1) {
                    _guidedReviewing = true;
                  } else {
                    _guidedIndex++;
                  }
                }) : null),
            ]),
          ]),
        ],
      ]),
      aside(classes: 'm2-declaration__rail stack stack--md', [
        div(classes: 'panel', [
          h3([Component.text('Your progress')]),
          p(classes: 'm2-declaration__percent', [Component.text('$percent%')]),
          div(classes: 'm2-declaration__progress', attributes: {
            'role': 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100',
            'aria-valuenow': '$percent', 'aria-label': 'Saved required answers',
          }, [div(styles: Styles(width: Unit.percent(percent.toDouble())), const [])]),
          p([Component.text('$answered of ${required.length} required answers saved')]),
          p(classes: 'small asw-muted', [Component.text(_m2StatusLabel())]),
          ActionButton('Review from first question', variant: 'secondary',
            onClick: blocked ? null : () => setState(() {
              _guidedIndex = 0;
              _guidedReviewing = false;
            })),
          _saveBar(),
          p(classes: 'small asw-muted', [Component.text(
              'Your answers are saved automatically. You can pause and return later.')]),
        ]),
      ]),
    ]);
  }

  /// The single Stage 2 action, whose label is the next thing it will do.
  ///
  /// No concept preview, no review summary, no AI-processing permission and no
  /// separate confirm button are mounted here. The one action performs the
  /// review and the confirmation server-side, then opens Stage 3 only after the
  /// persisted context has been verified. When the declaration is already
  /// confirmed and current it becomes a write-free "Continue" instead, so a
  /// second click can never write a second snapshot.
  ///
  /// The AI-processing permission is deliberately *not* offered beside this
  /// button. Clicking submit is a declaration about business answers, not
  /// authorisation to send them to an external model, and a checkbox here made
  /// the two look like one act. The permission is requested where the external
  /// call actually happens — the Stage 3/4 generation action, which has its own
  /// single-use consent grant route (`POST …/qg-consents`).
  Component _stage2ActionSection() {
    final draft = _draft;
    if (draft == null) return div(const []);
    final action = _stage2Action;
    // The disabled state is the duplicate-submission protection: while a submit
    // or an autosave is in flight the button cannot be pressed again.
    final blocked = busy || _autoSaveInFlight;
    return ActionButton(
      switch (action) {
        _Stage2Action.confirm => 'Submit & Continue to Stage 3',
        _Stage2Action.reconfirm => 'Reconfirm & Continue to Stage 3',
        _Stage2Action.continueToObjectives => 'Continue to Stage 3',
      },
      icon: action == _Stage2Action.continueToObjectives ? 'verified' : null,
      onClick: blocked
          ? null
          : action == _Stage2Action.continueToObjectives
          ? _continueToObjectives
          : _submitStage2,
    );
  }

  /// The M2 record's own status, independent of the five marketplace stages.
  String _m2StatusLabel() {
    final draft = _draft;
    if (draft == null) return 'Not started';
    final assessment = (draft.data['assessment'] as Map?) ?? const {};
    final confirmed = assessment['confirmed_revision'];
    if ((confirmed != null && confirmed == draft.revision) ||
        _confirmation?['assessment_revision'] == draft.revision)
      return 'Confirmed';
    final missing = draft.items
        .where(
          (item) =>
              item['effective_required'] == true &&
              (draft.answers[item['item_key']]?['answer_state']) != 'ANSWERED',
        )
        .length;
    if (missing == 0) {
      // One action now serves both instruments, so the status says the same
      // thing for both: the next press confirms, it does not "submit".
      return 'Required answers complete — ready to confirm';
    }
    return 'Draft in progress — $missing required answer(s) outstanding';
  }

  /// The Assessment tab's persistent action area.
  ///
  /// Saving here writes every changed answer through the existing revision API.
  /// It is explicitly **not** confirmation: no review event, no snapshot, no
  /// downstream stage is started.
  Component _saveBar() => div(classes: 'actions-row', [
    // Automatic persistence is the default in the embedded assessment flow.
    // This status never claims success while a request is pending or failed.
    p(classes: 'small asw-muted', [
      Component.text(
        error != null
            ? 'Autosave needs attention — see the error below.'
            : busy || _autoSaveInFlight
            ? 'Saving answers…'
            : _dirtyCount() > 0
            ? 'Changes waiting to save…'
            : 'Draft up to date',
      ),
    ]),
    ActionButton(
      'Pause for now',
      icon: 'save',
      variant: 'secondary',
      onClick: busy || _autoSaveInFlight ? null : _pauseForNow,
    ),
    if (_pauseReady)
      a(href: '/entrepreneur/assessments', classes: 'sr-button', [
        Component.text('Return to assessments'),
      ]),
  ]);

  int _dirtyCount() {
    final draft = _draft;
    if (draft == null) return 0;
    return draft.items.where(_isDirty).length;
  }

  /// Persist every changed answer, one revision at a time.
  ///
  /// Deliberately not a batch: the existing contract is one answer per request
  /// with an optimistic revision check, and inventing a multi-answer endpoint
  /// would be a new contract. Failures are reported individually and nothing is
  /// ever rolled back silently — the revision that succeeded stays saved.
  Future<void> _saveAllDirty() async {
    if (!_isRestoredV3 || _draft == null || busy) return;
    // Item keys sort in dependency order (M2V1-04 before 05, 09 before 10 before
    // 11), so a parent is always written before the child that depends on it.
    final dirtyKeys = [
      for (final item in _draft!.items)
        if (_isDirty(item)) item['item_key'] as String,
    ]..sort();
    if (dirtyKeys.isEmpty) {
      setState(() {
        error = null;
        notice = 'No changes to save.';
      });
      component.onAnswerSaved?.call();
      return;
    }
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    var saved = 0;
    final failed = <String>[];
    final failureMessages = <String>[];
    final skipped = <String>[];
    for (final key in dirtyKeys) {
      Map<String, dynamic>? fresh;
      for (final candidate in _draft!.items) {
        if (candidate['item_key'] == key) {
          fresh = candidate;
          break;
        }
      }
      if (fresh == null) continue;
      final state = _editorState[key] ?? 'ANSWERED';
      // An earlier save in this same round may have changed the parent and made
      // this item inapplicable. Submitting the stale value would be rejected.
      if (state == 'ANSWERED' && !_applicable(fresh)) {
        skipped.add(key);
        continue;
      }
      final value = _editorValue(fresh, state);
      try {
        final updated = await AppLocator.m2.save(
          _draft!,
          key,
          state,
          value,
          marketplaceAssessmentId: component.marketplaceAssessmentId,
        );
        if (!mounted) return;
        _draft = updated;
        _confirmation = null;
        saved++;
      } catch (failure) {
        failed.add(key);
        if (failure is AppFailure) {
          final code = failure.backendCode;
          final guidance = code == 'REVISION_CONFLICT'
              ? 'Refresh your assessment.'
              : failure.userMessage;
          failureMessages.add('$guidance${code == null ? '' : ' ($code)'}');
        } else {
          failureMessages.add('The answer could not be verified.');
        }
      }
    }
    if (!mounted) return;
    setState(() {
      if (_draft != null) {
        // An edit made while a network save was in flight must not be lost
        // when the authoritative response re-seeds the editor.
        final changedAfterRequest = {
          for (final item in _draft!.items)
            if (_isDirty(item)) item['item_key'] as String,
        };
        _seedEditors(
          _draft!,
          preserve: {...failed, ...skipped, ...changedAfterRequest},
        );
      }
      busy = false;
      if (failed.isEmpty && skipped.isEmpty) {
        notice = 'Assessment draft saved successfully.';
      } else if (failed.isEmpty) {
        notice =
            'Assessment draft saved. ${skipped.length} answer(s) no longer '
            'apply and were left unchanged.';
      } else {
        error =
            'Draft partially saved: $saved stored, ${failed.length} not '
            'stored (${failed.join(', ')}). Your edits for those questions are '
            'kept. ${failureMessages.toSet().join(' ')}';
      }
    });
    if (_dirtyCount() == 0) component.onAnswerSaved?.call();
  }

  /// DEF-11 unbound state.
  ///
  /// Deliberately contains **no** questionnaire and **no** save control. The
  /// directive requires that an assessment without a verified M2 link shows a
  /// clear message rather than an editable instrument — showing one would let
  /// an entrepreneur answer into a record that does not belong to this
  /// assessment.
  Component _unboundNotice() => div(classes: 'bdj-empty', [
    p(classes: 'bdj-empty__title', [
      Component.text(
        'This assessment is not linked to an M2 research assessment',
      ),
    ]),
    p(classes: 'bdj-empty__body', [
      Component.text(
        'No verified link exists between this location assessment and an M2 '
        'business-declaration record, so no questionnaire is shown and no '
        'answer can be saved here. The panel will not borrow another '
        'assessment\'s answers.',
      ),
    ]),
    p(classes: 'bdj-empty__body', [
      Component.text(
        'Existing M2 assessments are untouched. This page will show the '
        'questionnaire once a verified link exists; until then no answer can '
        'be written from here.',
      ),
    ]),
  ]);
}

/// Reconcile a Restored V3 `V3_DETAILS` answer after the service formats change.
///
/// Of all the offer fields only `fulfil` can become incompatible: the frozen
/// engine requires it to be one of the declared `services`. Features are
/// independent context, and product / portion / price / charges remain valid
/// while a compatible service format still exists. Clearing the whole offer on
/// every service tick silently destroyed answers the owner had just entered
/// and left O03 permanently held.
///
/// When `fulfil` really is invalidated the offer can no longer satisfy
/// `exactReady()`, so `exact` returns to NO and must be re-declared; we never
/// guess a replacement service format. The input map is never mutated.
Map<String, dynamic> reconcileV3OfferAfterServiceChange(
  Map<String, dynamic> values,
) {
  final chosen = values['services'];
  final fulfil = values['fulfil'];
  final stillValid = fulfil is String &&
      fulfil.isNotEmpty &&
      chosen is List &&
      chosen.map((e) => '$e').contains(fulfil);
  if (fulfil is String && !stillValid) {
    final next = Map<String, dynamic>.from(values)..remove('fulfil');
    next['exact'] = 'NO';
    return next;
  }
  return values;
}

/// What the single Stage 2 primary action will do when pressed.
///
/// The label is derived from this, never stored: the state is a function of the
/// saved revision, the persisted confirmation and whether any answer is dirty,
/// so the button cannot drift out of step with the declaration it describes.
enum _Stage2Action {
  /// No confirmation exists for this assessment at all.
  confirm,

  /// A confirmation exists but does not cover the saved answers — it was made
  /// at an earlier revision, or an answer was edited after it was made.
  reconfirm,

  /// The saved answers are confirmed and nothing is unsaved. Pressing this
  /// only re-verifies the persisted context and opens Stage 3; it writes
  /// nothing, so it is safe to press twice.
  continueToObjectives,
}
