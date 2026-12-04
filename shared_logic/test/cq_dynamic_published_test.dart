import 'dart:convert';
import 'dart:io';
import 'package:test/test.dart';
import 'package:shared_logic/shared_logic.dart';

void main() {
  final release = File(
    '../backend/var/stage5_ar_20261203/PUBLISHED_RELEASE.json',
  );
  test(
    'frozen dynamic manifest decodes; technical envelope is not runtime authority',
    () {
      final m =
          (jsonDecode(release.readAsStringSync()) as Map)['manifest']
              as Map<String, dynamic>;
      final s =
          jsonDecode(
                File(
                  'test/fixtures/cq_session_isolated.json',
                ).readAsStringSync(),
              )
              as Map<String, dynamic>;
      s.addAll({
        'manifest': m,
        'manifest_hash': cqDigest(m),
        'execution_scope': 'PRODUCTION',
        'production_fielding_authorized': true,
        'locale': 'EN',
        'routing': [
          for (final q in m['questions'])
            {
              'slot_id': q['id'],
              'question_id': q['id'],
              'verdict': 'NOT_SHOWN',
              'state': 'NOT_SHOWN',
              'context_digest': 'a' * 64,
            },
        ],
        'next_slot_id': null,
        'presentation': null,
        'receipt': null,
        'can_submit': false,
      });
      expect(CqSession.fromJson(s).manifest['questions'], hasLength(2));
      final decoded = CqSession.fromJson(s);
      for (final q in m['questions']) {
        expect(decoded.question(q['id'] as String)['id'], q['id']);
      }
      s['adaptive_execution'] = {
        'version': 'ar-transition-egd/1',
        'execution_mode': 'EGD_CS_READY_SET/1',
        'status': 'HOLD_BLOCKED',
        'can_submit': false,
        'next_question_id': null,
      };
      expect(CqSession.fromJson(s).data['can_submit'], false);
      s['can_submit'] = true;
      expect(() => CqSession.fromJson(s), throwsFormatException);
      s['can_submit'] = false;
      s['production_fielding_authorized'] = false;
      expect(() => CqSession.fromJson(s), throwsFormatException);
      const run = '3d58c824-a82f-5b5f-b037-f70487971917';
      s.addAll({
        'execution_scope': 'ISOLATED_TEST',
        'synthetic_execution': true,
        'synthetic_run_id': run,
        'origin': 'SYNTHETIC_TEST',
        'real_reportable': false,
      });
      m['synthetic_test'] = {'run_id': run};
      s['manifest_hash'] = cqDigest(m);
      expect(
        CqSession.fromJson(s, allowIsolatedTesting: true).manifest['questions'],
        hasLength(2),
      );
      expect(() => CqSession.fromJson(s), throwsFormatException);
      s['synthetic_run_id'] = '00000000-0000-0000-0000-000000000000';
      expect(
        () => CqSession.fromJson(s, allowIsolatedTesting: true),
        throwsFormatException,
      );
    },
    skip: !release.existsSync() ? 'Saved release evidence absent' : false,
  );
}
