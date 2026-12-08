import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/research_objective_selection_page.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/assessment_journey_stepper.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/customer_questionnaire_step5.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage_four_question_development.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/dashboard_kit.dart'
    show SitewiseDialog;
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/core/utils/stage_url.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_report.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/business_description.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/explanation_candidate.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/chart_preview.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/question_charts.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_composition.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_measurement.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/synthetic_preview_gate.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage3_access.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/assessment_report_view.dart';

/// The web decision-support workflow, in five persisted stages.
///
/// ```text
/// .crumbs        Explore / Recommendations / Saved › Workspace
/// .asw-progress  N of 5 stages · current stage · bar
/// .asw-grid
///   main   .asw-stages   one card per stage (number, title, description,
///                        status, action) + the open stage's panel
///   aside  selected property · next action · capability verdicts
/// ```
///
/// Nothing here decides progress locally. Stage status, `current_stage`,
/// `progress_percent` and the next action all come from the persisted record
/// the backend derives from its stage timestamps and a runtime capability
/// probe, so a stage can only read as complete when a row says so.
///
/// **Platform separation.** This page is the Jaspr web decision-support
/// workflow: select property → business requirements → location evidence →
/// AI recommendation explanation → assessment report. The Flutter mobile
/// assessment is a data-collection workflow (assess → setup → evidence →
/// submit/save) with its own session store; it does not read or write the
/// `/api/v1/assessments` record and this page is not reachable from mobile
/// navigation.
@client
class AssessmentWorkspacePage extends StatefulComponent {
  /// The catalogue property id from `?id=` (e.g. `EP-01051`). The same
  /// identifier Explore, Property detail and Saved already use.
  final String propertyId;

  /// Optional `?stage=` deep link into one of the two in-page stage panels.
  final String stage;

  /// Optional `?businessType=` selection carried from Recommendations.
  /// Retained for route compatibility; the active M2 workflow owns declarations.
  final String businessType;

  /// Optional `?assessment=` — the standalone report route.
  ///
  /// When set, this page resolves that record by its own id and opens the
  /// assembled report immediately, so the document has an address of its own
  /// (`/entrepreneur/assessment-report?assessment=…`) instead of existing only
  /// as an in-place swap reached from "View report".
  ///
  /// It deliberately reuses this page rather than a second copy of the report:
  /// the document needs the record's Step-2 scope, its research objective, the
  /// governed explanation readback and the (development-gated) chart previews,
  /// and every one of those is already resolved here. A separate page would
  /// have to re-derive them, and the first thing to drift would be section 02
  /// claiming "no saved answers" beside a record that has them.
  final String reportAssessmentId;

  const AssessmentWorkspacePage({
    super.key,
    required this.propertyId,
    this.stage = '',
    this.businessType = '',
    this.reportAssessmentId = '',
  });

  @override
  State<AssessmentWorkspacePage> createState() => _AssessmentWorkspaceState();
}

class _AssessmentWorkspaceState extends State<AssessmentWorkspacePage>
    with AssessmentChangeSync<AssessmentWorkspacePage> {
  static const _api = AssessmentApi();

  /// The two stages whose body lives inside the workspace. The other three
  /// hand over to pages that already exist.
  static const _inlineStages = {'business_requirements', 'location_evidence'};

  /// All five checkpoint keys — every stage opens its own independent
  /// checkpoint view (the mockup's step1…step5 sections), navigated by the
  /// journey stepper.
  static const _stageKeys = {
    'select_property',
    'business_requirements',
    'location_evidence',
    'ai_explanation',
    'assessment_report',
  };

  late Future<_Load> _future = _open(component.propertyId);

  /// The last load this page resolved, and the property it belongs to.
  ///
  /// [_future] is the *initial* read. Once it answers, the page renders from
  /// this snapshot rather than from a future, so an ordinary refresh — a saved
  /// answer, an approved objective, a published questionnaire — replaces the
  /// record without re-running the read.
  ///
  /// Replacing the future used to drop the [FutureBuilder] back to `waiting`
  /// for one frame, which swapped the entire workspace for the page skeleton.
  /// That was a full-page flash on every save, and it destroyed and rebuilt the
  /// mounted stage component underneath: scroll position, an open disclosure
  /// and a half-typed draft all went with it.
  _Load? _load;

  /// The property [_load] was resolved for. A mismatch means the snapshot
  /// belongs to a different assessment and must not be rendered under this
  /// heading.
  String _loadKey = '';

  /// Which in-page stage panel is expanded. Seeded from `?stage=` in
  /// [initState] so a shared link lands on the panel it names.
  String? _openStage;

  /// Which checkpoint view is on screen — one of [_stageKeys]. Null falls
  /// back to the record's own current stage. Each checkpoint is independent:
  /// the workspace renders exactly one at a time.
  String? _checkpoint;

  /// Step 1's saved-property search query.
  String _propSearch = '';

  /// Step 3's findings filter: `all` | `selected` | `unselected`.
  String _evidenceFilter = 'all';

  /// Step 3's findings search query.
  String _evidenceSearch = '';

  /// Step 3's findings the user marked for research (metric keys). Component
  /// state only — the backend has no endpoint for these, so nothing here is
  /// presented as persisted.
  final Set<String> _bdjSelected = <String>{};

  /// Step 3's expanded finding cards (metric keys).
  final Set<String> _bdjExpanded = <String>{};

  /// Step 3's objective decision: `confirm` | `refine` | `add`.
  String _bdjDecision = 'confirm';

  /// Step 3's follow-up note for refine / add decisions.
  String _bdjDetails = '';

  /// Step 3's decision-save status line; error renders in the warning tone.
  String? _bdjStatus;
  bool _bdjStatusError = false;

  /// Step 4's approve / reject decision per candidate id (`approve` | `reject`).
  final Map<String, String> _reviewDecisions = <String, String>{};

  /// Step 4's reasoning-panel state per candidate id. Absent means "the group
  /// default": high-relevance candidates open, the rest collapsed.
  final Map<String, bool> _reviewExpanded = <String, bool>{};

  /// Step 4's tab filter: `all` | `decided`.
  String _reviewFilter = 'all';

  /// Step 4's inline "add a question" form.
  bool _reviewAddOpen = false;
  String _reviewDraftQuestion = '';
  String _reviewDraftContext = '';
  String? _reviewAddError;
  final List<({String question, String context})> _reviewCustom =
      <({String question, String context})>[];

  /// The property whose assessment is open as an in-place detail view. Set by
  /// the listing's row actions so the workspace content swaps in WITHOUT a
  /// page navigation (the report tab's gate→content behaviour, and the
  /// mockup's showDetail/back pattern). A `?id=` deep link always wins.
  String? _openPropertyId;

  /// The property the workspace flow is bound to: the URL's `?id=` when
  /// present, otherwise the in-place selection from the listing.
  String get _activePropertyId => component.propertyId.isNotEmpty
      ? component.propertyId
      : (_openPropertyId ?? '');

  /// True when the workspace was opened in place from the listing (no `?id=`
  /// in the URL), so a back-to-assessments control is offered.
  bool get _openedInPlace =>
      component.propertyId.isEmpty && _openPropertyId != null;

  bool _busy = false;
  String? _notice;
  AssessmentFailure? _writeError;

  /// The record the last successful read or write returned. Kept so the
  /// requirements form can seed itself from what is actually persisted.
  AssessmentRecord? _record;

  String? _readinessAssessmentId;
  Map<String, dynamic>? _workflowReadiness;

  /// A server-side blocking reason: stage 3 not enterable, M2 link changed, or
  /// a question the owner still has to answer. This is not a failed request.
  String? _readinessError;

  /// True only when the readiness *retrieval itself* failed. This is the sole
  /// condition that offers "Retry progress check": a blocking verdict is not
  /// a transport failure and retrying it would only repeat the same answer.
  bool _readinessRetrievalFailed = false;

  /// A message about the owner's in-progress declaration edit, kept apart from
  /// [_readinessError] so "save your changes" never reads as a server failure.
  String? _declarationNotice;

  int _readinessRequest = 0;

  /// True while a readiness read is in flight.
  ///
  /// The last verified snapshot stays on screen during the read (see
  /// [_refreshWorkflowReadiness]) so the stepper, the blocker sentence and the
  /// Continue controls do not collapse and pop back on every write. This flag
  /// is what keeps that retained snapshot from authorizing anything: a
  /// transition is only offered once a read has settled.
  bool _readinessChecking = false;

  /// True when the last readiness read failed while a snapshot was on screen.
  ///
  /// The snapshot is still displayed — it is the last thing the server actually
  /// said, and replacing it with nothing tells the reader less — but it is
  /// marked stale and cannot be used as current write authorization.
  bool _readinessStale = false;

  /// The assessment whose Stage 3 objective list has resolved, or empty.
  ///
  /// Held as the id rather than a bool so a late callback from an assessment
  /// the reader has left cannot unlock the Continue control for the one now on
  /// screen.
  String _stage3ReadyFor = '';

  /// Reported by [ResearchObjectiveSelectionPage] once its own read settles.
  void _onStage3Ready(bool ready) {
    if (!mounted) return;
    final id = _record?.assessmentId ?? '';
    if (id.isEmpty) return;
    if (ready) {
      if (_stage3ReadyFor == id) return;
      setState(() => _stage3ReadyFor = id);
      return;
    }
    if (_stage3ReadyFor == id) setState(() => _stage3ReadyFor = '');
  }

  bool _declarationEditing = false;

  /// Restored V3 owns its own single submit action inside the M2 panel. The
  /// older workspace-level Continue button is hidden for that instrument so
  /// Stage 2 exposes exactly one primary submission control.
  bool _m2RestoredV3 = false;

  /// Coalescing guard for [_reloadRecord].
  ///
  /// The governed Stage 3/4 panels can save several decisions in a row (one
  /// objective, then five questions). Each save publishes on the assessment
  /// change bus, and the page answers by re-reading the record. Letting every
  /// request run would be wasteful and, worse, wrong: the answers can arrive out
  /// of order and an older record could land last and overwrite a newer one. So
  /// one read runs at a time, and any request that arrives while it is in flight
  /// sets [_stageReloadQueued] instead, causing exactly one more read afterwards
  /// — which is enough, because that read already reflects every save that
  /// queued it.
  bool _stageReloadInFlight = false;
  bool _stageReloadQueued = false;

  void _invalidateWorkflowReadiness() {
    _readinessRequest++;
    _readinessAssessmentId = null;
    _workflowReadiness = null;
    _readinessChecking = false;
    _readinessStale = false;
    _readinessError = null;
    _readinessRetrievalFailed = false;
    _declarationNotice = null;
    _declarationEditing = false;
    _m2LinkRequest++;
    _m2LinkFor = '';
    _m2LinkId = '';
    _m2LinkStatus = 'idle';
    _m2LinkError = null;
    _m2RestoredV3 = false;
  }

  /// Read the readiness payload, optionally retrying after a write.
  ///
  /// Two failure shapes used to strand this page until the user reloaded:
  ///
  /// 1. the refresh returned silently when [_readinessAssessmentId] had not
  ///    caught up with the id being asked for, leaving `_workflowReadiness`
  ///    null and therefore no "Continue to Stage 3" control;
  /// 2. a confirmation is written by one request and read by the next, so a
  ///    read that lands before the write is visible still answers "confirm
  ///    first" -- and nothing re-read it.
  ///
  /// So the id is adopted rather than compared, and a post-write caller gets a
  /// bounded number of retries. The retry stops the moment stage 2 is complete,
  /// so a healthy save costs exactly one request.
  Future<void> _refreshWorkflowReadiness(
    String assessmentId, {
    bool afterWrite = false,
  }) async {
    if (!mounted || _declarationEditing) return;
    if (_readinessAssessmentId != assessmentId) {
      _readinessAssessmentId = assessmentId;
    }
    final attempts = afterWrite ? 4 : 1;
    for (var attempt = 0; attempt < attempts; attempt++) {
      if (attempt > 0) {
        await Future<void>.delayed(Duration(milliseconds: 150 * attempt));
        if (!mounted ||
            _declarationEditing ||
            _readinessAssessmentId != assessmentId) {
          return;
        }
      }
      final request = ++_readinessRequest;
      setState(() {
        // Keep the last verified payload on screen while this read is in
        // flight. Nulling it made every readiness-derived surface — the
        // stepper's enterability, the Continue controls, the rail — collapse
        // to its unverified shape and pop back a moment later, which read as
        // the page forgetting what it knew. `_readinessChecking` is what
        // blocks a transition meanwhile; the payload is display-only.
        _readinessChecking = true;
        _readinessError = null;
        _readinessRetrievalFailed = false;
      });
      final result = await _api.workflowReadiness(assessmentId);
      if (!mounted ||
          _declarationEditing ||
          _readinessAssessmentId != assessmentId) {
        return;
      }
      if (request != _readinessRequest) {
        // Another refresh started while this one was in flight. Retrying is
        // cheaper than leaving the page with no payload at all.
        continue;
      }
      setState(() {
        _readinessChecking = false;
        // Adopt the payload only when the read succeeded. A failure keeps the
        // previous snapshot for display but marks it stale, so it can never be
        // used as current authorization.
        if (result.ok) {
          _workflowReadiness = result.value;
          _readinessStale = false;
        } else {
          _readinessStale = _workflowReadiness != null;
        }
        _readinessRetrievalFailed = !result.ok;
        if (!result.ok) {
          _readinessError =
              result.failure?.message ??
              'Assessment progress could not be verified.';
        }
      });
      if (!result.ok) return;
      if (!afterWrite) return;
      if ((result.value?['stage_2'] as Map?)?['complete'] == true) return;
    }
  }

  /// Opens a downstream checkpoint through its readiness guard, with the same
  /// bounded retry [_continueToBusinessReview] already uses.
  ///
  /// The guard reads the page's cached readiness snapshot. That snapshot is
  /// refreshed after in-page writes, but a click can also follow a change the
  /// page did not make — a confirmation finished inside the panel's own async
  /// flow, or a stage the backend unlocked between the last fetch and now. A
  /// guard that only consults the cache silently drops such a click: the button
  /// appears dead and a manual browser reload is the only way through, which is
  /// exactly the intermittent "Stage 4 needs a reload" behaviour. So when the
  /// cache refuses, refresh readiness once and re-check; the server's verdict,
  /// not the cache's age, decides. If the stage is still not enterable the
  /// panel's own blocked state stays visible and nothing is opened — viewing
  /// never grants anything.
  Future<void> _openStageWhenEnterable(
    AssessmentRecord record,
    String key,
  ) async {
    if (_stageEnterable(key)) {
      _openCheckpoint(key);
      return;
    }
    await _refreshWorkflowReadiness(record.assessmentId, afterWrite: true);
    if (!mounted || _readinessAssessmentId != record.assessmentId) return;
    if (_stageEnterable(key)) {
      _openCheckpoint(key);
    }
  }

  /// True only when the last readiness read has settled and the server's own
  /// verdict for [key] is "enterable".
  ///
  /// A snapshot retained on screen while a re-read is in flight, or one kept
  /// after a failed re-read, is display-only: it describes what the server said
  /// last time, not what it says now, so it never authorizes a transition.
  bool _stageEnterable(String key) =>
      !_readinessChecking &&
      !_readinessStale &&
      canViewAssessmentStage(key, _workflowReadiness);

  Future<void> _continueToBusinessReview(String assessmentId) async {
    // The click usually follows a confirmation, so allow the bounded retry: a
    // read that lands before the write is visible must not report "confirm the
    // declaration" for a declaration that is already confirmed.
    await _refreshWorkflowReadiness(assessmentId, afterWrite: true);
    if (!mounted ||
        _readinessAssessmentId != assessmentId ||
        _declarationEditing) {
      return;
    }
    final readinessM2 =
        (_workflowReadiness?['stage_2'] as Map?)?['m2_assessment_id'];
    // A snapshot kept after a failed re-read describes the previous verdict.
    // Entering Stage 3 on it would be an authorization decision taken on data
    // the server has stopped confirming.
    if (_readinessStale ||
        (_workflowReadiness?['stage_3'] as Map?)?['enterable'] != true ||
        readinessM2 is! String ||
        readinessM2.isEmpty) {
      setState(() {
        // A verdict from the server, not a failed request. Retrying the read
        // would return the same answer, so no recovery control is offered.
        _readinessRetrievalFailed = false;
        _readinessError ??=
            'Confirm the current saved M2 declaration before continuing.';
      });
      return;
    }
    // Stage 2 may never have been opened in this page instance. Always verify
    // the active relationship rather than comparing to an empty local cache.
    final readinessRequest = _readinessRequest;
    final linkRequest = ++_m2LinkRequest;
    try {
      final matches = await verifyStage3M2Link(
        expectedM2Id: readinessM2,
        readCurrentLink: () => AppLocator.m2.linkForMarketplace(assessmentId),
      );
      if (!mounted ||
          _readinessAssessmentId != assessmentId ||
          _declarationEditing ||
          readinessRequest != _readinessRequest ||
          linkRequest != _m2LinkRequest) {
        return;
      }
      if (!matches) {
        setState(() {
          _m2LinkFor = '';
          _m2LinkId = '';
          _workflowReadiness = null;
          _readinessStale = false;
          _readinessRetrievalFailed = false;
          _readinessError =
              'The M2 link changed. Reload the linked questionnaire before continuing.';
        });
        return;
      }
      setState(() {
        _m2LinkFor = assessmentId;
        _m2LinkId = readinessM2;
        _m2LinkStatus = 'linked';
        _m2LinkError = null;
      });
      _openCheckpoint('location_evidence');
    } catch (error) {
      if (!mounted ||
          _readinessAssessmentId != assessmentId ||
          readinessRequest != _readinessRequest ||
          linkRequest != _m2LinkRequest) {
        return;
      }
      setState(() {
        _readinessError = _m2FailureText(error);
        _readinessRetrievalFailed = true;
      });
    }
  }

  /// CP-10F: the M2 assessment resolved for the assessment currently open.
  ///
  /// `idle` before the first lookup, then `loading`, then `linked` (with
  /// [_m2LinkId]), `unlinked` (no M2 record exists yet), `initializing`, or
  /// `error`. The panel is only mounted once an id has actually been resolved,
  /// so it can never fall back to "the newest M2 assessment".
  String _m2LinkId = '';
  String _m2LinkStatus = 'idle';
  String? _m2LinkError;
  String _m2LinkFor = '';
  int _m2LinkRequest = 0;
  // Which operation produced the current error state. Retry always verifies
  // the read-only link first: if a lost initialization response actually
  // created a record, the verification mounts it instead of posting again.
  bool _m2RetryInitialization = false;

  /// Whether the collapsed location-scoring inputs are expanded.
  bool _showScoringForm = false;

  /// Stage 2 form values. Numbers stay as text so an emptied field is visibly
  /// empty and invalid — never silently coerced to zero.
  _RequirementsDraft? _draft;
  Map<String, String> _draftErrors = const {};

  Future<List<String>>? _typesFuture;
  Future<ApiResult<EvidencePayload>>? _evidenceFuture;

  /// Step 5's assembled report read, loaded the first time the report
  /// checkpoint is opened, so browsing another stage never calls the report
  /// assembler. The endpoint is read-only: it advances nothing.
  ///
  /// The bundle carries the RP-13 business description read with it: the report
  /// document cannot be assembled without section 02, and two independent
  /// futures would let the document render once without it and again with it.
  Future<_ReportBundle>? _reportFuture;
  String? _objectiveExecutionMessage;
  bool _preparingObjectiveExplanation = false;

  Future<void> _prepareObjectiveExplanation(AssessmentRecord record) async {
    if (_preparingObjectiveExplanation) return;
    final id = record.assessmentId;
    setState(() {
      _preparingObjectiveExplanation = true;
      _objectiveExecutionMessage =
          'Preparing the evidence-bound request. No cloud call is being made.';
    });
    final result = await _api.objectiveExplanationPreview(id);
    if (!mounted) return;
    setState(() {
      _preparingObjectiveExplanation = false;
      if (result.ok && result.value != null) {
        final preview = result.value!;
        final manifest = preview['manifest'] as Map? ?? const {};
        _objectiveExecutionMessage =
            'Awaiting fresh execution consent. ${manifest['provider']} / ${manifest['model']}; '
            '${manifest['maximum_calls']} call; objectives ${manifest['selected_objectives']}; '
            '${manifest['actual_input_bytes']} input bytes; output ceiling ${manifest['max_output_tokens']} tokens; '
            'timeout ${manifest['timeout_seconds']} seconds; no retries; cost estimate unavailable; no spending cap. '
            'Manifest ${preview['manifest_sha256']}. No call was dispatched.';
      } else {
        _objectiveExecutionMessage =
            'The execution proposal could not be prepared. Existing charts remain available.';
      }
    });
  }

  // --- Assessments listing (the tab's default view) -------------------------
  //
  // The listing is the workspace's entry state: the entrepreneur's real
  // assessment records from the authenticated history endpoint, filterable by
  // status and searchable by property. Records are opened (in-progress rows
  // deep-link straight to the questionnaire) or deleted — never created from
  // this page; starting an assessment happens through the workspace's own
  // `?id=` entry points on a saved property.

  /// The account's assessment records. A failed read renders the failure
  /// state — the listing never invents rows.
  Future<ApiResult<AssessmentHistory>>? _historyFuture;

  /// `all` | `in-progress` | `completed` — the listing's status filter.
  String _listFilter = 'all';

  /// The listing's free-text search over property and assessment identity.
  String _listSearch = '';

  /// The card selected in the entry page's left column. Null means "no explicit
  /// choice yet", in which case the first visible record is shown — selection
  /// is presentation state and is never persisted.
  String? _selectedAssessmentId;

  /// The entry page's sort order: `recent` | `oldest` | `title` | `progress`.
  String _listSort = 'recent';

  /// The record whose assembled report is open IN PLACE.
  ///
  /// Non-null swaps the whole tab content for the report document — the report
  /// is a destination reached from "View report", never a replacement for the
  /// step-5 checkpoint. Clearing it returns the caller exactly where it was
  /// (the entry page or the step-5 checkpoint).
  AssessmentRecord? _reportRecord;

  /// Why the standalone report route could not resolve its record, if it
  /// could not. Non-null renders the failure instead of an endless skeleton.
  String? _reportByIdError;

  // --- Respondents ----------------------------------------------------------
  //
  // Read-only. The panel reports the count the server holds for this
  // assessment; it does not ask the owner to declare one. The earlier design
  // had the owner set a target that gated the report, but the figure was never
  // sent anywhere (it lived in browser storage), so the gate protected a number
  // only that browser could see.

  // --- Create-assessment dialog ---------------------------------------------

  /// Whether the create dialog is open. Opening it lazy-loads the account's
  /// saved properties exactly once.
  bool _createOpen = false;

  /// The saved properties, resolved against the catalogue. Null until the
  /// first read completes.
  Future<AssessmentSelectableProperties>? _selectableFuture;

  /// The dialog's search query.
  String _dialogSearch = '';

  /// The catalogue refs the entrepreneur selected in the dialog, in selection
  /// order.
  ///
  /// The dialog's single choice. The backend's create-or-resume contract is
  /// per property (one `property_id` per assessment row) and there is no
  /// combined multi-property prediction or report, so a shortlist only ever
  /// produced several unrelated records from one click — which read as one
  /// assessment and was not. See [_toggleDialogSelection].
  final List<String> _selectedRefs = <String>[];

  /// True while the per-property create requests are in flight.
  bool _creating = false;

  /// The dialog's own failure text — per-property refusals, verbatim.
  String? _dialogError;

  // --- Delete-assessment dialog ----------------------------------------------

  /// The record whose deletion is awaiting confirmation, or null.
  AssessmentRecord? _deleteTarget;

  /// True while the delete request is in flight.
  bool _deleting = false;

  /// The dialog's own failure text — the backend's refusal, verbatim.
  String? _deleteError;

  @override
  void initState() {
    super.initState();
    if (_inlineStages.contains(component.stage)) _openStage = component.stage;
    if (_stageKeys.contains(component.stage)) _checkpoint = component.stage;
    if (component.reportAssessmentId.isNotEmpty) _openReportById();
    _trackAssessmentOf(_future);
  }

  @override
  void dispose() {
    // Without this the bus keeps this State alive for the session and keeps
    // re-reading an assessment the reader has left.
    detachChangeSync();
    super.dispose();
  }

  /// Resolves the standalone report route's record and opens the document.
  ///
  /// The read is owner-scoped on the server (`GET /assessments/{id}` answers
  /// 404 for another owner's record), so a success here is already proof the
  /// caller may read this report — the page does not re-check ownership.
  void _openReportById() {
    final future = _api.byId(component.reportAssessmentId);
    future.then((result) {
      if (!mounted) return;
      setState(() {
        if (result.ok) {
          _reportRecord = result.value;
          _reportByIdError = null;
        } else {
          _reportByIdError =
              result.failure?.message ??
              'The assessment could not be read, so its report cannot be '
                  'assembled.';
        }
      });
    });
  }

  /// Re-runs the load when the route changes the property.
  ///
  /// The router reuses the same element for the same route, so a query-only
  /// change (Stage 1 → `/entrepreneur/assessments?id=…`) arrives here rather
  /// than as a fresh state. Without this the workspace would keep showing the
  /// previous property's record.
  @override
  void didUpdateComponent(covariant AssessmentWorkspacePage oldComponent) {
    super.didUpdateComponent(oldComponent);
    // The standalone report route can change its `?assessment=` while the
    // router reuses this element (one report → another). Re-resolve rather than
    // keeping the previous document on screen under the new id.
    if (oldComponent.reportAssessmentId != component.reportAssessmentId) {
      _reportRecord = null;
      _reportByIdError = null;
      _reportFuture = null;
      if (component.reportAssessmentId.isNotEmpty) _openReportById();
    }
    if (oldComponent.propertyId == component.propertyId) {
      if (oldComponent.stage != component.stage) {
        _checkpoint = _stageKeys.contains(component.stage)
            ? component.stage
            : null;
      }
      return;
    }
    _invalidateWorkflowReadiness();
    _openStage = _inlineStages.contains(component.stage)
        ? component.stage
        : null;
    _checkpoint = _stageKeys.contains(component.stage) ? component.stage : null;
    _record = null;
    _draft = null;
    _draftErrors = const {};
    _typesFuture = null;
    _evidenceFuture = null;
    _reportFuture = null;
    _resetReview();
    _propSearch = '';
    _evidenceFilter = 'all';
    _evidenceSearch = '';
    _notice = null;
    _writeError = null;
    // Entering or leaving the listing view: its reads and dialog state are
    // rebuilt from scratch so a stale record never survives the round trip.
    _historyFuture = null;
    _listFilter = 'all';
    _listSearch = '';
    _createOpen = false;
    _dialogSearch = '';
    _selectedRefs.clear();
    _dialogError = null;
    _selectableFuture = null;
    _deleteTarget = null;
    _deleteError = null;
    // A route change (including leaving a `?id=` URL) always wins over any
    // in-place selection.
    _openPropertyId = null;
    _reportRecord = null;
    _selectedAssessmentId = null;
    _listSort = 'recent';
    // A different property is a different assessment: the previous snapshot
    // must not be rendered under the new heading while the read is in flight.
    _load = null;
    _loadKey = '';
    _future = _open(component.propertyId);
    // Re-point the change subscription at the new assessment. Leaving it on the
    // previous one would refresh this page whenever the assessment it no longer
    // shows changed.
    detachChangeSync();
    _trackAssessmentOf(_future);
  }

  // ------------------------------------------------------------------- load

  /// Reads the persisted record without creating one. A page view must not
  /// start an assessment: the entrepreneur decides that with the Start button.
  static Future<_Load> _open(String propertyId) async {
    final result = await _api.byProperty(propertyId);
    if (!result.ok) return _Failed(result.failure!);
    final record = result.value;
    if (record != null) return _Started(record);

    // No record yet. Identify the listing anyway so the start screen says what
    // it is about to assess, through the same catalogue read Explore uses.
    final property = await _api.property(propertyId);
    return _NotStarted(
      propertyId: propertyId,
      property: property.ok ? property.value : null,
      failure: property.ok ? null : property.failure,
    );
  }

  void _reload(String propertyId) {
    setState(() {
      _invalidateWorkflowReadiness();
      _notice = null;
      _writeError = null;
      _draft = null;
      _reportFuture = null;
      // A retry must actually re-read: keeping the snapshot would render the
      // failed attempt's absence of a record for ever.
      _load = null;
      _loadKey = '';
      _future = _open(propertyId);
    });
    _trackAssessmentOf(_future);
  }

  /// Opens an assessment IN PLACE from the listing row (user request: row
  /// clicks must swap this page's content, not navigate — the report tab's
  /// gate→content behaviour and the mockup's showDetail/back pattern).
  /// `?id=` deep links keep working through the normal route flow.
  void _openAssessment(String propertyId, {String? stage}) {
    setState(() {
      _invalidateWorkflowReadiness();
      _openPropertyId = propertyId;
      replaceStageInUrl(stage ?? '', propertyId: propertyId);
      _reportRecord = null;
      _checkpoint = _stageKeys.contains(stage) ? stage : null;
      _openStage = _inlineStages.contains(stage) ? stage : null;
      _record = null;
      _draft = null;
      _draftErrors = const {};
      _typesFuture = null;
      _evidenceFuture = null;
      _reportFuture = null;
      _resetReview();
      _propSearch = '';
      _evidenceFilter = 'all';
      _evidenceSearch = '';
      _notice = null;
      _writeError = null;
      _busy = false;
      _load = null;
      _loadKey = '';
      _future = _open(propertyId);
    });
    // Re-point the subscription at the assessment this property resolves to.
    // Without it an assessment opened in place never announced its own writes,
    // so the stepper and the counters only moved after a manual reload.
    _trackAssessmentOf(_future);
  }

  /// Returns from the in-place workspace to the listing without a route
  /// change — the mockup's back-to-list control. The listing is re-read so a
  /// record changed in the workspace shows its new state.
  void _closeAssessment() {
    setState(() {
      _invalidateWorkflowReadiness();
      replaceStageInUrl('', propertyId: '');
      _openPropertyId = null;
      _checkpoint = null;
      _openStage = null;
      _record = null;
      _reportRecord = null;
      _draft = null;
      _draftErrors = const {};
      _typesFuture = null;
      _evidenceFuture = null;
      _reportFuture = null;
      _resetReview();
      _propSearch = '';
      _evidenceFilter = 'all';
      _evidenceSearch = '';
      _notice = null;
      _writeError = null;
      _busy = false;
      // The listing is a different destination: drop the workspace snapshot and
      // stop listening to an assessment this page no longer shows.
      _load = null;
      _loadKey = '';
      _historyFuture = _loadListing();
    });
    // Detached outside `setState` so the bus is never mutated during a build
    // phase triggered by the rebuild above.
    detachChangeSync();
  }

  /// Opens the assembled report IN PLACE.
  ///
  /// The report is a destination, not a stage: it is reached from "View report"
  /// (entry page and step 5) and replaces the tab's content without a
  /// navigation, exactly like the workspace itself. The memoised payload is
  /// dropped first so a report opened after a stage change is current.
  ///
  /// There is no target gate. It used to refuse the report until the owner
  /// declared a sample size, but that figure lived in this browser's storage and
  /// reached no server — so the gate locked the report on every other device
  /// while telling the owner it was their own decision. The report already marks
  /// each section whose evidence is missing, which is the honest signal.
  void _openReport(AssessmentRecord record) {
    setState(() {
      _reportRecord = record;
      _reportFuture = null;
      _notice = null;
      _writeError = null;
    });
  }

  /// Returns from the report document to whatever opened it.
  void _closeReport() => setState(() {
    _reportRecord = null;
    _notice = null;
    _writeError = null;
  });

  /// Step 4's per-session review state (decisions, expanded reasoning, the
  /// add-question draft) is dropped whenever the open record changes.
  void _resetReview() {
    _reviewDecisions.clear();
    _reviewExpanded.clear();
    _reviewFilter = 'all';
    _reviewAddOpen = false;
    _reviewDraftQuestion = '';
    _reviewDraftContext = '';
    _reviewAddError = null;
    _reviewCustom.clear();
  }

  Future<List<String>> _types() {
    final existing = _typesFuture;
    if (existing != null) return existing;
    // A failed lookup yields no options, and the form then says the list is
    // unavailable rather than offering values that may match nothing.
    final future = _api.propertyTypes().then(
      (result) => result.ok ? result.value! : const <String>[],
    );
    _typesFuture = future;
    return future;
  }

  Future<ApiResult<EvidencePayload>> _evidence(String propertyId) =>
      _evidenceFuture ??= _api.evidence(propertyId);

  void _retryEvidence(String propertyId) =>
      setState(() => _evidenceFuture = _api.evidence(propertyId));

  /// Step 5's report read, memoised per assessment so switching checkpoints
  /// back and forth does not re-assemble the document on every tap.
  ///
  /// The business description is read after the report, not in parallel: when
  /// the report itself fails the description is not fetched at all, so a failed
  /// page never issues a second request whose result it cannot use.
  Future<_ReportBundle> _report(AssessmentRecord record) =>
      _reportFuture ??= _loadReport(record);

  Future<_ReportBundle> _loadReport(AssessmentRecord record) async {
    // The composition is read first because it carries the report body it
    // describes. Asking for both would rebuild the same evidence twice for one
    // document — the composition endpoint already assembles the report to
    // decide section states, so embedding it costs nothing extra and removes a
    // whole round trip.
    final composition = await _api.reportComposition(record.assessmentId);
    final embedded = composition.ok ? composition.value?.reportPayload : null;

    final report = embedded != null
        ? ApiResult<AssessmentReportPayload>.success(
            AssessmentReportPayload.fromJson(embedded),
          )
        : await _api.report(record.assessmentId);
    if (!report.ok) return _ReportBundle(report, null);

    final businessRead = _api.businessDescription(record.assessmentId);
    final explanationRead = _loadExplanation(record);
    final chartPreviewsRead = _loadChartPreviews(
      record,
      report.value?.measurement,
    );
    // The fixed-question register is read for every report, in every build: it
    // is an inventory of thirteen questions, and a row that was never measured
    // is a statement the report owes the reader. Whether any row may be *drawn*
    // is still the server's decision — with the preview switch off it attaches
    // no spec, so this call cannot put a chart on the page by itself.
    final questionChartsRead = _loadQuestionCharts(record);
    final business = await businessRead;
    final explanation = await explanationRead;
    final chartPreviews = await chartPreviewsRead;
    final questionCharts = await questionChartsRead;
    // A failed composition is never fatal: the view falls back to its own
    // section list, which is what it did before the composition existed. It is
    // not silently "no composition" — the coverage section says the composition
    // could not be read, so a section never quietly loses the state it should
    // have shown.
    return _ReportBundle(
      report,
      business.ok ? business.value : null,
      explanation,
      chartPreviews,
      composition.ok ? composition.value : null,
      questionCharts,
    );
  }

  /// The fixed-question register, or `null` when it could not be read.
  ///
  /// Deliberately not gated on the synthetic-preview switch, unlike
  /// [_loadChartPreviews]. The register's inventory half names no count and no
  /// distribution — it says which of the thirteen questions exist, what each one
  /// asks and why it is or is not shown — so it is reportable in a production
  /// build. The disclosure half arrives only as a `spec`, which the server
  /// attaches under its own switch, so reading this never widens what may be
  /// disclosed.
  ///
  /// A failure is folded into `null` rather than failing the report: a document
  /// that assembled must not become an error page because a diagnostic register
  /// was refused. The section then says the register could not be read, which is
  /// not the same statement as "thirteen questions, none measured".
  Future<QuestionCharts?> _loadQuestionCharts(AssessmentRecord record) async {
    final charts = await _api.questionCharts(record.assessmentId);
    return charts.ok ? charts.value : null;
  }

  /// Development-only: the eligible frozen synthetic charts for this campaign.
  ///
  /// Round 24, Gate 5. Returns `null` **without issuing any request** unless
  /// the compile-time and runtime-origin gate is open, so a production build
  /// never asks the server for a diagnostic payload even if a user manipulates
  /// frontend state. The server enforces its own three controls regardless —
  /// the module switch, the per-run developer grant, and the frozen instrument
  /// gate — so a 403 or a 503 here is the *expected* answer for a caller
  /// without a grant, and it is folded into `null` rather than failing the
  /// report: a report that assembled must not become an error page because a
  /// diagnostic was refused.
  ///
  /// The campaign is taken from the report's own measurement association, not
  /// from `/explanations/binding`. Two reasons, both learned from the running
  /// system rather than assumed: the binding route answers `503` while
  /// `cq_runtime_enabled` is off, so a client that depended on it would never
  /// issue the preview request at all; and the association is already the
  /// section-05 identity the preview sits under, so reading it here means the
  /// chart cannot describe a different campaign from the one the hold names.
  /// The endpoint still refuses a campaign that is not this assessment's own.
  Future<ChartPreviewBundle?> _loadChartPreviews(
    AssessmentRecord record,
    ReportMeasurement? measurement,
  ) async {
    if (!syntheticPreviewEnabled) return null;
    final identity = measurement?.identity;
    final m2AssessmentId = identity?.m2AssessmentId ?? record.m2AssessmentId;
    final campaignId = identity?.campaignId;
    if (m2AssessmentId == null || m2AssessmentId.isEmpty) return null;
    if (campaignId == null || campaignId.isEmpty) return null;
    final previews = await _api.chartPreviews(
      m2AssessmentId: m2AssessmentId,
      campaignId: campaignId,
    );
    return previews.ok ? previews.value : null;
  }

  /// The explanation the report may show.
  ///
  /// EX-05 closes the three EX-04 gaps: the readback envelope carries the
  /// assessment/campaign/snapshot identity, the backend resolves that chain
  /// from the authenticated owner's records, and a store-backed read endpoint
  /// returns the persisted candidate. The client still verifies every returned
  /// identity before drawing anything.
  ///
  /// The module-level notice remains the honest answer when no result exists.
  /// If a result exists but is substantive and unadmitted, no card is shown —
  /// a warning would still confirm that a measurement exists.
  Future<ExplanationPanel?> _loadExplanation(AssessmentRecord record) async {
    final availability = await _api.explanationAvailability();
    ExplanationPanel? moduleHeld;
    if (availability.ok && availability.value?['state'] == 'held') {
      final message = availability.value?['message'];
      moduleHeld = ExplanationPanel.unavailable(
        reason: message is String && message.trim().isNotEmpty ? message : null,
      );
    }

    final m2AssessmentId = record.m2AssessmentId;
    if (m2AssessmentId == null) return moduleHeld;
    final bindingResult = await _api.explanationBinding(m2AssessmentId);
    if (!bindingResult.ok || bindingResult.value == null) return moduleHeld;
    final binding = bindingResult.value!;
    // The binding contract is keyed by the M2 assessment, not the marketplace
    // record: `/cq/assessments/{id}/explanations/binding` is addressed with
    // `m2AssessmentId` and echoes that id back. Comparing it to
    // `record.assessmentId` could never succeed, which silently disabled the
    // whole governed readback path.
    if (binding['assessment_id']?.toString() != m2AssessmentId) {
      return moduleHeld;
    }
    final campaignId = binding['campaign_id']?.toString();
    final snapshots = binding['snapshots'];
    if (campaignId == null || campaignId.isEmpty || snapshots is! List) {
      return moduleHeld;
    }

    var sawResult = false;
    for (final entry in snapshots) {
      if (entry is! Map) continue;
      final snapshot = Map<String, dynamic>.from(entry);
      final snapshotId = snapshot['snapshot_id']?.toString();
      final questionId = snapshot['slot_id']?.toString();
      final contextHash = snapshot['context_hash']?.toString();
      if (snapshotId == null || questionId == null || contextHash == null) {
        continue;
      }
      final read = await _api.explanationReadback(
        assessmentId: m2AssessmentId,
        campaignId: campaignId,
        snapshotId: snapshotId,
        questionId: questionId,
        contextHash: contextHash,
      );
      if (!read.ok || read.value == null) continue;
      sawResult = true;
      ExplanationPanel panel;
      try {
        panel = ExplanationPanel.fromReadback(read.value!);
      } on FormatException {
        continue;
      }
      // The readback envelope carries the M2 assessment id the route was
      // addressed with, so identity is checked against that — not the
      // marketplace record id.
      if (panel.assessmentId != m2AssessmentId ||
          panel.campaignId != campaignId ||
          panel.snapshotId != snapshotId ||
          !panel.boundToSnapshot(snapshotId)) {
        continue;
      }
      if (panel.isRenderable) return panel;
    }
    // A stored candidate that cannot be shown is not the same as no candidate.
    return sawResult ? null : moduleHeld;
  }

  // ------------------------------------------------------------------ writes

  /// Creates the record. The backend resumes an existing one instead of
  /// duplicating it, so this is safe from every entry point.
  Future<void> _start(String propertyId) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _writeError = null;
      _notice = null;
    });
    final result = await _api.start(propertyId);
    if (!mounted) return;
    if (!result.ok) {
      setState(() {
        _busy = false;
        _writeError = result.failure;
      });
      return;
    }
    final started = result.value!;
    setState(() {
      _busy = false;
      _record = started.assessment;
      _adoptLoad(_Started(started.assessment));
      _notice = started.created
          ? 'Assessment started. Stage 1 is recorded as complete because '
                'the property is now bound to it.'
          : 'Your existing assessment for this property was reopened. '
                'Nothing was duplicated.';
    });
  }

  // -- why there is no generic "complete stage" write here --------------------
  //
  // There used to be one: `_completeStage(record, key)` posted
  // `{"complete_stage": key}` for whatever checkpoint was on screen. For stages
  // 3, 4 and 5 that endpoint writes a legacy timestamp column
  // (`location_evidence_at`, `explanation_reviewed_at`, `report_generated_at`),
  // and `assessment_progress.evaluate()` does not read those columns for those
  // stages — stage 3 completes on the `sitewise-stage3-completion` verdict,
  // stage 4 on approved questions per verified objective, stage 5 on an adopted
  // questionnaire-preview contract. The request returned 200, the record was
  // replaced, and `progress_percent` came back byte-identical: a bar that could
  // not move while the page said the stage was recorded.
  //
  // Stage 2 still writes its own completion, because there the timestamp *is*
  // the evidence the contract accepts (see `_saveRequirements` and the
  // questionnaire's save). Stages 3–5 have no button here on purpose: their
  // evidence is produced by the governed panels (BDJ disposition, question
  // approval, preview contract), and where that is not adopted the stage is
  // reported BLOCKED with the server's own reason rather than offered as a
  // click that cannot work.

  /// Validates locally (the same rules the server enforces, so the message
  /// arrives before a round trip), then asks the backend to confirm stage 2.
  ///
  /// The requirements themselves are no longer written from the web workspace:
  /// stage 2 is the M2 questionnaire preview and nothing here persists
  /// answers. Completion is decided by the backend — the PATCH refuses with
  /// 409 when the stage's own precondition is not met, so the client cannot
  /// fake progress.
  Future<void> _saveRequirements(AssessmentRecord record) async {
    if (_busy) return;
    final draft = _draft;
    if (draft == null) return;

    final errors = draft.validate();
    if (errors.isNotEmpty) {
      setState(() {
        _draftErrors = errors;
        _writeError = null;
        _notice = null;
      });
      return;
    }

    setState(() {
      _busy = true;
      _draftErrors = const {};
      _writeError = null;
      _notice = null;
    });
    final result = await _api.completeStage(
      record.assessmentId,
      'business_requirements',
    );
    if (!mounted) return;
    if (!result.ok) {
      // Values preserved: the entrepreneur re-reads the server's objection
      // against what they actually typed, not an emptied form.
      setState(() {
        _busy = false;
        _writeError = result.failure;
      });
      return;
    }
    final updated = result.value!;
    _applyToSharedPreferences(updated);
    setState(() {
      _busy = false;
      _record = updated;
      _adoptLoad(_Started(updated));
      _notice =
          'Stage 2 — ${stageLabels['business_requirements']} is recorded as '
          'complete. '
          '${updated.completedStages} of ${updated.totalStages} stages done.';
    });
    // The count and the bar come from `updated`; the stepper's enterability
    // comes from workflow readiness. Refreshing one and not the other is what
    // left the tracker disagreeing with the number printed above it.
    await _refreshAfterStageWrite(updated.assessmentId);
  }

  /// Re-reads workflow readiness after a stage-changing write.
  ///
  /// Two surfaces describe the same assessment and they are fed by different
  /// requests: the record carries `completed_stages` / `progress_percent`, and
  /// `/workflow-readiness` carries which checkpoints are enterable. A write
  /// invalidates both, so both are re-read — the record is replaced by the
  /// caller, and this covers the readiness half.
  ///
  /// The retry (`afterWrite`) is the existing bounded one: a readiness read that
  /// lands before the write is visible must not report "confirm first" for a
  /// declaration that is already confirmed.
  Future<void> _refreshAfterStageWrite(String assessmentId) async {
    if (!mounted) return;
    // No `_invalidateWorkflowReadiness()` here any more. It cleared the M2 link
    // verdict, the restored-V3 flag and the declaration hold as well as the
    // readiness payload — none of which a stage write changes — so every save
    // rebuilt state that had just been verified. The refresh below replaces the
    // readiness payload on its own.
    await _refreshWorkflowReadiness(assessmentId, afterWrite: true);
  }

  /// Re-reads everything the workspace derives from the assessment.
  ///
  /// Reached from the change bus rather than from a per-panel callback, so a
  /// write made anywhere — an objective approved in the embedded BDJ panel, a
  /// question decided in Stage 4, a questionnaire published in Stage 5, or an AI
  /// execution that finished while the reader watched — moves the count, the
  /// stepper, the blocker sentence and the readiness rail in one update.
  ///
  /// Reads only. It publishes nothing, so it cannot re-trigger itself.
  ///
  /// It deliberately does **not** clear the declaration editing hold: a change
  /// arriving from elsewhere while the owner is typing must not unlock a form
  /// whose draft has not been saved. [_refreshWorkflowReadiness] already returns
  /// early while that hold is set, so the refresh simply waits for the save that
  /// the panel itself will publish.
  @override
  Future<void> onAssessmentChanged() => onAssessmentChangedFor('');

  /// Refreshes only what the write's own reason can have moved.
  ///
  /// This page derives from two resources: the assessment record (stage
  /// counters, requirements, progress) and the readiness payload (which
  /// checkpoints are enterable). It used to re-read both for every write, so
  /// ticking one question cost two requests and a full record replacement.
  /// [scopesFor] now decides: a question tick cannot complete a stage, so it
  /// refreshes readiness only; a pool confirmation or a declaration save can,
  /// so the record is re-read too. An unrecognised reason keeps the old
  /// refresh-everything behaviour.
  @override
  Future<void> onAssessmentChangedFor(String reason) async {
    if (!mounted) return;
    // The standalone report route is not the workspace flow: its record is
    // resolved by id and has no property to reload through.
    if (component.reportAssessmentId.isNotEmpty) {
      _openReportById();
      return;
    }
    final propertyId = _record?.propertyId ?? component.propertyId;
    if (propertyId.isEmpty) return;
    final scopes = scopesFor(reason);
    var record = _record;
    if (scopes.contains(ChangeScope.record)) {
      record = await _reloadRecord(propertyId) ?? _record;
      if (!mounted) return;
      if (record != null) _applyToSharedPreferences(record);
    }
    if (!mounted || !scopes.contains(ChangeScope.readiness)) return;
    final assessmentId = record?.assessmentId;
    if (assessmentId == null || assessmentId.isEmpty) return;
    // No `afterWrite` retry: the panel publishes only after the server has
    // answered, so there is no read-before-write race to absorb — and a retry
    // loop here would multiply requests for every write in a burst.
    await _refreshWorkflowReadiness(assessmentId);
  }

  /// Subscribes to the assessment the resolved record belongs to.
  ///
  /// The page does not know the assessment id until the first read answers, so
  /// the subscription follows the future rather than being attached up front.
  void _trackAssessmentOf(Future<_Load> future) {
    final key = _activePropertyId;
    future.then((load) {
      if (!mounted || key != _activePropertyId) return;
      // Adopt the resolved read so every later render comes from a snapshot
      // rather than from a future. Without this the page would re-enter the
      // FutureBuilder's `waiting` branch on the next refresh and flash the
      // skeleton over content that is still valid.
      setState(() => _adoptLoad(load));
      if (load is _Started) attachChangeSyncTo(load.record.assessmentId);
    });
  }

  /// Records the resolved load as the page's display snapshot.
  ///
  /// Never re-runs a read: the caller already holds the payload it is adopting.
  void _adoptLoad(_Load load) {
    _load = load;
    _loadKey = _activePropertyId;
    if (load is _Started) _record = load.record;
  }

  /// Re-reads the persisted record and adopts it as the page's own state.
  ///
  /// One read runs at a time, coalesced by [_stageReloadInFlight] /
  /// [_stageReloadQueued]: a burst of writes produces at most one trailing read,
  /// and an older response can never overwrite a newer one. Returns the record
  /// that was adopted, or null when nothing could be read (or the read was
  /// queued behind one in flight).
  ///
  /// Every writer funnels through here now — a governed Stage 3/4 panel save, an
  /// M2 declaration confirmation, a Stage 5 publication — because they all
  /// announce themselves on the assessment change bus and [onAssessmentChanged]
  /// is the single reader.
  Future<AssessmentRecord?> _reloadRecord(String propertyId) async {
    if (_stageReloadInFlight) {
      _stageReloadQueued = true;
      return null;
    }
    AssessmentRecord? adopted;
    _stageReloadInFlight = true;
    try {
      do {
        _stageReloadQueued = false;
        final result = await _api.byProperty(propertyId);
        // The response belongs to the property named at the top of this read.
        // If the owner switched assessment while it was in flight, adopting it
        // would put one assessment's record under another's heading — so the
        // late response is dropped and the switch's own read is left to win.
        if (!mounted || propertyId != _activePropertyId) return adopted;
        final updated = result.value;
        if (result.ok && updated != null) {
          adopted = updated;
          setState(() {
            _record = updated;
            _adoptLoad(_Started(updated));
          });
        }
      } while (_stageReloadQueued &&
          mounted &&
          propertyId == _activePropertyId);
    } finally {
      _stageReloadInFlight = false;
    }
    return adopted;
  }

  /// Points the shared [BusinessPreferences] at the values just persisted, so
  /// the recommendation engine reads the same numbers the assessment stores.
  /// The mapping is [businessPreferencesFrom] — the same one the preferences
  /// page uses — so the two surfaces cannot drift into separate vocabularies.
  void _applyToSharedPreferences(AssessmentRecord record) {
    final value = businessPreferencesFrom(record.requirements);
    if (value == null) return;
    context
        .read(entrepreneurNotifierProvider.notifier)
        .updatePreferences(value);
    AppLocator.persistPreferences(value);
  }

  void _toggleStage(String key) => setState(() {
    _openStage = _openStage == key ? null : key;
    _notice = null;
    _writeError = null;
    if (_openStage == 'business_requirements') _seedDraft();
  });

  /// The three checkpoints whose *access* the server gates. Entering one
  /// re-reads the verdict rather than trusting the page-load snapshot.
  static const _gatedCheckpoints = {
    'location_evidence',
    'ai_explanation',
    'assessment_report',
  };

  /// Opens one independent checkpoint view. The journey stepper navigates
  /// between the five checkpoints; the workspace renders exactly one at a time.
  void _openCheckpoint(String key) {
    setState(() {
      // Written before the rebuild so a refresh during the transition still
      // restores this checkpoint. Only the `stage` parameter is replaced.
      replaceStageInUrl(key, propertyId: _activePropertyId);
      _checkpoint = key;
      _notice = null;
      _writeError = null;
      if (_inlineStages.contains(key)) {
        _openStage = key;
        if (key == 'business_requirements') _seedDraft();
      } else {
        _openStage = null;
      }
    });
    // The gated panel reads `workflowReadiness` for its rail and completion
    // claims. That payload is otherwise fetched once at page load, so a stage
    // that became enterable (or completed) after the page opened rendered its
    // stale verdict — the reader's only way through was a browser reload. The
    // stepper's own guard already refreshes on a *refused* click; this covers
    // the accepted one. A read never grants anything: it only reports.
    final assessmentId = _record?.assessmentId;
    if (assessmentId != null && _gatedCheckpoints.contains(key)) {
      Future.microtask(() => _refreshWorkflowReadiness(assessmentId));
    }
  }

  /// Builds the form from the persisted requirements, or from the shared
  /// preferences when the assessment has none yet — so the first save starts
  /// from the criteria the ranking already uses.
  void _seedDraft() {
    if (_draft != null) return;
    final stored = _record?.requirements;
    if (stored != null) {
      _draft = _RequirementsDraft(
        businessType: stored['business_type'] as String? ?? '',
        propertyType: stored['property_type'] as String? ?? '',
        targetMarket: _firstText(stored['requirements']),
        seatingModel: stored['seating_model'] as String? ?? '',
        minBudget: _text(stored['min_budget_rm']),
        maxBudget: _text(stored['max_budget_rm']),
        minSize: _text(stored['min_size_sqft']),
        maxSize: _text(stored['max_size_sqft']),
        preferredAreas: _textList(stored['preferred_areas']),
      );
      return;
    }
    final prefs = AppLocator.preferences;
    // The recommendation the entrepreneur arrived from carries their own
    // business type; prefer it over the shared preference, but never over an
    // already-saved assessment requirement (handled above).
    final carried = component.businessType.trim();
    _draft = _RequirementsDraft(
      businessType: carried.isNotEmpty ? carried : prefs.businessType,
      propertyType: prefs.propertyType,
      targetMarket: prefs.requirements.isEmpty ? '' : prefs.requirements.first,
      seatingModel: prefs.seatingModel,
      minBudget: _text(prefs.minBudgetRm),
      maxBudget: _text(prefs.maxBudgetRm),
      minSize: _text(prefs.minSizeSqft),
      maxSize: prefs.maxSizeSqft.isFinite ? _text(prefs.maxSizeSqft) : '',
      preferredAreas: prefs.preferredAreas,
    );
  }

  static String _text(Object? value) =>
      value is num ? value.toStringAsFixed(0) : '';

  static List<String> _textList(Object? value) => [
    if (value is List)
      for (final item in value) '$item',
  ];

  static String _firstText(Object? value) {
    final items = _textList(value);
    return items.isEmpty ? '' : items.first;
  }

  // ----------------------------------------------------------------- listing

  /// The account's assessments, from the authenticated history endpoint. The
  /// same read the report directory and assessment history use.
  Future<ApiResult<AssessmentHistory>> _loadListing() =>
      _api.history(limit: 50);

  void _reloadListing() => setState(() {
    _historyFuture = _loadListing();
    _notice = null;
    _writeError = null;
  });

  // ------------------------------------------------------------ create dialog

  /// Opens the dialog and lazy-loads the saved list once.
  void _openCreate() => setState(() {
    _createOpen = true;
    _dialogSearch = '';
    _selectedRefs.clear();
    _dialogError = null;
    _selectableFuture ??= AppLocator.assessmentSelectableProperties.call();
  });

  void _closeCreate() => setState(() {
    if (_creating) return;
    _createOpen = false;
    _dialogError = null;
  });

  /// Toggles one saved property in the dialog's shortlist.
  ///
  /// Selects exactly one property.
  ///
  /// Choosing a different card REPLACES the current choice rather than adding
  /// to it, so the dialog can never build a shortlist that turns into several
  /// independent assessments from a single click. Choosing the selected card
  /// again clears the selection.
  void _toggleDialogSelection(String propertyRef) => setState(() {
    if (_selectedRefs.contains(propertyRef)) {
      _selectedRefs.remove(propertyRef);
    } else {
      _selectedRefs
        ..clear()
        ..add(propertyRef);
    }
    _dialogError = null;
  });

  /// Creates — or resumes — the assessment for the one selected property, then
  /// opens it at Step 2.
  ///
  /// Step 1 ("Select property") is satisfied by the dialog itself: the record
  /// is bound to that `property_id` the moment the POST succeeds, and the
  /// backend has already created its stage row. Landing the entrepreneur back
  /// on Step 1 to re-pick the property they just picked would be a step that
  /// can only be answered one way, so the dialog hands over at
  /// `business_requirements` instead.
  ///
  /// A refusal keeps the dialog open with the reason verbatim; nothing is
  /// opened on a failed create.
  Future<void> _createSelected() async {
    if (_creating || _selectedRefs.isEmpty) return;
    setState(() {
      _creating = true;
      _dialogError = null;
    });

    final ref = _selectedRefs.first;
    final started = await _api.start(ref);
    if (!mounted) return;
    if (!started.ok) {
      setState(() {
        _creating = false;
        _dialogError = 'Property $ref — ${started.failure!.message}';
      });
      return;
    }

    final created = started.value!.created;
    setState(() {
      _creating = false;
      _createOpen = false;
      _selectedRefs.clear();
      _historyFuture = _loadListing();
      // No `_notice` here: the workspace replaces this view immediately, so a
      // banner about the listing would be a message about a page the
      // entrepreneur is no longer looking at.
      _notice = null;
    });
    _openAssessment(ref, stage: 'business_requirements');
    if (!created) {
      setState(() {
        _notice =
            'You already had an assessment for this property — it was '
            'reopened at Step 2. Nothing was duplicated.';
      });
    }
  }

  // ------------------------------------------------------------ delete dialog

  /// Opens the confirmation dialog for one record.
  void _openDelete(AssessmentRecord record) => setState(() {
    if (_deleting) return;
    _deleteTarget = record;
    _deleteError = null;
  });

  void _closeDelete() => setState(() {
    if (_deleting) return;
    _deleteTarget = null;
    _deleteError = null;
  });

  /// Deletes the confirmed record. The backend enforces ownership (404
  /// unknown, 403 foreign), so the dialog only ever succeeds for a record the
  /// listing itself served. A refusal keeps the dialog open with the reason.
  Future<void> _deleteConfirmed() async {
    final target = _deleteTarget;
    if (target == null || _deleting) return;
    setState(() {
      _deleting = true;
      _deleteError = null;
    });
    final result = await _api.deleteAssessment(target.assessmentId);
    if (!mounted) return;
    setState(() {
      _deleting = false;
      if (!result.ok) {
        _deleteError =
            '${result.failure!.message} Reload to check the current state before retrying.';
        return;
      }
      _deleteTarget = null;
      _historyFuture = _loadListing();
      // The selected card and any open report belonged to the deleted record.
      if (_selectedAssessmentId == target.assessmentId) {
        _selectedAssessmentId = null;
      }
      if (_reportRecord?.assessmentId == target.assessmentId) {
        _reportRecord = null;
      }
      _notice =
          'The assessment for '
          '${target.property?.title ?? 'Property ${target.propertyId}'} '
          'was deleted.';
    });
  }

  // ------------------------------------------------------------------ render

  @override
  Component build(BuildContext context) {
    // The tab now lives inside the same persistent [AppLayout] chrome as the
    // Report tab (user request). That chrome is what makes the pill nav — and
    // therefore in-app tab switching without a document reload — available
    // here; before this, `/entrepreneur/assessments` was the one entrepreneur
    // tab with no navigation at all, so leaving it meant a full page load.
    return AppLayout(
      role: AppRole.entrepreneur,
      currentRoute: '/entrepreneur/assessments',
      title: 'Assessments',
      // The tab supplies its own breadcrumb, eyebrow, heading and CTAs, so the
      // shell must not print a second copy above it — the same contract the
      // report selector uses.
      showPageHead: false,
      showBreadcrumbs: false,
      child: _body(),
    );
  }

  /// The tab's content, split out of [build] so the whole page can be wrapped
  /// in [AppLayout] without re-indenting every branch.
  Component _body() {
    // The report is a destination reached from "View report" — it takes over
    // the tab's content in place and leaves the checkpoint/listing state
    // untouched underneath, so Back returns to exactly the previous view.
    final openReport = _reportRecord;
    if (openReport != null) {
      return _reportDocument(
        openReport,
        standalone: component.reportAssessmentId.isNotEmpty,
      );
    }
    // The standalone report route has no property to fall back to. Until its
    // record resolves it must not render the listing: falling through would
    // look like the route quietly changed destination.
    if (component.reportAssessmentId.isNotEmpty) {
      return _standaloneReportShell();
    }
    if (_activePropertyId.isEmpty) {
      return _listing();
    }

    // Once a read has resolved, the page renders from the snapshot. The
    // FutureBuilder below is only the *initial* read: keeping it in the tree
    // meant every refresh replaced the future, which re-entered its `waiting`
    // branch for one frame and swapped the workspace for the page skeleton.
    final snapshot = _load;
    if (snapshot != null && _loadKey == _activePropertyId) {
      return switch (snapshot) {
        _Started(:final record) => _workspace(record),
        _NotStarted(:final propertyId, :final property, :final failure) =>
          _notStarted(propertyId, property, failure),
        _Failed(:final failure) => _failure(failure),
      };
    }

    final detail = FutureBuilder<_Load>(
      future: _future,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return _shell(
            showHead: !_openedInPlace,
            title: 'Location assessment',
            subtitle: 'Loading the assessment for this property…',
            child: const div(classes: 'asw-grid', [
              div(classes: 'stack stack--md', [
                Skeleton(variant: 'block'),
                Skeleton(variant: 'row', count: 5),
              ]),
              div(classes: 'stack stack--md', [
                Skeleton(variant: 'block'),
                Skeleton(variant: 'block'),
              ]),
            ]),
          );
        }

        final load = snapshot.data;
        if (load == null) {
          return _shell(
            showHead: !_openedInPlace,
            title: 'Location assessment',
            child: EmptyState(
              title: 'The assessment could not be loaded',
              body:
                  'The workspace received no response for this property. Try '
                  'again — nothing has been changed.',
              action: ActionButton(
                'Try again',
                onClick: () => _reload(_activePropertyId),
              ),
            ),
          );
        }

        return switch (load) {
          _Started(:final record) => _workspace(record),
          _NotStarted(:final propertyId, :final property, :final failure) =>
            _notStarted(propertyId, property, failure),
          _Failed(:final failure) => _failure(failure),
        };
      },
    );

    // A row click, or "Continue assessment" in the entry page's detail panel,
    // swaps this tab's content for the workspace. No route change and no page
    // reload: the entry page is one Back away, and its own reads are re-issued
    // when it returns, so the list never shows a stale record.
    return detail;
  }

  /// Page-level shell for the tab's own breadcrumb + head.
  ///
  /// The design starts with the breadcrumb — "Home › Assessments › Customer
  /// questionnaire" — then the page head, then the existing workspace layout
  /// (journey stepper, progress, stage cards, aside).
  ///
  /// This is the *inner* shell only. The pill nav, the signed-in chrome and
  /// the dev-bypass banner come from [AppLayout] in [build]; `.asw-page` no
  /// longer carries its own width band because `.app-content__inner` already
  /// supplies one (see the scoped rule in styles.css).
  Component _shell({
    required String title,
    String? subtitle,
    List<Component> actions = const [],
    required Component child,
    String eyebrow = 'Assessment workspace',
    String? leaf,

    /// False only for the inner detail shells rendered under the listing —
    /// the outer combined shell keeps its single breadcrumb and page head.
    bool showHead = true,
  }) => div(classes: showHead ? 'asw-page' : 'asw-page asw-page--embedded', [
    if (showHead) ...[
      _crumbs(leaf: leaf),
      PageHead(
        title: title,
        // The entry page passes an empty eyebrow: its breadcrumb already
        // says "Entrepreneur workspace", and the supplied design does not
        // repeat it as a caption above the title.
        eyebrow: eyebrow.isEmpty ? null : eyebrow,
        description: subtitle,
        actions: actions,
      ),
    ],
    // The dev-bypass banner is not repeated here: [AppLayout] renders it
    // once for the whole page, and two copies stacked above the same heading
    // read as a bug.
    // Embedded detail has no page head, so name the selected record here —
    // otherwise two assessments' workspace panels look identical. The
    // actions carry the way back, since there is no page head to hold them.
    if (!showHead)
      div(classes: 'asw-inline-detail__head', [
        div(classes: 'asw-inline-detail__copy', [
          h2([Component.text(title)]),
          if (subtitle != null && subtitle.isNotEmpty)
            p(classes: 'asw-muted', [Component.text(subtitle)]),
        ]),
        if (actions.isNotEmpty)
          div(classes: 'asw-inline-detail__actions', actions),
      ]),
    child,
  ]);

  // --------------------------------------------------------------- listing UI

  /// The Assessments entry page — the tab's default view.
  ///
  /// Two columns, as the supplied design: the account's records as selectable
  /// cards on the left, the selected record's own details on the right.
  /// Selection is local state, so inspecting an assessment never navigates;
  /// opening its workspace or its report swaps this page's content in place.
  /// Creating an assessment happens through the dialog, never by opening this
  /// page.
  Component _listing() {
    return _shell(
      title: 'My assessments',
      eyebrow: '',
      subtitle:
          'Manage your location assessments and view reports at any stage.',
      actions: [
        // The supplied design carries exactly one action here: create. The
        // history shortcut that used to sit beside it is dropped because
        // "History" is its own sidebar destination, so the header no longer
        // offers two routes to the same place.
        ActionButton(
          _creating ? 'Starting…' : 'Create assessment',
          icon: 'add',
          onClick: _creating ? null : _openCreate,
        ),
      ],
      child: _listingBody(),
    );
  }

  /// The listing's body without the page shell, so it can stay mounted above
  /// an in-place workspace detail.
  Component _listingBody() {
    final history = _historyFuture ??= _loadListing();
    return div(classes: 'stack stack--sections', [
      FutureBuilder<ApiResult<AssessmentHistory>>(
        future: history,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            return section(classes: 'panel', [
              div(classes: 'panel__head', [
                span(classes: 'panel__title', [
                  Component.text('My assessments'),
                ]),
              ]),
              div(classes: 'panel__body', [
                const Skeleton(variant: 'row', count: 4),
              ]),
            ]);
          }
          final result = snapshot.data;
          if (result == null || !result.ok) {
            final failure = result?.failure;
            if (failure?.kind == AssessmentFailureKind.unauthorized) {
              return const EmptyState(
                title: 'You are not signed in to this workspace',
                body:
                    'Assessments belong to your account, so the service '
                    'will only return them to a signed-in entrepreneur.',
                action: ActionLink(
                  'Go to sign in',
                  href: '/login',
                  variant: 'primary',
                ),
              );
            }
            return EmptyState(
              title: 'Your assessments did not load',
              body:
                  failure?.message ??
                  'The listing received no response. Nothing has been '
                      'changed.',
              action: ActionButton('Try again', onClick: _reloadListing),
            );
          }
          return _listingPanel(result.value!);
        },
      ),

      if (_notice != null) _successNotice(_notice!),
      if (_writeError != null) _errorNotice(_writeError!),

      if (_createOpen) _createDialog(),
      if (_deleteTarget != null) _deleteDialog(),
    ]);
  }

  /// The list panel: header row, filter tabs, search, then the table — or the
  /// empty / no-results states.
  Component _listingPanel(AssessmentHistory history) {
    final records = history.items;
    final total = records.length;

    final query = _listSearch.trim().toLowerCase();
    final visible = _sortedRecords([
      for (final record in records)
        if ((_listFilter == 'all' ||
                (_listFilter == 'completed'
                    ? record.isCompleted
                    : !record.isCompleted)) &&
            (query.isEmpty || _listingHaystack(record).contains(query)))
          record,
    ]);

    // Selection survives filtering while its record is still visible;
    // otherwise the first visible record is shown, so the right column is
    // never empty while the left column has cards.
    AssessmentRecord? selected;
    for (final record in visible) {
      if (record.assessmentId == _selectedAssessmentId) selected = record;
    }
    selected ??= visible.isEmpty ? null : visible.first;

    return div(classes: 'asw-entry', [
      section(classes: 'panel panel--flush asw-entry__list', [
        div(classes: 'panel__head', [
          div(classes: 'asw-list-head', [
            span(classes: 'panel__title', [
              Component.text('Assessments ($total)'),
            ]),
          ]),
          span(
            classes: 'asw-list-count',
            attributes: const {'aria-live': 'polite'},
            [
              Component.text(
                '${visible.length} result${visible.length == 1 ? '' : 's'}',
              ),
            ],
          ),
        ]),
        div(classes: 'asw-entry__controls', [
          div(classes: 'asw-entry__search', [
            SearchInput(
              placeholder: 'Search by property or ID',
              ariaLabel: 'Search assessments',
              onInput: (value) => setState(() => _listSearch = value),
            ),
          ]),
          select(
            [
              option([Component.text('All statuses')], value: 'all'),
              option([Component.text('In progress')], value: 'in-progress'),
              option([Component.text('Completed')], value: 'completed'),
            ],
            value: _listFilter,
            classes: 'asw-entry__select',
            attributes: const {'aria-label': 'Filter assessments by status'},
            onChange: (values) => setState(
              () => _listFilter = values.isEmpty ? 'all' : values.first,
            ),
          ),
          select(
            [
              option([Component.text('Most recent')], value: 'recent'),
              option([Component.text('Oldest first')], value: 'oldest'),
              option([Component.text('Name A–Z')], value: 'title'),
              option([Component.text('Most progress')], value: 'progress'),
            ],
            value: _listSort,
            classes: 'asw-entry__select',
            attributes: const {'aria-label': 'Sort assessments'},
            onChange: (values) => setState(
              () => _listSort = values.isEmpty ? 'recent' : values.first,
            ),
          ),
        ]),
        if (visible.isNotEmpty)
          div(classes: 'asw-entry__cards', [
            for (final record in visible)
              _assessmentCard(
                record,
                selected: selected?.assessmentId == record.assessmentId,
              ),
          ])
        else if (total == 0)
          div(classes: 'panel__body', [
            EmptyState(
              title: 'No assessments yet',
              body:
                  'Your location assessments will appear here once you start '
                  'one. Choose a property you want to evaluate.',
              action: ActionButton(
                'Create your first assessment',
                onClick: _openCreate,
              ),
            ),
          ])
        else
          div(classes: 'panel__body', [
            p(classes: 'body', [
              Component.text(
                'No assessments match your search or selected status.',
              ),
            ]),
          ]),
      ]),
      if (selected != null)
        _detailPanel(selected)
      else
        section(classes: 'panel panel--flush asw-entry__detail', [
          div(classes: 'panel__head', [
            span(classes: 'panel__title', [
              Component.text('Assessment details'),
            ]),
          ]),
          div(classes: 'panel__body', [
            EmptyState(
              title: 'Nothing selected',
              body:
                  'Select an assessment on the left to see its details, '
                  'continue it, or open its report.',
            ),
          ]),
        ]),
    ]);
  }

  /// The search haystack for one record: the identifiers and place names a
  /// person would actually type.
  static String _listingHaystack(AssessmentRecord record) => [
    record.propertyId,
    record.assessmentId,
    record.property?.title ?? '',
    record.property?.city ?? '',
    record.property?.state ?? '',
  ].join(' ').toLowerCase();

  /// Applies the chosen sort. `recent`/`oldest` read the record's own
  /// `updated_at`; a record with no timestamp sorts last rather than being
  /// treated as "now", so the order never claims knowledge the server omitted.
  List<AssessmentRecord> _sortedRecords(List<AssessmentRecord> records) {
    final sorted = [...records];
    int byUpdated(AssessmentRecord a, AssessmentRecord b) {
      final left = DateTime.tryParse(a.updatedAt ?? '');
      final right = DateTime.tryParse(b.updatedAt ?? '');
      if (left == null && right == null) return 0;
      if (left == null) return 1;
      if (right == null) return -1;
      return left.compareTo(right);
    }

    switch (_listSort) {
      case 'oldest':
        sorted.sort(byUpdated);
      case 'title':
        sorted.sort(
          (first, second) => (first.property?.title ?? first.propertyId)
              .toLowerCase()
              .compareTo(
                (second.property?.title ?? second.propertyId).toLowerCase(),
              ),
        );
      case 'progress':
        sorted.sort(
          (first, second) =>
              second.progressPercent.compareTo(first.progressPercent),
        );
      default:
        sorted.sort((first, second) => byUpdated(second, first));
    }
    return sorted;
  }

  /// One assessment card in the entry page's left column.
  ///
  /// The whole card selects the record (no navigation); "View report" and
  /// "Remove" are real buttons inside it, so their clicks also select the card
  /// — which is the same record, so the two never disagree.
  Component _assessmentCard(AssessmentRecord record, {required bool selected}) {
    final property = record.property;
    final title = property?.title ?? 'Property ${record.propertyId}';
    return div(
      classes: 'asw-ecard${selected ? ' is-selected' : ''}',
      attributes: {
        'role': 'button',
        'tabindex': '0',
        'aria-pressed': selected.toString(),
        'aria-label': 'Assessment for $title',
      },
      events: events(
        onClick: () =>
            setState(() => _selectedAssessmentId = record.assessmentId),
      ),
      [
        div(classes: 'asw-ecard__top', [
          span(classes: 'asw-ecard__title', [Component.text(title)]),
          StatusBadge(
            record.isCompleted ? 'Completed' : 'In progress',
            tone: record.isCompleted ? 'success' : 'warning',
          ),
        ]),
        span(classes: 'asw-ecard__id', [Component.text(record.assessmentId)]),
        div(classes: 'asw-ecard__progress', [
          // The card bar carries the server's authoritative percentage. It is
          // the same `progress_percent` the dashboard renders, so a rule change
          // cannot leave this card showing a locally recomputed value.
          div(
            [
              span(
                classes: 'asw-ecard__fill',
                styles: Styles(
                  width: Unit.percent(
                    record.progressPercent.clamp(0, 100).toDouble(),
                  ),
                ),
                [],
              ),
            ],
            classes:
                'asw-ecard__track'
                '${record.allStagesComplete ? ' asw-ecard__track--complete' : ''}',
            attributes: {
              'role': 'progressbar',
              'aria-valuenow': '${record.progressPercent.clamp(0, 100)}',
              'aria-valuemin': '0',
              'aria-valuemax': '100',
              'aria-valuetext':
                  '${record.completedStages} of ${record.totalStages} stages '
                  'complete, ${record.stagesRemaining} remaining',
              'aria-label': 'Assessment stage progress',
            },
          ),
          span(classes: 'asw-ecard__stages', [
            Component.text(
              '${record.completedStages}/${record.totalStages} stages · '
              '${record.stagesRemaining} remaining',
            ),
          ]),
          button(
            classes: 'asw-ecard__link',
            attributes: {
              'type': 'button',
              'aria-label': 'View the report for $title',
            },
            events: events(onClick: () => _openReport(record)),
            [Icon('visibility', size: 'sm'), Component.text('View report')],
          ),
        ]),
        div(classes: 'asw-ecard__foot', [
          span(classes: 'asw-ecard__updated', [
            Component.text('Updated ${_dateLabel(record.updatedAt)}'),
          ]),
          button(
            classes: 'asw-ecard__remove',
            attributes: {
              'type': 'button',
              'aria-label': 'Remove the assessment for $title',
              'title': 'Remove this assessment',
            },
            events: events(onClick: () => _openDelete(record)),
            [Icon('delete', size: 'sm'), Component.text('Remove')],
          ),
        ]),
      ],
    );
  }

  /// The entry page's right column: the selected record's own details.
  ///
  /// Every figure is read from the record. The participation counts are
  /// nullable — an unset count renders "—", never 0, because a zero would claim
  /// "nobody responded" when the server may simply not know.
  Component _detailPanel(AssessmentRecord record) {
    final property = record.property;
    final currentStage = record.stages
        .where((stage) => stage.number == record.currentStage)
        .firstOrNull;
    final title = property?.title ?? 'Property ${record.propertyId}';

    return section(classes: 'panel panel--flush asw-entry__detail', [
      div(classes: 'panel__head', [
        span(classes: 'panel__title', [Component.text('Assessment details')]),
        div(classes: 'asw-entry__detailactions', [
          ActionButton(
            'Continue assessment',
            variant: 'secondary',
            icon: 'arrow_forward',
            onClick: () => _openAssessment(
              record.propertyId,
              stage: record.currentStageKey,
            ),
          ),
          ActionButton(
            'View report',
            icon: 'visibility',
            onClick: () => _openReport(record),
          ),
        ]),
      ]),
      div(classes: 'asw-entry__detailbody', [
        div(classes: 'asw-ehero', [
          span(classes: 'asw-ehero__icon', [Icon('home_work', size: 'sm')]),
          div(classes: 'asw-ehero__copy', [
            strong([Component.text(title)]),
            span(classes: 'asw-ehero__sub', [
              Component.text(
                'Location assessment'
                '${property == null ? '' : ' · ${property.propertyType}'}',
              ),
            ]),
          ]),
          StatusBadge(
            record.isCompleted ? 'Completed' : 'In progress',
            tone: record.isCompleted ? 'success' : 'warning',
          ),
        ]),
        div(classes: 'asw-emeta', [
          _metaCell('Assessment ID', record.assessmentId),
          _metaCell('Created by', 'Your account'),
          _metaCell('Created on', _dateLabel(record.createdAt)),
          _metaCell('Last updated', _dateLabel(record.updatedAt)),
        ]),
        div(classes: 'asw-eprogress', [
          div(classes: 'asw-eprogress__head', [
            // Not "Progress & inputs" any more: the input tiles are gone and the
            // one remaining figure below is read-only, so the heading would be
            // promising an edit that no longer exists.
            strong([Component.text('Progress')]),
            span(classes: 'asw-eprogress__count', [
              Component.text(
                '${record.completedStages} of ${record.totalStages} stages '
                'completed · ${record.stagesRemaining} remaining',
              ),
            ]),
          ]),
          div(classes: 'asw-eprogress__bar', [
            div(
              classes:
                  'asw-eprogress__track'
                  '${record.allStagesComplete ? ' asw-eprogress__track--complete' : ''}',
              [
                span(
                  classes: 'asw-eprogress__fill',
                  styles: Styles(
                    width: Unit.percent(
                      record.progressPercent.clamp(0, 100).toDouble(),
                    ),
                  ),
                  [],
                ),
              ],
            ),
            strong([
              Component.text('${record.progressPercent.clamp(0, 100)}%'),
            ]),
          ]),
          p(classes: 'asw-eprogress__stage', [
            Component.text(
              'Current stage: '
              '${currentStage == null ? record.nextAction.label : stageDisplayLabel(currentStage.key, currentStage.title)}',
            ),
          ]),
          // The four-tile "Progress & inputs" strip is gone. Three of its tiles
          // were either repeated further down this panel (selected rentals) or
          // permanently empty on a fresh assessment (survey responses, external
          // sources), and the one figure that mattered — the business profile —
          // now sits in the respondents row below.
          //
          // That row is read-only. It reports the count the server holds; it no
          // longer asks the owner to declare a target, because the target was
          // stored only in this browser and gated the report on a number no
          // other device — and no server — could see.
          _respondentRow(record),
        ]),
        div(classes: 'asw-ecallout', [
          span(classes: 'asw-ecallout__icon', [
            Icon('description', size: 'sm'),
          ]),
          div(classes: 'asw-ecallout__copy', [
            strong([Component.text('Draft report available to view')]),
            span([
              Component.text(
                'Open the assembled report at any point. Sections without '
                'stored or verified evidence are marked as not available.',
              ),
            ]),
          ]),
        ]),
        div(classes: 'asw-erents', [
          div(classes: 'asw-erents__head', [
            strong([
              Component.text(
                'Selected rentals (${record.property == null ? 0 : 1})',
              ),
            ]),
            span([
              Component.text(
                record.property == null
                    ? 'Listing no longer in the catalogue'
                    : 'Linked to this assessment',
              ),
            ]),
          ]),
          if (property == null)
            div(classes: 'asw-erents__row asw-erents__row--empty', [
              Icon('info', size: 'sm'),
              span([
                Component.text(
                  'The listing for property ${record.propertyId} is no longer '
                  'published, so its details cannot be shown. The assessment '
                  'record itself is unchanged.',
                ),
              ]),
            ])
          else
            div(classes: 'asw-erents__row', [
              span(classes: 'asw-erents__icon', [
                Icon('apartment', size: 'sm'),
              ]),
              div(classes: 'asw-erents__copy', [
                strong([Component.text(property.title)]),
                span([Component.text(property.propertyType)]),
              ]),
            ]),
        ]),
        div(classes: 'asw-entry__danger', [
          span([
            Component.text(
              'Removing an assessment deletes its saved preferences and stage '
              'history permanently.',
            ),
          ]),
          ActionButton(
            'Permanently discard unfinished assessment',
            variant: 'danger-outline',
            icon: 'delete',
            onClick: () => _openDelete(record),
          ),
        ]),
      ]),
    ]);
  }

  /// One cell of the detail panel's four-cell meta grid.
  Component _metaCell(String label, String value) =>
      div(classes: 'asw-emeta__cell', [
        span(classes: 'asw-emeta__label', [Component.text(label)]),
        strong(classes: 'asw-emeta__value', [Component.text(value)]),
      ]);

  /// The respondents this assessment has registered, as the server reports them.
  ///
  /// Read-only, and deliberately not a target. The row used to ask the owner to
  /// declare a sample size that gated the report, but that number was written to
  /// browser storage and sent nowhere: the server has no field for it, so the
  /// gate could not be honoured anywhere except the browser that set it. What is
  /// shown here is the only figure that actually exists — `respondent_count`,
  /// the distinct respondents registered against this assessment.
  ///
  /// It is not a count of completed responses, and it says so: a registered
  /// respondent has not necessarily answered anything.
  Component _respondentRow(AssessmentRecord record) {
    final collected = record.respondentCount;
    return div(classes: 'asw-rtarget asw-rtarget--summary', [
      span(classes: 'asw-rtarget__icon', [Icon('group', size: 'sm')]),
      div(classes: 'asw-rtarget__copy', [
        strong([Component.text('Respondents')]),
        span([
          Component.text(
            collected == null
                // A dash, not 0: the server may simply not report the count, and
                // zero would claim nobody had registered.
                ? 'Registered respondents · not reported by the server'
                : 'Registered for this assessment · not a count of completed '
                      'responses',
          ),
        ]),
      ]),
      div(classes: 'asw-rtarget__figure', [
        strong(classes: 'asw-rtarget__value', [
          Component.text(collected == null ? '\u2014' : '$collected'),
        ]),
      ]),
    ]);
  }

  static const _monthNames = [
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'May',
    'Jun',
    'Jul',
    'Aug',
    'Sep',
    'Oct',
    'Nov',
    'Dec',
  ];

  /// Day Month Year, or an honest dash when the server sent no timestamp.
  static String _dateLabel(String? iso) {
    if (iso == null || iso.isEmpty) return '—';
    final date = DateTime.tryParse(iso);
    if (date == null) return '—';
    return '${date.day} ${_monthNames[date.month - 1]} ${date.year}';
  }

  // ------------------------------------------------------------- create dialog

  /// The "New assessment" dialog: the account's saved properties, searchable,
  /// up to three selections. Confirming starts one independent assessment per
  /// selected property — the same per-property POST the workspace's own entry
  /// points use.
  Component _createDialog() {
    final selectable = _selectableFuture;
    if (selectable == null) return div(const []);
    return SitewiseDialog(
      title: 'Create a new assessment',
      ariaLabel: 'Create a new assessment',
      wide: true,
      // A landscape panel: the saved properties lay out in a two-column grid
      // beside each other instead of stacking into a tall scrolling list.
      panelClass: 'asw-create-dialog',
      onClose: _closeCreate,
      body: FutureBuilder<AssessmentSelectableProperties>(
        future: selectable,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            return const Skeleton(variant: 'row', count: 4);
          }
          final data = snapshot.data;
          if (data == null || data.hasError) {
            return EmptyState(
              title: 'Your saved properties did not load',
              body:
                  data?.errorMessage ??
                  'The dialog received no response for your saved list. '
                      'Nothing has been changed.',
              action: ActionButton(
                'Try again',
                onClick: () => setState(
                  () => _selectableFuture = AppLocator
                      .assessmentSelectableProperties
                      .call(),
                ),
              ),
            );
          }
          if (data.isUnauthorized) {
            return const EmptyState(
              title: 'You are not signed in to this workspace',
              body:
                  'Saved properties belong to your account, so the service '
                  'will only return them to a signed-in entrepreneur.',
              action: ActionLink(
                'Go to sign in',
                href: '/login',
                variant: 'primary',
              ),
            );
          }
          if (data.isEmpty) {
            return const EmptyState(
              title: 'No saved properties yet',
              body:
                  'Save a property from Explore first — assessments can only '
                  'be created for properties on your saved list.',
              action: ActionLink(
                'Explore properties',
                href: '/entrepreneur/explore',
                variant: 'primary',
              ),
            );
          }

          final visible = data.search(_dialogSearch);
          return div(classes: 'stack stack--md', [
            p(classes: 'small asw-muted', [
              Component.text(
                'Choose the one saved property you want to assess. The '
                'assessment starts at Step 2, because this dialog is Step 1.',
              ),
            ]),
            SearchInput(
              label: 'Select a saved property',
              placeholder: 'Search by property name or ID',
              ariaLabel: 'Search saved properties',
              onInput: (value) => setState(() => _dialogSearch = value),
            ),
            if (visible.isEmpty)
              p(classes: 'body', [
                Component.text(
                  _dialogSearch.trim().isEmpty
                      ? 'None of your saved properties can be assessed right '
                            'now.'
                      : 'No saved property matches “${_dialogSearch.trim()}”.',
                ),
              ])
            else
              div(
                classes: 'asw-select',
                attributes: {
                  'role': 'radiogroup',
                  'aria-label': 'Saved properties — choose one',
                },
                [for (final item in visible) _dialogChoice(item)],
              ),
            if (_dialogError != null)
              div(classes: 'notice notice-danger', [
                Component.text(_dialogError!),
              ]),
          ]);
        },
      ),
      actions: [
        span(
          classes: 'asw-select-count',
          attributes: const {'aria-live': 'polite'},
          [
            Component.text(
              _selectedRefs.isEmpty
                  ? 'No property selected'
                  : '1 property selected',
            ),
          ],
        ),
        ActionButton('Cancel', variant: 'secondary', onClick: _closeCreate),
        ActionButton(
          _creating ? 'Creating…' : 'Create Assessment',
          onClick: _selectedRefs.isEmpty || _creating ? null : _createSelected,
        ),
      ],
    );
  }

  /// One saved property as a selectable dialog card.
  ///
  /// A single choice: the control is a radio, so the browser enforces
  /// one-at-a-time and screen readers announce the group as a radiogroup. A
  /// property whose listing could not be resolved stays visible but is never
  /// selectable.
  Component _dialogChoice(SelectableProperty item) {
    final property = item.property;
    final unavailable = property == null;
    final selected = _selectedRefs.contains(item.propertyRef);

    return label(
      classes: [
        'asw-select-card',
        if (selected) 'is-selected',
        if (unavailable) 'asw-select-card--locked',
      ].join(' '),
      [
        input<bool>(
          type: InputType.radio,
          name: 'create-assessment-property',
          value: item.propertyRef,
          checked: selected,
          disabled: unavailable,
          onChange: (_) => _toggleDialogSelection(item.propertyRef),
        ),
        div(classes: 'asw-select-card__body', [
          if (property != null &&
              property.imageUrl != null &&
              property.imageUrl!.isNotEmpty)
            img(
              src: property.imageUrl!,
              attributes: {'alt': property.title, 'loading': 'lazy'},
              classes: 'asw-select-card__img',
            )
          else
            div(classes: 'asw-select-card__noimg', [
              Icon('image_not_supported', size: 'sm'),
            ]),
          div(classes: 'asw-select-card__main', [
            span(classes: 'asw-select-card__title', [
              Component.text(property?.title ?? item.propertyRef),
            ]),
            span(classes: 'small asw-muted', [
              Component.text('Property ${item.propertyRef}'),
            ]),
            if (property != null) ...[
              span(classes: 'small', [
                Component.text(
                  [
                    property.address,
                    if (property.city.isNotEmpty) property.city,
                    if (property.state.isNotEmpty) property.state,
                  ].join(', '),
                ),
              ]),
              span(classes: 'small asw-muted', [
                Component.text(
                  '${property.rentalDisplay} / month · '
                  '${property.sizeSqft.toStringAsFixed(0)} sq ft · '
                  '${property.propertyType}',
                ),
              ]),
            ] else
              span(classes: 'small asw-muted', [
                Component.text(
                  item.unavailableReason ??
                      'The listing details for this property are unavailable.',
                ),
              ]),
          ]),
        ]),
      ],
    );
  }

  // ------------------------------------------------------------- delete dialog

  /// The "Delete this assessment?" confirmation. States exactly what is
  /// removed — the record, its saved requirements and its stage history — so
  /// the irreversible action is never confirmed against a vague label.
  Component _deleteDialog() {
    final target = _deleteTarget!;
    final title = target.property?.title ?? 'Property ${target.propertyId}';
    return SitewiseDialog(
      title: 'Permanently discard unfinished assessment?',
      ariaLabel: 'Permanently discard unfinished assessment',
      onClose: _closeDelete,
      body: div(classes: 'stack stack--md', [
        p(classes: 'body', [
          Component.text(
            'You are about to delete the assessment for "$title" '
            '(Property ${target.propertyId}).',
          ),
        ]),
        p(classes: 'small asw-muted', [
          Component.text(
            'Only eligible unfinished assessments can be deleted. Assessments '
            'with protected research records cannot be deleted. This action '
            'cannot be undone.',
          ),
        ]),
        if (_deleteError != null)
          div(classes: 'notice notice-danger', [Component.text(_deleteError!)]),
      ]),
      actions: [
        ActionButton('Cancel', variant: 'secondary', onClick: _closeDelete),
        ActionButton(
          _deleting ? 'Discarding…' : 'Permanently discard',
          variant: 'danger-outline',
          onClick: _deleting ? null : _deleteConfirmed,
        ),
      ],
    );
  }

  // --------------------------------------------------------------- failure UI

  /// The four failure states the spec requires, keyed off the real HTTP status
  /// rather than a parsed message.
  Component _failure(AssessmentFailure failure) {
    final (title, body, action) = switch (failure.kind) {
      AssessmentFailureKind.unauthorized => (
        'You are not authorised to open this assessment',
        'The backend refused this request for your account. Assessments are '
            'scoped to the signed-in entrepreneur, so another account\'s '
            'record is never shown here.',
        const ActionLink('Go to sign in', href: '/login', variant: 'primary')
            as Component?,
      ),
      AssessmentFailureKind.notFound => (
        'No property with this identifier',
        'The identifier in this link does not match any listing in the '
            'catalogue, so there is nothing to assess. The listing may have '
            'been removed, or the link may be out of date.',
        const ActionLink(
              'Browse commercial properties',
              href: '/entrepreneur/explore',
              variant: 'primary',
            )
            as Component?,
      ),
      AssessmentFailureKind.refused => (
        'The request was refused',
        failure.userMessage,
        null,
      ),
      AssessmentFailureKind.serviceFailure => (
        'The assessment service did not respond',
        failure.userMessage,
        ActionButton('Try again', onClick: () => _reload(_activePropertyId))
            as Component?,
      ),
    };

    return _shell(
      showHead: !_openedInPlace,
      title: 'Location assessment',
      subtitle: 'Property $_activePropertyId',
      actions: _openedInPlace
          ? [ActionButton('Back to assessments', onClick: _closeAssessment)]
          : const [],
      child: div(classes: 'stack stack--md', [
        EmptyState(title: title, body: body, action: action),
        if (failure.code != null)
          p(classes: 'disclaimer', [
            Component.text('Reference: ${failure.code}'),
          ]),
      ]),
    );
  }

  // ---------------------------------------------------------- not-started UI

  Component _notStarted(
    String propertyId,
    CommercialProperty? property,
    AssessmentFailure? failure,
  ) => _shell(
    showHead: !_openedInPlace,
    title: 'Location assessment',
    subtitle: 'Start a new assessment',
    actions: [
      if (_openedInPlace)
        ActionButton('Back to assessments', onClick: _closeAssessment),
      const ActionLink(
        'Assessment History',
        href: '/entrepreneur/assessments/history',
        variant: 'secondary',
      ),
      const ActionLink(
        'Back to Explore',
        href: '/entrepreneur/explore',
        variant: 'secondary',
      ),
    ],
    child: div(classes: 'stack stack--sections', [
      if (_writeError != null) _errorNotice(_writeError!),

      // Mockup's stage guidance banner, in its step-1 (not started) state.
      div(classes: 'asw-guidance', [
        div(classes: 'asw-guidance__icon', [Icon('flag', size: 'sm')]),
        div(classes: 'asw-guidance__copy', [
          p(classes: 'asw-guidance__kicker', [Component.text('STEP 1 OF 5')]),
          h2(classes: 'asw-guidance__title', [
            Component.text(stageHeading('select_property')),
          ]),
          p(classes: 'asw-guidance__desc', [
            Component.text(
              'Confirm the property to assess. Starting the assessment binds '
              'it and records step 1 as complete.',
            ),
          ]),
        ]),
        span(classes: 'asw-guidance__state', [Component.text('Not started')]),
      ]),

      section(classes: 'panel', [
        div(classes: 'panel__head', [
          span(classes: 'panel__title', [
            Component.text('Choose a commercial property'),
          ]),
          span(classes: 'small asw-muted', [
            Component.text('Property $propertyId'),
          ]),
        ]),
        div(classes: 'panel__body stack stack--md', [
          p(classes: 'body', [
            Component.text(
              'No assessment exists for this property yet. Starting one '
              'creates a record under your account and records stage 1 — the '
              'property is now bound to the assessment. Reopening the same '
              'property later resumes this record instead of creating another.',
            ),
          ]),
          if (property != null)
            _SelectedPropertyPanel(property: property, record: null)
          else if (failure != null)
            div(classes: 'notice notice-warn', [
              Component.text(
                'The listing itself could not be loaded (${failure.userMessage}) '
                'The assessment can still be started; the property panel will '
                'fill in once the catalogue responds.',
              ),
            ]),
          div(classes: 'actions-row', [
            ActionButton(
              _busy ? 'Starting…' : 'Start assessment',
              onClick: _busy ? null : () => _start(propertyId),
            ),
            ActionLink(
              'Open property detail',
              href: '/entrepreneur/property-detail?id=$propertyId',
              variant: 'secondary',
            ),
          ]),
        ]),
      ]),
      if (_notice != null) _successNotice(_notice!),
      const _StageLegend(),
    ]),
  );

  // ------------------------------------------------------------- workspace UI

  Component _workspace(AssessmentRecord record) {
    // Cached for the requirements form's seed. Assigning during build is safe:
    // it is a plain field write and never schedules a rebuild.
    _record = record;
    if (_readinessAssessmentId != record.assessmentId) {
      if (_readinessAssessmentId != null) _checkpoint = null;
      _readinessAssessmentId = record.assessmentId;
      _workflowReadiness = null;
      _readinessError = null;
      _readinessRetrievalFailed = false;
      _declarationNotice = null;
      _declarationEditing = false;
      Future.microtask(() => _refreshWorkflowReadiness(record.assessmentId));
    }
    final property = record.property;

    // Exactly ONE checkpoint view is on screen — the mockup's five
    // independent steps, navigated by the journey stepper.
    //
    // A checkpoint the user explicitly asked for may be opened for REVIEW even
    // when the server has not marked it enterable: each panel renders its own
    // explicit blocked state, and every write, approval and transition stays
    // gated by server readiness. Viewing a stage grants nothing.
    final requestedKey = _checkpoint ?? record.currentStageKey;
    final selectedKey = _stageKeys.contains(requestedKey)
        ? requestedKey
        : (canViewAssessmentStage(requestedKey, _workflowReadiness)
              ? requestedKey
              : 'business_requirements');
    final selected =
        record.stages.where((stage) => stage.key == selectedKey).firstOrNull ??
        record.stages
            .where((stage) => stage.number == record.currentStage)
            .firstOrNull ??
        record.stages.last;

    return _shell(
      showHead: !_openedInPlace,
      title: 'Location assessment',
      leaf: AssessmentJourneyStepper.displayLabel(selected.key, selected.title),
      subtitle: property == null
          ? 'Property ${record.propertyId}'
          : '${property.title} · ${property.address}, ${property.city}',
      actions: [
        if (_openedInPlace)
          ActionButton(
            'Back to assessments',
            icon: 'arrow_back',
            onClick: _closeAssessment,
          ),
        ActionLink(
          'Assessment History',
          icon: 'history',
          href: '/entrepreneur/assessments/history',
          variant: 'secondary',
        ),
        ActionLink(
          'Property detail',
          icon: 'domain',
          href: '/entrepreneur/property-detail?id=${record.propertyId}',
          variant: 'secondary',
        ),
      ],
      child: div(classes: 'stack stack--sections', [
        if (_notice != null) _successNotice(_notice!),

        if (_writeError != null) _errorNotice(_writeError!),
        if (_readinessError != null && selectedKey != 'business_requirements')
          p(classes: 'notice notice-warn', [Component.text(_readinessError!)]),
        if (selectedKey != requestedKey)
          p(classes: 'notice notice-warn', [
            Component.text(
              _workflowReadiness == null
                  ? 'Checking whether this stage is available…'
                  : 'This stage is unavailable until its current server-side requirements are met.',
            ),
          ]),

        // Compact five-step tracker — the checkpoint navigator.
        AssessmentJourneyStepper(
          record: record,
          busy: _busy,
          governedWorkflow: true,
          workflowReadiness: _workflowReadiness,
          selectedStageKey: selected.key,
          onOpenStage: (key) {
            if (key == 'location_evidence') {
              _continueToBusinessReview(record.assessmentId);
            } else {
              _openCheckpoint(key);
            }
          },
        ),

        // No per-stage "Next step" / "Held" banner here. It restated the
        // stepper's own blocked state in a second place, and on this assessment
        // it announced "Complete the business review and research goals stage
        // first" while the stage it named was the one on screen. The blocker
        // itself is unchanged and still governs every write; it is simply no
        // longer printed twice, once as a badge and once as a paragraph.

        // One independent checkpoint at a time, each in the reference's own
        // layout: saved-property selection, questionnaire, findings &
        // decision, question review, report review.
        if (selected.key == 'select_property')
          ..._savedPropertiesStep(record, property),
        if (selected.key == 'business_requirements')
          ..._preferencesStep(record, property),
        if (selected.key == 'location_evidence') ...[
          // CP-RW-00: Stage 3 renders the research-objective shell, not the
          // governed BDJ panel. The panel and its sources are retained for
          // historical assessments and rollback, but they are no longer mounted
          // here, so opening this checkpoint issues no BDJ request of any kind.
          ResearchObjectiveSelectionPage(
            key: ValueKey('s3e-${record.assessmentId}'),
            assessmentId: record.assessmentId,
            onReadyChanged: _onStage3Ready,
          ),
          // Continue is withheld until the objective list has actually
          // resolved. It used to render immediately, above an empty frame, so
          // it offered a transition out of a stage whose content had not
          // arrived — and a click during that window went straight to the
          // readiness guard for a stage the reader had not yet seen.
          if (_stage3ReadyFor == record.assessmentId)
            ActionButton(
              'Continue to Stage 4 →',
              onClick: _busy
                  ? null
                  : () => _openStageWhenEnterable(record, 'ai_explanation'),
            )
          else
            div(
              classes: 'stack stack--md',
              attributes: const {'aria-busy': 'true'},
              [
                const Skeleton(variant: 'row', count: 2),
                p(classes: 'small asw-muted', [
                  Component.text('Loading the research objectives…'),
                ]),
              ],
            ),
          if (_stage3ReadyFor == record.assessmentId &&
              !_stageEnterable('ai_explanation'))
            p(classes: 'small asw-muted', [
              Component.text(
                'Continue checks the current server requirements before opening question development.',
              ),
            ]),
        ],
        if (selected.key == 'ai_explanation')
          // Stage 4 is the Question Development surface: the reference layout,
          // driven by the persisted proposals, eligibility reports and QG
          // candidates rather than by a fixture. `Project1ResearchStagePanel`
          // remains in the tree, unmounted, so a rollback is a one-line change
          // and its governed Section A/B reads are not deleted with it.
          //
          // It renders the panel body only. The property header and the
          // five-stage timeline above it belong to `_shell(...)` and the single
          // `AssessmentJourneyStepper` mount — this component must not draw a
          // second copy of either.
          StageFourQuestionDevelopment(
            key: ValueKey('s4d-${record.assessmentId}'),
            marketplaceAssessmentId: record.assessmentId,
            onCompleteMissingInputs: () =>
                _openStageWhenEnterable(record, 'business_requirements'),
            onContinue: () =>
                _openStageWhenEnterable(record, 'assessment_report'),
            // The rail's completion tick must be the same server verdict the
            // shared stepper renders, not a receipt from a generation campaign.
            workflowReadiness: _workflowReadiness,
          ),
        if (selected.key == 'assessment_report')
          ..._reportStep(record, selected),

        // Stage 3/4 research panels show only server-authorized transitions.
        // Do not use the legacy stage footer: it bypassed research readiness.
        p(classes: 'disclaimer', [
          Component.text(
            'Your business details describe your plans, not proven customer '
            'demand or business viability. Review generated questions before '
            'using them.',
          ),
        ]),
      ]),
    );
  }

  // ------------------------------------------------- checkpoint step layouts

  /// What each step is for, keyed by the backend's stage keys so the wording
  /// and the stages can never drift apart.
  static String _stageDescription(String stageKey) => switch (stageKey) {
    'select_property' =>
      'Review your selected property before entering your business details.',
    'business_requirements' =>
      'Provide your business details and research priorities.',
    'location_evidence' =>
      'Review your business information and relevant customer research '
          'objectives.',
    'ai_explanation' =>
      'Generate and review customer research questions. Your expected answers '
          'are not customer responses.',
    'assessment_report' => 'Review and publish your customer questionnaire.',
    _ => 'Continue this assessment to move closer to your report.',
  };

  /// The reference's per-step heading: icon tile, kicker, title, description.
  Component _stepHeading({
    required String kicker,
    required String title,
    required String description,
    String icon = 'flag',
  }) => div(classes: 'asw-stephead', [
    div(classes: 'asw-stephead__icon', [Icon(icon, size: 'sm')]),
    div(classes: 'asw-stephead__copy', [
      p(classes: 'asw-stephead__kicker', [Component.text(kicker)]),
      h2(classes: 'asw-stephead__title', [Component.text(title)]),
      p(classes: 'asw-stephead__desc', [Component.text(description)]),
    ]),
  ]);

  // ------------------------------------------------------------ step 1: saved

  /// A panel head with the reference's icon tile in front of the title. The
  /// tile is decoration only — the title still carries the meaning.
  Component _panelHead({
    required String icon,
    required String title,
    Component? trailing,
  }) => div(classes: 'panel__head asw-phead', [
    div(classes: 'asw-phead__title', [
      span(classes: 'asw-phead__icon', [Icon(icon, size: 'sm')]),
      span(classes: 'panel__title', [Component.text(title)]),
    ]),
    ?trailing,
  ]);

  /// Step 1 in the reference's layout: the saved-property list with the
  /// assessment's bound property checked, then a continue button. Only the
  /// bound property is selectable — changing it would be a different
  /// assessment, which starts from Saved.
  List<Component> _savedPropertiesStep(
    AssessmentRecord record,
    CommercialProperty? bound,
  ) {
    final future = _selectableFuture ??= AppLocator
        .assessmentSelectableProperties
        .call();
    return [
      FutureBuilder<AssessmentSelectableProperties>(
        future: future,
        builder: (context, snapshot) {
          final data = snapshot.data;
          final needle = _propSearch.trim().toLowerCase();
          final saved = (data?.properties ?? const <SelectableProperty>[])
              .where((item) => item.property != null)
              .where((item) {
                if (needle.isEmpty) return true;
                final p = item.property!;
                return '${p.title} ${p.address} ${p.city} ${p.propertyType} '
                        '${item.propertyRef}'
                    .toLowerCase()
                    .contains(needle);
              })
              .toList();
          final others = saved
              .where((item) => item.property!.id != bound?.id)
              .toList();
          final total = others.length + (bound == null ? 0 : 1);

          return section(classes: 'panel asw-inline', [
            _panelHead(
              icon: 'bookmark',
              title: 'Your saved properties',
              trailing: span(classes: 'small asw-muted', [
                Component.text(total == 0 ? 'None saved' : '1 of $total bound'),
              ]),
            ),
            div(classes: 'panel__body stack stack--md', [
              div(classes: 'asw-search', [
                SearchInput(
                  label: 'Search saved properties',
                  placeholder: 'Search saved properties…',
                  ariaLabel: 'Search saved properties',
                  onInput: (value) => setState(() => _propSearch = value),
                ),
              ]),
              if (bound != null) _savedPropertyRow(bound, bound: true),
              for (final item in others)
                _savedPropertyRow(item.property!, bound: false),
              if (bound == null && others.isEmpty)
                const EmptyState(
                  title: 'Listing no longer available',
                  body:
                      'This assessment is bound to a property id that is not '
                      'in the catalogue any more. Its stages and recorded '
                      'progress are still accurate; the listing details '
                      'cannot be shown.',
                ),
              div(classes: 'asw-propactions', [
                p(classes: 'small asw-muted', [
                  Component.text(
                    'The assessment is bound to the selected property. To '
                    'assess another listing, start a separate assessment from '
                    'your saved properties.',
                  ),
                ]),
                ActionButton(
                  'Continue to ${stageLabels['business_requirements']}',
                  icon: 'arrow_forward',
                  onClick: () => _openCheckpoint('business_requirements'),
                ),
              ]),
            ]),
          ]);
        },
      ),
    ];
  }

  /// One saved-property row: radio, thumbnail, title, location, rent and id.
  Component _savedPropertyRow(
    CommercialProperty property, {
    required bool bound,
  }) => label(classes: 'asw-proprow${bound ? ' is-on' : ''}', [
    // `checked`/`disabled` must go through the typed parameters: the component
    // writes those two keys itself, so an entry in the attributes map is lost.
    input(
      type: InputType.radio,
      name: 'aswBoundProperty',
      checked: bound,
      disabled: !bound,
    ),
    span(classes: 'asw-proprow__thumb', [
      if (property.imageUrl != null && property.imageUrl!.isNotEmpty)
        img(
          src: property.imageUrl!,
          attributes: const {'alt': '', 'loading': 'lazy'},
          classes: 'asw-proprow__img',
        )
      else
        Icon('home_work'),
    ]),
    div(classes: 'asw-proprow__info', [
      p(classes: 'asw-proprow__title', [Component.text(property.title)]),
      p(classes: 'asw-proprow__meta', [
        Component.text(
          [
            property.city,
            property.propertyType,
            property.rentalRm > 0
                ? 'RM ${property.rentalRm.toStringAsFixed(0)}/month'
                : 'Rental not provided',
          ].where((part) => part.trim().isNotEmpty).join(' · '),
        ),
      ]),
      p(classes: 'asw-proprow__id', [
        Component.text('Property ${property.id}'),
      ]),
    ]),
    if (bound) span(classes: 'asw-proprow__tag', [Component.text('Bound')]),
  ]);

  // ------------------------------------------------------ step 2: preferences

  List<Component> _preferencesStep(
    AssessmentRecord record,
    CommercialProperty? property,
  ) => [
    div(classes: 'asw-stepbar', [
      h2(classes: 'asw-stepbar__title', [
        Component.text(stageHeading('business_requirements')),
      ]),
      span(classes: 'asw-stepbar__pill', [
        Icon('home_work', size: 'sm'),
        Component.text(property?.title ?? 'Property ${record.propertyId}'),
      ]),
    ]),
    // CP-10 DEF-03: M2 now owns the Step 2 questionnaire. The five-question
    // recommender form is retained below because recommendation_scoring.py
    // reads fnb_concept, recommendation_priority and space_size_preference,
    // none of which M2V1 collects — deleting it would silently disable
    // location scoring rather than replace it.
    _m2QuestionnaireSection(record, property),
  ];

  /// The five-question recommender, demoted from a second questionnaire to a
  /// collapsed scoring section.
  ///
  /// It cannot simply be deleted: `requirements_saved_at` gates stage 2, and the
  /// stored payload is what the stage reads back. Presenting it side by side with
  /// the M2V1 instrument made it look like a second business declaration the
  /// entrepreneur also had to complete. It is now closed by default, labelled for
  /// what it is, and opened only on request.
  // ignore: unused_element
  Component _locationScoringSection(
    AssessmentRecord record,
  ) => section(classes: 'panel asw-inline', [
    _panelHead(icon: 'tune', title: 'Location-scoring preferences'),
    div(classes: 'panel__body stack stack--md', [
      p(classes: 'small asw-muted', [
        Component.text(
          record.requirements == null
              ? 'Not set yet. These answers feed the property recommendation '
                    'score. They are separate from the business declaration '
                    'above and are not M2 answers.'
              : 'Saved. These answers feed the property recommendation score. '
                    'They are separate from the business declaration above and '
                    'are not M2 answers.',
        ),
      ]),
      ActionButton(
        _showScoringForm
            ? 'Hide location preferences'
            : 'Edit location preferences',
        variant: 'secondary',
        onClick: () => setState(() => _showScoringForm = !_showScoringForm),
      ),
      if (_showScoringForm) ...[
        div(classes: 'asw-stepbar', [
          h2(classes: 'asw-stepbar__title', [
            Component.text('Property scoring inputs'),
          ]),
        ]),
        record.requirementsVersion == 1
            ? _legacyRequirementsPanel(record)
            : _questionnairePanel(record),
      ],
    ]),
  ]);

  /// CP-10 DEF-03 / DEF-11: the M2V1 research questionnaire (11 items) inside
  /// Step 2. This is the authoritative business-declaration instrument; every
  /// value still comes from `/api/v1/m2/...` through [M2WorkflowPanel], so no
  /// answer storage, BDJ evaluation, confirmation or BCB logic is duplicated
  /// here.
  ///
  /// `requireExplicitId: true` is the DEF-11 correction. The panel is embedded
  /// in an assessment-specific page, so it must never adopt "the owner's most
  /// recent M2 assessment" — that would show one assessment's answers under
  /// another's heading. Until a verified link exists, it renders an unbound
  /// notice and no editor, which also makes saving impossible.
  /// CP-10F: Step 2 resolves this assessment's M2 record and mounts the real
  /// questionnaire against it.
  ///
  /// The lookup is started from here because Step 2 is the first place the
  /// marketplace assessment id and the M2 panel meet. Nothing is guessed: until
  /// the service returns an id, the panel is not mounted at all.
  Component _m2QuestionnaireSection(
    AssessmentRecord record,
    CommercialProperty? property,
  ) {
    if (_m2LinkFor != record.assessmentId) {
      _m2LinkFor = record.assessmentId;
      _m2LinkStatus = 'idle';
      _m2LinkId = '';
      _m2LinkError = null;
      _m2RetryInitialization = false;
      Future.microtask(() => _resolveM2Link(record.assessmentId));
    }
    final linked = _m2LinkStatus == 'linked';
    return section(
      classes: linked ? 'panel asw-inline' : 'panel asw-inline m2-entry',
      [
        if (linked)
          _panelHead(
            icon: 'fact_check',
            title: stageHeading('business_requirements'),
          )
        else
          _m2EntryStep(record, property),
        div(classes: 'panel__body stack stack--md', [
          _m2LinkBody(record, property),
          // The entry card owns the whole pre-questionnaire conversation.
          // Readiness/declaration chatter belongs to a linked questionnaire,
          // and must never leak into a lookup, welcome or loading state.
          if (linked && _declarationNotice != null)
            p(classes: 'small asw-muted', [
              Component.text(_declarationNotice!),
            ]),
          if (linked && _readinessError != null)
            p(classes: 'small asw-muted', [Component.text(_readinessError!)]),
          // Recovery is offered only when the readiness request itself failed.
          // A blocking verdict is authoritative; retrying it adds no information.
          if (linked && _readinessRetrievalFailed && !_declarationEditing)
            ActionButton(
              'Retry progress check',
              variant: 'secondary',
              onClick: () => _refreshWorkflowReadiness(record.assessmentId),
            ),
        ]),
      ],
    );
  }

  /// The local Stage 2 heading. The workspace header and journey stepper are
  /// already rendered by the shell; this is the step's own context row only.
  Component _m2EntryStep(
    AssessmentRecord record,
    CommercialProperty? property,
  ) => div(classes: 'asw-stepbar m2-entry__step', [
    div(classes: 'm2-entry__step-copy', [
      p(classes: 'm2-entry__kicker', [Component.text('Step 2 of 5')]),
      h2(classes: 'm2-entry__step-title', [
        Component.text(stageHeading('business_requirements')),
      ]),
      p(classes: 'm2-entry__step-desc', [
        Component.text('Provide information about your planned business.'),
      ]),
    ]),
    span(classes: 'asw-stepbar__pill m2-entry__pill', [
      Icon('home_work', size: 'sm'),
      Component.text(property?.title ?? 'Property ${record.propertyId}'),
    ]),
  ]);

  Component _m2LinkBody(AssessmentRecord record, CommercialProperty? property) {
    switch (_m2LinkStatus) {
      case 'linked':
        return M2WorkflowPanel(
          assessmentId: _m2LinkId,
          requireExplicitId: true,
          embedded: true,
          marketplaceAssessmentId: record.assessmentId,
          // The panel is the only Stage 2 submission surface. It calls this
          // after save + confirmation + BCB verification have all succeeded;
          // the host re-checks readiness before opening Stage 3, so a held
          // declaration stays here with its real blocking reason.
          propertyId: record.propertyId,
          onSubmittedToStage3: () =>
              _continueToBusinessReview(record.assessmentId),
          onInstrumentResolved: (restoredV3) {
            if (_m2RestoredV3 != restoredV3) {
              setState(() => _m2RestoredV3 = restoredV3);
            }
          },
          onDeclarationChanged: () {
            // Confirming the declaration is what completes stage 2 on the
            // server, so the editing hold must be released synchronously: the
            // refresh that follows reads readiness, and
            // `_refreshWorkflowReadiness` returns early while the hold is set.
            // The re-read itself is driven by the assessment change bus, which
            // the panel publishes on — so the record, the "N / 5" count, the
            // stepper and the readiness rail all move in one update instead of
            // this callback having to remember each of them.
            setState(() {
              _declarationEditing = false;
              _readinessAssessmentId = record.assessmentId;
              _readinessError = null;
              _readinessRetrievalFailed = false;
              _declarationNotice = null;
            });
          },
          onAnswerSaved: () {
            // An answer was stored; the declaration was not confirmed. Stage 2
            // completes on the confirmation alone, so neither the record nor
            // the readiness envelope changed and re-reading either here is what
            // made one radio tick remount the workspace around the form. The
            // only thing a save changes on this page is the editing hold: the
            // autosave path set it on the first keystroke, and leaving it set
            // would block every later readiness refresh.
            if (!_declarationEditing) return;
            setState(() {
              _declarationEditing = false;
              _declarationNotice = null;
            });
          },
          onDeclarationEditing: () {
            _readinessRequest++;
            _declarationEditing = true;
            setState(() {
              _workflowReadiness = null;
              _readinessRetrievalFailed = false;
              _declarationNotice =
                  'Save and review the changed declaration before continuing.';
            });
          },
        );
      case 'initializing':
        return _m2Notice('Preparing your questionnaire…', busy: true);
      case 'error':
        return _m2Notice(
          "We couldn't prepare your questionnaire",
          detail: 'Check your connection and try again. Your answers are safe.',
          // Diagnostics stay in the DOM as data, never in the reader's copy.
          diagnostics: <String, String>{
            'data-error': ?_m2LinkError,
            'data-retry': _m2RetryInitialization ? 'initialization' : 'lookup',
          },
          action: ('Try Again', () => _retryM2FromFailure(record.assessmentId)),
        );
      case 'unlinked':
        return _m2EntryWelcome(record, property);
      default:
        return _m2Notice('Loading business details…', busy: true);
    }
  }

  /// The welcome card shown only after the lookup proves this assessment has
  /// no M2 record. No counts or durations are asserted: the instrument is
  /// resolved only after initialization.
  Component _m2EntryWelcome(
    AssessmentRecord record,
    CommercialProperty? property,
  ) {
    final propertyTitle = property?.title ?? 'Property ${record.propertyId}';
    final propertyMeta = property == null
        ? 'Linked to this assessment'
        : '${property.id} · ${property.city}';
    return div(classes: 'm2-entry__card', [
      div(classes: 'm2-entry__icon', [Icon('description', size: 'sm')]),
      h2(classes: 'm2-entry__title', [
        Component.text('Tell us about your business'),
      ]),
      p(classes: 'm2-entry__intro', [
        Component.text(
          'Your answers help SiteWise identify relevant customer research '
          'objectives and prepare a questionnaire for your proposed business.',
        ),
      ]),
      div(classes: 'm2-entry__topics', [
        _m2EntryTopic(
          '01',
          'Business concept',
          'Your planned food and beverage business.',
        ),
        _m2EntryTopic(
          '02',
          'Target customers',
          'The customers you intend to attract.',
        ),
        _m2EntryTopic(
          '03',
          'Pricing & budget',
          'Your pricing plans and rental budget.',
        ),
        _m2EntryTopic(
          '04',
          'Business preparation',
          'Your experience and research preparation.',
        ),
      ]),
      div(classes: 'm2-entry__property', [
        p(classes: 'm2-entry__property-label', [
          Component.text('Selected property'),
        ]),
        p(classes: 'm2-entry__property-title', [Component.text(propertyTitle)]),
        p(classes: 'm2-entry__property-meta', [Component.text(propertyMeta)]),
      ]),
      p(classes: 'm2-entry__note', [
        Component.text(
          'You can save your answers and return later. Choose an undecided '
          'answer where available if your business plans are not final.',
        ),
      ]),
      div(classes: 'm2-entry__actions', [
        ActionButton(
          'Start Questionnaire',
          onClick: () => _initializeM2Link(record.assessmentId),
        ),
      ]),
    ]);
  }

  Component _m2EntryTopic(String number, String title, String detail) =>
      div(classes: 'm2-entry__topic', [
        span(classes: 'm2-entry__topic-number', [Component.text(number)]),
        div(classes: 'm2-entry__topic-copy', [
          p(classes: 'm2-entry__topic-title', [Component.text(title)]),
          p(classes: 'm2-entry__topic-detail', [Component.text(detail)]),
        ]),
      ]);

  /// Loading and failure states replace the welcome card entirely. There is
  /// never a premature action, and no backend wording reaches the reader.
  Component _m2Notice(
    String title, {
    String? detail,
    bool busy = false,
    Map<String, String> diagnostics = const {},
    (String, Future<void> Function())? action,
  }) {
    final stateAttributes = <String, String>{
      'aria-live': 'polite',
      ...diagnostics,
    };

    // The shared page mode replaces the former bespoke spinner markup while
    // keeping diagnostics and the scoped entry-state class hook intact.
    if (busy) {
      return LoadingState(
        title,
        detail: detail,
        mode: LoadingMode.page,
        icon: 'fact_check',
        classes: 'm2-entry__state',
        attributes: stateAttributes,
      );
    }

    return div(classes: 'm2-entry__state', attributes: stateAttributes, [
      p(classes: 'm2-entry__state-title', [Component.text(title)]),
      if (detail != null)
        p(classes: 'm2-entry__state-detail', [Component.text(detail)]),
      if (action != null)
        ActionButton(
          action.$1,
          variant: 'secondary',
          onClick: () => action.$2(),
        ),
    ]);
  }

  Future<void> _resolveM2Link(String assessmentId) async {
    if (_m2LinkFor != assessmentId) return;
    if (_m2LinkStatus == 'loading' || _m2LinkStatus == 'initializing') return;
    final request = ++_m2LinkRequest;
    setState(() {
      _m2LinkStatus = 'loading';
      _m2LinkError = null;
      _m2RetryInitialization = false;
    });
    try {
      final link = await AppLocator.m2.linkForMarketplace(assessmentId);
      if (!mounted || _m2LinkFor != assessmentId || request != _m2LinkRequest) {
        return;
      }
      final id = link?['m2_assessment_id'] as String? ?? '';
      setState(() {
        _m2LinkId = id;
        _m2LinkStatus = id.isEmpty ? 'unlinked' : 'linked';
      });
    } catch (error) {
      if (!mounted || _m2LinkFor != assessmentId || request != _m2LinkRequest) {
        return;
      }
      setState(() {
        _m2LinkStatus = 'error';
        _m2LinkError = _m2FailureText(error);
      });
    }
  }

  Future<void> _initializeM2Link(String assessmentId) async {
    // The button is rendered for the record on screen. A readiness refresh can
    // clear `_m2LinkFor` between that render and the click, so binding here is
    // the difference between an actual POST and a silent no-op. The id is the
    // record's own id, never a caller-supplied assessment.
    if (_m2LinkStatus == 'loading' || _m2LinkStatus == 'initializing') return;
    _m2LinkFor = assessmentId;
    final request = ++_m2LinkRequest;
    setState(() {
      _m2LinkStatus = 'initializing';
      _m2LinkError = null;
      _m2RetryInitialization = true;
    });
    try {
      final link = await AppLocator.m2.initializeForMarketplace(assessmentId);
      if (!mounted || _m2LinkFor != assessmentId || request != _m2LinkRequest) {
        return;
      }
      final id = link['m2_assessment_id'] as String? ?? '';
      if (id.isEmpty) {
        setState(() {
          _m2LinkStatus = 'error';
          _m2LinkError = 'The service returned no M2 assessment.';
        });
        return;
      }
      setState(() {
        _m2LinkId = id;
        _m2LinkStatus = 'linked';
        _m2RetryInitialization = false;
      });
    } catch (error) {
      if (!mounted || _m2LinkFor != assessmentId || request != _m2LinkRequest) {
        return;
      }
      setState(() {
        _m2LinkStatus = 'error';
        _m2LinkError = _m2FailureText(error);
      });
    }
  }

  /// Retry from the failure card.
  ///
  /// An initialization may have succeeded remotely before the response was
  /// lost, so the read-only lookup always goes first. Only a confirmed
  /// `unlinked` result justifies another POST; a `linked` result opens the
  /// saved questionnaire and an unresolved lookup stays a retryable lookup.
  Future<void> _retryM2FromFailure(String assessmentId) async {
    if (_m2LinkStatus == 'loading' || _m2LinkStatus == 'initializing') return;
    _m2LinkFor = assessmentId;
    await _resolveM2Link(assessmentId);
    if (!mounted || _m2LinkFor != assessmentId) return;
    if (_m2LinkStatus == 'unlinked') {
      await _initializeM2Link(assessmentId);
    }
  }

  /// A failure the entrepreneur can act on, without leaking transport detail.
  String _m2FailureText(Object error) {
    if (error is AppFailure) {
      return error.backendCode ?? error.userMessage;
    }
    return 'The M2 service could not be reached.';
  }

  // --------------------------------------------------- step 3: findings layout

  /// Stage 3 remains in the persisted five-stage contract for compatibility,
  /// but the legacy property/location-evidence questionnaire is no longer
  /// rendered here. BDJ findings and research goals have their own governed
  /// M2/Direct-QG workflow; this screen must not substitute catalogue metrics
  /// for verified BDJ findings.
  ///
  /// **Not mounted.** No render path calls this builder, so its "Continue to
  /// question review" button never reaches the DOM. The rendered Stage 4 entry
  /// points are the journey stepper and the Stage 3 panel's own "View Stage 4"
  /// control; both call [_openCheckpoint], which is what makes them the same
  /// workflow. Recorded as DD-043 so a reader does not treat this label as a
  /// control that exists.
  // ignore: unused_element
  List<Component> _findingsStep(
    AssessmentRecord record,
    AssessmentStage stage,
  ) => [
    div(classes: 'asw-stage3', [
      _stepHeading(
        kicker: 'Step 3 of 5',
        title: stageHeading('location_evidence'),
        icon: 'fact_check',
        description:
            'Review your business details to identify topics for customer '
            'research.',
      ),
      section(classes: 'panel asw-inline', [
        div(classes: 'panel__body stack stack--md', [
          p(classes: 'body', [
            Component.text(
              'Review your research objectives and generated questions before '
              'continuing.',
            ),
          ]),
          ActionButton(
            'Return to business details',
            variant: 'secondary',
            onClick: () => _openCheckpoint('business_requirements'),
          ),
          ActionButton(
            'Continue to ${stageLabels['ai_explanation']}',
            onClick: () => _openCheckpoint('ai_explanation'),
          ),
        ]),
      ]),
    ]),
  ];

  /// Left panel of step 3: the measured CATALOGUE evidence for the property.
  /// UI-05: this is property evidence, NOT an M2 BDJ finding. Real BDJ findings
  /// live in `m2_bdj_findings` and are rendered by M2WorkflowPanel.
  /// Each card is a selectable evidence metric — a checkbox marks it for
  /// research, the expander reveals its origin and information status. Values
  /// are the backend's own.
  // ignore: unused_element
  Component _evidenceFindingsPanel(
    AssessmentRecord record,
  ) => FutureBuilder<ApiResult<EvidencePayload>>(
    future: _evidence(record.propertyId),
    builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return section(classes: 'panel asw-inline', [
          _panelHead(icon: 'layers', title: 'Business findings'),
          div(classes: 'panel__body stack stack--md', [
            Skeleton(variant: 'row'),
            Skeleton(variant: 'row', count: 4),
          ]),
        ]);
      }
      final result = snapshot.data;
      final payload = result?.ok == true ? result!.value : null;
      if (payload == null || !payload.available) {
        return section(classes: 'panel asw-inline', [
          _panelHead(icon: 'layers', title: 'Business findings'),
          div(classes: 'panel__body', [
            div(classes: 'bdj-empty', [
              p(classes: 'bdj-empty__title', [
                Component.text('Evidence unavailable'),
              ]),
              p(classes: 'bdj-empty__body', [
                Component.text(
                  payload?.reason ??
                      result?.failure?.message ??
                      'The analysis pipeline has no evidence row for this '
                          'property yet.',
                ),
              ]),
              ActionButton(
                'Try again',
                variant: 'secondary',
                onClick: () => _retryEvidence(record.propertyId),
              ),
            ]),
          ]),
        ]);
      }

      final metrics = [
        for (final group in payload.groups)
          for (final metric in group.metrics) (group: group, metric: metric),
      ];
      final selectedCount = metrics
          .where((m) => _bdjSelected.contains(m.metric.key))
          .length;
      final needle = _evidenceSearch.trim().toLowerCase();
      final visible = metrics.where((entry) {
        final matchesFilter = switch (_evidenceFilter) {
          'selected' => _bdjSelected.contains(entry.metric.key),
          'unselected' => !_bdjSelected.contains(entry.metric.key),
          _ => true,
        };
        if (!matchesFilter) return false;
        if (needle.isEmpty) return true;
        return '${entry.metric.label} ${entry.metric.key} '
                '${entry.group.label}'
            .toLowerCase()
            .contains(needle);
      }).toList();

      return section(classes: 'panel asw-inline', [
        _panelHead(
          icon: 'layers',
          title: 'Business findings (${metrics.length})',
        ),
        div(classes: 'panel__body stack stack--md', [
          p(classes: 'bdj-desc', [
            Component.text(
              'These are the measured business findings for this property. Select the ones you want to explore further.',
            ),
          ]),
          div(classes: 'asw-findtools', [
            div(classes: 'tabs', [
              _evidenceFilterTab('All (${metrics.length})', 'all'),
              _evidenceFilterTab('Selected ($selectedCount)', 'selected'),
              _evidenceFilterTab(
                'Not selected (${metrics.length - selectedCount})',
                'unselected',
              ),
            ]),
            div(classes: 'asw-findsearch', [
              SearchInput(
                label: 'Search findings',
                placeholder: 'Search findings…',
                ariaLabel: 'Search findings',
                onInput: (value) => setState(() => _evidenceSearch = value),
              ),
            ]),
          ]),
          if (visible.isEmpty)
            div(classes: 'bdj-empty', [
              Component.text(
                'No findings match this view. Try another filter or search.',
              ),
            ])
          else
            div(classes: 'bdj-finding-list', [
              for (final entry in visible)
                _bdjFindingCard(entry.group, entry.metric),
            ]),
        ]),
      ]);
    },
  );

  /// One BDJ finding card: a checkbox to mark the metric for research, the
  /// metric key as the id chip, and an expander with the metric's origin
  /// group, information status and any recorded note.
  Component _bdjFindingCard(EvidenceGroup group, EvidenceMetric metric) {
    final key = metric.key;
    final selected = _bdjSelected.contains(key);
    final expanded = _bdjExpanded.contains(key);
    final detail = (metric.note != null && metric.note!.isNotEmpty)
        ? metric.note!
        : metric.isAvailable
        ? 'Measured value: ${_metricValue(metric)}.'
        : 'No measured value has been recorded for this metric yet.';
    return div(classes: 'bdj-finding${selected ? ' is-selected' : ''}', [
      div(classes: 'bdj-finding__top', [
        input(
          classes: 'bdj-find-check',
          attributes: {
            'type': 'checkbox',
            'aria-label': 'Select ${metric.label} for research',
            // Jaspr's DOM renderer reflects `checked` only from the literal
            // 'true' — an empty string renders the control unchecked.
            if (selected) 'checked': 'true',
          },
          events: events(
            onClick: () => setState(() {
              selected ? _bdjSelected.remove(key) : _bdjSelected.add(key);
            }),
          ),
        ),
        div(classes: 'bdj-finding__body', [
          div(classes: 'bdj-finding__heading', [
            span(classes: 'bdj-id', [Component.text(key)]),
            p(classes: 'bdj-finding__title', [Component.text(metric.label)]),
            span(classes: 'bdj-state${selected ? ' selected' : ''}', [
              Component.text(
                selected ? 'Selected for research' : 'Not selected',
              ),
            ]),
          ]),
          p([Component.text(detail)]),
        ]),
        button(
          classes: 'bdj-expand',
          attributes: {
            'type': 'button',
            'aria-expanded': expanded ? 'true' : 'false',
            'aria-label':
                '${expanded ? 'Hide' : 'Show'} details for ${metric.label}',
          },
          events: events(
            onClick: () => setState(() {
              expanded ? _bdjExpanded.remove(key) : _bdjExpanded.add(key);
            }),
          ),
          [Icon('expand_more', size: 'sm')],
        ),
      ]),
      if (expanded)
        div(classes: 'bdj-detail', [
          div(classes: 'bdj-meta', [
            div(classes: 'bdj-meta-item', [
              div(classes: 'bdj-meta-label', [Component.text('Based on')]),
              div(classes: 'bdj-meta-value', [Component.text(group.label)]),
            ]),
            div(classes: 'bdj-meta-item', [
              div(classes: 'bdj-meta-label', [
                Component.text('Information status'),
              ]),
              div(classes: 'bdj-meta-value', [
                Component.text(
                  metric.isAvailable
                      ? 'Measured — ${_metricValue(metric)}'
                      : 'Not measured',
                ),
              ]),
            ]),
          ]),
          if (metric.note != null && metric.note!.isNotEmpty)
            div(classes: 'bdj-consideration', [
              strong([Component.text('Worth considering')]),
              Component.text(metric.note!),
            ]),
          div(classes: 'bdj-action-row', [
            button(
              classes: 'bdj-action primary',
              attributes: {'type': 'button'},
              events: events(
                onClick: () => setState(() => _bdjSelected.add(key)),
              ),
              [Component.text('✓ Include in research')],
            ),
            button(
              classes: 'bdj-action',
              attributes: {'type': 'button'},
              events: events(
                onClick: () => setState(() => _bdjSelected.remove(key)),
              ),
              [Component.text('Leave out')],
            ),
          ]),
        ]),
    ]);
  }

  Component _evidenceFilterTab(String label, String value) => button(
    classes: 'tab${_evidenceFilter == value ? ' is-active' : ''}',
    attributes: {
      'type': 'button',
      'aria-pressed': _evidenceFilter == value ? 'true' : 'false',
    },
    events: events(onClick: () => setState(() => _evidenceFilter = value)),
    [Component.text(label)],
  );

  /// Right panel of step 3 (BDJ design): the proposed research objective,
  /// derived from the findings marked for research, plus the decision to
  /// record. Confirm saves through the existing stage endpoint; refine / add
  /// notes are kept for the session only — the backend has no endpoint for
  /// them, so nothing here claims server persistence.
  // ignore: unused_element
  Component _stageDecisionPanel(
    AssessmentRecord record,
    AssessmentStage stage,
  ) => FutureBuilder<ApiResult<EvidencePayload>>(
    future: _evidence(record.propertyId),
    builder: (context, snapshot) {
      final result = snapshot.connectionState == ConnectionState.done
          ? snapshot.data
          : null;
      final payload = result?.ok == true ? result!.value : null;
      final canDecide = !stage.isComplete && !stage.isUnavailable && !_busy;
      final hasFollowUp = _bdjDecision == 'refine' || _bdjDecision == 'add';
      final statusText =
          _bdjStatus ??
          (stage.isComplete
              ? 'Recorded as complete.'
              : stage.isUnavailable
              ? 'This stage cannot be completed right now.'
              : '');
      return section(classes: 'panel asw-inline', [
        _panelHead(icon: 'target', title: 'Research objective'),
        div(classes: 'panel__body stack stack--md', [
          p(classes: 'bdj-desc', [
            Component.text(
              '${_stageDescription(stage.key)} Check whether the proposed '
              'research objective matches what you want to find out, then '
              'record your decision.',
            ),
          ]),
          div(classes: 'bdj-objective', [
            div(classes: 'bdj-objective-title', [
              Icon('flag', size: 'sm'),
              Component.text('Proposed objective'),
            ]),
            p([Component.text(_bdjObjectiveText(payload))]),
          ]),
          p(classes: 'bdj-decision-title', [
            Component.text('What would you like to do? '),
            span(classes: 'bdj-required', [Component.text('*')]),
          ]),
          div(classes: 'bdj-choices', [
            _bdjChoice(
              record,
              stage,
              'confirm',
              'check',
              'Yes, this objective works',
              // This used to read "…and record the stage as complete", which the
              // action could not do: it wrote `location_evidence_at`, and the
              // progress contract never reads that column for stage 3 — only the
              // `sitewise-stage3-completion` verdict counts. Promising completion
              // from a click that cannot deliver it is how a bar gets stuck while
              // the page insists it moved.
              'Keep this objective for this session.',
            ),
            _bdjChoice(
              record,
              stage,
              'refine',
              'search',
              'Clarify the objective',
              'Adjust the wording, customer group, or focus.',
            ),
            _bdjChoice(
              record,
              stage,
              'add',
              'add',
              'Add another concern',
              'Include something else you would like to research.',
            ),
          ]),
          if (hasFollowUp)
            div(classes: 'bdj-followup', [
              label([
                Component.text(
                  _bdjDecision == 'refine'
                      ? 'How would you change the objective?'
                      : 'What else would you like to research?',
                ),
              ]),
              textarea(
                const [],
                rows: 3,
                placeholder: _bdjDecision == 'refine'
                    ? 'Example: Focus on office workers within walking '
                          'distance of the property…'
                    : 'Example: Will customers use delivery services in '
                          'this area?',
                attributes: const {
                  'maxlength': '600',
                  'aria-label': 'Follow-up details',
                },
                onInput: (value) => _bdjDetails = value,
              ),
              small([
                Component.text(
                  'Use simple wording that describes what you want to learn.',
                ),
              ]),
            ]),
          if (stage.isUnavailable && stage.unavailableReason != null)
            div(classes: 'notice notice-warn', [
              Component.text(stage.unavailableReason!),
            ]),
          div(classes: 'bdj-decision-foot', [
            div(classes: 'bdj-save-status${_bdjStatusError ? ' error' : ''}', [
              Component.text(statusText),
            ]),
            ActionButton(
              _busy ? 'Saving…' : 'Save decision',
              icon: 'save',
              onClick: canDecide ? () => _saveBdjDecision(record, stage) : null,
            ),
          ]),
        ]),
      ]);
    },
  );

  /// One radio-style decision card. Clicking stores the decision in component
  /// state; nothing is recorded until "Save decision" is pressed.
  Component _bdjChoice(
    AssessmentRecord record,
    AssessmentStage stage,
    String value,
    String icon,
    String title,
    String detail,
  ) {
    final canDecide = !stage.isComplete && !stage.isUnavailable && !_busy;
    final checked = _bdjDecision == value;
    return label(classes: 'bdj-choice${canDecide ? '' : ' is-disabled'}', [
      input(
        attributes: {
          'type': 'radio',
          'name': 'bdj-decision',
          'value': value,
          // Jaspr reflects `checked` only from the literal 'true'.
          if (checked) 'checked': 'true',
          if (!canDecide) 'disabled': '',
        },
        events: events(
          onClick: canDecide
              ? () => setState(() {
                  _bdjDecision = value;
                  _bdjStatus = null;
                  _bdjStatusError = false;
                })
              : null,
        ),
      ),
      span(classes: 'bdj-choice-icon', [Icon(icon, size: 'sm')]),
      span(classes: 'bdj-choice-text', [
        Component.text(title),
        small([Component.text(detail)]),
      ]),
    ]);
  }

  /// The proposed objective, composed honestly from the findings the user
  /// marked for research — no model output and no invented claim.
  String _bdjObjectiveText(EvidencePayload? payload) {
    final selected = [
      for (final group in payload?.groups ?? const <EvidenceGroup>[])
        for (final metric in group.metrics)
          if (_bdjSelected.contains(metric.key)) metric.label,
    ];
    if (selected.isEmpty) {
      return 'Select findings on the left to shape the proposed research '
          'objective.';
    }
    const maxListed = 3;
    final listed = selected.take(maxListed).join(', ');
    final more = selected.length > maxListed
        ? ' and ${selected.length - maxListed} more'
        : '';
    return 'Assess $listed$more around the property, based on the findings '
        'you marked for research.';
  }

  /// Validates the step-3 decision and records it **for this session only**.
  ///
  /// No branch writes a stage. The decision is the entrepreneur's own record of
  /// what they want researched; stage 3's completeness belongs to its completion
  /// contract, so this method cannot advance the bar and does not claim to.
  void _saveBdjDecision(AssessmentRecord record, AssessmentStage stage) {
    if (_bdjSelected.isEmpty) {
      setState(() {
        _bdjStatus = 'Select at least one finding for research.';
        _bdjStatusError = true;
      });
      return;
    }
    final hasFollowUp = _bdjDecision == 'refine' || _bdjDecision == 'add';
    if (hasFollowUp && _bdjDetails.trim().isEmpty) {
      setState(() {
        _bdjStatus = 'Please add a few details before saving.';
        _bdjStatusError = true;
      });
      return;
    }
    if (_bdjDecision == 'confirm') {
      // Deliberately **not** a stage write. Stage 3 is COMPLETE only when the
      // `sitewise-stage3-completion` verdict says so; the old call here wrote
      // `location_evidence_at`, which `assessment_progress.evaluate()` never
      // reads for stage 3, so the request succeeded and the bar never moved.
      // The decision is kept for the session and the copy says exactly that.
      setState(() {
        _bdjStatus =
            'Objective kept for this session. Stage 3 is completed by its own '
            'completion contract, not by this decision — open the stage to see '
            'what it is still waiting for.';
        _bdjStatusError = false;
      });
      return;
    }
    setState(() {
      _bdjStatus =
          'Noted for this session. Continue to '
          '${stageLabels['ai_explanation']} to review the research questions.';
      _bdjStatusError = false;
    });
  }

  // ------------------------------------ step 4: research question review

  /// Step 4 in the reference's layout: customer-research question candidates,
  /// grouped by how well Step 3's measured evidence supports them, each with an
  /// approve / reject decision, beside the review progress, the derived
  /// research objective and the Step 3 evidence context.
  ///
  /// The candidates are **derived** from the business preferences saved in
  /// Step 2 and from the measured evidence of Step 3. The production API has no
  /// question-generator endpoint (the M2/BDJ generator is governance-gated), so
  /// nothing here is presented as a model output and nothing is persisted.
  // ignore: unused_element
  List<Component> _reviewStep(
    AssessmentRecord record,
    AssessmentStage stage,
  ) => [
    _stepHeading(
      kicker: 'Step 4 of 5',
      title: stageHeading('ai_explanation'),
      icon: 'fact_check',
      description:
          'Review the suggested questions, check how well they match your '
          'research objective, and decide which to include.',
    ),
    FutureBuilder<ApiResult<EvidencePayload>>(
      future: _evidence(record.propertyId),
      builder: (context, snapshot) {
        // Relevance is decided by which themes Step 3 measured, so the list
        // is only rendered once the evidence read has settled — otherwise
        // every candidate would flash as "low" while it loads.
        if (snapshot.connectionState != ConnectionState.done) {
          return section(classes: 'panel asw-inline', [
            div(classes: 'panel__body stack stack--md', [
              Skeleton(variant: 'row', count: 5),
            ]),
          ]);
        }
        final payload = snapshot.data?.ok == true ? snapshot.data!.value : null;
        final evidence = payload != null && payload.available ? payload : null;
        final candidates = _reviewCandidates(record, evidence);
        final decided = candidates
            .where((item) => _reviewDecisions.containsKey(item.id))
            .length;
        final approved = candidates
            .where((item) => _reviewDecisions[item.id] == 'approve')
            .length;
        final rejected = candidates
            .where((item) => _reviewDecisions[item.id] == 'reject')
            .length;
        final pending = candidates.length - approved - rejected;
        final visible = _reviewFilter == 'decided'
            ? candidates
                  .where((item) => _reviewDecisions.containsKey(item.id))
                  .toList()
            : candidates;

        return div(classes: 'asw-rqr', [
          div(classes: 'asw-rqr__main', [
            div(classes: 'asw-rqr__tabsbar', [
              div(classes: 'asw-rqr__tabs', [
                _reviewTab('Question candidates', candidates.length, 'all'),
                _reviewTab('Decided', decided, 'decided'),
              ]),
              button(
                classes: 'asw-rqr__add',
                attributes: {
                  'type': 'button',
                  'aria-expanded': _reviewAddOpen ? 'true' : 'false',
                  'aria-controls': 'asw-rqr-addform',
                },
                events: events(
                  onClick: () => setState(() {
                    _reviewAddOpen = !_reviewAddOpen;
                    _reviewAddError = null;
                  }),
                ),
                [Icon('add', size: 'sm'), Component.text('Add a question')],
              ),
            ]),
            if (_reviewAddOpen) _reviewAddForm(),
            if (visible.isEmpty)
              div(classes: 'asw-rqr__empty', [
                Component.text(
                  _reviewFilter == 'decided'
                      ? 'No reviewed questions yet. Choose '
                            '“Question candidates” to make a decision.'
                      : 'No question candidates yet. Save your business '
                            'preferences in Step 2 to derive them.',
                ),
              ])
            else
              div(classes: 'asw-rqr__groups', [
                for (final group in const ['high', 'low', 'custom'])
                  ..._reviewGroup(
                    group,
                    visible.where((item) => item.group == group).toList(),
                  ),
              ]),
            div(classes: 'asw-rqr__actions', [
              ActionButton(
                'Back to Step 3',
                variant: 'secondary',
                icon: 'arrow_back',
                onClick: () => _openCheckpoint('location_evidence'),
              ),
              div(classes: 'asw-rqr__actionright', [
                if (pending > 0)
                  span(
                    classes: 'asw-rqr__status',
                    attributes: const {'aria-live': 'polite'},
                    [Component.text('$pending still to decide')],
                  ),
                ActionButton(
                  'Continue to Step 5',
                  icon: 'arrow_forward',
                  onClick: () => _openCheckpoint('assessment_report'),
                ),
              ]),
            ]),
            p(classes: 'asw-rqr__footnote', [
              Component.text(
                'Questions are derived from the business preferences you '
                'saved in Step 2. “Relevance” marks whether Step 3 '
                'measured evidence for the same theme — it is a coverage '
                'hint, not a model score. Decisions stay in this session '
                'and are not written to your assessment.',
              ),
            ]),
          ]),
          aside(classes: 'asw-rqr__aside', [
            section(classes: 'asw-rqr__box', [
              h3(classes: 'asw-rqr__boxhead', [
                Icon('monitoring', size: 'sm'),
                Component.text('Review progress'),
              ]),
              div(classes: 'asw-rqr__kvs', [
                _reviewKv('Total candidates', '${candidates.length}'),
                _reviewKv('Approved', '$approved', mark: '✓', tone: 'ok'),
                _reviewKv('Rejected', '$rejected', mark: '×', tone: 'bad'),
                _reviewKv(
                  'Pending decision',
                  '$pending',
                  mark: '○',
                  tone: 'wait',
                ),
              ]),
              div(
                classes: 'asw-rqr__track',
                attributes: {
                  'role': 'progressbar',
                  'aria-valuemin': '0',
                  'aria-valuemax': '100',
                  'aria-valuenow': candidates.isEmpty
                      ? '0'
                      : '${(100 * decided / candidates.length).round()}',
                  'aria-label': 'Questions reviewed',
                },
                [
                  div(
                    classes: 'asw-rqr__fill',
                    styles: Styles(
                      width: Unit.percent(
                        candidates.isEmpty
                            ? 0
                            : 100 * decided / candidates.length,
                      ),
                    ),
                    const [],
                  ),
                ],
              ),
            ]),
            section(classes: 'asw-rqr__box', [
              h3(classes: 'asw-rqr__boxhead', [
                Icon('target', size: 'sm'),
                Component.text('Research objective'),
                span(classes: 'asw-rqr__ro', [Component.text('Read only')]),
              ]),
              p(classes: 'asw-rqr__objective', [
                Component.text(_reviewObjective(record)),
              ]),
            ]),
            section(classes: 'asw-rqr__box', [
              h3(classes: 'asw-rqr__boxhead', [
                Icon('description', size: 'sm'),
                Component.text('Findings & context'),
              ]),
              p(classes: 'asw-rqr__aside-label', [
                Component.text('From Step 3'),
              ]),
              ul(classes: 'asw-rqr__context', [
                for (final line in _reviewContext(evidence))
                  li([Component.text(line)]),
              ]),
              div(classes: 'asw-rqr__boxfoot', [
                ActionLink(
                  'Open the full analysis',
                  href:
                      '/entrepreneur/explanation?property=${Uri.encodeComponent(record.propertyId)}',
                  variant: 'ghost',
                ),
              ]),
            ]),
          ]),
        ]);
      },
    ),
  ];

  Component _reviewTab(String label, int count, String value) => button(
    classes: 'asw-rqr__tab${_reviewFilter == value ? ' is-active' : ''}',
    attributes: {
      'type': 'button',
      'aria-pressed': _reviewFilter == value ? 'true' : 'false',
    },
    events: events(onClick: () => setState(() => _reviewFilter = value)),
    [
      Component.text(label),
      span(classes: 'asw-rqr__tabcount', [Component.text('$count')]),
    ],
  );

  List<Component> _reviewGroup(String group, List<_ReviewCandidate> items) {
    if (items.isEmpty) return const [];
    final (icon, title, description) = switch (group) {
      'high' => (
        'check_circle',
        'High relevance',
        'Strongly aligned with the research objective and business context.',
      ),
      'low' => (
        'warning',
        'Low relevance',
        'Partially related or useful for exploration. Decide whether to '
            'include.',
      ),
      _ => (
        'add_circle',
        'Added by you',
        'Your suggested questions for potential customer research.',
      ),
    };
    return [
      section(classes: 'asw-rqr__group asw-rqr__group--$group', [
        div(classes: 'asw-rqr__grouphead', [
          Icon(icon, size: 'sm'),
          strong([Component.text('$title (${items.length})')]),
          span(classes: 'asw-rqr__groupdesc', [Component.text(description)]),
        ]),
        for (final item in items) _reviewCandidateRow(item),
      ]),
    ];
  }

  Component _reviewCandidateRow(_ReviewCandidate candidate) {
    final decision = _reviewDecisions[candidate.id];
    final expanded =
        _reviewExpanded[candidate.id] ?? (candidate.group == 'high');
    final relevance = switch (candidate.group) {
      'high' => 'High',
      'low' => 'Low',
      _ => 'Added',
    };
    return article(classes: 'asw-rqr__cand', [
      div(classes: 'asw-rqr__candtop', [
        div(classes: 'asw-rqr__info', [
          div(classes: 'asw-rqr__titleline', [
            span(classes: 'asw-rqr__id', [Component.text(candidate.id)]),
            h4(classes: 'asw-rqr__q', [Component.text(candidate.question)]),
          ]),
          div(classes: 'asw-rqr__meta', [
            span(classes: 'asw-rqr__rel asw-rqr__rel--${candidate.group}', [
              Component.text('Relevance: $relevance'),
            ]),
            span(classes: 'asw-rqr__metaitem', [
              Component.text('Source: ${candidate.source}'),
            ]),
            span(classes: 'asw-rqr__metaitem', [
              Component.text('Version: ${candidate.version}'),
            ]),
          ]),
          if (expanded)
            div(classes: 'asw-rqr__notes', [
              div(classes: 'asw-rqr__note asw-rqr__note--good', [
                h5([
                  Icon('verified', size: 'sm'),
                  Component.text(
                    candidate.group == 'custom'
                        ? 'Why this question matters'
                        : 'Key strengths',
                  ),
                ]),
                ul([
                  for (final line in candidate.strengths)
                    li([Component.text(line)]),
                ]),
              ]),
              div(classes: 'asw-rqr__note', [
                h5([
                  Icon('info', size: 'sm'),
                  Component.text('Evidence / context'),
                ]),
                ul([
                  for (final line in candidate.evidence)
                    li([Component.text(line)]),
                ]),
              ]),
            ]),
          button(
            classes: 'asw-rqr__toggle',
            attributes: {
              'type': 'button',
              'aria-expanded': expanded ? 'true' : 'false',
            },
            events: events(
              onClick: () =>
                  setState(() => _reviewExpanded[candidate.id] = !expanded),
            ),
            [
              Component.text(expanded ? 'Hide reasoning' : 'View reasoning'),
              Icon(expanded ? 'expand_less' : 'expand_more', size: 'sm'),
            ],
          ),
        ]),
        div(
          classes: 'asw-rqr__decision',
          attributes: {'role': 'group', 'aria-label': 'Decision'},
          [
            span(classes: 'asw-rqr__decisiontitle', [
              Component.text('Your decision '),
              span([Component.text('*')]),
            ]),
            _reviewDecision(candidate, 'approve', 'Approve', 'check_circle'),
            _reviewDecision(candidate, 'reject', 'Reject', 'cancel'),
            if (decision != null)
              button(
                classes: 'asw-rqr__undo',
                attributes: const {'type': 'button'},
                events: events(
                  onClick: () =>
                      setState(() => _reviewDecisions.remove(candidate.id)),
                ),
                [Component.text('Undo decision')],
              ),
          ],
        ),
      ]),
    ]);
  }

  Component _reviewDecision(
    _ReviewCandidate candidate,
    String value,
    String caption,
    String icon,
  ) {
    final on = _reviewDecisions[candidate.id] == value;
    return label(classes: 'asw-rqr__decopt is-$value${on ? ' is-on' : ''}', [
      input(
        type: InputType.radio,
        name: 'aswReview${candidate.id}',
        checked: on,
        events: events(
          onChange: (_) =>
              setState(() => _reviewDecisions[candidate.id] = value),
        ),
      ),
      Icon(icon, size: 'sm'),
      Component.text(caption),
    ]);
  }

  Component _reviewKv(
    String label,
    String value, {
    String? mark,
    String tone = '',
  }) => div(classes: 'asw-rqr__kv', [
    span(classes: 'asw-rqr__kvlabel', [
      if (mark != null)
        span(classes: 'asw-rqr__mark asw-rqr__mark--$tone', [
          Component.text(mark),
        ]),
      Component.text(label),
    ]),
    strong([Component.text(value)]),
  ]);

  Component _reviewAddForm() => div(
    classes: 'asw-rqr__addform',
    attributes: const {'id': 'asw-rqr-addform'},
    [
      h3([Component.text('Add your own question')]),
      p([
        Component.text(
          'Include something you would like to ask potential customers.',
        ),
      ]),
      label([
        Component.text('Research question '),
        span(classes: 'asw-rqr__req', [Component.text('*')]),
      ]),
      textarea(
        const [],
        rows: 3,
        placeholder:
            'e.g. How often would you visit a café near this location?',
        attributes: const {
          'maxlength': '240',
          'aria-label': 'Research question',
        },
        onInput: (value) => _reviewDraftQuestion = value,
      ),
      label([
        Component.text('Reason for asking '),
        span(classes: 'asw-rqr__optional', [Component.text('(optional)')]),
      ]),
      textarea(
        const [],
        rows: 2,
        placeholder: 'What do you hope to learn from the answers?',
        attributes: const {
          'maxlength': '400',
          'aria-label': 'Reason for asking',
        },
        onInput: (value) => _reviewDraftContext = value,
      ),
      if (_reviewAddError != null)
        p(classes: 'asw-rqr__adderror', [Component.text(_reviewAddError!)]),
      div(classes: 'asw-rqr__addactions', [
        ActionButton(
          'Cancel',
          variant: 'secondary',
          onClick: () => setState(() {
            _reviewAddOpen = false;
            _reviewDraftQuestion = '';
            _reviewDraftContext = '';
            _reviewAddError = null;
          }),
        ),
        ActionButton('Add question', onClick: _addReviewQuestion),
      ]),
    ],
  );

  void _addReviewQuestion() {
    final question = _reviewDraftQuestion.trim();
    if (question.length < 8) {
      setState(() => _reviewAddError = 'Please enter a complete question.');
      return;
    }
    setState(() {
      _reviewCustom.add((
        question: question,
        context: _reviewDraftContext.trim(),
      ));
      _reviewAddOpen = false;
      _reviewDraftQuestion = '';
      _reviewDraftContext = '';
      _reviewAddError = null;
      _reviewFilter = 'all';
    });
  }

  /// The candidates shown in step 4, derived deterministically from the saved
  /// requirements and the measured evidence. Order follows the questionnaire so
  /// an id stays attached to the same question across rebuilds.
  List<_ReviewCandidate> _reviewCandidates(
    AssessmentRecord record,
    EvidencePayload? evidence,
  ) {
    final stored = record.requirements ?? const <String, dynamic>{};
    final backed = <String>{
      if (evidence != null)
        for (final group in evidence.groups)
          if (group.availableCount > 0) group.key,
    };
    final stamp = _reviewVersionStamp(record);
    final concept = _answerText(stored, 'fnb_concept');
    final customers = _answerText(stored, 'target_customers');
    final service = _answerText(stored, 'service_model');
    final priority = _answerText(stored, 'recommendation_priority');
    final space = _answerText(stored, 'space_size_preference');
    final conceptName = (concept ?? 'business').toLowerCase();
    var counter = 0;
    String nextId() => 'Q-${(++counter).toString().padLeft(2, '0')}';

    final candidates = <_ReviewCandidate>[];

    if (concept != null) {
      final competitors = _reviewMetric(evidence, 'fnb_competitors_1000m');
      candidates.add(
        _ReviewCandidate(
          id: nextId(),
          group: backed.contains('competitor_pressure') ? 'high' : 'low',
          question:
              'How interested would you be in a $conceptName near this '
              'location?',
          source: 'Your answers',
          version: stamp,
          strengths: [
            'Asks directly about the $conceptName you plan to open.',
            'Simple wording that a customer can answer without explanation.',
          ],
          evidence: [
            'From Step 2: business type is ${concept.toLowerCase()}.',
            if (competitors != null)
              'From Step 3: ${competitors.label} — '
                  '${_metricValue(competitors)}.',
          ],
        ),
      );
    }

    if (customers != null) {
      final population = _reviewMetric(evidence, 'pop_total_1km');
      candidates.add(
        _ReviewCandidate(
          id: nextId(),
          group: backed.contains('catchment_demand') ? 'high' : 'low',
          question:
              'How often would ${customers.toLowerCase()} visit a '
              '$conceptName within walking distance?',
          source: 'Your answers',
          version: stamp,
          strengths: [
            'Checks whether the customer groups you named actually visit this '
                'area.',
            'Matches your stated target customers '
                '(${customers.toLowerCase()}).',
          ],
          evidence: [
            'From Step 2: target customers are ${customers.toLowerCase()}.',
            if (population != null)
              'From Step 3: ${population.label} — '
                  '${_metricValue(population)}.',
          ],
        ),
      );
    }

    if (priority != null) {
      final theme = switch (stored['recommendation_priority']) {
        'high_nearby_population' => 'catchment_demand',
        'easy_customer_accessibility' => 'accessibility',
        'active_commercial_surroundings' => 'competitor_pressure',
        _ => null,
      };
      final support = theme == null
          ? null
          : _reviewGroupMetric(evidence, theme);
      candidates.add(
        _ReviewCandidate(
          id: nextId(),
          group: theme != null && backed.contains(theme) ? 'high' : 'low',
          question:
              'What matters most to you when choosing a $conceptName nearby?',
          source: 'Your answers',
          version: stamp,
          strengths: [
            'Tests whether customers share the priority you set '
                '(${priority.toLowerCase()}).',
          ],
          evidence: [
            'From Step 2: choosing priority is ${priority.toLowerCase()}.',
            if (support != null)
              'From Step 3: ${support.label} — ${_metricValue(support)}.'
            else
              'No Step 3 metric covers this priority, so the answer stays '
                  'qualitative.',
          ],
        ),
      );
    }

    if (service != null) {
      candidates.add(
        _ReviewCandidate(
          id: nextId(),
          group: 'low',
          question:
              'How would you prefer to buy from a $conceptName — dine in, '
              'takeaway or delivery?',
          source: 'Your answers',
          version: stamp,
          strengths: [
            'Shows whether your planned ${service.toLowerCase()} format '
                'matches how customers actually buy.',
          ],
          evidence: [
            'From Step 2: service model is ${service.toLowerCase()}.',
            'Step 3 measures catchment and access, not service format, so '
                'treat the answer as qualitative.',
          ],
        ),
      );
    }

    if (space != null) {
      candidates.add(
        _ReviewCandidate(
          id: nextId(),
          group: 'low',
          question:
              'What size of seating area would you expect in a '
              '$conceptName?',
          source: 'Your answers',
          version: stamp,
          strengths: [
            'Keeps the question about comfort rather than floor area.',
          ],
          evidence: [
            'From Step 2: space size preference is ${space.toLowerCase()}.',
            'Customers rarely judge floor area in square feet, so this is '
                'exploratory.',
          ],
        ),
      );
    }

    for (final custom in _reviewCustom) {
      candidates.add(
        _ReviewCandidate(
          id: nextId(),
          group: 'custom',
          question: custom.question,
          source: 'You',
          version: 'Added in this session',
          strengths: [
            custom.context.isEmpty
                ? 'A question you want to explore with potential customers.'
                : custom.context,
          ],
          evidence: ['Added by you for customer research.'],
        ),
      );
    }

    return candidates;
  }

  /// The one-sentence objective shown in the aside, derived from the answers.
  String _reviewObjective(AssessmentRecord record) {
    final stored = record.requirements ?? const <String, dynamic>{};
    final concept = _answerText(stored, 'fnb_concept');
    final customers = _answerText(stored, 'target_customers');
    if (concept == null) {
      return 'Choose your business preferences in Step 2 to build a research '
          'objective.';
    }
    if (customers != null) {
      return 'Assess interest in the ${concept.toLowerCase()} you plan to '
          'open and whether ${customers.toLowerCase()} would visit this '
          'location.';
    }
    return 'Assess interest in the ${concept.toLowerCase()} you plan to open '
        'at this location.';
  }

  /// The measured evidence Step 3 established, as context bullets.
  List<String> _reviewContext(EvidencePayload? evidence) {
    if (evidence == null) {
      return ['Step 3 has no measured evidence for this property yet.'];
    }
    final metrics = [
      for (final group in evidence.groups)
        for (final metric in group.metrics)
          if (metric.isAvailable) metric,
    ].take(4).toList();
    if (metrics.isEmpty) {
      return ['Step 3 has no measured evidence for this property yet.'];
    }
    return [
      for (final (index, metric) in metrics.indexed)
        'F${(index + 1).toString().padLeft(2, '0')} — ${metric.label}: '
            '${_metricValue(metric)}',
    ];
  }

  static String _reviewVersionStamp(AssessmentRecord record) {
    final iso = record.updatedAt ?? '';
    final date = iso.length >= 10 ? iso.substring(0, 10) : '';
    final version = 'v${record.requirementsVersion}';
    return date.isEmpty ? version : '$version ($date)';
  }

  static EvidenceMetric? _reviewMetric(EvidencePayload? payload, String key) {
    if (payload == null) return null;
    for (final group in payload.groups) {
      for (final metric in group.metrics) {
        if (metric.key == key && metric.isAvailable) return metric;
      }
    }
    return null;
  }

  static EvidenceMetric? _reviewGroupMetric(
    EvidencePayload? payload,
    String groupKey,
  ) {
    if (payload == null) return null;
    for (final group in payload.groups) {
      if (group.key != groupKey) continue;
      for (final metric in group.metrics) {
        if (metric.isAvailable) return metric;
      }
    }
    return null;
  }

  /// A stored requirement rendered with the questionnaire's own option labels.
  String? _answerText(Map<String, dynamic> stored, String id) {
    final raw = stored[id];
    if (raw == null) return null;
    final question = _questions.firstWhere((item) => item.id == id);
    if (raw is List) {
      final parts = [for (final item in raw) _optionCaption(question, '$item')];
      return parts.isEmpty ? null : parts.join(', ');
    }
    final text = _optionCaption(question, '$raw');
    return text.isEmpty ? null : text;
  }

  String _optionCaption(
    ({
      String id,
      String prompt,
      String help,
      String kind,
      List<(String, String)> options,
    })
    q,
    String token,
  ) {
    for (final (value, caption) in q.options) {
      if (value == token) return caption;
    }
    return token.replaceAll('_', ' ');
  }

  // ------------------------------------------------------- step 5: report view

  /// Step 5 is the **checkpoint**, not the document (user correction: the final
  /// report applies to "View report" only). It states what the report contains
  /// and what is still missing, then hands over to the assembled report — which
  /// opens in place via [_openReport] and comes back here on Back.
  /// Step 5 body: the composed questionnaire.
  ///
  /// The component retrieves the document itself, because composition is bound
  /// to the M2 revision *and* the current confirmation, and only the M2 service
  /// can answer whether the pair is still current. Passing a pre-fetched list
  /// from here is what previously left `rows` permanently empty.
  List<Component> _reportStep(AssessmentRecord record, AssessmentStage stage) {
    // No heading here: the component renders its own, using the same
    // `stageHeading('assessment_report')` name. Adding one above it printed
    // "Step 5 of 5" twice on one screen.
    return [
      CustomerQuestionnaireStep5(
        assessmentId: record.assessmentId,
        onBack: () => _openCheckpoint('ai_explanation'),
        busy: _busy,
      ),
    ];
  }

  /// The standalone report route before its record resolves.
  ///
  /// Two states only: still reading, or the read failed. A failure is stated
  /// with the server's own message rather than an empty document, because a
  /// report page that renders its nine sections over a missing record would be
  /// claiming evidence it never read.
  Component _standaloneReportShell() {
    final error = _reportByIdError;
    if (error != null) {
      return _shell(
        title: 'Assessment report',
        eyebrow: 'Entrepreneur workspace',
        leaf: 'Assessment report',
        subtitle: 'This report could not be opened.',
        actions: [
          ActionLink(
            'Back to reports',
            href: '/entrepreneur/reports',
            variant: 'secondary',
          ),
        ],
        child: EmptyState(
          title: 'The report could not be opened',
          body: error,
          action: ActionButton(
            'Try again',
            onClick: () => setState(() {
              _reportByIdError = null;
              _openReportById();
            }),
          ),
        ),
      );
    }
    return _shell(
      title: 'Assessment report',
      eyebrow: 'Entrepreneur workspace',
      leaf: 'Assessment report',
      subtitle: 'Loading the assessment…',
      child: div(classes: 'stack stack--md', [
        Skeleton(variant: 'title'),
        Skeleton(variant: 'block', count: 3),
      ]),
    );
  }

  /// The assembled report document, opened in place from "View report".
  ///
  /// It replaces the tab's content (no navigation) and returns to whatever
  /// opened it when Back is pressed — the entry page or this checkpoint.
  Component _reportDocument(
    AssessmentRecord record, {
    bool standalone = false,
  }) {
    final property = record.property;
    // On the standalone route the document *is* the page. Wrapping it in the
    // workspace shell prints a second header above the report's own chrome
    // ("Sitewise · Assessment report" with Print / Save PDF), so the reader
    // sees the same title twice and two different Back links. In place, the
    // shell is what makes Back work, so it stays.
    if (standalone) return _reportBody(record, standalone: true);
    return _shell(
      title: 'Assessment report',
      eyebrow: 'Entrepreneur workspace',
      leaf: 'Assessment report',
      subtitle: property == null
          ? 'Property ${record.propertyId}'
          : '${property.title} · ${property.address}, ${property.city}',
      actions: [
        ActionButton(
          'Back',
          variant: 'secondary',
          icon: 'arrow_back',
          onClick: _closeReport,
        ),
        ActionLink(
          'Assessment History',
          href: '/entrepreneur/assessments/history',
          variant: 'secondary',
        ),
      ],
      child: _reportBody(record, standalone: false),
    );
  }

  /// The report's own read + document, without the page chrome around it.
  Component _reportBody(
    AssessmentRecord record, {
    required bool standalone,
  }) => FutureBuilder<_ReportBundle>(
    future: _report(record),
    builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return div(classes: 'stack stack--md', [
          Skeleton(variant: 'title'),
          Skeleton(variant: 'block', count: 3),
        ]);
      }
      final bundle = snapshot.data;
      final result = bundle?.report;
      final payload = result?.ok == true ? result!.value : null;
      if (payload == null) {
        return section(classes: 'panel asw-inline', [
          _panelHead(icon: 'description', title: 'Assessment report'),
          div(classes: 'panel__body', [
            EmptyState(
              title: 'The report could not be assembled',
              body:
                  result?.failure?.message ??
                  'The report service returned no readable payload.',
              action: ActionButton(
                'Try again',
                onClick: () => setState(() => _reportFuture = null),
              ),
            ),
          ]),
        ]);
      }
      return AssessmentReportView(
        report: payload,
        record: record,
        // Legacy in-memory review candidates have no verified provenance.
        register: const [],
        decisions: const {},
        scope: _reportScope(record),
        objective: _reviewObjective(record),
        extraQuestions: const [],
        // Development-only: the synthetic Q01 demonstration appears in this
        // same report, in the questionnaire section beside R03. `null` in
        // every production build, because the gate is a compile-time
        // constant that defaults to false. It grants no admission — the
        // section it renders stays HELD and non-reportable.
        // Round 25: the hardcoded demonstration fixtures are no longer
        // mounted. The report now reads the persisted questionnaire
        // snapshots through `chartPreviews` below, so showing a second,
        // fabricated 40-respondent Q01 distribution beside a real
        // 142-respondent measurement would print two denominators for one
        // question and invite the reader to confuse them. The fixture code
        // and its tests remain in the tree; only the live mount is gone.
        q01Preview: null,
        // Development-only: the real EE-01 measurement readback for R03.
        // Same compile-time gate as the Q01 preview, and independently
        // `null` when the fixture is not a held, non-disclosing payload.
        //
        // Passing it does not draw it. The report binds a readback to the
        // assessment named in its provenance, and this fixture belongs to
        // the FC4-D synthetic assessment — so on a workspace assessment it
        // is dropped and R03 keeps its held state. There is no live
        // campaign→assessment binding to read here yet; see
        // RT_E2E_01_SOURCE_TRACEABILITY.md.
        // Same reasoning as `q01Preview`: this fixture belonged to the
        // FC4-D synthetic assessment and was dropped on a workspace
        // assessment anyway. The live readback below replaces it.
        measurementChart: null,
        // Round 24, Gate 5: the live synthetic chart preview, read from the
        // server for this assessment's own campaign. `null` in every
        // production build — the gate is compile-time and the request is
        // never issued. It is rendered below the held section, never
        // instead of it, and its slots stay `HELD` / not reportable.
        chartPreviews: bundle?.chartPreviews,
        // The fixed-question register for section 05: thirteen rows in
        // instrument order, each carrying its own measurement state. The
        // server attaches a spec only when its synthetic-preview switch is
        // on, so this parameter widens what is *described* — never what is
        // authorized. Every row's admission block stays `HELD`.
        questionCharts: bundle?.questionCharts,
        onRefreshReport: () => setState(() {
          _reportFuture = null;
          _objectiveExecutionMessage = null;
        }),
        onPrepareObjectiveExplanation: () =>
            _prepareObjectiveExplanation(record),
        objectiveExecutionMessage: _objectiveExecutionMessage,
        // RP-13: the confirmed business description this assessment is
        // bound to. `null` when the read failed, which leaves section 02 in
        // its declared/held state rather than inventing a description.
        businessDescription: bundle?.business,
        // CP-RPT-10: the server's own nine-section composition. It decides
        // each section's availability from the A10 contract, the
        // measurement association and the confirmed description, so the
        // coverage the reader sees is the backend's answer rather than the
        // view's guess. `null` when the read failed: the view then keeps its
        // own section list and says the composition could not be read.
        composition: bundle?.composition,
        // EX-04: the explanation the report may render. `null` when the read
        // failed or the module is available (no per-item read exists yet), in
        // which case the report renders no explanation card at all.
        explanation: bundle?.explanation,
        backLabel: standalone ? 'Back to reports' : 'Back to assessment',
        // In place, Back clears the record and returns to the checkpoint.
        // The standalone route has nothing behind it — clearing the record
        // there would re-resolve the same id and re-open the same document —
        // so it names a destination and the control renders as a link.
        backHref: standalone ? '/entrepreneur/reports' : null,
        onBack: _closeReport,
      );
    },
  );

  /// The declared business as label/value pairs for the report's business
  /// description. Values come from the saved requirements through the
  /// questionnaire's own option captions, so the report and Step 2 cannot
  /// describe the same answer two different ways.
  List<(String, String)> _reportScope(AssessmentRecord record) {
    final stored = record.requirements ?? const <String, dynamic>{};
    final rows = <(String, String)>[];
    for (final key in const [
      'fnb_concept',
      'service_model',
      'target_customers',
      'recommendation_priority',
      'space_size_preference',
    ]) {
      final value = _answerText(stored, key);
      if (value == null || value.isEmpty) continue;
      rows.add((_questionNavLabels[key] ?? key, value));
    }
    final budget = stored['max_monthly_rent_myr'] ?? stored['max_budget_rm'];
    if (budget != null) rows.add(('Rental ceiling', 'RM $budget/month'));
    final area = stored['min_floor_area_sqft'] ?? stored['min_size_sqft'];
    if (area != null) rows.add(('Minimum floor area', '$area sq ft'));
    final access = stored['customer_access_mode'];
    if (access is String && access.isNotEmpty) {
      rows.add(('Customer access', access.replaceAll('_', ' ')));
    }
    return rows;
  }

  // --------------------------------------------------------------- step footer

  /// The reference's step footer: back to the previous checkpoint, forward to
  /// the next. Navigation only — completion is always an explicit decision.
  // ignore: unused_element
  Component _stepFooter(AssessmentRecord record, AssessmentStage selected) {
    final index = record.stages.indexWhere(
      (stage) => stage.key == selected.key,
    );
    final previous = index > 0 ? record.stages[index - 1] : null;
    final next = index >= 0 && index < record.stages.length - 1
        ? record.stages[index + 1]
        : null;
    return div(classes: 'asw-stepactions', [
      if (previous != null)
        ActionButton(
          'Back to '
          '${AssessmentJourneyStepper.displayLabel(previous.key, previous.title)}',
          variant: 'secondary',
          onClick: () => _openCheckpoint(previous.key),
        ),
      if (next != null)
        ActionButton(
          'Continue to '
          '${AssessmentJourneyStepper.displayLabel(next.key, next.title)}',
          icon: 'arrow_forward',
          onClick: () => _openCheckpoint(next.key),
        ),
    ]);
  }

  /// A measured metric rendered with its unit, e.g. "31,366 people".
  static String _metricValue(EvidenceMetric metric) {
    final value = metric.value;
    if (value == null) return 'Not measured';
    final text = value == value.roundToDouble()
        ? value.toStringAsFixed(0)
        : value.toStringAsFixed(1);
    final grouped = text.replaceAllMapped(
      RegExp(r'(\d)(?=(\d{3})+(?!\d))'),
      (match) => '${match[1]},',
    );
    final unit = metric.unit.trim();
    if (unit.isEmpty) return grouped;
    if (unit == 'count') return grouped;
    if (unit == 'RM/month') return 'RM $grouped/month';
    if (unit == 'm') {
      final metres = value;
      return metres >= 995
          ? '${(metres / 1000).toStringAsFixed(1)} km'
          : '$grouped m';
    }
    return '$grouped $unit';
  }

  Component _crumbs({String? leaf}) {
    // The listing is the trail's end: Home › Assessments. The workspace adds
    // the checkpoint leaf, and its "Assessments" hop returns in place (no
    // navigation) when the workspace was opened from the listing; from a
    // `?id=` URL it stays a normal link.
    if (_activePropertyId.isEmpty) {
      return nav(classes: 'crumbs', [
        AppLink(
          to: '/entrepreneur',
          classes: 'crumbs__item crumbs__link',
          children: [Component.text('Home')],
        ),
        span(classes: 'crumbs__sep', [Component.text('›')]),
        span(classes: 'crumbs__item crumbs__item--current', [
          Component.text('Assessments'),
        ]),
      ]);
    }
    final assessments = _openedInPlace
        ? button(
            classes: 'crumbs__item crumbs__link',
            attributes: const {'type': 'button'},
            events: events(onClick: _closeAssessment),
            [Component.text('Assessments')],
          )
        : AppLink(
                to: '/entrepreneur/assessments',
                classes: 'crumbs__item crumbs__link',
                children: [Component.text('Assessments')],
              )
              as Component;
    return nav(classes: 'crumbs', [
      AppLink(
        to: '/entrepreneur',
        classes: 'crumbs__item crumbs__link',
        children: [Component.text('Home')],
      ),
      span(classes: 'crumbs__sep', [Component.text('›')]),
      assessments,
      span(classes: 'crumbs__sep', [Component.text('›')]),
      span(classes: 'crumbs__item crumbs__item--current', [
        Component.text(leaf ?? 'Location assessment'),
      ]),
    ]);
  }

  Component _successNotice(String text) => div(classes: 'notice notice-info', [
    div([Component.text(text)]),
  ]);

  Component _errorNotice(AssessmentFailure failure) =>
      div(classes: 'notice notice-danger', [
        div(classes: 'stack stack--xs', [
          Component.text(failure.userMessage),
          span(classes: 'small asw-muted', [
            Component.text(
              failure.isRetryable
                  ? 'The service did not answer. Nothing was saved — try again.'
                  : 'Nothing was saved. The assessment is unchanged.',
            ),
          ]),
        ]),
      ]);

  // ------------------------------------------ stage 2: five-question flow (V3)

  /// One business-preference question (five-question Recommender V3,
  /// requirements schema v3, 2026-11-11).
  ///
  /// `kind` is `single` or `multi`; `options` are (token, label) pairs.
  /// Tokens are what the backend validates, so a label can change without
  /// rewriting a saved answer. Q4 shows the five V3 priorities; the two
  /// legacy v2 tokens stay valid server-side for pre-V3 records, which seed
  /// from storage without being re-interpreted.
  static const List<
    ({
      String id,
      String prompt,
      String help,
      String kind,
      List<(String, String)> options,
    })
  >
  _questions = [
    (
      id: 'fnb_concept',
      prompt: 'What kind of F&B business are you opening?',
      help: 'Your concept shapes how the competition figures are read.',
      kind: 'single',
      options: [
        ('cafe_coffee_shop', 'Café / Coffee Shop'),
        ('restaurant', 'Restaurant'),
        ('bakery_dessert_shop', 'Bakery / Dessert Shop'),
        ('fast_food_quick_service', 'Fast Food / Quick Service'),
        ('beverage_shop_kiosk', 'Beverage / Kiosk'),
        ('other_fnb', 'Other'),
      ],
    ),
    (
      id: 'service_model',
      prompt: 'How will you serve customers?',
      help: 'Dine-in, takeaway and delivery place different demands on a site.',
      kind: 'single',
      options: [
        ('dine_in', 'Dine-in'),
        ('takeaway_quick_service', 'Takeaway / Quick Service'),
        ('delivery_focused', 'Delivery Focused'),
        ('hybrid', 'Hybrid'),
      ],
    ),
    (
      id: 'target_customers',
      prompt: 'Who are your target customers?',
      help: 'Select every group that matters. At least one is required.',
      kind: 'multi',
      options: [
        ('nearby_residents', 'Nearby Residents'),
        ('office_workers', 'Office Workers'),
        ('students', 'Students'),
        ('commuters', 'Commuters'),
        ('general_public', 'General Public'),
      ],
    ),
    (
      id: 'recommendation_priority',
      prompt: 'What matters most when choosing the location?',
      help:
          'This priority dynamically re-weights the scoring components '
          '(Q4 of the five-question recommender).',
      kind: 'single',
      options: [
        ('high_nearby_population', 'High Nearby Population'),
        ('affordable_operating_location', 'Affordable Operating Location'),
        ('easy_customer_accessibility', 'Easy Customer Accessibility'),
        ('active_commercial_surroundings', 'Active Commercial Surroundings'),
        ('balanced_suitability', 'Balanced Suitability'),
      ],
    ),
    (
      id: 'space_size_preference',
      prompt: 'What size of business space do you prefer?',
      help:
          'Scored against the catalogue\'s calibrated floor-area percentiles '
          '(Q5 of the five-question recommender).',
      kind: 'single',
      options: [
        ('compact_business_space', 'Compact Business Space'),
        ('standard_business_space', 'Standard Business Space'),
        ('spacious_business_space', 'Spacious Business Space'),
        ('flexible_no_preference', 'Flexible / No Preference'),
      ],
    ),
  ];

  /// Answers keyed by question id. Numbers are stored as text while typing and
  /// parsed only when the step is validated.
  final Map<String, dynamic> _answers = <String, dynamic>{};
  int _answerStep = 0;
  String? _answerError;
  bool _answersSeeded = false;

  void _seedAnswers() {
    if (_answersSeeded) return;
    _answersSeeded = true;
    final stored = _record?.requirements;
    for (final q in _questions) {
      final value = stored?[q.id];
      if (value == null) continue;
      if (q.kind == 'multi' && value is List) {
        _answers[q.id] = [for (final item in value) '$item'];
      } else if (q.kind == 'number' && value is num) {
        _answers[q.id] = value == value.roundToDouble()
            ? value.toStringAsFixed(0)
            : '$value';
      } else if (value is String) {
        _answers[q.id] = value;
      }
    }
  }

  bool _stepValid(String kind, Object? value) {
    switch (kind) {
      case 'multi':
        return value is List && value.isNotEmpty;
      case 'number':
        final parsed = double.tryParse('${value ?? ''}');
        return parsed != null && parsed.isFinite && parsed > 0;
      default:
        return value is String && value.isNotEmpty;
    }
  }

  /// Builds the requirements payload the backend's `validate_requirements()`
  /// accepts (v3 schema, five questions). Tokens are the option codes already
  /// rendered above, so nothing is inferred or translated here.
  Map<String, dynamic> _requirementsPayload() {
    final payload = <String, dynamic>{};
    for (final q in _questions) {
      final value = _answers[q.id];
      if (value == null) continue;
      if (q.kind == 'multi') {
        payload[q.id] = [for (final item in (value as List)) '$item'];
      } else if (q.kind == 'number') {
        final parsed = double.tryParse('$value');
        if (parsed != null) payload[q.id] = parsed;
      } else {
        payload[q.id] = '$value';
      }
    }
    return payload;
  }

  /// Persists the five Stage-2 answers, then asks the backend to confirm the
  /// stage. Both steps are real API calls: the answers are written by
  /// `PATCH /api/v1/assessments/{id}` (`requirements`) and stage completion is
  /// decided server-side. A requirements failure stops the flow — the stage is
  /// never marked complete on top of unsaved answers.
  Future<void> _saveAnswers(AssessmentRecord record) async {
    if (_busy) return;
    final firstInvalid = _questions.indexWhere(
      (q) => !_stepValid(q.kind, _answers[q.id]),
    );
    if (firstInvalid >= 0) {
      setState(() {
        _answerStep = firstInvalid;
        _answerError = 'Answer this question before saving.';
      });
      return;
    }
    setState(() {
      _busy = true;
      _answerError = null;
      _writeError = null;
      _notice = null;
    });
    final saved = await _api.saveRequirements(
      record.assessmentId,
      _requirementsPayload(),
    );
    if (!mounted) return;
    if (!saved.ok) {
      setState(() {
        _busy = false;
        _writeError = AssessmentFailure(
          status: saved.failure?.status,
          code: saved.failure?.code,
          message:
              'Your answers were not saved. ${saved.failure?.message ?? 'The server rejected the requirements.'}',
        );
      });
      return;
    }
    final result = await _api.completeStage(
      record.assessmentId,
      'business_requirements',
    );
    if (!mounted) return;
    if (!result.ok) {
      setState(() {
        _busy = false;
        _writeError = result.failure;
      });
      return;
    }
    final updated = result.value!;
    setState(() {
      _busy = false;
      _record = updated;
      _adoptLoad(_Started(updated));
      _notice =
          'Stage 2 is recorded as complete. '
          '${updated.completedStages} of '
          '${updated.totalStages} stages done.';
    });
    // Same reason as the requirements form: the record moved, so the readiness
    // that gates the next checkpoint has to move with it.
    await _refreshAfterStageWrite(updated.assessmentId);
  }

  /// Stage 2, in the mockup's two-pane question layout: a navigator column
  /// (answered state per question, progress rail) beside the current question
  /// card (code/position header, prompt, helper, option rows, footer actions).
  /// The flow and validation are the same five-question V3 contract as before
  /// — only the presentation changed.
  static const Map<String, String> _questionNavLabels = {
    'fnb_concept': 'Business type',
    'service_model': 'Service model',
    'target_customers': 'Target customers',
    'recommendation_priority': 'Choosing priority',
    'space_size_preference': 'Space size',
  };

  Component _questionnairePanel(AssessmentRecord record) {
    _seedAnswers();
    final index = _answerStep.clamp(0, _questions.length - 1);
    final q = _questions[index];
    final isLast = index == _questions.length - 1;
    final answered = _questions
        .where((question) => _stepValid(question.kind, _answers[question.id]))
        .length;
    final progress = (answered / _questions.length * 100).round();

    // The reference puts the question navigator and the question card straight
    // on the page (each with its own border), so the step bar above already
    // names the step — no second panel head repeating "Business preferences".
    return div(classes: 'asw-qlayout', [
      // Left: question navigator.
      aside(classes: 'asw-qnav', [
        div(classes: 'asw-qnav__head', [
          h3(classes: 'asw-qnav__title', [
            Component.text('Questions (${_questions.length})'),
          ]),
          p(
            classes: 'small asw-muted',
            attributes: const {'aria-live': 'polite'},
            [Component.text('$answered of ${_questions.length} answered')],
          ),
          div(
            classes: 'asw-qnav__rail',
            attributes: const {'aria-hidden': 'true'},
            [
              div(
                classes: 'asw-qnav__fill',
                styles: Styles(width: Unit.percent(progress.toDouble())),
                const [],
              ),
            ],
          ),
        ]),
        nav(
          classes: 'asw-qnav__list',
          attributes: const {'aria-label': 'Choose an assessment question'},
          [
            for (final (i, question) in _questions.indexed)
              button(
                classes: 'asw-qnav__item${i == index ? ' is-current' : ''}',
                attributes: {'type': 'button'},
                events: events(
                  onClick: () => setState(() {
                    _answerStep = i;
                    _answerError = null;
                  }),
                ),
                [
                  span(classes: 'asw-qnav__label', [
                    Component.text(
                      _questionNavLabels[question.id] ?? question.id,
                    ),
                  ]),
                  span(classes: 'asw-qnav__state', [
                    Component.text(
                      _stepValid(question.kind, _answers[question.id])
                          ? '✓'
                          : '',
                    ),
                  ]),
                ],
              ),
          ],
        ),
        div(classes: 'asw-qnav__foot', [
          Component.text(
            'You can return to any question and change your answer.',
          ),
        ]),
      ]),

      // Right: the current question card.
      div(classes: 'asw-qcard', [
        div(classes: 'asw-qcard__header', [
          span(classes: 'asw-qcard__code', [
            Component.text('V3-Q${index + 1}'),
          ]),
          span(classes: 'asw-qcard__position', [
            Component.text('Question ${index + 1} of ${_questions.length}'),
          ]),
        ]),
        h2(classes: 'asw-qcard__prompt', [Component.text(q.prompt)]),
        p(classes: 'asw-qcard__help', [Component.text(q.help)]),
        div(classes: 'asw-qcard__meta', [
          span(classes: 'asw-qcard__required', [
            Component.text('Required to complete this step'),
          ]),
          span(classes: 'small asw-muted', [
            Component.text(
              q.kind == 'multi'
                  ? 'Select every answer that applies'
                  : 'One answer per question',
            ),
          ]),
        ]),
        div(classes: 'asw-qcard__answers', [
          for (final (token, caption) in q.options)
            label(classes: 'asw-answer${_isPicked(q, token) ? ' is-on' : ''}', [
              input(
                type: q.kind == 'multi' ? InputType.checkbox : InputType.radio,
                name: 'aswQ${q.id}',
                checked: _isPicked(q, token),
                events: events(
                  onChange: (_) => setState(() {
                    _toggleAnswer(q, token);
                    _answerError = null;
                  }),
                ),
              ),
              span(classes: 'asw-answer__label', [Component.text(caption)]),
            ]),
        ]),
        if (_answerError != null)
          div(classes: 'notice notice-warn', [Component.text(_answerError!)]),
        // Footer split like the reference: Previous on the left, the forward
        // action (next question, or save-and-complete on the last one) on
        // the right.
        div(classes: 'asw-qcard__footer', [
          div(classes: 'asw-qcard__group', [
            ActionButton(
              'Previous',
              variant: 'secondary',
              onClick: index == 0
                  ? null
                  : () => setState(() {
                      _answerStep = index - 1;
                      _answerError = null;
                    }),
            ),
          ]),
          div(classes: 'asw-qcard__group', [
            if (isLast)
              ActionButton(
                _busy ? 'Saving…' : 'Save and complete stage 2',
                onClick: _busy ? null : () => _saveAnswers(record),
              )
            else
              ActionButton(
                'Next question',
                icon: 'arrow_forward',
                onClick: () {
                  if (!_stepValid(q.kind, _answers[q.id])) {
                    setState(
                      () => _answerError = 'Answer this question to continue.',
                    );
                    return;
                  }
                  setState(() {
                    _answerStep = index + 1;
                    _answerError = null;
                  });
                },
              ),
          ]),
        ]),
      ]),
    ]);
  }

  bool _isPicked(
    ({
      String id,
      String prompt,
      String help,
      String kind,
      List<(String, String)> options,
    })
    q,
    String token,
  ) {
    final value = _answers[q.id];
    if (q.kind == 'multi') {
      return value is List && value.contains(token);
    }
    return value == token;
  }

  void _toggleAnswer(
    ({
      String id,
      String prompt,
      String help,
      String kind,
      List<(String, String)> options,
    })
    q,
    String token,
  ) {
    if (q.kind == 'multi') {
      final current = [
        for (final item in (_answers[q.id] as List? ?? const [])) '$item',
      ];
      if (current.contains(token)) {
        current.remove(token);
      } else {
        current.add(token);
      }
      _answers[q.id] = current;
      return;
    }
    _answers[q.id] = token;
  }

  // ------------------------------------------------------------- stage 2 body

  Component _legacyRequirementsPanel(AssessmentRecord record) {
    _seedDraft();
    final draft = _draft;
    if (draft == null) return const span([]);

    return section(classes: 'panel asw-inline', [
      div(classes: 'panel__head', [
        span(classes: 'panel__title', [
          Component.text('Business requirements'),
        ]),
      ]),
      div(classes: 'panel__body stack stack--md', [
        p(classes: 'asw-note', [
          Component.text(
            'These are the same values your ranking preferences use. Saving '
            'here writes them to this assessment and applies them to your '
            'preferences, so the shortlist reflects what you just entered.',
          ),
        ]),
        FutureBuilder<List<String>>(
          future: _types(),
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const Skeleton(variant: 'row');
            }
            return _propertyTypeField(draft, snapshot.data ?? const []);
          },
        ),
        div(classes: 'filters', [
          div(classes: 'frow', [
            _numberField(
              'Minimum monthly rent (RM)',
              value: draft.minBudget,
              error: _draftErrors['min_budget_rm'],
              hint: 'Optional. Below 0 is rejected; empty means no floor.',
              onChanged: (v) => setState(() => draft.minBudget = v),
            ),
            _numberField(
              'Maximum monthly rent (RM)',
              value: draft.maxBudget,
              error: _draftErrors['max_budget_rm'],
              hint: 'Required, and must be above zero.',
              onChanged: (v) => setState(() => draft.maxBudget = v),
            ),
            _numberField(
              'Minimum floor area (sq ft)',
              value: draft.minSize,
              error: _draftErrors['min_size_sqft'],
              hint: 'Optional. Empty means no floor.',
              onChanged: (v) => setState(() => draft.minSize = v),
            ),
            _numberField(
              'Maximum floor area (sq ft)',
              value: draft.maxSize,
              error: _draftErrors['max_size_sqft'],
              hint: 'Required, and must be above zero.',
              onChanged: (v) => setState(() => draft.maxSize = v),
            ),
          ]),
          div(classes: 'frow', [
            Field(
              labelText: 'Business category',
              error: _draftErrors['business_type'],
              hint:
                  'Your concept, e.g. "Specialty coffee". Describes the '
                  'business, not the building.',
              child: input(
                attributes: {
                  'type': 'text',
                  'value': draft.businessType,
                  'maxlength': '120',
                  'placeholder': 'e.g. Specialty coffee',
                },
                events: events<String>(
                  onInput: (v) => setState(() => draft.businessType = v),
                ),
              ),
            ),
            Field(
              labelText: 'Target market',
              error: _draftErrors['target_market'],
              hint: 'Stored with the assessment as a requirement note.',
              child: input(
                attributes: {
                  'type': 'text',
                  'value': draft.targetMarket,
                  'maxlength': '240',
                  'placeholder': 'e.g. Office workers, students',
                },
                events: events<String>(
                  onInput: (v) => setState(() => draft.targetMarket = v),
                ),
              ),
            ),
            Field(
              labelText: 'Seating model',
              error: _draftErrors['seating_model'],
              hint: 'Optional. How the space will be used, e.g. "Dine-in".',
              child: input(
                attributes: {
                  'type': 'text',
                  'value': draft.seatingModel,
                  'maxlength': '60',
                  'placeholder': 'e.g. Dine-in with takeaway',
                },
                events: events<String>(
                  onInput: (v) => setState(() => draft.seatingModel = v),
                ),
              ),
            ),
          ]),
        ]),
        if (_draftErrors.isNotEmpty)
          div(classes: 'notice notice-warn', [
            Component.text(
              'Fix the highlighted fields. Nothing has been saved.',
            ),
          ]),
        div(classes: 'actions-row', [
          ActionButton(
            _busy ? 'Saving…' : 'Save and complete stage 2',
            onClick: _busy ? null : () => _saveRequirements(record),
          ),
          ActionButton(
            'Close',
            variant: 'ghost',
            onClick: _busy ? null : () => _toggleStage('business_requirements'),
          ),
        ]),
        p(classes: 'disclaimer', [
          Component.text(
            'The property type above is the building category the eligibility '
            'filter matches against the catalogue. The business category is '
            'your concept. They are separate fields: setting one never '
            'overwrites the other.',
          ),
        ]),
      ]),
    ]);
  }

  Component _propertyTypeField(_RequirementsDraft draft, List<String> types) {
    if (types.isEmpty) {
      return Field(
        labelText: 'Property type',
        error: _draftErrors['property_type'],
        hint:
            'The catalogue\'s property-type list could not be loaded, so this '
            'is free text. The eligibility filter matches it exactly against '
            'the listing\'s property type.',
        child: input(
          attributes: {
            'type': 'text',
            'value': draft.propertyType,
            'maxlength': '60',
            'placeholder': 'e.g. Shop lot',
          },
          events: events<String>(
            onInput: (v) => setState(() => draft.propertyType = v),
          ),
        ),
      );
    }

    // `Any` is the value the recommendation filter treats as no constraint.
    final options = ['Any', ...types];
    return Field(
      labelText: 'Property type',
      error: _draftErrors['property_type'],
      hint: 'Read from the catalogue, so every option matches real listings.',
      child: div(classes: 'chips', [
        for (final option in options)
          label(
            classes: option == draft.propertyType
                ? 'checkpill is-on'
                : 'checkpill',
            [
              input(
                type: InputType.radio,
                name: 'aswPropertyType',
                checked: option == draft.propertyType,
                events: events(
                  onChange: (_) => setState(() => draft.propertyType = option),
                ),
              ),
              span([Component.text(option)]),
            ],
          ),
      ]),
    );
  }

  Component _numberField(
    String label, {
    required String value,
    required String? error,
    required String hint,
    required void Function(String) onChanged,
  }) => Field(
    labelText: label,
    error: error,
    hint: hint,
    child: input(
      attributes: {
        'type': 'number',
        'value': value,
        'min': '0',
        'step': '1',
        'inputmode': 'numeric',
      },
      events: events<String>(onInput: onChanged),
    ),
  );
}

/// The outcome of the initial read, as a value so `build` can match on it.
sealed class _Load {
  const _Load();
}

/// A persisted record exists: render the workspace.
final class _Started extends _Load {
  final AssessmentRecord record;
  const _Started(this.record);
}

/// No record yet. [property] may be null when the catalogue read also failed,
/// in which case [failure] explains why.
final class _NotStarted extends _Load {
  final String propertyId;
  final CommercialProperty? property;
  final AssessmentFailure? failure;
  const _NotStarted({
    required this.propertyId,
    required this.property,
    required this.failure,
  });
}

/// The read itself failed.
final class _Failed extends _Load {
  final AssessmentFailure failure;
  const _Failed(this.failure);
}

// ================================================================= requirements

/// Stage 2 form state.
///
/// Numeric fields are text on purpose: an emptied field has to stay visibly
/// empty and fail validation, rather than being silently parsed to zero and
/// saved as a real constraint the entrepreneur never chose.
final class _RequirementsDraft {
  String businessType;
  String propertyType;
  String targetMarket;
  String seatingModel;
  String minBudget;
  String maxBudget;
  String minSize;
  String maxSize;
  List<String> preferredAreas;

  _RequirementsDraft({
    required this.businessType,
    required this.propertyType,
    required this.targetMarket,
    required this.seatingModel,
    required this.minBudget,
    required this.maxBudget,
    required this.minSize,
    required this.maxSize,
    required this.preferredAreas,
  });

  /// The same limits the backend enforces, so the objection arrives before a
  /// round trip. The server still validates independently.
  Map<String, String> validate() {
    final errors = <String, String>{};

    final business = businessType.trim();
    if (business.isEmpty) {
      errors['business_type'] = 'Enter your business category.';
    } else if (business.length > 120) {
      errors['business_type'] = 'Use 120 characters or fewer.';
    }

    final type = propertyType.trim();
    if (type.isEmpty) {
      errors['property_type'] = 'Choose a property type, or "Any".';
    } else if (type.length > 60) {
      errors['property_type'] = 'Use 60 characters or fewer.';
    }

    if (targetMarket.trim().length > 240) {
      errors['target_market'] = 'Use 240 characters or fewer.';
    }
    if (seatingModel.trim().length > 60) {
      errors['seating_model'] = 'Use 60 characters or fewer.';
    }

    final minBudgetValue = _number(
      minBudget,
      'min_budget_rm',
      errors,
      required: false,
    );
    final maxBudgetValue = _number(
      maxBudget,
      'max_budget_rm',
      errors,
      required: true,
    );
    final minSizeValue = _number(
      minSize,
      'min_size_sqft',
      errors,
      required: false,
    );
    final maxSizeValue = _number(
      maxSize,
      'max_size_sqft',
      errors,
      required: true,
    );

    if (minBudgetValue != null &&
        maxBudgetValue != null &&
        minBudgetValue > maxBudgetValue) {
      errors['min_budget_rm'] = 'Minimum rent cannot exceed the maximum.';
    }
    if (minSizeValue != null &&
        maxSizeValue != null &&
        minSizeValue > maxSizeValue) {
      errors['min_size_sqft'] = 'Minimum floor area cannot exceed the maximum.';
    }
    return errors;
  }

  static double? _number(
    String raw,
    String field,
    Map<String, String> errors, {
    required bool required,
  }) {
    final text = raw.trim();
    if (text.isEmpty) {
      if (required) errors[field] = 'This value is required.';
      return null;
    }
    final parsed = double.tryParse(text);
    if (parsed == null || !parsed.isFinite) {
      errors[field] = 'Enter a number.';
      return null;
    }
    if (parsed < 0) {
      errors[field] = 'Enter zero or a positive number.';
      return null;
    }
    if (required && parsed <= 0) {
      errors[field] = 'Enter a value greater than zero.';
      return null;
    }
    return parsed;
  }

  /// The payload the backend's `validate_requirements` expects.
  Map<String, dynamic> toPayload() => {
    'business_type': businessType.trim(),
    'property_type': propertyType.trim(),
    'target_market': targetMarket.trim(),
    'seating_model': seatingModel.trim(),
    'min_budget_rm': double.tryParse(minBudget.trim()) ?? 0,
    'max_budget_rm': double.tryParse(maxBudget.trim()) ?? 0,
    'min_size_sqft': double.tryParse(minSize.trim()) ?? 0,
    'max_size_sqft': double.tryParse(maxSize.trim()) ?? 0,
    'requirements': targetMarket.trim().isEmpty
        ? const []
        : [targetMarket.trim()],
    'preferred_areas': preferredAreas,
  };
}

// =================================================================== sub-views

/// The five stages and what each one is for. Rendered on the not-started
/// screen so the entrepreneur can see the workflow before committing to it.
class _StageLegend extends StatelessComponent {
  const _StageLegend();

  @override
  Component build(BuildContext context) => section(classes: 'panel', [
    div(classes: 'panel__head', [
      span(classes: 'panel__title', [
        Component.text('What the assessment covers'),
      ]),
    ]),
    div(classes: 'panel__body', [
      ol(classes: 'asw-legend', [
        for (final entry in _stageDescriptions.entries)
          li([
            strong([Component.text(entry.value.$1)]),
            span([Component.text(' — ${entry.value.$2}')]),
          ]),
      ]),
    ]),
  ]);
}

/// Stage titles and descriptions, keyed by the backend's stage keys so the two
/// can never drift.
///
/// Titles come from `stage_labels.dart` rather than being written out here: the
/// legend, the stepper and the step headings used to carry three different
/// names for the same checkpoint ("Business requirements", "Business
/// preferences", "Business description"), and the legend also described stage 4
/// as the recommendation explanation after the step had become question
/// development.
final Map<String, (String, String)> _stageDescriptions = {
  'select_property': (
    stageLabels['select_property']!,
    'Confirms the listing this assessment is about. The record is bound to '
        'this property and to your account.',
  ),
  'business_requirements': (
    stageLabels['business_requirements']!,
    'Your business declaration: budget, floor area, property type and concept. '
        'Saving here also updates your preferences.',
  ),
  'location_evidence': (
    stageLabels['location_evidence']!,
    'Your confirmed declaration is reviewed against the location evidence, and '
        'the research objectives it implies are registered.',
  ),
  'ai_explanation': (
    stageLabels['ai_explanation']!,
    'A questionnaire question is developed for each registered research '
        'objective, and you review those questions here.',
  ),
  'assessment_report': (
    stageLabels['assessment_report']!,
    'The composed customer questionnaire, what still blocks it, and '
        'publication. The consolidated report stays available from "View '
        'report".',
  ),
};

/// The listing being assessed: image when the catalogue has one, title,
/// location, rent, floor area and type.
class _SelectedPropertyPanel extends StatelessComponent {
  final CommercialProperty property;

  /// Null on the not-started screen, where there is no record yet.
  final AssessmentRecord? record;

  const _SelectedPropertyPanel({required this.property, required this.record});

  @override
  Component build(BuildContext context) => section(classes: 'panel', [
    div(classes: 'panel__head', [
      span(classes: 'panel__title', [Component.text('Selected property')]),
    ]),
    div(classes: 'panel__body stack stack--md', [
      if (property.imageUrl != null && property.imageUrl!.isNotEmpty)
        img(
          src: property.imageUrl!,
          attributes: {'alt': property.title, 'loading': 'lazy'},
          classes: 'asw-property__img',
        )
      else
        // No placeholder photograph: the style guide forbids one, and a fake
        // image would misrepresent a listing that has none.
        div(classes: 'asw-property__noimg', [
          Icon('image_not_supported'),
          span(classes: 'small', [
            Component.text('The catalogue has no image for this listing.'),
          ]),
        ]),
      div(classes: 'stack stack--xs', [
        span(classes: 'asw-property__title', [Component.text(property.title)]),
        span(classes: 'small asw-muted', [
          Component.text(
            [
              property.address,
              if (property.city.isNotEmpty) property.city,
              property.state,
              if (property.postcode.isNotEmpty) property.postcode,
            ].join(', '),
          ),
        ]),
        div(classes: 'row row--sm', [
          StatusBadge.forVerification(property.verification),
          Pill(property.propertyType),
        ]),
      ]),
      dl(classes: 'kv', [
        _fact('Monthly rental', property.rentalDisplay),
        _fact('Built-up area', '${property.sizeSqft.toStringAsFixed(0)} sq ft'),
        _fact('Property type', property.propertyType),
        _fact('Listing id', property.id),
      ]),
      div(classes: 'actions-row', [
        ActionLink(
          'Property detail',
          href: '/entrepreneur/property-detail?id=${property.id}',
          variant: 'secondary',
        ),
        ActionLink(
          'Map & surroundings',
          href: '/entrepreneur/explore?id=${property.id}',
          variant: 'ghost',
        ),
      ]),
      if (property.sourceUrl != null)
        span(classes: 'small asw-muted', [
          Component.text('Imported dataset record. '),
          a(
            href: property.sourceUrl!,
            attributes: {'target': '_blank', 'rel': 'noopener noreferrer'},
            [Component.text('View the source listing')],
          ),
        ]),
    ]),
  ]);

  static Component _fact(String label, String value) => div([
    dt([Component.text(label)]),
    dd([Component.text(value)]),
  ]);
}

/// One customer-research question candidate in step 4.
///
/// Derived — never fetched: [strengths] and [evidence] are written from the
/// saved requirements and the measured Step 3 evidence, so the panel can always
/// explain where a question came from. `group` is `high`, `low` or `custom`.
final class _ReviewCandidate {
  final String id;
  final String group;
  final String question;
  final String source;
  final String version;
  final List<String> strengths;
  final List<String> evidence;

  const _ReviewCandidate({
    required this.id,
    required this.group,
    required this.question,
    required this.source,
    required this.version,
    required this.strengths,
    required this.evidence,
  });
}

/// The report document and the RP-13 business description read together.
///
/// They are one future because they are one document: section 02 is part of the
/// report, so a page that rendered the report without it and then again with it
/// would flicker between two different documents. [business] is null when the
/// description read failed — the section then renders its held state, and the
/// failure never masks a report that did assemble.
final class _ReportBundle {
  final ApiResult<AssessmentReportPayload> report;
  final BusinessDescription? business;

  /// The explanation the report may render, or `null` when none could be read.
  final ExplanationPanel? explanation;

  /// The synthetic chart preview bundle, or `null` when the gate is closed,
  /// no binding could be resolved, or the server refused the diagnostic.
  ///
  /// It never carries reportable evidence: every slot it holds is a frozen
  /// synthetic preview with a `HELD` admission, and the report renders it in a
  /// separate, clearly non-reportable section.
  final ChartPreviewBundle? chartPreviews;

  /// The server-composed nine-section document, or `null` when it could not be
  /// read. It is the authority on section availability; the view's own list is
  /// only the fallback ordering.
  final ReportComposition? composition;

  /// The fixed-question register for section 05, or `null` when it could not be
  /// read. It always describes thirteen questions; whether any of them may be
  /// drawn is decided by the server's `spec` attachment, never by this client.
  final QuestionCharts? questionCharts;

  const _ReportBundle(
    this.report,
    this.business, [
    this.explanation,
    this.chartPreviews,
    this.composition,
    this.questionCharts,
  ]);
}
