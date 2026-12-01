/// V7 receipt rendering. All statuses come from server readback; no local
/// approvals, simulated generation, timers or completion percentages.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

class QgV7ReviewPanel extends StatelessComponent {
  const QgV7ReviewPanel({super.key, this.receipt});

  /// A versioned, owner-authorized server projection. Null means no V7
  /// readback exists. This panel never treats legacy candidate rows as V7.
  final Map<String, dynamic>? receipt;

  @override
  Component build(BuildContext context) {
    final saved = receipt;
    if (saved == null || saved['contract_version'] != 'qg-v7-draft-02') {
      return section(classes: 'panel asw-inline', [
        div(classes: 'panel__body stack stack--sm', [
          h3([Component.text('QG V7 · awaiting integration')]),
          p(classes: 'sr-muted', [
            Component.text(
              'No verified V7 result is available for this confirmation. '
              'The restored business context, objective permissions and fixed '
              'question bank must be connected before V7 can generate questions.',
            ),
          ]),
        ]),
      ]);
    }
    final output = saved['output'] as Map<String, dynamic>;
    final coverage = output['objective_coverage'] as List<dynamic>;
    final generated = output['generated_questions'] as List<dynamic>;
    final unresolved = output['unresolved_requirements'] as List<dynamic>;
    final fixed = output['question_evaluations'] as List<dynamic>;
    return section(classes: 'stack stack--md', [
      section(classes: 'panel asw-inline', [
        div(classes: 'panel__body stack stack--sm', [
          h3([Component.text('QG V7 · questionnaire review')]),
          p(classes: 'sr-muted', [
            Component.text('Fixed questions are view-only. Drafts require semantic review. '
                'Question approval does not authorize customer delivery.'),
          ]),
          details([
            summary([Component.text('Fixed question assessment · view only')]),
            for (final item in fixed)
              p([Component.text('${item['question_id']} · ${item['assessment']} — ${item['evidence']}')]),
          ]),
        ]),
      ]),
      for (final objective in coverage)
        section(classes: 'panel asw-inline', [
          div(classes: 'panel__body stack stack--sm', [
            h4([Component.text('${objective['objective_id']} · ${objective['status']}')]),
            p([Component.text('${objective['evidence']}')]),
            for (final item in generated.where((q) => q['objective_id'] == objective['objective_id']))
              div(classes: 'stack stack--sm', [
                p([Component.text('${item['stem']}')]),
                p(classes: 'sr-muted', [Component.text('${item['measurement_purpose']} — ${item['rationale']}')]),
                ul([
                  for (final option in item['options'] as List<dynamic>)
                    li([Component.text('${option['code']} · ${option['label']}')]),
                ]),
                p(classes: 'sr-muted', [Component.text('Obligation: ${item['obligation']} · Pending owner review')]),
              ]),
            for (final requirement in unresolved.where((entry) => entry['objective_id'] == objective['objective_id']))
              p(classes: 's4-blocked', [Component.text('${requirement['reason']} · ${requirement['requirement']}')]),
          ]),
        ]),
    ]);
  }
}
