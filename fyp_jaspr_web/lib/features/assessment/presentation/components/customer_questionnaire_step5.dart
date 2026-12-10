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
import 'package:sitewise_jaspr_web/features/assessment/application/readiness_blocker_copy.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_collection_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_questionnaire.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_publication_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_objective_mapping.dart';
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

  /// The collection transport: the authoritative respondent target and the
  /// progress derived from persisted records.
  ///
  /// A separate port for the same reason publication is one: configuring a
  /// collection is a different act from publishing the instrument, and it runs
  /// as a different principal.
  final Stage5CollectionPort collection;

  /// The server's report gate. The button never computes eligibility locally;
  /// it reads this endpoint and fails closed when the read is unavailable.
  final Stage5ReportEligibilityPort reportEligibility;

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
    this.reportEligibility = const Stage5ReportEligibilityApi(),
    this.onBack,
    this.busy = false,
  });

  @override
  State<CustomerQuestionnaireStep5> createState() =>
      _CustomerQuestionnaireStep5State();
}

/// Which of the mutually exclusive states the panel is in.
enum _Phase { loading, ready, stale, blocked, failed }

/// Whether the additional-objective scope read has answered.
///
/// An empty but successfully read scope is verified zero. A failed read is not
/// zero: it must never lower the additional-objective count or make an
/// unapproved identity look approved.
enum _ObjectiveScopeState { pending, verified, unavailable }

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

  /// Scope read state, kept apart from the rows themselves. `verified` with an
  /// empty list is a real zero; `unavailable` is a diagnostic, not a count.
  _ObjectiveScopeState _objectiveScopeState = _ObjectiveScopeState.pending;
  String? _objectiveScopeNote;

  bool get _scopeVerified =>
      _objectiveScopeState == _ObjectiveScopeState.verified;

  /// Respondent preview dialog.
  bool _previewOpen = false;
  int _previewIndex = 0;

  // -- publication (DD-096) --------------------------------------------------
  //
  // The resolved M2 assessment id, which is what the publication routes take.
  // Kept so the publish control does not have to re-resolve the link.
  String? _m2Id;
  int? _confirmedDesignRevision;

  // The server's own answer to "what would publishing do", read as the
  // publication principal. Null means "not asked yet", which is different from
  // "asked and refused" and is never rendered as the latter.
  PublicationReport? _publication;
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

  // -- customer participation (CP-02, CP08-V3) ------------------------------
  //
  // Publishing the questionnaire authorises distribution of that release, so
  // there is no separate fielding decision to make here. These fields hold the
  // server's read-back of what actually happened: which release is bound, and
  // how many respondents were assigned. Nothing here grants authority locally.
  Map<String, dynamic>? _participation;
  String? _participationNote;
  String? _participationCode;
  bool _participationBusy = false;

  /// CP08: distribution status read from the server. Counts are never summed on
  /// the client; they are the committed participant/session totals.
  Map<String, dynamic>? _distribution;
  bool _distributionBusy = false;
  bool _distributionLoading = false;
  String? _distributionNote;
  int _distributionTicket = 0;
  String? _distributionCampaignId;

  String _inviteEmail = '';
  String? _inviteNote;

  // CP-01: measurement and report mapping are two further owner decisions in
  // the same authority ledger. None of them grants report admission.
  bool _measurementAck = false;
  bool _mappingAck = false;
  String? _scientificNote;
  Map<String, List<String>> _reportSections = const <String, List<String>>{};
  static const List<String> _canonicalSections = <String>[
    'R01', 'R02', 'R03', 'R04', 'R05', 'R06',
    'R07', 'R08', 'R09', 'R10', 'R11', 'R12',
  ];

  // -- respondent target -----------------------------------------------------
  //
  // The saved target is the minimum number of valid completed respondents
  // required for report access. It is persisted by the collection service and
  // never computed here. Null means "not saved yet", which is different from
  // zero and is never rendered as zero.
  int? _candidateTarget;

  /// The target persisted before publication (PUB-V2-07). Null means the owner
  /// has not configured one yet, which is different from zero.
  int? _publicationTarget;
  bool _publicationTargetBusy = false;
  String? _publicationTargetNote;

  /// The value the slider and number box are showing but that has not been
  /// committed with "Set" yet.
  String _candidateDraft = '100';
  bool _candidateEdited = false;
  String? _targetValidation;
  String? _collectionCode;
  bool _collectionLoading = true;
  bool _checkingPublication = false;
  String? _diagnosticCopyNote;

  /// Whether the Publication diagnostics disclosure is expanded.
  ///
  /// The element is `<details>`, whose open state lives in the DOM and not in
  /// this component. Refreshing the verification replaces the report, which
  /// rebuilds the body and — without this flag — dropped the panel shut under
  /// the pointer, so the button appeared to do nothing except hide its own
  /// output. Holding the state here makes the refresh leave the panel as the
  /// owner left it.
  bool _diagnosticsOpen = false;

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

  Map<String, dynamic>? _executionContract;
  String? _executionContractError;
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

  /// The server's report gate. Kept separate from [_collection]: a readable
  /// target with an unmet report gate is an expected state, not an error.
  ReportEligibilitySnapshot? _reportEligibility;
  bool _reportEligibilityLoading = true;

  /// Adaptive routing for this assessment. Independent of the composition, like
  /// the collection read: a questionnaire can be composed and blocked while
  /// routing is readable, and the card must say what it knows either way.
  RoutingDesignSummary _routing = RoutingDesignSummary.unread;
  String? _routingNote;

  bool _collectionBusy = false;

  // -- business context (BCB) ------------------------------------------------
  //
  // Only the context id is retained: it scopes the additional-objective read.
  // The composed route itself gates on the confirmation, so a BCB status read
  // failure does not blank a document the server already composed.
  String _contextId = '';

  /// The confirmation the current document was composed against. The scope
  /// read is only applied while these bindings still match.
  String _confirmationId = '';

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
  int _reportEligibilityTicket = 0;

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
    if (!mounted || request != _loadRequest) return;
    final composedScope = _document?.objectiveScope;
    // The composed snapshot owns membership. QG provides labels, not a second
    // admission decision. Only older payloads without a scope use QG fallback.
    if (composedScope != null && !composedScope.verified) return;
    final fallback = composedScope == null;
    if (context.isEmpty) {
      if (fallback) {
        setState(() {
          _objectiveScopeState = _ObjectiveScopeState.unavailable;
          _objectiveScopeNote = 'Objective scope could not be read without a current business context.';
        });
      }
      return;
    }
    try {
      final result = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/$id/qg-v7/objectives?confirmation_id=${Uri.encodeQueryComponent(confirmation)}&context_id=${Uri.encodeQueryComponent(context)}',
      );
      if (!mounted || request != _loadRequest || id != _m2Id ||
          confirmation != _confirmationId || context != _contextId) {
        return;
      }
      final body = result['body'];
      if (result['ok'] != true || body is! Map || body['objectives'] is! List ||
          body['assessment_id'] != id || body['confirmation_id'] != confirmation ||
          body['context_id'] != context || body['revision'] != _confirmedDesignRevision) {
        if (fallback) {
          setState(() {
            _objectiveScopeState = _ObjectiveScopeState.unavailable;
            _objectiveScopeNote = 'Objective scope could not be verified for this questionnaire.';
          });
        }
        return;
      }
      final rows = (body['objectives'] as List)
          .whereType<Map>()
          .map((row) => Map<String, dynamic>.from(row)).toList();
      setState(() {
        if (fallback) {
          _objectiveScope = rows;
          _objectiveScopeState = _ObjectiveScopeState.verified;
          _objectiveScopeNote = null;
        } else {
          final names = <String, String>{
            for (final row in rows)
              if (row['name'] is String)
                canonicalMappingId('${row['objective_id'] ?? ''}'): row['name'] as String,
          };
          _objectiveScope = [
            for (final row in _objectiveScope)
              <String, dynamic>{
                ...row,
                'name': names[canonicalMappingId('${row['objective_id'] ?? ''}')],
              },
          ];
        }
      });
    } on Object {
      if (!mounted || request != _loadRequest || !fallback) return;
      setState(() {
        _objectiveScopeState = _ObjectiveScopeState.unavailable;
        _objectiveScopeNote = 'Objective scope could not be read from the server.';
      });
    }
  }

  Future<void> _load() async {
    final request = ++_loadRequest;
    setState(() {
      _phase = _Phase.loading;
      _document = null;
      _message = null;
      _code = null;
      _objectiveFilter = 0;
      _expanded.clear();
      _previewOpen = false;
      _previewIndex = 0;
      _distribution = null;
      _distributionCampaignId = null;
      _distributionLoading = false;
      _distributionBusy = false;
      _distributionNote = null;
      _objectiveScope = const [];
      _objectiveScopeState = _ObjectiveScopeState.pending;
      _objectiveScopeNote = null;
      _contextId = '';
      _confirmationId = '';
      // Publication readiness belongs to the previous assessment until the new
      // one is read; keeping it would show one assessment's release id under
      // another assessment's heading.
      _m2Id = null;
      _publication = null;
      _publishNote = null;
      _publishCode = null;
      // Same reasoning for the collection: a target and a progress count belong
      // to one campaign and must not be carried across a reload.
      _collection = null;
      _collectionNote = null;
      _collectionCode = null;
      _collectionLoading = true;
      _collectionBusy = false;
      _reportEligibility = null;
      _reportEligibilityLoading = true;
      _candidateEdited = false;
      _candidateDraft = '100';
      _targetValidation = null;
      // Routing belongs to one assessment too: carrying it across a reload would
      // show one assessment's adopted rules under another assessment's heading.
      _routing = RoutingDesignSummary.unread;
      _routingNote = null;
      _candidateTarget = null;
      _publicationTarget = null;
      _publicationTargetBusy = false;
      _publicationTargetNote = null;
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
      // The pre-publication target is a fifth independent read: it is the only
      // one that answers before a campaign exists, and PUB-V2-07 is verified
      // from it.
      unawaited(_loadPublicationTarget(m2Id, request));
      // Report eligibility is the fourth independent read. It answers the
      // report gate, not publication readiness, and must still be known when
      // composition is stale or blocked.
      unawaited(_loadReportEligibility(m2Id, request));
      // Routing is equally independent of composition, and equally worth
      // reading before the composition gate: a stale declaration must not
      // hide what is in force.
      unawaited(_loadRouting(m2Id, request));
      // The execution contract is the third independent read: it describes the
      // adopted policy and its blockers, not the composed document's readiness.
      _executionContract = null;
      _executionContractError = null;
      unawaited(_loadExecutionContract(m2Id, draft.revision, request));

      final confirmation = await AppLocator.m2.currentConfirmation(m2Id);
      if (!mounted || request != _loadRequest) return;
      final confirmationId = confirmation?['id'];
      if (confirmationId is String && confirmationId.isNotEmpty) {
        _confirmationId = confirmationId;
      }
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
      } on Object catch (_) {
        // The composed route does not require this read. Keeping the empty
        // context id degrades only the additional-objective scope lookup.
        if (!mounted || request != _loadRequest) return;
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
        final scope = document.objectiveScope;
        if (scope != null) {
          _objectiveScopeState = scope.verified
              ? _ObjectiveScopeState.verified
              : _ObjectiveScopeState.unavailable;
          _objectiveScope = scope.verified
              ? [
                  for (final id in scope.approvedAdditionalIds)
                    <String, dynamic>{'objective_id': id, 'approved': true},
                ]
              : const [];
          _objectiveScopeNote = scope.verified
              ? null : 'The server could not verify the objective scope.';
        }
      });

      unawaited(_loadObjectiveScope(m2Id, confirmationId, _contextId, request));

      // Publication readiness, asked after the document is shown rather than
      // before: the questionnaire is the reason the reader is here, and a
      // publication service that is down must not hide it. The failure is
      // recorded on the publish card only.
      await _loadPublication(m2Id, request);

      // CP-02: customer participation is a separate authority from publication,
      // so it is read after the campaign is known and never inferred from a
      // successful publish.
      unawaited(_loadParticipation(m2Id, request));
      unawaited(_loadDistribution(m2Id, request));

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
    // The title is stable across all phases. Counts, verdicts and controls are
    // claims about a document, so they are not rendered until that document has
    // actually been read and bound to this assessment.
    final loading = _phase == _Phase.loading;
    return div(classes: 'cq5', [
      section(
        attributes: const {'aria-label': 'Customer questionnaire review'},
        [
          _heading(showSubtitle: !loading),
          if (!loading && _document != null) _metaStrip(),
          div(classes: 'cqr-layout', [
            div(classes: 'cqr-main', [_mainCard()]),
            if (loading) _asideLoading() else _aside(),
          ]),
        ],
      ),
      if (_previewOpen && _items.isNotEmpty) _previewDialog(),
    ]);
  }

  /// The publication column before anything is known. It is hidden from the
  /// accessibility tree because the main card already owns the single live
  /// loading announcement; this is only a visual placeholder of the final rail.
  Component _asideLoading() => aside(
    classes: 'cqr-rail cqr-rail--loading',
    attributes: const {'aria-hidden': 'true'},
    [
      div(classes: 'cqr-card cqr-loading-card', [
        const Skeleton(variant: 'title'),
        const Skeleton(variant: 'row', count: 4),
      ]),
    ],
  );

  /// One header: the stage, the object, and the one thing this page cannot do.
  Component _heading({bool showSubtitle = true}) => div(classes: 'cqr-head', [
    div(classes: 'cqr-head__main', [
      span(classes: 'cqr-head__icon', [Icon('assignment', size: 'lg')]),
      div([
        div(classes: 'cqr-head__eyebrow', [Component.text('Step 5 of 5')]),
        h2([Component.text('Review & Publish Questionnaire')]),
        if (showSubtitle)
          p(classes: 'cqr-head__sub', [Component.text(_headerLine())]),
      ]),
    ]),
  ]);

  String _headerLine() =>
      'Review your finalized customer questionnaire before publishing.';

  /// Exactly three equal summary cards. The description sits below the value,
  /// so a card reads icon/label → number → explanation in one vertical pass.
  Component _metaStrip() {
    final document = _document!;
    final summary = summarizeStage5Objectives(
      document.items,
      _objectiveScope,
      scopeVerified: _scopeVerified,
    );
    final additionalValue = _scopeVerified
        ? '${summary.additionalObjectiveCount}'
        : '—';
    final additionalSub = _scopeVerified
        ? '${summary.additionalItemCount} included questions'
        : _objectiveScopeState == _ObjectiveScopeState.pending
            ? 'Reading objective scope…' : 'Objective scope unavailable';

    return div(
      classes: 'cqr-meta',
      attributes: const {'aria-label': 'Questionnaire summary'},
      [
        _metaCell(
          'Included questions',
          '${document.items.length}',
          sub: 'In the finalized questionnaire',
        ),
        _metaCell(
          'Permanent objectives',
          '${summary.permanentObjectiveCount}',
          sub: '${summary.permanentItemCount} included questions',
        ),
        _metaCell(
          'Additional objectives',
          additionalValue,
          sub: additionalSub,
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

  /// One questionnaire card: one heading, one count, one preview action, the
  /// finalized list, the read-only flow beneath it, and one way back.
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
          div(classes: 'cqr-pad', [
            loadingState(
              'Loading the questionnaire…',
              mode: LoadingMode.skeleton,
              skeletonVariant: 'row',
              skeletonCount: 6,
              classes: 'cqr-loading',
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

  /// One preparation line, read only from the composed document and its server
  /// binding. A publication-service refusal is never allowed to change this.
  Component _preparationStatus() {
    final document = _document;
    if (document == null) return const Component.empty();
    final requirements = document.questionnaireReadiness.requirements;
    // The composition deliberately does not answer publication eligibility, so an
    // empty requirement list means "not evaluated here", not "nothing is ready".
    // When the authoritative verdict has answered, it is the one that decides
    // this line: otherwise a published questionnaire rendered "requires action"
    // immediately beside "Successfully published".
    final publicationReady = _publication?.requirements.isNotEmpty == true &&
        _publication!.requirements.every((requirement) => requirement.isSatisfied);
    final satisfied = publicationReady ||
        (requirements.isNotEmpty &&
            requirements.every((requirement) => requirement.isSatisfied));
    final staleBinding = _preparationIdentityStale;
    return div(
      classes: 'cqr-prep',
      attributes: const {'role': 'status', 'aria-live': 'polite'},
      [
        Icon(
          satisfied && !staleBinding ? 'check_circle' : 'report_problem',
          size: 'sm',
        ),
        span([
          Component.text(
            staleBinding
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

  /// True only when the rendered document's identity no longer matches the
  /// assessment and confirmed revision this page resolved. The check is local
  /// identity verification against authoritative bindings, not a publication
  /// status inference.
  bool get _preparationIdentityStale {
    final document = _document;
    if (document == null) return false;
    final m2Id = _m2Id;
    if (m2Id != null && document.assessmentId != m2Id) return true;
    final revision = _confirmedDesignRevision;
    return revision != null && document.assessmentRevision != revision;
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

  /// One authoritative list, in the server's finalized order. The filter is a
  /// read-only view: it never changes membership, numbering or the payload that
  /// was composed and published.
  List<Component> _listView(ComposedQuestionnaire document) {
    final all = document.items;
    final summary = summarizeStage5Objectives(
      all,
      _objectiveScope,
      scopeVerified: _scopeVerified,
    );
    final mapping = Stage5ObjectiveMapping(
      all,
      _objectiveScope,
      scopeVerified: _scopeVerified,
    );
    final names = <String, String>{
      for (final row in mapping.rows) row.id: row.name,
    };

    final visible = all.where((item) => switch (_objectiveFilter) {
      1 => _isPermanentObjectiveItem(item),
      2 => _isAdditionalObjectiveItem(item),
      _ => true,
    }).toList();

    return [
      div(classes: 'cqr-list__bar', [
        // Accessible name for the list region, not a second visible heading.
        span(classes: 'sr-only', [Component.text('Customer Questionnaire')]),
        span(classes: 'cqr-list__count', [
          Component.text('${visible.length} of ${all.length} included questions'),
        ]),
        span(classes: 'cqr-list__note', [Component.text('Finalized order')]),
      ]),
      div(classes: 'cqr-filter', attributes: const {
        'role': 'group',
        'aria-label': 'Filter by objective category',
      }, [
        for (final entry in [
          (0, 'All', 'All objectives', '${all.length}'),
          (1, 'Permanent', 'Permanent objectives', '${summary.permanentItemCount}'),
          (2, 'Additional', 'Additional objectives', _scopeVerified ? '${summary.additionalItemCount}' : '—'),
        ])
          button(
            classes: 'cq-secondary${_objectiveFilter == entry.$1 ? ' is-active' : ''}',
            attributes: {
              'type': 'button',
              'aria-pressed': (_objectiveFilter == entry.$1).toString(),
              'aria-label': 'Filter: ${entry.$3}',
            },
            events: events(
              onClick: () => setState(() => _objectiveFilter = entry.$1),
            ),
            [
              span(classes: 'cqr-filter__short', [
                Component.text('${entry.$2} (${entry.$4})'),
              ]),
              span(classes: 'sr-only', [Component.text(entry.$3)]),
            ],
          ),
      ]),
      ..._scopeNotes(summary),
      if (visible.isEmpty)
        div(classes: 'cqr-pad', [
          p([
            Component.text(
              _objectiveFilter == 2 && !_scopeVerified
                  ? 'Additional-objective scope is not yet verified. Use All to review every included question.'
                  : 'No question in this questionnaire matches the selected objective category.',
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
                  ((item.objectiveId ?? '').trim().isEmpty
                      ? 'Objective not recorded'
                      : canonicalMappingId(item.objectiveId!)),
            ),
        ]),
      _flowSection(),
    ];
  }

  /// Objective-scope diagnostics. These are view notes, not publication
  /// blockers: they explain why a card is a dash or why a question appears only
  /// under "All" without changing the composed document.
  List<Component> _scopeNotes(Stage5ObjectiveSummary summary) {
    final notes = <Component>[];
    if (!summary.scopeVerified && _objectiveScopeState != _ObjectiveScopeState.pending) {
      notes.add(
        div(classes: 'cqr-scope-note is-warn', [
          Component.text(
            _objectiveScopeNote ??
                'Additional-objective scope is not verified; no additional '
                'objective is counted as approved.',
          ),
        ]),
      );
    }
    if (summary.unmappedItemCount > 0) {
      notes.add(
        div(classes: 'cqr-scope-note', [
          Component.text(
            '${summary.unmappedItemCount} question(s) have an unmapped or '
            'unapproved objective and remain visible only under All.',
          ),
        ]),
      );
    }
    if (summary.unverifiedItemCount > 0 && _objectiveScopeState != _ObjectiveScopeState.pending) {
      notes.add(
        div(classes: 'cqr-scope-note is-warn', [
          Component.text(
            '${summary.unverifiedItemCount} question(s) could not be verified '
            'against the current objective scope.',
          ),
        ]),
      );
    }
    return notes;
  }

  /// A permanent-objective item must carry a canonical fixed objective id. The
  /// document section is not consulted: O01–O06 stay permanent even when a
  /// legacy composer filed them under SECTION_ADDITIONAL.
  bool _isPermanentObjectiveItem(ComposedItem item) =>
      classifyStage5Objective(
        item,
        _objectiveScope,
        scopeVerified: _scopeVerified,
      ).category ==
      Stage5ObjectiveCategory.permanent;

  /// Additional requires a canonical additional identity *and* an approved,
  /// admitted objective in the current scope. A section label alone never
  /// makes a question additional.
  bool _isAdditionalObjectiveItem(ComposedItem item) =>
      classifyStage5Objective(
        item,
        _objectiveScope,
        scopeVerified: _scopeVerified,
      ).category ==
      Stage5ObjectiveCategory.additional;

  /// One card for every included question, whatever its historical class.
  Component _questionCard(int number, ComposedItem item, String objectiveName) {
    final open = _expanded.contains(item.itemId);
    final category = classifyStage5Objective(item, _objectiveScope, scopeVerified: _scopeVerified).category;
    final categoryLabel = switch (category) {
      Stage5ObjectiveCategory.permanent => 'Permanent',
      Stage5ObjectiveCategory.additional => 'Additional',
      Stage5ObjectiveCategory.unverified => 'Objective unverified',
      Stage5ObjectiveCategory.unmapped => 'Objective unmapped',
    };
    return div(classes: 'cqr-row-wrap', [
      div(classes: 'cqr-row', [
        span(classes: 'cqr-id', [Component.text('$number')]),
        div([
          p(classes: 'cqr-stem', [Component.text(item.stem)]),
          p(classes: 'cqr-qmeta', [
            Component.text('$categoryLabel · $objectiveName · ${_shortFormat(item.responseFormat)}'),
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

  // ----------------------------------------------------------------- aside

  /// One compact publication card. The questionnaire stays visible while a
  /// targeted status check is in flight, and no stale verdict, error or action
  /// is shown for the check that is still pending.
  Component _aside() {
    final document = _document;
    final report = _publication;
    final published = report != null &&
        (report.isAlreadyPublished || report.receiptVerified);
    final checking = _checkingPublication;
    final publishing = _publishing;
    final pending = checking || publishing;

    return aside(
      classes: 'cqr-rail',
      attributes: const {'aria-label': 'Publication readiness'},
      [
        section(classes: 'cqr-card cqr-pub', [
          div(classes: 'cqr-card__head', [
            h3([Component.text('Publication Readiness')]),
            span(classes: 'cqr-card__state', [
              Component.text(_publishStateLabel()),
            ]),
          ]),
          if (checking)
            loadingState(
              'Checking publication status…',
              mode: LoadingMode.inline,
              classes: 'cqr-status-loading',
            )
          else if (publishing)
            loadingState(
              'Publishing questionnaire…',
              mode: LoadingMode.inline,
              classes: 'cqr-status-loading',
            )
          else ...[
            if (published)
              div(classes: 'cqr-pad', [
                p([Component.text(_publishCaption(document))]),
              ])
            else if (_publishAvailable)
              div(classes: 'cqr-gate__act', [
                p([Component.text(_publishCaption(document))]),
                button(
                  classes: 'cq-publish',
                  attributes: const {'type': 'button'},
                  events: events(onClick: _publish),
                  [Component.text('Publish Questionnaire')],
                ),
              ])
            else
              div(classes: 'cqr-pad', [
                p([Component.text(_publishCaption(document))]),
              ]),
            if (_m2Id != null)
              button(
                classes: 'cq-secondary cqr-status-refresh',
                attributes: const {'type': 'button'},
                events: events(
                  onClick: () => _refreshPublicationStatus(),
                ),
                [Component.text('Refresh Status')],
              ),
          ],
          if (!pending) _publicationRequirementsCard(),
          if (!pending) _respondentTargetSection(published),
          if (!pending) _publicationDiagnosticsCard(),
          if (!pending && published) _distributionStatusCard(),
          if (!pending && published) _scientificAuthorityCard(),
        ]),
      ],
    );
  }

  /// The seven PUB-V2 requirements, exactly as the backend verified them.
  ///
  /// This replaces a checklist that was assembled from the composed document's
  /// own requirement list — a different question, answered by a different
  /// engine, which is why the panel could show "no blocking requirements" beside
  /// a publish that refused. The rows, their order, their statuses and the count
  /// all come from one response; nothing here decides whether a requirement is
  /// met.
  ///
  /// Rendered whenever a publication report exists. When the report could not be
  /// read at all, the absence is stated rather than shown as seven passes.
  Component _publicationRequirementsCard() {
    final report = _publication;
    if (report == null) {
      return div(classes: 'cqr-pubreq cqr-pubreq--absent', [
        p([
          Component.text(
            _publishNote ??
                'Publication requirements have not been verified yet. '
                    'Use Refresh verification to check them.',
          ),
        ]),
      ]);
    }
    final satisfied = report.requirementsSatisfied;
    final total = report.requirementsTotal;
    return section(classes: 'cqr-pubreq', [
      div(classes: 'cqr-pubreq__head', [
        h4([Component.text('Publication requirements')]),
        span(
          classes:
              'cqr-pubreq__count'
              '${satisfied == total ? ' is-complete' : ''}',
          attributes: {'role': 'status'},
          [Component.text(report.requirements.isEmpty ? 'Not verified' : '$satisfied of $total satisfied')],
        ),
      ]),
      if (report.requirements.isEmpty)
        p(classes: 'cqr-pubreq__note', [
          Component.text(
            'The server did not return the requirement detail for this '
            'response. Refresh verification to read it again.',
          ),
        ])
      else
        div(classes: 'cqr-pubreq__list', [
          for (final requirement in report.requirements)
            _requirementRow(requirement),
        ]),
    ]);
  }

  /// One requirement row. The badge is blue when satisfied and neutral
  /// otherwise: a satisfied requirement is a completion indicator, not a
  /// warning, and an unavailable one is neither.
  Component _requirementRow(PublicationRequirement requirement) {
    final satisfied = requirement.isSatisfied;
    return div(
      classes:
          'cqr-pubreq__row'
          '${satisfied ? ' is-satisfied' : ''}'
          '${requirement.isUnavailable ? ' is-unavailable' : ''}',
      attributes: {'data-requirement': requirement.id},
      [
        span(classes: 'cqr-pubreq__badge', [
          Component.text(requirement.ordinal),
        ]),
        div(classes: 'cqr-pubreq__copy', [
          strong([Component.text(requirement.name)]),
          span(classes: 'cqr-pubreq__status', [
            Component.text('${requirement.id} · ${requirement.statusLabel}'),
          ]),
          if (!satisfied && requirement.correctiveAction.isNotEmpty)
            span(classes: 'cqr-pubreq__action', [
              Component.text(requirement.correctiveAction),
            ]),
        ]),
      ],
    );
  }

  /// Read-only description of what the routing summary and the execution
  /// contract actually report. It sits beneath the questionnaire list, not in
  /// the publication column, because it describes the document the owner just
  /// reviewed. No start question, no linear-flow claim and no branching claim
  /// is invented here.
  Component _flowSection() => details(classes: 'cqr-card cqr-flow', [
    summary(classes: 'cqr-flow__summary', [
      span(classes: 'cqr-flow__icon', [Icon('workflow', size: 'sm')]),
      div(classes: 'cqr-flow__copy', [
        strong([Component.text('Questionnaire Flow')]),
        p([
          Component.text(
            'Read-only routing and execution-contract state for this '
            'finalized questionnaire.',
          ),
        ]),
      ]),
      span(classes: 'cqr-flow__chev', [Icon('expand_more', size: 'sm')]),
    ]),
    div(classes: 'cqr-flow__body', [
      ..._flowFacts(),
      p(classes: 'cqr-flow__foot', [
        Component.text(
          'This summary does not execute routing or change the finalized order.',
        ),
      ]),
    ]),
  ]);

  List<Component> _flowFacts() {
    final facts = <Component>[];
    if (_routing.unknown) {
      facts.add(_flowRow(
        'Adopted routing',
        _routingNote == null
            ? 'Not verified'
            : 'Not verified: $_routingNote',
      ));
    } else {
      facts.add(_flowRow(
        'Adopted rules in force',
        '${_routing.adoptedInForce}',
      ));
      final affected = _routing.questionsAffected;
      facts.add(_flowRow(
        'Questions affected',
        affected.isEmpty ? 'None reported' : affected.join(', '),
      ));
    }

    if (_executionContractError != null) {
      facts.add(_flowRow(
        'Execution contract',
        'Not verified: $_executionContractError',
      ));
    } else {
      final contract = _executionContract;
      if (contract == null) {
        facts.add(_flowRow('Execution contract', 'Not read yet'));
      } else {
        final mode = contract['future_compilation_mode'];
        if (mode != null) {
          facts.add(_flowRow('Execution mode', _flowValue(mode)));
        }
        facts.add(_flowRow(
          'Ready-set policy',
          contract['ready_set_policy_adopted'] == true
              ? 'Adopted'
              : 'Not adopted',
        ));
        final blockers = contract['blockers'];
        if (blockers is List && blockers.isNotEmpty) {
          facts.add(_flowRow(
            'Contract blockers',
            blockers.map(_flowValue).join(', '),
          ));
        }
        final bindings = contract['question_bindings'];
        if (bindings is List) {
          facts.add(_flowRow('Question bindings', '${bindings.length}'));
        }
        facts.add(_flowRow(
          'Cloud execution',
          contract['cloud_execution_required'] == true
              ? 'Required'
              : 'Not required',
        ));
      }
    }
    return facts;
  }

  Component _flowRow(String label, String value) => div(classes: 'cqr-flow__row', [
    span(classes: 'cqr-flow__k', [Component.text(label)]),
    span(classes: 'cqr-flow__v', [Component.text(value)]),
  ]);

  static String _flowValue(Object? raw) => switch (raw) {
    null => '—',
    final String value => value.isEmpty ? '—' : value,
    final num value => '$value',
    final bool value => value ? 'Yes' : 'No',
    final List value => value.map(_flowValue).join(', '),
    final Map value => '${value['code'] ?? value['message'] ?? value}',
    _ => '$raw',
  };

  /// Detailed, read-only diagnostics for the seven requirements.
  ///
  /// Collapsed by default: the seven rows above answer "can this be published",
  /// and this answers "why not, exactly". It is not a separate debugging page and
  /// it performs no action beyond re-reading the same verification — it cannot
  /// adopt a policy, publish, or dispatch anything.
  ///
  /// Nothing secret is rendered: no credential, no token, no raw SQL and no
  /// respondent record. The fields shown are the ones the backend chose to expose
  /// in the requirement rows.
  Component _publicationDiagnosticsCard() {
    final report = _publication;
    final outstanding = report?.outstandingRequirements ?? const [];
    return details(classes: 'cqr-pubdiag', open: _diagnosticsOpen, [
      summary(
        classes: 'cqr-pubdiag__summary',
        events: {'click': (_) => setState(() => _diagnosticsOpen = !_diagnosticsOpen)},
        [
          Component.text('Publication diagnostics'),
          span(classes: 'cqr-pubdiag__count', [
            Component.text(
              report == null || report.requirements.isEmpty
                  ? 'Not verified'
                  : outstanding.isEmpty && report.publicationEligible == true
                  ? 'All requirements satisfied'
                  : '${outstanding.length} outstanding',
            ),
          ]),
        ],
      ),
      div(classes: 'cqr-pubdiag__body', [
        if (report == null)
          p([
            Component.text(
              _publishNote ??
                  'No publication verification has been read for this '
                      'questionnaire yet.',
            ),
          ])
        else ...[
          if (report.requirements.isEmpty)
            p(classes: 'cqr-pubdiag__note', [
              Component.text('Requirement details are unavailable. Refresh Status to verify them.'),
            ])
          else if (outstanding.isEmpty && report.publicationEligible == true)
            p(classes: 'cqr-pubdiag__note', [
              Component.text(
                'All returned publication requirements are satisfied. The '
                'verification is re-read from the backend on every refresh.',
              ),
            ])
          else
            for (final requirement in outstanding)
              _requirementDiagnostic(requirement),
          _diagnosticIdentity(report),
          if (report.publicationBlockers.isNotEmpty) _legacyBlockerList(report),
          div(classes: 'cqr-pubdiag__actions', [
            button(
              classes: 'cq-secondary',
              attributes: const {'type': 'button'},
              events: events(
                onClick: () {
                  final id = _m2Id;
                  if (id != null) {
                    unawaited(_loadPublication(id, _loadRequest));
                  }
                },
              ),
              [Component.text('Refresh verification')],
            ),
            button(
              classes: 'cq-secondary',
              attributes: const {'type': 'button'},
              events: events(
                onClick: () async {
                  final copied = await copyText(_publicationDiagnosticReport());
                  if (mounted) {
                    setState(
                      () => _diagnosticCopyNote = copied
                          ? 'Diagnostic report copied.'
                          : 'Select and copy the report below. Clipboard access is unavailable.',
                    );
                  }
                },
              ),
              [Component.text('Copy diagnostic report')],
            ),
          ]),
          if (_diagnosticCopyNote != null)
            p(
              attributes: const {'role': 'status'},
              [Component.text(_diagnosticCopyNote!)],
            ),
        ],
      ]),
    ]);
  }

  /// One outstanding requirement, with every field the acceptance list names.
  Component _requirementDiagnostic(PublicationRequirement requirement) =>
      div(classes: 'cqr-pubdiag__item', [
        div(classes: 'cqr-pubdiag__head', [
          strong([
            Component.text('${requirement.id} — ${requirement.name}'),
          ]),
          span(
            classes:
                'cqr-pubdiag__status'
                '${requirement.isUnavailable ? ' is-unavailable' : ''}',
            [Component.text(requirement.status)],
          ),
        ]),
        _diagnosticRow('Status', requirement.statusLabel),
        if (requirement.reasonCodes.isNotEmpty)
          _diagnosticRow('Reason code', requirement.reasonCodes.join(', ')),
        if (requirement.expected.isNotEmpty)
          _diagnosticRow('Expected', requirement.expected),
        if (requirement.observed.isNotEmpty)
          _diagnosticRow('Actual', requirement.observed),
        if (requirement.affectedQuestionIds.isNotEmpty)
          _diagnosticRow(
            'Affected questions',
            requirement.affectedQuestionIds.join(', '),
          ),
        if (requirement.policyIds.isNotEmpty)
          _diagnosticRow('Policy', requirement.policyIds.join(', ')),
        if (requirement.correctiveAction.isNotEmpty)
          _diagnosticRow('Required action', requirement.correctiveAction),
        _diagnosticRow('Raised by', requirement.ownerActionLabel),
      ]);

  Component _diagnosticRow(String label, String value) =>
      div(classes: 'cqr-pubdiag__row', [
        span(classes: 'cqr-pubdiag__k', [Component.text(label)]),
        span(classes: 'cqr-pubdiag__v', [Component.text(value)]),
      ]);

  /// The binding the verification was made against, so a stale panel is visible.
  Component _diagnosticIdentity(PublicationReport report) => div(
    classes: 'cqr-pubdiag__identity',
    [
      _diagnosticRow(
        'Assessment revision',
        report.bindingRevision?.toString() ?? '—',
      ),
      _diagnosticRow(
        'Confirmation',
        report.bindingConfirmationId ?? '—',
      ),
      _diagnosticRow('Verified at', report.verifiedAt ?? '—'),
      _diagnosticRow('Correlation id', report.correlationId ?? '—'),
    ],
  );

  /// The legacy blocker list, kept because it carries per-question detail the
  /// requirement rows summarise.
  Component _legacyBlockerList(PublicationReport report) =>
      div(classes: 'cqr-blockers', [
        for (final blocker in report.publicationBlockers)
          div(classes: 'cqr-blockers__item', [
            _blockerCard(
              explainReadinessBlocker(
                blocker.code,
                questionIds: [
                  for (final item in blocker.items)
                    if ((item.questionId ?? '').isNotEmpty) item.questionId!,
                ],
              ),
              questionIds: [
                for (final item in blocker.items)
                  if ((item.questionId ?? '').isNotEmpty) item.questionId!,
              ],
            ),
            // The human-readable explanation is not a substitute for the exact
            // machine code: the acceptance list requires the reason code that the
            // backend returned, and its per-item codes, to be visible here.
            _diagnosticRow('Blocker code', blocker.code),
            for (final item in blocker.items)
              if (item.code.isNotEmpty) _diagnosticRow('Item code', item.code),
          ]),
      ]);

  /// The simplified post-publication surface: one respondent target, the
  /// server-derived completion figures, one progress bar and one report action.
  ///
  /// Invitation, authorization and lifecycle operations remain backend
  /// capabilities; they are deliberately not presented as additional panels
  /// here. No figure on this card is computed in the browser.
  Component _respondentTargetSection(bool published) {
    // Before publication there is no campaign, so the campaign-scoped control
    // cannot answer. PUB-V2-07 still requires the owner to configure the target,
    // so the same control is rendered against the pre-publication store: one
    // field, one range, two persistence homes that the backend keeps in step.
    if (!published) return _publicationTargetSection();
    if (_collectionLoading || _reportEligibilityLoading) {
      return section(classes: 'cqr-card cqr-target', [
        h3([Component.text('Respondent Target')]),
        div(classes: 'cqr-pad', [
          loadingState(
            'Checking respondent target…',
            mode: LoadingMode.inline,
          ),
        ]),
      ]);
    }
    final collection = _collection;
    if (collection == null) {
      return section(classes: 'cqr-card cqr-target', [
        h3([Component.text('Respondent Target')]),
        div(classes: 'cqr-pad cqr-target__error', [
          p([Component.text(_collectionNote ?? 'Collection state is unavailable.')]),
          div(classes: 'cqr-target__actions', [
            button(
              classes: 'cq-secondary',
              attributes: const {'type': 'button'},
              events: events(onClick: _retryCollectionState),
              [Component.text('Retry')],
            ),
          ]),
        ]),
      ]);
    }
    final saved = _candidateTarget;
    final parsed = _clampCandidate(_candidateDraft);
    final locked = collection.isEnded || _collectionBusy;
    final canSave = !locked && parsed != null && parsed != saved;
    final percent = collection.progressPercent?.clamp(0, 100) ?? 0;
    return section(classes: 'cqr-card cqr-target', [
      h3([Component.text('Respondent Target')]),
      label(
        classes: 'cqr-target__label',
        attributes: const {'for': 'cq-respondent-target'},
        [Component.text('Required respondents')],
      ),
      div(classes: 'cqr-target__input-row', [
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
            'aria-label': 'Required respondents',
            'aria-invalid': (_targetValidation != null).toString(),
            if (locked) 'disabled': '',
          },
          events: events<String>(onInput: _editTarget),
        ),
        button(
          classes: 'cq-candidate__set',
          attributes: {'type': 'button', if (!canSave) 'disabled': ''},
          events: events(onClick: canSave ? _saveTarget : null),
          [Component.text(_collectionBusy ? 'Saving…' : 'Save Target')],
        ),
      ]),
      div(classes: 'cqr-collection__metrics', [
        _collectionMetric('Required', saved),
        _collectionMetric(
          'Completed',
          collection.eligibleSubmittedRespondents,
        ),
        _collectionMetric('Remaining', collection.remainingRespondents),
      ]),
      div(classes: 'cqr-collection__progress-head', [
        span([Component.text('Collection progress')]),
        span([Component.text('$percent%')]),
      ]),
      div(
        classes: 'cqr-collection__progress',
        attributes: {
          'role': 'progressbar',
          'aria-label': 'Respondent collection progress',
          'aria-valuemin': '0',
          'aria-valuemax': '100',
          'aria-valuenow': '$percent',
        },
        [
          div(
            classes: 'cqr-collection__progress-fill',
            attributes: {'style': 'width: $percent%'},
            const [],
          ),
        ],
      ),
      p(classes: 'cqr-target__note', [
        Component.text(_collectionStatusLine(collection, saved, percent)),
      ]),
      if (_targetValidation != null || _collectionNote != null)
        p(classes: 'cqr-target__note', [
          Component.text(_targetValidation ?? _collectionNote ?? ''),
        ]),
      // Report access is owned by the Assessment List. Keep the eligibility
      // verdict authoritative there; here only acknowledge when it is ready so
      // the owner knows where to go, without duplicating the action or gate.
      if (_reportEligibility?.available == true)
        p(classes: 'cqr-target__note', [
          Component.text('Report is available from the Assessment List.'),
        ]),
    ]);
  }

  /// The respondent target, configured **before** publication (PUB-V2-07).
  ///
  /// This is the same control as the post-publication one — same identifier,
  /// same bounds, same draft field — because a second form would let the owner
  /// configure two different numbers. What differs is where the number is stored:
  /// no campaign exists yet, so it is bound to the assessment and carried into
  /// the campaign by the publication transaction.
  ///
  /// There is no progress bar here on purpose. Progress is a fact about
  /// respondents, and there are none before publication; drawing an empty bar
  /// would imply a collection had started.
  Component _publicationTargetSection() {
    final saved = _publicationTarget;
    final parsed = _clampCandidate(_candidateDraft);
    final locked = _publicationTargetBusy;
    final canSave = !locked && parsed != null && parsed != saved;
    return section(classes: 'cqr-card cqr-target', [
      h3([Component.text('Respondent Target')]),
      label(
        classes: 'cqr-target__label',
        attributes: const {'for': 'cq-respondent-target'},
        [Component.text('Required respondents')],
      ),
      div(classes: 'cqr-target__input-row', [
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
            'aria-label': 'Required respondents',
            'aria-invalid': (_targetValidation != null).toString(),
            if (locked) 'disabled': '',
          },
          events: events<String>(onInput: _editTarget),
        ),
        button(
          classes: 'cq-candidate__set',
          attributes: {'type': 'button', if (!canSave) 'disabled': ''},
          events: events(onClick: canSave ? _savePublicationTarget : null),
          [Component.text(_publicationTargetBusy ? 'Saving…' : 'Save Target')],
        ),
      ]),
      div(classes: 'cqr-collection__metrics', [
        _collectionMetric('Required', saved),
        _collectionMetric('Completed', 0),
        _collectionMetric('Remaining', saved),
      ]),
      p(classes: 'cqr-target__note', [
        Component.text(
          saved == null
              ? 'Set how many respondents this study requires. The target is a '
                    'planning figure: it must be configured before publication, '
                    'and it does not have to be reached first.'
              : 'Target saved. Collection begins after this questionnaire is '
                    'published; the figure above is the goal, not a result.',
        ),
      ]),
      if (_targetValidation != null || _publicationTargetNote != null)
        p(classes: 'cqr-target__note', [
          Component.text(_targetValidation ?? _publicationTargetNote ?? ''),
        ]),
    ]);
  }

  /// One concise, server-derived collection status line. No gate or report
  /// navigation is presented here; the Assessment List owns the report action.
  String _collectionStatusLine(
    CollectionSnapshot collection,
    int? required,
    num percent,
  ) {
    if (required == null) return 'Set a respondent target to begin tracking.';
    final completed = collection.eligibleSubmittedRespondents ?? 0;
    if (completed >= required) {
      return 'Target reached — $completed of $required completed ($percent%). '
          'Collection remains open.';
    }
    return 'Collecting responses — $completed of $required completed ($percent%).';
  }

  Component _collectionMetric(String label, int? value) => div(
    classes: 'cqr-collection__metric',
    [
      strong([Component.text(value?.toString() ?? '—')]),
      span([Component.text(label)]),
    ],
  );

  /// CP-02 / CP08-V3: the distribution outcome, and the controls that change it.
  ///
  /// Publication writes a release *and* authorises distribution of it. This
  /// card therefore reports what the server did, and offers only the two
  /// actions that still exist: invite one more respondent, or revoke
  /// distribution for this release.
  // Retained as a backend capability adapter for a future dedicated access
  // surface. The simplified Stage 5 does not mount it.
  // ignore: unused_element
  Component _participationSection(bool published) {
    if (!published) return const Component.empty();
    final campaignId = _publication?.campaignId;
    if (campaignId == null) return const Component.empty();
    final state = _participation;
    final authorized = state?['fielding_authorized'] == true;
    final blockers = state?['fielding_blockers'];
    return details(classes: 'cqr-participation', [
      summary(classes: 'cqr-ready__summary', [
        Component.text('Respondent access'),
        span(classes: 'cqr-ready__count', [
          Component.text(authorized ? 'Distributed' : 'Not distributed'),
        ]),
      ]),
      div(classes: 'cqr-pad cqr-participation__body', [
        p([
          Component.text(
            authorized
                ? 'Invited customers can answer this published questionnaire.'
                : 'Distribution has not completed for this questionnaire. '
                      'Publishing distributes it automatically; retry if the '
                      'assignment did not finish.',
          ),
        ]),
        if (blockers is List && blockers.isNotEmpty)
          p(classes: 'cqr-participation__blockers', [
            Component.text('Remaining requirements: ${blockers.join(', ')}'),
          ]),
        if (_participationNote != null)
          p(classes: 'cqr-participation__note', [
            Component.text(_participationNote!),
          ]),
        if (_participationCode != null)
          p(classes: 'cqr-participation__code', [
            Component.text(_participationCode!),
          ]),
        if (_distribution != null) ...[
          h4([Component.text('Distribution')]),
          p([
            Component.text(
              '${_distribution!['counts']?['distributed'] ?? 0} assigned · '
              '${_distribution!['counts']?['respondents'] ?? 0} started · '
              'target ${_distribution!['counts']?['target'] ?? '—'}',
            ),
          ]),
          if (_distribution!['fielding'] == 'REVOKE')
            p(classes: 'cqr-participation__note', [
              Component.text(
                'Distribution was revoked for this questionnaire. Retrying '
                'does not re-authorise it; publish a new release instead.',
              ),
            ])
          else if (_distribution!['fielding'] != 'AUTHORIZE')
            p(classes: 'cqr-participation__note', [
              Component.text(
                'Distribution has not completed. Retry to assign the '
                'remaining eligible respondents.',
              ),
            ]),
          button(
            classes: 'cq-secondary',
            attributes: {
              'type': 'button',
              if (_distributionBusy) 'disabled': '',
            },
            events: events(
              onClick: _distributionBusy
                  ? null
                  : () => _retryDistribution(campaignId),
            ),
            [
              Component.text(
                _distributionBusy ? 'Retrying…' : 'Retry Distribution',
              ),
            ],
          ),
        ],
        // CP08-V3: there is no privacy-terms editor and no authorisation
        // checkbox here. Publishing the questionnaire authorises distribution
        // of that release, so the only owner actions left are the ones that
        // change distribution after the fact.
        h4([Component.text('Invite a customer')]),
        div(classes: 'cqr-participation__invite', [
          input(
            attributes: {
              'type': 'email',
              'value': _inviteEmail,
              'aria-label': 'Customer email address',
              'placeholder': 'customer@example.com',
            },
            events: events<String>(
              onInput: (value) => setState(() => _inviteEmail = value),
            ),
          ),
          button(
            classes: 'cq-secondary',
            attributes: {
              'type': 'button',
              if (_participationBusy) 'disabled': '',
            },
            events: events(
              onClick: _participationBusy
                  ? null
                  : () => _inviteRespondent(campaignId),
            ),
            [Component.text('Invite')],
          ),
        ]),
        if (_inviteNote != null)
          p(classes: 'cqr-participation__note', [
            Component.text(_inviteNote!),
          ]),
        button(
          classes: 'cq-secondary',
          attributes: {
            'type': 'button',
            if (_participationBusy) 'disabled': '',
          },
          events: events(
            onClick: _participationBusy
                ? null
                : () => _revokeFielding(campaignId),
          ),
          [Component.text('Revoke customer participation')],
        ),
        // CP-01: scientific acceptance and report mapping are separate
        // authorizations. They are shown even while fielding is held, because
        // their absence is a legitimate blocker rather than a UI error.
        //
        // CP-R03 (F04): the markup moved to `_scientificAuthorityCard`, which
        // is also mounted in the publication rail. Keeping one implementation
        // is what stops the mounted copy from drifting away from this one.
        _scientificAuthorityCard(),
      ]),
    ]);
  }

  bool _scopeAuthorized(String scope) =>
      ((_participation?['scopes'] as Map?)?[scope] as Map?)?['authorized'] ==
      true;

  Component _scopeStatusRow(String scope) {
    final row = ((_participation?['scopes'] as Map?)?[scope] as Map?) ?? const {};
    final ok = row['authorized'] == true;
    return div(classes: 'cqr-participation__scope', [
      span([Component.text(scope)]),
      span([
        Component.text(
          ok ? 'Authorized' : (row['code'] as String?) ?? 'Not authorized',
        ),
      ]),
    ]);
  }

  bool get _mappingComplete {
    final ids = _publication?.authorizedQuestionIds ?? const <String>[];
    return ids.isNotEmpty && ids.every((id) => (_reportSections[id] ?? const []).isNotEmpty);
  }

  void _toggleSection(String qid, String section) {
    setState(() {
      final current = List<String>.from(_reportSections[qid] ?? const []);
      if (current.contains(section)) {
        current.remove(section);
      } else {
        current.add(section);
      }
      _reportSections = {..._reportSections, qid: current};
    });
  }

  // --------------------------------------------------------------- helpers

  /// The single state label the publish card reads. Publication-service
  /// availability and questionnaire preparation are deliberately separate.
  String _publishStateLabel() {
    if (_publishing) return 'Publishing…';
    if (_checkingPublication) return 'Checking publication status…';
    if (_publishNote != null || _publishCode != null) {
      return switch (_publishBlock) {
        PublicationBlock.stalePreview => 'Questionnaire revision changed',
        PublicationBlock.document => 'Publication requirements unresolved',
        PublicationBlock.unauthenticated => 'Sign in again',
        PublicationBlock.ownership => 'Assessment access unavailable',
        _ => 'Publication service unavailable',
      };
    }
    final report = _publication;
    if (report == null) return 'Checking publication status…';
    if (report.isAlreadyPublished || report.receiptVerified) {
      return 'Successfully published';
    }
    if (report.isPublishable) return 'Ready to publish';
    if (report.requirements.isNotEmpty) {
      return '${report.requirementsSatisfied} of '
          '${report.requirementsTotal} requirements satisfied';
    }
    return 'Publication requirements unresolved';
  }

  /// The copyable diagnostic report: the seven requirements, the server's
  /// refusal (if any) and the binding the verification was made against.
  ///
  /// Deliberately JSON rather than prose: it is meant to be pasted into an issue
  /// or compared between two runs, and a stable shape is what makes that
  /// possible. No credential, token, SQL or respondent record is included.
  String _publicationDiagnosticReport() {
    final report = _publication;
    return const JsonEncoder.withIndent('  ').convert({
      'contract': 'publication-requirements/2',
      'publication_state': report?.state,
      'publication_eligible': report?.publicationEligible,
      'verdict': report?.requirementVerdict,
      'satisfied': report?.requirementsSatisfied,
      'total': report?.requirementsTotal,
      'verification': {
        'assessment_revision': report?.bindingRevision,
        'confirmation_id': report?.bindingConfirmationId,
        'verified_at': report?.verifiedAt,
        'correlation_id': report?.correlationId,
      },
      'last_refusal': {
        'code': _publishCode,
        'http_status': _publishStatus,
        'message': _publishNote,
      },
      'requirements': [
        for (final requirement in report?.requirements ?? const [])
          {
            'id': requirement.id,
            'name': requirement.name,
            'status': requirement.status,
            'reason_codes': requirement.reasonCodes,
            'expected': requirement.expected,
            'observed': requirement.observed,
            'corrective_action': requirement.correctiveAction,
            'owner_action': requirement.ownerAction,
            'affected_question_ids': requirement.affectedQuestionIds,
            'policy_ids': requirement.policyIds,
          },
      ],
      'blockers': [
        for (final blocker in report?.publicationBlockers ?? const [])
          {
            'code': blocker.code,
            'requirement': blocker.requirement,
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
    });
  }

  /// One blocker, stated in the owner's terms.
  ///
  /// The server's own sentence is deliberately not repeated here: the publish
  /// card already shows it, and a second copy would read as two findings.
  Component _blockerCard(
    ReadinessBlockerCopy copy, {
    List<String> questionIds = const [],
  }) => div(classes: 'cqr-blocker', [
    div(classes: 'cqr-blocker__head', [
      strong([Component.text(copy.title)]),
      span(classes: 'cqr-blocker__code', [Component.text(copy.code)]),
    ]),
    if (!copy.explained)
      p(classes: 'cqr-blocker__flag', [
        Component.text(
          'This build has no explanation recorded for this code. It is shown '
          'exactly as the server returned it.',
        ),
      ]),
    div(classes: 'cqr-blocker__row', [
      span(classes: 'cqr-blocker__k', [Component.text('What is incomplete')]),
      span(classes: 'cqr-blocker__v', [Component.text(copy.incomplete)]),
    ]),
    div(classes: 'cqr-blocker__row', [
      span(classes: 'cqr-blocker__k', [Component.text('What it affects')]),
      span(classes: 'cqr-blocker__v', [Component.text(copy.affects)]),
    ]),
    div(classes: 'cqr-blocker__row', [
      span(classes: 'cqr-blocker__k', [Component.text('What to do next')]),
      span(classes: 'cqr-blocker__v', [Component.text(copy.nextStep)]),
    ]),
    if (questionIds.isNotEmpty)
      div(classes: 'cqr-blocker__row', [
        span(classes: 'cqr-blocker__k', [Component.text('Questions')]),
        span(classes: 'cqr-blocker__v', [
          Component.text(questionIds.join(', ')),
        ]),
      ]),
  ]);

  /// True when the server says this questionnaire can be published now.
  ///
  /// Two conditions, both answered by the server rather than by this component:
  /// the document is publishable (nothing in it is unauthorised), and the
  /// publication report admits at least one authorised question. The previous
  /// version also required a locally typed candidate target and a hard-coded
  /// `false` "endpoint wired" flag, which is why the control could never open
  /// (DD-096).
  bool get _publishAvailable {
    final report = _publication;
    return !_publishing &&
        !_checkingPublication &&
        _publishCode == null &&
        _publishNote == null &&
        report != null &&
        !report.isAlreadyPublished &&
        !report.receiptVerified &&
        report.isPublishable;
  }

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
    if (_publishing) {
      return 'Please wait while this questionnaire version is published.';
    }
    if (_checkingPublication) {
      return 'Checking whether this version can be published.';
    }
    if (_publishCode != null) return _publishCaptionForCode(_publishCode!);
    if (_publishNote != null) {
      return 'Publication status could not be checked. Try checking again.';
    }
    if (document == null) return 'Load the questionnaire before publishing.';
    final report = _publication;
    if (report == null) return 'Publication status has not been checked yet.';
    if (report.isAlreadyPublished || report.receiptVerified) {
      final stamp = report.sourceClass == 'SYNTHETIC_FIXTURE'
          ? ' This is a test-only release.' : '';
      return 'This questionnaire version has already been published. Publishing again will not create a duplicate.$stamp';
    }
    if (report.isPublished) {
      return 'Publication could not be verified. Check publication status before trying again.';
    }
    if (!report.isPublishable) {
      if (report.requirements.isNotEmpty) {
        return '${report.requirementsSatisfied} of '
            '${report.requirementsTotal} publication requirements are '
            'satisfied. The outstanding ones are listed below with the action '
            'that clears each.';
      }
      return 'Resolve the questionnaire requirements below, then check publication status again.';
    }
    if (report.sourceClass == 'SYNTHETIC_FIXTURE') {
      return 'This is a test-only release and cannot be distributed to respondents.';
    }
    return 'Publishing finalizes this version and starts automatic distribution. Distribution status is checked separately.';
  }

  String _publishCaptionForCode(String code) {
    // This refusal names a routing decision, not a document defect. Saying
    // "resolve the questionnaire requirements" sends the owner to the wrong
    // stage, which is what made the refusal unactionable.
    if (code == Stage5PublicationCodes.wholePoolRoutingRequired) {
      return 'Every confirmed question needs exactly one current routing '
          'decision. Open Stage 4, review each routing candidate and adopt it, '
          'or confirm that the question is independent. Then check publication '
          'status again.';
    }
    return switch (publicationBlockFor(status: _publishStatus, code: code)) {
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
  }

  /// Fielding is a separate axis from publication, and the report answers it.
  ///
  /// A published instrument that is not authorised for production fielding is
  /// exactly the state both releases in this build are in, so it must read as
  /// "published but not servable" rather than as a bare success.
  // ignore: unused_element
  String _fieldingNote(PublicationReport report) {
    if (report.productionFieldingAuthorized) {
      return ' Respondents can answer this questionnaire.';
    }
    return ' Distribution runs automatically after publishing. If it did not '
        'finish, retry it from Respondent access.';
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
          ticket != _publicationTicket) {
        return;
      }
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
          ticket != _publicationTicket) {
        return;
      }
      setState(() {
        _publication = null;
        _publishCode = null;
        _publishStatus = null;
        _publishBlock = PublicationBlock.unavailable;
        _publishNote = 'Publication status could not be checked: $error';
      });
    } finally {
      if (mounted && request == _loadRequest && ticket == _publicationTicket) {
        setState(() => _checkingPublication = false);
      }
    }
  }

  // -- customer participation (CP-02, CP08-V3) ------------------------------

  /// Reads the distribution outcome for the published campaign.
  ///
  /// There is no "privacy terms not configured" failure to special-case: the
  /// disclosure is bound from the application configuration, so reading this
  /// authority cannot be blocked by a missing per-campaign decision.
  Future<void> _loadParticipation(String m2Id, int request) async {
    final campaignId = _publication?.campaignId;
    if (campaignId == null) {
      if (mounted && request == _loadRequest) {
        setState(() {
          _participation = null;
          _participationCode = null;
          _participationNote = null;
        });
      }
      return;
    }
    try {
      final result = await const Stage5FieldingApi().read(m2Id, campaignId);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _participation = result.ok ? result.value : null;
        _participationCode = result.ok ? null : result.failure?.code;
        _participationNote = result.ok
            ? null
            : result.failure?.message ??
                  'Distribution status could not be read.';
      });
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      setState(() {
        _participation = null;
        _participationCode = null;
        _participationNote =
            'Customer participation authority could not be read: $error';
      });
    }
  }

  Future<void> _refreshPublicationStatus() async {
    final id = _m2Id;
    final request = _loadRequest;
    if (id == null) return;
    if (!_distributionBusy) setState(() => _distributionNote = null);
    await _loadPublication(id, request);
    if (!mounted || request != _loadRequest) return;
    await _loadDistribution(id, request);
  }

  /// Read-only status for the existing post-publication distribution API.
  /// Do not mount the historical participation/approval form.
  Component _distributionStatusCard() {
    final campaignId = _publication?.campaignId;
    final data = _distributionCampaignId == campaignId ? _distribution : null;
    final counts = data?['counts'];
    String count(String key) => counts is Map && counts[key] is num
        ? '${counts[key]}' : '—';
    final fielding = data?['fielding'];
    final revoked = fielding == 'REVOKE';
    final busy = _distributionLoading || _distributionBusy;
    return section(classes: 'cqr-distribution', [
      h4([Component.text('Respondent access')]),
      if (campaignId == null)
        p([Component.text('Campaign not available in the publication response.')])
      else ...[
        if (busy)
          p([Component.text(_distributionBusy ? 'Retrying distribution…' : 'Reading distribution status…')])
        else if (data == null)
          p([Component.text('Distribution status unavailable. Refresh Status to check again.')])
        else ...[
          p([Component.text('Assigned: ${count('distributed')} · Started: ${count('respondents')} · Target: ${count('target')}')]),
          p([Component.text(revoked ? 'Participation revoked.'
              : fielding == 'AUTHORIZE' ? 'Participation authorised.'
              : 'Participation authorization not confirmed.')]),
        ],
        if (_distributionNote != null) p([Component.text(_distributionNote!)]),
        if (data != null && !revoked)
          button(
            classes: 'cq-secondary',
            attributes: {'type': 'button', if (busy) 'disabled': ''},
            events: events(onClick: busy ? null : () => _retryDistribution(campaignId)),
            [Component.text('Retry Distribution')],
          ),
      ],
    ]);
  }

  /// CP-01 / CP-R03 (F04): the two scientific authorisations, on a mounted
  /// surface.
  ///
  /// The three scopes share one owner-scoped ledger, and only FIELDING is
  /// written by publishing itself. MEASUREMENT pins the measurement policy the
  /// server computed from this release; REPORT_MAPPING binds released questions
  /// to canonical report sections. Both require an explicit owner receipt, and
  /// neither grants report admission.
  ///
  /// Until this card existed, the only markup that could write either scope
  /// lived in `_participationSection`, which is not mounted. The ledger was
  /// therefore readable from the product and writable only by hand: the two
  /// campaigns that carry a MEASUREMENT event predate the simplified Stage 5,
  /// and every campaign published since has FIELDING alone. The consequence is
  /// visible downstream — a release with no REPORT_MAPPING event cannot satisfy
  /// the historical mapping check, which is why report access now derives the
  /// mapping from the release instead of requiring an event nobody could write.
  ///
  /// Nothing here decides whether a scope is authorised: every row and every
  /// button state comes from the server's own ledger.
  Component _scientificAuthorityCard() {
    final campaignId = _publication?.campaignId;
    if (campaignId == null) return const Component.empty();
    final measurementOk = _scopeAuthorized('MEASUREMENT');
    final mappingOk = _scopeAuthorized('REPORT_MAPPING');
    final busy = _participationBusy;
    return section(classes: 'cqr-card cqr-science', [
      div(classes: 'cqr-card__head', [
        h3([Component.text('Scientific Authority')]),
        span(classes: 'cqr-card__state', [
          Component.text(
            measurementOk && mappingOk
                ? 'Both authorized'
                : measurementOk || mappingOk
                ? 'Partly authorized'
                : 'Not authorized',
          ),
        ]),
      ]),
      div(classes: 'cqr-pad', [
        p([
          Component.text(
            'Separate from publication. Measurement authorises the policy the '
            'server computed for this release; report mapping names the '
            'canonical sections each released question may feed. Neither one '
            'admits a finding into a report.',
          ),
        ]),
        for (final scope in const ['FIELDING', 'MEASUREMENT', 'REPORT_MAPPING'])
          _scopeStatusRow(scope),
        if (_scientificNote != null)
          p(classes: 'cqr-participation__note', [
            Component.text(_scientificNote!),
          ]),
        if (!measurementOk) ...[
          label(classes: 'cqr-participation__ack', [
            input(
              attributes: {
                'type': 'checkbox',
                if (_measurementAck) 'checked': '',
              },
              events: events(
                onChange: (_) =>
                    setState(() => _measurementAck = !_measurementAck),
              ),
            ),
            span([
              Component.text(
                'I have reviewed the measurement policy computed from this '
                'release and authorize it for evidence processing.',
              ),
            ]),
          ]),
          button(
            classes: 'cq-secondary',
            attributes: {
              'type': 'button',
              if (!_measurementAck || busy) 'disabled': '',
            },
            events: events(
              onClick: !_measurementAck || busy
                  ? null
                  : () => _authorizeScientificScope(
                      campaignId,
                      scope: 'MEASUREMENT',
                    ),
            ),
            [Component.text('Authorize measurement policy')],
          ),
        ],
        if (!mappingOk) ...[
          for (final qid in _publication?.authorizedQuestionIds ?? const [])
            div(classes: 'cqr-participation__map', [
              span([Component.text(qid)]),
              div(classes: 'cqr-participation__sections', [
                for (final section in _canonicalSections)
                  label(classes: 'cqr-participation__chip', [
                    input(
                      attributes: {
                        'type': 'checkbox',
                        if ((_reportSections[qid] ?? const []).contains(section))
                          'checked': '',
                      },
                      events: events(
                        onChange: (_) => _toggleSection(qid, section),
                      ),
                    ),
                    span([Component.text(section)]),
                  ]),
              ]),
            ]),
          label(classes: 'cqr-participation__ack', [
            input(
              attributes: {
                'type': 'checkbox',
                if (_mappingAck) 'checked': '',
              },
              events: events(
                onChange: (_) => setState(() => _mappingAck = !_mappingAck),
              ),
            ),
            span([
              Component.text(
                'I confirm these canonical report sections for the selected '
                'questions. This does not grant report admission.',
              ),
            ]),
          ]),
          button(
            classes: 'cq-secondary',
            attributes: {
              'type': 'button',
              if (!_mappingAck || busy || !_mappingComplete) 'disabled': '',
            },
            events: events(
              onClick: !_mappingAck || busy || !_mappingComplete
                  ? null
                  : () => _authorizeScientificScope(
                      campaignId,
                      scope: 'REPORT_MAPPING',
                      mappings: _reportSections,
                    ),
            ),
            [Component.text('Authorize report mapping')],
          ),
        ],
      ]),
    ]);
  }

  /// Read persisted counts; discard responses from a different campaign/load.
  Future<void> _loadDistribution(String m2Id, int request) async {
    if (!mounted || request != _loadRequest) return;
    final ticket = ++_distributionTicket;
    final campaignId = _publication?.campaignId;
    if (campaignId == null) {
      setState(() { _distribution = null; _distributionLoading = false; });
      return;
    }
    setState(() {
      if (_distributionCampaignId != campaignId) _distribution = null;
      _distributionCampaignId = campaignId;
      _distributionLoading = true;
    });
    try {
      final result = await const Stage5FieldingApi().readDistribution(m2Id, campaignId);
      if (!mounted || request != _loadRequest || ticket != _distributionTicket ||
          _publication?.campaignId != campaignId) {
        return;
      }
      setState(() => _distribution = result.ok ? result.value : null);
    } on Object {
      if (!mounted || request != _loadRequest || ticket != _distributionTicket ||
          _publication?.campaignId != campaignId) {
        return;
      }
      setState(() => _distribution = null);
    } finally {
      if (mounted && request == _loadRequest && ticket == _distributionTicket) {
        setState(() => _distributionLoading = false);
      }
    }
  }

  /// Reuse the server's existing idempotent retry. Never infer success locally.
  Future<void> _retryDistribution(String campaignId) async {
    final m2Id = _m2Id;
    final request = _loadRequest;
    if (m2Id == null || _distributionBusy || _distributionLoading ||
        _publication?.campaignId != campaignId || _distribution?['fielding'] == 'REVOKE') {
      return;
    }
    setState(() { _distributionBusy = true; _distributionNote = null; });
    try {
      final result = await const Stage5FieldingApi().retryDistribution(m2Id, campaignId);
      if (!mounted || request != _loadRequest) return;
      if (!result.ok) {
        setState(() => _distributionNote = result.failure?.message ?? 'Distribution retry could not be completed.');
      }
      await _refreshPublicationStatus();
      if (mounted && request == _loadRequest) await _loadParticipation(m2Id, request);
    } on Object {
      if (mounted && request == _loadRequest) {
        setState(() => _distributionNote = 'Distribution retry outcome could not be verified. Refresh Status before retrying.');
      }
    } finally {
      if (mounted && request == _loadRequest) setState(() => _distributionBusy = false);
    }
  }

  /// Revoke distribution for this release.
  ///
  /// The only fielding decision left on this screen. Authorisation is not a
  /// control: it is the publish action itself (CP08-V3 CP03). Revocation is
  /// kept because a distribution that was wrong must be reversible, and because
  /// an explicit revoke has to outrank a later retry.
  Future<void> _revokeFielding(String campaignId) async {
    final m2Id = _m2Id;
    if (m2Id == null || _participationBusy) return;
    final manifestHash =
        _participation?['manifest_hash'] as String? ?? _publication?.manifestHash;
    setState(() {
      _participationBusy = true;
      _participationNote = null;
    });
    try {
      final result = await const Stage5FieldingApi().decide(
        m2Id,
        campaignId,
        manifestHash: manifestHash ?? '',
        authorize: false,
      );
      if (!mounted) return;
      if (!result.ok) {
        setState(() {
          _participationNote =
              result.failure?.message ?? 'The fielding decision was refused.';
          _participationCode = result.failure?.code;
        });
        return;
      }
      _announce('customer-participation-changed');
      await _loadParticipation(m2Id, _loadRequest);
    } finally {
      if (mounted) setState(() => _participationBusy = false);
    }
  }

  /// CP-01: MEASUREMENT and REPORT_MAPPING use the same ledger and the same
  /// manifest binding as FIELDING, but neither grants report admission.
  Future<void> _authorizeScientificScope(
    String campaignId, {
    required String scope,
    Map<String, List<String>>? mappings,
  }) async {
    final m2Id = _m2Id;
    if (m2Id == null || _participationBusy) return;
    final manifestHash = _participation?['manifest_hash'] as String?;
    if (manifestHash == null) return;
    setState(() {
      _participationBusy = true;
      _scientificNote = null;
    });
    try {
      final result = await const Stage5FieldingApi().decide(
        m2Id,
        campaignId,
        thisScope: scope,
        manifestHash: manifestHash,
        authorize: true,
        reportMappings: mappings,
      );
      if (!mounted) return;
      setState(() {
        _scientificNote = result.ok
            ? '$scope authorized for this release.'
            : result.failure?.message ?? '$scope was refused.';
        _measurementAck = false;
        _mappingAck = false;
      });
      if (result.ok) _announce('scientific-authority-changed');
      await _loadParticipation(m2Id, _loadRequest);
    } finally {
      if (mounted) setState(() => _participationBusy = false);
    }
  }

  Future<void> _inviteRespondent(String campaignId) async {
    final email = _inviteEmail.trim();
    if (email.isEmpty || _participationBusy) return;
    setState(() {
      _participationBusy = true;
      _inviteNote = null;
    });
    try {
      final result = await const Stage5FieldingApi().inviteByEmail(
        campaignId,
        email,
      );
      if (!mounted) return;
      setState(() {
        _inviteNote = result.ok
            ? 'Invited $email. They will see this questionnaire in Surveys on '
                  'their next refresh.'
            : result.failure?.message ?? 'The invitation was refused.';
        if (result.ok) _inviteEmail = '';
      });
    } finally {
      if (mounted) setState(() => _participationBusy = false);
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
      if (!mounted || request != _loadRequest || ticket != _collectionTicket) {
        return;
      }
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
      if (!mounted || request != _loadRequest || ticket != _collectionTicket) {
        return;
      }
      setState(() {
        _collection = null;
        _collectionCode = null;
        _collectionNote =
            'The target service could not be reached. Try reloading the questionnaire.';
      });
    } finally {
      if (mounted && request == _loadRequest && ticket == _collectionTicket) {
        setState(() => _collectionLoading = false);
      }
    }
  }

  /// Reads the respondent target configured before publication.
  ///
  /// A failed read leaves [_publicationTarget] null and states the failure. It is
  /// never rendered as "no target set": those are different facts and only one of
  /// them is the owner's to fix.
  Future<void> _loadPublicationTarget(String m2Id, int request) async {
    if (!mounted || request != _loadRequest) return;
    try {
      final result = await const Stage5PublicationApi().readTarget(m2Id);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        if (result.ok) {
          final quantity = result.value?['quantity'];
          final source = result.value?['source'];
          _publicationTarget = quantity is num ? quantity.toInt() : null;
          if (!_candidateEdited && _publicationTarget != null) {
            _candidateDraft = '$_publicationTarget';
          }
          _publicationTargetNote = source == 'CAMPAIGN'
              ? 'This target is bound to the published campaign.'
              : null;
        } else {
          _publicationTargetNote =
              'The respondent target could not be read. It is not assumed to be unset.';
        }
      });
    } on Object {
      if (!mounted || request != _loadRequest) return;
      setState(
        () => _publicationTargetNote =
            'The respondent target service could not be reached.',
      );
    }
  }

  /// Saves the pre-publication respondent target, then re-reads the verification
  /// so PUB-V2-07's row reflects the write rather than the previous figure.
  Future<void> _savePublicationTarget() async {
    final m2Id = _m2Id;
    final target = _clampCandidate(_candidateDraft);
    if (m2Id == null || target == null) return;
    final request = _loadRequest;
    setState(() {
      _publicationTargetBusy = true;
      _publicationTargetNote = null;
      _targetValidation = null;
    });
    try {
      final result = await const Stage5PublicationApi().saveTarget(
        m2Id,
        target,
        requestId: _requestId(),
      );
      if (!mounted || request != _loadRequest) return;
      setState(() {
        if (result.ok) {
          _publicationTarget = target;
          _candidateEdited = false;
          _candidateDraft = '$target';
          _publicationTargetNote = 'Target saved.';
        } else {
          _publicationTargetNote =
              result.failure?.code == 'CQ_COLLECTION_TARGET_INVALID'
              ? 'Enter a whole number from 1 to 9,999.'
              : 'The target could not be saved. Your draft has been kept.';
        }
      });
      if (result.ok) {
        _announce('collection-target-saved');
        // The requirement verdict is now stale: re-read it instead of assuming
        // the save satisfied PUB-V2-07.
        unawaited(_loadPublication(m2Id, request));
      }
    } on Object {
      if (mounted && request == _loadRequest) {
        setState(
          () => _publicationTargetNote =
              'The target service could not be reached. Your draft has been kept.',
        );
      }
    } finally {
      if (mounted && request == _loadRequest) {
        setState(() => _publicationTargetBusy = false);
      }
    }
  }

  /// Reads the backend's report gate. A failed read is kept as a compact,
  /// retryable state: it closes the report button but never invents eligibility
  /// or erases the collection figures already read from the server.
  Future<void> _loadReportEligibility(String m2Id, int request) async {
    if (!mounted || request != _loadRequest) return;
    final ticket = ++_reportEligibilityTicket;
    setState(() => _reportEligibilityLoading = true);
    try {
      final result = await component.reportEligibility.read(
        assessmentId: m2Id,
      );
      if (!mounted ||
          request != _loadRequest ||
          ticket != _reportEligibilityTicket) {
        return;
      }
      setState(() => _reportEligibility = result.ok ? result.value : null);
    } on Object {
      if (!mounted ||
          request != _loadRequest ||
          ticket != _reportEligibilityTicket) {
        return;
      }
      setState(() => _reportEligibility = null);
    } finally {
      if (mounted &&
          request == _loadRequest &&
          ticket == _reportEligibilityTicket) {
        setState(() => _reportEligibilityLoading = false);
      }
    }
  }

  /// Collection figures and the report gate are two reads of one persisted
  /// state. Any owner action that changes the target or collection refreshes
  /// both, so the button cannot linger on a verdict from an older target.
  Future<void> _reloadCollectionAndEligibility(int request) async {
    final m2Id = _m2Id;
    if (m2Id == null) return;
    await _loadCollection(m2Id, request);
    await _loadReportEligibility(m2Id, request);
  }

  void _retryCollectionState() {
    final m2Id = _m2Id;
    if (m2Id == null) return;
    unawaited(_reloadCollectionAndEligibility(_loadRequest));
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
        _collection!.isEnded) {
      return;
    }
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
      if (result.ok) {
        // The target is a report-access requirement, so the gate must be
        // recomputed from the server after the write. No optimistic unlock.
        await _reloadCollectionAndEligibility(request);
        _announce('collection-target-saved');
      }
    } on Object catch (_) {
      if (mounted && request == _loadRequest) {
        setState(
          () => _collectionNote =
              'The target service could not be reached. Your draft has been kept.',
        );
      }
    } finally {
      if (mounted && request == _loadRequest) {
        setState(() => _collectionBusy = false);
      }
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
  /// the response carries `productionFieldingAuthorized`, which reports the
  /// release-bound FIELDING event rather than a deployment switch.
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
      if (!mounted || request != _loadRequest) return;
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
      await _reloadCollectionAndEligibility(request);
      // And every other surface that reports stage progress is told: a
      // published instrument is what stage 5 completion reads, so the workspace
      // rail and the report gate must move with it.
      if (!mounted || request != _loadRequest) return;
      _announce('questionnaire-published');
      unawaited(_loadDistribution(m2Id, request));
      unawaited(_loadParticipation(m2Id, request));
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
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
