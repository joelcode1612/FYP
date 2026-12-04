import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/listing/data/property_insights_api.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// The full-width location score overview card: the circular indicator, the
/// score's own interpretation, model provenance and measurement coverage as
/// quiet badges, and the research meaning of the score in a side panel.
///
/// The number comes from the backend's deployed-model output, rescaled to
/// 0-100. It is a *relative association index*: how closely this location
/// resembles the operating F&B sites the model learned from. It is never
/// presented as a success probability, a prediction confidence or a revenue
/// forecast — the meaning panel quotes the backend's own wording, which says
/// exactly that.
///
/// The band heading is a short label derived from the same value ranges the
/// backend's `score_band()` uses (75/60/40); the backend's own band sentence
/// stays beneath it as the score's interpretation, so the thresholds are the
/// backend's and only the two-to-four-word label is local.
///
/// When the backend cannot produce a score the card says so instead of
/// showing a placeholder, and when the artifact is not marked
/// production-ready the research-status warning stays visible.
class LocationFitScore extends StatelessComponent {
  final PropertyInsights insights;

  const LocationFitScore({super.key, required this.insights});

  @override
  Component build(BuildContext context) {
    final score = insights.score;

    return section(
      classes: 'sw-fit${score == null ? ' sw-fit--empty' : ''} sw-fit--overview',
      attributes: const {'aria-labelledby': 'sw-fit-title'},
      [
        div(
          classes: 'sw-fit__dial',
          attributes: {
            // Drives the conic-gradient sweep in CSS; absent when there is no
            // score so the dial renders empty rather than at zero.
            if (score != null) 'style': '--fit:${score.value}',
            'aria-hidden': 'true',
          },
          [
            div(classes: 'sw-fit__dial-inner', [
              strong([Component.text(score == null ? '—' : '${score.value}')]),
              span([Component.text(score == null ? '' : '/ ${score.scale}')]),
            ]),
          ],
        ),
        div(classes: 'sw-fit__body', [
          div(classes: 'sw-fit__eyebrow', [Component.text('Location similarity')]),
          h2(
            classes: 'sw-fit__title',
            attributes: const {'id': 'sw-fit-title'},
            [
              Component.text(
                score == null ? 'Score not available' : _bandLabel(score.value),
              ),
            ],
          ),
          if (score != null)
            p(classes: 'sw-fit__explain', [
              Component.text(
                // The backend's own band sentence is the score's
                // interpretation; a static similarity summary stands in only
                // when the backend supplied none.
                score.band.trim().isEmpty
                    ? 'This area has several characteristics similar to '
                        'locations where food businesses already operate.'
                    : score.band.trim(),
              ),
            ])
          else
            p(classes: 'sw-fit__explain', [
              Component.text(
                'A location score is not available for this property yet.',
              ),
            ]),
          if (score != null)
            div(classes: 'sw-fit__chips', [
              span(classes: 'sw-fit__chip', [
                span(
                  classes: 'sw-fit__chip-icon',
                  attributes: const {'aria-hidden': 'true'},
                  [const Icon('layers', size: 'sm')],
                ),
                Component.text('Model: ${insights.modelName}'),
              ]),
              if (_hasCoverage)
                span(
                  classes: 'sw-fit__chip'
                      '${insights.featureCoverage!.isComplete ? ' sw-fit__chip--ok' : ' sw-fit__chip--warn'}',
                  attributes: {
                    'aria-label': _coverageLabel,
                  },
                  [
                    span(
                      classes: 'sw-fit__chip-icon',
                      attributes: const {'aria-hidden': 'true'},
                      [
                        Icon(
                          insights.featureCoverage!.isComplete
                              ? 'check_circle'
                              : 'info',
                          size: 'sm',
                        ),
                      ],
                    ),
                    Component.text(_coverageLabel),
                  ],
                ),
            ]),
          if (insights.modelProductionReady == false)
            div(classes: 'sw-fit__warn', [
              Component.text(
                'Research status: this model is not marked production-ready, '
                'so treat this score as a research output.',
              ),
            ]),
          if (score != null)
            p(classes: 'sw-fit__audit', [Component.text(_auditLine())]),
        ]),
        if (score != null)
          aside(classes: 'sw-fit__meaning', [
            h3(classes: 'sw-fit__meaning-title', [
              span(
                classes: 'sw-fit__meaning-icon',
                attributes: const {'aria-hidden': 'true'},
                [const Icon('info', size: 'sm')],
              ),
              Component.text('What does this score mean?'),
            ]),
            p([Component.text(_meaning())]),
          ]),
      ],
    );
  }

  bool get _hasCoverage {
    final coverage = insights.featureCoverage;
    return coverage != null && coverage.featureCount > 0;
  }

  /// "64 / 64 measurements available" — the real counts from the backend's
  /// coverage block, never an assumed total.
  String get _coverageLabel {
    final coverage = insights.featureCoverage!;
    return '${coverage.availableFeatures} / ${coverage.featureCount} '
        'measurements available';
  }

  /// The score's interpretation as a short label. The thresholds mirror the
  /// backend's `score_band()` ranges; only the wording is local, and the
  /// backend's full band sentence is still shown beneath the heading.
  String _bandLabel(int value) {
    if (value >= 75) return 'High location similarity';
    if (value >= 60) return 'Moderate-to-high location similarity';
    if (value >= 40) return 'Mixed location similarity';
    return 'Low location similarity';
  }

  /// The research meaning of the score, quoting the backend's own wording
  /// (which explicitly denies success-probability status). The static
  /// sentence is only a fallback when the payload carries no meaning.
  String _meaning() {
    final meaning = insights.score?.meaning.trim() ?? '';
    return meaning.isNotEmpty
        ? meaning
        : 'A higher score means this location is more similar to areas '
            'where F&B businesses already operate, based on the '
            'geographical measurements the model reads.';
  }

  /// Which artifact produced the number and how complete its input row was.
  /// Kept small and last so the page can still be audited against the
  /// research artifact without the provenance dominating the block.
  String _auditLine() {
    final version = insights.modelVersion ?? '';
    final sha = insights.modelArtifactSha256 ?? '';
    final coverage = insights.featureCoverage;
    final parts = [
      'Model ${insights.modelName}',
      if (version.isNotEmpty) version,
      if (sha.length >= 12) 'artifact ${sha.substring(0, 12)}…',
      if (coverage != null && coverage.featureCount > 0)
        'features resolved ${coverage.availableFeatures}/${coverage.featureCount}',
    ];
    return parts.join(' · ');
  }
}
