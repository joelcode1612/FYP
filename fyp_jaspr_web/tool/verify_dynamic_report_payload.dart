import 'dart:convert';
import 'dart:io';
import 'package:sitewise_jaspr_web/features/assessment/data/question_charts.dart';
void main() {
 final raw=jsonDecode(File('../backend/var/stage5_ar_20261203/synthetic_sixty_eleven/REPORT_CHART_READBACK.json').readAsStringSync()) as Map<String,dynamic>;
 final dynamicRows=(raw['questions'] as List).where((r)=>r['question_id'].startsWith('v7:')).toList();
 var count=0;var explanations=0;
 for(final rawRow in dynamicRows){final row=QuestionChartRow.tryParse(rawRow);if(row==null||!row.isDrawable)throw StateError('Not drawable: ${rawRow['question_id']} ${row?.specRefusalCode}');count++;if(row.explanation?.boundToChart(row.spec?.evidenceContextHash)==true)explanations++;}
 print('Snapshot-bound explanations: $explanations');
 print('Actual API payload parsed: $count/11 dynamic charts drawable; no production admission granted.');
}
