/// The status chip on a Stage 4 section header.
///
/// One component so the collapsed header has exactly one way to render a status,
/// and so the rendering can be tested without mounting the whole dashboard.
///
/// The chip is deliberately quiet: only [Stage4SectionStatus.completed] is blue
/// and iconified, because the point of the indicator is that a finished section
/// is the one thing the eye lands on. Every other state reuses the muted text or
/// the dashboard's existing amber/red tones.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_section_status.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

class Stage4SectionStatusChip extends StatelessComponent {
  const Stage4SectionStatusChip(
    this.indicator, {
    this.asChip = false,
    super.key,
  });

  final Stage4SectionIndicator indicator;

  /// The approved reference draws the same verdict twice: as a bare header
  /// status on the collapsed summary, and as a bordered `status-chip` inside
  /// the section body. Only the class differs — the wording, tone and icon all
  /// still come from the one [Stage4SectionIndicator].
  final bool asChip;

  @override
  Component build(BuildContext context) => span(
    classes: asChip
        ? 'status-chip ${indicator.tone}'
        : 's4d-dash__summary-state ${indicator.tone}',
    // A status, not a heading: announced when it changes, without stealing the
    // section title's place in the outline.
    attributes: const {'role': 'status'},
    [
      if (indicator.icon case final String icon)
        Icon(icon, size: 'sm', filled: indicator.isFilled),
      span([Component.text(indicator.label)]),
    ],
  );
}
