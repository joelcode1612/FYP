from sitewise.project1 import qg_explanation_audit as a
import sitewise.api.v1.qg_explanation as qe
eng = a.engine_from_settings()
print('audit engine declared :', eng is not None)
print('audit schema installed:', a.installed(eng) if eng is not None else 'n/a')
print('explanation routes    :', sorted(r.path for r in qe.router.routes))
