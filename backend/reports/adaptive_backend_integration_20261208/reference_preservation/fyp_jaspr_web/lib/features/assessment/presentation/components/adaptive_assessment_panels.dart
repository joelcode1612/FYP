/// Shared presentation components for the adaptive-aware Stage 4 / Stage 5 UI.
///
/// These components are deliberately inert: they render backend-derived display
/// models and place existing authorized controls into explicit slots. They do
/// not call a model, publish a release, adopt a design, or invent a count.
/// Mounted parents own every action and every state transition.
library;

import 'package:jaspr/jaspr.dart';

enum AdaptiveUiTone { neutral, active, attention, done }

class AdaptiveUiStatus {
  const AdaptiveUiStatus(this.label, {this.tone = AdaptiveUiTone.neutral});

  final String label;
  final AdaptiveUiTone tone;
}

class AdaptiveActivity {
  const AdaptiveActivity({
    required this.label,
    required this.status,
    this.detail = '',
  });

  final String label, detail;
  final AdaptiveUiStatus status;
}

class AdaptiveQuestionView {
  const AdaptiveQuestionView({
    required this.label,
    required this.statement,
    required this.objective,
    required this.format,
    required this.options,
    required this.status,
    this.plannedApplicability,
    this.controls,
  });

  final String label, statement, objective, format;
  final List<String> options;
  final AdaptiveUiStatus status;
  final String? plannedApplicability;
  final Component? controls;
}

class AdaptiveRelationshipView {
  const AdaptiveRelationshipView({
    required this.objective,
    required this.source,
    required this.triggerLabels,
    required this.followUp,
    required this.explanation,
    required this.status,
  });

  final String objective, source, followUp, explanation;
  final List<String> triggerLabels;
  final AdaptiveUiStatus status;
}

class AdaptiveRequirement {
  const AdaptiveRequirement(this.label, this.status, {this.detail = ''});

  final String label, detail;
  final AdaptiveUiStatus status;
}

/// Backend-derived adaptive pattern state. The code and detail are copied from
/// the execution-contract response; the UI never decides whether a pattern is
/// prepared, adopted, blocked or unavailable.
class AdaptivePatternStatusView {
  const AdaptivePatternStatusView({
    required this.code,
    required this.state,
    required this.detail,
  });

  final String code, state, detail;

  factory AdaptivePatternStatusView.fromJson(Map<String, dynamic> json) {
    return AdaptivePatternStatusView(
      code: (json['code'] as String?) ?? '',
      state: (json['state'] as String?) ?? '',
      detail: (json['detail'] as String?) ?? '',
    );
  }

  AdaptiveUiStatus get status {
    switch (state) {
      case 'ADOPTED':
        return const AdaptiveUiStatus('Adopted', tone: AdaptiveUiTone.done);
      case 'PREPARED':
        return const AdaptiveUiStatus('Prepared', tone: AdaptiveUiTone.active);
      case 'BLOCKED':
        return const AdaptiveUiStatus(
          'Blocked',
          tone: AdaptiveUiTone.attention,
        );
      case 'AVAILABLE':
        return const AdaptiveUiStatus('Available', tone: AdaptiveUiTone.active);
      default:
        return const AdaptiveUiStatus('Not available');
    }
  }
}

const Map<String, String> adaptivePatternLabels = {
  'P01': 'P01 Screen-out',
  'P02': 'P02 Conditional branching',
  'P03': 'P03 Skip logic',
  'P04': 'P04 Early completion',
  'P05': 'P05 Normal completion',
};

Component _el(
  String tag,
  List<Component> children, {
  String? cls,
  Map<String, String> attrs = const {},
}) => Component.element(
  tag: tag,
  classes: cls,
  attributes: attrs,
  children: children,
);

Component _t(String text) => Component.text(text);

Component _p(String text) => _el('p', [_t(text)]);

Component _status(AdaptiveUiStatus status) => _el(
  'span',
  [_t(status.label)],
  cls: 'sw-status',
  attrs: {'data-tone': status.tone.name},
);

Component _head(String title, AdaptiveUiStatus status) => _el('div', [
  _el('h2', [_t(title)]),
  _status(status),
], cls: 'sw-head');

Component _metric(String label, String value) => _el('div', [
  _el('strong', [_t(value)]),
  _el('span', [_t(label)]),
], cls: 'sw-metric');

Component _row(String label, String detail, AdaptiveUiStatus status) =>
    _el('div', [
      _el('div', [
        _el('strong', [_t(label)]),
        if (detail.isNotEmpty) _el('span', [_t(detail)], cls: 'sw-note'),
      ]),
      _status(status),
    ], cls: 'sw-row');

Component _pending(String message) =>
    _el('div', [_t(message)], cls: 'sw-pending', attrs: {'role': 'status'});

List<Component> _patternRows(List<AdaptivePatternStatusView> patterns) => [
  if (patterns.isEmpty)
    _pending('Adaptive pattern status has not been read.')
  else
    for (final pattern in patterns)
      _row(
        adaptivePatternLabels[pattern.code] ??
            (pattern.code.isEmpty ? 'Adaptive pattern' : pattern.code),
        pattern.detail,
        pattern.status,
      ),
];

/// Every panel is wrapped in the stylesheet scope, so the supplied class names
/// cannot leak into the rest of the assessment workspace.
Component _panel(List<Component> children) =>
    _el('div', [_el('section', children, cls: 'sw-panel')], cls: 'sw-adaptive');

String _n(int? value) => value?.toString() ?? '—';

/// Mount inside StageFourQuestionDevelopment. All counts must be current
/// persisted assessment / revision / pool values. A saved count is NOT a
/// confirmed count.
class AdaptiveGenerationPanel extends StatelessComponent {
  const AdaptiveGenerationPanel({
    required this.requested,
    required this.saved,
    required this.status,
    required this.activities,
    this.recoveryDetail,
    this.controls,
    this.loading,
    super.key,
  });

  final int? requested, saved;
  final AdaptiveUiStatus status;
  final List<AdaptiveActivity> activities;
  final String? recoveryDetail;
  final Component? controls, loading;

  @override
  Component build(BuildContext context) {
    final target = requested;
    final actual = saved;
    final valid = target != null && target > 0 && actual != null && actual >= 0;
    final remaining = valid ? (target - actual).clamp(0, target).toInt() : null;
    final progress = valid ? actual.clamp(0, target).toInt() : null;
    return _panel([
      _head('Question generation', status),
      _p(
        'Measurements are planned automatically from the approved research objectives. Conditional relationships are evaluated only after the question pool is confirmed.',
      ),
      ?loading,
      _el('div', [
        _metric('Requested', _n(target)),
        _metric('Saved', _n(actual)),
        _metric('Remaining slots', _n(remaining)),
      ], cls: 'sw-metrics'),
      if (valid) ...[
        _el('div', [_t('$actual of $target questions saved')], cls: 'sw-note'),
        _el(
          'progress',
          [],
          cls: 'sw-progress',
          attrs: {
            'max': '$target',
            'value': '$progress',
            'aria-label': 'Saved question progress',
          },
        ),
      ],
      if (activities.isEmpty)
        _pending('No execution activity is available.')
      else
        for (final activity in activities)
          _row(activity.label, activity.detail, activity.status),
      if (recoveryDetail != null)
        _el('div', [
          _el('strong', [_t('Targeted recovery')]),
          _p(recoveryDetail!),
        ], cls: 'sw-callout'),
      if (controls != null) _el('div', [controls!], cls: 'sw-actions'),
    ]);
  }
}

class AdaptiveQuestionReviewPanel extends StatelessComponent {
  const AdaptiveQuestionReviewPanel({
    required this.questions,
    required this.status,
    this.controls,
    this.loading,
    super.key,
  });

  final List<AdaptiveQuestionView> questions;
  final AdaptiveUiStatus status;
  final Component? controls, loading;

  @override
  Component build(BuildContext context) => _panel([
    _head('Review questions', status),
    _p(
      'Review the saved questions before confirming the questionnaire pool. Saved, approved and confirmed are distinct states.',
    ),
    ?loading,
    if (questions.isEmpty)
      _pending('Question details are not available in this state.')
    else
      for (final question in questions)
        _el('details', [
          _el('summary', [
            _t(
              '${question.label} · ${question.objective} — ${question.statement}',
            ),
          ]),
          _el('div', [_t(question.format)], cls: 'sw-tag'),
          _status(question.status),
          if (question.options.isNotEmpty)
            _el('ul', [
              for (final option in question.options) _el('li', [_t(option)]),
            ], cls: 'sw-options'),
          if (question.plannedApplicability != null)
            _p(
              'Planned applicability (not adopted): ${question.plannedApplicability}',
            ),
          if (question.controls != null)
            _el('div', [question.controls!], cls: 'sw-actions'),
        ]),
    if (controls != null) _el('div', [controls!], cls: 'sw-actions'),
  ]);
}

/// Mount in the Stage 4 adaptive-routing panel, after question confirmation.
class AdaptiveDesignSummaryPanel extends StatelessComponent {
  const AdaptiveDesignSummaryPanel({
    required this.status,
    required this.relationships,
    this.confirmedCount,
    this.validatedCount,
    this.independentCount,
    this.unresolvedCount,
    this.lengthLabel,
    this.waitingReason,
    this.controls,
    this.loading,
    super.key,
  });

  final AdaptiveUiStatus status;
  final List<AdaptiveRelationshipView> relationships;
  final int? confirmedCount, validatedCount, independentCount, unresolvedCount;
  final String? lengthLabel, waitingReason;
  final Component? controls, loading;

  @override
  Component build(BuildContext context) => _panel([
    _head('Adaptive Design', status),
    _p(
      'Review when a follow-up is applicable and when it is skipped. Proposed relationships are never shown as adopted.',
    ),
    ?loading,
    _el('div', [
      _metric('Confirmed', _n(confirmedCount)),
      _metric('Validated rules', _n(validatedCount)),
      _metric('Independent', _n(independentCount)),
    ], cls: 'sw-metrics'),
    if (unresolvedCount != null)
      _p('Unresolved requirements: $unresolvedCount'),
    if (lengthLabel != null)
      _p('Applicable questionnaire length: $lengthLabel'),
    if (waitingReason != null) _pending(waitingReason!),
    if (relationships.isEmpty)
      _pending('No adaptive relationship is available in this state.')
    else
      for (final relationship in relationships)
        _el('details', [
          _el('summary', [
            _t('${relationship.objective} · ${relationship.source}'),
          ]),
          _status(relationship.status),
          _el('div', [
            _el('strong', [_t('When the respondent selects')]),
            _p(
              relationship.triggerLabels.isEmpty
                  ? 'No conditional trigger — this question is independently applicable.'
                  : relationship.triggerLabels.join(' / '),
            ),
            _el('strong', [_t('Ask: ${relationship.followUp}')]),
            _p(relationship.explanation),
          ], cls: 'sw-rule'),
        ]),
    if (controls != null) _el('div', [controls!], cls: 'sw-actions'),
  ]);
}

class AdaptiveExecutionPolicyPanel extends StatelessComponent {
  const AdaptiveExecutionPolicyPanel({
    required this.status,
    required this.requirements,
    this.patterns = const [],
    this.waitingReason,
    this.controls,
    this.loading,
    super.key,
  });

  final AdaptiveUiStatus status;
  final List<AdaptiveRequirement> requirements;
  final List<AdaptivePatternStatusView> patterns;
  final String? waitingReason;
  final Component? controls, loading;

  @override
  Component build(BuildContext context) => _panel([
    _head('Questionnaire execution policy', status),
    _p(
      'The governed EGD-CS policy determines evidence obligations, conditional traversal and completion.',
    ),
    ?loading,
    if (waitingReason != null) _pending(waitingReason!),
    if (requirements.isEmpty)
      _pending('Execution policy requirements have not been read.')
    else
      for (final requirement in requirements)
        _row(requirement.label, requirement.detail, requirement.status),
    _el('h3', [_t('Adaptive patterns')]),
    ..._patternRows(patterns),
    if (controls != null) _el('div', [controls!], cls: 'sw-actions'),
  ]);
}

/// Presentation only: no machine generation and no publication call. The
/// mounted Stage 5 parent supplies its existing preview and publish controls
/// only when the current backend readiness and binding allow them.
class AdaptivePublicationPanel extends StatelessComponent {
  const AdaptivePublicationPanel({
    required this.status,
    required this.requirements,
    required this.backendReady,
    required this.releasePublished,
    required this.currentBinding,
    this.patterns = const [],
    this.confirmedCount,
    this.ruleCount,
    this.objectiveCount,
    this.lengthLabel,
    this.targetControl,
    this.previewControl,
    this.publishControl,
    this.loading,
    super.key,
  });

  final AdaptiveUiStatus status;
  final List<AdaptiveRequirement> requirements;
  final bool backendReady, releasePublished, currentBinding;
  final List<AdaptivePatternStatusView> patterns;
  final int? confirmedCount, ruleCount, objectiveCount;
  final String? lengthLabel;
  final Component? targetControl, previewControl, publishControl, loading;

  @override
  Component build(BuildContext context) {
    final canPublish =
        backendReady && currentBinding && !releasePublished && loading == null;
    return _panel([
      _head('Review and Publish', status),
      _p(
        'Review the compiled questionnaire. Publishing is available only when the current backend readiness and exact release binding are satisfied.',
      ),
      ?loading,
      _el('div', [
        _metric('Confirmed questions', _n(confirmedCount)),
        _metric('Adopted rules', _n(ruleCount)),
        _metric('Research objectives', _n(objectiveCount)),
      ], cls: 'sw-metrics'),
      if (lengthLabel != null)
        _p('Applicable questionnaire length: $lengthLabel'),
      ?targetControl,
      _el('h3', [_t('Publication requirements')]),
      if (requirements.isEmpty)
        _pending('Publication requirements have not been read.')
      else
        for (final requirement in requirements)
          _row(requirement.label, requirement.detail, requirement.status),
      _el('h3', [_t('Adaptive patterns')]),
      ..._patternRows(patterns),
      if (!backendReady || !currentBinding)
        _pending('Complete current Stage 4 preparation before publishing.'),
      _el('div', [
        ?previewControl,
        if (canPublish && publishControl != null)
          publishControl!
        else if (!releasePublished)
          _el(
            'button',
            [_t('Publish Questionnaire')],
            cls: 'sw-primary',
            attrs: {'type': 'button', 'disabled': '', 'aria-disabled': 'true'},
          ),
      ], cls: 'sw-actions'),
      if (releasePublished && currentBinding) _p('Current release published.'),
    ]);
  }
}
