"""Deterministic Stage 3 presentation/explanation builder for Restored V3.

This module is a *presentation* layer over the already authoritative V3 review.
It never computes a finding, admission rule, readiness decision or coverage
result: those remain the outputs of ``restored_v3_engine.cjs`` and
``RestoredV3Review``. It only renders the source-exact explanations from the
reference HTML using values frozen in the confirmed BCB packet.

There is no model call, no second engine, no new table and no write. The output
is reproducible from (confirmation id, revision, context packet hash, source
hash and template version), all of which are returned with it.
"""
from __future__ import annotations

import math
from typing import Any

from sitewise.services.business_context_v1 import source_hash

VERSION = 'restored-v3-explanation/1'
TEMPLATE_PREFIX = 'V3-EXPL-'

# ---------------------------------------------------------------------------
# The complete 29-entry catalogue from competitiveInsight(). The prose is the
# original reference wording; IDs/version are added so a rendered explanation
# can be reproduced without storing a second copy of the result.
# ---------------------------------------------------------------------------
STRATEGY_TEMPLATES: tuple[dict[str, str], ...] = (
    {'key': 'Affordable complete meals', 'family': 'Affordability',
     'plan': 'offer affordable complete meals',
     'reason': 'Customers may compare what is included in each meal, how filling it is and the total price. A cheaper meal may not be their first choice if another option offers better value.'},
    {'key': 'Low-priced individual dishes', 'family': 'Affordability',
     'plan': 'offer low-priced individual dishes',
     'reason': 'A single dish may be cheap, but customers may need several items for a full meal. They may compare the total cost, portion size and convenience with their usual food options.'},
    {'key': 'Customer meal promotions', 'family': 'Affordability',
     'plan': 'offer meal promotions',
     'reason': 'A promotion may attract attention, but customers may still prefer their usual outlet if its everyday prices or meal choices suit them better.'},
    {'key': 'Student meal promotions', 'family': 'Affordability',
     'plan': 'offer student meal promotions',
     'reason': 'Student discounts may attract attention, but students may still compare the total meal cost, portion size and when the promotion is available.'},
    {'key': 'Smaller portions at lower prices', 'family': 'Affordability',
     'plan': 'offer smaller portions at lower prices',
     'reason': 'Some customers may welcome a lighter meal, while others may prefer a larger portion that keeps them full. A lower price does not always mean better value to them.'},
    {'key': 'Signature dishes or drinks', 'family': 'Product differentiation',
     'plan': 'offer signature dishes or drinks',
     'reason': 'A special dish or drink may attract attention, but customers may still prefer familiar flavours or their usual favourites.'},
    {'key': 'Special dietary options', 'family': 'Product differentiation',
     'plan': 'offer special dietary options',
     'reason': 'Customers who need or prefer these options may appreciate them. Others may care more about taste, price or variety. We need to understand whether these options would make customers choose your business.'},
    {'key': 'Regional or specialty cuisine', 'family': 'Product differentiation',
     'plan': 'offer regional or specialty cuisine',
     'reason': 'Some customers may enjoy trying a different cuisine, while others may prefer familiar meals. Offering something different does not guarantee they will choose it.'},
    {'key': 'Ingredient quality', 'family': 'Product differentiation',
     'plan': 'focus on ingredient quality',
     'reason': 'Customers may appreciate better ingredients, but they may also compare taste, portion size and price. Better ingredients alone may not change where they buy food.'},
    {'key': 'Consistent food quality', 'family': 'Product differentiation',
     'plan': 'focus on consistent food quality',
     'reason': 'Customers may value getting the same good taste every time. However, they may already trust their usual food outlet and need a reason to try yours.'},
    {'key': 'Personalized service', 'family': 'Service and experience',
     'plan': 'offer personalized service',
     'reason': 'Friendly, personal attention may appeal to some customers. Others may prefer quick service or lower prices, especially when they are in a hurry.'},
    {'key': 'Comfortable place to relax', 'family': 'Service and experience',
     'plan': 'provide a comfortable place to relax',
     'reason': 'Some customers may want to sit and relax, while others may only want a quick meal. Comfortable seating may not be enough to make them change where they eat.'},
    {'key': 'Workspace for study or work', 'family': 'Service and experience',
     'plan': 'provide a place to study or work',
     'reason': 'Customers who need a place to study or work may value seating, Wi-Fi or power sockets. Others may simply want food. It is worth finding out whether a workspace would make them choose your business.'},
    {'key': 'Social gathering place', 'family': 'Service and experience',
     'plan': 'provide a place for people to meet',
     'reason': 'People meeting friends or family may value seating for groups, atmosphere and menu choices. They may still prefer another place if it suits their gatherings better.'},
    {'key': 'Quick collection', 'family': 'Convenience',
     'plan': 'offer quick collection',
     'reason': 'Customers in a hurry may value collecting food quickly. They may still choose another outlet if it is closer, cheaper or easier to order from.'},
    {'key': 'Ready-to-serve food', 'family': 'Convenience',
     'plan': 'offer ready-to-serve food',
     'reason': 'Having food ready can reduce waiting time. Some customers may prefer that, while others may prefer food made to order or a wider choice of dishes.'},
    {'key': 'Advance ordering', 'family': 'Convenience',
     'plan': 'offer advance ordering',
     'reason': 'Ordering ahead may help customers save time, but some may prefer to decide what to buy when they arrive. We need to find out whether ordering ahead would make them choose your business.'},
    {'key': 'Easy walk-in purchase', 'family': 'Convenience',
     'plan': 'make walk-in purchases easy',
     'reason': 'An easy walk-in visit may appeal to people who already pass the property. Others may choose an outlet closer to their usual route or destination. Nearby outlets do not tell us which routes customers actually use.'},
    {'key': 'Quick takeaway stop', 'family': 'Convenience',
     'plan': 'offer a quick takeaway stop',
     'reason': 'Customers may want a quick stop, but they may still choose another outlet if it is easier to reach, has shorter waits or offers food they prefer.'},
    {'key': 'Convenient collection point', 'family': 'Convenience',
     'plan': 'offer a convenient collection point',
     'reason': 'A collection point may save time for some customers. Others may prefer a different pickup location that fits their daily routine better.'},
    {'key': 'Affordable meals', 'family': 'Mixed or general positioning',
     'plan': 'offer affordable meals',
     'reason': 'Customers may compare the total cost, portion size and what is included with their usual meal options.'},
    {'key': 'Distinctive products', 'family': 'Mixed or general positioning',
     'plan': 'offer distinctive products',
     'reason': 'Customers may like something different, but they may still prefer familiar flavours or their usual food choices.'},
    {'key': 'Customer experience', 'family': 'Mixed or general positioning',
     'plan': 'focus on the customer experience',
     'reason': 'Some customers may value a pleasant visit, while others may prioritize price, taste or speed.'},
    {'key': 'Fast service', 'family': 'Mixed or general positioning',
     'plan': 'offer fast service',
     'reason': 'Customers with limited time may value faster service, but they may still compare price, food choices and convenience.'},
    {'key': 'Product variety', 'family': 'Mixed or general positioning',
     'plan': 'offer a wider choice of products',
     'reason': 'More choices may appeal to customers with different tastes. Others may prefer an outlet that specializes in their favourite food.'},
    {'key': 'Food or drink quality', 'family': 'Mixed or general positioning',
     'plan': 'focus on food or drink quality',
     'reason': 'Customers may value taste and quality, but they may already be satisfied with their usual outlet or prefer its prices.'},
    {'key': 'Comfort or atmosphere', 'family': 'Mixed or general positioning',
     'plan': 'focus on comfort and atmosphere',
     'reason': 'Some customers may prefer a comfortable place to spend time. Others may care more about getting a quick, affordable meal.'},
    {'key': 'Speed of service', 'family': 'Mixed or general positioning',
     'plan': 'focus on speed of service',
     'reason': 'Shorter waits may help customers with limited time. Others may be willing to wait for food they prefer.'},
    {'key': 'Convenient access', 'family': 'Mixed or general positioning',
     'plan': 'make the business easy to reach',
     'reason': 'Customers may value easy access, but what is convenient depends on where they are coming from and how they travel.'},
)
for _i, _t in enumerate(STRATEGY_TEMPLATES, 1):
    _t['id'] = f'{TEMPLATE_PREFIX}{_i:02d}'
BY_KEY = {t['key']: t for t in STRATEGY_TEMPLATES}

# The installed Restored V3 instrument asks A3 with four broad codes. These are
# explicit presentation bridges to the reference's general-positioning entries.
# They do not change the stored answer, the A3 predicate or the routing audit.
PRODUCTION_A3_BRIDGE = {
    'Price': 'Affordable meals',
    'Distinct products': 'Distinctive products',
    'Experience or convenience': 'Customer experience',
    'Affordable prices': 'Affordable meals',
}
FALLBACK_TEMPLATE = {
    'id': f'{TEMPLATE_PREFIX}FALLBACK',
    'key': 'Cautious fallback — no settled main feature',
    'family': 'Cautious fallback',
    'plan': '',
    'reason': 'Customers may value different parts of your offer. Decide which features you will actually offer so customers can compare them fairly with their usual options.',
}

PLAIN_OBJECTIVES = {
    'O01': ('Customer interest', 'Find out whether people would like to visit your business.', 'Choose your business type and location first.', 'Answers show what people say they would do, not actual visits or sales.'),
    'O02': ('Food and drink preferences', 'Find out which of your planned food and drink types interest customers.', 'Choose the types of food and drink you plan to sell.', 'Interest does not guarantee purchases or show which option wins unless customers compare options.'),
    'O03': ('Customer acceptance of your prices', 'Find out whether customers would accept the price of a specific product.', 'Provide the product name, portion, total price, service type and charges.', 'This checks one specific price, not overall spending or the maximum price customers would pay.'),
    'O04': ('Preferred ways to buy', 'Find out whether customers prefer options such as eating in, takeaway or delivery.', 'Choose the service options you plan to offer.', 'Answers show preferences, not actual use.'),
    'O05': ('Features customers value', 'Find out which planned features matter most to customers.', 'Choose the features you plan to offer.', 'This does not measure actual customer satisfaction.'),
    'O06': ('Which customers are most interested', 'Compare interest in your business across customer groups.', 'Define your business and location, and check that the survey can identify customer groups and compare their interest.', 'Knowing a customer group alone does not tell us how interested it is.'),
    'AO01': ('Choosing your business over other options', 'Find out whether customers would choose your business instead of their usual alternatives.', 'Define your offer, service type and buying occasion. Ask people who have a relevant existing alternative.', 'Answers show intended choices, not actual sales, competitor strength or market share.'),
    'AO02': ('Stopping to buy during daily trips', 'Find out whether people would stop at your business during trips they already make.', 'Define your location, products, buying occasion and in-person service. Ask people who already travel through the area.', 'Answers do not show actual foot traffic or purchases.'),
    'AO03': ('Ease of reaching your business', 'Find out what might make customers reluctant to visit this location.', 'Confirm the location and in-person service. Ask customers about travel difficulties without suggesting an answer.', 'Answers describe what customers think may be difficult, not proven physical obstacles.'),
    'AO04': ('Preferred ways to order', 'Find out which ordering method customers prefer.', 'Define at least two ordering methods you can offer.', 'Preferences do not establish actual orders.'),
    'AO05': ('Paying in advance', 'Find out whether customers would accept the planned advance payment terms.', 'Define the amount, payment timing and refund terms.', 'This does not establish actual payments.'),
    'AO06': ('Making reservations', 'Find out whether customers would accept your booking rules.', 'Define your reservation and cancellation terms.', 'This does not establish actual bookings.'),
    'AO07': ('Choosing a replacement product', 'Find out whether customers would accept a replacement if their preferred item is unavailable.', 'Name the original product and its replacement.', 'This does not establish actual replacement purchases.'),
}

COVERAGE_NOTES = {
    'AO01': 'O01 measures stated visit interest, O02 menu-category interest and O03 acceptance of an exact offer. These definitions do not directly measure choice against an existing alternative. A possible gap remains; the actual Q01–Q13 questions must be audited.',
    'AO02': 'O01 measures general visit interest, not specifically a purchase stop during a journey the respondent already makes. Journey screening is needed; the actual instrument may already cover this construct.',
    'AO03': 'O04 measures preferred fulfilment and O05 the importance of proposed features. Neither definition alone establishes perceived barriers to reaching a particular location. Audit actual existing access questions before adding another objective.',
    'O01': 'The permanent Concept Interest objective already addresses stated interest in the proposed business. Do not add a duplicate objective; visit frequency or concept comparison needs separate coverage review.',
    'O03': 'The permanent Price Acceptability objective remains retained. A general spending range is not acceptance of a specific priced offer. Hold the exact-price measurement until the offer is complete.',
}
PLAIN_GAP = {'uncertain': 'Not checked yet', 'adequate': 'Already covered', 'partial': 'Partly covered', 'absent': 'Not covered'}
GAP_CODE = {'uncertain': 'NOT_CHECKED_YET', 'adequate': 'ALREADY_COVERED', 'partial': 'PARTLY_COVERED', 'absent': 'NOT_COVERED'}
PLAIN_SCOPE = {'Permanent': 'Standard research topic', 'Initial candidate': 'Possible extra topic', 'Backlog': 'Future topic'}

SOURCE_LABELS = {
    'Stage 1 — listed rent': 'Monthly rent at this property',
    'Declared rental limit': 'Your rental limit',
    'A1 — rental plan': 'Your rental plan',
    'F2 — business concept': 'Business type',
    'A2 — concept under consideration': 'Business type you are considering',
    'Stage 1 — mapped F&B outlets / 500m': 'Food and drink outlets within 500m',
    'Stage 1 — peer P75 / sample': 'Comparison threshold / number of properties',
    'F2 — concept': 'Business type',
    'F3 — intended customers': 'Target customers',
    'F4 — expected spending': 'Expected spending per visit',
    'F5 — positioning': 'Reason customers would choose you',
    'A3 — intended offer': 'Your planned offer',
    'D1 — primary feature': 'Main feature of your offer',
    'Stage 1 — transit walk': 'Walking distance to public transport',
    'Exploratory screen': 'Suggested comparison distance',
    'A5 — expected travel mode': 'How customers will travel',
    'F2 — service formats': 'Planned ways to buy',
    'Stage 1 — selected location': 'Selected property',
    'Stage 1 — transit walk (context only)': 'Walking distance to public transport (for context)',
    'Purchasing occasion source': 'Where you gave this answer',
    'Intended occasion': 'When customers would buy',
    # Production engine labels map onto the same reference vocabulary.
    'Property rental': 'Monthly rent at this property',
    'Mapped F&B outlets within 500m': 'Food and drink outlets within 500m',
    'Peer P75 / sample': 'Comparison threshold / number of properties',
    'Transit walking distance': 'Walking distance to public transport',
    'Screening threshold': 'Suggested comparison distance',
    'Location': 'Selected property',
    'F5 — customer demand research': 'Customer demand research reported',
    'F5 — competitor analysis': 'Competitor analysis reported',
    'F5 — pricing research': 'Pricing research reported',
    'F5 — site inspection': 'Site inspection reported',
    'A1 — flexibility': 'Your rental plan',
    'A2 — decision factor': 'Reason the business concept is undecided',
    'A3 — strategy': 'Your planned offer',
    'D1 — supporting evidence': 'Reported support for the planned offer',
    'A4 — basis': 'Where the demand expectation came from',
    'A6 — basis': 'Where the price expectation came from',
}
_PRODUCTION_LOCATION_LABELS = {
    'Property rental', 'Mapped F&B outlets within 500m', 'Peer P75 / sample',
    'Transit walking distance', 'Screening threshold', 'Location',
}

PERMANENT_IDS = ('O01', 'O02', 'O03', 'O04', 'O05', 'O06')


def _money(value: Any) -> str:
    if value is None or value == '':
        return 'Unknown'
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return 'Unknown'
    return 'RM' + f'{number:,.2f}'.rstrip('0').rstrip('.')


def _num(value: Any) -> str:
    if value is None or value == '':
        return 'Unknown'
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return 'Unknown'
    return f'{number:,.2f}'.rstrip('0').rstrip('.')


def _customer_label(value: Any) -> str:
    """Reference customerLabel(), extended to multiple declared segments."""
    if isinstance(value, (list, tuple)):
        labels = [_customer_label(v) for v in value]
        labels = [v for v in labels if v]
        if not labels:
            return 'potential customers'
        return ' and '.join(dict.fromkeys(labels))
    if value is None or value == '' or value == 'Not sure':
        return 'potential customers'
    return str(value).lower()


def _business_label(value: Any) -> str:
    return {
        'Fast food': 'fast-food restaurant', 'Café': 'café',
        'Restaurant': 'restaurant',
        'Bakery, dessert or beverage shop': 'bakery, dessert or drinks shop',
    }.get(str(value), 'business')


def _source_label(key: str) -> str:
    return SOURCE_LABELS.get(key, key)


def _is_location(key: str) -> bool:
    return (key.startswith('Stage 1') or key == 'Exploratory screen'
            or key in _PRODUCTION_LOCATION_LABELS)


def _rows(pairs: list[tuple[str, Any]]) -> list[dict[str, str]]:
    return [{'source': _source_label(str(k)), 'value': _value(v)} for k, v in pairs]


def _value(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ', '.join(str(v) for v in value)
    return str(value) if value is not None else 'Unknown'


def _finite_number(value: Any) -> bool:
    """True only for real, finite numbers; booleans are not measurements."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _distance_m(value: Any) -> str:
    """Render a metre measurement, or an explicit unknown — never 'Unknown m'."""
    return _num(value) + ' m' if _finite_number(value) else 'Unknown'


def peer_stats(inputs: dict[str, Any]) -> dict[str, Any]:
    """Exact reference percentile() over the *confirmed* authorized peer list."""
    prop = inputs.get('property') or {}
    peers = [x for x in (inputs.get('peers') or [])
             if isinstance(x, dict)
             and x.get('state') == prop.get('state')
             and x.get('property_type') == prop.get('property_type')
             and isinstance(x.get('fnb_competitors_500m'), (int, float))
             and math.isfinite(float(x['fnb_competitors_500m']))]
    group = 'Same state and property type'
    if not peers:
        peers = [x for x in (inputs.get('peers') or [])
                 if isinstance(x, dict) and x.get('state') == prop.get('state')
                 and isinstance(x.get('fnb_competitors_500m'), (int, float))]
        group = 'State-wide fallback'
    values = sorted(float(x['fnb_competitors_500m']) for x in peers)
    return {'n': len(values),
            't': values[math.ceil(0.75 * len(values)) - 1] if len(values) >= 20 else None,
            'group': group}


def resolve_strategy(inputs: dict[str, Any]) -> dict[str, Any]:
    """Resolve the reference explanation from the actual confirmed A3/D1."""
    answers = inputs.get('answers') or {}
    a3 = answers.get('A3')
    d1 = answers.get('D1')
    if isinstance(a3, (list, tuple)):
        a3 = a3[0] if len(a3) == 1 else 'Other or mixed approach'
    if isinstance(d1, (list, tuple)):
        d1 = d1[0] if len(d1) == 1 else None
    if a3 in BY_KEY:
        template, source, resolution = BY_KEY[a3], 'A3', 'exact'
    elif a3 == 'Other or mixed approach' and d1 in BY_KEY:
        template, source, resolution = BY_KEY[d1], 'D1', 'mixed-primary-feature'
    elif a3 in PRODUCTION_A3_BRIDGE:
        key = PRODUCTION_A3_BRIDGE[a3]
        template, source, resolution = BY_KEY[key], 'A3', 'production-bridge'
    else:
        template, source, resolution = FALLBACK_TEMPLATE, 'A3', 'cautious-fallback'
    return {**template, 'strategy_value': a3, 'd1_value': d1,
            'strategy_source': source, 'strategy_resolution': resolution,
            'specific': template is not FALLBACK_TEMPLATE}


def _competitive_insight(inputs: dict[str, Any], resolved: dict[str, Any]) -> dict[str, Any]:
    answers = inputs.get('answers') or {}
    details = inputs.get('details') or {}
    prop = inputs.get('property') or {}
    who = _customer_label(answers.get('F3') or details.get('customer_segments'))
    biz = _business_label(answers.get('F2'))
    position = answers.get('F5') if isinstance(answers.get('F5'), str) else None
    position_text = '' if not position or position == 'Not decided' else ' with ' + str(position).lower() + ' as your main approach'
    if resolved['specific']:
        plan = f"You plan to {resolved['plan']} at your {biz} to attract {who}."
    else:
        plan = (f'You are considering a mix of ways to attract {who} to your {biz}'
                f'{position_text}. You have not settled on one main feature yet.')
    spending_value = answers.get('F4')
    if spending_value and spending_value != 'Not decided':
        spending_text = {'Below RM10': 'less than RM10',
                         'RM50 and above': 'RM50 or more'}.get(str(spending_value), str(spending_value))
        spending = f' You expect customers to spend {spending_text} per visit.'
    else:
        spending = ''
    paragraphs = [plan + spending]
    count, peer = prop.get('fnb_competitors_500m'), peer_stats(inputs)['t']
    if isinstance(count, (int, float)) and math.isfinite(float(count)):
        if isinstance(peer, (int, float)) and float(count) >= float(peer):
            paragraphs.append(
                f'There are {_num(count)} mapped food and drink outlets within 500m. '
                f'This meets or exceeds the comparison level of {_num(peer)} outlets, '
                'so customer choice is worth exploring. Not all these outlets are direct competitors.'
            )
        else:
            # No usable peer threshold in this confirmation: state the mapped
            # count only, with the reference's caution, and make no comparison
            # or customer-behaviour claim.
            paragraphs.append(
                f'There are {_num(count)} mapped food and drink outlets within 500m. '
                'Not all these outlets are direct competitors, and their presence '
                'does not establish customer behaviour.'
            )
    paragraphs.append(resolved['reason'])
    paragraphs.append('We want to find out whether customers would choose your business over their usual options.')
    goal = (f"Find out whether {who} would choose your business instead of their usual "
            'food and drink options' + (' when considering your planned offer' if resolved['specific'] else '') + '.')
    return {
        'title': 'Would customers choose your business over other food options?',
        'why_paragraphs': paragraphs,
        'plain_objective': goal,
        'proposed_method': ('Survey customers who already buy similar food or drinks. Describe your '
                            'actual planned offer and ask which option they would choose for the same type of purchase.'),
    }


def _plain_finding(finding: dict[str, Any], inputs: dict[str, Any],
                   resolved: dict[str, Any]) -> dict[str, Any]:
    answers = inputs.get('answers') or {}
    details = inputs.get('details') or {}
    prop = inputs.get('property') or {}
    fid = finding.get('id')
    who = _customer_label(answers.get('F3') or details.get('customer_segments'))
    biz = _business_label(answers.get('F2'))
    physical = any(v in ('Dine-in', 'Takeaway') for v in (details.get('services') or []))
    if fid == 'BP03':
        return _competitive_insight(inputs, resolved)
    if fid == 'BP01':
        a1 = answers.get('A1')
        response = f'Your answer: {a1}.' if a1 else 'You have not said how you plan to handle the difference.'
        return {
            'title': 'Can you afford this property’s rent?',
            'why_paragraphs': [f'The monthly rent is {_money(prop.get("rental_rm"))}, but your planned limit is '
                               f'{_money(inputs.get("budget"))}. {response} Review the rental cost separately '
                               'from customer research.'],
            'plain_objective': 'Decide whether the rent fits your budget.',
            'proposed_method': 'Review your budget separately; a customer survey cannot answer this.',
        }
    if fid == 'BP02':
        return {
            'title': 'Which type of business would customers be interested in?',
            'why_paragraphs': ['You have not chosen a final business type yet. Customers need to know what you '
                               'plan to open before they can say whether they would visit.'],
            'plain_objective': 'Find out whether customers are interested once you choose a business type.',
            'proposed_method': 'Survey potential customers after the business type is defined.',
        }
    if fid == 'BP05':
        walk = prop.get('nearest_transit_walk_m')
        a5 = answers.get('A5')
        if _finite_number(walk):
            distance = _num(walk) + 'm'
            if a5 == 'Public transport':
                why = (f'You expect customers to use public transport. The nearest public transport stop is about '
                       f'{distance} away on foot, beyond the suggested 500m comparison distance. Some customers may '
                       'find this inconvenient. ' +
                       ('' if physical else 'You still need to choose how customers will buy in person. ') +
                       'Distance alone does not prove that customers will find the location difficult to reach.')
            else:
                travel = f'You indicated customers are likely to arrive {str(a5).lower()}.' if a5 else 'You have not said how customers will travel.'
                why = (f'The recorded walking distance to public transport is about {distance}, beyond the suggested '
                       f'500m comparison distance. {travel} The distance is context only: it does not prove the '
                       'location is difficult to reach, and it is not evidence of how customers travel.')
        else:
            # A missing or invalid geographical measurement is never rendered
            # as a distance and never compared against the 500m threshold.
            if a5 == 'Public transport':
                why = ('You expect customers to use public transport. A verified walking distance to the nearest '
                       'public transport stop is not available for this property, so no comparison with the '
                       'suggested 500m comparison distance is made. Some customers may still find access '
                       'inconvenient. ' +
                       ('' if physical else 'You still need to choose how customers will buy in person. ') +
                       'Distance alone does not prove that customers will find the location difficult to reach.')
            else:
                travel = f'You indicated customers are likely to arrive {str(a5).lower()}.' if a5 else 'You have not said how customers will travel.'
                why = (f'A verified walking distance to public transport is not available for this property. '
                       f'{travel} The distance is context only: its absence does not prove the location is '
                       'difficult to reach, and it is not evidence of how customers travel.')
        return {
            'title': 'Would customers find it difficult to reach your business?',
            'why_paragraphs': [why],
            'plain_objective': 'Find out whether travel or walking difficulties would discourage customers from visiting.',
            'proposed_method': 'Survey potential customers who use public transport to reach this area.',
        }
    if fid == 'BP07':
        # `walk` belongs to this branch: it is the transit-walk property value,
        # not a variable carried over from the BP05 branch above.
        walk = prop.get('nearest_transit_walk_m')
        occasion_detail = details.get('occasionDetail') or details.get('occasion') or 'their usual daily trips'
        if occasion_detail == 'On their way to or from campus':
            trip = 'on their way to or from campus'
        elif answers.get('F3') == 'Office workers':
            trip = 'during their usual trips, such as travelling to or from work'
        else:
            trip = 'during their usual daily trips'
        if _finite_number(walk):
            context = (f'The nearest public transport stop is about {_num(walk)}m away on foot, but this does not '
                       'tell us whether your customers pass this location.')
        else:
            context = 'We do not know whether your customers regularly pass this location.'
        why = (f'You plan to attract {who} who buy food or drinks {trip}. Even if they like what you sell, they '
               f'may not stop at your {biz} if it is inconvenient or outside their usual route. {context}' +
               ('' if physical else ' You still need to choose how customers will buy in person.'))
        return {
            'title': 'Would customers stop here to buy food during their daily trips?',
            'why_paragraphs': [why],
            'plain_objective': f'Find out whether {who} would stop at your business to buy food or drinks during trips they already make.',
            'proposed_method': f'Survey {who} who regularly travel through this area.',
        }
    return {
        'title': finding.get('title', 'Research need'),
        'why_paragraphs': [finding.get('why') or finding.get('evidence_text') or ''],
        'plain_objective': finding.get('obj', ''),
        'proposed_method': finding.get('method', ''),
    }


def _evidence(finding: dict[str, Any], inputs: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    answers, details = inputs.get('answers') or {}, inputs.get('details') or {}
    prop = inputs.get('property') or {}
    fid = finding.get('id')
    business: list[tuple[str, Any]] = []
    location: list[tuple[str, Any]] = []
    if fid == 'BP01':
        location = [('Stage 1 — listed rent', _money(prop.get('rental_rm')))]
        business = [('Declared rental limit', _money(inputs.get('budget'))),
                    ('A1 — rental plan', answers.get('A1') or 'Not asked')]
    elif fid == 'BP02':
        business = [('F2 — business concept', answers.get('F2') or 'Not decided'),
                    ('A2 — concept under consideration', answers.get('A2') or 'Not asked')]
    elif fid == 'BP03':
        peer = peer_stats(inputs)
        location = [('Stage 1 — mapped F&B outlets / 500m', _num(prop.get('fnb_competitors_500m'))),
                    ('Stage 1 — peer P75 / sample', f'{_num(peer["t"])} / {peer["n"]}')]
        business = [('F2 — concept', answers.get('F2')), ('F3 — intended customers', answers.get('F3')),
                    ('F4 — expected spending', answers.get('F4')), ('F5 — positioning', answers.get('F5')),
                    ('A3 — intended offer', answers.get('A3') or 'Not asked')]
        if answers.get('D1'):
            business.append(('D1 — primary feature', answers['D1']))
    elif fid == 'BP05':
        location = [('Stage 1 — transit walk', _distance_m(prop.get('nearest_transit_walk_m'))),
                    ('Exploratory screen', '500 m')]
        business = [('F3 — intended customers', answers.get('F3')),
                    ('A5 — expected travel mode', answers.get('A5') or 'Not asked'),
                    ('F2 — service formats', details.get('services') or 'Not specified')]
    elif fid == 'BP07':
        location = [('Stage 1 — selected location', prop.get('address') or 'Unknown'),
                    ('Stage 1 — transit walk (context only)', _distance_m(prop.get('nearest_transit_walk_m')))]
        business = [('F3 — intended customers', answers.get('F3')),
                    ('Purchasing occasion source', details.get('occasionSource') or 'F2 supporting details'),
                    ('Intended occasion', details.get('occasionDetail') or details.get('occasion') or 'Unknown'),
                    ('F2 — service formats', details.get('services') or 'Not specified')]
    else:
        for key, value in (finding.get('ev') or []):
            if not isinstance(key, str):
                continue
            (location if _is_location(key) else business).append((key, value))
    return _rows(business), _rows(location)


def _plain_objective(objective_id: str | None) -> dict[str, Any]:
    entry = PLAIN_OBJECTIVES.get(objective_id or '')
    if not entry:
        return {'name': 'Separate planning note', 'plain': 'Financial review (not a customer survey objective).',
                'needs': 'Not applicable', 'limitation': 'Not a customer survey topic.', 'scope': 'Planning note'}
    return {'name': entry[0], 'plain': entry[1], 'needs': entry[2],
            'limitation': entry[3], 'scope': ''}


def attach(review: dict[str, Any], *, confirmation_id: str | None,
           context_packet_hash: str | None) -> dict[str, Any]:
    """Add presentation fields without touching authoritative decisions/hashes."""
    inputs = ((review.get('confirmed_bcb') or {}).get('restored_v3_inputs') or {})
    references = ((review.get('confirmed_bcb') or {}).get('source_references') or {})
    findings = review.get('findings') or []
    objectives = review.get('objectives') or []
    by_id = {o.get('id'): o for o in objectives if isinstance(o, dict)}
    resolved = resolve_strategy(inputs)
    explanation: dict[str, Any] = {}
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        objective_id = finding.get('map')
        objective = by_id.get(objective_id) or {}
        plain = _plain_objective(objective_id)
        coverage_value = objective.get('gap', 'uncertain')
        business_rows, location_rows = _evidence(finding, inputs)
        text = _plain_finding(finding, inputs, resolved)
        technical = {
            'objective_definition': objective.get('definition'),
            'measurement_boundary': objective.get('boundary'),
            'evidence_references': {k: references.get(k) for k in
                                    ('confirmation', 'snapshot_digest', 'evidence_digest', 'instrument_digest')},
            'source_answer_identifiers': [r.get('item_key') for r in (references.get('answer_revisions') or [])
                                          if isinstance(r, dict) and r.get('answer_state') == 'ANSWERED'],
            'confirmation_revision': review.get('assessment_revision'),
            'confirmation_id': confirmation_id,
            'context_packet_hash': context_packet_hash,
            'explanation_template_version': VERSION,
            'research_limitations': review.get('limitations') or [],
        }
        explanation[finding.get('id')] = {
            'finding_id': finding.get('id'),
            'title': text['title'],
            'scope_label': PLAIN_SCOPE.get(objective.get('scope'),
                                           'Separate planning note' if not objective_id else 'Research objective'),
            'objective_heading': f'{objective_id} — {objective["name"]}' if objective.get('name') else f'{objective_id} — {plain["name"]}',
            'objective_id': objective_id,
            'objective_name': objective.get('name') or plain['name'],
            'objective_scope': objective.get('scope'),
            'business_evidence': business_rows,
            'location_evidence': location_rows,
            'why_paragraphs': [p for p in text['why_paragraphs'] if p],
            'plain_objective': {**plain, 'text': text['plain_objective']},
            'proposed_method': text['proposed_method'],
            'coverage_explanation': COVERAGE_NOTES.get(objective_id,
                                                      'This is a separate financial review, not a reason to add a customer survey objective.'),
            'coverage_status': PLAIN_GAP.get(coverage_value, 'Not checked yet'),
            'coverage_status_code': GAP_CODE.get(coverage_value, 'NOT_CHECKED_YET'),
            'readiness': {
                'authoritative': objective.get('ready'),
                'status': objective.get('status'),
                'needs': objective.get('needs'),
                'reason': objective.get('reason'),
                'text': ('Yes — business details are available.' if objective.get('ready') is True
                         else f'Not yet — {plain["needs"]}'),
            },
            'technical': technical,
            'template': {'id': resolved['id'], 'version': VERSION,
                         'strategy_key': resolved['key'], 'strategy_family': resolved['family'],
                         'strategy_value': resolved['strategy_value'],
                         'strategy_source': resolved['strategy_source'],
                         'strategy_resolution': resolved['strategy_resolution']},
            'source_references': references,
        }
    permanent = [o for o in objectives if o.get('scope') == 'Permanent']
    suggested_ids = []
    for finding in findings:
        oid = finding.get('map')
        if oid and (by_id.get(oid) or {}).get('scope') == 'Initial candidate' and oid not in suggested_ids:
            suggested_ids.append(oid)
    related = {f.get('map'): f.get('id') for f in findings if f.get('map')}
    presentation = {
        'heading': 'Business Insights & Research Needs',
        'intro': ('Based on your business plans and selected property, here are the research topics that could '
                  'help you make better business decisions. These are things to find out about your customers, '
                  'not proof that something is wrong with your business. Suggested objectives still need review '
                  'before extra questions can be included.'),
        'metrics': {'permanent': len(permanent), 'suggested': len(suggested_ids),
                    'total': len(permanent) + len(suggested_ids)},
        'permanent_objectives': [
            {'id': o.get('id'), 'name': o.get('name'),
             'plain': PLAIN_OBJECTIVES.get(o.get('id'), ('', 'Research objective', '', ''))[1],
             'needs': PLAIN_OBJECTIVES.get(o.get('id'), ('', '', 'Not supplied', ''))[2],
             'ready': o.get('ready'), 'related_finding_id': related.get(o.get('id')),
             'scope_label': PLAIN_SCOPE['Permanent']}
            for o in permanent],
        'suggested_groups': [
            {'objective_id': oid,
             'name': (by_id.get(oid) or {}).get('name') or _plain_objective(oid)['name'],
             'finding_ids': [f.get('id') for f in findings if f.get('map') == oid]}
            for oid in suggested_ids],
        'planning_note_ids': [f.get('id') for f in findings if not f.get('map')],
        'future_objectives': [
            {'id': o.get('id'), 'name': o.get('name'),
             'plain': PLAIN_OBJECTIVES.get(o.get('id'), ('', 'Research objective', '', ''))[1]}
            for o in objectives if o.get('scope') == 'Backlog'],
        'strategy_catalogue': [
            {'id': t['id'], 'key': t['key'], 'family': t['family'], 'version': VERSION}
            for t in STRATEGY_TEMPLATES],
        'notes': ['These explanations are deterministic and derived from confirmed declarations and authorized '
                  'location evidence. They are not confirmed customer findings.'],
    }
    binding = {
        'template_version': VERSION,
        'confirmation_id': confirmation_id,
        'assessment_revision': review.get('assessment_revision'),
        'context_packet_hash': context_packet_hash,
        'source_references': references,
        'finding_ids': [f.get('id') for f in findings],
    }
    binding['fingerprint'] = source_hash(binding)
    return {**review, 'explanations': explanation, 'presentation': presentation,
            'explanation_binding': binding,
            'explanation_contract_version': VERSION}
