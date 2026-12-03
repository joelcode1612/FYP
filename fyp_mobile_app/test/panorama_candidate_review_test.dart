import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fyp/features/capture_360/presentation/sphere/screens/panorama_candidate_review_screen.dart';
import 'package:panorama_viewer/panorama_viewer.dart';

// A 32×16 test JPEG.
final _preview = base64Decode(
  '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a'
  'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy'
  'MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAQACADASIA'
  'AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAX/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEB'
  'AQAAAAAAAAAAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCAAqJo'
  'AD//2Q==',
);

void main() {
  testWidgets(
    'A remote candidate and the original open full screen; Back keeps the candidate',
    (tester) async {
      final messenger = tester.binding.defaultBinaryMessenger;
      for (final channel in [
        'motion_sensors/method',
        'motion_sensors/orientation',
        'motion_sensors/screen_orientation',
      ]) {
        messenger.setMockMethodCallHandler(
          MethodChannel(channel),
          (_) async => null,
        );
      }

      final viewedIds = <String>[];
      var confirmed = 0;
      var cancelled = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => Navigator.of(context).push<bool>(
                  MaterialPageRoute<bool>(
                    builder: (_) => PanoramaCandidateReviewScreen(
                      candidatePanoramaId: 'candidate',
                      loadPreview: (id) async {
                        viewedIds.add(id);
                        return _preview;
                      },
                      activePanoramaId: 'original',
                      onConfirm: (_) async {
                        confirmed++;
                      },
                      onCancel: () async {
                        cancelled++;
                      },
                    ),
                  ),
                ),
                child: const Text('Open pending candidate'),
              ),
            ),
          ),
        ),
      );

      Future<void> finishTransition() async {
        await tester.pump();
        await tester.pump(const Duration(seconds: 1));
        await tester.pump();
      }

      Future<void> openReview() async {
        await tester.tap(find.text('Open pending candidate'));
        await finishTransition();
        expect(find.byType(PanoramaViewer), findsOneWidget);
      }

      await openReview();
      await tester.tap(find.text('View existing'));
      await finishTransition();
      expect(find.text('360° full screen'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await finishTransition();

      await tester.tap(find.text('Full screen'));
      await finishTransition();
      expect(find.text('360° full screen'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await finishTransition();
      await tester.binding.handlePopRoute();
      await finishTransition();
      expect(confirmed, 0);
      expect(cancelled, 0);

      await openReview();
      await tester.tap(find.text('Use this panorama'));
      await finishTransition();
      expect(viewedIds, ['candidate', 'original', 'candidate']);
      expect(confirmed, 1);
      expect(cancelled, 0);
    },
  );

  testWidgets('A failed preview can be retried and cannot be confirmed', (
    tester,
  ) async {
    var attempts = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: PanoramaCandidateReviewScreen(
          candidatePanoramaId: 'missing',
          loadPreview: (_) async {
            attempts++;
            throw StateError('Preview unavailable');
          },
          onConfirm: (_) async =>
              fail('A missing panorama cannot be confirmed'),
          onCancel: () async {},
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('The panorama preview could not be loaded.'),
      findsOneWidget,
    );
    expect(
      tester
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Use this panorama'),
          )
          .onPressed,
      isNull,
    );
    expect(find.text('Cancel capture'), findsOneWidget);
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(
      find.text('The panorama preview could not be loaded.'),
      findsOneWidget,
    );
    expect(attempts, 2);
  });
}
