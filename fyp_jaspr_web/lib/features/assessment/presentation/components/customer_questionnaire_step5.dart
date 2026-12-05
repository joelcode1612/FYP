import 'dart:async';
import 'dart:convert';
import 'package:sitewise_jaspr_web/features/recommendations/data/full_analysis_actions.dart'
    show copyText;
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
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_objective_mapping.dart';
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

  /// Read-only view filter: 0 all, 1 permanent, 2 additional. It never changes
  /// questionnaire membership, order, publication payload or routing.
  int _objectiveFilter = 0;

  List<Map<String, dynamic>> _objectiveScope = const [];
  String? _objectiveScopeNote;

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
      _announce('stage5-independent-adopted');
      // Adopting one design moves the routing summary and the publication
      // readiness that depends on it — and nothing else. The composed document,
      // the collection state and the execution contract are unchanged, and
      // re-reading them replaced verified content (and the reader's unsaved
      // respondent-target draft) for no new information.
      await _loadDesigns(id, _loadRequest);
      if (!mounted) return;
      await _loadRouting(id, _loadRequest);
      if (!mounted) return;
      await _loadPublication(id, _loadRequest);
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
  String _candidateDraft = '100';
  bool _candidateEdited = false;
  String? _targetValidation;
  String? _collectionCode;
  bool _collectionLoading = true;
  bool _checkingPublication = false;
  String? _diagnosticCopyNote;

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
      if (!mounted) return;
      // Same reasoning as the independent-design adoption: only the routing
      // view and the readiness that reads it moved.
      await _loadDesigns(id, _loadRequest);
      if (!mounted) return;
      await _loadRouting(id, _loadRequest);
      if (!mounted) return;
      await _loadPublication(id, _loadRequest);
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

  /// Per-resource read tickets.
  ///
  /// [_loadRequest] changes only on a full page load, so two overlapping
  /// targeted reads of the same resource both carried the same value and the
  /// slower one won. Each resource now has its own monotonic ticket, and a
  /// response is applied only if it is still the newest one for that resource.
  int _collectionTicket = 0;
  int _publicationTicket = 0;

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
  Future<void> _loadObjectiveScope(
    String id,
    String confirmation,
    String context,
    int request,
  ) async {
    if (context.isEmpty) return;
    try {
      final result = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/$id/qg-v7/objectives?confirmation_id=${Uri.encodeQueryComponent(confirmation)}&context_id=${Uri.encodeQueryComponent(context)}',
      );
      if (!mounted || request != _loadRequest || id != _m2Id) return;
      final body = result['body'];
      setState(() {
        if (result['ok'] == true && body is Map && body['objectives'] is List) {
          _objectiveScope = (body['objectives'] as List)
              .whereType<Map>()
              .map((r) => Map<String, dynamic>.from(r))
              .toList();
          _objectiveScopeNote = null;
        } else {
          _objectiveScopeNote =
              'Additional objective scope could not be verified. Question mappings remain visible; no scientific coverage is inferred.';
        }
      });
    } catch (_) {
      if (mounted && request == _loadRequest)
        setState(
          () => _objectiveScopeNote =
              'Additional objective scope could not be verified.',
        );
    }
  }

  Future<void> _load() async {
    final request = ++_loadRequest;
    setState(() {
      _phase = _Phase.loading;
      _document = null;
      _message = null;
      _code = null;
      _objectiveScope = const [];
      _objectiveScopeNote = 'Additional objective scope has not been verified.';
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
      _collectionCode = null;
      _collectionLoading = true;
      _collectionBusy = false;
      _candidateEdited = false;
      _candidateDraft = '100';
      _targetValidation = null;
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

      unawaited(_loadObjectiveScope(m2Id, confirmationId, _contextId, request));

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
    // Initial loading renders the page title and skeletons only. Everything
    // else on this page is a statement about a document: the summary counts,
    // the publication gate, the respondent-target form, the fielding controls.
    // Rendering them before the questionnaire has been read produced "—" where
    // a count belongs, "not composed yet" where a verdict belongs, and a
    // Publish button above a document that did not exist yet.
    final loading = _phase == _Phase.loading;
    return div(classes: 'cq5', [
      section(
        attributes: const {'aria-label': 'Customer questionnaire review'},
        [
          _heading(),
          if (!loading) _metaStrip(),
          div(classes: 'cqr-layout', [
            div(classes: 'cqr-main', [_mainCard()]),
            if (loading) _asideLoading() else _aside(),
          ]),
        ],
      ),
      if (_previewOpen && _items.isNotEmpty) _previewDialog(),
    ]);
  }

  /// The rail's shape before anything is known: same containers, skeletons.
  ///
  /// No publication control, no respondent-target input and no fielding panel —
  /// each of those writes, and none of them can be offered for a questionnaire
  /// the page has not read.
  Component _asideLoading() => aside(
    classes: 'cqr-rail',
    attributes: const {'aria-busy': 'true', 'aria-label': 'Publication requirements'},
    [
      div(classes: 'stack stack--md', [
        const Skeleton(variant: 'title'),
        const Skeleton(variant: 'row', count: 3),
        const Skeleton(variant: 'block'),
        p(classes: 'small asw-muted', [
          Component.text('Loading the questionnaire…'),
        ]),
      ]),
    ],
  );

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
        h2([Component.text('Review & Publish Questionnaire')]),
        p(classes: 'cqr-head__sub', [Component.text(_headerLine())]),
      ]),
    ]),
  ]);

  /// One stable subtitle. Counts, readiness and revision belong to the summary
  /// and the publication card, not to the page heading.
  String _headerLine() =>
      'Review your finalized customer questionnaire before publishing.';

  /// The five composition facts, as one strip beside the document they describe.
  ///
  /// This replaces the seven-row summary list that used to sit in the rail. A
  /// summary of the document is a property of the document, not a decision, so
  /// it belongs next to the questions rather than in the column that holds the
  /// publication gate.
  Component _metaStrip() {
    final document = _document;
    final mapping = Stage5ObjectiveMapping(
      document?.items ?? const <ComposedItem>[],
      _objectiveScope,
    );
    final permanent = mapping.rows
        .where(
          (row) =>
              RegExp(r'^O0?[1-6]$').hasMatch(row.id) && row.items.isNotEmpty,
        )
        .length;
    final additional = mapping.rows
        .where((row) => row.id.startsWith('AO') && row.items.isNotEmpty)
        .length;

    return div(
      classes: 'cqr-meta',
      attributes: const {'aria-label': 'Questionnaire summary'},
      [
        _metaCell(
          'Included questions',
          document == null ? '—' : '${document.items.length}',
          sub: 'In the finalized questionnaire',
        ),
        _metaCell(
          'Permanent objectives represented',
          '$permanent',
          sub: 'Distinct objectives with an included question',
        ),
        _metaCell(
          'Additional objectives represented',
          '$additional',
          sub: 'Distinct objectives with an included question',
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

  /// One questionnaire card: its title, its single preview action, the finalized
  /// list, and the one way back when the owner came here from Stage 4.
  Component _mainCard() => section(classes: 'cqr-card', [
    div(classes: 'cqr-card__head', [
      h3([Component.text('Customer Questionnaire')]),
      if (_items.isNotEmpty)
        button(
          classes: 'cq-secondary cqr-preview',
          attributes: const {'type': 'button'},
          events: events(onClick: _openPreview),
          [
            Icon('visibility', size: 'sm'),
            Component.text('Preview as Respondent'),
          ],
        ),
    ]),
    ..._body(),
    if (_phase == _Phase.ready && component.onBack != null)
      div(classes: 'cqr-foot', [
        button(
          classes: 'cq-secondary',
          attributes: const {'type': 'button'},
          events: events(onClick: component.onBack),
          [
            Icon('arrow_back', size: 'sm'),
            Component.text('Back to Stage 4'),
          ],
        ),
      ]),
  ]);

  void _openPreview() => setState(() {
    _previewIndex = 0;
    _previewOpen = true;
  });

  // ------------------------------------------------------------------ body

  List<Component> _body() {
    switch (_phase) {
      case _Phase.loading:
        return [
          div(
            classes: 'cqr-pad stack stack--md',
            attributes: const {'aria-busy': 'true'},
            [
              const Skeleton(variant: 'title'),
              const Skeleton(variant: 'text', count: 2),
              const Skeleton(variant: 'row', count: 4),
              const Skeleton(variant: 'block'),
              p(classes: 'small asw-muted', [
                Component.text('Composing the questionnaire…'),
              ]),
            ],
          ),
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
        return [_preparationStatus(), ..._listView(document)];
    }
  }

  /// One preparation line, read from the backend verdict on the composed
  /// document. The existence of a questionnaire object is never enough.
  Component _preparationStatus() {
    final document = _document;
    if (document == null) return const Component.empty();
    final requirements = document.questionnaireReadiness.requirements;
    final satisfied = requirements.isNotEmpty &&
        requirements.every((requirement) => requirement.isSatisfied);
    final outdated = _phase == _Phase.stale || _readinessOutdated;
    return div(
      classes: 'cqr-prep',
      attributes: const {'role': 'status', 'aria-live': 'polite'},
      [
        Icon(satisfied && !outdated ? 'check_circle' : 'report_problem', size: 'sm'),
        span([
          Component.text(
            outdated
                ? 'Questionnaire preparation is outdated for this revision.'
                : satisfied
                ? 'Questionnaire preparation completed.'
                : 'Questionnaire preparation requires action.',
          ),
        ]),
        if (document.assessmentRevision > 0)
          small([Component.text('Revision ${document.assessmentRevision}')]),
      ],
    );
  }

  bool get _readinessOutdated => _publishCode != null || _publishNote != null;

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

  /// One authoritative list, in the server's finalized order. A dynamic
  /// composition may contain zero historical fixed-core questions, so there is
  /// no empty "Core questions" section and no legacy catalogue to insert.
  List<Component> _listView(ComposedQuestionnaire document) {
    final all = document.items;
    final mapping = Stage5ObjectiveMapping(all, _objectiveScope);
    final names = <String, String>{
      for (final row in mapping.rows) row.id: row.name,
    };
    bool isPermanent(ComposedItem item) => RegExp(r'^O0?[1-6]$').hasMatch(
      canonicalMappingId(item.objectiveId ?? ''),
    );
    final visible = all.where((item) => switch (_objectiveFilter) {
      1 => isPermanent(item),
      2 => !isPermanent(item),
      _ => true,
    }).toList();

    return [
      _sectionHead('Customer Questionnaire', '${all.length}', 'Finalized order'),
      div(classes: 'cqr-filter', attributes: const {
        'role': 'group',
        'aria-label': 'Filter by objective category',
      }, [
        for (final entry in const [
          (0, 'All objectives'),
          (1, 'Permanent objectives'),
          (2, 'Additional objectives'),
        ])
          button(
            classes: 'cq-secondary${_objectiveFilter == entry.$1 ? ' is-active' : ''}',
            attributes: {
              'type': 'button',
              'aria-pressed': (_objectiveFilter == entry.$1).toString(),
            },
            events: events(
              onClick: () => setState(() => _objectiveFilter = entry.$1),
            ),
            [Component.text(entry.$2)],
          ),
      ]),
      if (visible.isEmpty)
        div(classes: 'cqr-pad', [
          p([
            Component.text(
              'No question in this questionnaire matches the selected '
              'objective category.',
            ),
          ]),
        ])
      else
        div(classes: 'cqr-list', [
          for (final item in visible)
            _questionCard(
              all.indexOf(item) + 1,
              item,
              names[canonicalMappingId(item.objectiveId ?? '')] ??
                  'Objective not recorded',
            ),
        ]),
    ];
  }

  /// One card for every included question, whatever its historical class.
  Component _questionCard(int number, ComposedItem item, String objectiveName) {
    final open = _expanded.contains(item.itemId);
    return div(classes: 'cqr-row-wrap', [
      div(classes: 'cqr-row', [
        span(classes: 'cqr-id', [Component.text('$number')]),
        div([
          p(classes: 'cqr-stem', [Component.text(item.stem)]),
          p(classes: 'cqr-qmeta', [
            Component.text('$objectiveName · ${_shortFormat(item.responseFormat)}'),
          ]),
        ]),
        button(
          classes: 'cqr-chev',
          attributes: {
            'type': 'button',
            'aria-expanded': open.toString(),
            'aria-label': '${open ? 'Hide' : 'Show'} response options for '
                'question $number',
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
      if (open)
        div(classes: 'cqr-inline', [
          if (item.options.isNotEmpty)
            ul([for (final option in item.options) li([Component.text(option.display)])])
          else
            p([Component.text('No response options were composed for this question.')]),
          details(classes: 'cq-detail-box', [
            summary([Component.text('Measurement and provenance')]),
            _itemDetailBox(item),
          ]),
        ]),
    ]);
  }

  /// The individual Adaptive Questionnaire Design cards.
  ///
  /// First in the report on purpose: the design is what the assessment *is*, and
  /// the question list that follows is its consequence. The count in the header is
  /// the number of cards actually rendered, so a failed read shows zero next to a
  /// sentence saying why rather than a figure standing in for a document.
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

  /// A short, readable form of the response format for the row's right column.
  /// The full server token stays in the details view, unedited.
  static String _shortFormat(String raw) {
    if (raw.contains('MATRIX')) return 'Matrix';
    if (raw.contains('MULTI')) return 'Multi-select';
    return 'Single choice';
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

  /// The sidebar is one read-only flow section and one publication card.
  /// Preparation, collection and fielding controls are not mounted here.
  Component _aside() {
    final document = _document;
    final report = _publication;
    final published = report != null &&
        (report.isAlreadyPublished || report.receiptVerified);
    final checking = _checkingPublication;
    final publishing = _publishing;

    return aside(
      classes: 'cqr-rail',
      attributes: const {'aria-label': 'Publication readiness'},
      [
        _flowSection(),
        section(classes: 'cqr-card', [
          div(classes: 'cqr-card__head', [
            h3([Component.text('Publication Readiness')]),
            span(classes: 'cqr-card__state', [
              Component.text(_publishStateLabel()),
            ]),
          ]),
          _readinessDetails(document),
          if (checking)
            p(classes: 'cqr-pad',
              attributes: const {'role': 'status', 'aria-live': 'polite'},
              [Component.text('Checking publication status…')])
          else if (publishing)
            p(classes: 'cqr-pad',
              attributes: const {'role': 'status', 'aria-live': 'polite'},
              [Component.text('Publishing questionnaire…')])
          else if (published)
            div(classes: 'cqr-pad', [
              p([Component.text(
                'This questionnaire version is published. Publication does '
                'not enable customer collection.')]),
              p(classes: 'small asw-muted', [Component.text(
                'Collection management is a separate post-publication surface '
                'and is not offered here.')]),
            ])
          else if (_publishAvailable)
            div(classes: 'cqr-gate__act', [
              p([Component.text(
                'Publishing finalizes the reviewed questionnaire version.')]),
              button(
                classes: 'cq-publish',
                attributes: const {'type': 'button'},
                events: events(onClick: _publish),
                [Component.text('Publish Questionnaire')],
              ),
            ])
          else
            div(classes: 'cqr-pad', [p([Component.text(_publishCaption(document))])]),
          if (!checking && !publishing && _m2Id != null)
            button(
              classes: 'cq-secondary cqr-status-refresh',
              attributes: const {'type': 'button'},
              events: events(
                onClick: () => _loadPublication(_m2Id!, _loadRequest),
              ),
              [Component.text('Refresh Status')],
            ),
          _publishDetails(),
        ]),
      ],
    );
  }

  /// Read-only description of the adopted execution policy. No diagram, no
  /// preparation action, no independent routing algorithm.
  Component _flowSection() => details(classes: 'cqr-card cqr-flow', [
    summary(classes: 'cqr-card__head', [Component.text('Questionnaire Flow')]),
    if (_routing.unknown)
      p(classes: 'cqr-pad', [Component.text(
        'The adopted flow could not be verified'
        '${_routingNote == null ? '' : ': $_routingNote'}.')])
    else ...[
      if (_items.isNotEmpty)
        p(classes: 'cqr-pad', [
          Component.text('Start question: ${_items.first.stem}'),
        ]),
      p(classes: 'cqr-pad', [Component.text(
        _routing.hasAdoptedRule
            ? '${_routing.adoptedInForce} adopted rule(s) apply to '
                '${_routing.questionsAffected.length} question(s). '
                'Conditional branching, question skipping, screen-outs and '
                'early completion follow the adopted policy.'
            : 'No adaptive rule is in force. The questionnaire is read in '
                'finalized order and ends with normal completion.')]),
    ],
  ]);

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
            strong([Component.text(requirement.title)]),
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
    if (_checkingPublication) return 'Checking publication status…';
    if (_publishNote != null || _publishCode != null) {
      return switch (_publishBlock) {
        PublicationBlock.stalePreview => 'Questionnaire revision changed',
        PublicationBlock.document => 'Questionnaire requirements unresolved',
        PublicationBlock.unauthenticated => 'Sign in again',
        PublicationBlock.ownership => 'Assessment access unavailable',
        _ => 'Publication service unavailable',
      };
    }
    final report = _publication;
    if (report == null) return 'Checking publication status…';
    if (report.isAlreadyPublished || report.receiptVerified)
      return 'Successfully published';
    if (report.isPublishable) return 'Ready to publish';
    return 'Questionnaire requirements unresolved';
  }

  /// The server's refusal, with its code, behind a disclosure.
  ///
  /// The caption carries the actionable sentence; this carries the machine code
  /// and the category, for a reader who is reporting the problem rather than
  /// fixing it. Nothing here is invented: an absent refusal renders nothing.
  String _publicationDiagnostics() =>
      const JsonEncoder.withIndent('  ').convert({
        'code': _publishCode,
        'http_status': _publishStatus,
        'message': _publishNote,
        'publication_state': _publication?.state,
        'blockers': [
          for (final blocker
              in _publication?.publicationBlockers ?? <PublicationBlocker>[])
            {
              'code': blocker.code,
              'message': blocker.message,
              'items': [
                for (final item in blocker.items)
                  {
                    'code': item.code,
                    'question': item.questionId,
                    'action': item.action,
                  },
              ],
            },
        ],
        'questionnaire_requirements': [
          for (final requirement
              in _document?.questionnaireReadiness.requirements ?? [])
            {'code': requirement.code, 'missing': requirement.missing},
        ],
      });

  Component _publishDetails() => details(classes: 'cqr-ready cqr-ready--code', [
    summary(classes: 'cqr-ready__summary', [
      Component.text('Technical details'),
    ]),
    pre(classes: 'cqr-diagnostics', [
      Component.text(_publicationDiagnostics()),
    ]),
    button(
      classes: 'cq-secondary',
      attributes: const {'type': 'button'},
      events: events(
        onClick: () async {
          final copied = await copyText(_publicationDiagnostics());
          if (mounted)
            setState(
              () => _diagnosticCopyNote = copied
                  ? 'Diagnostic details copied.'
                  : 'Select and copy the details above. Clipboard access is unavailable.',
            );
        },
      ),
      [Component.text('Copy diagnostic details')],
    ),
    if (_diagnosticCopyNote != null)
      p(
        attributes: const {'role': 'status'},
        [Component.text(_diagnosticCopyNote!)],
      ),
  ]);

  /// True when the server says this questionnaire can be published now.
  ///
  /// Two conditions, both answered by the server rather than by this component:
  /// the document is publishable (nothing in it is unauthorised), and the
  /// publication report admits at least one authorised question. The previous
  /// version also required a locally typed candidate target and a hard-coded
  /// `false` "endpoint wired" flag, which is why the control could never open
  /// (DD-096).
  bool get _publishAvailable =>
      !_publishing &&
      !_checkingPublication &&
      _publishCode == null &&
      _publishNote == null &&
      (_publication?.isPublishable ?? false);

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
    if (_publishing)
      return 'Please wait while this questionnaire version is published.';
    if (_checkingPublication)
      return 'Checking whether this version can be published.';
    if (_publishCode != null) return _publishCaptionForCode(_publishCode!);
    if (_publishNote != null)
      return 'Publication status could not be checked. Try checking again.';
    if (document == null) return 'Load the questionnaire before publishing.';
    final report = _publication;
    if (report == null) return 'Publication status has not been checked yet.';
    if (report.isAlreadyPublished || report.receiptVerified) {
      final stamp = document.publicationReadiness.testOnly
          ? ' This is a TEST ONLY release.'
          : '';
      return 'This questionnaire version has already been published. Publishing again will not create a duplicate.$stamp${_fieldingNote(report)}';
    }
    if (report.isPublished)
      return 'Publication could not be verified. Check publication status before trying again.';
    if (!report.isPublishable)
      return 'Resolve the questionnaire requirements below, then check publication status again.';
    if (document.publicationReadiness.testOnly)
      return 'TEST ONLY: this creates a test release, not approval to collect customer responses.${_documentCompletionNote(document)}';
    return 'Publishing finalizes this version. It does not enable customer collection.${_documentCompletionNote(document)}';
  }

  String _publishCaptionForCode(String code) => switch (publicationBlockFor(
    status: _publishStatus,
    code: code,
  )) {
    PublicationBlock.unauthenticated =>
      'Sign in again, then check publication status.',
    PublicationBlock.ownership =>
      'This account cannot access the selected assessment.',
    PublicationBlock.stalePreview =>
      'The questionnaire changed. Check publication status to review the current version.',
    PublicationBlock.document =>
      'Resolve the questionnaire requirements, then check publication status again.',
    _ =>
      'The publication service is unavailable. Your questionnaire is still available to review. Try checking again later.',
  };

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

  /// Validate the draft exactly; never silently clamp or replace invalid input.
  int? _clampCandidate(String raw) => parseRespondentTarget(raw);

  void _editTarget(String value) => setState(() {
    _candidateDraft = value;
    _candidateEdited = true;
    _targetValidation = _clampCandidate(value) == null
        ? 'Enter a whole number from 1 to 9,999.'
        : null;
    _collectionNote = null;
  });

  /// Campaign-bound planning only. A target never grants publication authority.
  Component _candidateTargetBlock() {
    final ended = _collection?.isEnded == true;
    final editingDisabled = _collectionBusy || ended;
    final parsed = _clampCandidate(_candidateDraft);
    final dirty = _candidateEdited && parsed != _candidateTarget;
    final canSave =
        !editingDisabled &&
        !_collectionLoading &&
        _collection != null &&
        parsed != null &&
        parsed != _candidateTarget;
    final state = _collectionBusy
        ? 'Saving…'
        : ended
        ? 'Collection ended'
        : _targetValidation != null
        ? 'Check your target'
        : dirty
        ? 'Unsaved changes'
        : _candidateTarget != null
        ? 'Saved'
        : 'Not saved';
    return div(classes: 'cq-candidate', [
      p(classes: 'cq-candidate__meta', [
        Component.text(
          _collectionLoading
              ? 'Loading saved target…'
              : _collection == null
              ? 'Saved target unavailable'
              : 'Saved target: ${_candidateTarget == null ? 'Not set' : '${_candidateTarget!} people'}',
        ),
      ]),
      label(
        attributes: const {'for': 'cq-respondent-target'},
        [Component.text('Draft respondent target')],
      ),
      div(classes: 'cq-candidate__row', [
        input(
          type: InputType.number,
          classes: 'cq-candidate__num',
          attributes: {
            'id': 'cq-respondent-target',
            'min': '$_candidateMin',
            'max': '$_candidateMax',
            'step': '1',
            'inputmode': 'numeric',
            'value': _candidateDraft,
            'aria-label': 'Draft respondent target',
            'aria-describedby': 'cq-target-help cq-target-feedback',
            'aria-invalid': (_targetValidation != null).toString(),
            if (editingDisabled) 'disabled': '',
          },
          events: events<String>(onInput: _editTarget),
        ),
        span(classes: 'cq-candidate__unit', [Component.text('people')]),
      ]),
      small(id: 'cq-target-help', [
        Component.text('Whole numbers from 1 to 9,999.'),
      ]),
      div(classes: 'cq-candidate__presets', [
        for (final preset in const [50, 100, 200, 500])
          button(
            classes: 'cq-candidate__preset',
            attributes: {
              'type': 'button',
              'aria-label': 'Set draft target to $preset',
              'aria-pressed': (parsed == preset).toString(),
              if (editingDisabled) 'disabled': '',
            },
            events: events(
              onClick: editingDisabled ? null : () => _editTarget('$preset'),
            ),
            [Component.text('$preset')],
          ),
      ]),
      button(
        classes: 'cq-candidate__set',
        attributes: {'type': 'button', if (!canSave) 'disabled': ''},
        events: events(onClick: canSave ? _saveTarget : null),
        [
          Component.text(
            _collectionBusy
                ? 'Saving…'
                : _candidateTarget == null
                ? 'Save Target'
                : 'Update Target',
          ),
        ],
      ),
      p(
        id: 'cq-target-feedback',
        classes: 'cq-candidate__note',
        attributes: const {'role': 'status', 'aria-live': 'polite'},
        [Component.text(_targetValidation ?? _collectionNote ?? state)],
      ),
      if (ended)
        p([
          Component.text(
            'Collection has ended. The saved target cannot be changed.',
          ),
        ]),
      if (_collectionCode == Stage5CollectionCodes.campaignNotFound)
        p([
          Component.text(
            'Publish the questionnaire before saving a respondent target. Your draft is not saved yet.',
          ),
        ])
      else if (!_collectionLoading && _collection == null)
        p([
          Component.text(
            'The target service is unavailable. Saving is disabled until collection status can be checked.',
          ),
        ]),
    ]);
  }

  /// Asks the publication service what publishing would do. Read-only.
  ///
  /// A failure here is recorded, never thrown: the composed document is already
  /// on screen and is still valid, so an unavailable publication service must
  /// degrade the publish card rather than the page.
  Future<void> _loadPublication(String m2Id, int request) async {
    if (!mounted || request != _loadRequest) return;
    final ticket = ++_publicationTicket;
    setState(() => _checkingPublication = true);
    try {
      final result = await component.publication.preview(assessmentId: m2Id);
      if (!mounted ||
          request != _loadRequest ||
          ticket != _publicationTicket)
        return;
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
            : result.failure?.message ??
                  'Publication status could not be checked.';
      });
    } on Object catch (error) {
      if (!mounted ||
          request != _loadRequest ||
          ticket != _publicationTicket)
        return;
      setState(() {
        _publication = null;
        _publishCode = null;
        _publishStatus = null;
        _publishBlock = PublicationBlock.unavailable;
        _publishNote = 'Publication status could not be checked: $error';
      });
    } finally {
      if (mounted && request == _loadRequest && ticket == _publicationTicket)
        setState(() => _checkingPublication = false);
    }
    if (!mounted || request != _loadRequest) return;
    try {
      await _loadFielding();
    } on Object catch (_) {
      if (mounted && request == _loadRequest)
        setState(
          () => _fieldingError =
              'Collection authorization status could not be checked.',
        );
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
    if (!mounted || request != _loadRequest) return;
    final ticket = ++_collectionTicket;
    setState(() => _collectionLoading = true);
    try {
      final result = await component.collection.read(assessmentId: m2Id);
      if (!mounted || request != _loadRequest || ticket != _collectionTicket)
        return;
      setState(() {
        _collection = result.ok ? result.value : null;
        _collectionCode = result.failure?.code;
        _collectionNote = result.ok
            ? null
            : 'The saved target could not be loaded.';
        _candidateTarget = result.ok ? result.value?.respondentTarget : null;
        if (!_candidateEdited) _candidateDraft = '${_candidateTarget ?? 100}';
      });
    } on Object catch (_) {
      if (!mounted || request != _loadRequest || ticket != _collectionTicket)
        return;
      setState(() {
        _collection = null;
        _collectionCode = null;
        _collectionNote =
            'The target service could not be reached. Try reloading the questionnaire.';
      });
    } finally {
      if (mounted && request == _loadRequest && ticket == _collectionTicket)
        setState(() => _collectionLoading = false);
    }
  }

  Future<void> _saveTarget() async {
    final m2Id = _m2Id;
    final target = _clampCandidate(_candidateDraft);
    if (target == null) {
      setState(
        () => _targetValidation = 'Enter a whole number from 1 to 9,999.',
      );
      return;
    }
    if (m2Id == null ||
        _collectionBusy ||
        _collectionLoading ||
        _collection == null ||
        _collection!.isEnded)
      return;
    final request = _loadRequest;
    setState(() {
      _collectionBusy = true;
      _collectionNote = null;
    });
    try {
      final result = await component.collection.setTarget(
        assessmentId: m2Id,
        target: target,
        requestId: _requestId(),
      );
      if (!mounted || request != _loadRequest) return;
      setState(() {
        if (result.ok) {
          _collection = result.value;
          _candidateTarget = result.value?.respondentTarget;
          if (_candidateTarget != null) {
            _candidateDraft = '$_candidateTarget';
            _candidateEdited = false;
            _targetValidation = null;
            _collectionNote = 'Target saved.';
          } else {
            _collectionNote =
                'The service did not confirm a saved target. Reload before trying again.';
          }
        } else {
          _collectionCode = result.failure?.code;
          if (_collectionCode == Stage5CollectionCodes.campaignNotFound) {
            _collection = null;
            _candidateTarget = null;
          }
          if (_collectionCode == Stage5CollectionCodes.targetLocked) {
            _collection = CollectionSnapshot({
              ...?_collection?.raw,
              'lifecycle_state': 'ENDED',
            });
          }
          _collectionNote =
              _collectionCode == Stage5CollectionCodes.targetInvalid
              ? 'Enter a whole number from 1 to 9,999.'
              : 'The target could not be saved. Your draft has been kept. Try again later.';
        }
      });
      if (result.ok) _announce('collection-target-saved');
    } on Object catch (_) {
      if (mounted && request == _loadRequest)
        setState(
          () => _collectionNote =
              'The target service could not be reached. Your draft has been kept.',
        );
    } finally {
      if (mounted && request == _loadRequest)
        setState(() => _collectionBusy = false);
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
                Component.text('Linear reading preview'),
              ]),
              h2([Component.text('Preview')]),
              p([Component.text('Preview only. Your answers will not be submitted.')]),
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
              [Component.text(last ? 'Finish Preview' : 'Continue')],
            ),
          ]),
        ],
      ),
    ]);
  }
}
