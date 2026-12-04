from pathlib import Path
p=Path('lib/features/dashboard/presentation/pages/entrepreneur_dashboard_page.dart');s=p.read_text(encoding='utf-8');needle='  late Future<ApiResult<AssessmentRecord?>> _future = _api.current();';s=s.replace(needle,needle+'''
  void _assessmentChanged(){if(mounted)setState(()=>_future=_api.current());}
  @override
  void initState(){super.initState();AssessmentChangeBus.instance.attachAll(_assessmentChanged);}
  @override
  void dispose(){AssessmentChangeBus.instance.detachAll(_assessmentChanged);super.dispose();}
''');p.write_text(s,encoding='utf-8')
