"""Live read-back of the two corrected diagnostics against the reference cohort.

Read-only: the service's own connection is used, and only ``read`` /
``report_eligibility`` are called.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'src'))

from sqlalchemy import create_engine

from sitewise.core.config import settings
from sitewise.services.cq_collection_state_service import CollectionStateService

ASSESSMENT = '15ad0136-6b51-4ce7-aeb8-762f7db41119'
OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'


def main():
    service = CollectionStateService(create_engine(settings.database_url))
    eligibility = service.report_eligibility(OWNER, ASSESSMENT)
    progress = eligibility['progress']
    print(json.dumps({
        'view_report_available': eligibility['view_report_available'],
        # CP-R03 §5.1: the five levels, read separately.
        'levels': {
            'report_access': eligibility['report_access'],
            'measurement_available': eligibility['measurement_available'],
            'chart_disclosure': eligibility['chart_disclosure'],
            'finding_disclosure': eligibility['finding_disclosure'],
            'recommendation_support': eligibility['recommendation_support'],
        },
        'reasons': eligibility['reasons'],
        'limitations': eligibility['limitations'],
        'measurement_computed': eligibility['concepts']['measurement_computed'],
        'eligibility_cross_check': progress['eligibility_cross_check'],
        'measurement_inventory': {
            'released_questions': progress['measurement_inventory']['released_questions'],
            'inventoried_questions': progress['measurement_inventory']['inventoried_questions'],
            'unmeasured_questions': progress['measurement_inventory']['unmeasured_questions'],
            'complete': progress['measurement_inventory']['complete'],
        },
    }, indent=2, default=str))


if __name__ == '__main__':
    main()
