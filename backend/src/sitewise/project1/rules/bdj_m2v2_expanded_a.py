"""Expanded deterministic BDJ policy — Approach A, ruleset 2.0.

What this replaces, and what it does not
----------------------------------------
``RULES_V1`` fired on seven literal uncertainty tokens (``UNDECIDED``,
``UNKNOWN``, ``NOT_DECIDED``, ``PRICE_NOT_DECIDED``, ``UNSURE``) and emitted
``INFORMATION_GAP`` only. That is a token scan, not an evaluation: it can say
"this answer says undecided" and nothing else. It cannot see that an exact price
is a business decision rather than evidence of customer acceptance, that a
delivery-only concept declaring an in-store occasion is in tension with itself,
or that "informal feedback" is not measured customer evidence.

This module keeps that literal scan as its first category and adds four more
that the confirmed M2V2 declarations can actually support. Every rule is written
against the real instrument (``instruments/m2v2_20261122/definition.json``): the
real item keys, the real option codes, the real composite field names, and the
instrument's own declared rules, which are cited rather than paraphrased.

Design constraints taken from the owner's decision
--------------------------------------------------
* No rule invents a business fact. Each finding restates declared values and
  names the limitation of what those values establish.
* No rule converts a business decision into a defect. A price the entrepreneur
  decided is a decision; the finding, if any, is about the *evidence* for
  customer acceptance, and it says so.
* Different groups, preferences or characteristics are never treated as
  contradictions. A ``POTENTIAL_INCONSISTENCY`` needs two declarations that
  cannot both describe the same concept.
* Where free text cannot be interpreted deterministically the rule does not
  guess: it reports ``AMBIGUITY`` and asks the entrepreneur, or abstains.
* A finding is not a research objective. Dispositions are assigned by rule; only
  ``CUSTOMER_RESEARCH`` is eligible for the existing finding-intake contract.

Evidence limitation of the whole ruleset
----------------------------------------
These rules read *declarations*. They can establish that a declaration is
absent, explicitly undecided, mutually incompatible with another declaration, or
unaccompanied by measured evidence. They cannot establish that a business idea
is good or bad, that demand exists, or that a declared price is wrong. Every
``evidence_limitations`` string says what the rule cannot see.
"""
from __future__ import annotations

RULE_VERSION = 'BDJ-M2V2-A-2.0'
STATUS = 'APPROVED_FOR_IMPLEMENTATION'
#: Set by the owner decision of 2026-11-27, which replaced Approach B with the
#: expanded deterministic mechanism for this release. Registration in
#: ``bdj.RULE_MODULES`` is still gated on a byte-identical SHA-256 pin, so this
#: flag alone cannot activate the ruleset.
ADOPTED = True
INSTRUMENT_VERSION = 'M2V2-20261122-1'
SUPPORTED_INSTRUMENT_VERSIONS = ('M2V2-20261122-1',)

#: The five categories this policy may emit. Identical vocabulary to the
#: evidence-supported policy so a reader does not have to learn a third set of
#: names; the difference is who decides, not what the words mean.
CATEGORIES = ('INFORMATION_GAP', 'POTENTIAL_INCONSISTENCY', 'AMBIGUITY',
              'UNVERIFIED_HYPOTHESIS', 'INSUFFICIENT_EVIDENCE')

#: Construct keys used for coverage resolution. They are matched against
#: ``objective_registry.OBJECTIVES`` by construct text, not by identifier alone,
#: so an objective id cannot be cited for a construct it does not measure.
CONSTRUCT_OBJECTIVE = {
    'CONCEPT_INTEREST': 'O1',
    'PRODUCT_PREFERENCE': 'O2',
    'PRICE_ACCEPTABILITY': 'O3',
    'SERVICE_PREFERENCE': 'O4',
    'EXPERIENCE_PREFERENCE': 'O5',
    'SEGMENT_INTEREST': 'O6',
}

#: Evidence sources the instrument treats as *measured* customer evidence, as
#: opposed to the entrepreneur's own observation. Taken from M2V2-08's option
#: list; ``PUBLISHED_RESEARCH`` is deliberately in neither set because it is
#: evidence about other markets, which is a different limitation.
MEASURED_SOURCES = ('CUSTOMER_INTERVIEWS', 'CUSTOMER_SURVEY')
OBSERVATIONAL_SOURCES = ('PERSONAL_OBSERVATION', 'INFORMAL_FEEDBACK')

#: Occasions that imply a customer is physically present. M2V2-07's own source
#: rule is "Do not force an in-person visit occasion for a delivery-only
#: concept", so the instrument itself treats these as in-venue occasions.
IN_VENUE_OCCASIONS = ('STUDY_WORK', 'SOCIAL', 'MEAL_SNACK', 'LEISURE')
IN_VENUE_FEATURES = ('QUIET_WORK_SPACE', 'SOCIAL_SEATING', 'OUTDOOR_SEATING')
IN_VENUE_FORMATS = ('DINE_IN',)

#: M2V2-04's own option codes. M2V2-17's ``group`` field is declared as TEXT,
#: not as a reference to this list, so a declared segment may be free text. The
#: segment rule therefore compares only when the text is recognisably one of
#: these codes: matching arbitrary text against a code list would report
#: "students" as inconsistent with STUDENTS, which is a spelling difference, not
#: a contradiction. Text that does not resolve to a code is left to entrepreneur
#: clarification rather than being reported as an inconsistency.
TARGET_GROUP_CODES = ('STUDENTS', 'OFFICE_WORKERS', 'RESIDENTS', 'VISITORS',
                      'REMOTE_WORKERS', 'OTHER_UNLISTED')


def _rule(rule_id, kind, reads, condition, disposition, construct,
          explanation, limitation, positive, negative, boundary, cite):
    return {
        'rule_id': rule_id, 'rule_version': RULE_VERSION, 'kind': kind,
        'reads': tuple(reads), 'condition': condition,
        'disposition': disposition, 'construct': construct,
        'explanation': explanation, 'evidence_limitation': limitation,
        'positive_case': positive, 'negative_case': negative,
        'boundary_case': boundary, 'instrument_citation': cite,
    }


RULE_CATALOGUE = (
    # -- INFORMATION_GAP: the entrepreneur declared the thing undecided ------
    _rule('M2V2-A2-IG-01', 'INFORMATION_GAP', ('M2V2-01',),
          'M2V2-01 is exactly UNDECIDED.',
          'ENTREPRENEUR_CLARIFICATION', None,
          'The study area is explicitly not decided, so the concept has no '
          'confirmed geographic scope.',
          'A location choice is the entrepreneur\'s decision; no rule here can '
          'choose an area or say which area would perform better.',
          'M2V2-01 = UNDECIDED', 'M2V2-01 = SELANGOR',
          'M2V2-01 not answered at all is a completeness gap handled by the '
          'instrument, not by this rule.',
          'M2V2-01 option UNDECIDED, label "I have not decided on an area".'),
    _rule('M2V2-A2-IG-02', 'INFORMATION_GAP', ('M2V2-02',),
          'M2V2-02 is exactly UNDECIDED.',
          'ENTREPRENEUR_CLARIFICATION', 'SERVICE_PREFERENCE',
          'The intended service format is explicitly not decided.',
          'Which format suits the concept is a business choice; the rule cannot '
          'infer it from the other declarations.',
          'M2V2-02 = UNDECIDED', 'M2V2-02 = HYBRID',
          'M2V2-15 decided while M2V2-02 undecided is a different rule '
          '(M2V2-A2-PI-01) and is not fired here.',
          'M2V2-02 option UNDECIDED.'),
    _rule('M2V2-A2-IG-03', 'INFORMATION_GAP', ('M2V2-03',),
          'M2V2-03 contains UNDECIDED.',
          'ENTREPRENEUR_CLARIFICATION', 'PRODUCT_PREFERENCE',
          'The planned product categories are explicitly not decided.',
          'The rule cannot propose a category set; category choice is the '
          'entrepreneur\'s decision.',
          'M2V2-03 = [UNDECIDED]', 'M2V2-03 = [COFFEE, BAKED_GOODS]',
          'UNDECIDED combined with other selections is refused at answer time '
          'by the instrument, so it is not a boundary case here.',
          'M2V2-03 rule: UNDECIDED cannot be combined with other selections.'),
    _rule('M2V2-A2-IG-04', 'INFORMATION_GAP', ('M2V2-04',),
          'M2V2-04 contains UNDECIDED.',
          'ENTREPRENEUR_CLARIFICATION', 'SEGMENT_INTEREST',
          'The intended customer groups are explicitly not decided.',
          'The rule cannot choose a target group, and a different group is not '
          'evidence of a problem.',
          'M2V2-04 = [UNDECIDED]', 'M2V2-04 = [OFFICE_WORKERS, VISITORS]',
          'OTHER_UNLISTED without UNDECIDED is AMBIGUITY, not a gap.',
          'M2V2-04 rule: UNDECIDED cannot be combined with other selections.'),
    _rule('M2V2-A2-IG-05', 'INFORMATION_GAP', ('M2V2-06',),
          'M2V2-06 is exactly UNDECIDED.',
          'ENTREPRENEUR_CLARIFICATION', 'CONCEPT_INTEREST',
          'The concept emphasis is explicitly not decided.',
          'Emphasis is a positioning decision; the rule cannot supply one.',
          'M2V2-06 = UNDECIDED', 'M2V2-06 = QUALITY',
          'OTHER_UNLISTED is AMBIGUITY (M2V2-A2-AM-02), not a gap.',
          'M2V2-06 option UNDECIDED.'),
    _rule('M2V2-A2-IG-06', 'INFORMATION_GAP', ('M2V2-07', 'M2V2-02'),
          'M2V2-07 is UNDECIDED and the concept is served in venue '
          '(M2V2-02 is DINE_IN or HYBRID).',
          'ENTREPRENEUR_CLARIFICATION', 'SERVICE_PREFERENCE',
          'An in-venue concept has no decided customer occasion.',
          'Occasion is optional in the instrument; the finding is raised only '
          'because an in-venue format makes the occasion consequential, and '
          'the rule still does not choose one.',
          'M2V2-07 = UNDECIDED with M2V2-02 = DINE_IN',
          'M2V2-07 = UNDECIDED with M2V2-02 = DELIVERY',
          'M2V2-07 not provided at all is a deliberate skip of an optional '
          'item and is not a gap.',
          'M2V2-07 source rule: Do not force an in-person visit occasion for a '
          'delivery-only concept.'),
    _rule('M2V2-A2-IG-07', 'INFORMATION_GAP', ('M2V2-08',),
          'M2V2-08 contains UNKNOWN.',
          'ENTREPRENEUR_CLARIFICATION', None,
          'The entrepreneur cannot state which information they used to form '
          'their customer expectations.',
          'Not knowing the sources is not the same as having no sources.',
          'M2V2-08 = [UNKNOWN]', 'M2V2-08 = [NONE]',
          'UNKNOWN combined with NONE is refused at answer time.',
          'M2V2-08 rule: NONE and UNKNOWN are exclusive.'),
    _rule('M2V2-A2-IG-08', 'INFORMATION_GAP', ('M2V2-11',),
          'M2V2-11 is UNDECIDED.',
          'ENTREPRENEUR_CLARIFICATION', None,
          'The entrepreneur has not decided what to do about the selected '
          'research priority.',
          'The rule cannot decide whether to validate or explore.',
          'M2V2-11 = UNDECIDED', 'M2V2-11 = VALIDATE_CHOICE',
          'M2V2-11 absent means no active research priority; the item is '
          'conditional and its absence is not a gap.',
          'M2V2-11 rule: Show only when an active research priority exists.'),
    _rule('M2V2-A2-IG-09', 'INFORMATION_GAP', ('M2V2-11',),
          'M2V2-11 is UNSURE.',
          'ENTREPRENEUR_CLARIFICATION', None,
          'The entrepreneur is unsure how to proceed with the research '
          'priority.',
          'Being unsure is a declared position; it is not a defect.',
          'M2V2-11 = UNSURE', 'M2V2-11 = EXPLORE',
          'UNSURE on M2V2-19 is a different rule (M2V2-A2-IG-11).',
          'M2V2-11 option UNSURE.'),
    _rule('M2V2-A2-IG-10', 'INFORMATION_GAP', ('M2V2-15',),
          'M2V2-15 contains NOT_DECIDED.',
          'ENTREPRENEUR_CLARIFICATION', 'SERVICE_PREFERENCE',
          'The service formats the café will actually offer are not decided.',
          'Which formats to operate is a business decision.',
          'M2V2-15 = [NOT_DECIDED]', 'M2V2-15 = [DINE_IN, TAKEAWAY]',
          'NOT_DECIDED combined with other formats is refused at answer time.',
          'M2V2-15 rule: NOT_DECIDED cannot be combined with other selections.'),
    _rule('M2V2-A2-IG-11', 'INFORMATION_GAP', ('M2V2-19',),
          'M2V2-19.stage is UNSURE.',
          'ENTREPRENEUR_CLARIFICATION', None,
          'The business stage is declared as unsure.',
          'Stage is self-reported; the rule cannot establish it from evidence.',
          'M2V2-19.stage = UNSURE', 'M2V2-19.stage = PLANNING',
          'UNSURE must not be read as a missing answer.',
          'M2V2-19 rule: UNSURE is a valid structured response.'),
    _rule('M2V2-A2-IG-12', 'INFORMATION_GAP', ('M2V2-14',),
          'M2V2-14.decision is PRICE_NOT_DECIDED.',
          'ENTREPRENEUR_CLARIFICATION', 'PRICE_ACCEPTABILITY',
          'There is no exact priced offer to test.',
          'A price is a business decision. The rule does not propose an amount '
          'and does not treat the absence of a price as a defect.',
          'M2V2-14.decision = PRICE_NOT_DECIDED',
          'M2V2-14.decision = PRICED',
          'PRICED with a missing amount is refused at answer time by the '
          'composite contract, not by this rule.',
          'M2V2-14 rule: PRICE_NOT_DECIDED is a valid answer and must not be '
          'fabricated into an amount.'),

    # -- POTENTIAL_INCONSISTENCY: two declarations that cannot both hold -----
    _rule('M2V2-A2-PI-01', 'POTENTIAL_INCONSISTENCY', ('M2V2-02', 'M2V2-15'),
          'M2V2-15 is decided and does not include the format named in M2V2-02.',
          'ENTREPRENEUR_CLARIFICATION', 'SERVICE_PREFERENCE',
          'The intended concept format is not among the formats the café will '
          'offer.',
          'The two items ask different questions by design; the finding states '
          'only that the declared answers do not include each other.',
          'M2V2-02 = DINE_IN, M2V2-15 = [TAKEAWAY]',
          'M2V2-02 = DINE_IN, M2V2-15 = [DINE_IN, TAKEAWAY]',
          'M2V2-02 = HYBRID with M2V2-15 = [DINE_IN, TAKEAWAY] is consistent.',
          'M2V2-15 source rule: this asks which formats will be offered, not '
          'the single intended concept format asked in M2V2-02.'),
    _rule('M2V2-A2-PI-02', 'POTENTIAL_INCONSISTENCY', ('M2V2-07', 'M2V2-02', 'M2V2-15'),
          'M2V2-07 names an in-venue occasion while the concept is served '
          'delivery-only.',
          'ENTREPRENEUR_CLARIFICATION', 'SERVICE_PREFERENCE',
          'The declared customer occasion requires a customer to be present, '
          'but the concept is delivery-only.',
          'The instrument tells the interviewer not to force an occasion for a '
          'delivery-only concept; a declared one is a tension to clarify.',
          'M2V2-07 = STUDY_WORK, M2V2-02 = DELIVERY',
          'M2V2-07 = QUICK_PURCHASE, M2V2-02 = DELIVERY',
          'M2V2-15 undecided with M2V2-02 = DELIVERY still fires on M2V2-02.',
          'M2V2-07 source rule: Do not force an in-person visit occasion for a '
          'delivery-only concept.'),
    _rule('M2V2-A2-PI-03', 'POTENTIAL_INCONSISTENCY', ('M2V2-16', 'M2V2-02', 'M2V2-15'),
          'M2V2-16 selects an in-venue feature while the concept offers no '
          'in-venue format.',
          'ENTREPRENEUR_CLARIFICATION', 'EXPERIENCE_PREFERENCE',
          'Experience features that require a customer on the premises are '
          'declared for a concept with no on-premises service.',
          'The feature bank is not yet approved, so a code may mean something '
          'other than its name suggests.',
          'M2V2-16 = [QUIET_WORK_SPACE], M2V2-02 = DELIVERY, M2V2-15 = [DELIVERY]',
          'M2V2-16 = [RETAIL_BEANS], M2V2-02 = DELIVERY',
          'M2V2-15 = NOT_DECIDED is treated as unknown rather than absent.',
          'M2V2-16 rule: feature selections are governed; the bank is not '
          'yet approved.'),
    _rule('M2V2-A2-PI-04', 'POTENTIAL_INCONSISTENCY', ('M2V2-05', 'M2V2-04'),
          'M2V2-05 names a primary group that is not in the M2V2-04 selection.',
          'ENTREPRENEUR_CLARIFICATION', 'SEGMENT_INTEREST',
          'The primary customer group is not one of the groups the '
          'entrepreneur said they intend to serve.',
          'The rule compares two declarations; it does not judge which group '
          'is the better target.',
          'M2V2-04 = [STUDENTS], M2V2-05 = OFFICE_WORKERS',
          'M2V2-04 = [STUDENTS, OFFICE_WORKERS], M2V2-05 = OFFICE_WORKERS',
          'M2V2-05 = UNDECIDED is handled by M2V2-A2-AM-01, not here.',
          'M2V2-05 rule: derive_single from M2V2-04, excluding UNDECIDED.'),
    _rule('M2V2-A2-PI-05', 'POTENTIAL_INCONSISTENCY', ('M2V2-13', 'M2V2-03'),
          'M2V2-13.categories names a category that M2V2-03 does not select.',
          'ENTREPRENEUR_CLARIFICATION', 'PRODUCT_PREFERENCE',
          'Products are declared under a category the entrepreneur did not '
          'select.',
          'The composite contract constrains categories at answer time; this '
          'rule exists for a later edit of M2V2-03.',
          'M2V2-03 = [COFFEE], M2V2-13.categories = [COFFEE, DESSERTS]',
          'M2V2-03 = [COFFEE, DESSERTS], M2V2-13.categories = [COFFEE]',
          'M2V2-03 = [UNDECIDED] fires IG-03 and suppresses this rule.',
          'M2V2-13 rule: product categories are governed by M2V2-03.'),
    _rule('M2V2-A2-PI-06', 'POTENTIAL_INCONSISTENCY', ('M2V2-17', 'M2V2-04'),
          'M2V2-17.segments names a group that is not in the M2V2-04 selection.',
          'ENTREPRENEUR_CLARIFICATION', 'SEGMENT_INTEREST',
          'A segment is defined for a group the entrepreneur did not select.',
          'The rule compares two declarations about the same population.',
          'M2V2-04 = [STUDENTS], M2V2-17.segments = [{group: RESIDENTS}]',
          'M2V2-04 = [STUDENTS, RESIDENTS], M2V2-17.segments = [{group: STUDENTS}]',
          'M2V2-04 = [UNDECIDED] fires IG-04 and suppresses this rule.',
          'M2V2-17 rule: segments are limited to the groups selected in M2V2-04.'),

    # -- AMBIGUITY: a declared value that cannot be interpreted --------------
    _rule('M2V2-A2-AM-01', 'AMBIGUITY', ('M2V2-04', 'M2V2-05'),
          'M2V2-04 selects two or more servable groups and M2V2-05 is '
          'UNDECIDED or absent.',
          'ENTREPRENEUR_CLARIFICATION', 'SEGMENT_INTEREST',
          'Several customer groups are intended but none is named primary, so '
          'the concept has no single target group to design against.',
          'The rule cannot rank the groups; which one is primary is the '
          'entrepreneur\'s decision.',
          'M2V2-04 = [STUDENTS, VISITORS], M2V2-05 = UNDECIDED',
          'M2V2-04 = [STUDENTS], M2V2-05 absent',
          'M2V2-04 = [STUDENTS, OTHER_UNLISTED] with M2V2-05 absent: two '
          'groups, one unlisted, still ambiguous.',
          'M2V2-05 is conditional on M2V2-04 having a selection.'),
    _rule('M2V2-A2-AM-02', 'AMBIGUITY', ('M2V2-06',),
          'M2V2-06 is OTHER_UNLISTED.',
          'ENTREPRENEUR_CLARIFICATION', 'CONCEPT_INTEREST',
          'The concept emphasis is an unlisted free-text value, which no '
          'deterministic rule can interpret.',
          'The rule cannot read the free text; it reports that the emphasis is '
          'not machine-interpretable and abstains from judging it.',
          'M2V2-06 = OTHER_UNLISTED', 'M2V2-06 = AMBIENCE',
          'M2V2-06 = UNDECIDED is a gap (IG-05), not ambiguity.',
          'M2V2-06 option OTHER_UNLISTED.'),
    _rule('M2V2-A2-AM-03', 'AMBIGUITY', ('M2V2-03',),
          'M2V2-03 contains OTHER_UNLISTED alongside at least one listed '
          'category.',
          'ENTREPRENEUR_CLARIFICATION', 'PRODUCT_PREFERENCE',
          'Part of the product range is an unlisted category that cannot be '
          'interpreted.',
          'The rule cannot enumerate the unlisted category, so any product or '
          'price statement tied to it stays unclassified.',
          'M2V2-03 = [COFFEE, OTHER_UNLISTED]', 'M2V2-03 = [COFFEE, DESSERTS]',
          'M2V2-03 = [OTHER_UNLISTED] alone still leaves the range '
          'uninterpretable and fires as well.',
          'M2V2-03 option OTHER_UNLISTED.'),
    _rule('M2V2-A2-AM-04', 'AMBIGUITY', ('M2V2-04',),
          'M2V2-04 contains OTHER_UNLISTED.',
          'ENTREPRENEUR_CLARIFICATION', 'SEGMENT_INTEREST',
          'One intended customer group is an unlisted free-text group that '
          'cannot be identified.',
          'A group the system cannot name cannot be measured as a segment.',
          'M2V2-04 = [OFFICE_WORKERS, OTHER_UNLISTED]',
          'M2V2-04 = [OFFICE_WORKERS, VISITORS]',
          'M2V2-04 = [UNDECIDED] is a gap (IG-04), not ambiguity.',
          'M2V2-04 option OTHER_UNLISTED.'),
    _rule('M2V2-A2-AM-05', 'AMBIGUITY', ('M2V2-16',),
          'M2V2-16 selects OTHER without other_feature_text.',
          'ENTREPRENEUR_CLARIFICATION', 'EXPERIENCE_PREFERENCE',
          'An additional experience feature is declared but not described, so '
          'the feature set is not fully known.',
          'The rule cannot infer the feature from the surrounding selections.',
          'M2V2-16 = [OTHER], other_feature_text empty',
          'M2V2-16 = [OTHER], other_feature_text = "board games"',
          'The composite contract makes other_feature_text conditionally '
          'required, so this is unreachable through the API and remains as a '
          'boundary case for imported data.',
          'M2V2-16 rule: other-feature text is required only when OTHER is '
          'selected.'),
    _rule('M2V2-A2-AM-06', 'AMBIGUITY', ('M2V2-07',),
          'M2V2-07 is OTHER_UNLISTED.',
          'ENTREPRENEUR_CLARIFICATION', 'SERVICE_PREFERENCE',
          'The intended customer occasion is an unlisted value that cannot be '
          'interpreted.',
          'The rule cannot read the free text and does not guess the occasion.',
          'M2V2-07 = OTHER_UNLISTED', 'M2V2-07 = SOCIAL',
          'M2V2-07 absent is a deliberate skip of an optional item.',
          'M2V2-07 option OTHER_UNLISTED.'),
    _rule('M2V2-A2-AM-07', 'AMBIGUITY', ('M2V2-17', 'M2V2-04'),
          'M2V2-04 selects OTHER_UNLISTED and M2V2-17 defines no segment for it.',
          'ENTREPRENEUR_CLARIFICATION', 'SEGMENT_INTEREST',
          'The unlisted customer group has no definition, so the group the '
          'concept is partly aimed at is undefined.',
          'Segment descriptions are optional in the instrument; this finding '
          'is raised only for the unlisted group, where the name alone carries '
          'no meaning.',
          'M2V2-04 = [OTHER_UNLISTED], M2V2-17.segments = []',
          'M2V2-04 = [STUDENTS], M2V2-17.segments = [{group: STUDENTS}]',
          'M2V2-04 = [STUDENTS, OTHER_UNLISTED] with a STUDENTS segment only '
          'still fires, for the unlisted member.',
          'M2V2-17 rule: descriptions are optional. Undecided is a valid '
          'explicit answer.'),

    # -- UNVERIFIED_HYPOTHESIS: a declared belief without applicable evidence -
    _rule('M2V2-A2-UH-01', 'UNVERIFIED_HYPOTHESIS', ('M2V2-18', 'M2V2-08'),
          'M2V2-18.hypothesis_status is HYPOTHESIS_IDENTIFIED and M2V2-08 '
          'reports no measured customer evidence.',
          'CUSTOMER_RESEARCH', 'CONCEPT_INTEREST',
          'A customer need, job or problem is asserted as a hypothesis, and '
          'the declared information sources contain no customer interviews or '
          'survey.',
          'The finding says the hypothesis is not yet established. It does not '
          'say the hypothesis is wrong, and it does not claim the need is '
          'absent.',
          'M2V2-18 = HYPOTHESIS_IDENTIFIED, M2V2-08 = [INFORMAL_FEEDBACK]',
          'M2V2-18 = HYPOTHESIS_IDENTIFIED, M2V2-08 = [CUSTOMER_SURVEY]',
          'M2V2-18 = NOT_ESTABLISHED or NO_SPECIFIC_PROBLEM declares the '
          'absence itself and is a valid outcome, not a finding.',
          'M2V2-18 rule: an unanswered or not-established hypothesis is a '
          'valid outcome and is never treated as a defect.'),
    _rule('M2V2-A2-UH-02', 'UNVERIFIED_HYPOTHESIS', ('M2V2-14', 'M2V2-08'),
          'M2V2-14.decision is PRICED and M2V2-08 reports no measured '
          'customer evidence.',
          'CUSTOMER_RESEARCH', 'PRICE_ACCEPTABILITY',
          'An exact priced offer has been decided, but nothing in the declared '
          'information sources establishes that customers would accept that '
          'price.',
          'A decided price is a business decision, not evidence of customer '
          'price acceptance. The finding is about the missing acceptance '
          'evidence, never about whether the price is right.',
          'M2V2-14.decision = PRICED, M2V2-08 = [PERSONAL_OBSERVATION]',
          'M2V2-14.decision = PRICED, M2V2-08 = [CUSTOMER_INTERVIEWS]',
          'M2V2-14.decision = PRICE_NOT_DECIDED fires IG-12 instead: there is '
          'no price to accept or reject.',
          'M2V2-14 rule: an exact price is never required to confirm M2.'),
    _rule('M2V2-A2-UH-03', 'UNVERIFIED_HYPOTHESIS', ('M2V2-17', 'M2V2-08'),
          'M2V2-17 defines at least one segment and M2V2-08 reports no '
          'measured customer evidence.',
          'CUSTOMER_RESEARCH', 'SEGMENT_INTEREST',
          'Customer segments are defined in the entrepreneur\'s own words '
          'without measured customer evidence behind the definitions.',
          'A segment definition is a working description, not a finding about '
          'the segment. The rule only reports that it is unverified.',
          'M2V2-17.segments = [{group: STUDENTS, description: "..."}], '
          'M2V2-08 = [NONE]',
          'M2V2-17.segments defined, M2V2-08 = [CUSTOMER_INTERVIEWS]',
          'Segments with empty descriptions are AMBIGUITY (AM-07) for an '
          'unlisted group, not an unverified hypothesis.',
          'M2V2-17 rule: this asks for the entrepreneur\'s own definition of '
          'each segment.'),

    # -- INSUFFICIENT_EVIDENCE: the evidence basis for the declaration ------
    _rule('M2V2-A2-IE-01', 'INSUFFICIENT_EVIDENCE', ('M2V2-08',),
          'M2V2-08 is exactly [NONE].',
          'CUSTOMER_RESEARCH', 'CONCEPT_INTEREST',
          'The entrepreneur states that no information source has been used to '
          'form their expectations about customers.',
          'A stated absence of sources is not a judgement that the business '
          'idea is wrong. It bounds what the declarations can support.',
          'M2V2-08 = [NONE]', 'M2V2-08 = [INFORMAL_FEEDBACK]',
          'M2V2-08 = [UNKNOWN] is a gap about the inventory (IG-07), not a '
          'stated absence.',
          'M2V2-08 rule: NONE and UNKNOWN are exclusive. Reported sources are '
          'entrepreneur declarations, not independently verified evidence.'),
    _rule('M2V2-A2-IE-02', 'INSUFFICIENT_EVIDENCE', ('M2V2-08',),
          'M2V2-08 is non-empty, contains only personal observation or '
          'informal feedback, and the entrepreneur makes a customer-facing '
          'claim (a priced offer, an identified hypothesis, or defined '
          'segments).',
          'CUSTOMER_RESEARCH', 'CONCEPT_INTEREST',
          'Customer expectations rest only on the entrepreneur\'s own '
          'observation or informal feedback, which is not measured customer '
          'evidence.',
          'Personal observation and informal feedback are legitimate inputs; '
          'the finding distinguishes them from measured evidence rather than '
          'dismissing them.',
          'M2V2-08 = [PERSONAL_OBSERVATION], M2V2-14.decision = PRICED',
          'M2V2-08 = [PERSONAL_OBSERVATION] with no priced offer, no '
          'hypothesis and no segments: nothing customer-facing is claimed',
          'M2V2-08 = [PERSONAL_OBSERVATION, CUSTOMER_SURVEY] contains measured '
          'evidence and does not fire.',
          'M2V2-08 option list; the instrument states these are entrepreneur '
          'declarations, not independently verified evidence.'),
    _rule('M2V2-A2-IE-03', 'INSUFFICIENT_EVIDENCE', ('M2V2-08',),
          'M2V2-08 is exactly [PUBLISHED_RESEARCH].',
          'EXTERNAL_EVIDENCE_REQUIRED', None,
          'Only published research is cited, which describes other markets and '
          'populations rather than the intended catchment.',
          'The rule does not dispute the published research; it states that it '
          'is not evidence about this concept\'s own customers.',
          'M2V2-08 = [PUBLISHED_RESEARCH]', 'M2V2-08 = [CUSTOMER_SURVEY]',
          'M2V2-08 = [PUBLISHED_RESEARCH, INFORMAL_FEEDBACK] fires IE-02 '
          'instead, because the observational set is present.',
          'M2V2-08 option PUBLISHED_RESEARCH.'),
)

RULE_BY_ID = {r['rule_id']: r for r in RULE_CATALOGUE}

#: Items read by at least one rule. Recorded so a reviewer can see the
#: exclusions are decisions: M2V2-09/10 are research intentions, M2V2-12 is a
#: review state, and M2V2-01's GEO catalogue is not yet connected.
EXCLUDED_ITEMS = {
    'M2V2-09': 'A selected research topic is an intention to investigate, not '
               'an uncertainty. It shapes dispositions; it is never a finding.',
    'M2V2-10': 'Ordering of the selected topics; carries no uncertainty.',
    'M2V2-12': 'review_status NOT_READY is a review workflow state, not '
               'business uncertainty (carried forward from RULES_V1).',
    'M2V2-13': 'Product names are read by PI-05 only for their category field; '
               'free-text product names are never interpreted.',
    'M2V2-19': 'Only the stage field is read; decision_explanation is free text '
               'and is never interpreted.',
}


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

class _Decl:
    """Read-only view over one confirmed revision's declarations."""

    def __init__(self, declarations):
        self.by_key = {d['item_key']: d for d in declarations}

    def answered(self, key):
        d = self.by_key.get(key)
        return bool(d) and d.get('answer_state') == 'ANSWERED'

    def ref(self, key, quote):
        d = self.by_key[key]
        return {'item_key': key,
                'answer_revision_id': str(d['answer_revision_id']),
                'item_version_id': str(d['item_version_id']),
                'quote': quote}

    def scalar(self, key):
        if not self.answered(key):
            return None
        v = self.by_key[key].get('value')
        return v if isinstance(v, str) else None

    def multi(self, key):
        if not self.answered(key):
            return None
        v = self.by_key[key].get('value')
        if isinstance(v, list):
            return [x for x in v if isinstance(x, str)]
        return [v] if isinstance(v, str) else None

    def comp(self, key):
        if not self.answered(key):
            return None
        v = self.by_key[key].get('value')
        return v if isinstance(v, dict) else None


def _servable_groups(groups):
    return [g for g in groups if g not in ('UNDECIDED', 'OTHER_UNLISTED')]


def _in_venue(d):
    """True when the concept serves customers on the premises."""
    if d.scalar('M2V2-02') in IN_VENUE_FORMATS:
        return True
    offered = d.multi('M2V2-15')
    if offered and 'NOT_DECIDED' not in offered:
        return any(f in IN_VENUE_FORMATS for f in offered)
    return False


def _delivery_only(d):
    if d.scalar('M2V2-02') == 'DELIVERY':
        return True
    offered = d.multi('M2V2-15')
    if offered and 'NOT_DECIDED' not in offered:
        return offered == ['DELIVERY']
    return False


def _measured(d):
    return any(s in MEASURED_SOURCES for s in (d.multi('M2V2-08') or []))


def _observational_only(d):
    src = d.multi('M2V2-08') or []
    return bool(src) and all(s in OBSERVATIONAL_SOURCES for s in src)


def _customer_facing_claim(d):
    comp14 = d.comp('M2V2-14') or {}
    comp18 = d.comp('M2V2-18') or {}
    segs = (d.comp('M2V2-17') or {}).get('segments') or []
    return (comp14.get('decision') == 'PRICED'
            or comp18.get('hypothesis_status') == 'HYPOTHESIS_IDENTIFIED'
            or bool(segs))


def _next_action(disposition):
    return {
        'ENTREPRENEUR_CLARIFICATION':
            'Ask the entrepreneur to resolve this declaration; do not alter the '
            'answer and do not create a research objective automatically.',
        'CUSTOMER_RESEARCH':
            'Eligible for customer research through the existing finding-intake '
            'contract; an objective is still proposed and validated separately.',
        'EXTERNAL_EVIDENCE_REQUIRED':
            'Requires material from outside a questionnaire; no objective is '
            'created automatically.',
        'EXISTING_RESEARCH_COVERAGE':
            'Already addressed by a permanent objective; no new objective.',
        'NO_FURTHER_ACTION':
            'Recorded for completeness; nothing is required.',
    }.get(disposition, 'No action defined for this disposition.')


def evaluate_findings(declarations, *, limit: int = 20):
    """Run the catalogue against one confirmed revision.

    Returns ``(findings, omitted)``. ``omitted`` is the number of findings the
    contract's 20-issue ceiling forced out; it is returned rather than silently
    dropped, and the caller records it on the result checkpoint. Ordering is by
    category severity then rule id, so a truncated set is stable and
    reproducible rather than dependent on insertion order.
    """
    d = _Decl(declarations)
    out: list[dict] = []

    def add(rule_id, refs, observed, limitation, relevance, attribute, nature):
        rule = RULE_BY_ID[rule_id]
        out.append({
            'rule_id': rule_id,
            'kind': rule['kind'],
            'source_refs': refs,
            'observed_condition': observed,
            'counterargument': limitation,
            'justification': (f"{rule['explanation']} Rule {rule_id} "
                              f"({RULE_VERSION}) fires because {rule['condition']}"),
            'next_action': _next_action(rule['disposition']),
            'business_attribute': attribute,
            'nature_of_uncertainty': nature,
            'evidence_limitations': limitation,
            'decision_relevance': relevance,
            'disposition': rule['disposition'],
            '_construct': rule['construct'],
        })

    # ---- INFORMATION_GAP -------------------------------------------------
    if d.scalar('M2V2-01') == 'UNDECIDED':
        add('M2V2-A2-IG-01', [d.ref('M2V2-01', 'UNDECIDED')],
            'M2V2-01 (intended study area) is declared UNDECIDED.',
            'The rule cannot choose an area and cannot rank areas.',
            'Every location, competition and demand measure depends on the '
            'study area, so none can be attributed to this concept yet.',
            'Intended study area', 'The geographic scope of the concept is unknown.')
    if d.scalar('M2V2-02') == 'UNDECIDED':
        add('M2V2-A2-IG-02', [d.ref('M2V2-02', 'UNDECIDED')],
            'M2V2-02 (intended service format) is declared UNDECIDED.',
            'The rule cannot infer a format from the other declarations.',
            'Service format determines which occasions, features and price '
            'points are relevant.',
            'Intended service format', 'How customers will be served is unknown.')
    cats = d.multi('M2V2-03') or []
    if 'UNDECIDED' in cats:
        add('M2V2-A2-IG-03', [d.ref('M2V2-03', 'UNDECIDED')],
            'M2V2-03 (planned product categories) is declared UNDECIDED.',
            'The rule cannot propose a category set.',
            'Without a category set there is no product population to test '
            'preference against.',
            'Planned product categories', 'The product range is unknown.')
    groups = d.multi('M2V2-04') or []
    if 'UNDECIDED' in groups:
        add('M2V2-A2-IG-04', [d.ref('M2V2-04', 'UNDECIDED')],
            'M2V2-04 (intended customer groups) is declared UNDECIDED.',
            'The rule cannot choose a target group.',
            'Segment-level research cannot be scoped without a target group.',
            'Intended customer groups', 'The population served is unknown.')
    if d.scalar('M2V2-06') == 'UNDECIDED':
        add('M2V2-A2-IG-05', [d.ref('M2V2-06', 'UNDECIDED')],
            'M2V2-06 (concept emphasis) is declared UNDECIDED.',
            'Emphasis is a positioning decision the rule cannot supply.',
            'Concept interest cannot be interpreted against an unstated emphasis.',
            'Intended concept emphasis', 'The positioning is unknown.')
    if d.scalar('M2V2-07') == 'UNDECIDED' and _in_venue(d):
        add('M2V2-A2-IG-06', [d.ref('M2V2-07', 'UNDECIDED')],
            'M2V2-07 (customer occasion) is UNDECIDED for an in-venue concept.',
            'Occasion is optional in the instrument; the rule does not choose one.',
            'An in-venue concept is designed around an occasion, so the '
            'experience findings cannot be framed without it.',
            'Intended customer occasion', 'The occasion served is unknown.')
    src = d.multi('M2V2-08') or []
    if 'UNKNOWN' in src:
        add('M2V2-A2-IG-07', [d.ref('M2V2-08', 'UNKNOWN')],
            'M2V2-08 (information already available) is declared UNKNOWN.',
            'Not knowing the sources is not the same as having none.',
            'The evidence basis for the customer expectations cannot be '
            'characterised at all.',
            'Customer information available', 'The evidence inventory is unknown.')
    if d.scalar('M2V2-11') == 'UNDECIDED':
        add('M2V2-A2-IG-08', [d.ref('M2V2-11', 'UNDECIDED')],
            'M2V2-11 (research decision status) is declared UNDECIDED.',
            'The rule cannot decide whether to validate or explore.',
            'The next research step is undefined.',
            'Research decision status', 'Whether to validate or explore is unknown.')
    if d.scalar('M2V2-11') == 'UNSURE':
        add('M2V2-A2-IG-09', [d.ref('M2V2-11', 'UNSURE')],
            'M2V2-11 (research decision status) is declared UNSURE.',
            'Being unsure is a declared position, not a defect.',
            'The next research step is unsettled.',
            'Research decision status', 'Confidence in the research route is absent.')
    offered = d.multi('M2V2-15') or []
    if 'NOT_DECIDED' in offered:
        add('M2V2-A2-IG-10', [d.ref('M2V2-15', 'NOT_DECIDED')],
            'M2V2-15 (offered service formats) is declared NOT_DECIDED.',
            'Which formats to operate is a business decision.',
            'The operational service model cannot be reconciled with the '
            'intended concept until the offered formats are known.',
            'Offered service formats', 'The operational format set is unknown.')
    if (d.comp('M2V2-19') or {}).get('stage') == 'UNSURE':
        add('M2V2-A2-IG-11', [d.ref('M2V2-19', 'UNSURE')],
            'M2V2-19.stage is declared UNSURE.',
            'Stage is self-reported; the rule cannot establish it from evidence.',
            'Stage determines which research is timely.',
            'Business stage', 'The business stage is unknown.')
    price = (d.comp('M2V2-14') or {}).get('decision')
    if price == 'PRICE_NOT_DECIDED':
        add('M2V2-A2-IG-12', [d.ref('M2V2-14', 'PRICE_NOT_DECIDED')],
            'M2V2-14.decision is PRICE_NOT_DECIDED: no exact priced offer exists.',
            'A price is a business decision; the rule proposes no amount.',
            'Price acceptability cannot be measured without an exact offer to '
            'test, so O3 is not measurable from this revision.',
            'Exact priced offer', 'No price has been decided.')

    # ---- POTENTIAL_INCONSISTENCY -----------------------------------------
    intended = d.scalar('M2V2-02')
    if offered and 'NOT_DECIDED' not in offered and intended and intended != 'UNDECIDED':
        wanted = ['DINE_IN', 'TAKEAWAY', 'DELIVERY'] if intended == 'HYBRID' else [intended]
        missing = [w for w in wanted if w not in offered]
        if missing:
            add('M2V2-A2-PI-01',
                [d.ref('M2V2-02', intended), d.ref('M2V2-15', offered[0])],
                f'The intended format {intended} is not among the offered '
                f'formats ({", ".join(offered)}).',
                'The two items ask different questions; the finding states only '
                'that the answers do not include each other.',
                'A concept cannot be designed for a service mode it will not '
                'operate, so service-preference research would target the wrong '
                'mode.',
                'Service format', 'Intended and offered service formats disagree.')
    occasion = d.scalar('M2V2-07')
    if occasion in IN_VENUE_OCCASIONS and _delivery_only(d):
        refs = [d.ref('M2V2-07', occasion)]
        if intended:
            refs.append(d.ref('M2V2-02', intended))
        else:
            # Delivery-only was established from M2V2-15 alone, because M2V2-02
            # is unanswered. That declaration is the second statement, and citing
            # it is not optional: an inconsistency needs two declarations to be
            # inconsistent with each other, and the shared contract refuses a
            # single-source one (BDJ_CONFLICT_REQUIRES_TWO_SOURCES).
            refs.append(d.ref('M2V2-15', 'DELIVERY'))
        add('M2V2-A2-PI-02', refs,
            f'The occasion {occasion} requires the customer on site, but the '
            f'concept is delivery-only.',
            'The instrument warns against forcing an in-person occasion for a '
            'delivery-only concept; a declared one is a tension to clarify.',
            'Occasion research and service research would describe different '
            'customers.',
            'Customer occasion', 'Occasion and delivery model conflict.')
    feats = (d.comp('M2V2-16') or {}).get('features') or []
    venue_feats = [f for f in feats if f in IN_VENUE_FEATURES]
    if venue_feats and _delivery_only(d) and offered and 'NOT_DECIDED' not in offered:
        # The delivery-only declaration is cited next to the feature, not merely
        # described in the explanation. Citing M2V2-16 alone made this finding a
        # single-declaration assertion, which the shared contract refuses
        # (BDJ_CONFLICT_REQUIRES_TWO_SOURCES): one declaration disagreeing with
        # itself would be an ambiguity, not a cross-source inconsistency.
        if d.scalar('M2V2-02') == 'DELIVERY':
            format_ref = d.ref('M2V2-02', 'DELIVERY')
        else:
            format_ref = d.ref('M2V2-15', 'DELIVERY')
        add('M2V2-A2-PI-03', [d.ref('M2V2-16', venue_feats[0]), format_ref],
            f'In-venue features are selected ({", ".join(venue_feats)}) for a '
            f'concept with no in-venue service.',
            'The feature bank is not approved, so a code may mean more than its '
            'name suggests.',
            'Experience-feature research would test features the concept cannot '
            'deliver.',
            'Experience features', 'Declared features presuppose a venue.')
    primary = d.scalar('M2V2-05')
    servable = _servable_groups(groups)
    if primary and primary != 'UNDECIDED' and servable and primary not in servable:
        add('M2V2-A2-PI-04',
            [d.ref('M2V2-05', primary), d.ref('M2V2-04', servable[0])],
            f'The primary group {primary} is not in the selected groups '
            f'({", ".join(servable)}).',
            'The rule compares two declarations and does not judge which group '
            'is the better target.',
            'Segment research would target a group the concept does not serve.',
            'Primary customer group', 'Primary group contradicts the group set.')
    p13_cats = [c for c in ((d.comp('M2V2-13') or {}).get('categories') or [])
                if isinstance(c, str)]
    if 'UNDECIDED' not in cats and p13_cats and cats:
        extra = [c for c in p13_cats if c not in cats]
        if extra:
            add('M2V2-A2-PI-05',
                [d.ref('M2V2-13', extra[0]), d.ref('M2V2-03', cats[0])],
                f'M2V2-13 declares the categories {", ".join(extra)}, which are '
                f'not among the categories selected at M2V2-03 '
                f'({", ".join(cats)}).',
                'The composite contract constrains categories at answer time; '
                'this catches a later M2V2-03 edit.',
                'Product-preference research would test a product outside the '
                'declared range.',
                'Planned product categories', 'Product categories disagree.')
    segs = (d.comp('M2V2-17') or {}).get('segments') or []
    seg_groups = [s.get('group') for s in segs if isinstance(s, dict) and s.get('group')]
    if seg_groups and servable:
        # Only a segment that names one of the instrument's own group codes can
        # contradict the target list. Free text that does not resolve to a code
        # is not interpreted: the rule abstains and leaves it to entrepreneur
        # clarification rather than reporting a spelling difference as a
        # contradiction.
        stray = [g for g in seg_groups
                 if g in TARGET_GROUP_CODES and g not in servable]
        if stray:
            add('M2V2-A2-PI-06',
                [d.ref('M2V2-17', stray[0]), d.ref('M2V2-04', servable[0])],
                f'A segment is defined for {", ".join(stray)}, which is not a '
                f'selected group.',
                'The rule compares two declarations about the same population.',
                'Segment research would define a population the concept does not '
                'target.',
                'Customer segment definitions', 'Segment population disagrees.')

    # ---- AMBIGUITY --------------------------------------------------------
    if len(servable) >= 2 and (primary is None or primary == 'UNDECIDED'):
        add('M2V2-A2-AM-01', [d.ref('M2V2-04', servable[0])],
            f'{len(servable)} groups are intended but no primary group is named.',
            'The rule cannot rank the groups.',
            'Concept and feature research need a target group to interpret '
            'responses against.',
            'Primary customer group', 'The primary target group is ambiguous.')
    if d.scalar('M2V2-06') == 'OTHER_UNLISTED':
        add('M2V2-A2-AM-02', [d.ref('M2V2-06', 'OTHER_UNLISTED')],
            'The concept emphasis is an unlisted free-text value.',
            'The rule cannot read the free text and abstains from judging it.',
            'Concept-interest research cannot be framed against an '
            'uninterpretable emphasis.',
            'Intended concept emphasis', 'The emphasis cannot be interpreted.')
    if 'OTHER_UNLISTED' in cats and len(cats) > 1:
        add('M2V2-A2-AM-03', [d.ref('M2V2-03', 'OTHER_UNLISTED')],
            'The product range includes an unlisted category alongside listed ones.',
            'The rule cannot enumerate the unlisted category.',
            'Products and prices tied to that category stay unclassified.',
            'Planned product categories', 'Part of the range is uninterpretable.')
    if 'OTHER_UNLISTED' in groups:
        add('M2V2-A2-AM-04', [d.ref('M2V2-04', 'OTHER_UNLISTED')],
            'An intended customer group is an unlisted free-text group.',
            'A group the system cannot name cannot be measured as a segment.',
            'Segment-interest research cannot report on an unnameable group.',
            'Intended customer groups', 'A target group is unidentifiable.')
    p16 = d.comp('M2V2-16') or {}
    if 'OTHER' in (p16.get('features') or []) and \
            not (p16.get('other_feature_text') or '').strip():
        add('M2V2-A2-AM-05', [d.ref('M2V2-16', 'OTHER')],
            'An additional experience feature is selected without a description.',
            'The rule cannot infer the feature from the other selections.',
            'Experience research cannot test an undescribed feature.',
            'Experience features', 'One feature is undefined.')
    if d.scalar('M2V2-07') == 'OTHER_UNLISTED':
        add('M2V2-A2-AM-06', [d.ref('M2V2-07', 'OTHER_UNLISTED')],
            'The intended occasion is an unlisted free-text value.',
            'The rule cannot read the free text.',
            'Occasion-dependent experience research cannot be framed.',
            'Customer occasion', 'The occasion cannot be interpreted.')
    if 'OTHER_UNLISTED' in groups and not any(
            isinstance(s, dict) and s.get('group') == 'OTHER_UNLISTED' for s in segs):
        add('M2V2-A2-AM-07', [d.ref('M2V2-04', 'OTHER_UNLISTED')],
            'The unlisted group has no segment definition.',
            'Segment descriptions are optional; this is raised only for the '
            'group whose name alone carries no meaning.',
            'The unlisted group cannot be operationalised in segment research.',
            'Customer segment definitions', 'A target group is undefined.')

    # ---- UNVERIFIED_HYPOTHESIS -------------------------------------------
    if (d.comp('M2V2-18') or {}).get('hypothesis_status') == 'HYPOTHESIS_IDENTIFIED' \
            and not _measured(d):
        add('M2V2-A2-UH-01', [d.ref('M2V2-18', 'HYPOTHESIS_IDENTIFIED')],
            'A customer need or problem is asserted as a hypothesis, with no '
            'measured customer evidence declared.',
            'The finding says the hypothesis is not established; it does not say '
            'the hypothesis is wrong.',
            'Any objective built on this hypothesis would rest on an untested '
            'belief.',
            'Customer need hypothesis', 'The hypothesis is unverified.')
    if price == 'PRICED' and not _measured(d):
        refs = [d.ref('M2V2-14', 'PRICED')]
        if src:
            refs.append(d.ref('M2V2-08', src[0]))
        add('M2V2-A2-UH-02', refs,
            'An exact priced offer is decided, with no measured customer '
            'evidence declared.',
            'A decided price is a business decision, not evidence of customer '
            'price acceptance.',
            'Price-acceptability research would otherwise be built on the '
            'assumption that the decided price is acceptable.',
            'Exact priced offer', 'Price acceptance is assumed, not established.')
    if segs and not _measured(d):
        first = segs[0]
        quote = first.get('group') if isinstance(first, dict) else None
        if quote:
            add('M2V2-A2-UH-03', [d.ref('M2V2-17', quote)],
                'Segments are defined in the entrepreneur\'s own words with no '
                'measured customer evidence declared.',
                'A segment definition is a working description, not a finding '
                'about the segment.',
                'Segment-interest research would report on self-defined '
                'populations that no respondent has confirmed.',
                'Customer segment definitions',
                'The segment definitions are unverified.')

    # ---- INSUFFICIENT_EVIDENCE -------------------------------------------
    if src == ['NONE']:
        add('M2V2-A2-IE-01', [d.ref('M2V2-08', 'NONE')],
            'No information source has been used to form customer expectations.',
            'A stated absence of sources is not a judgement that the idea is wrong.',
            'Every customer-facing claim in this revision is unsupported by any '
            'declared information.',
            'Customer information available', 'No evidence basis is declared.')
    if _observational_only(d) and _customer_facing_claim(d):
        add('M2V2-A2-IE-02', [d.ref('M2V2-08', src[0])],
            'Customer expectations rest only on personal observation or informal '
            'feedback.',
            'These are legitimate inputs; the finding distinguishes them from '
            'measured evidence rather than dismissing them.',
            'A decision that depends on customer behaviour is being taken on '
            'unmeasured evidence.',
            'Customer information available', 'The evidence is observational only.')
    if src == ['PUBLISHED_RESEARCH']:
        add('M2V2-A2-IE-03', [d.ref('M2V2-08', 'PUBLISHED_RESEARCH')],
            'Only published research is cited as information already available.',
            'The rule does not dispute the published research; it states that it '
            'is not evidence about this concept\'s own customers.',
            'Published research describes other markets and cannot settle a '
            'question about this catchment.',
            'Customer information available',
            'The evidence is external to this market.')

    order = {k: i for i, k in enumerate(
        ('POTENTIAL_INCONSISTENCY', 'INFORMATION_GAP', 'UNVERIFIED_HYPOTHESIS',
         'INSUFFICIENT_EVIDENCE', 'AMBIGUITY'))}
    out.sort(key=lambda f: (order.get(f['kind'], 9), f['rule_id']))
    return out[:limit], max(0, len(out) - limit)


def evaluate_candidate_issues(answers):
    """Legacy interface used by ``propose_objectives`` for the rule vocabulary.

    Objective generation asks the rules module which rule identifiers exist so a
    model cannot invent one. Under Approach A the catalogue *is* the finding
    source, so this returns the fired findings in the older flat shape.
    """
    declarations = [{'item_key': k,
                     'answer_state': a.get('answer_state'),
                     'answer_revision_id': str(a.get('id')),
                     'item_version_id': a.get('item_version_id', ''),
                     'value': a.get('value_json')}
                    for k, a in answers.items()]
    findings, _ = evaluate_findings(declarations)
    return [dict(rule_id=f['rule_id'], rule_version=RULE_VERSION,
                 issue_type=f['kind'],
                 source_answer_ids=[r['answer_revision_id'] for r in f['source_refs']],
                 explanation=f['observed_condition'],
                 not_proven=f['evidence_limitations'],
                 next_action=f['next_action'])
            for f in findings]


def catalogue_for_review():
    """The catalogue as a reviewer sees it: one row per rule, no prose."""
    return [{k: r[k] for k in ('rule_id', 'rule_version', 'kind', 'reads',
                               'disposition', 'construct', 'condition')}
            for r in RULE_CATALOGUE]


