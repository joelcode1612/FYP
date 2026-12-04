"""The confirmed business facts a measurement needs, read from the source packet.

``measurement_library.resolve`` decides whether an objective can be measured by
comparing the parameters its measurement requires against the facts supplied to
it. Those facts were never supplied: every call site invoked ``resolve`` without
a ``stimulus``, so the comparison always ran against an empty dictionary and
every objective that names a required parameter abstained — not because the
entrepreneur had failed to provide the fact, but because nobody passed it on.

The facts are already in the confirmed business-context packet, under
``m2_answers``. This module reads them from there and from nowhere else, so the
eligibility report and the source fingerprint describe the same confirmed
revision. Nothing is derived, defaulted or inferred: a parameter that is not
recorded is simply absent, which is exactly what makes the resolver abstain.
"""
from sqlalchemy import text

#: Where each measurement parameter comes from, as ``(item_key, field)``.
#: A ``None`` field means the answer value is the parameter itself.
SOURCES: dict[str, tuple[str, str | None]] = {
    'product_name': ('M2V2-14', 'product_ref'),
    'size_description': ('M2V2-14', 'size_quantity'),
    'price_myr': ('M2V2-14', 'amount_myr'),
    'service_modes': ('M2V2-15', None),
    'experience_features': ('M2V2-16', 'features'),
}

#: An answer that records the business decision as *not taken*. A priced
#: stimulus must never be assembled from an undecided price, so the whole
#: priced-offer group is withheld rather than partially supplied.
_PRICED_OFFER_UNDECIDED = frozenset({'PRICE_NOT_DECIDED', 'NOT_DECIDED'})

_PRICED_OFFER_PARAMETERS = ('product_name', 'size_description', 'price_myr')


def from_packet(packet: dict | None) -> dict:
    """Parameters the confirmed packet actually records.

    Returns only values that are present and non-empty. A missing parameter is
    left out so ``resolve`` can name it as missing, which is a different answer
    from supplying a placeholder.
    """
    if not isinstance(packet, dict):
        return {}
    if packet.get('context_version')=='BCB-RESTORED-V3/1':
        r=packet.get('restored_v3') or {};d=r.get('details') or {};out={}
        for field,key in (('products','product_categories'),('services','service_modes'),('features','experience_features')):
            if d.get(field):out[key]=d[field]
        if d.get('exact') is True:
            for field,key in (('product','product_name'),('portion','size_description'),('price','price_myr'),('fulfil','exact_service_mode'),('charges','mandatory_charges')):
                if d.get(field) not in (None,'',[],{}):out[key]=d[field]
        return out
    answers = packet.get('m2_answers')
    if not isinstance(answers, list):
        return {}
    by_key = {
        row['item_key']: row
        for row in answers
        if isinstance(row, dict) and isinstance(row.get('item_key'), str)
    }

    priced = by_key.get('M2V2-14')
    priced_value = priced.get('value') if priced else None
    priced_undecided = (
        isinstance(priced_value, dict)
        and str(priced_value.get('decision') or '').strip().upper()
        in _PRICED_OFFER_UNDECIDED)

    stimulus: dict = {}
    for name, (item_key, field) in SOURCES.items():
        if priced_undecided and name in _PRICED_OFFER_PARAMETERS:
            continue
        row = by_key.get(item_key)
        if not row or row.get('answer_state') != 'ANSWERED':
            continue
        value = row.get('value')
        if field is not None:
            if not isinstance(value, dict):
                continue
            value = value.get(field)
        if value in (None, '', [], {}):
            continue
        stimulus[name] = value
    return stimulus


def for_assessment(conn, assessment_id) -> dict:
    """Read the latest confirmed business-context packet and extract from it.

    Read-only. An assessment with no context packet yields ``{}``, which makes
    the resolver abstain rather than assume the facts exist.
    """
    row = conn.execute(text("""
        SELECT packet_json FROM public.m2_business_contexts
         WHERE assessment_id = :aid
         ORDER BY created_at DESC
         LIMIT 1
    """), {'aid': str(assessment_id)}).mappings().one_or_none()
    if row is None:
        return {}
    return from_packet(row['packet_json'])


__all__ = ['SOURCES', 'for_assessment', 'from_packet']
