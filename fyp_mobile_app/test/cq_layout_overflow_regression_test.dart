import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/features/assessment/presentation/cq_session_page.dart';
import 'package:fyp/features/assessment/presentation/viewmodels/cq_view_model.dart';
import 'package:fyp/features/assessment/presentation/widgets/cq_ui_primitives.dart';
import 'package:fyp/features/assessment/presentation/widgets/question_option_tile.dart';

const _widths = [320.0, 360.0, 390.0, 412.0];
const _scales = [1.0, 1.3, 2.0];
const _longSlotId = 'adhoc_followup_after_Q06_evidence_check_v3';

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

class _LayoutTestViewModel extends CqViewModel {
  _LayoutTestViewModel(this.initialSession)
    : super(
        ApiCustomerQuestionnaireRepository.synthetic(
          _NoTransport(),
          runId: initialSession.data['synthetic_run_id'] as String,
        ),
        initialSession.id,
      );

  final CqSession initialSession;
  int answerCalls = 0;

  @override
  Future<void> load() async {
    session = initialSession;
    selected.clear();
    hasUnsavedSelection = false;
    notifyListeners();
  }

  @override
  Future<void> acknowledgeRendered(String displayId) async {
    final presentation = session?.presentation;
    if (presentation != null && presentation['display_id'] == displayId) {
      presentation['rendered'] = true;
      notifyListeners();
    }
  }

  @override
  Future<void> answer({bool skip = false}) async {
    answerCalls++;
    busy = true;
    busyLabel = 'Saving your answer…';
    notifyListeners();
    await Future<void>.delayed(Duration.zero);
    busy = false;
    hasUnsavedSelection = false;
    notifyListeners();
  }
}

void configureViewport(WidgetTester tester, double width, double scale) {
  tester.view.physicalSize = Size(width * 3, 720 * 3);
  tester.view.devicePixelRatio = 3;
  tester.platformDispatcher.textScaleFactorTestValue = scale;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
}

CqSession _presentedSession({String? slotId}) {
  final raw = jsonDecode(
    File('../shared_logic/test/fixtures/cq_synthetic_presented_q02.json')
        .readAsStringSync(),
  ) as Map<String, dynamic>;
  if (slotId != null) {
    (raw['presentation'] as Map<String, dynamic>)['slot_id'] = slotId;
  }
  return CqSession.fromJson(raw, allowIsolatedTesting: true);
}

Future<_LayoutTestViewModel> _pumpSession(
  WidgetTester tester, {
  required double width,
  required double scale,
  String? slotId,
}) async {
  configureViewport(tester, width, scale);
  final vm = _LayoutTestViewModel(_presentedSession(slotId: slotId));
  await tester.pumpWidget(
    ProviderScope(
      child: MaterialApp(
        home: CqSessionPage(sessionId: vm.sessionId, viewModel: vm),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return vm;
}

void main() {
  group('Customer questionnaire shared layout', () {
    for (final width in _widths) {
      for (final scale in _scales) {
        testWidgets(
          'long option label wraps at ${width.toInt()}px / ${scale}x',
          (tester) async {
            configureViewport(tester, width, scale);
            const label =
                'A very long generated response option that must wrap '
                'naturally inside the available card width without clipping '
                'or overflow';
            await tester.pumpWidget(
              MaterialApp(
                home: MediaQuery(
                  data: MediaQueryData(
                    size: Size(width, 720),
                    textScaler: TextScaler.linear(scale),
                  ),
                  child: const Scaffold(
                    body: CqPageFrame(
                      children: [
                        QuestionOptionTile(
                          label: label,
                          selected: true,
                          multiple: true,
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            );
            expect(find.text(label), findsOneWidget);
          },
        );

        testWidgets(
          'growable action stays inside ${width.toInt()}px / ${scale}x',
          (tester) async {
            configureViewport(tester, width, scale);
            await tester.pumpWidget(
              MaterialApp(
                home: MediaQuery(
                  data: MediaQueryData(
                    size: Size(width, 720),
                    textScaler: TextScaler.linear(scale),
                  ),
                  child: const Scaffold(
                    body: CqPageFrame(
                      children: [
                        CqFullWidthAction(
                          text: 'Save and continue to the next question',
                          onPressed: null,
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            );
            expect(find.text('Save and continue to the next question'), findsOneWidget);
          },
        );
      }
    }
  });

  group('Customer questionnaire answer interactions', () {
    for (final width in _widths) {
      for (final scale in _scales) {
        testWidgets(
          'select, change and save at ${width.toInt()}px / ${scale}x',
          (tester) async {
            final vm = await _pumpSession(
              tester,
              width: width,
              scale: scale,
              slotId: _longSlotId,
            );

            expect(find.byKey(const Key('cq-wording')), findsOneWidget);
            expect(find.byKey(const Key('cq-slot')), findsOneWidget);

            await tester.tap(find.byKey(const Key('cq-option-NONE')));
            await tester.pumpAndSettle();
            expect(vm.selected, contains('NONE'));

            await tester.tap(find.byKey(const Key('cq-option-DAYS_1_3')));
            await tester.pumpAndSettle();
            expect(vm.selected, {'DAYS_1_3'});

            await tester.tap(find.byKey(const Key('cq-answer')));
            await tester.pump();
            await tester.pumpAndSettle();
            expect(vm.answerCalls, 1);
            expect(vm.busy, isFalse);
          },
        );
      }
    }
  });

  group('Keyboard visibility', () {
    for (final scale in _scales) {
      testWidgets(
        'answer panel stays scrollable with keyboard inset at ${scale}x',
        (tester) async {
          configureViewport(tester, 320, scale);
          await tester.pumpWidget(
            MaterialApp(
              home: MediaQuery(
                data: MediaQueryData(
                  size: const Size(320, 720),
                  viewInsets: const EdgeInsets.only(bottom: 300),
                  textScaler: TextScaler.linear(scale),
                ),
                child: Scaffold(
                  resizeToAvoidBottomInset: true,
                  body: CqPageFrame(
                    children: [
                      CqPanel(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Row(
                              crossAxisAlignment: CrossAxisAlignment.center,
                              children: [
                                Flexible(
                                  child: Container(
                                    padding: EdgeInsets.symmetric(
                                      horizontal: 12,
                                      vertical: 6,
                                    ),
                                    decoration: BoxDecoration(
                                      color: CqUiColors.blueSoft,
                                      borderRadius: BorderRadius.all(
                                        Radius.circular(8),
                                      ),
                                    ),
                                    child: Text(
                                      'Question',
                                      style: TextStyle(
                                        color: CqUiColors.blue,
                                        fontWeight: FontWeight.w800,
                                      ),
                                    ),
                                  ),
                                ),
                                SizedBox(width: 8),
                                Icon(Icons.assignment_outlined),
                              ],
                            ),
                            SizedBox(height: 12),
                            QuestionOptionTile(
                              label:
                                  'A long generated response option that wraps '
                                  'while the keyboard is visible',
                              selected: true,
                              multiple: true,
                            ),
                            CqFullWidthAction(
                              text: 'Save answer',
                              onPressed: null,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          );
          expect(find.byKey(const Key('cq-option-NONE')), findsNothing);
          expect(find.text('Save answer'), findsOneWidget);
        },
      );
    }
  });
}
