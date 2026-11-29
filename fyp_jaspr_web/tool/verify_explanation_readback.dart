// Parses a captured live `ee01-explanation-readback/1` response with the real
// frontend adapter, so the check is against the actual HTTP body rather than a
// hand-written fixture.
//
// Usage:
//   dart run tool/verify_explanation_readback.dart <path-to-json>
import 'dart:convert';
import 'dart:io';

import 'package:sitewise_jaspr_web/features/assessment/data/explanation_candidate.dart';

void main(List<String> args) {
  final path = args.isEmpty ? '../backend/var/_chk/read_q01.json' : args.first;
  final raw = File(path).readAsStringSync();
  final json = jsonDecode(raw) as Map<String, dynamic>;

  stdout.writeln('source file        : $path');
  stdout.writeln('contract_version   : ${json['contract_version']}');

  final panel = ExplanationPanel.fromReadback(json);

  stdout.writeln('');
  stdout.writeln('--- parsed by ExplanationPanel.fromReadback ---');
  stdout.writeln('moduleHeld         : ${panel.moduleHeld}');
  stdout.writeln('isHeldExplanation  : ${panel.isHeldExplanation}');
  stdout.writeln('isReportAdmissible : ${panel.isReportAdmissible}');
  stdout.writeln('isRenderable       : ${panel.isRenderable}');
  stdout.writeln('stateLabel         : ${panel.stateLabel}');
  stdout.writeln('questionId         : ${panel.questionId}');
  stdout.writeln('resultId           : ${panel.resultId}');
  stdout.writeln('validationStatus   : ${panel.validationStatus}');
  stdout.writeln('admissionState     : ${panel.admissionState}');
  stdout.writeln('boundToSnapshot    : '
      '${panel.boundToSnapshot(panel.snapshotId)}');
  stdout.writeln('');
  stdout.writeln('headline           : ${panel.headline}');
  stdout.writeln('observation        : ${panel.observation}');
  stdout.writeln('limitations        : ${panel.limitations}');
  stdout.writeln('summary            : ${panel.summary}');

  final ok = panel.isRenderable &&
      panel.isHeldExplanation &&
      !panel.isReportAdmissible &&
      panel.questionId == 'Q01';
  stdout.writeln('');
  stdout.writeln(ok
      ? 'RESULT: the report may draw this panel as a withheld card.'
      : 'RESULT: unexpected adapter state.');
  exitCode = ok ? 0 : 1;
}
