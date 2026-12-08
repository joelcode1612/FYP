"""Record the owner-approved Stage 4 pool decision for confirmation 7287b560.

Ten questions are retained, each with the entrepreneur's expected answer; four
are dropped. The four drops are the reason the pool is ten and not twelve:

  O02 367cd401  near-duplicate of bf8499fc (category choice, beverage-conditioned)
  O03 54aef184  duplicate of 82a39f6c (identical offer, identical option labels)
  O04 21e10fa7  duplicate of ea9e68c6 (same three formats, leading condition)
  O06 2245f764  measures competitive positioning, not the O06 segment construct

Nothing here is fielding: every decision returns ``fielding_authorized: False``.
"""
from __future__ import annotations

from uuid import UUID

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1 import qg_v7_store
from sitewise.services import v7_question_selection as selection

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CID = UUID('7287b560-82fa-4183-85e2-1a2f186c3cca')
REVISION = 21

#: (objective, row id, expected codes, why the entrepreneur expects this)
RETAIN = [
    ('O01', '3e395f95-dcec-5483-bef0-6d6386c0fe0f', ['SOMEWHAT_INTERESTED'],
     'Stated interest in the café concept at the confirmed spending band. The '
     'entrepreneur expects mild positive interest, not enthusiasm: the concept '
     'is new to the area and the band is above a single-beverage spend.'),
    ('O01', '90fdecf5-01f6-5482-afeb-ca67f11feca1', ['PREFER_PROPOSED'],
     'Comparative preference against the café the respondent already uses. The '
     'entrepreneur expects the proposed café to edge out the current option on '
     'comfortable seating and advance ordering.'),
    ('O02', 'bf8499fc-97c1-5b8f-b6e2-5cb614c83919', ['BREAD_PASTRY'],
     'Which confirmed category is chosen alongside the set. The entrepreneur '
     'expects bread and pastries to dominate because the set already contains a '
     'croissant, so the pairing habit carries over.'),
    ('O02', '97e5c361-aa08-522f-bfa1-cf70659d43ab', ['LATTE'],
     'Which component of the set is preferred if only one could be had. The '
     'entrepreneur expects the latte to be the stronger draw and therefore the '
     'component that should anchor future offers.'),
    ('O03', '82a39f6c-c950-5bb4-b380-9837c0a50662', ['SOMEWHAT_ACCEPTABLE'],
     'Acceptability of the exact RM19.90 set for a social visit. The '
     'entrepreneur expects mild acceptance: defensible for a social occasion, '
     'but not an obvious bargain at this location.'),
    ('O04', 'ea9e68c6-ab3f-5c4a-9b50-2ae4e1a2f7c3', ['DINE_IN'],
     'Which single service format matters most. The entrepreneur expects dine-in '
     'because the confirmed features (comfortable seating, social visit) only '
     'pay off on premises.'),
    ('O05', 'e40b90fb-ab32-52f3-8628-0c24d565ceec', ['SOMEWHAT_IMPORTANT'],
     'Importance of quick collection and advance ordering being offered '
     'together. The entrepreneur expects moderate importance: useful, but not a '
     'reason to choose the café on its own.'),
    ('O05', 'e0ab22b0-2e4e-5679-ab34-f4d0d3ee3183', ['SEATING'],
     'Which features are needed before a social visit would be considered. The '
     'entrepreneur expects comfortable seating to be the only near-mandatory '
     'feature and the convenience pair to be optional.'),
    ('O06', '75478fe4-0ec9-538d-a5ab-5afecc6c6678', ['NEARBY_RESIDENT'],
     'Self-reported segment placement. This is the classifier the O06 '
     'definition requires; the entrepreneur expects most respondents drawn from '
     'the immediate residential area, with a minority from wider Permas Jaya.'),
    ('O06', '5008296a-f332-55f0-8ef3-e99f891ff658', ['SOMEWHAT_INTERESTED'],
     'Interest in the café becoming a regular social-visit venue at the '
     'confirmed band. The entrepreneur expects mild interest: habit formation is '
     'plausible but unproven at this price.'),
]

#: (objective, row id, why it is not in the pool)
DROP = [
    ('O02', '367cd401-7219-5d69-8dc3-2a6c6252349b',
     'Near-duplicate of bf8499fc: same single-choice category preference over '
     'the same four confirmed categories, differing only in whether the '
     'condition is the set or a beverage. One category measure is sufficient.'),
    ('O03', '54aef184-f182-57f7-9b6b-3df4f045c106',
     'Duplicate of 82a39f6c: identical exact offer, identical seven option '
     'labels and the same acceptability construct; only the framing sentence '
     'differs. 82a39f6c is retained because ORDERED_SCALE is the correct type '
     'for an ordinal acceptability scale.'),
    ('O04', '21e10fa7-86f2-51db-bee9-e079b03e919a',
     'Duplicate of ea9e68c6: the same three confirmed formats and the same '
     'single-choice preference. Its advance-ordering condition also pulls '
     'responses toward off-premise formats. ea9e68c6 is retained because a '
     'neutral one-format priority carries no leading condition.'),
    ('O06', '2245f764-bc4f-56c3-8d0c-8681afe2c67e',
     'Not the O06 construct: comparative interest against other cafés measures '
     'competitive positioning. O06 requires comparing concept interest across '
     'respondent segments, which needs a classifier; 75478fe4 supplies it.'),
]


def main() -> int:
    engine = get_m2_engine()
    _, current = selection.current(engine, actor_id=OWNER, assessment_id=AID)
    if current['revision'] != REVISION or str(current['confirmation_id']) != str(CID):
        print('CONTEXT MOVED:', current)
        return 1

    for objective, row_id, codes, why in RETAIN:
        # The pool service only admits an APPROVED question, so the irreversible
        # per-question decision is recorded before the pool intention. Approving
        # here is still not fielding.
        qg_v7_store.decide(engine, actor_id=OWNER, question_row_id=row_id,
                           decision='APPROVED', note=why, assessment_id=AID)
        selection.record(engine, actor_id=OWNER, assessment_id=AID, row_id=row_id,
                         expected_revision=REVISION, confirmation_id=CID,
                         action='SELECT', expected_option_codes=codes, rationale=why)
        result = selection.record(
            engine, actor_id=OWNER, assessment_id=AID, row_id=row_id,
            expected_revision=REVISION, confirmation_id=CID,
            action='CONFIRM', expected_option_codes=codes, rationale=why)
        print('CONFIRM', objective, row_id, '->', result['action'], flush=True)

    for objective, row_id, why in DROP:
        qg_v7_store.decide(engine, actor_id=OWNER, question_row_id=row_id,
                           decision='REJECTED', note=why, assessment_id=AID)
        print('REJECT ', objective, row_id, flush=True)

    print('\nretained', len(RETAIN), 'dropped', len(DROP))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
