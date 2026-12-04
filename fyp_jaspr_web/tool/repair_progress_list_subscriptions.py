from pathlib import Path
root=Path('lib')
items=[('features/assessment/presentation/pages/assessment_history_page.dart','_AssessmentHistoryPageState','_reload(_offset)'),('features/assessment/presentation/pages/assessment_report_selector_view.dart','_AssessmentReportSelectorViewState','_reload()'),('features/dashboard/presentation/pages/entrepreneur_dashboard_page.dart','_DashboardPageState','setState(() => _history = _loadHistory())')]
for path,cls,call in items:
 p=root/path;s=p.read_text(encoding="utf-8");imp="import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';\n"
 if imp not in s:s=imp+s
 marker='  static const _api = AssessmentApi();' if cls!='_DashboardPageState' else '  late Future<HistoryLoad> _history = _loadHistory();'
 addition='''
  void _assessmentChanged(){if(mounted) CALL;}
  @override
  void initState(){super.initState();AssessmentChangeBus.instance.attachAll(_assessmentChanged);}
  @override
  void dispose(){AssessmentChangeBus.instance.detachAll(_assessmentChanged);super.dispose();}
'''.replace('CALL',call)
 if '_assessmentChanged()' not in s:s=s.replace(marker,marker+addition,1)
 p.write_text(s,encoding="utf-8")

