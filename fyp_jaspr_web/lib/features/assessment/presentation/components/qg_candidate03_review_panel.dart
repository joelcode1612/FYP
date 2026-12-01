library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:sitewise_jaspr_web/core/utils/web_api_client.dart';

/// Read-only current-confirmation cloud evaluation. No generation action here.
class QgCandidate03ReviewPanel extends StatefulComponent {
  const QgCandidate03ReviewPanel({super.key, required this.assessmentId});
  final String assessmentId;
  @override
  State<QgCandidate03ReviewPanel> createState() => _QgCandidate03State();
}

class _QgCandidate03State extends State<QgCandidate03ReviewPanel> {
  Map<String, dynamic>? _saved;
  bool _loading = true;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() { _loading = true; _failed = false; });
    try {
      final saved = await const WebApiClient().get(
        '/api/v1/m2/assessments/${component.assessmentId}/qg-candidate03-evaluation',
      );
      if (!mounted) return;
      setState(() { _saved = saved; _loading = false; });
    } catch (_) {
      if (!mounted) return;
      setState(() { _failed = true; _loading = false; });
    }
  }

  @override
  Component build(BuildContext context) {
    final saved = _saved;
    final output = saved?['output'] is Map
        ? Map<String, dynamic>.from(saved!['output'] as Map) : null;
    return section(classes: 'panel asw-inline', [
      div(classes: 'panel__body stack stack--sm', [
        h3([Component.text('Customer question pool · candidate evaluation')]),
        if (_loading) p([Component.text('Loading the saved evaluation…')])
        else if (_failed) p([Component.text('The saved evaluation could not be read. Sign in and refresh to try the read again.')])
        else if (output == null) p([Component.text('No saved candidate evaluation is available for this confirmation.')])
        else ...[
          p([Component.text('Saved evaluation · revision ${saved!['assessment_revision']} · ${saved['model_requested']}')]),
          p(classes: 's4-blocked', [Component.text('Question generation is held. No new questions were created. Existing questions and review decisions are preserved.')]),
          p(classes: 'sr-muted', [Component.text('Potential coverage is uncertain; approved coverage is absent. This evaluation does not authorize customer delivery or report publication.')]),
          details([
            summary([Component.text('Baseline candidate review · 13 questions')]),
            for (final row in output['question_evaluations'] as List<dynamic>)
              p([Component.text('${row['question_id']} · ${row['decision']} — ${row['reason']}')]),
          ]),
          details([
            summary([Component.text('Fixed objectives and remaining requirements')]),
            for (final row in output['objective_coverage'] as List<dynamic>)
              p([Component.text('${row['objective_id']} · potential ${row['potential']} · approved ${row['approved']} — ${row['reason']}')]),
            for (final row in output['unresolved_requirements'] as List<dynamic>)
              p([Component.text('${row['objective_id']} — ${row['requirement']}')]),
          ]),
          p(classes: 'sr-muted', [Component.text('19 source-authority records: 4 recorded as resolved; ${(output['unresolved_conflict_refs'] as List<dynamic>).length} not recorded as resolved. No new authority was granted.')]),
        ],
        button(classes: 'btn btn--ghost', onClick: _loading ? null : () => _load(), [Component.text('Refresh saved result')]),
      ]),
    ]);
  }
}
