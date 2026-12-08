/// Stage 4 — Adaptive Design and questionnaire execution policy.
///
/// This is the mounted Stage 4 preparation surface for applicability
/// relationships and the EGD-CS execution policy. It is deliberately separate
/// from Stage 5: Stage 5 only reviews a compiled document and publishes it.
/// Every figure here comes from a read of the owner-scoped routing-design API,
/// and every adoption action keeps the existing backend authorization and
/// revision binding. No panel here calls a model or publishes a release.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_assessment_panels.dart';

class Stage4AdaptiveRoutingPanel extends StatefulComponent {
  const Stage4AdaptiveRoutingPanel({
    required this.assessmentId,
    required this.revision,
    super.key,
  });

  /// The linked M2 assessment id resolved by the Stage 4 binding.
  final String assessmentId;

  /// The confirmed revision the current question pool is bound to.
  final int revision;

  @override
  State<Stage4AdaptiveRoutingPanel> createState() =>
      _Stage4AdaptiveRoutingPanelState();
}

class _Stage4AdaptiveRoutingPanelState extends State<Stage4AdaptiveRoutingPanel>
    with AssessmentChangeSync<Stage4AdaptiveRoutingPanel> {
  RoutingDesignSummary _summary = RoutingDesignSummary.unread;
  List<AdaptiveDesign> _designs = const [];
  Map<String, dynamic>? _executionContract;
  String? _summaryNote;
  String? _designsNote;
  String? _executionNote;
  bool _loading = true;
  bool _adoptingDesign = false;
  bool _executionSaving = false;
  bool _executionApproval = false;
  int _request = 0;

  @override
  void initState() {
    super.initState();
    attachChangeSyncTo(component.assessmentId);
    Future.microtask(() => _loadAll());
  }

  @override
  void didUpdateComponent(covariant Stage4AdaptiveRoutingPanel oldComponent) {
    super.didUpdateComponent(oldComponent);
    if (oldComponent.assessmentId != component.assessmentId ||
        oldComponent.revision != component.revision) {
      attachChangeSyncTo(component.assessmentId);
      Future.microtask(() => _loadAll());
    }
  }

  @override
  void dispose() {
    detachChangeSync();
    super.dispose();
  }

  @override
  Future<void> onAssessmentChanged() => _loadAll();

  @override
  Future<void> onAssessmentChangedFor(String reason) async {
    final scopes = scopesFor(reason);
    if (!scopes.contains(ChangeScope.routing) &&
        !scopes.contains(ChangeScope.pool)) {
      return;
    }
    await _loadAll();
  }

  Future<void> _loadAll() async {
    final id = component.assessmentId;
    if (id.isEmpty) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    final request = ++_request;
    if (mounted) setState(() => _loading = true);
    final summaryFuture = _loadSummary(id, request);
    final designsFuture = _loadDesigns(id, request);
    final executionFuture = _loadExecutionContract(
      id,
      component.revision,
      request,
    );
    await Future.wait([summaryFuture, designsFuture, executionFuture]);
    if (!mounted || request != _request) return;
    setState(() => _loading = false);
  }

  Future<void> _loadSummary(String id, int request) async {
    try {
      final summary = await AppLocator.routingDesign.summary(id);
      if (!mounted || request != _request) return;
      setState(() {
        _summary = summary;
        _summaryNote = null;
      });
    } on Object catch (error) {
      if (!mounted || request != _request) return;
      setState(() {
        _summary = RoutingDesignSummary.unread;
        _summaryNote = 'Adaptive design could not be read: $error';
      });
    }
  }

  Future<void> _loadDesigns(String id, int request) async {
    try {
      final designs = await AppLocator.routingDesign.designs(id);
      if (!mounted || request != _request) return;
      setState(() {
        _designs = designs;
        _designsNote = null;
      });
    } on Object catch (error) {
      if (!mounted || request != _request) return;
      setState(() {
        _designs = const [];
        _designsNote = 'Adaptive design details could not be read: $error';
      });
    }
  }

  Future<void> _loadExecutionContract(
    String id,
    int revision,
    int request,
  ) async {
    try {
      final status = await AppLocator.routingDesign.executionContract(
        id,
        revision,
      );
      if (!mounted || request != _request) return;
      final previous =
          (_executionContract?['prepared_policy'] as Map?)?['manifest_sha256'];
      final next = (status['prepared_policy'] as Map?)?['manifest_sha256'];
      setState(() {
        if (previous != next) _executionApproval = false;
        _executionContract = status;
        _executionNote = null;
      });
    } on Object catch (error) {
      if (!mounted || request != _request) return;
      setState(() {
        _executionContract = null;
        _executionNote = 'Execution policy could not be read: $error';
      });
    }
  }

  Future<void> _confirmIndependent(AdaptiveDesign design) async {
    final id = component.assessmentId;
    final revision = component.revision;
    if (id.isEmpty || _adoptingDesign) return;
    setState(() => _adoptingDesign = true);
    try {
      await AppLocator.routingDesign.confirmIndependent(id, design, revision);
      if (!mounted) return;
      publishChange(reason: 'routing-independent-adopted');
      await _loadAll();
    } on Object catch (error) {
      if (mounted) {
        setState(() => _designsNote = 'Independent adoption refused: $error');
      }
    } finally {
      if (mounted) setState(() => _adoptingDesign = false);
    }
  }

  Future<void> _adoptExecutionPolicy() async {
    final draft = _executionContract?['prepared_policy'];
    final id = component.assessmentId;
    final revision = component.revision;
    if (!_executionApproval ||
        _executionSaving ||
        draft is! Map ||
        id.isEmpty) {
      return;
    }
    setState(() => _executionSaving = true);
    try {
      await AppLocator.routingDesign.adoptExecutionPolicy(
        id,
        revision,
        '${draft['manifest_sha256'] ?? ''}',
      );
      if (!mounted) return;
      publishChange(reason: 'routing-execution-policy-adopted');
      await _loadAll();
    } on Object catch (error) {
      if (mounted) {
        setState(
          () => _executionNote = 'Execution policy was not adopted: $error',
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _executionSaving = false;
          _executionApproval = false;
        });
      }
    }
  }

  @override
  Component build(BuildContext context) {
    final designStatus = _designStatus();
    final executionStatus = _executionStatus();
    final loadingSlot = _loading
        ? div(
            classes: 'sw-pending',
            attributes: const {'role': 'status', 'aria-busy': 'true'},
            [
              const Component.text(
                'Reading adaptive design and execution policy…',
              ),
            ],
          )
        : null;
    return div(classes: 'sw-adaptive-stack', [
      AdaptiveDesignSummaryPanel(
        status: designStatus,
        relationships: _relationships(),
        loading: loadingSlot,
        confirmedCount: _summary.unknown
            ? null
            : _summary.adoptedInForce + _confirmedIndependentCount(),
        validatedCount: _summary.unknown
            ? null
            : _designs.where((d) => d.applied).length,
        independentCount: _designs.isEmpty
            ? null
            : _designs.where((d) => d.independent).length,
        unresolvedCount: _summary.unknown ? null : _summary.staleRules,
        lengthLabel: null,
        waitingReason: _designsNote ?? _summaryNote ?? _designWaitingReason(),
        controls: _designControls(),
      ),
      AdaptiveExecutionPolicyPanel(
        status: executionStatus,
        requirements: _executionRequirements(),
        patterns: _patternStatuses(),
        loading: loadingSlot,
        waitingReason: _executionNote ?? _executionWaitingReason(),
        controls: _executionControls(),
      ),
    ]);
  }

  int _confirmedIndependentCount() =>
      _designs.where((d) => d.independent && d.applied).length;

  AdaptiveUiStatus _designStatus() {
    if (_summaryNote != null || _designsNote != null) {
      return const AdaptiveUiStatus(
        'Unreadable',
        tone: AdaptiveUiTone.attention,
      );
    }
    if (_summary.unknown) {
      return const AdaptiveUiStatus('Reading', tone: AdaptiveUiTone.active);
    }
    if (_summary.adoptedInForce > 0 || _confirmedIndependentCount() > 0) {
      return const AdaptiveUiStatus('Applied', tone: AdaptiveUiTone.done);
    }
    if (_designs.isNotEmpty) {
      return const AdaptiveUiStatus(
        'Awaiting adoption',
        tone: AdaptiveUiTone.active,
      );
    }
    return const AdaptiveUiStatus('No adopted design');
  }

  String? _designWaitingReason() {
    if (_summary.unknown || _designs.isEmpty) {
      return 'No adaptive design is available in this state. The fixed questionnaire order is unchanged.';
    }
    return null;
  }

  List<AdaptiveRelationshipView> _relationships() {
    final rows = <AdaptiveRelationshipView>[];
    for (final design in _designs) {
      if (design.isFixedCore) continue;
      final objective = design.objectives.isEmpty
          ? 'Objective not recorded'
          : design.objectives
                .map((o) => o.name.isEmpty ? o.id : '${o.id} — ${o.name}')
                .join(', ');
      final source = design.questions.isEmpty
          ? 'Question not recorded'
          : design.questions.join(', ');
      final explanation = [
        if (design.contribution.isNotEmpty) design.contribution,
        if (design.limitation.isNotEmpty) design.limitation,
      ].join(' ');
      rows.add(
        AdaptiveRelationshipView(
          objective: objective,
          source: source,
          triggerLabels: design.independent
              ? const []
              : design.rule.isEmpty
              ? const []
              : [design.rule],
          followUp: design.title.isEmpty
              ? 'Applicability decision'
              : design.title,
          explanation: explanation.isEmpty
              ? design.notAppliedReason
              : explanation,
          status: design.testOnly
              ? const AdaptiveUiStatus(
                  'Test only',
                  tone: AdaptiveUiTone.attention,
                )
              : design.applied
              ? const AdaptiveUiStatus('Adopted', tone: AdaptiveUiTone.done)
              : const AdaptiveUiStatus(
                  'Planned · not adopted',
                  tone: AdaptiveUiTone.active,
                ),
        ),
      );
    }
    return rows;
  }

  Component? _designControls() {
    final pending = _designs
        .where((design) => design.independent && !design.applied)
        .toList();
    if (pending.isEmpty && _summary.staleRules == 0 && !_adoptingDesign) {
      return null;
    }
    return div([
      if (_adoptingDesign)
        p([const Component.text('Saving applicability decision…')])
      else
        for (final design in pending)
          button(
            classes: 'cq-secondary',
            attributes: const {'type': 'button'},
            events: events(onClick: () => _confirmIndependent(design)),
            [const Component.text('Adopt independent question')],
          ),
      if (_summary.staleRules > 0)
        p(classes: 'sw-note', [
          Component.text(
            '${_summary.staleRules} adopted ${_summary.staleRules == 1 ? 'rule is' : 'rules are'} no longer current and ${_summary.staleRules == 1 ? 'is' : 'are'} not applied. Reconfirm the question pool before adopting a policy.',
          ),
        ]),
    ]);
  }

  AdaptiveUiStatus _executionStatus() {
    if (_executionNote != null) {
      return const AdaptiveUiStatus(
        'Unreadable',
        tone: AdaptiveUiTone.attention,
      );
    }
    if (_executionContract == null) {
      return const AdaptiveUiStatus('Reading', tone: AdaptiveUiTone.active);
    }
    if (_executionContract!['ready_set_policy_adopted'] == true &&
        (_executionContract!['blockers'] as List? ?? []).isEmpty) {
      return const AdaptiveUiStatus('Adopted', tone: AdaptiveUiTone.done);
    }
    return const AdaptiveUiStatus(
      'Waiting for adoption',
      tone: AdaptiveUiTone.attention,
    );
  }

  String? _executionWaitingReason() {
    if (_executionContract == null) {
      return 'The execution policy has not been read.';
    }
    return null;
  }

  List<AdaptivePatternStatusView> _patternStatuses() {
    final raw = _executionContract?['adaptive_patterns'] as List?;
    if (raw == null) return const [];
    return [
      for (final row in raw)
        if (row is Map)
          AdaptivePatternStatusView.fromJson(row.cast<String, dynamic>()),
    ];
  }

  List<AdaptiveRequirement> _executionRequirements() {
    final contract = _executionContract;
    if (contract == null) return const [];
    final blockers = (contract['blockers'] as List? ?? [])
        .whereType<String>()
        .toList();
    final adopted = contract['ready_set_policy_adopted'] == true;
    final confirmed = contract['confirmed_question_count'];
    final maximum = contract['maximum_confirmed_questions'];
    return [
      AdaptiveRequirement(
        'Confirmed questionnaire pool',
        confirmed is int && confirmed > 0
            ? const AdaptiveUiStatus('Satisfied', tone: AdaptiveUiTone.done)
            : const AdaptiveUiStatus('Waiting', tone: AdaptiveUiTone.attention),
        detail: confirmed is int
            ? '$confirmed of ${maximum ?? '—'} question slots confirmed'
            : 'Question slot count unavailable',
      ),
      AdaptiveRequirement(
        'Approved evidence catalogue',
        blockers.contains('AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED')
            ? const AdaptiveUiStatus('Waiting', tone: AdaptiveUiTone.attention)
            : const AdaptiveUiStatus('Satisfied', tone: AdaptiveUiTone.done),
        detail: 'EGD-CS evidence obligations are checked before adoption.',
      ),
      AdaptiveRequirement(
        'Exact release execution policy',
        adopted && blockers.isEmpty
            ? const AdaptiveUiStatus('Adopted', tone: AdaptiveUiTone.done)
            : const AdaptiveUiStatus('Waiting', tone: AdaptiveUiTone.attention),
        detail:
            contract['future_compilation_mode']?.toString() ??
            'Execution mode unavailable',
      ),
      if (blockers.isNotEmpty)
        AdaptiveRequirement(
          'Outstanding blockers',
          const AdaptiveUiStatus('Unresolved', tone: AdaptiveUiTone.attention),
          detail: blockers.join(' '),
        ),
    ];
  }

  Component? _executionControls() {
    final contract = _executionContract;
    final draft = contract?['prepared_policy'];
    if (draft is! Map || contract?['ready_set_policy_adopted'] == true) {
      return null;
    }
    return div([
      label(classes: 'sw-check', [
        input(
          checked: _executionApproval,
          attributes: const {'type': 'checkbox'},
          events: events(
            onChange: (_) =>
                setState(() => _executionApproval = !_executionApproval),
          ),
        ),
        const Component.text(
          'I approve the exact evidence catalogue and execution policy shown by the server.',
        ),
      ]),
      button(
        classes: 'cq-secondary',
        attributes: {
          'type': 'button',
          if (!_executionApproval || _executionSaving) 'disabled': 'true',
        },
        events: events(onClick: _adoptExecutionPolicy),
        [
          Component.text(
            _executionSaving ? 'Adopting policy…' : 'Adopt execution policy',
          ),
        ],
      ),
    ]);
  }
}
