// Decoder verification against the captured existing owner-bound DB readback.
// This is not an authenticated HTTP acceptance or an owner decision test.
import 'dart:convert';
import 'dart:io';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';

void main() {
  test(
    'all nine persisted current questions retain revised measurement details',
    () {
      final file = File(
        '../backend/var/phase3_phase4_integration_20261202/stage4_current_server_readback.json',
      );
      final data = jsonDecode(file.readAsStringSync()) as Map;
      final questions = (data['candidates'] as List)
          .map((q) => QgCandidate.fromJson(Map<String, dynamic>.from(q as Map)))
          .toList();
      expect(questions.length, 9);
      expect(questions.map((q) => q.candidateId).toSet().length, 9);
      expect(questions.where((q) => !q.review.reviewed).length, 4);
      expect(questions.every((q) => q.measurementRules.isNotEmpty), isTrue);
      final validation = questions.singleWhere(
        (q) => q.objectiveId == 'O01' && q.questionPurpose == 'VALIDATION',
      );
      expect(validation.measurementRules['interpretation'], contains('Higher'));
      expect(
        '${validation.measurementRules['interpretation']}'.toLowerCase(),
        contains('lower stated interest'),
      );
      expect(
        validation.measurementSpecification['interpretation'],
        validation.measurementRules['interpretation'],
      );
      expect(
        validation.manualRevision['parent_question_id'],
        'd3cbde63-5e42-5d38-83a6-afbde0b3cc28',
      );
      final exploration = questions.singleWhere(
        (q) => q.objectiveId == 'O01' && q.questionPurpose == 'EXPLORATION',
      );
      expect(
        exploration.measurementRules['interpretation'],
        contains('conditional occasion percentages'),
      );
      expect(
        exploration.options.singleWhere((o) => o.code == 'NONE').exclusive,
        isTrue,
      );
      final history = (data['historical_candidates'] as List)
          .map((q) => (q as Map)['candidate_id'])
          .toSet();
      expect(questions.any((q) => history.contains(q.candidateId)), isFalse);
      expect((data['excluded_test_candidates'] as List).length, 2);
    },
    skip: !File('../backend/var/phase3_phase4_integration_20261202/stage4_current_server_readback.json').existsSync()
        ? 'Requires the explicitly captured local application readback; no synthetic replacement.'
        : false,
  );
}

