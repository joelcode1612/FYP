import 'package:jaspr/dom.dart';
import '../../data/restored_v3_objectives.dart';
import 'package:jaspr/jaspr.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

/// Source-exact backend projections. No local decisions or invented findings.
class RestoredV3DiagnosisView extends StatefulComponent {
  final Map<String, dynamic> initial;
  const RestoredV3DiagnosisView({required this.initial, super.key});
  @override
  State<RestoredV3DiagnosisView> createState() => _DiagnosisState();
}

class _DiagnosisState extends State<RestoredV3DiagnosisView> {
  late Map<String, dynamic> data;
  String? busy, error;
  @override
  void initState() {
    super.initState();
    data = component.initial;
  }

  @override
  void didUpdateComponent(covariant RestoredV3DiagnosisView oldComponent) {
    super.didUpdateComponent(oldComponent);
    if (oldComponent.initial != component.initial) {
      data = component.initial;
      busy = null;
      error = null;
    }
  }

  List<Map> rows(String key) =>
      (data[key] as List? ?? []).whereType<Map>().toList();
  Future<void> decide(Map card, String value) async {
    if (busy != null || card['can_decide'] != true) return;
    final id = data['assessment_id'];
    setState(() {
      busy = '${card['id']}';
      error = null;
    });
    try {
      final saved = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/$id/restored-v3-justifications/${card['id']}/decision',
        method: 'POST',
        body: {
          'confirmation_id': data['confirmation_id'],
          'assessment_revision': data['assessment_revision'],
          'context_packet_hash': data['context_packet_hash'],
          'justification_sha256': card['justification_sha256'],
          'decision': value,
        },
      );
      if (saved['ok'] != true) {
        throw StateError(
          'The decision was not confirmed by the server. Reload before retrying.',
        );
      }
      final loaded = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/$id/restored-v3-review',
      );
      if (loaded['ok'] != true || loaded['body'] is! Map<String, dynamic>) {
        throw StateError(
          'The saved decision could not be read back. Reload this page to verify it.',
        );
      }
      if (mounted) {
        setState(() => data = loaded['body'] as Map<String, dynamic>);
      }
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  Component line(String label, Object? value) => p([
    strong([Component.text('$label: ')]),
    Component.text('${value ?? 'Not available'}'),
  ]);
  @override
  Component build(BuildContext context) {
    final findings = rows('findings'), objectives = rows('objectives');
    final permanent = objectives
        .where((o) => o['scope'] == 'Permanent')
        .toList();
    if (permanent.isEmpty) permanent.addAll(restoredV3PermanentDefinitions);
    final approved = findings.where((f) => f['decision'] == 'APPROVED').length;
    final rejected = findings.where((f) => f['decision'] == 'REJECTED').length;
    return div(classes: 's3e-layout', [
      div(classes: 's3e-main', [
        if (error != null)
          p(attributes: {'role': 'alert'}, [Component.text(error!)]),
        if (data['status'] != 'READY')
          section(classes: 's3e-card', [
            span(classes: 's3e-tag', [Component.text('Review held')]),
            h3([Component.text('Restored V3 confirmation required')]),
            p([
              Component.text(
                data['code'] == 'RESTORED_V3_INSTRUMENT_REQUIRED'
                    ? 'This assessment uses a historical M2 instrument. Its saved answers and decisions remain preserved. A registered Restored V3 questionnaire and matching confirmed business context are required before reviewing V3 research justifications.'
                    : 'The current Restored V3 confirmation and business context could not be verified. No diagnosis or decision has been substituted.',
              ),
            ]),
            line('Status', data['code']),
          ]),
        if (permanent.isNotEmpty)
          section(classes: 's3e-card', [
            h3([Component.text('Six permanent objectives')]),
            p([
              Component.text(
                'Included and non-removable. Approval does not establish measurement readiness.',
              ),
            ]),
            div(classes: 's3e-fixed', [
              for (final o in permanent)
                article(classes: 's3e-fixed-item', [
                  span(classes: 's3e-code', [Component.text('${o['id']}')]),
                  h4([Component.text('${o['name']}')]),
                  p([Component.text('${o['definition']}')]),
                  span(classes: 's3e-included', [Component.text('✓ Included')]),
                  line('Measurement readiness', o['status'] ?? 'Not verified'),
                ]),
            ]),
          ]),
        for (final f in findings)
          Builder(builder: (context) {
            // A mandatory (permanent) objective is part of the fixed instrument:
            // it is shown for completeness and never carries an owner decision,
            // because there is nothing to authorize. Rendering "Decision:
            // PENDING" beside it implied an action the owner cannot take.
            final definition = f['objective_definition'] as Map?;
            final mandatory = definition?['scope'] == 'Permanent';
            return article(classes: 's3e-card s3e-concern', [
              span(classes: 's3e-tag', [Component.text('${f['status']}')]),
              if (mandatory)
                span(classes: 's3e-tag s3e-tag--fixed', [
                  Component.text('Mandatory objective'),
                ]),
              h3([Component.text('${f['title']}')]),
              line('Evidence', f['evidence_text']),
              line('Objective', f['obj']),
              line('Method', f['method']),
              line('Related objective', f['map']),
              // An unevaluated coverage check is not a finding that the
              // objective is missing. Say so plainly instead of showing an
              // empty justification row that reads like a definitive answer.
              line(
                'Research justification',
                '${f['coverage_explanation'] ?? ''}'.trim().isEmpty
                    ? 'Coverage not evaluated'
                    : f['coverage_explanation'],
              ),
              line('Measurement readiness', definition?['status']),
              line(
                'Decision',
                mandatory ? 'Not required — mandatory objective' : f['decision'],
              ),
              if (mandatory)
                p([
                  Component.text(
                    'This objective is fixed by the research instrument. It is displayed for completeness and cannot be approved, rejected or removed here.',
                  ),
                ]),
              if (f['decision_applicability'] == 'REVALIDATION_REQUIRED')
                p([
                  Component.text(
                    'Historical decision retained. Its source has changed and requires separate revalidation.',
                  ),
                ]),
              if (f['reviewable'] == true && !mandatory)
                div(classes: 's3v-actions', [
                  button(
                    classes: 'btn s3v-reject',
                    disabled: f['can_decide'] != true || busy != null,
                    onClick: () => decide(f, 'REJECTED'),
                    [Component.text('Reject')],
                  ),
                  button(
                    classes: 'btn btn--primary',
                    disabled: f['can_decide'] != true || busy != null,
                    onClick: () => decide(f, 'APPROVED'),
                    [
                      Component.text(
                        busy == '${f['id']}' ? 'Saving…' : '✓ Approve objective',
                      ),
                    ],
                  ),
                ]),
              details([
                summary([Component.text('Routing audit')]),
                for (final ev in (f['ev'] as List? ?? []))
                  if (ev is List && ev.length >= 2) line('${ev[0]}', ev[1]),
                line('Confirmed revision', data['assessment_revision']),
                line('Confirmation', data['confirmation_id']),
                line('Context', data['context_packet_hash']),
                line('Source revision', data['rules_source_sha256']),
                line('Justification', f['justification_sha256']),
              ]),
            ]);
          }),
        if (data['status'] == 'READY')
          details(classes: 's3e-card', [
            summary([
              Component.text('All adaptive rules and diagnostic routing'),
            ]),
            for (final r in rows('routing'))
              line('${r['id']} · ${r['outcome']}', r['reason']),
          ]),
      ]),
      aside(classes: 's3e-rail', [
        section(classes: 's3e-card', [
          h3([Component.text('Review summary')]),
          line(
            'Business context',
            data['status'] == 'READY' ? 'Current and confirmed' : 'Held',
          ),
          line('Permanent objectives', permanent.length),
          line(
            'Approved justifications',
            data['history_available'] == true ? approved : 'Unknown',
          ),
          line(
            'Rejected justifications',
            data['history_available'] == true ? rejected : 'Unknown',
          ),
          line(
            'Pending justifications',
            findings
                .where(
                  (f) => f['reviewable'] == true && f['decision'] == 'PENDING',
                )
                .length,
          ),
          p([
            Component.text(
              'Approval records agreement with the justification. It does not approve questionnaire coverage, establish scientific readiness or authorize backlog objectives.',
            ),
          ]),
          p([Component.text('AO04–AO07 remain backlog. No live LLM is used.')]),
        ]),
        if (rows('history').isNotEmpty)
          details(classes: 's3e-card', [
            summary([Component.text('Preserved decision history')]),
            for (final r in rows('history'))
              line(
                '${r['finding_key']} · revision ${r['assessment_revision']}',
                r['decision'],
              ),
          ]),
      ]),
    ]);
  }
}
