import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/fixed_objectives.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage3_evidence_review.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'restored_v3_diagnosis_view.dart';

class Stage3EvidenceReviewView extends StatefulComponent {
  final String assessmentId;
  final Future<Stage3EvidenceReview> Function(String) load;

  /// Reports whether the objectives have actually resolved.
  ///
  /// The parent owns the "Continue to Stage 4" control, but only this view knows
  /// when its own read settled. Without the signal the parent rendered Continue
  /// while the objective list was still in flight — a transition offered before
  /// the stage it leaves had loaded anything.
  final void Function(bool ready)? onReadyChanged;

  const Stage3EvidenceReviewView({
    required this.assessmentId,
    required this.load,
    this.onReadyChanged,
    super.key,
  });
  @override
  State<Stage3EvidenceReviewView> createState() => _EvidenceReviewState();
}

class _EvidenceReviewState extends State<Stage3EvidenceReviewView> {
  late Future<Stage3EvidenceReview> _future;
  String _search = '';
  bool _savedOnly = false;
  @override
  void initState() {
    super.initState();
    _start();
  }

  /// Starts the read and reports its settlement once.
  void _start() {
    final future = component.load(component.assessmentId);
    _future = future;
    _reportWhenSettled(future);
  }

  void _reportWhenSettled(Future<Stage3EvidenceReview> future) {
    future.then<void>(
      (_) => _reportReady(),
      onError: (Object _) => _reportReady(),
    );
  }

  void _reportReady() {
    if (!mounted) return;
    component.onReadyChanged?.call(true);
  }

  @override
  void didUpdateComponent(covariant Stage3EvidenceReviewView oldComponent) {
    super.didUpdateComponent(oldComponent);
    if (oldComponent.assessmentId != component.assessmentId) {
      _search = '';
      _savedOnly = false;
      // A new assessment is a new read: report "not ready" until it settles.
      component.onReadyChanged?.call(false);
      _start();
    }
  }

  void _reload() {
    component.onReadyChanged?.call(false);
    setState(_start);
  }

  @override
  Component build(BuildContext context) => section(
    classes: 'asw-stage3 s3e',
    attributes: {
      'aria-label': 'Research objectives',
      'data-assessment-id': component.assessmentId,
    },
    [
      div(classes: 'asw-stephead', [
        div(classes: 'asw-stephead__icon', [Icon('fact_check', size: 'sm')]),
        div(classes: 'asw-stephead__copy', [
          p(classes: 'asw-stephead__kicker', [Component.text('Step 3 of 5')]),
          h2(classes: 'asw-stephead__title', [
            Component.text('Research Objectives'),
          ]),
          p(classes: 'asw-stephead__desc', [
            Component.text(
              'Review the research objectives for your business before developing your customer questionnaire.',
            ),
          ]),
        ]),
      ]),
      FutureBuilder<Stage3EvidenceReview>(
        future: _future,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            // CP05: the shared skeleton, not a sentence. The message is still
            // announced through the live region for assistive technology.
            return const LoadingState(
              'Loading your business and property information',
              mode: LoadingMode.skeleton,
              skeletonVariant: 'block',
              skeletonCount: 3,
            );
          }
          final data = snapshot.data;
          if (snapshot.hasError ||
              data == null ||
              data.assessmentId != component.assessmentId) {
            return div(classes: 's3e-card', [
              h3([
                Component.text('Unable to verify your research information'),
              ]),
              p(
                attributes: const {'role': 'alert'},
                [
                  Component.text(
                    '${snapshot.error ?? 'The saved information could not be matched to this assessment.'}',
                  ),
                ],
              ),
              ActionButton('Try again', onClick: _reload),
            ]);
          }
          if (data.restoredReview != null) {
            return RestoredV3DiagnosisView(
              initial: data.restoredReview!,
              marketplaceAssessmentId: component.assessmentId,
              // A reconciled 409 or saved decision also refreshes the host's
              // review payload. No browser reload, and navigation/back keeps
              // the authoritative decision returned by the backend.
              onReviewReconciled: _reload,
            );
          }
          return _review(data);
        },
      ),
    ],
  );

  Component _review(Stage3EvidenceReview data) {
    final saved = data.savedObjectives;
    final candidates = stage3ResearchCandidates
        .where(
          (c) =>
              !_savedOnly &&
              '${c.id} ${c.label} ${c.title} ${c.objective}'
                  .toLowerCase()
                  .contains(_search.toLowerCase()),
        )
        .toList();
    final savedMatches = saved
        ?.where(
          (row) => '${row['exact_text']}'.toLowerCase().contains(
            _search.toLowerCase(),
          ),
        )
        .toList();
    return div(classes: 's3e-layout', [
      div(classes: 's3e-main', [
        section(classes: 's3e-card', [
          p(classes: 's3e-eyebrow', [
            Component.text('Included research objectives'),
          ]),
          h3([Component.text('Six permanent objectives')]),
          p(classes: 's3e-muted', [
            Component.text(
              'These six objectives are always included. Some may require more business information before questions can be generated.',
            ),
          ]),
          div(classes: 's3e-fixed', [
            for (final (i, objective) in fixedResearchObjectives.indexed)
              article(classes: 's3e-fixed-item', [
                span(classes: 's3e-code', [
                  Component.text('O${(i + 1).toString().padLeft(2, '0')}'),
                ]),
                h4([Component.text(objective.label)]),
                p([Component.text(objective.describes)]),
                span(classes: 's3e-included', [Component.text('✓ Included')]),
              ]),
          ]),
        ]),
        section(classes: 's3e-card', [
          p(classes: 's3e-eyebrow', [Component.text('Additional research')]),
          h3([Component.text('Reasons to investigate')]),
          p([
            Component.text(
              'These suggested topics identify areas worth researching. They do not establish that your business will fail.',
            ),
          ]),
          label(
            attributes: const {'for': 's3e-search'},
            [Component.text('Search objectives and concerns')],
          ),
          input<String>(
            type: InputType.search,
            value: _search,
            attributes: const {
              'id': 's3e-search',
              'placeholder': 'Search ID, objective or concern',
            },
            onInput: (value) => setState(() => _search = value),
          ),
          label(classes: 's3e-filter', [
            input<bool>(
              type: InputType.checkbox,
              checked: _savedOnly,
              onChange: (value) => setState(() => _savedOnly = value),
            ),
            Component.text('Show saved objectives only'),
          ]),
          p(classes: 's3e-notice', [
            Component.text(
              'Additional research objectives cannot currently be selected. Your saved objectives remain unchanged.',
            ),
          ]),
        ]),
        for (final candidate in candidates) _concern(candidate, data),
        if (candidates.isEmpty && (savedMatches?.isEmpty ?? true))
          p(
            classes: 's3e-card',
            attributes: const {'role': 'status'},
            [
              Component.text(
                _savedOnly && saved == null
                    ? 'Unable to verify your saved research objectives. Please try again.'
                    : 'No objectives match this view.',
              ),
            ],
          ),
        section(classes: 's3e-card', [
          h3([Component.text('Existing confirmed objectives')]),
          p(classes: 's3e-muted', [
            Component.text(
              'Read from the current confirmation. Existing IDs and decisions are retained; they are not relabeled as AO catalogue selections.',
            ),
          ]),
          if (saved == null)
            p([
              Component.text(
                'Saved objective decisions are not currently available.',
              ),
            ])
          else if (saved.isEmpty)
            p([
              Component.text(
                'No confirmed additional objectives were returned for this confirmation.',
              ),
            ]),
          for (final row in savedMatches ?? const <Map<String, dynamic>>[])
            article(classes: 's3e-saved-objective', [
              span(classes: 's3e-included', [
                Component.text('✓ Confirmed by owner'),
              ]),
              p([Component.text('${row['exact_text']}')]),
              details([
                summary([Component.text('View decision history')]),
                p([
                  Component.text(
                    'Objective ${row['id']} · source revision ${data.confirmedDraft?.revision ?? 'unavailable'}',
                  ),
                ]),
              ]),
            ]),
        ]),
      ]),
      aside(
        classes: 's3e-rail s3e-card',
        attributes: const {'aria-label': 'Research objective summary'},
        [
          h3([Component.text('Research scope')]),
          _stat('Permanent objectives', '6'),
          _stat(
            'Confirmed additional objectives',
            saved == null ? 'Unknown' : '${saved.length}',
          ),
          _stat(
            'Total included / confirmed',
            saved == null ? 'Unknown' : '${6 + saved.length}',
          ),
          details([
            summary([Component.text('Included objective names')]),
            ul([
              for (final objective in fixedResearchObjectives)
                li([Component.text(objective.label)]),
              for (final row in saved ?? const <Map<String, dynamic>>[])
                li([Component.text('${row['exact_text']}')]),
            ]),
          ]),
          h4([Component.text('Business context')]),
          p(classes: data.contextCurrent ? 's3e-included' : 's3e-muted', [
            Component.text(
              data.contextCurrent
                  ? 'Saved business details verified'
                  : 'Saved business details not verified',
            ),
          ]),
          p([
            Component.text(
              data.confirmedDraft == null
                  ? 'Confirmation of your business details is required.'
                  : 'Confirmed business details',
            ),
          ]),
          p(classes: 's3e-muted', [
            Component.text(
              'Location information is provided separately from your confirmed business details.',
            ),
          ]),
          h4([Component.text('Selection confirmation')]),
          p([
            Component.text(
              saved == null
                  ? 'Saved decisions not verified'
                  : 'Existing confirmed decisions restored',
            ),
          ]),
          p(classes: 's3e-muted', [
            Component.text(
              'Additional research objective selection is currently unavailable.',
            ),
          ]),
          ActionButton(
            'Refresh information',
            variant: 'secondary',
            onClick: _reload,
          ),
          for (final notice in data.notices)
            p(classes: 's3e-warning', [Component.text(notice)]),
        ],
      ),
    ]);
  }

  Component _stat(String name, String value) => div(classes: 's3e-stat', [
    span([Component.text(name)]),
    strong([Component.text(value)]),
  ]);

  Component _concern(
    Stage3ResearchCandidate candidate,
    Stage3EvidenceReview data,
  ) {
    final strategy = data.declaration('M2V2-06'),
        sources = data.declaration('M2V2-08');
    final services = data.declaration('M2V2-15'),
        features = data.declaration('M2V2-16', field: 'features');
    final occasion = data.declaration('M2V2-07');
    final rows = <(String, String)>[
      if (candidate.id == 'AO01') ...[
        ('Location analysis', data.competitorEvidence),
        ('Business strategy', strategy),
        ('Supporting research', sources),
      ] else if (candidate.id == 'AO02') ...[
        ('Purchasing occasion', occasion),
        ('Offered services', services),
        (
          'Journey context',
          'Existing journey patterns and times are not verified by an area label',
        ),
      ] else if (candidate.id == 'AO03') ...[
        (
          'Selected property',
          data.propertyId.isEmpty ? 'No property selected' : data.propertyId,
        ),
        ('Offered services', services),
        (
          'Access limitations',
          'No physical barrier is inferred from missing data',
        ),
      ] else ...[
        ('Declared features', features),
        ('Supporting research', sources),
        (
          'Arrangement terms',
          'Confirm the comparable offer details before researching price acceptance.',
        ),
      ],
      (
        'Research relevance',
        'Potential relevance for owner review; not automatically established',
      ),
      ('Research availability', candidate.prerequisite),
    ];
    return article(
      classes: 's3e-card s3e-concern',
      attributes: {'aria-label': '${candidate.id} ${candidate.label}'},
      [
        span(
          classes: candidate.id == 'AO07'
              ? 's3e-badge s3e-badge--backlog'
              : 's3e-badge',
          [
            Component.text(
              candidate.id == 'AO07'
                  ? 'Disabled backlog'
                  : 'Potential research concern',
            ),
          ],
        ),
        h3([Component.text(candidate.title)]),
        p([
          strong([Component.text('Evidence: ')]),
          Component.text(
            candidate.id == 'AO01'
                ? '${data.competitorEvidence}. Business emphasis: $strategy. Reported customer-research sources: $sources.'
                : '${rows.take(3).map((r) => '${r.$1}: ${r.$2}').join('. ')}.',
          ),
        ]),
        p([
          strong([Component.text('Objective: ')]),
          Component.text(candidate.objective),
        ]),
        p([
          strong([Component.text('Proposed method: ')]),
          Component.text(candidate.method),
        ]),
        p(classes: 's3e-muted', [
          Component.text(
            'Related proposed research objective: ${candidate.label}',
          ),
        ]),
        details(classes: 's3e-audit', [
          summary([Component.text('More details')]),
          table([
            thead([
              tr([
                th([Component.text('Evidence source')]),
                th([Component.text('Result')]),
              ]),
            ]),
            tbody([
              for (final row in rows)
                tr([
                  td([Component.text(row.$1)]),
                  td([Component.text(row.$2)]),
                ]),
            ]),
          ]),
          p(classes: 's3e-muted', [
            Component.text(
              'These details explain why the research topic was suggested.',
            ),
          ]),
          p(classes: 's3e-provenance', [
            Component.text(
              'Property source: ${data.propertyId.isEmpty ? 'none' : data.propertyId} · feature snapshot: ${data.evidence?.featureSnapshotAt ?? 'not supplied'}',
            ),
          ]),
          p(classes: 's3e-provenance', [
            Component.text(
              data.sourceRef(
                candidate.id == 'AO01'
                    ? 'M2V2-06'
                    : candidate.id == 'AO02'
                    ? 'M2V2-07'
                    : candidate.id == 'AO03'
                    ? 'M2V2-15'
                    : 'M2V2-16',
              ),
            ),
          ]),
        ]),
        label(classes: 's3e-selection', [
          input<bool>(type: InputType.checkbox, disabled: true, checked: false),
          Component.text(
            candidate.id == 'AO07'
                ? 'AO07 is disabled backlog'
                : '${candidate.label} — selection unavailable',
          ),
        ]),
      ],
    );
  }
}
