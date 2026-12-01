"""Offline tests of exact extracted rules, using synthetic evidence only."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).parent


def example():
    return {
        'property': {'id': 'SYNTHETIC', 'state': 'Johor', 'property_type': 'Shop',
                     'address': 'Synthetic location', 'rental_rm': 2000,
                     'fnb_competitors_500m': 18, 'nearest_transit_walk_m': 600},
        'peers': [{'state': 'Johor', 'property_type': 'Shop',
                   'fnb_competitors_500m': i} for i in range(1, 21)],
        'answers': {'F1': 'First F&B business', 'F2': 'Café',
                    'F3': 'Office workers', 'F4': 'RM10–19.99', 'F5': ['None yet'],
                    'A3': 'Price', 'A5': 'Public transport', 'D1': 'No research yet'},
        'details': {'products': ['Coffee and tea'], 'services': ['Dine-in'],
                    'features': ['Comfortable seating'], 'occasion': 'Meal break'},
        'budget': '', 'revision': 4, 'confirmed_at': '2026-12-01T00:00:00.000Z',
    }


def run(value):
    process = subprocess.run([shutil.which('node'), str(ROOT / 'reference_engine.cjs')],
                             input=json.dumps(value), text=True, encoding='utf-8',
                             capture_output=True, timeout=10, check=True)
    return json.loads(process.stdout)


class RestoredRules(unittest.TestCase):
    def test_ranking_cap_and_diagnostic(self):
        result = run(example())
        self.assertEqual(result['selected'], ['A3', 'A5'])
        self.assertEqual([r['id'] for r in result['rules']], ['A1','A2','A3','A5','A4','A6'])
        self.assertEqual(result['diagnostic']['id'], 'D1')
        self.assertEqual(result['peer']['t'], 15)
        self.assertEqual(result['bcb']['revision'], 4)

    def test_cap_preserves_eligible_unasked_gap(self):
        value = example(); value['budget'] = '1000'; value['answers']['F2'] = 'Not decided'
        result = run(value)
        self.assertEqual(result['selected'], ['A1','A2'])
        self.assertIsNone(result['diagnostic'])
        route = next(r for r in result['bcb']['routing'] if r['id']=='A3')
        self.assertEqual(route['outcome'], 'NOT_SELECTED_CAP')
        self.assertEqual(result['bcb']['details'], {})
        finding = next(f for f in result['findings'] if f['id']=='BP03')
        self.assertIn('intended strategy is unknown', finding['evidence_text'])

    def test_peer_minimum_and_state_fallback(self):
        value = example(); value['peers'] = value['peers'][:19]
        result = run(value)
        self.assertIsNone(result['peer']['t'])
        self.assertNotIn('A3', result['selected'])
        value = example(); value['peers'][0]['property_type']='Other'
        result = run(value)
        self.assertEqual(result['peer']['group'], 'State-wide fallback')
        self.assertEqual(result['peer']['t'],15)

    def test_delivery_only_and_boundary(self):
        for distance, services in [(500,['Dine-in']),(700,['Delivery'])]:
            value=example(); value['property']['nearest_transit_walk_m']=distance
            value['details']['services']=services
            self.assertFalse(next(r for r in run(value)['rules'] if r['id']=='A5')['ok'])

    def test_reported_preparation_disables_corresponding_rules(self):
        value=example(); value['answers']['F5']=['Competitor analysis','Site inspection','Customer demand research','Pricing research']
        self.assertEqual(run(value)['selected'],[])

    def test_feedback_wording_preserves_unverified_limit(self):
        value=example(); value['answers']['D1']='Yes, direct feedback'
        finding=next(f for f in run(value)['findings'] if f['id']=='BP03')
        self.assertIn('not been independently verified',finding['evidence_text'])
        self.assertNotIn('but has not reported supporting customer research',finding['evidence_text'])

    def test_exact_offer_and_backlog_are_separate_from_coverage(self):
        value=example(); value['details'].update(exact=True,product='Latte',portion='12 oz',price='12.00',fulfil='Dine-in',charges='All charges included')
        result=run(value); objectives={o['id']:o for o in result['objectives']}
        self.assertTrue(objectives['O03']['ready'])
        for identifier in ['AO04','AO05','AO06','AO07']:
            self.assertFalse(objectives[identifier]['can'])
            self.assertIn('BACKLOG',objectives[identifier]['status'])
        self.assertTrue(all(not o['can'] for o in result['objectives']))
        for price in ['0','-1','12.001','1e2']:
            value['details']['price']=price
            self.assertFalse(next(o for o in run(value)['objectives'] if o['id']=='O03')['ready'])

    def test_journey_trigger_and_no_illustrative_additional_adoption(self):
        value=example(); value['details']['occasion']='During a usual journey'
        result=run(value)
        self.assertIn('BP07',[f['id'] for f in result['findings']])
        self.assertTrue(all(not i['id'].startswith('AO') for i in result['illustrative_items']))
        self.assertEqual(len(result['fixed']),5)
        self.assertEqual(len(result['catalog']),13)


if __name__ == '__main__':
    unittest.main()
