import 'package:jaspr/dom.dart';
import '../../data/restored_v3_objectives.dart';
import 'package:jaspr/jaspr.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

/// The authenticated GET/POST boundary. Injected in tests so the decision
/// contract (including the 409 reconciliation) can be exercised without a
/// live backend; production uses [WebAuth.requestDetailed].
typedef RestoredV3Request =
    Future<Map<String, dynamic>> Function(
      String path, {
      String method,
      Map<String, dynamic>? body,
    });

/// Source-exact backend projections. No local decisions or invented findings.
class RestoredV3DiagnosisView extends StatefulComponent {
  final Map<String, dynamic> initial;

  /// The marketplace assessment the workspace stepper is bound to. The review
  /// payload's `assessment_id` is the linked M2 id, which is not a change-bus
  /// key; carrying this id separately keeps the two surfaces in step.
  final String marketplaceAssessmentId;

  /// Lets the stage re-read the full evidence review after this view has
  /// reconciled a decision with the server, without a browser reload.
  final void Function()? onReviewReconciled;

  /// See [RestoredV3Request]. Never used to invent a decision or a receipt.
  final RestoredV3Request? request;

  const RestoredV3DiagnosisView({
    required this.initial,
    required this.marketplaceAssessmentId,
    this.onReviewReconciled,
    this.request,
    super.key,
  });
  @override
  State<RestoredV3DiagnosisView> createState() => _DiagnosisState();
}

class _DiagnosisState extends State<RestoredV3DiagnosisView> {
  late Map<String, dynamic> data;
  String? busy, error;

  /// Set synchronously before the first await. The backend treats every first
  /// decision as final, so a second click while one is in flight must never
  /// reach the POST route.
  String? _submittingFindingId;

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
      _retrying = false;
    }
  }

  /// Set while a retry of an unavailable review is in flight, so the retry
  /// control cannot double-fire.
  bool _retrying = false;

  /// Re-reads an unavailable review from the same GET route. Only the server's
  /// authoritative body is accepted; a repeated failure keeps the unavailable
  /// state with an accurate message instead of inventing review data.
  Future<void> _retryReview() async {
    if (_retrying) return;
    final assessmentId = '${data['assessment_id'] ?? ''}';
    if (assessmentId.isEmpty) return;
    _retrying = true;
    if (mounted) setState(() => error = null);
    try {
      final loaded = await _request(
        '/api/v1/m2/assessments/$assessmentId/restored-v3-review',
      );
      final body = loaded['ok'] == true && loaded['body'] is Map<String, dynamic>
          ? loaded['body'] as Map<String, dynamic>
          : null;
      if (body != null && '${body['assessment_id']}' == assessmentId) {
        if (mounted) setState(() => data = body);
        component.onReviewReconciled?.call();
        return;
      }
      if (mounted) {
        setState(() =>
            error = 'The review is still unavailable. Please try again later.');
      }
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    } finally {
      _retrying = false;
      if (mounted) setState(() {});
    }
  }

  Future<Map<String, dynamic>> _request(
    String path, {
    String method = 'GET',
    Map<String, dynamic>? body,
  }) {
    final injected = component.request;
    if (injected != null) {
      return injected(path, method: method, body: body);
    }
    return WebAuth.requestDetailed(path, method: method, body: body);
  }

  List<Map> rows(String key) =>
      (data[key] as List? ?? []).whereType<Map>().toList();

  Map? _finding(String id) {
    for (final finding in rows('findings')) {
      if (_value(finding['id'], '') == id) return finding;
    }
    return null;
  }

  static String? _failureCode(Map<String, dynamic> result) {
    final code = result['code'];
    if (code is String) return code;
    final body = result['body'];
    if (body is Map) {
      final detail = body['detail'];
      if (detail is Map && detail['code'] is String) {
        return detail['code'] as String;
      }
    }
    return null;
  }

  /// Replaces local review state with the server's authoritative answer. Used
  /// after a saved decision and after a 409, so neither a stale component nor
  /// another session's write can keep a decision control on screen.
  Future<void> _reconcileReview() async {
    final assessmentId = data['assessment_id'];
    final loaded = await _request(
      '/api/v1/m2/assessments/$assessmentId/restored-v3-review',
    );
    if (loaded['ok'] != true || loaded['body'] is! Map<String, dynamic>) {
      throw StateError(
        'The review state could not be read back. Reload this page to verify it.',
      );
    }
    final body = loaded['body'] as Map<String, dynamic>;
    if ('${body['assessment_id']}' != '$assessmentId') {
      throw StateError(
        'The review response belongs to another assessment. Reload this page to verify it.',
      );
    }
    if (mounted) setState(() => data = body);
    component.onReviewReconciled?.call();
  }

  Future<void> decide(Map card, String value) async {
    final findingId = _value(card['id'], '');
    if (_submittingFindingId != null || findingId.isEmpty) return;
    // The clicked [card] belongs to the last render. Re-read the finding from
    // the current server-owned review before attempting any write.
    final current = _finding(findingId);
    if (current == null || current['can_decide'] != true) return;
    final id = data['assessment_id'];
    _submittingFindingId = findingId;
    if (mounted) {
      setState(() {
        busy = findingId;
        error = null;
      });
    }
    try {
      final saved = await _request(
        '/api/v1/m2/assessments/$id/restored-v3-justifications/$findingId/decision',
        method: 'POST',
        body: {
          'confirmation_id': data['confirmation_id'],
          'assessment_revision': data['assessment_revision'],
          'context_packet_hash': data['context_packet_hash'],
          'justification_sha256': current['justification_sha256'],
          'decision': value,
        },
      );
      if (saved['ok'] != true) {
        if (_failureCode(saved) == 'V3_DECISION_ALREADY_FINAL') {
          // A first decision already exists. The POST protection stays intact;
          // reconcile from GET and let the recorded decision replace the
          // controls instead of asking the owner to retry an impossible write.
          await _reconcileReview();
          if (mounted) {
            setState(
              () => error =
                  'This decision was already recorded. The saved decision is shown below.',
            );
          }
          return;
        }
        throw StateError(
          '${saved['message'] ?? 'The decision was not confirmed by the server.'}',
        );
      }
      // Only the server owns the Stage 3 verdict. Announce the persisted write
      // so the workspace re-reads that verdict and repaints the shared stepper.
      AssessmentChangeBus.instance.notify(
        component.marketplaceAssessmentId,
        reason: 'restored-v3-decision',
      );
      // Apply the receipt from the accepted POST immediately, so even a failed
      // readback cannot leave a second decision control active.
      final receipt = saved['body'] is Map
          ? (saved['body'] as Map)['receipt']
          : null;
      if (receipt is Map && mounted) {
        setState(() {
          final findings = rows(
            'findings',
          ).map((f) => Map<String, dynamic>.from(f)).toList();
          for (final f in findings) {
            if (_value(f['id'], '') == findingId) {
              f['decision'] = value;
              f['decision_receipt'] = Map<String, dynamic>.from(receipt);
              f['decision_applicability'] = 'CURRENT';
              f['can_decide'] = false;
            }
          }
          data = {...data, 'findings': findings};
        });
      }
      await _reconcileReview();
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    } finally {
      _submittingFindingId = null;
      if (mounted) setState(() => busy = null);
    }
  }

  Component line(String label, Object? value) => p([
    strong([Component.text('$label: ')]),
    Component.text(_value(value)),
  ]);

  String _value(Object? value, [String fallback = 'Not available']) {
    if (value == null) return fallback;
    final text = '$value';
    return text.trim().isEmpty ? fallback : text;
  }

  /// Presentation of the server's recorded decision. Nothing here creates a
  /// decision: a finding only gets controls when `can_decide` is true.
  String _decisionWord(Object? decision) => switch ('$decision') {
    'APPROVED' => 'Approved',
    'REJECTED' => 'Rejected',
    _ => 'Pending',
  };

  String _decisionRecordText(Map finding) {
    final decision = _decisionWord(finding['decision']);
    return switch (_value(finding['decision_applicability'], 'NO_DECISION')) {
      'REVALIDATION_REQUIRED' =>
        'Historical decision: $decision — REVALIDATION_REQUIRED. No reversal is accepted.',
      'REVALIDATED' => 'Decision retained: $decision — REVALIDATED.',
      'CURRENT' => 'Decision recorded: $decision — CURRENT.',
      _ => 'No decision recorded for this finding.',
    };
  }

  bool _eligibleForStage4(Map finding) =>
      finding['decision'] == 'APPROVED' &&
      [
        'CURRENT',
        'REVALIDATED',
      ].contains(_value(finding['decision_applicability'], 'CURRENT'));

  /// The reference pairs each finding with the rules that produced it. This is
  /// presentation grouping only: the rule outcomes themselves come from the
  /// immutable backend routing evidence, never from the prototype.
  List<String> _routeIds(String findingId) {
    const map = <String, List<String>>{
      'BP01': ['A1'],
      'BP02': ['A2'],
      'BP03': ['A3', 'D1'],
      'BP04': ['A4'],
      'BP05': ['A5'],
      'BP06': ['A6'],
      'BP07': [],
    };
    return map[findingId] ?? const <String>[];
  }

  String _objectiveLine(Map? definition) {
    if (definition == null) {
      return 'Separate business concern: Financial review (not a customer survey objective)';
    }
    final id = _value(definition['id'], 'Unidentified objective');
    final name = _value(definition['name'], 'Unnamed objective');
    final prefix = definition['scope'] == 'Permanent'
        ? 'Covered in principle by permanent objective:'
        : 'Suggested additional objective:';
    return '$prefix $id — $name';
  }

  String _readinessLine(Map? definition) {
    if (definition == null) return 'Not applicable — separate business concern';
    if (definition['ready'] == true) return 'Stimulus available for review';
    return 'Held — ${_value(definition['needs'], 'measurement requirements not supplied')}';
  }

  Map<String, dynamic> _explanationFor(Map f) {
    final all = data['explanations'] as Map?;
    final value = all?[_value(f['id'], '')];
    return value is Map ? value.cast<String, dynamic>() : <String, dynamic>{};
  }

  List<Map<String, dynamic>> _evidence(Map x, String key) =>
      (x[key] as List? ?? [])
          .whereType<Map>()
          .map((m) => m.cast<String, dynamic>())
          .toList();

  Component _evidenceTable(String heading, List<Map<String, dynamic>> rows) =>
      section(classes: 'rv3-insight-source', [
        h4([Component.text(heading)]),
        table(classes: 'rv3-route-table', [
          tbody([
            for (final row in rows)
              tr([
                th(
                  attributes: const {'scope': 'row'},
                  [Component.text(_value(row['source']))],
                ),
                td([Component.text(_value(row['value']))]),
              ]),
          ]),
        ]),
      ]);

  Component _whyBlock(Map x) => section(classes: 'rv3-insight-explanation', [
    h4([Component.text('Why this matters to your business')]),
    for (final paragraph in (x['why_paragraphs'] as List? ?? []))
      p([Component.text(_value(paragraph))]),
  ]);

  Component _technicalDetails(Map x, List<Map> relatedRouting) {
    final technical = (x['technical'] as Map? ?? {});
    final refs = (technical['evidence_references'] as Map? ?? {});
    final answers = (technical['source_answer_identifiers'] as List? ?? []);
    final limitations = (technical['research_limitations'] as List? ?? []);
    final rows = <Map<String, dynamic>>[
      {
        'source': 'Objective definition',
        'value': technical['objective_definition'],
      },
      {
        'source': 'Measurement boundary',
        'value': technical['measurement_boundary'],
      },
      {
        'source': 'Evidence references',
        'value': refs.entries.map((e) => '${e.key}: ${e.value}').join('; '),
      },
      {'source': 'Source answer identifiers', 'value': answers.join(', ')},
      {'source': 'Confirmation revision', 'value': data['assessment_revision']},
      {'source': 'Confirmation identity', 'value': data['confirmation_id']},
      {
        'source': 'Context packet fingerprint',
        'value': data['context_packet_hash'],
      },
      {
        'source': 'Explanation template version',
        'value': technical['explanation_template_version'],
      },
      {'source': 'Research limitations', 'value': limitations.join(' ')},
      for (final rule in relatedRouting)
        {
          'source': '${_value(rule['id'])} · ${_value(rule['outcome'])}',
          'value': rule['reason'],
        },
    ];
    return details(classes: 'rv3-audit', [
      summary([Component.text('Technical research details')]),
      table(classes: 'rv3-route-table', [
        tbody([
          for (final row in rows)
            tr([
              th(
                attributes: const {'scope': 'row'},
                [Component.text(_value(row['source']))],
              ),
              td([Component.text(_value(row['value']))]),
            ]),
        ]),
      ]),
      p(classes: 'rv3-audit-note', [
        Component.text(
          'Location inventory, declared intentions and reported research are not independently verified business outcomes.',
        ),
      ]),
    ]);
  }

  Component _findingCard(Map f) {
    final x = _explanationFor(f);
    final definition = f['objective_definition'] as Map?;
    final mandatory = definition?['scope'] == 'Permanent';
    final routeIds = _routeIds(_value(f['id'], ''));
    final relatedRouting = rows(
      'routing',
    ).where((rule) => routeIds.contains(_value(rule['id'], ''))).toList();
    final business = _evidence(x, 'business_evidence');
    final location = _evidence(x, 'location_evidence');
    final paragraphs =
        (x['why_paragraphs'] as List?) ??
        <Object?>[f['why'] ?? f['evidence_text']];
    final plain = (x['plain_objective'] as Map? ?? {});
    final readiness = (x['readiness'] as Map? ?? {});
    final objectiveScope = _value(definition?['scope'], '');
    return article(
      classes: 'rv3-finding-card',
      attributes: {'data-finding': _value(f['id'], '')},
      [
        span(classes: 'rv3-tag', [
          Component.text(_value(x['scope_label'], f['status'])),
        ]),
        h3([Component.text(_value(x['objective_heading'], f['title']))]),
        if (business.isNotEmpty)
          _evidenceTable('Based on your business description', business),
        if (location.isNotEmpty)
          _evidenceTable('Based on your selected location', location),
        _whyBlock({'why_paragraphs': paragraphs}),
        section(classes: 'rv3-insight-source', [
          h4([Component.text('Objective')]),
          p([Component.text(_value(plain['text'], f['obj']))]),
          h4([Component.text('Method')]),
          p([Component.text(_value(x['proposed_method'], f['method']))]),
        ]),
        div(classes: 'rv3-coverage', [
          p([
            strong([Component.text('Research objective: ')]),
            Component.text(
              _value(x['objective_heading'], _objectiveLine(definition)),
            ),
          ]),
          p([
            strong([Component.text('Why this research topic? ')]),
            Component.text(
              _value(x['coverage_explanation'], f['coverage_explanation']),
            ),
          ]),
          p([
            strong([Component.text('Ready for survey review? ')]),
            Component.text(
              _value(readiness['text'], _readinessLine(definition)),
            ),
          ]),
          if (objectiveScope == 'Initial candidate')
            p([
              strong([Component.text('Does the survey already cover this? ')]),
              Component.text(
                '${_value(x['coverage_status'], 'Not checked yet')}. This is a suggestion, not an approved extra question.',
              ),
            ]),
          p(classes: 'rv3-note', [
            Component.text(
              'Possible consequences above explain why this objective is relevant. They are not extra survey requirements or confirmed customer findings.',
            ),
          ]),
        ]),
        _technicalDetails(x, relatedRouting),
        if (f['decision_applicability'] == 'REVALIDATION_REQUIRED')
          p([
            Component.text(
              'Historical decision retained. Its source has changed and requires separate revalidation.',
            ),
          ]),
        if (f['decision_applicability'] == 'REVALIDATED')
          p([
            Component.text(
              'Your approval is retained from an earlier revision. The topic and its evidence are unchanged and still apply to the current declaration, so no new approval is needed.',
            ),
          ]),
        if (f['can_decide'] == true && f['reviewable'] == true && !mandatory)
          div(classes: 's3v-actions', [
            button(
              classes: 'btn s3v-reject',
              disabled: busy != null,
              onClick: () => decide(f, 'REJECTED'),
              [Component.text('Reject')],
            ),
            button(
              classes: 'btn btn--primary',
              disabled: busy != null,
              onClick: () => decide(f, 'APPROVED'),
              [
                Component.text(
                  busy == '${f['id']}' ? 'Saving…' : '✓ Approve objective',
                ),
              ],
            ),
          ])
        else if (f['reviewable'] == true || f['decision_receipt'] != null)
          // A recorded decision is final at the POST route. Show what the
          // server returned; never offer a control that could only 409.
          p(
            classes: 'rv3-decision-record',
            attributes: {
              'data-finding': _value(f['id'], ''),
              'data-decision': _value(f['decision'], 'PENDING'),
              'data-applicability': _value(
                f['decision_applicability'],
                'NO_DECISION',
              ),
              'data-can-decide': '${f['can_decide'] == true}',
            },
            [Component.text(_decisionRecordText(f))],
          ),
      ],
    );
  }

  @override
  Component build(BuildContext context) {
    final findings = rows('findings'), objectives = rows('objectives');
    final presentation = (data['presentation'] as Map? ?? {});
    final byId = <String, Map>{for (final f in findings) _value(f['id']): f};
    var permanent = objectives.where((o) => o['scope'] == 'Permanent').toList();
    if (permanent.isEmpty) permanent.addAll(restoredV3PermanentDefinitions);
    final permanentPresentation = <String, Map>{
      for (final p
          in (presentation['permanent_objectives'] as List? ?? [])
              .whereType<Map>())
        _value(p['id']): p,
    };
    final suggested = (presentation['suggested_groups'] as List? ?? [])
        .whereType<Map>()
        .toList();
    final future = (presentation['future_objectives'] as List? ?? [])
        .whereType<Map>()
        .toList();
    final metrics = (presentation['metrics'] as Map? ?? {});
    final permanentCount = metrics.isNotEmpty
        ? metrics['permanent']
        : permanent.length;
    final suggestedCount = metrics.isNotEmpty
        ? metrics['suggested']
        : objectives.where((o) => o['scope'] == 'Initial candidate').length;
    final totalCount = metrics.isNotEmpty
        ? metrics['total']
        : permanent.length + suggestedCount;
    final usedFindingIds = <String>{};
    final ready = data['status'] == 'READY';
    // An unavailable review is a backend/transport execution failure. It is
    // distinct from a held review (missing confirmation / business context)
    // and must never be presented as a confirmation requirement.
    final unavailable =
        data['status'] == 'UNAVAILABLE' ||
        data['failure_kind'] == 'BACKEND_ERROR';
    // Summary counts describe distinct additional objectives, never permanent
    // findings or historical receipts. Show decision totals only for an
    // unambiguous one-to-one objective/review mapping with current semantics.
    final additionalReviews = <String, List<Map>>{};
    for (final finding in findings) {
      if (finding['reviewable'] != true || finding['map'] == null) continue;
      additionalReviews
          .putIfAbsent(_value(finding['map']), () => [])
          .add(finding);
    }
    final pendingObjectives = additionalReviews.values
        .where((group) => group.any((f) => f['can_decide'] == true))
        .length;
    final reviewNeedsChecking = additionalReviews.values.any(
      (group) => group.any(
        (f) => f['decision_applicability'] == 'REVALIDATION_REQUIRED',
      ),
    );
    final canSummarizeDecisions =
        ready &&
        data['history_available'] == true &&
        additionalReviews.isNotEmpty &&
        additionalReviews.values.every(
          (group) =>
              group.length == 1 &&
              (group.single['can_decide'] == true ||
                  const [
                    'CURRENT',
                    'REVALIDATED',
                  ].contains(group.single['decision_applicability'])),
        );
    final approved = additionalReviews.values
        .where((group) => group.length == 1 && _eligibleForStage4(group.single))
        .length;
    final rejected = additionalReviews.values
        .where(
          (group) =>
              group.length == 1 &&
              group.single['decision'] == 'REJECTED' &&
              const [
                'CURRENT',
                'REVALIDATED',
              ].contains(group.single['decision_applicability']),
        )
        .length;
    return div(classes: 's3e-layout', [
      div(classes: 's3e-main', [
        if (error != null)
          p(attributes: {'role': 'alert'}, [Component.text(error!)]),
        if (unavailable)
          section(classes: 's3e-card', [
            span(classes: 's3e-tag', [Component.text('Review unavailable')]),
            h3([Component.text('The Restored V3 review could not be read')]),
            p([
              Component.text(
                'The Restored V3 review could not be retrieved because of a temporary server or network failure. Your confirmation, business context and saved decisions are unchanged, and no diagnosis or decision has been substituted. The permanent research objectives below remain available.',
              ),
            ]),
            if (data['failure_message'] is String &&
                (data['failure_message'] as String).isNotEmpty)
              p([Component.text(data['failure_message'] as String)]),
            line('Status', data['code']),
            button(
              classes: 'btn btn--primary',
              disabled: _retrying,
              onClick: () => _retryReview(),
              [
                Component.text(_retrying ? 'Retrying…' : 'Try again'),
              ],
            ),
          ]),
        if (!unavailable && !ready)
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
        if (ready)
          div(classes: 'rv3-metrics', [
            div(classes: 'rv3-metric', [
              small([Component.text('Permanent objectives')]),
              strong([Component.text('$permanentCount')]),
            ]),
            div(classes: 'rv3-metric', [
              small([Component.text('Additional objectives')]),
              strong([Component.text('$suggestedCount')]),
            ]),
            div(classes: 'rv3-metric', [
              small([Component.text('Total objectives')]),
              strong([Component.text('$totalCount')]),
            ]),
          ]),
        section(classes: 'rv3-result-summary', [
          h3([Component.text('1. Permanent Research Objectives')]),
          p(classes: 'rv3-muted', [
            Component.text(
              'These six objectives are retained for every assessment. Some may need more details before they can be measured.',
            ),
          ]),
          if (!ready)
            p(classes: 'rv3-muted', [
              Component.text(
                'Detailed explanations for these objectives are not available while the Restored V3 review is ${unavailable ? 'temporarily unavailable' : 'held'}. The six objectives are fixed and unchanged, and no substitute diagnosis is shown.',
              ),
            ]),
          for (final o in permanent) ...[
            () {
              final id = _value(o['id']);
              final detail = permanentPresentation[id] ?? const {};
              final relatedId = _value(detail['related_finding_id'], '');
              final related = ready ? byId[relatedId] : null;
              if (related != null) {
                usedFindingIds.add(relatedId);
                return _findingCard(related);
              }
              final plain = _value(detail['plain'], o['definition']);
              final needs = _value(
                detail['needs'] ?? o['needs'],
                'measurement requirements not supplied',
              );
              final isReady = detail['ready'] == true;
              return article(
                classes: 'rv3-finding-card rv3-permanent-card',
                attributes: {'data-objective': id},
                [
                  span(classes: 'rv3-tag', [
                    Component.text('Permanent research objective'),
                  ]),
                  h3([
                    Component.text(
                      '$id — ${_value(o['name'], 'Unnamed objective')}',
                    ),
                  ]),
                  p([Component.text(plain)]),
                  p(classes: 'rv3-muted', [
                    Component.text(
                      isReady
                          ? 'Ready for survey review.'
                          : 'More details needed — $needs',
                    ),
                  ]),
                ],
              );
            }(),
          ],
        ]),
        if (ready) ...[
          section(classes: 'rv3-result-summary', [
            h3([Component.text('2. Suggested Additional Research Objectives')]),
            p(classes: 'rv3-muted', [
              Component.text(
                'These topics come from your answers and the selected location.',
              ),
            ]),
            if (suggested.isEmpty)
              p([
                Component.text(
                  'No additional objectives are suggested from your current answers.',
                ),
              ]),
            for (final group in suggested)
              for (final fid in (group['finding_ids'] as List? ?? []))
                if (byId[_value(fid)] != null &&
                    !usedFindingIds.contains(_value(fid)))
                  _findingCard(byId[_value(fid)]!),
          ]),
          if (findings.any((f) => f['map'] == null))
            section(classes: 'rv3-result-summary', [
              h3([Component.text('Separate planning notes')]),
              for (final f in findings)
                if (f['map'] == null &&
                    !usedFindingIds.contains(_value(f['id'])))
                  _findingCard(f),
            ]),
          details(classes: 's3e-card', [
            summary([
              Component.text('Future research objectives (not active)'),
            ]),
            for (final o in future)
              p([
                strong([
                  Component.text('${_value(o['id'])} — ${_value(o['name'])}'),
                ]),
                br(),
                Component.text(_value(o['plain'])),
              ]),
            p(classes: 'rv3-muted', [
              Component.text(
                'These topics are for future review, not current recommendations.',
              ),
            ]),
          ]),
          details(classes: 's3e-card', [
            summary([Component.text('Existing technical routing audit')]),
            for (final r in rows('routing'))
              line('${r['id']} · ${r['outcome']}', r['reason']),
          ]),
        ],
      ]),
      aside(classes: 's3e-rail', [
        section(classes: 's3e-card', [
          h3([Component.text('Review summary')]),
          line(
            'Business context',
            ready
                ? 'Current and confirmed'
                : unavailable
                ? 'Unavailable'
                : 'Held',
          ),
          line('Permanent objectives', permanentCount),
          line('Additional objectives', suggestedCount),
          line('Total objectives', totalCount),
          if (canSummarizeDecisions) ...[
            line('Approved additional objectives', approved),
            line('Rejected additional objectives', rejected),
            line('Pending additional objectives', pendingObjectives),
          ] else if (ready && pendingObjectives > 0)
            line('Additional objectives awaiting review', pendingObjectives),
          if (ready &&
              pendingObjectives == 0 &&
              !reviewNeedsChecking &&
              (suggestedCount == 0 || data['history_available'] == true))
            p([Component.text('No additional objectives require review.')]),
          if (ready && reviewNeedsChecking)
            p([
              Component.text(
                'Some additional objective reviews need checking.',
              ),
            ]),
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
