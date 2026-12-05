import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:fyp/features/assessment/presentation/cq_session_page.dart';
import 'package:fyp/features/assessment/presentation/viewmodels/cq_view_model.dart';
import 'package:fyp/features/assessment/presentation/widgets/cq_ui_primitives.dart';

class _NoTransport implements ApiClient {
  @override
  Future<Map<String, dynamic>> put(String path, Map<String, dynamic> body) =>
      throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query}) =>
      throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> post(String path, Map<String, dynamic> body) =>
      throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> patch(String path, Map<String, dynamic> body) =>
      throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> delete(String path) =>
      throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> uploadMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required List<int> bytes,
    required String contentType,
  }) => throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> uploadMultipartWithMethod(
    String path, {
    required String method,
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required List<int> bytes,
    required String contentType,
  }) => throw UnsupportedError('No transport in this widget test.');
  @override
  Future<Map<String, dynamic>> uploadFileMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required String filePath,
    required String contentType,
  }) => throw UnsupportedError('No transport in this widget test.');
  @override
  Future<List<int>> downloadBinary(String path) =>
      throw UnsupportedError('No transport in this widget test.');
}

class _FakeCqViewModel extends CqViewModel {
  _FakeCqViewModel(this.initialSession)
    : super(
        ApiCustomerQuestionnaireRepository(_NoTransport()),
        initialSession.id,
      );
  final CqSession initialSession;
  bool pauseCalled = false;

  @override
  Future<void> load() async {
    session = initialSession;
    selected.clear();
    hasUnsavedSelection = false;
    notifyListeners();
  }

  @override
  Future<bool> pause() async {
    pauseCalled = true;
    notifyListeners();
    return true;
  }
}

CqSession _activeSession() {
  final raw = jsonDecode(
    File('../shared_logic/test/fixtures/cq_session_isolated.json')
        .readAsStringSync(),
  ) as Map<String, dynamic>;
  return CqSession.fromJson(raw, allowIsolatedTesting: true);
}

void main() {
  testWidgets('dedicated completion view shows only authoritative details', (
    tester,
  ) async {
    var backTaps = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: CqCompletionView(
            title: 'Customer questionnaire',
            outcome: CqCompletionOutcome.evidenceInsufficient,
            savedAnswerCount: 7,
            submissionStatus: 'Submitted — evidence incomplete',
            onBackToSurveys: () => backTaps++,
          ),
        ),
      ),
    );

    expect(find.byKey(const Key('cq-completion-icon')), findsOneWidget);
    expect(find.text('Submission received'), findsOneWidget);
    expect(
      find.textContaining('not a fully evidenced completion'),
      findsOneWidget,
    );
    expect(find.text('Customer questionnaire'), findsOneWidget);
    expect(find.byKey(const Key('cq-saved-answer-count')), findsOneWidget);
    expect(find.text('7'), findsOneWidget);
    expect(find.text('Submitted — evidence incomplete'), findsOneWidget);
    await tester.tap(find.byKey(const Key('cq-back-to-surveys')));
    expect(backTaps, 1);
  });

  testWidgets('pause asks for confirmation and can continue answering', (
    tester,
  ) async {
    final vm = _FakeCqViewModel(_activeSession());
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: CqSessionPage(sessionId: vm.sessionId, viewModel: vm),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('cq-pause')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('cq-pause')));
    await tester.pumpAndSettle();
    expect(find.text('Pause this questionnaire?'), findsOneWidget);
    expect(find.textContaining('Saved answers are retained'), findsOneWidget);
    expect(find.byKey(const Key('cq-pause-save-exit')), findsOneWidget);

    await tester.tap(find.byKey(const Key('cq-pause-continue')));
    await tester.pumpAndSettle();
    expect(vm.pauseCalled, isFalse);
  });
}
