from sitewise.core.config import settings
print('ee01_explanation_enabled =', settings.ee01_explanation_enabled)
print('cq_runtime_enabled       =', settings.cq_runtime_enabled)
print('explanation_store_target =', bool(settings.explanation_store_database_url.get_secret_value()))
print('expected_db              =', settings.explanation_store_expected_database)
print('expected_port            =', settings.explanation_store_expected_port)
print('ee01_expected_db         =', settings.ee01_expected_database)
