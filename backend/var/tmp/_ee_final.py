from sitewise.core.config import settings
print('ee01_explanation_enabled =', settings.ee01_explanation_enabled)
print('cq_runtime_enabled       =', settings.cq_runtime_enabled)
print('audit_dsn_declared       =', bool(settings.project1_audit_database_url.get_secret_value()))
