import 'dart:async';
import 'dart:convert';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';
import 'dart:math';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_collection_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_questionnaire.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_publication_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/fixed_objectives.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_design_cards.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_routing_card.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// Step 5 of the location-assessment workspace: the composed questionnaire.
///
/// **What this screen shows.** The real composed document for this assessment,
/// retrieved from `GET /assessments/{m2_id}/stage5/composed-questionnaire`:
/// the 13 governed core questions with the server's substitution applied, every
/// additional question that already carries an owner approval, the objective
/// each one is bound to, the owner's own intended answer as entrepreneur-only
/// metadata, and an explicit statement of what is still unresolved.
///
/// **What it does not do.** It retrieves; it never composes, approves or
/// regenerates. There is no per-question control on the fixed core, because the
/// fixed core is not individually reviewable — what it needs is a scientific
/// approval recorded elsewhere. The Publish control is rendered **disabled**
/// with the server's blockers beside it: publication and customer fielding are
/// separate decisions that this document cannot make.
///
/// **States are kept apart.** "Your declaration moved" (stale) is not "the
/// service is down" (error) and neither is "no additional question is eligible"
/// (a valid, fully explained document). An empty Section B is always explained
/// by requirement and exclusion codes rather than by a blank list.
///
/// Not `@client`: it is mounted inside the `@client` workspace page, and the
/// `@client` codegen rejects components with custom model parameters. Its
/// interactivity is ordinary component state on the client bundle.
class CustomerQuestionnaireStep5 extends StatefulComponent {
  /// The marketplace assessment this checkpoint belongs to. Shown so the
  /// document cannot be mistaken for a different assessment's questionnaire.
  final String assessmentId;

  /// A directly known M2 assessment id. When empty the component resolves the
  /// marketplace→M2 link itself, which is the normal Stage 5 path.
  final String m2AssessmentId;

  /// The governed composed-questionnaire transport. Defaults to the real
  /// authenticated client; a component test substitutes a recorded document.
  final Stage5ComposedPort api;

  /// The publication transport. Defaults to the real authenticated client; a
  /// component test substitutes a recorded report.
  ///
  /// Publication is a distinct operation with its own database principal
  /// (`p1_cq_publisher`), so it is a separate port rather than a method on
  /// [api]: the composed read runs as the M2 runtime and must not acquire the
  /// ability to mint the instrument it renders.
  final Stage5PublicationPort publication;

  /// The collection transport: the authoritative respondent target, the
  /// progress derived from persisted records, and End Collection.
  ///
  /// A separate port for the same reason publication is one: configuring a
  /// collection and ending it are different acts from publishing the
  /// instrument, and they run as a different principal.
  final Stage5CollectionPort collection;

  /// Returns to Stage 4. Null when the caller cannot navigate.
  final void Function()? onBack;

  /// True while a stage write is in flight. Disables the reload control.
  final bool busy;

  const CustomerQuestionnaireStep5({
    super.key,
    required this.assessmentId,
    this.m2AssessmentId = '',
    this.api = const Stage5ComposedApi(),
    this.publication = const Stage5PublicationApi(),
    this.collection = const Stage5CollectionApi(),
    this.onBack,
    this.busy = false,
  });

  @override
  State<CustomerQuestionnaireStep5> createState() =>
      _CustomerQuestionnaireStep5State();
}

/// Which of the mutually exclusive states the panel is in.
enum _Phase { loading, ready, stale, blocked, failed }

class _CustomerQuestionnaireStep5State
    extends State<CustomerQuestionnaireStep5> {
  _Phase _phase = _Phase.loading;
  ComposedQuestionnaire? _document;

  /// Announces a persisted publication or collection change.
  ///
  /// This panel publishes and does not subscribe: it holds the reader's
  /// in-progress target draft, and reloading it on an unrelated change would
  /// discard it. Announcing is what lets the workspace's stage rail and the
  /// report gate learn that an instrument was published.
  void _announce(String reason) {
    final id = component.assessmentId;
    if (id.isEmpty) return;
    AssessmentChangeBus.instance.notify(id, reason: reason);
  }

  /// The server's own refusal sentence or failure message, rendered verbatim.
  String? _message;

  /// The machine-readable code behind [_message], when there was one. Shown as
  /// a quiet monospace tag so a reader can quote it, never used as wording.
  String? _code;

  /// Expanded rows of the fixed-core table, by item id.
  final Set<String> _expanded = <String>{};

  /// Which of the three preserved views is on screen:
  /// `list` | `routing` | `details`.
  String _tab = 'list';

  /// Respondent preview dialog.
  bool _previewOpen = false;
  int _previewIndex = 0;

  // -- publication (DD-096) --------------------------------------------------
  //
  // The resolved M2 assessment id, which is what the publication routes take.
  // Kept so the publish control does not have to re-resolve the link.
  String? _m2Id;
  int? _confirmedDesignRevision;
  Future<void> _confirmIndependent(AdaptiveDesign design) async {
    final id = _m2Id;
    final revision = _confirmedDesignRevision;
    if (id == null || revision == null) return;
    try {
      await AppLocator.routingDesign.confirmIndependent(id, design, revision);
      if (!mounted) return;
      await _loadDesigns(id, _loadRequest);
      _announce('stage5-independent-adopted');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _designsNote = 'Adoption refused: $error');
    }
  }

  // The server's own answer to "what would publishing do", read as the
  // publication principal. Null means "not asked yet", which is different from
  // "asked and refused" and is never rendered as the latter.
  PublicationReport? _publication;
  Map<String, dynamic>? _fielding;
  bool _fieldingAcknowledged = false, _fieldingBusy = false;
  String? _fieldingError;
  String _privacyDraftText = '{}';
  String? _privacyDraftNote;
  Future<void> _privacyDraft({bool save = false}) async {
    final id = _m2Id, cid = _publication?.campaignId;
    if (id == null || cid == null) return;
    try {
      final r = await WebAuth.requestDetailed(
        '/api/v1/cq/assessments/$id/campaigns/$cid/privacy-draft',
        method: save ? 'POST' : 'GET',
        body: save ? {'terms': jsonDecode(_privacyDraftText)} : null,
      );
      if (!mounted) return;
      setState(() {
        if (r['ok'] == true) {
          _privacyDraftText = const JsonEncoder.withIndent(
            '  ',
          ).convert((r['body'] as Map)['terms']);
          _privacyDraftNote =
              'Proposed terms saved. Pending institutional approval; response collection is not authorized.';
        } else {
          _privacyDraftNote = 'Draft operation refused: ${r['code']}';
        }
      });
      if (save) await _loadFielding();
    } catch (_) {
      if (mounted)
        setState(
          () => _privacyDraftNote =
              'Enter valid JSON policy terms. Draft was not saved.',
        );
    }
  }

  Future<void> _loadFielding() async {
    final id = _m2Id, cid = _publication?.campaignId;
    if (id == null || cid == null) return;
    await _privacyDraft();
    final r = await const Stage5FieldingApi().read(id, cid);
    if (!mounted || id != _m2Id || cid != _publication?.campaignId) return;
    setState(() {
      _fielding = r.ok ? r.value : null;
      _fieldingAcknowledged = false;
      _fieldingError = r.ok
          ? null
          : '${r.failure?.code}: ${r.failure?.message}';
    });
  }

  Future<void> _decideFielding(bool authorize) async {
    final id = _m2Id, report = _publication;
    if (id == null || report?.campaignId == null || _fieldingBusy) return;
    if (authorize &&
        (!_fieldingAcknowledged ||
            _fielding?['fielding_ready_for_owner_approval'] != true))
      return;
    setState(() {
      _fieldingBusy = true;
      _fieldingError = null;
    });
    try {
      final r = await const Stage5FieldingApi().decide(
        id,
        report!.campaignId!,
        manifestHash: report.manifestHash,
        noticeHash:
            (_fielding?['privacy_notice'] as Map?)?['notice_hash'] as String?,
        authorize: authorize,
      );
      if (!mounted) return;
      if (!r.ok) {
        setState(
          () => _fieldingError = '${r.failure?.code}: ${r.failure?.message}',
        );
        return;
      }
      await _loadFielding();
      _announce(
        authorize ? 'stage5-fielding-authorized' : 'stage5-fielding-revoked',
      );
    } finally {
      if (mounted) setState(() => _fieldingBusy = false);
    }
  }

  Component _fieldingPanel() {
    final notice = (_fielding?['privacy_notice'] as Map?) ?? const {};
    final disclosures = (notice['disclosures'] as List?) ?? const [];
    final enabled = _fielding?['fielding_authorized'] == true;
    final ready = _fielding?['fielding_ready_for_owner_approval'] == true;
    final revoked =
        (_fielding?['latest_fielding_decision'] as Map?)?['action'] == 'REVOKE';
    return section(classes: 'cq-detail-box', [
      h3([Component.text('Customer participation authorization')]),
      details([
        summary([
          Component.text(
            'Configure proposed OD-08 privacy and retention terms',
          ),
        ]),
        p([
          Component.text(
            'Draft only — pending institutional approval. Edit the policy fields below. No decision reference or institutional approval is granted by saving.',
          ),
        ]),
        textarea(
          attributes: {
            'rows': '18',
            'aria-label': 'Proposed privacy policy terms',
          },
          events: events(
            onInput: (value) => _privacyDraftText = value?.toString() ?? '',
          ),
          [Component.text(_privacyDraftText)],
        ),
        button(
          attributes: {'type': 'button'},
          events: events(onClick: () => _privacyDraft(save: true)),
          [Component.text('Save proposed policy terms')],
        ),
        if (_privacyDraftNote != null) p([Component.text(_privacyDraftNote!)]),
        p([
          Component.text(
            'Collection duration is separate from retention. Optional collection_duration and collection_duration_unit (DAYS or MONTHS) must be explicitly supplied; no duration is inferred.',
          ),
        ]),
      ]),
      p([
        Component.text(
          _publication?.campaignId == null
              ? 'A published campaign is required.'
              : enabled
              ? 'Response collection enabled'
              : revoked
              ? 'Customer collection revoked. The published release is preserved.'
              : 'Response collection blocked',
        ),
      ]),
      if (_fieldingError != null)
        p(classes: 'cq-code', [Component.text(_fieldingError!)]),
      details([
        summary([Component.text('Review privacy and consent notice')]),
        p([
          Component.text(
            'Notice status: ${notice['approval_state'] ?? 'Not loaded'}. Policy version: ${notice['notice_hash'] ?? 'Unavailable'}',
          ),
        ]),
        for (final d in disclosures) ...[
          h4([Component.text('${d['id']} — ${d['status']}')]),
          p([
            Component.text(
              '${d['statement'] ?? 'Authorized wording is required.'}',
            ),
          ]),
        ],
        p([
          Component.text(
            'Retention must be configured and authorized by the privacy authority. This control does not author retention terms or approve the notice.',
          ),
        ]),
      ]),
      for (final code in (_fielding?['fielding_blockers'] as List?) ?? [])
        p(classes: 'cq-code', [Component.text('$code')]),
      if (!enabled) ...[
        label([
          input(
            type: InputType.checkbox,
            attributes: {
              if (_fieldingAcknowledged) 'checked': '',
              if (!ready || _fieldingBusy) 'disabled': '',
            },
            events: events(
              onChange: (_) => setState(
                () => _fieldingAcknowledged = !_fieldingAcknowledged,
              ),
            ),
          ),
          Component.text(
            'I approve releasing this exact questionnaire to eligible customers under the displayed authorized privacy and consent policy.',
          ),
        ]),
        button(
          attributes: {
            'type': 'button',
            if (!ready || !_fieldingAcknowledged || _fieldingBusy)
              'disabled': '',
          },
          events: events(onClick: () => _decideFielding(true)),
          [Component.text('Approve & Enable Customer Collection')],
        ),
        if (!ready)
          p(classes: 'cq-code', [
            Component.text(
              'Cannot enable collection: ${((_fielding?['fielding_blockers'] as List?) ?? ['Readiness not loaded']).join(', ')}. '
              'OD-08 requires authorized privacy wording, retention period and withdrawal/deletion rules from the designated privacy authority. '
              'Publishing or checking this box cannot approve those terms.',
            ),
          ])
        else if (!_fieldingAcknowledged)
          p([
            Component.text(
              'Check the owner approval box to enable this action.',
            ),
          ]),
        if (_fieldingBusy)
          p([Component.text('An authorization request is in progress.')]),
      ],
      if (enabled)
        button(
          attributes: {'type': 'button', if (_fieldingBusy) 'disabled': ''},
          events: events(onClick: () => _decideFielding(false)),
          [Component.text('Revoke Customer Collection')],
        ),
      button(
        attributes: {'type': 'button', if (_fieldingBusy) 'disabled': ''},
        events: events(onClick: _loadFielding),
        [Component.text('Refresh authorization status')],
      ),
      p([
        Component.text(
          'Respondents must give their own consent before answering. Approval to collect responses does not authorize customer response analysis or report inclusion.',
        ),
      ]),
    ]);
  }

  /// True while a publish request is in flight.
  bool _publishing = false;

  /// Outcome of the last publish attempt. Kept apart from [_message] on
  /// purpose: a publish refusal is a property of the document's readiness, not
  /// a failure to load it, and must not blank the questionnaire.
  String? _publishNote;
  String? _publishCode;

  /// The HTTP status behind [_publishCode], so a refusal can be classified as a
  /// document problem or a deployment problem without parsing the sentence.
  int? _publishStatus;

  /// Why the last publication read or publish was refused, as the screen says
  /// it. Derived from the server's code and status, never asserted locally.
  PublicationBlock _publishBlock = PublicationBlock.unknown;

  /// Whether the excluded candidates are listed with their rejected wording.
  ///
  /// Starts true: the owner asked to see which questions were rejected, so the
  /// detail is on screen until they put it away. Purely presentational — it
  /// changes no verdict and no request.
  bool _showExcluded = true;

  // -- candidate target (fielding plan) --------------------------------------
  //
  // How many candidates the entrepreneur intends to field this questionnaire
  // to. It is their own planning figure, never a count of responses the server
  // has collected.
  //
  // It is **not** a publication gate. It used to be, and because the figure
  // lived only in this component's state it made the publish control look
  // broken for anyone who had not typed a number -- while the number itself
  // reached no server and changed nothing about the instrument. Publication
  // readiness is now the server's answer (see [_publication]); the target
  // remains as a planning note. Null means "not set yet", which is different
  // from zero and is never rendered as zero.
  int? _candidateTarget;

  /// The value the slider and number box are showing but that has not been
  /// committed with "Set" yet.
  int _candidateDraft = 100;

  // -- adaptive routing (what is in force) -----------------------------------

  /// Reads the review queue and the rules in force for this assessment.
  ///
  /// Two owner-scoped reads, combined into the six figures the card shows. A
  /// failure sets the note rather than zeroing the figures: "we could not read
  /// this" and "there is nothing" are different claims, and the card must not
  /// make the second one on the strength of the first.
  Future<void> _loadRouting(String m2Id, int request) async {
    try {
      final summary = await AppLocator.routingDesign.summary(m2Id);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _routing = summary;
        _routingNote = null;
      });
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _routing = RoutingDesignSummary.unread;
        _routingNote = 'Adaptive routing could not be read: $error';
      });
    }
  }

  /// Reads the individual design cards.
  ///
  /// A separate read from the summary, and a separate failure: the card list can
  /// be unreadable while the counts are fine, and the section then states the
  /// reason rather than showing an empty list that reads as "no design exists".
  Future<void> _loadDesigns(String m2Id, int request) async {
    try {
      final designs = await AppLocator.routingDesign.designs(m2Id);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _designs = designs;
        _designsNote = null;
      });
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _designs = const [];
        _designsNote = 'Adaptive design could not be read: $error';
      });
    }
  }

  Map<String, dynamic>? _executionContract;
  String? _executionContractError;
  bool _executionApproval = false;
  bool _executionSaving = false;

  Future<void> _adoptExecutionPolicy() async {
    final draft = _executionContract?['prepared_policy'];
    final revision = _confirmedDesignRevision;
    final id = _m2Id;
    if (!_executionApproval ||
        _executionSaving ||
        draft is! Map ||
        revision == null ||
        id == null)
      return;
    setState(() => _executionSaving = true);
    try {
      await AppLocator.routingDesign.adoptExecutionPolicy(
        id,
        revision,
        draft['manifest_sha256'] as String,
      );
      _announce('execution_policy_adopted');
      await _load();
    } on Object catch (error) {
      if (mounted)
        setState(
          () => _executionContractError =
              'Execution policy was not adopted: $error',
        );
    } finally {
      if (mounted)
        setState(() {
          _executionSaving = false;
          _executionApproval = false;
        });
    }
  }

  Future<void> _loadExecutionContract(
    String m2Id,
    int revision,
    int request,
  ) async {
    try {
      final status = await AppLocator.routingDesign.executionContract(
        m2Id,
        revision,
      );
      if (!mounted || request != _loadRequest) return;
      setState(() {
        if ((_executionContract?['prepared_policy']
                as Map?)?['manifest_sha256'] !=
            (status['prepared_policy'] as Map?)?['manifest_sha256'])
          _executionApproval = false;
        _executionContract = status;
        _executionContractError = null;
      });
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _executionContract = null;
        _executionContractError =
            'Execution policy status could not be read: $error';
      });
    }
  }

  // -- collection (authoritative target, progress, lifecycle) ----------------
  //
  // Read from the server, never computed here. `_candidateTarget` above is now a
  // *view* of `_collection.respondentTarget`; it survives a reload because the
  // figure is persisted, and it is no longer possible for the screen to show a
  // target the server does not hold.
  CollectionSnapshot? _collection;
  String? _collectionNote;

  /// Adaptive routing for this assessment. Independent of the composition, like
  /// the collection read: a questionnaire can be composed and blocked while
  /// routing is readable, and the card must say what it knows either way.
  RoutingDesignSummary _routing = RoutingDesignSummary.unread;
  String? _routingNote;

  /// The individual design cards. Separate from [_routing] because they answer a
  /// different question — "what are the designs and why" rather than "how many
  /// are in force" — and either read may fail without the other being wrong.
  List<AdaptiveDesign> _designs = const [];
  String? _designsNote;

  bool _collectionBusy = false;

  // -- business context (BCB) ------------------------------------------------
  //
  // Resolved because the questionnaire is composed against a *confirmed*
  // declaration whose business context is what the research questions are
  // supposed to describe. It is reported, not enforced: the composed route
  // itself gates on the confirmation, so a BCB read failure must degrade the
  // provenance line rather than blank a document the server already composed.
  String _contextId = '';
  String _contextStatus = 'UNRESOLVED';
  bool _contextSourceCurrent = false;
  String? _contextError;

  /// Guards the asynchronous read against a newer one. Switching assessment
  /// while a request is in flight must not paint the previous assessment's
  /// questionnaire under the new heading.
  int _loadRequest = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateComponent(covariant CustomerQuestionnaireStep5 oldComponent) {
    super.didUpdateComponent(oldComponent);
    if (oldComponent.assessmentId != component.assessmentId ||
        oldComponent.m2AssessmentId != component.m2AssessmentId) {
      _expanded.clear();
      _previewOpen = false;
      _previewIndex = 0;
      _document = null;
      _load();
    }
  }

  /// Resolves the M2 binding, then retrieves the composed document.
  ///
  /// Every step can independently make the view wrong, so nothing is shown
  /// until the link, the draft revision and the current confirmation agree.
  Future<void> _load() async {
    final request = ++_loadRequest;
    setState(() {
      _phase = _Phase.loading;
      _document = null;
      _message = null;
      _code = null;
      _contextId = '';
      _contextStatus = 'UNRESOLVED';
      _contextSourceCurrent = false;
      _contextError = null;
      // Publication readiness belongs to the previous assessment until the new
      // one is read; keeping it would show one assessment's release id under
      // another assessment's heading.
      _m2Id = null;
      _publication = null;
      _fielding = null;
      _fieldingAcknowledged = false;
      _fieldingError = null;
      _publishNote = null;
      _publishCode = null;
      // Same reasoning for the collection: a target and a progress count belong
      // to one campaign and must not be carried across a reload.
      _collection = null;
      _collectionNote = null;
      // Routing belongs to one assessment too: carrying it across a reload would
      // show one assessment's adopted rules under another assessment's heading.
      _routing = RoutingDesignSummary.unread;
      _routingNote = null;
      _designs = const [];
      _designsNote = null;
      _candidateTarget = null;
    });

    try {
      final String m2Id;
      if (component.m2AssessmentId.isNotEmpty) {
        m2Id = component.m2AssessmentId;
      } else {
        final linked = await AppLocator.m2.linkForMarketplace(
          component.assessmentId,
        );
        final linkedId = linked?['m2_assessment_id'];
        if (linkedId is! String || linkedId.isEmpty) {
          _block(
            'No M2 research record is linked to this assessment, so there is no '
            'composed questionnaire to retrieve. Complete the business '
            'declaration in Stage 2 first.',
          );
          return;
        }
        m2Id = linkedId;
      }

      final draft = await AppLocator.m2.read(m2Id);
      if (!mounted || request != _loadRequest) return;
      _m2Id = m2Id;
      _confirmedDesignRevision = draft.revision;

      // Collection state is INDEPENDENT of the composed document. A campaign can
      // be open, ended or absent while composition is stale, blocked or failed,
      // and the reader still needs to see the target, the progress and whether
      // collection is closed. So it starts here, before the composition gate,
      // and is deliberately not awaited: every early return below (stale
      // declaration, unreadable assessment, revision mismatch) would otherwise
      // leave the card stuck on "Reading collection state from the server",
      // which reads as a hang rather than as the real answer.
      unawaited(_loadCollection(m2Id, request));
      // Routing is equally independent of composition, and equally worth
      // reading before the composition gate: a stale declaration must not
      // hide what is in force.
      unawaited(_loadRouting(m2Id, request));
      // The design cards are a third independent read. They are the section the
      // report is actually about, so they must not wait on composition either.
      unawaited(_loadDesigns(m2Id, request));
      _executionContract = null;
      _executionContractError = null;
      unawaited(_loadExecutionContract(m2Id, draft.revision, request));

      final confirmation = await AppLocator.m2.currentConfirmation(m2Id);
      if (!mounted || request != _loadRequest) return;
      final confirmationId = confirmation?['id'];
      if (confirmation == null ||
          confirmation['assessment_revision'] != draft.revision ||
          confirmationId is! String ||
          confirmationId.isEmpty) {
        _stale(
          'Your business declaration has moved since it was confirmed '
          '(revision ${draft.revision}). The questionnaire is composed against a '
          'confirmed revision, so nothing is shown until you confirm the current '
          'declaration again in Stage 2.',
        );
        return;
      }

      // Business context for this confirmation. Non-fatal by design: the
      // composed route does not require it, so a failure here must not hide a
      // document the server already composed. It is reported in the summary and
      // in the routing view instead.
      try {
        final status = await AppLocator.m2.contextStatus(
          m2Id,
          confirmationId,
          draft.revision,
        );
        if (!mounted || request != _loadRequest) return;
        final contextId = status['context_id'];
        _contextId = contextId is String ? contextId : '';
        _contextStatus = status['status'] as String? ?? 'UNKNOWN';
        _contextSourceCurrent = status['source_is_current'] == true;
      } on Object catch (error) {
        if (!mounted || request != _loadRequest) return;
        _contextStatus = 'UNRESOLVED';
        _contextError = '$error';
      }

      final result = await component.api.read(
        assessmentId: m2Id,
        expectedRevision: draft.revision,
        confirmationId: confirmationId,
      );
      if (!mounted || request != _loadRequest) return;

      if (!result.ok) {
        final failure = result.failure!;
        if (isStaleComposedSource(failure.code)) {
          _stale(
            'The questionnaire was composed against an earlier revision of your '
            'declaration. Re-read the current confirmation to see the '
            'questionnaire for revision ${draft.revision}.',
          );
        } else if (isUnreadableAssessment(failure.code)) {
          _block(
            'This assessment\'s questionnaire could not be read by this account. '
            'It is not shown rather than shown empty.',
          );
        } else {
          _fail(failure.message, failure.code);
        }
        return;
      }

      final document = result.value!;
      // The server echoes the binding it composed against. A mismatch means the
      // payload belongs to another assessment or revision, which must never be
      // rendered under this heading.
      if (document.assessmentId != m2Id ||
          document.assessmentRevision != draft.revision) {
        _fail(
          'The server returned a questionnaire composed for a different '
          'assessment or revision, so it was not shown.',
          null,
        );
        return;
      }

      setState(() {
        _document = document;
        _phase = _Phase.ready;
      });

      // Publication readiness, asked after the document is shown rather than
      // before: the questionnaire is the reason the reader is here, and a
      // publication service that is down must not hide it. The failure is
      // recorded on the publish card only.
      await _loadPublication(m2Id, request);

      // Collection state was already requested before the composition gate (see
      // above), so there is nothing to do here. Re-reading it would only risk
      // overwriting a newer answer with an older one.
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      _fail('The questionnaire could not be retrieved: $error', null);
    }
  }

  void _stale(String message) {
    if (!mounted) return;
    setState(() {
      _phase = _Phase.stale;
      _message = message;
      _code = null;
      _document = null;
    });
  }

  void _block(String message) {
    if (!mounted) return;
    setState(() {
      _phase = _Phase.blocked;
      _message = message;
      _code = null;
      _document = null;
    });
  }

  void _fail(String message, String? code) {
    if (!mounted) return;
    setState(() {
      _phase = _Phase.failed;
      _message = message;
      _code = code;
      _document = null;
    });
  }

  List<ComposedItem> get _items => _document?.items ?? const <ComposedItem>[];

  @override
  Component build(BuildContext context) {
    return div(classes: 'cq5', [
      section(
        attributes: const {'aria-label': 'Customer questionnaire review'},
        [
          _heading(),
          _metaStrip(),
          div(classes: 'cqr-layout', [
            div(classes: 'cqr-main', [_mainCard()]),
            _aside(),
          ]),
        ],
      ),
      if (_previewOpen && _items.isNotEmpty) _previewDialog(),
    ]);
  }

  /// One header: the stage, the object, and the one thing this page cannot do.
  ///
  /// The previous layout opened with an icon block, an eyebrow, an `h2` and a
  /// paragraph, and then repeated all four in the panel head underneath. The
  /// second copy is gone; nothing it said was lost, because the composition
  /// facts it described now live in the meta strip and the footer.
  Component _heading() => div(classes: 'cqr-head', [
    div(classes: 'cqr-head__main', [
      span(classes: 'cqr-head__icon', [Icon('assignment', size: 'lg')]),
      div([
        div(classes: 'cqr-head__eyebrow', [Component.text('Step 5 of 5')]),
        h2([Component.text(stageHeading('assessment_report'))]),
        p(classes: 'cqr-head__sub', [Component.text(_headerLine(_document))]),
      ]),
    ]),
    button(
      classes: 'cqr-head__act',
      attributes: {'type': 'button', if (_items.isEmpty) 'disabled': ''},
      events: events(
        onClick: _items.isEmpty
            ? null
            : () => setState(() {
                _previewIndex = 0;
                _previewOpen = true;
              }),
      ),
      [Icon('visibility', size: 'sm'), Component.text('Preview as Respondent')],
    ),
  ]);

  /// States the count and the revision when there is a document, and states the
  /// absence when there is not. Never a zero standing in for "not loaded".
  ///
  /// DD-096: this page publishes the instrument. Saying it "cannot publish the
  /// questionnaire" above a working Publish button was the last surviving
  /// sentence from the hard-disabled version. Collecting answers is still not
  /// this page's job, and publishing still does not start fielding.
  String _headerLine(ComposedQuestionnaire? document) {
    if (document == null) {
      return 'Your questionnaire will appear here once it has loaded.';
    }
    return 'Your questionnaire contains ${document.totalCount} questions. '
        'Publishing finalizes this version but does not start collecting '
        'responses.';
  }

  /// The five composition facts, as one strip beside the document they describe.
  ///
  /// This replaces the seven-row summary list that used to sit in the rail. A
  /// summary of the document is a property of the document, not a decision, so
  /// it belongs next to the questions rather than in the column that holds the
  /// publication gate.
  Component _metaStrip() {
    final document = _document;

    // Objective coverage is counted from the objective identities the composed
    // document actually records, not from a fixture's six rows. The mirror of
    // the six fixed objectives is only the *scope* the server may admit into;
    // it is not evidence that any of them was.
    final mapped = <String>{
      for (final item in document?.items ?? const <ComposedItem>[])
        if (item.objectiveId != null && item.objectiveId!.trim().isNotEmpty)
          item.objectiveId!,
    };
    final admitted = document?.admittedObjectiveCount ?? 0;
    final covered = mapped.length < admitted ? admitted : mapped.length;

    final approved =
        (document?.approvedFixedCoreCount ?? 0) +
        (document?.approvedAdditionalCount ?? 0);
    final total = document?.totalCount ?? 0;

    final routingLabel = _routing.unknown
        ? 'Unread'
        : _routing.hasAdoptedRule
        ? '${_routing.adoptedInForce} in force'
        : _routing.proposed > 0
        ? '${_routing.proposed} proposed'
        : 'None adopted';

    return div(
      classes: 'cqr-meta',
      attributes: const {'aria-label': 'Questionnaire summary'},
      [
        _metaCell(
          'Question pool',
          document == null ? '—' : '$total',
          sub: document == null
              ? 'not composed yet'
              : '${document.fixedCoreCount} baseline + '
                    '${document.additionalCount} additional',
        ),
        _metaCell(
          'Authorized',
          document == null ? '—' : '$approved / $total',
          sub: document == null
              ? 'readiness not loaded'
              : 'server-recorded approvals',
        ),
        _metaCell(
          'Objective coverage',
          document == null ? '—' : '$covered',
          sub: document == null
              ? 'no composed document'
              : '$admitted admitted · ${mapped.length} mapped',
        ),
        _metaCell(
          'Routing status',
          routingLabel,
          sub: _routing.unknown
              ? (_routingNote ?? 'not read')
              : '${_routing.questionsAffected.length} question(s) affected',
          tone: _routing.unknown
              ? 'warn'
              : (_routing.hasAdoptedRule ? 'ok' : null),
        ),
      ],
    );
  }

  Component _metaCell(
    String label,
    String value, {
    String? sub,
    String? tone,
  }) => div(classes: 'cqr-meta__cell', [
    div(classes: 'cqr-meta__k', [Component.text(label)]),
    div(classes: 'cqr-meta__v${tone == null ? '' : ' cqr-meta__v--$tone'}', [
      Component.text(value),
    ]),
    if (sub != null) div(classes: 'cqr-meta__sub', [Component.text(sub)]),
  ]);

  /// The main column: view tabs, the document's own verdicts, then the view.
  Component _mainCard() {
    final document = _document;
    return section(classes: 'cqr-card', [_tabs(), ..._body(), _foot(document)]);
  }

  Component _tabs() => div(
    classes: 'cqr-tabs',
    attributes: const {'role': 'tablist', 'aria-label': 'Questionnaire views'},
    [
      _tabButton('list', 'Questionnaire', _items.length),
      _tabButton('routing', 'Adaptive Rules', null),
      _tabButton('coverage', 'Coverage', null),
      span(classes: 'cqr-tabs__end', [
        Component.text('Read-only · wording as composed'),
      ]),
    ],
  );

  /// One view tab. Underlined rather than boxed: three bordered buttons above
  /// the first question read as three actions, and only one of them changes the
  /// page.
  Component _tabButton(String key, String label, int? count) {
    final on = _tab == key;
    return button(
      classes: 'cqr-tab${on ? ' is-active' : ''}',
      attributes: {
        'type': 'button',
        'role': 'tab',
        'id': 'cq5-tab-$key',
        'aria-controls': 'cq5-view-$key',
        'aria-selected': on.toString(),
        'tabindex': on ? '0' : '-1',
      },
      events: events(onClick: () => setState(() => _tab = key)),
      [
        Component.text(label),
        if (count != null)
          span(classes: 'cqr-tab__n', [Component.text('$count')]),
      ],
    );
  }

  /// The one honesty statement this page makes, said once.
  Component _foot(ComposedQuestionnaire? document) => div(classes: 'cqr-foot', [
    Icon('info', size: 'sm'),
    span([
      Component.text(
        document == null
            ? 'The questionnaire preview is not available yet.'
            : 'This is a questionnaire preview. No customer responses are '
                  'collected here.',
      ),
    ]),
  ]);

  // ------------------------------------------------------------------ body

  List<Component> _body() {
    switch (_phase) {
      case _Phase.loading:
        return [
          div(classes: 'cqr-pad', [
            div(
              classes: 'cq-blocked',
              attributes: const {'aria-busy': 'true'},
              [
                strong([Component.text('Composing the questionnaire…')]),
                p([
                  Component.text(
                    'Resolving your confirmed declaration and the composed '
                    'document. No questions are shown until both agree.',
                  ),
                ]),
              ],
            ),
          ]),
        ];
      case _Phase.stale:
        return [
          div(classes: 'cqr-pad', [
            _notice(
              title: 'Your declaration moved',
              message: _message,
              icon: 'history',
              actionLabel: 'Re-read questionnaire',
            ),
          ]),
        ];
      case _Phase.blocked:
        return [
          ..._designSection(),
          div(classes: 'cqr-pad', [
            _notice(
              title: 'Questionnaire not available for this assessment',
              message: _message,
              icon: 'lock',
              actionLabel: 'Check again',
            ),
          ]),
        ];
      case _Phase.failed:
        return [
          ..._designSection(),
          div(classes: 'cqr-pad', [
            _notice(
              title: 'The questionnaire could not be loaded',
              message: _message,
              code: _code,
              icon: 'error',
              actionLabel: 'Try again',
              failed: true,
            ),
          ]),
        ];
      case _Phase.ready:
        final document = _document!;
        return [
          // The document's own verdicts stay above the tabs: they are properties
          // of the document, not of the view you happen to be looking at.
          _statusLine(document),
          ...switch (_tab) {
            'routing' => [div(classes: 'cqr-pad', _routingView(document))],
            'coverage' => [div(classes: 'cqr-pad', _coverageView(document))],
            _ => _listView(document),
          },
        ];
    }
  }

  Component _notice({
    required String title,
    required String? message,
    required String icon,
    required String actionLabel,
    String? code,
    bool failed = false,
  }) {
    return div(classes: 'cq-blocked${failed ? ' is-error' : ''}', [
      // The icon is a sibling of the text node rather than a prefix inside the
      // same string: a leading space would make the heading unaddressable by an
      // exact text finder.
      strong([Icon(icon, size: 'sm'), Component.text(title)]),
      p([
        Component.text(
          (message ?? '').trim().isNotEmpty
              ? message!.trim()
              : 'No cause was reported.',
        ),
      ]),
      if (code != null && code.isNotEmpty)
        p(classes: 'cq-code', [Component.text(code)]),
      if (component.onBack != null)
        button(
          classes: 'cq-secondary',
          attributes: const {'type': 'button'},
          events: events(onClick: component.onBack),
          [Icon('arrow_back', size: 'sm'), Component.text('Back to Stage 4')],
        ),
      button(
        classes: 'cq-secondary',
        attributes: {'type': 'button', if (component.busy) 'disabled': ''},
        events: events(onClick: component.busy ? null : _load),
        [Icon('refresh', size: 'sm'), Component.text(actionLabel)],
      ),
    ]);
  }

  /// The "Question list" tab: both sections plus the reasons the document is
  /// incomplete. This is the view the design called "Question list".
  List<Component> _listView(ComposedQuestionnaire document) {
    return [
      ..._designSection(),
      ..._fixedCoreSection(document),
      ..._additionalSection(document),
      ..._requirementsSection(document),
    ];
  }

  /// The individual Adaptive Questionnaire Design cards.
  ///
  /// First in the report on purpose: the design is what the assessment *is*, and
  /// the question list that follows is its consequence. The count in the header is
  /// the number of cards actually rendered, so a failed read shows zero next to a
  /// sentence saying why rather than a figure standing in for a document.
  List<Component> _designSection() {
    final additional = _designs.where((d) => !d.isFixedCore).toList();
    final inForce = additional.where((d) => d.applied).length;
    final note = _designsNote != null
        ? 'not read'
        : additional.isEmpty
        ? 'fixed core only'
        : '$inForce of ${additional.length} additional in force';
    return [
      _sectionHead('Adaptive questionnaire design', '${_designs.length}', note),
      div(classes: 'cqr-pad', [
        if (_executionContract != null) ...[
          p([
            Component.text(
              _executionContract!['confirmed_question_count'] == 0
                  ? 'This revision has no confirmed question pool. Published releases retain their own questionnaire and adopted policy; they have not been changed.'
                  : _executionContract!['ready_set_policy_adopted'] == true
                  ? 'An EGD-CS execution policy is adopted for future compilation. Published releases retain their own pinned policy.'
                  : 'The current design retains its adopted traversal. EGD-CS selection is implemented; activation awaits approved evidence mappings and adoption of the exact execution policy.',
            ),
          ]),
          if ((_executionContract!['blockers'] as List?)?.isNotEmpty == true)
            ul([
              for (final reason in _executionContract!['blockers'] as List)
                li([Component.text('$reason')]),
            ]),
        ],
        if (_executionContractError != null)
          p([Component.text(_executionContractError!)]),
        ..._executionPolicyReview(),
        AdaptiveDesignCards(
          designs: _designs,
          note: _designsNote,
          onConfirmIndependent: _confirmIndependent,
        ),
      ]),
    ];
  }

  List<Component> _executionPolicyReview() {
    final draft = _executionContract?['prepared_policy'];
    if (draft is! Map || draft['manifest'] is! Map) return const [];
    final manifest = draft['manifest'] as Map;
    final policy = manifest['policy'] as Map;
    return [
      h4([Component.text('Review evidence requirements and EGD-CS policy')]),
      p([
        Component.text(
          'This is a scientific mapping and execution-policy decision. It does not publish a questionnaire, enable customer collection, or change a historical release.',
        ),
      ]),
      for (final requirement in (policy['requirements'] as List))
        p([
          Component.text(
            '${requirement['construct']} · ${requirement['population']} · ${requirement['mandatory'] == true ? 'Mandatory evidence' : 'Supplementary evidence'}',
          ),
        ]),
      for (final question
          in (_executionContract!['question_bindings'] as List)) ...[
        p([
          strong([Component.text('${question['question_text']}')]),
        ]),
        for (final mapping in (policy['mappings'] as List).where(
          (m) => m['question_id'] == question['question_id'],
        ))
          p([
            Component.text(
              'Requirement ${mapping['requirement_id']} · substantive response codes: ${(mapping['substantive_codes'] as List).join(', ')}',
            ),
          ]),
      ],
      p([
        Component.text(
          'Approval reference: ${policy['catalogue_approval_ref']}. Ranking: mandatory evidence first, ${policy['priority_mode']}, stable question identity. Group exits and burden budgets remain disabled.',
        ),
      ]),
      p([Component.text('Exact review: ${draft['manifest_sha256']}')]),
      details([
        summary([
          Component.text(
            'Complete question, evidence and stopping policy for review',
          ),
        ]),
        pre([
          Component.text(
            const JsonEncoder.withIndent('  ').convert({
              'question_versions': manifest['question_versions'],
              'policy': policy,
              'terminal_policies': manifest['terminal_policies'],
              'compiled_design_digest': manifest['compiled_design_digest'],
            }),
          ),
        ]),
      ]),
      label([
        input(
          type: InputType.checkbox,
          checked: _executionApproval,
          disabled: _executionSaving,
          events: events(
            onChange: (_) =>
                setState(() => _executionApproval = !_executionApproval),
          ),
        ),
        Component.text(
          ' I have reviewed and explicitly approve these exact evidence mappings and execution policy.',
        ),
      ]),
      button(
        disabled: !_executionApproval || _executionSaving || component.busy,
        events: events(onClick: _adoptExecutionPolicy),
        [
          Component.text(
            _executionSaving
                ? 'Saving approval…'
                : 'Approve evidence mappings & adopt EGD-CS',
          ),
        ],
      ),
    ];
  }

  /// The "Who sees each question" tab.
  ///
  /// The composed contract carries **no** per-respondent applicability field —
  /// no `routing`, no `audience`, no `applicability`. The design's original tab
  /// was filled with an illustrative fixture that said "All respondents" for
  /// every row, which was invented. This view therefore reports the routing
  /// determinants the document actually contains (question class, construct,
  /// population state, and for additional questions the admitted objective they
  /// are bound to) and states plainly what is not recorded.
  List<Component> _routingView(ComposedQuestionnaire document) {
    final designs = _designs;
    final inForce = designs
        .where((design) => design.applied && !design.testOnly)
        .toList();
    final proposed = designs
        .where((design) => !design.applied && !design.testOnly)
        .toList();

    return [
      h2([Component.text('Adaptive questionnaire rules')]),
      p(classes: 'muted', [
        Component.text(
          'Rules recorded for this assessment. Only adopted, current, '
          'non-test-only rules are in force; a proposal is not a route.',
        ),
      ]),
      if (_routing.unknown)
        div(classes: 'cq-blocked', [
          strong([Component.text('Adaptive routing could not be read')]),
          p([Component.text(_routingNote ?? 'No reason was reported.')]),
        ]),

      // The composed contract carries no per-respondent applicability field.
      // Saying so is not a limitation of this redesign — it is what the server
      // records, and inventing an audience would be a false claim.
      div(classes: 'cq-detail-box', [
        h4([Component.text('Questionnaire flow not available')]),
        p([
          Component.text(
            'This preview does not show which questions each customer will '
            'receive.',
          ),
        ]),
      ]),

      for (final design in inForce) _ruleCard(design, inForce: true),
      for (final design in proposed) _ruleCard(design, inForce: false),

      if (designs.isEmpty && _designsNote == null)
        div(classes: 'cq-detail-box', [
          h4([Component.text('No adaptive design has been recorded')]),
          p([
            Component.text(
              'The fixed core is the only questionnaire design on file for '
              'this assessment.',
            ),
          ]),
        ]),
      if (_designsNote != null)
        div(classes: 'cq-blocked', [
          strong([Component.text('Adaptive designs could not be read')]),
          p([Component.text(_designsNote!)]),
        ]),

      div(classes: 'cq-detail-box', [
        h4([Component.text('Business details used')]),
        p([
          Component.text(
            _contextStatus == 'PERSISTED' && _contextSourceCurrent
                ? 'This questionnaire uses your current confirmed business '
                      'details (saved version ${_short(_contextId)}).'
                : 'We could not verify the business details associated with '
                      'this questionnaire'
                      '${_contextError == null ? '.' : ' (details: $_contextError).'}',
          ),
        ]),
      ]),

      div(classes: 'cq-detail-box', [
        h3([Component.text('Design counts')]),
        div(classes: 'cq-route-counts', [
          div([
            strong([Component.text('${_routing.adoptedInForce}')]),
            small([Component.text('In force')]),
          ]),
          div([
            strong([Component.text('${_routing.proposed}')]),
            small([Component.text('Proposed')]),
          ]),
          div([
            strong([Component.text('${_routing.notInForce}')]),
            small([Component.text('Not in force')]),
          ]),
        ]),
      ]),
    ];
  }

  /// One recorded design, stated with its own authority.
  Component _ruleCard(AdaptiveDesign design, {required bool inForce}) {
    final label = design.testOnly
        ? 'Test only'
        : (inForce ? 'In force' : 'Not in force');
    final tone = design.testOnly || !inForce ? 'is-pending' : 'is-good';
    return div(classes: 'cq-detail-box', [
      div(classes: 'split', [
        h3([
          Component.text(design.title.isEmpty ? design.designId : design.title),
        ]),
        span(classes: 'cq-status $tone', [Component.text(label)]),
      ]),
      if (design.rule.trim().isNotEmpty) p([Component.text(design.rule)]),
      if (design.questions.isNotEmpty)
        div(classes: 'cq-route-flow', [
          for (final question in design.questions) ...[
            span([Component.text(_short(question))]),
            Component.text('→'),
          ],
        ]),
      if (design.notAppliedReason.trim().isNotEmpty)
        p(classes: 'muted', [Component.text(design.notAppliedReason)]),
      if (design.contribution.trim().isNotEmpty)
        p(classes: 'muted', [Component.text(design.contribution)]),
      if (design.limitation.trim().isNotEmpty)
        p(classes: 'muted', [Component.text(design.limitation)]),
    ]);
  }

  /// The "Coverage" tab: the objective-to-question mapping the composed
  /// document actually carries.
  ///
  /// The prototype's six rows were a fixture. Here the six rows are the
  /// server-owned registry objectives, and the mappings come from the
  /// `objective_id` field of the composed items. A registry objective with no
  /// mapped question is reported as such; it is never given a made-up question
  /// to make the table look complete. Additional objectives derived from a
  /// proposal are listed after the registry set with their canonical
  /// `proposal:<uuid>` identity.
  List<Component> _coverageView(ComposedQuestionnaire document) {
    final byObjective = <String, List<String>>{};
    for (final item in document.items) {
      final id = item.objectiveId?.trim() ?? '';
      if (id.isEmpty) continue;
      (byObjective[id] ??= <String>[]).add(_short(item.itemId));
    }

    final rows = <({String id, String label, List<String> questions})>[
      for (final objective in fixedResearchObjectives)
        (
          id: objective.id,
          label: objective.label,
          questions: byObjective.remove(objective.id) ?? const <String>[],
        ),
      // Anything left is an additional objective the server named. Its id is
      // printed verbatim: shortening it would lose the proposal identity.
      for (final entry in byObjective.entries)
        (id: entry.key, label: '', questions: entry.value),
    ];

    return [
      h2([Component.text('Research objective coverage')]),
      p(classes: 'muted', [
        Component.text(
          'Mapping as recorded in the composed document. A mapping is a '
          'research plan, not collected evidence, and it does not make the '
          'question answerable or fieldable.',
        ),
      ]),
      div(classes: 'cq-table-wrap', [
        table([
          thead([
            tr([
              th([Component.text('Research objective')]),
              th([Component.text('Question mapping')]),
              th([Component.text('Status')]),
            ]),
          ]),
          tbody([
            for (final row in rows)
              tr([
                td([
                  strong([Component.text(row.id)]),
                  if (row.label.isNotEmpty) Component.text(' — ${row.label}'),
                ]),
                td([
                  Component.text(
                    row.questions.isEmpty
                        ? 'No question mapped'
                        : row.questions.join(', '),
                  ),
                ]),
                td([
                  span(
                    classes:
                        'cq-status ${row.questions.isEmpty ? 'is-pending' : 'is-good'}',
                    [
                      Component.text(
                        row.questions.isEmpty ? 'Not mapped' : 'Mapped',
                      ),
                    ],
                  ),
                ]),
              ]),
          ]),
        ]),
      ]),
      p(classes: 'muted', [
        Component.text(
          '${document.admittedObjectiveCount} objective(s) admitted by the '
          'server for this assessment. Admission records research intent; it '
          'does not authorise fielding.',
        ),
      ]),
      details(classes: 'cq-detail-box', [
        summary([Component.text('Recorded answer formats and item detail')]),
        ..._detailsView(document),
      ]),
    ];
  }

  /// The "Question details" tab: per item, what the server recorded.
  List<Component> _detailsView(ComposedQuestionnaire document) {
    final byFormat = <String, int>{};
    for (final item in document.items) {
      byFormat[item.responseFormat] = (byFormat[item.responseFormat] ?? 0) + 1;
    }
    return [
      div(classes: 'cq-detail-box', [
        h4([Component.text('How customers can respond')]),
        ul([
          for (final entry in byFormat.entries)
            li([
              Component.text(
                '${_pretty(entry.key)} — ${entry.value} '
                '${entry.value == 1 ? 'question' : 'questions'}',
              ),
            ]),
        ]),
      ]),
      for (final item in document.items) _itemDetailBox(item),
      div(classes: 'cq-detail-box', [
        h4([Component.text('Before you share')]),
        p([
          Component.text(
            'Read each question in plain language and check that its answer '
            'codes are complete. Routing, scientific approval and publication '
            'remain unavailable: this screen cannot grant any of them.',
          ),
        ]),
      ]),
    ];
  }

  Component _itemDetailBox(ComposedItem item) => div(classes: 'cq-detail-box', [
    h4([
      Component.text(
        // §14: an item id can be a UUID. Every other identifier on this page is
        // passed through [_short] so the reader can tell two records apart
        // without being handed an internal key; these five sites interpolated
        // it verbatim, and the respondent progress line was one of them.
        '${_short(item.itemId)} — ${_pretty(item.questionClass ?? item.source)}',
      ),
    ]),
    p([Component.text(item.stem)]),
    if ((item.stemTemplate ?? '').trim().isNotEmpty &&
        item.stemTemplate != item.stem)
      p([Component.text('Template: ${item.stemTemplate}')]),
    p([
      Component.text(
        'Response: ${_pretty(item.responseFormat)} · '
        'construct ${_pretty(item.construct ?? '—')} · '
        'population ${_pretty(item.populationStatus ?? '—')}',
      ),
    ]),
    p([
      Component.text(
        'Measurement ${_pretty(item.measurementStatus ?? '—')} · '
        'approval ${_pretty(item.approvalState)} · '
        'review controls ${item.reviewControls}',
      ),
    ]),
    if (item.options.isNotEmpty)
      p([
        Component.text(
          'Answer codes: ${item.options.map((o) => o.display).join(', ')}',
        ),
      ]),
    if (item.unresolvedSlots.isNotEmpty)
      ul([
        for (final slot in item.unresolvedSlots)
          li([
            strong([Component.text(slot.token)]),
            Component.text(
              ' — needs ${slot.source}'
              '${slot.required ? ' (required)' : ' (optional)'}: ${slot.reason}',
            ),
          ]),
      ]),
    if (item.isAdditional)
      p([
        Component.text(
          'Objective ${_short(item.objectiveId)} · '
          'admission ${_short(item.objectiveAdmissionId)} · '
          'semantic basis ${_pretty(item.semanticBasis ?? '—')} · '
          'structural ${_pretty(item.structuralStatus ?? '—')} · '
          'semantic ${_pretty(item.semanticStatus ?? '—')} · '
          'provenance ${_pretty(item.provenanceStatus ?? '—')}',
        ),
      ]),
  ]);

  /// The document's own verdicts, stated before any question.
  ///
  /// A dot line rather than a row of pills: four filled pills above the first
  /// question read as four actions, and these are four facts about the document.
  Component _statusLine(ComposedQuestionnaire document) => div(
    classes: 'cqr-status',
    attributes: const {'aria-label': 'Composition status'},
    [
      _statusItem(
        'Composition ${_pretty(document.compositionStatus).toLowerCase()}',
        good: document.compositionValid,
      ),
      _statusItem(
        'Population ${_pretty(document.populationStatus).toLowerCase()}',
      ),
      _statusItem(
        document.additionalCount == 0
            ? 'No additional question eligible'
            : '${document.additionalCount} additional approved',
        good: document.additionalCount > 0,
      ),
      if (document.excludedCount > 0)
        _statusItem('${document.excludedCount} questions excluded'),
      if (document.blockingRequirements.isNotEmpty)
        _statusItem(
          '${document.blockingRequirements.length} blocking requirement(s)',
          warn: true,
        ),
      if (!document.validation.passed)
        _statusItem(
          'Validation failed (${document.validation.failureCount})',
          warn: true,
        ),
    ],
  );

  Component _statusItem(String label, {bool good = false, bool warn = false}) =>
      span(classes: 'cqr-status__i', [
        span(
          classes:
              'cqr-dot${good
                  ? ' cqr-dot--ok'
                  : warn
                  ? ' cqr-dot--warn'
                  : ''}',
          const [],
        ),
        Component.text(label),
      ]);

  List<Component> _fixedCoreSection(ComposedQuestionnaire document) {
    final items = document.fixedCore;
    return [
      _sectionHead(
        'Core questions',
        '${items.length}',
        'Fixed questions · View only',
      ),
      if (items.isEmpty)
        div(classes: 'cqr-pad', [
          div(classes: 'cq-blocked', [
            strong([Component.text('No fixed questions available')]),
            p([
              Component.text(
                'The composition service returned no fixed-core question, which is '
                'a server-side condition. Nothing is substituted here.',
              ),
            ]),
          ]),
        ])
      else
        div(classes: 'cqr-list', [for (final item in items) _coreRow(item)]),
    ];
  }

  /// One governed question: id, wording, option preview, one format label.
  ///
  /// The six-column table this replaces carried two columns — measurement and
  /// approval — whose value was identical on all thirteen rows, and a third
  /// whose text was clipped by the panel edge at 1280px. Those constants are now
  /// stated once in the section head, and the wording gets the width instead.
  Component _coreRow(ComposedItem item) {
    final open = _expanded.contains(item.itemId);
    return div(classes: 'cqr-row-wrap', [
      div(classes: 'cqr-row', [
        span(classes: 'cqr-id', [Component.text(_short(item.itemId))]),
        div([
          p(classes: 'cqr-stem', [Component.text(item.stem)]),
          if (item.hasUnresolvedRequiredSlot)
            span(classes: 'cqr-flag', [
              Component.text(
                'Unresolved: '
                '${item.unresolvedSlots.where((slot) => slot.required).map((slot) => slot.token).join(', ')}',
              ),
            ])
          else if (item.options.isNotEmpty)
            div(classes: 'cqr-opts', [
              Component.text(
                item.options.map((opt) => opt.display).join(' · '),
              ),
            ]),
        ]),
        span(classes: 'cqr-fmt', [
          Component.text(_shortFormat(item.responseFormat)),
        ]),
        button(
          classes: 'cqr-chev',
          attributes: {
            'type': 'button',
            'aria-expanded': open.toString(),
            'aria-label': 'Show details for ${_short(item.itemId)}',
          },
          events: events(
            onClick: () => setState(() {
              if (open) {
                _expanded.remove(item.itemId);
              } else {
                _expanded.add(item.itemId);
              }
            }),
          ),
          [Icon(open ? 'expand_less' : 'chevron_right', size: 'sm')],
        ),
      ]),
      if (open) _coreDetail(item),
    ]);
  }

  Component _coreDetail(ComposedItem item) => div(classes: 'cqr-inline', [
    div(classes: 'cq-detail-box', [
      h4([Component.text('${_short(item.itemId)} — governed record')]),
      if ((item.stemTemplate ?? '').trim().isNotEmpty &&
          item.stemTemplate != item.stem)
        p([Component.text('Template: ${item.stemTemplate}')]),
      p([
        Component.text(
          'Construct: ${item.construct ?? 'not recorded'} · '
          'Class: ${item.questionClass ?? 'not recorded'}',
        ),
      ]),
      p([
        Component.text(
          'Review controls: ${item.reviewControls} · '
          'Permission to use: '
          '${_pretty(item.authorityToActivate ?? 'NOT_RECORDED')}',
        ),
      ]),
      if (item.unresolvedSlots.isNotEmpty)
        ul([
          for (final slot in item.unresolvedSlots)
            li([
              strong([Component.text(slot.token)]),
              Component.text(
                ' — needs ${slot.source}${slot.required ? ' (required)' : ' (optional)'}: ${slot.reason}',
              ),
            ]),
        ]),
      p([
        Component.text(
          'Response collection authorized: '
          '${item.fieldingAuthorized ? 'yes' : 'no'} · '
          'Publication authorized: '
          '${item.publicationAuthorized ? 'yes' : 'no'}',
        ),
      ]),
    ]),
  ]);

  /// A short, readable form of the response format for the row's right column.
  /// The full server token stays in the details view, unedited.
  static String _shortFormat(String raw) {
    if (raw.contains('MATRIX')) return 'Matrix';
    if (raw.contains('MULTI')) return 'Multi-select';
    return 'Single choice';
  }

  List<Component> _additionalSection(ComposedQuestionnaire document) {
    final items = document.additional;
    return [
      _sectionHead(
        'Additional questions',
        '${items.length}',
        'Approved by you in Stage 4',
      ),
      if (items.isEmpty)
        div(classes: 'cqr-pad', [
          div(classes: 'cq-blocked', [
            strong([Component.text('No additional question is included')]),
            p([
              Component.text(
                document.admittedObjectiveCount == 0
                    ? 'No research objective has been admitted for this '
                          'confirmation, so no additional question can be generated.'
                    : 'No generated question currently meets every eligibility '
                          'condition. The exclusions below state which condition '
                          'each one failed.',
              ),
            ]),
          ]),
        ])
      else
        for (final item in items) _additionalCard(item),
    ];
  }

  Component _additionalCard(ComposedItem item) => div(classes: 'cqr-add', [
    div(classes: 'cqr-add__head', [
      span(classes: 'cqr-id cqr-id--extra', [
        Component.text(_short(item.itemId)),
      ]),
      span(classes: 'cqr-add__ok', [
        Component.text(_pretty(item.reviewDecision ?? 'APPROVED')),
      ]),
      if ((item.executionMode ?? '').isNotEmpty)
        span(classes: 'cqr-add__mode', [
          Component.text(_pretty(item.executionMode!)),
        ]),
    ]),
    p(classes: 'cqr-stem', [Component.text(item.stem)]),
    if (item.options.isNotEmpty)
      div(classes: 'cqr-add__opts', [
        for (final option in item.options)
          span(classes: 'cqr-opt', [Component.text(option.display)]),
      ]),
    p(classes: 'cqr-add__bind', [
      Component.text(
        'Objective ${_short(item.objectiveId)} · '
        'admission ${_short(item.objectiveAdmissionId)} · '
        'basis ${_pretty(item.semanticBasis ?? 'NOT_RECORDED')} · '
        'structural ${_pretty(item.structuralStatus ?? '—')} · '
        'semantic ${_pretty(item.semanticStatus ?? '—')} · '
        'provenance ${_pretty(item.provenanceStatus ?? '—')}',
      ),
    ]),
    if (item.hasScopedIntendedOption)
      div(classes: 'cqr-intended', [
        strong([Component.text('Your intended answer')]),
        span([Component.text(item.ownerIntendedOption!)]),
        small([
          Component.text(
            'Your expected answer is for your reference only. It will not be '
            'preselected for customers or counted as a response.',
          ),
        ]),
      ]),
  ]);

  List<Component> _requirementsSection(ComposedQuestionnaire document) {
    final blocking = document.blockingRequirements;
    final exclusions = document.excludedCandidates;
    if (blocking.isEmpty && exclusions.isEmpty) {
      return [
        div(classes: 'cqr-block cqr-block--clear', [
          h4(classes: 'cqr-block__h', [
            Icon('check_circle', size: 'sm'),
            Component.text('Questionnaire requirements'),
          ]),
          p(classes: 'cqr-block__d', [
            Component.text(
              'No outstanding requirements or excluded questions in this '
              'preview.',
            ),
          ]),
        ]),
      ];
    }
    return [
      // One card, not a section head plus a detail box. These rows are the
      // reason the publish control is closed, so they sit where the reader is
      // already looking for that answer.
      div(classes: 'cqr-block', [
        h4(classes: 'cqr-block__h', [
          Icon('report_problem', size: 'sm'),
          Component.text('Questionnaire requirements'),
        ]),
        for (final requirement in blocking)
          div(classes: 'cqr-block__item', [
            // The headline names the item and the reason in one line; the
            // server's own sentence goes below it, never concatenated onto it,
            // so the two cannot read as a single run-on statement.
            div(classes: 'cqr-block__t', [
              Component.text(
                (requirement.itemId ?? '').isNotEmpty
                    ? '${_short(requirement.itemId)} · ${requirement.label}'
                    : requirement.label,
              ),
              span(classes: 'cqr-block__code', [
                Component.text(requirement.code),
              ]),
            ]),
            p(classes: 'cqr-block__d', [Component.text(requirement.detail)]),
          ]),
        if (exclusions.isNotEmpty) ...[
          div(classes: 'cqr-block__h cqr-block__h--sub', [
            Component.text('Excluded questions (${exclusions.length})'),
            // The rejected questions are shown by default — an owner who reads
            // "2 candidates excluded" needs to know *which* questions they
            // declined — and this control is how the list is put away again.
            button(
              classes: 'cqr-block__toggle',
              attributes: {
                'type': 'button',
                'aria-expanded': _showExcluded.toString(),
              },
              events: events(
                onClick: () => setState(() => _showExcluded = !_showExcluded),
              ),
              [Component.text(_showExcluded ? 'Show less' : 'Show more')],
            ),
          ]),
          if (_showExcluded)
            for (final exclusion in exclusions)
              div(classes: 'cqr-block__item', [
                div(classes: 'cqr-block__t', [
                  Component.text(
                    'Question ${_short(exclusion.candidateId)} · '
                    '${exclusion.label}',
                  ),
                  span(classes: 'cqr-block__code', [
                    Component.text(exclusion.reason),
                  ]),
                ]),
                // The rejected candidate's own wording. It is the candidate the
                // composer refused, not a composed item: nothing shown here is
                // in the instrument and none of it can be published.
                p(
                  classes: exclusion.question.isEmpty
                      ? 'cqr-block__q is-empty'
                      : 'cqr-block__q',
                  [
                    Component.text(
                      exclusion.question.isEmpty
                          ? 'No wording was recorded for this question.'
                          : exclusion.question,
                    ),
                  ],
                ),
                if ((exclusion.objectiveId ?? '').isNotEmpty)
                  small(classes: 'cqr-block__d', [
                    Component.text('Objective ${exclusion.objectiveId}'),
                  ]),
              ]),
        ],
      ]),
    ];
  }

  /// A quiet group header: the title, its count, and at most one qualifier.
  ///
  /// The paragraph that used to follow each of these repeated copy that is
  /// already in the tab, the footer and the section itself.
  Component _sectionHead(String title, String count, String note) =>
      div(classes: 'cqr-sec', [
        h3([Component.text(title)]),
        span(classes: 'cqr-sec__n', [Component.text(count)]),
        span(classes: 'cqr-sec__note', [Component.text(note)]),
      ]);

  // ----------------------------------------------------------------- aside

  Component _aside() {
    final document = _document;
    return aside(
      classes: 'cqr-rail',
      attributes: const {'aria-label': 'Publication requirements'},
      [
        AdaptiveRoutingCard(
          summary: _routing,
          note: _routingNote,
          independentCount: _designs.where((d) => d.independent).length,
          confirmedIndependentCount: _designs
              .where((d) => d.independent && d.applied)
              .length,
        ),
        _fieldingPanel(),
        // Collection planning is its own card, as in the reference. The figure
        // is persisted through Stage5CollectionPort; it is not a publication
        // gate and never grants one.
        section(classes: 'cqr-card', [
          div(classes: 'cqr-card__head', [
            h3([Component.text('Collection planning')]),
          ]),
          _candidateTargetBlock(),
        ]),
        section(classes: 'cqr-card', [
          div(classes: 'cqr-card__head', [
            h3([Component.text('Publication')]),
            span(classes: 'cqr-card__state', [
              Component.text(_publishStateLabel()),
            ]),
          ]),
          // The owner removed the red requirement rows from this surface. The
          // backend still derives QR-01..QR-04 and QV-01..QV-10, and the publish
          // button still obeys [_publishAvailable] and the backend publication
          // report. Hiding the rows is presentation-only: it does not grant
          // publication authority, scientific acceptance or fielding.
          div(classes: 'cqr-gate__act', [
            button(
              classes: 'cq-publish',
              attributes: {
                'type': 'button',
                if (!_publishAvailable) 'disabled': '',
                'aria-disabled': (!_publishAvailable).toString(),
              },
              events: events(onClick: _publishAvailable ? _publish : null),
              [
                Component.text(
                  document?.publicationReadiness.testOnly == true
                      ? 'Publish TEST ONLY questionnaire'
                      : 'Publish Questionnaire',
                ),
              ],
            ),
            small(classes: 'cqr-gate__cap', [
              Component.text(_publishCaption(document)),
            ]),
          ]),
          _publishDetails(),
          _readinessDetails(document),
        ]),
      ],
    );
  }

  /// Read-only readiness details, collapsed by default.
  ///
  /// The four QR rows were removed from the visible rail at the owner's
  /// request. This keeps the same server-derived facts available without
  /// restoring four red rows above the publication control. It grants nothing:
  /// the publish button still reads [_publishAvailable] and the backend
  /// publication report.
  Component _readinessDetails(ComposedQuestionnaire? document) {
    final readiness = document?.questionnaireReadiness;
    if (readiness == null || readiness.requirements.isEmpty) {
      return const Component.empty();
    }
    return details(classes: 'cqr-ready', [
      summary(classes: 'cqr-ready__summary', [
        Component.text('Publication requirements'),
        span(classes: 'cqr-ready__count', [
          Component.text(
            '${readiness.requirements.where((r) => r.blocking).length} '
            'blocking',
          ),
        ]),
      ]),
      for (final requirement in readiness.requirements)
        div(classes: 'cqr-ready__row', [
          span(
            classes:
                'cqr-ready__status'
                '${requirement.isSatisfied ? ' is-satisfied' : ''}',
            [Component.text(requirement.label)],
          ),
          div(classes: 'cqr-ready__copy', [
            strong([
              Component.text('${requirement.code} · ${requirement.title}'),
            ]),
            if (requirement.missing.isNotEmpty)
              span([Component.text(requirement.missing.join(' '))]),
            if (requirement.action != null)
              span(classes: 'cqr-ready__action', [
                Component.text(requirement.action!),
              ]),
          ]),
        ]),
    ]);
  }

  // --------------------------------------------------------------- helpers

  /// The single state label the publish card and its caption both read.
  ///
  /// These are the states the page must be able to be in, and they are
  /// deliberately distinct: "publication blocked" is a property of *this
  /// questionnaire* and the owner can clear it, while "publication service
  /// unavailable" is a property of the *deployment* and they cannot. Collapsing
  /// the two into "Not publishable" is what made a missing database principal
  /// look like an unfinished questionnaire (Stage 5 §9).
  String _publishStateLabel() {
    if (_publishing) return 'Publishing…';
    final report = _publication;
    if (report == null) {
      if (_publishCode == null) return 'Checking publication requirements…';
      return switch (_publishBlock) {
        PublicationBlock.unavailable => 'Service unavailable',
        PublicationBlock.unauthenticated => 'Sign in again',
        PublicationBlock.ownership => 'Not your assessment',
        PublicationBlock.stalePreview => 'Changed since preview',
        PublicationBlock.document => 'Publication blocked',
        PublicationBlock.unknown => 'Checking publication requirements…',
      };
    }
    if (report.isAlreadyPublished) {
      final revoked =
          (_fielding?['latest_fielding_decision'] as Map?)?['action'] ==
          'REVOKE';
      return revoked ? 'Published · collection revoked' : 'Published';
    }
    if (report.receiptVerified) return 'Published';
    if (report.isPublishable) return 'Ready to publish';
    return 'Publication blocked';
  }

  /// The server's refusal, with its code, behind a disclosure.
  ///
  /// The caption carries the actionable sentence; this carries the machine code
  /// and the category, for a reader who is reporting the problem rather than
  /// fixing it. Nothing here is invented: an absent refusal renders nothing.
  Component _publishDetails() {
    // Two sources, because a refusal arrives two ways. `_publishCode` is a
    // refusal this screen received from a publish attempt; `publicationBlockers`
    // is the same list reported by the preview, before anything was pressed.
    // Rendering only the first meant a preview that had already said "this
    // cannot be published" showed no reason at all until the owner pressed the
    // disabled button.
    final blockers =
        _publication?.publicationBlockers ?? const <PublicationBlocker>[];
    if (_publishCode == null && blockers.isEmpty) {
      return const Component.empty();
    }
    final category = switch (_publishBlock) {
      PublicationBlock.unavailable => 'the publication service',
      PublicationBlock.unauthenticated => 'your sign-in',
      PublicationBlock.ownership => 'assessment ownership',
      PublicationBlock.stalePreview => 'your previewed questionnaire version',
      PublicationBlock.document => 'this questionnaire',
      PublicationBlock.unknown => 'publication',
    };
    return details(classes: 'cqr-ready cqr-ready--code', [
      summary(classes: 'cqr-ready__summary', [Component.text('More details')]),
      if (_publishCode != null)
        div(classes: 'cqr-ready__row', [
          span(classes: 'cqr-ready__status', [Component.text('Code')]),
          div(classes: 'cqr-ready__copy', [
            strong([Component.text(_publishCode!)]),
            span([Component.text('Reported against $category.')]),
            if (_publishStatus != null)
              span([Component.text('HTTP ${_publishStatus!}')]),
          ]),
        ]),
      // What the preview says would stop the write, with the server's own
      // sentence and — where it names one — the question or design it belongs
      // to. Nothing is summarised into a count: "1 blocker" is not actionable.
      for (final blocker in blockers)
        div(classes: 'cqr-ready__row', [
          span(classes: 'cqr-ready__status', [Component.text(blocker.code)]),
          div(classes: 'cqr-ready__copy', [
            if ((blocker.message ?? '').isNotEmpty)
              span([Component.text(blocker.message!)]),
            for (final item in blocker.items)
              span([
                Component.text(
                  [
                    item.code,
                    if ((item.questionId ?? '').isNotEmpty) item.questionId!,
                    if ((item.action ?? '').isNotEmpty) item.action!,
                  ].join(' — '),
                ),
              ]),
          ]),
        ]),
    ]);
  }

  /// True when the server says this questionnaire can be published now.
  ///
  /// Two conditions, both answered by the server rather than by this component:
  /// the document is publishable (nothing in it is unauthorised), and the
  /// publication report admits at least one authorised question. The previous
  /// version also required a locally typed candidate target and a hard-coded
  /// `false` "endpoint wired" flag, which is why the control could never open
  /// (DD-096).
  bool get _publishAvailable =>
      !_publishing && (_publication?.isPublishable ?? false);

  /// The server's publication decision is the single authority for this
  /// control: the button and the caption beneath it must never disagree.
  ///
  /// Two different questions live here and were previously conflated:
  ///
  /// * [PublicationReport.isPublishable] — "will the publication endpoint
  ///   accept a publish right now". It is derived from the server's own
  ///   authorisation count and report state, and it is what [_publishAvailable]
  ///   gates the button on.
  /// * [ComposedQuestionnaire.isPublishable] — whether the *document* carries
  ///   production publication authority or an interim test-release stamp. That
  ///   is a document-completion concern, not the action's admission.
  ///
  /// Closing the caption on the second while gating the button on the first is
  /// what produced the contradiction: an enabled button captioned "Disabled:
  /// the document is not publishable". The document verdict is now reported as
  /// a separate note, so the warning survives without contradicting the
  /// control.
  String _publishCaption(ComposedQuestionnaire? document) {
    if (document == null) {
      return 'Unavailable until a composed questionnaire is retrieved.';
    }
    if (_publishing) return 'Publishing questionnaire…';
    // The server's own sentence wins whenever there is one: it names the
    // undecided declaration, the stale revision or the unconfigured principal,
    // which no local wording can. The state label above the caption says which
    // *kind* of refusal it is.
    if (_publishNote != null) return _publishNote!;
    final report = _publication;
    if (report == null) {
      return _publishCode == null
          ? 'Checking publication requirements…'
          : _publishCaptionForCode(_publishCode!);
    }

    // Already released. Say so, and say why pressing again writes nothing:
    // publication is idempotent by manifest hash, so no duplicate release or
    // campaign can be created from here.
    if (report.isAlreadyPublished) {
      // The button label already says "TEST ONLY"; the caption must not read as
      // a production publication either, so the stamp travels with it.
      final stamp = document.publicationReadiness.testOnly
          ? ' It is the TEST ONLY release, not a production instrument.'
          : '';
      return 'This questionnaire version has already been published '
          '(${report.authorizedCount} of ${report.questionCount} questions '
          'authorized). Publishing it again will not create a duplicate.'
          '$stamp${_fieldingNote(report)}';
    }
    // Success is claimed on the persisted receipt only. A 200 that carries no
    // release id, no manifest digest or no assignment count is not evidence
    // that a release exists, so it is reported as an unconfirmed write rather
    // than as a publication (Stage 5 §9).
    if (report.isPublished) {
      if (!report.receiptVerified) {
        return 'Publication could not be verified. Refresh the page before '
            'trying again.';
      }
      final stamp = document.publicationReadiness.testOnly
          ? ' This is a TEST ONLY release.'
          : '';
      return 'Questionnaire published successfully with '
          '${report.authorizedCount} authorized questions.'
          '$stamp${_fieldingNote(report)}';
    }

    // Genuinely blocked by the server. The document verdict is true here as
    // well, so it is still listed — it is context for a closed control, not
    // the thing that closes it. What closes it is the server's own admission.
    if (!report.isPublishable) {
      // The server's own blocker sentences come first, because they name the
      // cause. Deriving the caption from the counts instead reported an
      // unapplied routing design as "the document is not publishable": every
      // question authorised, the write refused for a reason the counts cannot
      // express. The local reasons survive only as a fallback for a report that
      // carries no blockers at all.
      final serverReasons = report.publicationBlockers
          .map((blocker) => (blocker.message ?? '').trim())
          .where((sentence) => sentence.isNotEmpty)
          .toList(growable: false);
      final reasons = <String>[
        ...serverReasons,
        if (serverReasons.isEmpty && !document.isPublishable)
          'the document is not publishable — nothing in it is scientifically '
              'accepted or approved for collecting customer responses',
        if (serverReasons.isEmpty && report.authorizedCount < 1)
          'no question was authorized, so the release would be empty',
        if (serverReasons.isEmpty &&
            report.state != 'PREVIEW' &&
            report.state != 'ALREADY_PUBLISHED')
          'the publication report is in state ${report.state}',
      ];
      return reasons.isEmpty
          ? 'Publication blocked: the server has not admitted this revision for '
                'publication.'
          : 'Publication blocked: ${reasons.join('; ')}.';
    }

    // Publishable. The interim test-release stamp is part of the action's own
    // meaning, so it leads rather than following a "Ready" claim.
    if (document.publicationReadiness.testOnly) {
      return 'TEST ONLY: publishing creates a test release stamped '
          '"${document.publicationReadiness.testReleaseMarker ?? 'TEST ONLY'}". '
          'It is not scientifically accepted and not authorized for '
          'collecting customer responses.${_documentCompletionNote(document)}';
    }
    return 'Ready to publish.${_documentCompletionNote(document)}';
  }

  /// The fallback sentence when a refusal arrived with no message of its own.
  ///
  /// The server sends a specific sentence for every refusal it raises, so this
  /// is the path for a transport-level failure — no response body, a timeout, an
  /// old deployment. It still separates the deployment from the document, which
  /// is the distinction that matters when there is nothing else to read.
  String _publishCaptionForCode(String code) {
    return switch (publicationBlockFor(status: _publishStatus, code: code)) {
      PublicationBlock.unavailable =>
        'Publication service unavailable: this deployment cannot publish '
            '($code).',
      PublicationBlock.unauthenticated =>
        'Publication service unavailable: your sign-in was not accepted '
            '($code). Sign in again.',
      PublicationBlock.ownership =>
        'Publication blocked: this assessment belongs to another account '
            '($code).',
      PublicationBlock.stalePreview =>
        'Publication blocked: the questionnaire changed since it was previewed '
            '($code). Check publication requirements again.',
      PublicationBlock.document =>
        'Publication blocked: the server refused this questionnaire ($code).',
      PublicationBlock.unknown => 'Checking publication requirements…',
    };
  }

  /// Fielding is a separate axis from publication, and the report answers it.
  ///
  /// A published instrument that is not authorised for production fielding is
  /// exactly the state both releases in this build are in, so it must read as
  /// "published but not servable" rather than as a bare success.
  String _fieldingNote(PublicationReport report) {
    if (report.productionFieldingAuthorized && report.runtimeActivated) {
      return ' Response collection authorized.';
    }
    return ' The questionnaire is published, but customers cannot answer it '
        'yet.';
  }

  /// Document completion, reported beside the publication decision and never
  /// as the reason the control is closed.
  String _documentCompletionNote(ComposedQuestionnaire document) {
    final blocking = document.blockingRequirements;
    if (blocking.isNotEmpty) {
      return blocking.length == 1
          ? ' 1 questionnaire requirement remains unresolved. Publishing does '
                'not complete this requirement.'
          : ' ${blocking.length} questionnaire requirements remain unresolved. '
                'Publishing does not complete these requirements.';
    }
    if (!document.isPublishable) {
      return ' This questionnaire is for testing only.';
    }
    return '';
  }

  // -- candidate target -------------------------------------------------------

  /// Smallest and largest candidate target. The upper bound is a ceiling on the
  /// input, not a claim that any study this size has been run.
  static const int _candidateMin = 1;
  static const int _candidateMax = 9999;

  /// Clamps free-text entry into the accepted range. An unparseable value keeps
  /// the previous draft rather than silently becoming 1.
  int _clampCandidate(String raw) {
    final parsed = int.tryParse(raw.trim());
    if (parsed == null) return _candidateDraft;
    if (parsed < _candidateMin) return _candidateMin;
    if (parsed > _candidateMax) return _candidateMax;
    return parsed;
  }

  /// The publication gate: how many candidates this questionnaire is fielded to.
  ///
  /// A draft value is always visible, but only "Set" commits it. Until it is
  /// committed the publish control stays closed — that is the purpose of the
  /// control, not a side effect of it.
  Component _candidateTargetBlock() {
    final committed = _candidateTarget;
    return div(classes: 'cq-candidate', [
      // The gate row directly above already names this control and shows its
      // committed value, so the block only carries the control's own state. The
      // two inputs keep their own `aria-label`, so nothing is lost to a reader
      // who arrives at the slider first.
      div(classes: 'cq-candidate__head', [
        span(
          classes:
              'cq-candidate__state ${committed == null ? 'is-locked' : 'is-ready'}',
          [Component.text(committed == null ? 'Not set' : 'Set')],
        ),
      ]),
      input(
        type: InputType.range,
        classes: 'cq-candidate__range',
        attributes: {
          'min': '$_candidateMin',
          'max': '$_candidateMax',
          'step': '1',
          'value': '$_candidateDraft',
          'aria-label': 'Potential participants to invite',
        },
        events: events<String>(
          onInput: (value) => setState(() {
            _candidateDraft = _clampCandidate(value);
          }),
        ),
      ),
      div(classes: 'cq-candidate__presets', [
        for (final preset in const [50, 100, 200, 500])
          button(
            classes: 'cq-candidate__preset',
            attributes: {
              'type': 'button',
              'aria-label': 'Set draft target to $preset',
              'aria-pressed': (_candidateDraft == preset).toString(),
              if (_collectionBusy || _collection?.isEnded == true)
                'disabled': '',
            },
            events: events(
              onClick: (_collectionBusy || _collection?.isEnded == true)
                  ? null
                  : () => setState(() => _candidateDraft = preset),
            ),
            [Component.text('$preset')],
          ),
      ]),
      div(classes: 'cq-candidate__row', [
        input(
          type: InputType.number,
          classes: 'cq-candidate__num',
          attributes: {
            'min': '$_candidateMin',
            'max': '$_candidateMax',
            'step': '1',
            'value': '$_candidateDraft',
            'aria-label': 'Potential participants to invite, exact number',
          },
          events: events<String>(
            onInput: (value) => setState(() {
              _candidateDraft = _clampCandidate(value);
            }),
          ),
        ),
        span(classes: 'cq-candidate__unit', [Component.text('people')]),
        button(
          classes: 'cq-candidate__set',
          attributes: {
            'type': 'button',
            if (_collectionBusy || _collection?.isEnded == true) 'disabled': '',
          },
          events: events(
            // The figure is persisted, not merely remembered: this call is what
            // makes it survive a reload, a logout and a different device.
            onClick: (_collectionBusy || _collection?.isEnded == true)
                ? null
                : _saveTarget,
          ),
          [Component.text(committed == null ? 'Set' : 'Update')],
        ),
      ]),
      div(classes: 'cq-candidate__meta', [
        span([Component.text('Range $_candidateMin – $_candidateMax')]),
        span([
          if (committed == null)
            Component.text('Draft · not set')
          else ...[
            strong([Component.text('$committed')]),
            Component.text(' people to invite'),
          ],
        ]),
      ]),
      // The outcome of the last "Set". This used to be reported inside the
      // Collection card; with that card gone the acknowledgement has to stay
      // beside the control that produced it, or a save would look like a no-op.
      if (_collectionNote != null)
        small(classes: 'cq-candidate__note', [
          Component.text(_collectionNote!),
        ]),
    ]);
  }

  /// Asks the publication service what publishing would do. Read-only.
  ///
  /// A failure here is recorded, never thrown: the composed document is already
  /// on screen and is still valid, so an unavailable publication service must
  /// degrade the publish card rather than the page.
  Future<void> _loadPublication(String m2Id, int request) async {
    try {
      final result = await component.publication.preview(assessmentId: m2Id);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _publication = result.ok ? result.value : null;
        _publishCode = result.ok ? null : result.failure?.code;
        _publishStatus = result.ok ? null : result.failure?.status;
        _publishBlock = result.ok
            ? PublicationBlock.unknown
            : publicationBlockFor(
                status: result.failure?.status,
                code: result.failure?.code,
              );
        _publishNote = result.ok
            ? null
            : (result.failure?.message ??
                  'Publication requirements could not be checked.');
      });
      await _loadFielding();
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _publication = null;
        _publishCode = null;
        _publishStatus = null;
        _publishBlock = PublicationBlock.unknown;
        _publishNote = 'Publication requirements could not be checked: $error';
      });
    }
  }

  // -- collection (authoritative target, progress, lifecycle) ----------------

  /// Reads the authoritative collection state for this campaign.
  ///
  /// A campaign that does not exist yet answers `CQ_COLLECTION_CAMPAIGN_NOT_FOUND`,
  /// which is rendered as "not published" rather than as an error: the card must
  /// not claim the deployment is broken because the questionnaire has not been
  /// published.
  Future<void> _loadCollection(String m2Id, int request) async {
    try {
      final result = await component.collection.read(assessmentId: m2Id);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _collection = result.ok ? result.value : null;
        _collectionNote = result.ok ? null : result.failure?.message;
        final target = result.ok ? result.value?.respondentTarget : null;
        // The committed figure comes from the server. The draft follows it only
        // when the reader has not typed something of their own.
        _candidateTarget = target;
        if (target != null) _candidateDraft = target;
      });
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _collection = null;
        _collectionNote = 'Collection state could not be read: $error';
      });
    }
  }

  /// Commits the planning figure to the server.
  ///
  /// The response is the normalised state the server actually stored, so the
  /// number on screen after this call is the stored one and not the typed one.
  Future<void> _saveTarget() async {
    final m2Id = _m2Id;
    if (m2Id == null || _collectionBusy) return;
    setState(() {
      _collectionBusy = true;
      _collectionNote = null;
    });
    try {
      final result = await component.collection.setTarget(
        assessmentId: m2Id,
        target: _candidateDraft,
        requestId: _requestId(),
      );
      if (!mounted) return;
      setState(() {
        _collectionBusy = false;
        if (result.ok) {
          _collection = result.value;
          final saved = result.value?.respondentTarget;
          _candidateTarget = saved;
          if (saved != null) _candidateDraft = saved;
          _collectionNote = 'Saved.';
        } else {
          _collectionNote =
              result.failure?.message ?? 'The target could not be saved.';
        }
      });
      if (result.ok) _announce('collection-target-saved');
    } on Object catch (error) {
      if (!mounted) return;
      setState(() {
        _collectionBusy = false;
        _collectionNote = 'The target could not be saved: $error';
      });
    }
  }

  /// A per-attempt idempotency key in the shape the server types as a UUID.
  ///
  /// A retried tap after a dropped response must not move the lifecycle twice,
  /// and the server only recognises the retry if the id is the same shape it
  /// validated the first time.
  static String _requestId() {
    final random = Random.secure();
    final bytes = List<int>.generate(16, (_) => random.nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40; // version 4
    bytes[8] = (bytes[8] & 0x3f) | 0x80; // variant 10
    String hex(int start, int end) => bytes
        .sublist(start, end)
        .map((byte) => byte.toRadixString(16).padLeft(2, '0'))
        .join();
    return '${hex(0, 4)}-${hex(4, 6)}-${hex(6, 8)}-${hex(8, 10)}-${hex(10, 16)}';
  }

  /// Publishes this questionnaire as the publication principal.
  ///
  /// The server decides: it re-builds the manifest from the confirmed
  /// declaration, verifies it, and refuses if anything is unresolved. Nothing
  /// here constructs wording, and nothing here can grant fielding authority --
  /// the response carries `runtimeActivated` and
  /// `productionFieldingAuthorized`, both false while customer fielding is
  /// disabled.
  Future<void> _publish() async {
    final m2Id = _m2Id;
    if (m2Id == null || _publishing) return;
    final request = _loadRequest;
    setState(() {
      _publishing = true;
      _publishNote = null;
      _publishCode = null;
      _publishStatus = null;
      _publishBlock = PublicationBlock.unknown;
    });
    try {
      // The binding is the previewed report: the server refuses to publish a
      // revision or manifest other than the one this page is describing, so a
      // confirmation made in another tab cannot silently change the instrument
      // under the reader (Stage 5 §5).
      final previewed = _publication;
      final result = await component.publication.publish(
        assessmentId: m2Id,
        expectedRevision: previewed?.bindingRevision,
        expectedManifestHash: previewed?.manifestHash,
      );
      if (!mounted) return;
      if (!result.ok) {
        final failure = result.failure!;
        setState(() {
          _publishing = false;
          _publishCode = failure.code;
          _publishStatus = failure.status;
          _publishBlock = publicationBlockFor(
            status: failure.status,
            code: failure.code,
          );
          _publishNote = failure.message;
        });
        return;
      }
      setState(() {
        _publishing = false;
        _publication = result.value;
        _publishCode = null;
        _publishStatus = null;
        _publishBlock = PublicationBlock.unknown;
        _publishNote = null;
      });
      // Publication changes what the collection can do — a published release is
      // what a respondent target belongs to — so the collection state is
      // re-read now rather than left stale until the next page load. No browser
      // reload, and no optimistic local guess about what was written.
      await _loadCollection(m2Id, request);
      // And every other surface that reports stage progress is told: a
      // published instrument is what stage 5 completion reads, so the workspace
      // rail and the report gate must move with it.
      _announce('questionnaire-published');
    } on Object catch (error) {
      if (!mounted) return;
      setState(() {
        _publishing = false;
        _publishCode = null;
        _publishStatus = null;
        _publishBlock = PublicationBlock.unknown;
        _publishNote = 'The publication request could not be completed: $error';
      });
    }
  }

  static String _pretty(String raw) {
    if (raw.isEmpty) return '—';
    return raw
        .split('_')
        .where((part) => part.isNotEmpty)
        .map((part) => part[0].toUpperCase() + part.substring(1).toLowerCase())
        .join(' ');
  }

  /// Abbreviates an identifier for display without hiding which one it is.
  static String _short(String? raw) {
    final value = (raw ?? '').trim();
    if (value.isEmpty) return 'not recorded';
    return value.length <= 8 ? value : value.substring(0, 8);
  }

  // -------------------------------------------------------- respondent view

  /// What the preview can honestly say about adaptive routing.
  ///
  /// The server's routing-design read tells us whether rules are adopted and
  /// which questions they affect. It does not expose an executable respondent
  /// route to the browser, so the preview stays in composed order and says so.
  /// Inventing a branch here would turn a preview into a claim about fielding
  /// that the document does not support.
  String _previewRoutingNote(List<ComposedItem> items) {
    if (_routing.unknown) {
      return 'Adaptive routing could not be read'
          '${_routingNote == null ? '' : ': $_routingNote'}. '
          'The preview shows the composed question order.';
    }
    if (!_routing.hasAdoptedRule) {
      return 'No adopted adaptive rule is in force. The preview shows all '
          '${items.length} composed question(s) in order.';
    }
    final affected = _routing.questionsAffected.join(', ');
    return '${_routing.adoptedInForce} adopted routing rule(s) are in force'
        '${affected.isEmpty ? '' : ' affecting $affected'}. The preview shows '
        'composed order and does not execute those conditions.';
  }

  Component _previewDialog() {
    final items = _items;
    final item = items[_previewIndex];
    final last = _previewIndex == items.length - 1;
    final multiple = item.responseFormat.contains('MULTI');
    return div(classes: 'cq5__scrim', [
      div(
        classes: 'respondent-dialog',
        attributes: const {
          'role': 'dialog',
          'aria-modal': 'true',
          'aria-labelledby': 'respondent-title',
        },
        [
          div(classes: 'respondent-dialog-head', [
            div([
              p(classes: 'stage-guidance-kicker', [
                Component.text('CUSTOMER VIEW · NOT FIELDED'),
              ]),
              h2([Component.text('Questionnaire preview')]),
              p([
                Component.text(
                  'This is how the composed question would be shown. No answer '
                  'is collected, stored or counted, and nothing here is '
                  'published.',
                ),
              ]),
            ]),
            button(
              classes: 'dialog-close',
              attributes: const {
                'type': 'button',
                'aria-label': 'Close questionnaire preview',
              },
              events: events(
                onClick: () => setState(() => _previewOpen = false),
              ),
              [Component.text('✕')],
            ),
          ]),
          div(classes: 'respondent-question-number', [
            Component.text(
              'Question ${_previewIndex + 1} of ${items.length} · '
              '${_short(item.itemId)}',
            ),
          ]),
          div(
            classes: 'respondent-progress',
            attributes: {
              'role': 'progressbar',
              'aria-label': 'Preview progress',
              'aria-valuemin': '0',
              'aria-valuemax': '100',
              'aria-valuenow':
                  '${items.isEmpty ? 0 : (((_previewIndex + 1) / items.length) * 100).round()}',
            },
            [
              span(
                attributes: {
                  'style':
                      'width: ${items.isEmpty ? 0 : (((_previewIndex + 1) / items.length) * 100).toStringAsFixed(1)}%',
                },
                const [],
              ),
            ],
          ),
          p(classes: 'cq-preview-routing', [
            Component.text(_previewRoutingNote(items)),
          ]),
          h3(classes: 'respondent-question-title', [Component.text(item.stem)]),
          fieldset([
            legend(classes: 'sr-only', [
              Component.text('Choose an answer for the previewed question'),
            ]),
            // No option is preselected, including an additional question whose
            // owner-intended option is known: that value is entrepreneur-only
            // metadata and must never appear as a respondent's answer.
            for (final option in item.options)
              label([
                input(
                  attributes: {
                    'type': multiple ? 'checkbox' : 'radio',
                    'name': 'respondent-option',
                  },
                ),
                span([Component.text(option.display)]),
              ]),
            if (item.options.isEmpty)
              p([
                Component.text(
                  'This question carries no answer options in the composed '
                  'document.',
                ),
              ]),
          ]),
          div(classes: 'respondent-dialog-actions', [
            button(
              classes: 'outline-button',
              attributes: {
                'type': 'button',
                if (_previewIndex == 0) 'disabled': '',
              },
              events: events(
                onClick: _previewIndex == 0
                    ? null
                    : () => setState(() => _previewIndex--),
              ),
              [Component.text('Previous')],
            ),
            button(
              classes: 'blue-button',
              attributes: const {'type': 'button'},
              events: events(
                onClick: () => setState(() {
                  if (last) {
                    _previewOpen = false;
                  } else {
                    _previewIndex++;
                  }
                }),
              ),
              [Component.text(last ? 'Finish preview' : 'Next question')],
            ),
          ]),
        ],
      ),
    ]);
  }
}
