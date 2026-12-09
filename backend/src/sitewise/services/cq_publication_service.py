"""Entrepreneur publication of their own questionnaire (DD-096).

What this module is
-------------------
The secured, application-level publication operation. An authenticated
entrepreneur asks it to publish the questionnaire for an assessment they own;
it builds the ``cq-manifest/1`` document from that assessment's confirmed
declarations, verifies it, writes the bank version, the release and the
assignments, and binds the campaign that makes the release reachable by a
respondent -- in one transaction, as ``p1_cq_publisher``.

It adds no questionnaire engine. Construction, authorisation, fingerprinting
and persistence are ``services.cq_release_builder``; the authoritative
comparison is ``project1.cq_entrepreneur_adapter``; the structural gate is
``domain.cq_runtime.verify_release``. What is new here is *who* may run them and
*on whose behalf*, which is the whole of DD-096.

Why a separate principal, and what it buys
------------------------------------------
Before this module the only executable publisher was the database operator:
every policy on the four release tables was ``TO p1_ee01_runtime``, so granting
the application the ability to publish meant granting the *respondent runtime*
the ability to mint the instrument it answers. ``cq/20261125_02`` created
``p1_cq_publisher`` instead. Consequences, all enforced by the database and not
by this code:

* the publisher holds no privilege on ``cq_sessions``, ``cq_answer_revisions``,
  ``cq_effective_answers``, ``cq_submission_receipts`` or any other
  respondent-scoped relation, so a publication transaction cannot read or
  write respondent evidence even if this module is wrong;
* the publisher holds no UPDATE, DELETE or TRUNCATE anywhere, so publication
  cannot rewrite a release that already exists;
* ``cq_publisher_release_insert`` requires the manifest to name an assessment
  the bound actor owns, so publishing against somebody else's assessment is
  refused by the row policy, not by a branch in this file.

Retired from the active entrepreneur workflow (CP08-V4 CP01)
------------------------------------------------------------
``DynamicPublicationService`` no longer delegates to this class. An assessment
with no confirmed v7 pool is refused with ``CQ_CONFIRMED_POOL_REQUIRED`` instead
of being published here, because a release written on this path is classified
``SYNTHETIC_FIXTURE`` and can therefore never be fielded -- publishing produced
an instrument the entrepreneur could not distribute.

The class is retained for the synthetic scripts and for historical
compatibility. That retention is also why ``source_class`` stays
``SYNTHETIC_FIXTURE``: with the entrepreneur path removed, every remaining caller
*is* producing a synthetic fixture, so the constant now describes its actual
callers rather than mislabelling a genuine questionnaire.

What publication does not authorise
-----------------------------------
Publication is not fielding. ``source_class`` is derived here -- never supplied
by a caller -- and is ``SYNTHETIC_FIXTURE``, which keeps
``CustomerQuestionnaireService._release`` in ``ISOLATED_TEST`` and makes
``PRODUCTION`` scope unreachable (``customer_questionnaire_service.py:41``
requires ``source_class='ADOPTED'``). No runtime switch is consulted, because the
former ``cq_runtime_enabled`` flag was retired on 2026-12-10: what keeps this
class's releases in ``ISOLATED_TEST`` is their own ``source_class``, not a
deployment toggle. A release published here still cannot be fielded as
production, and a genuine ``ADOPTED`` release is fielded on its own release-bound
FIELDING event.

Campaign identity is the release, not the assessment
----------------------------------------------------
A campaign is bound to exactly one release id (``UNIQUE(release_id)`` on
``cq_campaigns``), and a release id is the digest of its manifest. So
republishing the *same* revision finds the existing release by manifest hash and
therefore the same campaign -- a duplicate publication cannot create a second
one -- while a *changed* manifest is a different release id and gets a new
campaign beside the old one. The historical binding is never rewritten: the
publisher holds no UPDATE anywhere (above), and ``_bind_campaign`` issues no
UPDATE and performs no rebind. DD-095's rule -- never rebind an instrument that
may already have respondents -- is therefore enforced structurally rather than
by a runtime check, and an assessment may hold more than one campaign.

That is why ``CQ_PUBLICATION_RELEASE_SUPERSEDED`` is **not reachable from this
path**: supersession is prevented, not refused. Any helper that assumes one
campaign per assessment is now wrong -- see ``campaign_for_assessment``.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from sitewise.domain.cq_runtime import CqRefused
from sitewise.domain.customer_questionnaire import digest
from sitewise.repositories.cq_repository import (
    PUBLICATION_ROLE, PostgresCqStore, get_publication_engine,
)
from sitewise.services import cq_release_builder as builder

CONTRACT_VERSION = 'cq-publication/1'

#: The release class this path produces. Derived, never accepted from a request:
#: ``ADOPTED`` would unlock ``PRODUCTION`` scope in
#: ``customer_questionnaire_service``. CP08-V4 retired this path from the
#: entrepreneur workflow, so every remaining caller is a synthetic script -- the
#: constant now names its actual callers.
SOURCE_CLASS = 'SYNTHETIC_FIXTURE'

#: Fixed for the same reason. A publication that could set its own consent text
#: could describe a synthetic instrument as a customer one.
CONSENT_VERSION = 'consent/1'
CONSENT_TEXT = 'Synthetic isolated test. No customer fielding.'


def _bank_version(assessment_id: str, revision: int) -> str:
    """Content-addressed bank version, derived exactly as the operator path.

    Reproducing the operator script's string (``CQ-ENTREP-<short>-r<rev>-
    cq-manifest-1``) matters: a different bank version is a different manifest
    hash, which is a different release id, which would make every already
    published release look superseded.
    """
    return f'CQ-ENTREP-{assessment_id[:8]}-r{revision}-cq-manifest-1'


def _title(slots) -> str:
    base = (f"Entrepreneur-specific questionnaire — {slots['named_area']}, "
            f"{slots['exact_rm_price']}")
    # CP-TEMP-03: a release created under the interim testing policy carries the
    # marker in its own title, so it is identifiable in the release table and in
    # anything that lists releases, not only in the API response that made it.
    from sitewise.services import interim_testing_policy as interim
    if interim.test_publication_allowed():
        return f"{interim.TEST_RELEASE_MARKER} — {base}"
    return base


#: Slots without which no questionnaire can be rendered. ``[named area]`` and
#: ``[exact_rm_price]`` appear in the governed stems, so a release built without
#: them would carry unresolved placeholders into respondent-facing wording.
REQUIRED_SLOTS = ('named_area', 'exact_rm_price', 'product_spec',
                  'defined_item', 'concept_card_version')

#: Where each required slot comes from, and what the owner can do about it.
#:
#: A refusal that says only "slots unresolved" is not actionable: the
#: entrepreneur cannot tell whether the missing thing is a study area, a price or
#: a concept card, and the three live on different screens. This table is what
#: turns ``CQ_PUBLICATION_SLOTS_UNRESOLVED`` into a named declaration, a stage and
#: an action (Stage 5 §9). It is keyed by slot, so a slot added to
#: ``REQUIRED_SLOTS`` without an entry here is still refused -- the refusal just
#: names the slot itself rather than a declaration it cannot vouch for.
#:
#: ``declaration_label`` is what the sentence names, and several slots share one:
#: ``exact_rm_price``, ``product_spec`` and ``defined_item`` are all M2V2-14. The
#: sentence therefore groups by declaration, because "Priced offer, Priced offer
#: — product and size and Priced offer — defined item" is three ways of saying
#: one thing, and an owner reads it as three separate problems.
SLOT_SOURCES: dict[str, dict[str, str]] = {
    'named_area': {
        'declaration': 'M2V2-01',
        'declaration_label': 'Study area',
        'label': 'Study area',
        'action': 'Decide the study area in Stage 2. The governed wording names '
                  'the area it asks about, so it cannot be published while that '
                  'decision is open.',
    },
    'exact_rm_price': {
        'declaration': 'M2V2-14',
        'declaration_label': 'Priced offer',
        'label': 'Exact RM price',
        'action': 'Price the offer in Stage 2 (Product and price). The '
                  'questionnaire asks about an exact RM price, so an unpriced '
                  'offer leaves it unrenderable.',
    },
    'product_spec': {
        'declaration': 'M2V2-14',
        'declaration_label': 'Priced offer',
        'label': 'Product and size',
        'action': 'Record the product and size for the priced offer in Stage 2.',
    },
    'defined_item': {
        'declaration': 'M2V2-14',
        'declaration_label': 'Priced offer',
        'label': 'Defined item',
        'action': 'Define the item being priced in Stage 2 so the questionnaire '
                  'can name what the respondent is judging.',
    },
    'concept_card_version': {
        'declaration': 'business-context',
        'declaration_label': 'Concept card',
        'label': 'Concept card version',
        'action': 'Build the business context for the confirmed revision. The '
                  'concept card is the stimulus the questionnaire shows.',
    },
}


def slot_blockers(missing) -> list[dict]:
    """One actionable blocker per unresolved slot, in ``REQUIRED_SLOTS`` order."""
    out = []
    for slot in missing:
        source = SLOT_SOURCES.get(slot) or {}
        out.append({
            'code': 'SLOT_UNRESOLVED',
            'slot': slot,
            'declaration': source.get('declaration'),
            'label': source.get('label') or slot.replace('_', ' ').capitalize(),
            'action': source.get('action')
                      or f'Resolve the {slot.replace("_", " ")} declaration.',
        })
    return out


def _named_declarations(missing) -> list[str]:
    """The distinct declarations behind ``missing``, in declaration order.

    ``['exact_rm_price', 'product_spec']`` becomes ``['Priced offer (exact RM
    price, product and size)']`` rather than two entries for one screen.
    """
    order: list[str] = []
    grouped: dict[str, list[str]] = {}
    for slot in missing:
        source = SLOT_SOURCES.get(slot) or {}
        key = source.get('declaration_label') or slot.replace('_', ' ').capitalize()
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        label = source.get('label')
        if label and label != key:
            grouped[key].append(label)
    named = []
    for key in order:
        parts = grouped[key]
        # Drop a parenthetical that only restates the declaration: "Concept card
        # (Concept card version)" tells the reader nothing twice.
        if len(parts) == 1 and key.lower() in parts[0].lower():
            parts = []
        named.append(f"{key} ({', '.join(parts)})" if parts else key)
    return named


def _join(named: list[str]) -> str:
    if len(named) == 1:
        return named[0]
    if len(named) == 2:
        return f'{named[0]} and {named[1]}'
    return f"{', '.join(named[:-1])} and {named[-1]}"


def slots_unresolved(missing) -> CqRefused:
    """The refusal for a questionnaire that cannot yet be rendered.

    Names the declarations, not the slot keys: "M2V2-14" means nothing to an
    entrepreneur, "Price the offer in Stage 2" does.
    """
    blockers = slot_blockers(missing)
    named = _named_declarations(missing)
    plural = len(named) != 1
    return CqRefused(
        'CQ_PUBLICATION_SLOTS_UNRESOLVED', 409,
        message=(f'This questionnaire cannot be published yet: {_join(named)} '
                 f'{"are" if plural else "is"} still undecided. '
                 f'Resolve {"them" if plural else "it"}, then publish again.'),
        blockers=blockers,
        detail={'missing_slots': list(missing),
                'undecided_declarations': named},
    )


#: How many research objectives are actually authorised for this confirmation.
#:
#: Section B is *additive*: an empty Section B is a legitimate questionnaire
#: (Path A), so this count is reported rather than gating anything. It is read
#: here only so the composition can distinguish "nothing was admitted" from
#: "something was admitted but no candidate is eligible" -- two states that
#: otherwise produce the same empty section with no explanation.
#:
#: Both authorities are counted as distinct identities, exactly as
#: ``api/v1/project1_stage5_composed.py`` does: a manual admission and an
#: approved BDJ proposal are different records, and merging them in SQL would
#: assert a correspondence between a registry code and a proposal that only the
#: Python policy layer is entitled to make.
_ADMITTED_OBJECTIVE_SQL = """
    SELECT count(*) AS n FROM (
        SELECT 'admission:' || objective_id AS identity
          FROM public.m2_bdj_objective_admissions
         WHERE assessment_id = :assessment_id
           AND confirmation_id = :confirmation_id
           AND confirmation_revision = :revision
           AND decision = :decision
           AND objective_id IS NOT NULL
        UNION
        SELECT 'proposal:' || d.proposal_id::text AS identity
          FROM public.m2_bdj_objective_decisions d
          JOIN public.m2_bdj_objective_proposals p
            ON p.proposal_id = d.proposal_id
         WHERE p.assessment_id = :assessment_id
           AND d.confirmation_id = :confirmation_id
           AND p.confirmation_revision = :revision
           AND d.decision = 'APPROVED'
    ) authorised
"""

#: The admission decision the schema actually permits. There is no ``ADMITTED``
#: value in ``m2_bdj_objective_admissions``; the CHECK constraint allows only
#: ``WORTH_RESEARCHING``, so counting ``ADMITTED`` would always return zero.
ADMITTED_DECISION = 'WORTH_RESEARCHING'


class PublicationService:
    """Publication bound to one store. Every method is owner-scoped by RLS."""

    def __init__(self, store: PostgresCqStore | None = None, rule_reader=None):
        self.store = store or PostgresCqStore(get_publication_engine())
        # Resolves adopted routing rules into gate tokens. Supplied by the caller
        # because the publication principal holds no privilege on ``project1`` at
        # all -- granting it would widen a principal whose whole purpose is to be
        # unable to read respondent or design data. A service built without one
        # publishes the inherited behaviour, unchanged.
        self.rule_reader = rule_reader

    def _derive_policy(self, document: dict, policy, assessment_id: str,
                       revision: int, *, actor_id):
        """The policy this release will carry: the candidate policy plus gates.

        Reads the *composed document*, not the candidate list: what matters is
        which additional questions this release will actually carry, and the
        composed item is the record of that. Returns the input policy untouched
        when no reader is configured, so a deployment without one keeps exactly
        the behaviour it had.
        """
        if self.rule_reader is None:
            return policy, [], []
        items = [i for i in (document.get('items') or [])
                 if str(i.get('section') or '') == builder.SECTION_ADDITIONAL]
        question_ids = [str(i.get('item_id')) for i in items if i.get('item_id')]
        if not question_ids:
            return policy, [], []
        expected = {str(i['item_id']): str(i.get('question_version') or i.get('version') or '')
                    for i in items if i.get('item_id')}
        return self.rule_reader(policy=policy, assessment_id=assessment_id,
                                revision=revision, question_ids=question_ids,
                                expected_versions=expected, actor_id=actor_id)

    # -- composition ------------------------------------------------------

    def _authoritative(self, unit, assessment_id: str, actor_id: str) -> dict:
        """The records the release must agree with, read as the publisher.

        Mirrors ``scripts/publish_cq_entrepreneur_release.authoritative`` and
        keeps DD-093 Option A: the build receipt for the confirmed revision
        names the authoritative context, because ``ORDER BY
        assessment_revision DESC`` breaks ties arbitrarily among the several
        PERSISTED rows a revision accumulates. The fallback exists only for a
        confirmation built before the receipt table did.

        Reads as the publisher on purpose. ``m2_*`` policies are ``TO public``
        and owner-scoped on ``project1_actor()``, so this returns the bound
        actor's rows and nothing else -- the grant widened who may ask, not
        which rows answer.
        """
        session = unit.session
        assessment = session.execute(text(
            'SELECT id, owner_user_id, revision, confirmed_revision '
            'FROM m2_assessments WHERE id = :id'), {'id': assessment_id}).mappings().first()
        if assessment is None:
            # The publisher's RLS makes "not yours" indistinguishable from
            # "does not exist", which is the correct amount to disclose.
            raise CqRefused(
                'CQ_PUBLICATION_ASSESSMENT_NOT_FOUND', 404,
                message='No assessment with that identifier is visible to this '
                        'account. Either it does not exist or it belongs to '
                        'another entrepreneur; the two are deliberately '
                        'indistinguishable.')
        if str(assessment['owner_user_id']) != str(actor_id):
            raise CqRefused(
                'CQ_PUBLICATION_ASSESSMENT_NOT_FOUND', 404,
                message='No assessment with that identifier is visible to this '
                        'account. Either it does not exist or it belongs to '
                        'another entrepreneur; the two are deliberately '
                        'indistinguishable.')
        if assessment['revision'] != assessment['confirmed_revision']:
            raise CqRefused(
                'CQ_PUBLICATION_REVISION_UNCONFIRMED', 409,
                message=(
                    f'Revision {assessment["revision"]} has not been confirmed; '
                    f'the confirmed revision is '
                    f'{assessment["confirmed_revision"]}. Only a confirmed '
                    f'revision can be published, because confirmation is what '
                    f'freezes the declarations the instrument is built from.'),
                detail={'revision': int(assessment['revision']),
                        'confirmed_revision': int(assessment['confirmed_revision'])})

        revision = int(assessment['revision'])
        context = self._select_context(session, assessment_id, revision)
        if context is None:
            raise CqRefused(
                'CQ_PUBLICATION_CONTEXT_UNAVAILABLE', 409,
                message=(
                    f'No persisted business context exists for revision '
                    f'{revision}. Build the business context for the confirmed '
                    f'revision before publishing: the release binds its concept '
                    f'card and offer text, and neither can be invented here.'),
                detail={'revision': revision})
        if context['assessment_revision'] != revision:
            raise CqRefused(
                'CQ_PUBLICATION_CONTEXT_STALE', 409,
                message=(
                    f'The business context belongs to revision '
                    f'{context["assessment_revision"]}, but revision {revision} '
                    f'is the confirmed one. Rebuild the business context for '
                    f'revision {revision}.'),
                detail={'context_revision': int(context['assessment_revision']),
                        'confirmed_revision': revision})

        confirmation = session.execute(text(
            'SELECT id, assessment_id, assessment_revision '
            'FROM m2_confirmation_snapshots WHERE id = :id'),
            {'id': str(context['confirmation_id'])}).mappings().first()
        if confirmation is None:
            raise CqRefused(
                'CQ_PUBLICATION_CONTEXT_UNAVAILABLE', 409,
                message='The business context names a confirmation snapshot that '
                        'no longer exists. Rebuild the business context for the '
                        'confirmed revision.',
                detail={'revision': revision})

        from sitewise.cq_successor.preview_catalogue import build_slot_values

        rows = session.execute(text(
            "SELECT i.item_key, a.answer_state, a.value_json "
            "  FROM m2_answer_revisions a JOIN m2_item_versions i ON i.id = a.item_version_id "
            " WHERE a.assessment_id = :aid AND i.item_key IN ('M2V2-01','M2V2-14') "
            "   AND a.assessment_revision <= :rev ORDER BY a.assessment_revision DESC"),
            {'aid': assessment_id, 'rev': revision}).mappings().all()
        latest: dict[str, object] = {}
        for row in rows:
            latest.setdefault(row['item_key'], row)
        area, offer = latest.get('M2V2-01'), latest.get('M2V2-14')
        slots = build_slot_values(
            study_area=(area['value_json'] if area and area['answer_state'] == 'ANSWERED' else None),
            concept_version=context['concept_version'],
            priced_offer=(offer['value_json'] if offer and offer['answer_state'] == 'ANSWERED' else None),
        )

        # Section B: the same confirmed-question projection Stage 4 and Stage 5
        # read. A persisted candidate is not enough: it must be approved,
        # validated, questionnaire-eligible and entrepreneur-selected for this
        # exact revision. Exclusions stay in the projection's ledger.
        from sitewise.services import confirmed_question_pool
        from sitewise.db.m2_session import m2_session_for

        # Objective resolution legitimately reads
        # public.m2_confirmed_uncertainties. That table is deliberately NOT in
        # the publisher's grant list (migration cq/20261125_02 grants only
        # assessments, confirmation snapshots, business contexts, answer
        # revisions and item definitions). Reading it through the publisher
        # session therefore raised InsufficientPrivilege and surfaced as an
        # unhandled ASGI 500.
        #
        # Use the owner-bound M2 session for this one read instead of widening
        # the publication role: RLS still scopes every row to this actor, and
        # the publisher keeps its least-privilege isolation from respondent
        # evidence. The legacy path remains available for assessments with no
        # dynamic question pool; it must simply use the right principal.
        with m2_session_for(UUID(str(actor_id))) as m2_session:
            pool = confirmed_question_pool.build(
                session=m2_session, actor_id=actor_id,
                assessment_id=assessment_id, revision=revision,
                confirmation_id=str(confirmation['id']))
        candidates = pool['questions']

        admitted = session.execute(text(_ADMITTED_OBJECTIVE_SQL), {
            'assessment_id': assessment_id,
            'confirmation_id': str(confirmation['id']),
            'revision': revision,
            'decision': ADMITTED_DECISION,
        }).mappings().first()

        return {
            'assessment': dict(assessment),
            'confirmation': dict(confirmation),
            'context': {k: v for k, v in dict(context).items() if k != 'packet_json'},
            'packet': context['packet_json'],
            'slot_values': slots,
            'candidates': candidates,
            'confirmed_question_pool': {
                'contract': pool['contract'],
                'accepted': len(pool['questions']),
                'excluded': len(pool['excluded']),
                'v7_excluded': len(pool['v7_excluded']),
            },
            'admitted_objective_count': int(admitted['n']) if admitted else 0,
        }

    def _select_context(self, session, assessment_id: str, revision: int):
        """Which business context this release binds to -- deterministically.

        DD-093 Option A said the build receipt is the authority, because
        ``ORDER BY assessment_revision DESC`` over ``m2_business_contexts``
        breaks ties arbitrarily among the several PERSISTED rows a revision
        accumulates. The receipt query, however, inherited the same defect one
        level down: ``m2_business_context_builds`` has **no** uniqueness on
        ``(assessment_id, assessment_revision)``, so ``... WHERE
        assessment_revision = :rev ... LIMIT 1`` with no ``ORDER BY`` also
        breaks ties arbitrarily. Measured on 2026-11-25: revision 23 of
        ``df15adf3`` carries three PERSISTED builds with three distinct packet
        hashes (``48e3d217`` BCB-V1-1.1.0, ``265cd868`` and ``e4d47d47``
        BCB-V1-1.2.1), and the published release binds ``48e3d217`` while the
        unordered query returns ``265cd868``. That is DD-110: the same inputs
        produced two different release identities.

        Two rules, in order, and both are stated rather than inferred:

        1. **Stability, within one revision.** If this assessment already has a
           release *for the revision being published*, the context that release
           bound is the authority. The instrument a respondent may already be
           answering is not swapped for a rebuild of the same revision under a
           different package version -- which is what supersession would be, and
           supersession is a migration decision (DD-095), not something pressing
           Publish may do.
        2. **Determinism.** Otherwise the most recent PERSISTED build for the
           confirmed revision, ordered explicitly.

        Rule 1 used to be scoped to the *assessment* rather than to the
        revision: any release at all pinned the context, so once revision 24 had
        been published the assessment could never publish revision 37. The bound
        context still says ``assessment_revision = 24``, the caller compares it
        with the confirmed revision, and the answer was always
        ``CQ_PUBLICATION_CONTEXT_STALE`` -- a permanent refusal that no owner
        action could clear, produced by a rule whose stated purpose ("not
        swapped for a rebuild of the *same revision*") never covered a later
        revision. A new revision is a new instrument by definition; DD-095
        supersession is exactly the act of publishing it beside the old one.

        Neither rule invents a context: both select an existing PERSISTED row.
        """
        bound = session.execute(text(
            "SELECT manifest_json -> 'assignment' ->> 'bcb_context_id' AS cid "
            "  FROM cq_manifest_releases "
            " WHERE manifest_json -> 'assignment' ->> 'assessment_id' = :aid "
            "   AND manifest_json -> 'assignment' ->> 'assessment_revision' = :rev "
            " ORDER BY created_at LIMIT 1"),
            {'aid': assessment_id, 'rev': str(revision)}).scalar()
        if bound:
            row = session.execute(text(
                "SELECT c.context_id, c.confirmation_id, c.assessment_revision, "
                "       c.packet_hash, c.concept_version, c.lifecycle_status, c.packet_json "
                "  FROM m2_business_contexts c "
                " WHERE c.context_id = :cid AND c.assessment_id = :aid "
                "   AND c.lifecycle_status = 'PERSISTED'"),
                {'cid': str(bound), 'aid': assessment_id}).mappings().first()
            if row is not None:
                return row
            # The bound context is no longer PERSISTED. Falling through to a
            # different context would silently change the instrument, so stop.
            raise CqRefused(
                'CQ_PUBLICATION_BOUND_CONTEXT_UNAVAILABLE', 409,
                message=(
                    f'This revision is already bound to business context '
                    f'{bound}, which is no longer PERSISTED. Publishing under a '
                    f'different context would silently change an instrument that '
                    f'may already have respondents, so it is refused.'),
                detail={'bcb_context_id': str(bound), 'revision': revision})

        return session.execute(text(
            "SELECT c.context_id, c.confirmation_id, c.assessment_revision, "
            "       c.packet_hash, c.concept_version, c.lifecycle_status, c.packet_json "
            "  FROM m2_business_context_builds b "
            "  JOIN m2_business_contexts c ON c.context_id = b.context_id "
            " WHERE b.assessment_id = :aid AND b.assessment_revision = :rev "
            "   AND b.status = 'PERSISTED' AND c.assessment_id = :aid "
            "   AND c.lifecycle_status = 'PERSISTED' "
            " ORDER BY b.created_at DESC, c.context_id DESC LIMIT 1"),
            {'aid': assessment_id, 'rev': revision}).mappings().first()

    def _compose(self, records: dict, contract, policy) -> tuple[dict, dict, dict]:
        """Composition, binding block and stimuli -- the operator path verbatim.

        The document is built by ``services.questionnaire_composition.compose``,
        which is the *same* composer Stage 4 and the Stage 5 read route use.
        Before this, the publisher assembled the 13 fixed items itself and never
        called the composer, so Section B could not appear in a release no matter
        how many additional questions had been approved: the release builder
        supports additional items, but nothing ever handed it one. Composing
        through one function is what keeps the published instrument and the
        instrument Stage 5 displays from describing different questionnaires.

        Kept as a three-tuple because it is the shape the release path and its
        tests consume. :meth:`_compose_full` is the same work plus the composed
        document, which the preview needs so it can explain an empty Section B.
        """
        composed, assignment, stimuli, _document = self._compose_full(
            records, contract, policy)
        return composed, assignment, stimuli

    def _compose_full(self, records: dict, contract, policy) -> tuple[dict, dict, dict, dict]:
        """Composition, binding block, stimuli and the composed document."""
        from sitewise.cq_successor.preview_catalogue import PreviewQuestionCatalogue
        from sitewise.project1 import cq_entrepreneur_adapter as adapter
        from sitewise.services import questionnaire_composition as composition

        slots = records['slot_values']
        populated = PreviewQuestionCatalogue.load().populate(slots)
        assessment, context = records['assessment'], records['context']

        document = composition.compose(
            populated=populated,
            candidates=records.get('candidates') or [],
            assessment_id=str(assessment['id']),
            confirmation_id=str(records['confirmation']['id']),
            revision=int(assessment['revision']),
            declarations={
                'slot_values': dict(slots),
                'context_available': context is not None,
                'context_id': str(context['context_id']) if context is not None else None,
                'context_packet_hash': context['packet_hash'] if context is not None else None,
            },
            admitted_objective_count=records.get('admitted_objective_count') or 0,
        )
        # ``compose`` returns the fixed core followed by the additional items, in
        # that order, which is what ``build_manifest`` requires: every governed
        # dependency index has to point backwards.
        composed = {'items': list(document['items']),
                    'declarations': {'slot_values': dict(slots)}}

        assignment = {
            'contract_version': adapter.ASSIGNMENT_CONTRACT,
            'assessment_id': str(assessment['id']),
            'assessment_revision': int(assessment['revision']),
            'confirmation_id': str(records['confirmation']['id']),
            'bcb_context_id': str(context['context_id']),
            'bcb_packet_hash': str(context['packet_hash']),
            'template_versions': {q['id']: str(contract['spec_version'])
                                  for q in contract['items']},
            'slot_values': dict(slots),
        }

        concept = (records['packet'] or {}).get('concept') or {}
        stimuli = {
            'concept': {'version': str(context['concept_version']),
                        'text': {'EN': str((concept.get('content') or {}).get('description') or '')}},
            'offer': {'version': f"M2V2-14@r{assessment['revision']}",
                      'text': {'EN': f"{slots['product_spec']} at {slots['exact_rm_price']}"}},
        }
        return composed, assignment, stimuli, document

    def _prepare(self, unit, assessment_id: str, actor_id: str) -> dict:
        """Everything up to (not including) the write."""
        from sitewise.services.customer_questionnaire_candidate import load_sources

        contract, policy, reference = load_sources()
        records = self._authoritative(unit, assessment_id, actor_id)
        # A stem the owner has not resolved cannot be published. The builder
        # would report each affected question as SLOT_UNRESOLVED and persist a
        # release with no authorised question; refusing here names the missing
        # declarations instead, which is what the entrepreneur can act on.
        missing = [s for s in REQUIRED_SLOTS if not records['slot_values'].get(s)]
        if missing:
            raise slots_unresolved(missing)
        composed, assignment, stimuli, document = self._compose_full(
            records, contract, policy)
        revision = int(records['assessment']['revision'])
        # The policy the release will carry. Derived *after* composition because
        # only the composed document knows which additional questions exist, and
        # *before* the manifest because the manifest pins ``policy_hash``. This is
        # the whole of CP-ARD-47: a persisted rule becomes a gate token the
        # runtime already knows how to evaluate.
        policy, gates, skipped = self._derive_policy(
            document, policy, assessment_id, revision, actor_id=actor_id)
        manifest = builder.build_manifest(
            composed, contract=contract, policy=policy, assignment=assignment,
            stimuli=stimuli,
            bank_version=_bank_version(assessment_id, revision),
            version='1', title=_title(records['slot_values']),
            consent_version=CONSENT_VERSION, consent_text=CONSENT_TEXT)
        plan = builder.plan(manifest, composed, contract, policy)
        return {'contract': contract, 'policy': policy, 'reference': reference,
                'records': records, 'composed': composed, 'manifest': manifest,
                'plan': plan,
                # What shaped the instrument, and what was refused. Reported so a
                # reader can tell "no rule was adopted" from "a rule was adopted
                # and could not be applied".
                'compiled_gates': gates, 'gates_skipped': skipped,
                # The composed document, not just its items, so the report can
                # explain *why* Section B is empty instead of only how many
                # fixed questions were authorised.
                'document': document}

    # -- read -------------------------------------------------------------

    def preview(self, assessment_id: str, actor_id: str) -> dict:
        """What publishing would do, without writing anything.

        The button calls this first so the entrepreneur sees the instrument they
        are about to publish -- question count, authorised count, the release
        id, and whether it is already published -- rather than a spinner and a
        receipt.
        """
        aid, actor = self._identities(assessment_id, actor_id)
        with self.store.open(actor, role=PUBLICATION_ROLE) as unit:
            prepared = self._prepare(unit, aid, str(actor))
            return self._report(unit, prepared, aid, actor, state='PREVIEW')

    # -- write ------------------------------------------------------------

    def publish(self, assessment_id: str, actor_id: str, *,
                optional_context: bool = False, mode: str = 'C0',
                q02_policy: str = 'UNDECIDED',
                expected_revision: int | None = None,
                expected_manifest_hash: str | None = None) -> dict:
        """Publish, then bind the campaign, in one transaction.

        Order is deliberate and is the builder's: verify the manifest, compare
        it against the persisted M2/BCB records *inside this transaction*, and
        only then write. A refusal at any point leaves no bank version, no
        release and no assignment, because the store rolls back and no commit
        happened.

        ``expected_revision`` / ``expected_manifest_hash`` are the caller's
        statement of what it previewed. They are checked against what this call
        would actually write, *before* the write, so a publish cannot land on a
        revision the owner never saw. Both default to ``None``: an unbound
        request behaves exactly as it did, which is what keeps the ``{}`` body
        working.
        """
        aid, actor = self._identities(assessment_id, actor_id)
        from sitewise.project1 import cq_entrepreneur_adapter as adapter

        with self.store.open(actor, role=PUBLICATION_ROLE) as unit:
            prepared = self._prepare(unit, aid, str(actor))
            self._verify_binding(prepared, expected_revision, expected_manifest_hash)
            if optional_context or mode != 'C0' or q02_policy != 'UNDECIDED':
                # The builder takes these as arguments with fail-closed defaults
                # and refuses to choose them on the owner's behalf. Until the
                # owner decides, a caller asking for a non-default is refused
                # rather than quietly given the default.
                raise CqRefused(
                    'CQ_PUBLICATION_OPTIONS_UNAUTHORISED', 409,
                    message='This deployment publishes with the builder\'s '
                            'fail-closed defaults. Optional context, a non-C0 '
                            'mode and a Q02 policy are owner decisions that have '
                            'not been taken, so no caller may set them.')

            # One list, read by both paths. Preview reports exactly these so the
            # button is disabled for the reason the write would actually refuse
            # on; publish raises the first. Before this the checks existed only
            # here, so a preview could describe a publishable instrument that the
            # very next request refused -- the two paths answered the same
            # question differently.
            blockers = self.write_blockers(prepared)
            if blockers:
                raise self._refusal(blockers[0])

            published = builder.publish(
                unit, prepared['manifest'], prepared['policy'],
                contract=prepared['contract'], reference=prepared['reference'],
                actor_id=str(actor), source_class=SOURCE_CLASS,
                templates=adapter.governed_templates())
            campaign = self._bind_campaign(unit, aid, actor, published['release']['id'])
            unit.commit()
            report = self._report(unit, prepared, aid, actor, state=published['state'],
                                  published=published, campaign=campaign)
            # CP08-V3 CP03: publication authorises distribution of the release it
            # just wrote, so distribution runs here instead of after a separate
            # fielding decision. Reported, never raised, so a distribution
            # failure cannot un-publish a release that is already committed.
            try:
                from sitewise.services import cq_distribution
                report['distribution'] = cq_distribution.run_post_publication(
                    assessment_id=aid, campaign=campaign, owner_user_id=actor)
            except Exception as exc:  # noqa: BLE001 - distribution degrades, publish stands
                report['distribution'] = {'status': 'FAILED', 'code': type(exc).__name__}
            return report

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def write_blockers(prepared: dict) -> list[dict]:
        """Every reason this prepared document may not be written. No I/O.

        The single source of truth for publication eligibility, deliberately
        shared by :meth:`preview` and :meth:`publish`. It is a *list* rather than
        a raise-then-catch because the preview has to show all of it: an owner
        who fixes the first refusal and is then refused again by the second has
        been made to discover the rules one request at a time.

        Each entry carries the refusal code, the HTTP status it maps to, an
        actionable sentence, per-item blockers and machine detail, so the same
        dict can be rendered by the panel and raised as ``CqRefused`` without a
        second copy of the reasoning.
        """
        plan = prepared['plan']
        blockers: list[dict] = []

        skipped = prepared.get('gates_skipped') or []
        if skipped:
            # Fail closed. Publishing anyway would fall back to the inherited
            # screen gate, showing questions an adopted design withholds, while
            # the report still displays that design as applied.
            blockers.append({
                'code': 'CQ_PUBLICATION_ROUTING_DESIGN_STALE',
                'status': 409,
                'message': (
                    f'{len(skipped)} adopted routing design'
                    f'{"" if len(skipped) == 1 else "s"} could not be '
                    f'applied to this instrument. Publishing would silently '
                    f'fall back to the inherited screen gate and show '
                    f'questions the design withholds. Re-save the affected '
                    f'design, then publish.'),
                'blockers': [{'code': 'ROUTING_DESIGN_NOT_APPLIED', **dict(s)}
                             for s in skipped],
                'detail': {'skipped': skipped},
            })

        if plan['authorized_count'] < 1:
            # A release with no authorised question is not a questionnaire. The
            # builder would happily persist it; this keeps an empty instrument
            # out of the release table.
            blockers.append({
                'code': 'CQ_PUBLICATION_NO_AUTHORIZED_QUESTIONS',
                'status': 409,
                'message': (
                    f'None of the {plan["question_count"]} questions in this '
                    f'instrument survived authorisation, so the release '
                    f'would be empty. Each exclusion below names the '
                    f'declaration or stimulus it needs.'),
                'blockers': [{
                    'code': 'QUESTION_NOT_AUTHORIZED',
                    'question_id': q['question_id'],
                    'reasons': list(q['reasons']),
                    'action': '; '.join(builder.explain_exclusion(r)
                                        for r in q['reasons']),
                } for q in plan['questions'] if not q['authorized']],
                'detail': {'question_count': plan['question_count'],
                           'authorized_count': plan['authorized_count']},
            })
        return blockers

    @staticmethod
    def _refusal(blocker: dict) -> CqRefused:
        """The first write blocker as the refusal the route raises."""
        return CqRefused(
            blocker['code'], blocker.get('status', 409),
            message=blocker.get('message'),
            blockers=blocker.get('blockers') or [],
            detail=blocker.get('detail') or {})

    @staticmethod
    def _verify_binding(prepared: dict, expected_revision: int | None,
                        expected_manifest_hash: str | None) -> None:
        """Refuse a publish that would write something other than the preview.

        The preview and the publish are two requests, so the document can move
        between them: the owner confirms a new revision, or the business context
        is rebuilt under a different package version, and the manifest digest
        changes. Without this check the second request silently publishes the
        new instrument while the screen still describes the old one -- and the
        release id the owner read is not the release id that exists.

        Compared against ``prepared``, i.e. against the manifest this call would
        actually write, not against the stored release. A stored-release
        comparison would pass for an already-published document and say nothing
        about the revision being published.
        """
        actual_revision = int(prepared['manifest']['assignment']['assessment_revision'])
        actual_hash = prepared['plan']['manifest_hash']
        if expected_revision is not None and int(expected_revision) != actual_revision:
            raise CqRefused(
                'CQ_PUBLICATION_STALE_PREVIEW', 409,
                message=(
                    f'This questionnaire was previewed at revision '
                    f'{int(expected_revision)}, but the confirmed revision is '
                    f'now {actual_revision}. Nothing was published. Reload the '
                    f'publication preview and confirm you are publishing the '
                    f'revision you reviewed.'),
                detail={'expected_revision': int(expected_revision),
                        'actual_revision': actual_revision})
        if (expected_manifest_hash is not None
                and str(expected_manifest_hash) != str(actual_hash)):
            raise CqRefused(
                'CQ_PUBLICATION_STALE_PREVIEW', 409,
                message=(
                    'The questionnaire changed after it was previewed: the '
                    'manifest digest this call would publish is not the one the '
                    'preview reported. Nothing was published. Reload the '
                    'publication preview before publishing.'),
                detail={'expected_manifest_hash': str(expected_manifest_hash),
                        'actual_manifest_hash': str(actual_hash),
                        'actual_revision': actual_revision})


    def _bind_campaign(self, unit, assessment_id: str, actor: UUID, release_id) -> dict:
        """Bind the release to the campaign that carries it.

        The campaign's identity is the **release**, not the assessment. One
        campaign per assessment made a second revision unpublishable: the
        existing campaign already pointed at revision 24's release, so every
        attempt on revision 37 was refused ``CQ_PUBLICATION_RELEASE_SUPERSEDED``
        -- and adopting the old campaign would have rebound an instrument that
        may already have respondents, which is the thing DD-095 forbids.

        ``UNIQUE(release_id)`` keeps both properties that mattered:

        * publishing the *same* revision twice reuses the same release (its
          manifest hash is the idempotency key) and therefore the same campaign,
          so a duplicate publication cannot create a second campaign;
        * a *new* revision creates a new release and a new campaign beside the
          old one. The old campaign, its sessions, answers and measurement
          snapshots are untouched, because nothing updates them.

        The historical binding is never rewritten: no UPDATE, no rebind.
        """
        existing = unit.campaign_for_release(release_id)
        if existing is not None:
            return existing
        campaign = unit.create_campaign(assessment_id, actor, release_id)
        if campaign is None:
            # `create_campaign` inserts ON CONFLICT DO NOTHING and re-reads. A
            # None means the row exists but the publisher's policy cannot see
            # it -- i.e. it belongs to another owner. Refuse rather than report
            # a phantom success.
            raise CqRefused(
                'CQ_PUBLICATION_CAMPAIGN_UNAVAILABLE', 409,
                message=(
                    'The campaign for this release could not be bound: a row '
                    'exists that this principal cannot see, which means it '
                    'belongs to another account. No campaign was created.'),
                detail={'release_id': str(release_id)})
        return campaign

    def _report(self, unit, prepared, assessment_id, actor, *, state,
                published=None, campaign=None) -> dict:
        plan, manifest = prepared['plan'], prepared['manifest']
        release_id = builder.release_id_for(plan['manifest_hash'])
        stored = unit.release_by_manifest_hash(plan['manifest_hash'])
        existing_campaign = (unit.campaign_for_release(stored['id'])
                             if stored is not None else None)
        # The same list publish raises on. A PREVIEW reports it so the panel can
        # explain the refusal before the owner presses anything; a publish report
        # is therefore always empty here, because a non-empty list raises first.
        write_blockers = self.write_blockers(prepared)
        report = {
            'contract_version': CONTRACT_VERSION,
            'state': state,
            # Whether this document may be written *at all*, from the one
            # authority that decides it. Distinct from `state`, which says what
            # this request did, and from the authority flags below, which say
            # what a release is permitted to be used for.
            'publication_eligible': not write_blockers,
            'publication_blockers': [{
                'code': b['code'],
                'message': b.get('message'),
                'blockers': b.get('blockers') or [],
                'detail': b.get('detail') or {},
            } for b in write_blockers],
            'assessment_id': assessment_id,
            'actor_id': str(actor),
            'principal': PUBLICATION_ROLE,
            'release_id': str(release_id),
            'manifest_hash': plan['manifest_hash'],
            'already_published': stored is not None,
            'question_count': plan['question_count'],
            'authorized_count': plan['authorized_count'],
            'excluded_count': plan['excluded_count'],
            'authorized_question_ids': manifest['authorized_question_ids'],
            'exclusions': [{
                'question_id': q['question_id'],
                'reasons': q['reasons'],
                # §15: the six fixed-core exclusions are structural (three need
                # a stimulus this release does not carry, three need an optional
                # declaration this publication path cannot enable). Reporting
                # the code alone made them read as failures; the sentence says
                # what each code means.
                'explanations': [builder.explain_exclusion(r) for r in q['reasons']],
                # Derived from the codes, never asserted. A reason this module
                # does not recognise is reported as *not* structural, so a
                # future exclusion cannot inherit a false clean bill.
                'structural': bool(q['reasons']) and all(
                    builder.exclusion_is_structural(r) for r in q['reasons']
                ),
            } for q in plan['questions'] if not q['authorized']],
            # Section B is additive, so an empty section is a legitimate Path A
            # questionnaire -- but it must never be *unexplained*. This block
            # names the section status, how many candidates were eligible, and
            # every candidate the composition excluded with its code and a
            # plain-English sentence, so "Section B is empty" always has a
            # stated cause (e.g. the generated question has not been approved).
            'additional_questions': self._additional_section_report(prepared),
            # Which persisted routing rules became gates in this instrument, and
            # which were refused with a reason. Separated from the design cards on
            # purpose: a card says a design exists, this says the instrument
            # implements it.
            'routing_gates': {
                'compiled': prepared.get('compiled_gates') or [],
                'not_applied': prepared.get('gates_skipped') or [],
                'policy_version': manifest['policy_version'],
                'policy_hash': manifest['policy_hash'],
            },
            'stimuli': plan['stimuli'],
            'source_class': SOURCE_CLASS,
            'bank_version': manifest['bank_version'],
            'binding': {
                'assessment_revision': manifest['assignment']['assessment_revision'],
                'confirmation_id': manifest['assignment']['confirmation_id'],
                'bcb_context_id': manifest['assignment']['bcb_context_id'],
                'bcb_packet_hash': manifest['assignment']['bcb_packet_hash'],
            },
            # Stated so a caller cannot read this as fielding authority.
            'production_fielding_authorized': False,
        }
        if existing_campaign is not None:
            report['campaign'] = {
                'campaign_id': str(existing_campaign['id']),
                'release_id': str(existing_campaign['release_id']),
                'release_matches': str(existing_campaign['release_id']) == str(release_id),
            }
        if campaign is not None:
            report['campaign'] = {
                'campaign_id': str(campaign['id']),
                'release_id': str(campaign['release_id']),
                'release_matches': True,
            }
        if published is not None:
            report['assignments'] = len(published['assignments'])
            report['release_state'] = published['state']
        return report

    @staticmethod
    def _additional_section_report(prepared: dict) -> dict:
        """Why Section B is what it is, for the publication preview.

        The manifest carries only the items that were *included*, so the reason a
        generated candidate did not reach Section B exists only in the composed
        document. Before this, the preview reported ``excluded_count`` for the
        fixed core and said nothing at all about Section B, so an empty section
        looked like an omission rather than a stated decision.
        """
        from sitewise.services import questionnaire_composition as composition

        document = prepared.get('document') or {}
        if not document:
            # A caller that built ``prepared`` without the document (older
            # fixtures) still gets an honest, empty explanation rather than a
            # KeyError or a claim that nothing was excluded.
            return {
                'status': 'UNKNOWN',
                'eligible_count': 0,
                'excluded_candidates': [],
                'requirements': [],
            }
        requirements = [
            r for r in (document.get('unresolved_requirements') or [])
            if str(r.get('scope') or '') == 'B_ADDITIONAL'
        ]
        excluded = []
        for entry in document.get('excluded_candidates') or []:
            reason = entry.get('reason')
            excluded.append({
                'candidate_id': entry.get('candidate_id'),
                'objective_id': entry.get('objective_id'),
                'reason': reason,
                'detail': entry.get('detail') or composition.explain_exclusion(reason),
                # Carried through, not recomputed: the publish preview and the
                # composed document must name the same rejected wording.
                'question': entry.get('question') or '',
                'assessment_revision': entry.get('assessment_revision'),
            })
        return {
            'status': document.get('additional_status'),
            'eligible_count': (document.get('counts') or {}).get('additional', 0),
            'excluded_candidates': excluded,
            'requirements': requirements,
        }

    @staticmethod
    def _identities(assessment_id, actor_id) -> tuple[str, UUID]:
        try:
            aid = str(UUID(str(assessment_id)))
        except (ValueError, TypeError):
            raise CqRefused(
                'CQ_PUBLICATION_ASSESSMENT_INVALID', 400,
                message='The assessment identifier in the path is not a '
                        'universally unique identifier.') from None
        if not isinstance(actor_id, UUID):
            try:
                actor_id = UUID(str(actor_id))
            except (ValueError, TypeError):
                raise CqRefused(
                    'CQ_ACTOR_REQUIRED', 401,
                    message='No authenticated actor is bound to this request.') from None
        return aid, actor_id


__all__ = ['CONTRACT_VERSION', 'CONSENT_TEXT', 'CONSENT_VERSION',
           'PublicationService', 'REQUIRED_SLOTS', 'SLOT_SOURCES', 'SOURCE_CLASS',
           'slot_blockers', 'slots_unresolved']
