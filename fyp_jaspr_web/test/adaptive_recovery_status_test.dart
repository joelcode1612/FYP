import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/adaptive_recovery_status.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_recovery_disclosure.dart';

Finder _withClass(String name) => find.byComponentPredicate(
  (component) =>
      component is DomComponent &&
      (component.classes ?? '').split(' ').contains(name),
  description: 'component with class "$name"',
);

void main() {
  group('TC-14 recovery required', () {
    final view = deriveAdaptiveRecovery(const {
      'recovery_required': true,
      'recovery_path': 'SCOPED_AR_RECOVERY',
      'outdated_result_count': 2,
      'reuse_existing_results': false,
      'adaptive_execution_state': {
        'outdated': [
          {'category': 'AR_SCHEMA_FAILURE'},
          {'category': 'AR_VALIDATION_FAILURE'},
        ],
      },
    });

    test('classifies as required and keeps the backend code verbatim', () {
      expect(view.state, AdaptiveRecoveryState.required);
      expect(view.path, 'SCOPED_AR_RECOVERY');
      expect(view.affectedResults, 2);
      expect(view.categories, ['AR_SCHEMA_FAILURE', 'AR_VALIDATION_FAILURE']);
      expect(view.isAttention, isTrue);
      expect(view.isDisclosure, isTrue);
    });

    testComponents('renders the disclosure with an amber chip', (tester) async {
      tester.pumpComponent(AdaptiveRecoveryDisclosure(view: view));
      expect(find.text('Recovery required'), findsOneComponent);
      expect(find.textContaining('SCOPED_AR_RECOVERY'), findsComponents);
      expect(find.textContaining('AR_SCHEMA_FAILURE'), findsComponents);
      expect(_withClass('is-warn'), findsOneComponent);
      // Read-only: no control may exist behind a recovery the UI cannot run.
      expect(find.byElementType(button), findsNothing);
    });
  });

  group('TC-15 recovery not required', () {
    final view = deriveAdaptiveRecovery(const {
      'recovery_required': false,
      'reuse_existing_results': true,
      'outdated_result_count': 0,
    });

    test('no false warning', () {
      expect(view.state, AdaptiveRecoveryState.notRequired);
      expect(view.isAttention, isFalse);
      expect(view.isDisclosure, isFalse);
    });
  });

  group('TC-16 recovery information unavailable', () {
    final view = deriveAdaptiveRecovery(null);
    test('explicit unavailable, not "not required"', () {
      expect(view.state, AdaptiveRecoveryState.unavailable);
      expect(view.description, contains('has not been read'));
      expect(view.isDisclosure, isTrue);
      expect(view.isAttention, isFalse);
    });
  });

  group('TC-17 failed read keeps the honest state', () {
    test('a null payload never reads as "no recovery required"', () {
      expect(deriveAdaptiveRecovery(null).state,
          isNot(AdaptiveRecoveryState.notRequired));
    });

    test('an in-flight read is loading, not unavailable', () {
      final loading = deriveAdaptiveRecovery(null, loading: true);
      expect(loading.state, AdaptiveRecoveryState.loading);
      expect(loading.description, contains('Reading'));
      expect(loading.isDisclosure, isFalse);
      expect(loading.isAttention, isFalse);
      // Once the read finishes and fails, the state becomes unavailable.
      expect(deriveAdaptiveRecovery(null).state,
          AdaptiveRecoveryState.unavailable);
    });
  });

  group('TC-18 assessment changed', () {
    test('the classification is a pure function of one payload', () {
      const payloadA = {
        'recovery_required': true,
        'recovery_path': 'REQUEST_OWNER_DECISION',
      };
      const payloadB = {
        'recovery_required': false,
        'reuse_existing_results': true,
      };
      expect(deriveAdaptiveRecovery(payloadA).state,
          AdaptiveRecoveryState.required);
      expect(deriveAdaptiveRecovery(payloadB).state,
          AdaptiveRecoveryState.notRequired);
      // No cache: the second read cannot inherit the first assessment's view.
      expect(deriveAdaptiveRecovery(null).state,
          AdaptiveRecoveryState.unavailable);
    });
  });

  group('outdated results without a failure', () {
    test('reported as not current, not as a recovery requirement', () {
      final view = deriveAdaptiveRecovery(const {
        'recovery_required': false,
        'reuse_existing_results': false,
        'outdated_result_count': 1,
        'adaptive_execution_state': {
          'outdated': [
            {'category': 'AR_ACCEPTED'},
          ],
        },
      });
      expect(view.state, AdaptiveRecoveryState.outdated);
      expect(view.isAttention, isFalse);
      expect(view.isDisclosure, isTrue);
      expect(view.categories, ['AR_ACCEPTED']);
    });
  });

  group('unknown recovery path', () {
    test('shown verbatim and not described', () {
      expect(adaptiveRecoveryPathGloss('SOMETHING_NEW'), isNull);
      expect(adaptiveRecoveryPathGloss('NONE'), isNotNull);
      final view = deriveAdaptiveRecovery(const {
        'recovery_required': true,
        'recovery_path': 'SOMETHING_NEW',
      });
      expect(view.path, 'SOMETHING_NEW');
    });

    testComponents('says it does not describe the path', (tester) async {
      tester.pumpComponent(
        AdaptiveRecoveryDisclosure(
          view: deriveAdaptiveRecovery(const {
            'recovery_required': true,
            'recovery_path': 'SOMETHING_NEW',
          }),
        ),
      );
      expect(find.textContaining('does not describe that path'), findsComponents);
      expect(find.textContaining('SOMETHING_NEW'), findsComponents);
    });
  });

  group('missing recovery path', () {
    test('says so rather than inventing one', () {
      final view = deriveAdaptiveRecovery(const {'recovery_required': true});
      expect(view.path, isNull);
      expect(view.description, contains('did not name a recovery path'));
    });
  });
}
