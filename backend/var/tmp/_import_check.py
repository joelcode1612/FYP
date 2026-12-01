import sitewise.api.v1.qg_explanation as qe
import sitewise.api.v1.qg_candidate_read as qcr
from sitewise.project1 import qg_explanation_audit as a
print('qg_explanation routes:', [r.path for r in qe.router.routes])
print('review route present:', any('review' in r.path for r in qcr.router.routes))
print('audit engine configured:', a.engine_from_settings() is not None)
print('installed(governed):', a.installed(a.engine_from_settings()))
