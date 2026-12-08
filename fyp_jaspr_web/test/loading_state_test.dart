// Verification for the single shared loading surface used by every page.
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

void main() {
  group('shared loading state', () {
    test('inline is the default mode for small sections', () {
      final state = loadingState('Loading listings…');

      expect(state, isA<LoadingState>());
      expect(state.message, 'Loading listings…');
      expect(state.mode, LoadingMode.inline);
      expect(state.detail, isNull);
      expect(state.classes, isNull);
    });

    test('all four presentation modes are available', () {
      expect(LoadingMode.values, [
        LoadingMode.inline,
        LoadingMode.skeleton,
        LoadingMode.page,
        LoadingMode.overlay,
      ]);
    });

    test('page-specific class hooks and diagnostics survive delegation', () {
      final state = LoadingState(
        'Preparing your questionnaire',
        mode: LoadingMode.page,
        detail: 'Keep this page open.',
        icon: 'fact_check',
        classes: 'm2-entry__state',
        attributes: const {'data-retry': 'initialization'},
      );

      expect(state.mode, LoadingMode.page);
      expect(state.detail, 'Keep this page open.');
      expect(state.icon, 'fact_check');
      expect(state.classes, 'm2-entry__state');
      expect(state.attributes, containsPair('data-retry', 'initialization'));
    });

    test('skeleton mode keeps the shared skeleton primitive configurable', () {
      final state = loadingState(
        'Loading assessments…',
        mode: LoadingMode.skeleton,
        skeletonVariant: 'row',
        skeletonCount: 5,
      );

      expect(state.mode, LoadingMode.skeleton);
      expect(state.skeletonVariant, 'row');
      expect(state.skeletonCount, 5);
    });
  });
}
