import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/fixed_objectives.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// Stage 3 research objectives, sourced only from the governed BDJ endpoints.
///
/// This panel never renders a placeholder proposal. Three states are kept
/// strictly apart:
///
/// * **empty** — the governed pass produced nothing for this confirmation;
/// * **stale** — the M2 confirmation or the persisted business context moved,
///   so nothing is shown until the source is re-read;
/// * **failed** — the service did not answer, with its own message.
///
/// Approval and admission are also kept apart. A recorded `APPROVED` decision
/// is the entrepreneur's own record and is shown as such; the separate
/// admission block reports `HELD` / `M2_UNCERTAINTY_LINK_REQUIRED` and states
/// that question generation is **not** authorised. The two are never merged
/// into a single "approved" badge.
///
/// This remains a plain child component rather than an `@client` component:
/// the injectable transport port is a custom interface, which Jaspr cannot
/// serialize as an `@client` constructor parameter. It is mounted beneath the
/// primitive-parameter `@client` AssessmentWorkspacePage.
class BdjObjectiveProposalPanel extends StatefulComponent {
  /// The marketplace assessment whose linked M2 confirmation supplies context.
  ///
  /// Exactly one of [marketplaceAssessmentId] and [m2AssessmentId] must be set.
  /// The linked marketplace Stage 3 path uses this one; the standalone M2
  /// workflow uses [m2AssessmentId] because it already knows the M2 id and no
  /// marketplace association exists for it (DEF-01).
  final String marketplaceAssessmentId;

  /// A directly known M2 assessment id, used by the standalone M2 workflow.
  ///
  /// This is *not* a trust bypass: it only replaces the marketplace→M2 link
  /// lookup. The server still enforces ownership, a current confirmation, a
  /// persisted current business context and source integrity on every call, and
  /// this panel refuses to render anything until all of them agree.
  final String m2AssessmentId;

  /// The governed objective-proposal transport. Defaults to the real
  /// authenticated client; a component test substitutes a recorded result.
  final BdjObjectiveProposalPort api;

  /// Called after a decision was recorded on the server.
  ///
  /// An accepted objective is the evidence stage 3 is waiting for, but this
  /// panel cannot know that the *assessment* moved — it only knows the decision
  /// was stored. So it reports the save and lets the owner re-read the record,
  /// which is what turns 2/5 into 3/5 (60%). It never claims a stage completed.
  final VoidCallback? onDecisionRecorded;

  /// Page-owned cards rendered under this panel's own sections.
  ///
  /// Stage 3 owns an entrepreneur-authored objective form and a review-history
  /// card that belong in the same reading column as the objectives. Passing
  /// them in keeps one column and one sticky rail; rendering them after the
  /// panel instead would stack a second full-width block underneath the rail
  /// and break the alignment the rail depends on.
  final List<Component> trailingSections;

  /// Page-owned cards rendered above this panel's own rail cards.
  ///
  /// Stage 3's execution status belongs on the right, beside the objectives it
  /// describes. Passing it in keeps one sticky rail; rendering it as a sibling
  /// column of the whole page instead produced three columns — objectives, this
  /// rail, and a second rail — which is the "two status panels side by side"
  /// shape the audit found (D-H01 / D-M07).
  final List<Component> railLead;

  const BdjObjectiveProposalPanel({
    super.key,
    this.marketplaceAssessmentId = '',
    this.m2AssessmentId = '',
    this.api = const BdjObjectiveProposalApi(),
    this.onDecisionRecorded,
    this.trailingSections = const [],
    this.railLead = const [],
  });

  /// Which assessment this panel is bound to, for the runtime guard below.
  ///
  /// A `const` constructor cannot evaluate `String.isEmpty`, and an `assert`
  /// would not survive a release build anyway, so the exactly-one rule is
  /// enforced where it actually matters: before the first read.
  String? get _bindingError {
    final count =
        (marketplaceAssessmentId.isEmpty ? 0 : 1) +
        (m2AssessmentId.isEmpty ? 0 : 1);
    if (count == 1) return null;
    return 'BdjObjectiveProposalPanel needs exactly one of '
        'marketplaceAssessmentId or m2AssessmentId.';
  }

  @override
  State<BdjObjectiveProposalPanel> createState() =>
      _BdjObjectiveProposalPanelState();
}

class _BdjObjectiveProposalPanelState extends State<BdjObjectiveProposalPanel> {
  bool _loading = true;
  bool _proposing = false;
  String? _busyProposalId;
  String? _error;
  String? _staleMessage;
  String? _notice;

  String _m2Id = '';
  String _contextId = '';
  int _revision = 0;

  /// The confirmation this panel resolved, kept even when no context exists yet.
  ///
  /// Without it the "no persisted business context" state could only be re-read:
  /// the build control needs the confirmation id, and the panel used to discard
  /// it on the early return.
  String _confirmationId = '';

  /// True when the confirmation has no persisted context to read from. This is
  /// the one state where a build is the remedy, so it is the only state that
  /// offers the control.
  bool _contextMissing = false;
  bool _buildingContext = false;

  List<BdjObjectiveProposal> _proposals = const [];

  /// Objectives the most recent pass proposed that were already on record.
  ///
  /// The server does not store a repeat, so a pass can return fewer proposals
  /// than it asked for. Kept separately from [_notice] because it survives the
  /// re-read that follows a pass: the notice is transient, this is the reason the
  /// list is shorter than expected.
  List<BdjObjectiveDuplicate> _duplicates = const [];
  final Map<String, BdjObjectiveDecision> _decisions = {};

  /// The server's answer to "can this context still be generated?".
  ///
  /// This is the *only* input to whether the generate control is drawn. It is
  /// not inferred from [_proposals] being empty, from a remembered run id, or
  /// from any count, because each of those can disagree with what the evaluate
  /// route will actually do (D-H05 / CP-AUDIT-09).
  BdjObjectiveGeneration _generation = BdjObjectiveGeneration.unknown;

  /// The server's approval budget for this confirmation.
  ///
  /// Read from the list envelope, never computed here: the decision route
  /// enforces the same cap, and a client-side copy of the rule would eventually
  /// disagree with it. [BdjObjectiveCapacity.unknown] is the absent case, and it
  /// withholds the selection control rather than assuming there is room.
  BdjObjectiveCapacity _capacity = BdjObjectiveCapacity.unknown;

  /// What the server says is in scope now, and what became of the scope that
  /// preceded it.
  ///
  /// Read from the list envelope. [BdjObjectiveScope.unknown] is the absent
  /// case: a server that does not send this renders exactly as before, with no
  /// disclosure, rather than a disclosure invented on the client.
  BdjObjectiveScope _scope = BdjObjectiveScope.unknown;

  /// Proposals the owner has ticked but not yet decided.
  ///
  /// Selection is a staging area, not a decision: nothing is written until the
  /// owner presses the action, and an unticked proposal keeps its own card's
  /// Approve/Reject. Pruned on every load to ids that are still awaiting a
  /// decision, so a stale tick can never be submitted against a decided row.
  final Set<String> _selected = <String>{};

  /// True while the selected proposals are being recorded one by one.
  bool _addingSelected = false;

  /// Proposal ids returned by the most recent governed LLM pass.
  ///
  /// Kept separately from the readback because the pass is followed by a
  /// persisted read: the readback proves which model actually produced the
  /// stored rows, while this set answers the narrower question "which research
  /// objectives did the pass just update?".
  final Set<String> _updatedProposalIds = <String>{};

  /// Execution block of the most recent pass, preserved across that readback.
  BdjExecution? _lastRunExecution;

  /// Persisted provenance per proposal, read from the single-proposal route.
  ///
  /// The list endpoint deliberately carries no execution block (it is a read of
  /// stored rows, not of a run), so without this a page opened on already-
  /// persisted proposals could not say which model produced the text it shows.
  final Map<String, BdjProposalReadback> _readbacks = {};

  /// Guards the asynchronous provenance/decision hydration against a newer
  /// load. The proposals themselves render as soon as the list returns; the
  /// per-proposal reads only enrich the cards afterwards.
  int _loadRequest = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateComponent(covariant BdjObjectiveProposalPanel oldComponent) {
    super.didUpdateComponent(oldComponent);
    if (oldComponent.marketplaceAssessmentId !=
            component.marketplaceAssessmentId ||
        oldComponent.m2AssessmentId != component.m2AssessmentId) {
      _decisions.clear();
      _readbacks.clear();
      _proposals = const [];
      _duplicates = const [];
      _generation = BdjObjectiveGeneration.unknown;
      _capacity = BdjObjectiveCapacity.unknown;
      _scope = BdjObjectiveScope.unknown;
      _selected.clear();
      _updatedProposalIds.clear();
      _lastRunExecution = null;
      _notice = null;
      _load();
    }
  }

  /// Resolves the current M2 confirmation and its persisted business context,
  /// then reads the persisted proposals. Every step can independently make the
  /// view stale, so the panel refuses to show proposals unless all three agree.
  Future<void> _load({bool preserveLastRun = false, bool quiet = false}) async {
    final request = ++_loadRequest;
    setState(() {
      // A quiet re-read keeps the page on screen. It is used after an action
      // whose result the reader is already watching (a pass, a refresh), where
      // replacing the page with a spinner hides the very change being reported.
      if (!quiet) _loading = true;
      _error = null;
      _staleMessage = null;
    });
    try {
      final bindingError = component._bindingError;
      if (bindingError != null) {
        _fail(bindingError);
        return;
      }
      // CP-DUP-01: when the parent panel has already resolved this assessment's
      // identity, reuse it instead of repeating the three lookups. Stage 3 used
      // to issue `by-marketplace`, `m2/assessments/{id}` and
      // `confirmation-current` twice per page load — once here and once in
      // `Project1ResearchStagePanel._fetch` — because this panel re-derived what
      // its parent had just read. The identity is passed down, not re-read; the
      // context/source checks below still run against the server.
      final bootstrap = component.expectedRevision != null &&
          (component.confirmationId ?? '').isNotEmpty;
      final String m2Id;
      final int revision;
      final String confirmationId;
      if (component.m2AssessmentId.isNotEmpty) {
        m2Id = component.m2AssessmentId;
      } else {
        final linked = await AppLocator.m2.linkForMarketplace(
          component.marketplaceAssessmentId,
        );
        final linkedId = linked?['m2_assessment_id'];
        if (linkedId is! String || linkedId.isEmpty) {
          _fail(
            'No verified M2 assessment is linked to this assessment, so there is '
            'no confirmed source to propose objectives from.',
          );
          return;
        }
        m2Id = linkedId;
      }
      if (bootstrap) {
        // The parent already proved this identity is the current confirmation
        // for this revision; re-reading it would only ask the same question
        // twice. The values are still checked against the server below, by the
        // context read that must agree with them.
        revision = component.expectedRevision!;
        confirmationId = component.confirmationId!;
      } else {
        final draft = await AppLocator.m2.read(m2Id);
        final confirmation = await AppLocator.m2.currentConfirmation(m2Id);
        if (confirmation == null ||
            confirmation['assessment_revision'] != draft.revision) {
          _stale(
            'The M2 confirmation is missing or no longer matches revision '
            '${draft.revision}. Return to Stage 2 and confirm again.',
          );
          return;
        }
        final id = confirmation['id'];
        if (id is! String || id.isEmpty) {
          _fail('The M2 confirmation has no persisted identifier.');
          return;
        }
        revision = draft.revision;
        confirmationId = id;
      }

      final status = await AppLocator.m2.contextStatus(
        m2Id,
        confirmationId,
        revision,
      );
      final contextId = status['context_id'];
      // Keep the confirmation identity before the early return: the build
      // control is offered in exactly this branch and needs all three values.
      _m2Id = m2Id;
      _revision = revision;
      _confirmationId = confirmationId;
      _contextMissing =
          status['status'] != 'PERSISTED' ||
          contextId is! String ||
          contextId.isEmpty;
      if (_contextMissing || status['source_is_current'] != true) {
        _stale(
          'No persisted business context is current for this confirmation '
          '(status ${status['status'] ?? 'unknown'}). Objectives are only '
          'proposed from a current persisted context.',
        );
        return;
      }

      _contextId = contextId;

      final listed = await component.api.list(
        assessmentId: m2Id,
        expectedRevision: draft.revision,
        contextId: contextId,
      );
      if (!listed.ok) {
        _handleFailure(listed.failure!);
        return;
      }
      if (!mounted || request != _loadRequest) return;
      final proposals = listed.value!.proposals;
      final proposalIds = proposals.map((row) => row.proposalId).toSet();

      // The list is the authoritative read, so render it immediately. The
      // single-proposal reads below only enrich the cards with persisted
      // provenance and decisions; waiting for them kept the whole panel in
      // "Reading persisted research objectives…" for many seconds.
      setState(() {
        _proposals = proposals;
        _loading = false;
        _generation = listed.value!.generation;
        _capacity = listed.value!.capacity;
        _scope = listed.value!.scope;
        // A tick only survives while the row it belongs to is still awaiting a
        // decision. Anything decided, rejected or replaced drops out here rather
        // than being submitted on the next press.
        _selected.removeWhere(
          (id) => !proposals.any(
            (row) => row.proposalId == id && !row.reviewState.hasDecision,
          ),
        );
        _readbacks.clear();
        _decisions.removeWhere((id, _) => !proposalIds.contains(id));
      });

      // Persisted provenance for each row. A failure here must not hide the
      // proposal: the card simply omits the provenance line rather than
      // inventing one. A transport that *throws* is treated exactly like one
      // that returns a failed result — an uncaught exception would abort the
      // rest of this load and blank a list that has already been read.
      final readbacks = await Future.wait([
        for (final proposal in proposals)
          _readback(
            m2Id: m2Id,
            proposal: proposal,
            revision: draft.revision,
            contextId: contextId,
          ),
      ]);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        for (final entry
            in readbacks.whereType<MapEntry<String, BdjProposalReadback>>()) {
          _readbacks[entry.key] = entry.value;
        }
      });

      // Persisted decision readback: a proposal that already carries a review
      // state must show the stored decision and its admission, not a guess.
      final decisions = await Future.wait([
        for (final proposal in proposals)
          if (proposal.reviewState.hasDecision)
            _decision(
              m2Id: m2Id,
              proposal: proposal,
              revision: draft.revision,
              contextId: contextId,
            ),
      ]);
      if (!mounted || request != _loadRequest) return;
      setState(() {
        for (final entry
            in decisions.whereType<MapEntry<String, BdjObjectiveDecision>>()) {
          _decisions[entry.key] = entry.value;
        }
      });
    } on Object catch (error) {
      if (!mounted || request != _loadRequest) return;
      _fail('The research objectives could not be read: $error');
    }
  }

  Future<MapEntry<String, BdjProposalReadback>?> _readback({
    required String m2Id,
    required BdjObjectiveProposal proposal,
    required int revision,
    required String contextId,
  }) async {
    try {
      final detail = await component.api.read(
        assessmentId: m2Id,
        proposalId: proposal.proposalId,
        expectedRevision: revision,
        contextId: contextId,
      );
      if (!detail.ok) return null;
      return MapEntry(proposal.proposalId, detail.value!);
    } catch (_) {
      // No provenance line for this card; the proposal still renders.
      return null;
    }
  }

  Future<MapEntry<String, BdjObjectiveDecision>?> _decision({
    required String m2Id,
    required BdjObjectiveProposal proposal,
    required int revision,
    required String contextId,
  }) async {
    try {
      final decision = await component.api.readDecision(
        assessmentId: m2Id,
        proposalId: proposal.proposalId,
        expectedRevision: revision,
        contextId: contextId,
      );
      if (!decision.ok) return null;
      return MapEntry(proposal.proposalId, decision.value!);
    } catch (_) {
      // The decision badge is omitted rather than failing the whole list.
      return null;
    }
  }

  void _fail(String message) => setState(() {
    _loading = false;
    _error = message;
  });

  void _stale(String message) => setState(() {
    _loading = false;
    _staleMessage = message;
  });

  void _handleFailure(AssessmentFailure failure) {
    if (isStaleSourceCode(failure.code)) {
      _stale(
        'The confirmed source or the business context changed while this page '
        'was open (${failure.code}). Nothing is shown until it is re-read.',
      );
      return;
    }
    _fail(failure.message);
  }

  /// Persists the business context for the confirmation this panel resolved.
  ///
  /// Reuses the existing `POST …/business-context` route through the same client
  /// the rest of the panel uses — there is no second endpoint and no new
  /// permission. `objectiveId` is deliberately omitted: a first build has no
  /// confirmed objective to bind, and the route treats the parameter as optional.
  ///
  /// Nothing is built until the owner clicks, and a refused build reports the
  /// server's reason instead of retrying by itself. The M2 confirmation is not
  /// touched, so this cannot make a confirmed source stale.
  Future<void> _buildContext() async {
    setState(() {
      _buildingContext = true;
      _notice = null;
    });
    try {
      await AppLocator.m2.buildContext(_m2Id, _confirmationId, _revision);
      _buildingContext = false;
      await _load();
    } on Object catch (error) {
      setState(() {
        _buildingContext = false;
        _stale(
          'The business context could not be built for confirmation '
          '$_confirmationId (revision $_revision): $error',
        );
      });
    }
  }

  /// The sentence shown when a pass proposed something already on record.
  ///
  /// Named by state, because the three states mean different things to the
  /// reader: approved scope, a decision already in progress, or a decision
  /// already made against it. A single "duplicate" wording would flatten them
  /// into one and leave the owner unsure whether anything was recorded.
  static String _duplicateSentence(List<BdjObjectiveDuplicate> duplicates) {
    final states = duplicates.map((row) => row.reviewState).toSet();
    final one = duplicates.length == 1;
    final what = one ? 'an objective' : '${duplicates.length} objectives';
    if (states.length == 1) {
      return switch (states.single) {
        'APPROVED' =>
          'This pass proposed $what that is already approved for this '
              'confirmation, so nothing was added again. An approved direction '
              'keeps its single slot in the budget.',
        'CANDIDATE' =>
          'This pass proposed $what that is already waiting for your decision, '
              'so nothing was added again. Decide the existing one first.',
        'REJECTED' =>
          'This pass proposed $what you already rejected, so nothing was added '
              'again. A rejected objective is only proposed afresh after the '
              'confirmed source changes.',
        _ =>
          'This pass proposed $what that is already on record for this '
              'confirmation, so nothing was added again.',
      };
    }
    return 'This pass proposed $what that are already on record for this '
        'confirmation, so nothing was added again.';
  }

  Future<void> _propose() async {
    setState(() {
      _proposing = true;
      _notice = null;
    });
    try {
      final result = await component.api.evaluate(
        assessmentId: _m2Id,
        expectedRevision: _revision,
        contextId: _contextId,
      );
      if (!result.ok) {
        final failure = result.failure!;
        if (isStaleSourceCode(failure.code)) {
          _stale(
            'The source changed before the proposal pass ran '
            '(${failure.code}). Re-read before proposing again.',
          );
          return;
        }
        // A refused candidate or a held execution is a result, not a crash:
        // the server's own sentence is shown and nothing is persisted.
        setState(() {
          _proposing = false;
          _notice = failure.message;
        });
        // A refused pass may still have spent its attempt. Re-read the
        // authoritative eligibility quietly, so a spent attempt hides the
        // control instead of inviting a second dispatch the route will refuse.
        await _load(quiet: true);
        return;
      }
      final evaluation = result.value!;
      // A reused response reports the already-persisted set; it did not run a
      // model and must not be presented as an update to anything.
      final reused = evaluation.execution?.reused ?? false;
      setState(() {
        _proposing = false;
        _proposals = evaluation.proposals;
        _duplicates = evaluation.duplicates;
        _lastRunExecution = evaluation.execution;
        _updatedProposalIds.clear();
        if (!reused) {
          _updatedProposalIds.addAll(
            evaluation.proposals.map((row) => row.proposalId),
          );
        }
        _decisions.removeWhere(
          (id, _) => !evaluation.proposals.any((row) => row.proposalId == id),
        );
        // A repeat is reported by the standing note under the list, not here.
        // Both would be the same sentence twice on one screen, and the standing
        // note is the one that survives the re-read below -- so the transient
        // slot stays empty and the reason is not lost when the notice fades.
        //
        // A *reused* pass is different: it returns the set already stored for
        // this confirmation, so the list genuinely does not move. Without a
        // sentence saying so, a click that worked reads exactly like a click
        // that did nothing -- which is what the owner reported after the
        // previous wording was removed along with the synthetic-run copy.
        _notice = evaluation.duplicates.isNotEmpty
            ? null
            : evaluation.isEmpty
            ? 'The governed pass completed but produced no research objective '
                  'for this confirmation. Nothing is shown rather than a '
                  'placeholder.'
            : reused
            ? 'This pass returned the objectives already stored for this '
                  'confirmation, so the list has not changed. Confirming a new '
                  'revision is what makes another pass possible.'
            : null;
      });
      // Re-read the stored rows and their per-proposal provenance. Without this
      // the browser keeps the evaluate envelope in memory and only a manual
      // Refresh reveals that the result came from a live TokenHarbour call.
      await _load(preserveLastRun: true, quiet: true);
    } on Object catch (error) {
      setState(() {
        _proposing = false;
        _notice = 'The proposal pass could not complete: $error';
      });
    }
  }

  /// Ticks or unticks one proposal. Never writes anything.
  ///
  /// Refuses to tick beyond the remaining approval budget: the server would
  /// refuse the excess, and a control that lets the owner build a selection it
  /// cannot submit is a control that lies about what will happen.
  void _toggleSelected(String proposalId) {
    setState(() {
      _notice = null;
      if (_selected.remove(proposalId)) return;
      if (_capacity.known && _selected.length >= _capacity.canApproveMore) {
        _notice =
            '${_capacity.canApproveMore} more objective(s) may be approved for '
            'this confirmation, and that many are already selected. Untick one '
            'before selecting another.';
        return;
      }
      _selected.add(proposalId);
    });
  }

  /// Records one decision and reports whether the server accepted it.
  ///
  /// The return value exists for [addSelected], which records several decisions
  /// in a row and must not claim they all succeeded: a stale source on the second
  /// proposal leaves the first recorded and the rest untouched, and the notice
  /// has to say so. Single-card callers ignore it.
  Future<bool> _decide(
    BdjObjectiveProposal proposal,
    String decision, {
    bool notifyParent = true,
  }) async {
    setState(() {
      _busyProposalId = proposal.proposalId;
      _notice = null;
    });
    try {
      final result = await component.api.decide(
        assessmentId: _m2Id,
        proposalId: proposal.proposalId,
        expectedRevision: _revision,
        contextId: _contextId,
        decision: decision,
      );
      if (!result.ok) {
        final failure = result.failure!;
        if (isStaleSourceCode(failure.code)) {
          _stale(
            'The source changed before your decision was recorded '
            '(${failure.code}). Re-read, then decide again.',
          );
          return false;
        }
        setState(() {
          _busyProposalId = null;
          _notice = failure.message;
        });
        return false;
      }
      final stored = result.value!;
      setState(() {
        _busyProposalId = null;
        _decisions[proposal.proposalId] = stored;
        _proposals = [
          for (final row in _proposals)
            row.proposalId == proposal.proposalId
                ? row.withReviewState(stored.reviewState)
                : row,
        ];
        _notice = stored.decisionCreated == false
            ? 'This decision was already recorded; the stored decision is shown.'
            : null;
      });
      // The decision is stored, so the assessment may have moved a stage. Tell
      // the owner; it re-reads the authoritative record rather than trusting a
      // local increment.
      if (notifyParent) component.onDecisionRecorded?.call();
      return true;
    } on Object catch (error) {
      setState(() {
        _busyProposalId = null;
        _notice = 'The decision could not be recorded: $error';
      });
      return false;
    }
  }

  /// Records the owner's admission that this objective's gap is worth researching.
  ///
  /// This is the step that was missing from the application. `T3-05` resolves an
  /// approved proposal only when an admission row exists, so without this
  /// control every approved objective stayed `APPROVED_NOT_ADMITTED` and Stage 3
  /// could never complete — which is what held the progress rail at Stage 3 and
  /// left Stage 4 reporting "Admission held".
  ///
  /// Derive-only by decision (2026-11-29): `objectiveId` is always omitted, so
  /// the server's policy decides which fixed construct the gap is admitted
  /// under. The owner's act here is the approve/reject judgement, not a
  /// construct selection. The server owns every remaining decision — it
  /// re-checks that the proposal is approved, that the source is still current
  /// and that the gap is survey-suitable; a refusal is reported here verbatim
  /// rather than being retried or worked around. The decision is re-read
  /// afterwards because the admission block is derived from the persisted
  /// record, not from this receipt.
  Future<void> _admit(BdjObjectiveProposal proposal) async {
    setState(() {
      _busyProposalId = proposal.proposalId;
      _notice = null;
    });
    try {
      final result = await component.api.admit(
        assessmentId: _m2Id,
        proposalId: proposal.proposalId,
        expectedRevision: _revision,
        contextId: _contextId,
        // Always null: derive-only. Sending a construct the owner did not choose
        // would attribute a decision to them that they never made.
        objectiveId: null,
      );
      if (!result.ok) {
        final failure = result.failure!;
        if (isStaleSourceCode(failure.code)) {
          _stale(
            'The source changed before your admission was recorded '
            '(${failure.code}). Re-read, then admit again.',
          );
          return;
        }
        setState(() {
          _busyProposalId = null;
          _notice = failure.message;
        });
        return;
      }
      final created = result.value?['admission_created'];
      await _load(quiet: true);
      if (!mounted) return;
      setState(() {
        _busyProposalId = null;
        _notice = created == false
            ? 'This objective was already admitted; the stored record is shown.'
            : null;
      });
      // Admission is what lets Stage 3 resolve, so the page must re-read the
      // authoritative verdict rather than assume the bar moved.
      component.onDecisionRecorded?.call();
    } on Object catch (error) {
      setState(() {
        _busyProposalId = null;
        _notice = 'The admission could not be recorded: $error';
      });
    }
  }

  /// Records APPROVED for every ticked proposal, one governed call at a time.
  ///
  /// Deliberately sequential and deliberately stoppable: each decision is its own
  /// append-only write with its own currentness check, so a batch is a series of
  /// independent records, not one transaction. If the server refuses one — the
  /// cap, a stale source, a conflicting decision — the rest are not attempted and
  /// the notice names how many were recorded, so the page never implies more was
  /// approved than the database holds.
  Future<void> addSelected() async {
    if (_addingSelected) return;
    final pending = [
      for (final proposal in _proposals)
        if (_selected.contains(proposal.proposalId) &&
            !proposal.reviewState.hasDecision)
          proposal,
    ];
    if (pending.isEmpty) return;

    // The cap is the server's, read from the list envelope. A selection larger
    // than the remaining budget is refused here rather than written partially,
    // because the decision route would refuse the excess anyway and the owner
    // should be told before anything is recorded.
    if (!_capacity.known) {
      setState(() {
        _notice =
            'The approval budget for this confirmation could not be read, so no '
            'selection can be submitted. Reload to read it again.';
      });
      return;
    }
    if (pending.length > _capacity.canApproveMore) {
      setState(() {
        _notice =
            '${_capacity.canApproveMore} more objective(s) may be approved for '
            'this confirmation and ${pending.length} are selected. Untick the '
            'extra ones, or reject them.';
      });
      return;
    }

    setState(() {
      _addingSelected = true;
      _notice = null;
    });
    var recorded = 0;
    String? refusal;
    try {
      for (final proposal in pending) {
        final ok = await _decide(proposal, 'APPROVED', notifyParent: false);
        if (!ok) {
          refusal = _notice;
          break;
        }
        recorded += 1;
      }
    } finally {
      if (mounted) {
        setState(() {
          _addingSelected = false;
          _selected.clear();
          if (recorded > 0 && refusal == null) {
            _notice = recorded == 1
                ? 'One objective was approved.'
                : '$recorded objectives were approved.';
          } else if (recorded > 0) {
            _notice =
                '$recorded objective(s) were approved, then the server refused '
                'the next one: ${refusal ?? 'see the message above'}';
          }
        });
      }
    }
    // One parent notification for the batch: the page re-reads the authoritative
    // record once, after the last write, instead of once per proposal.
    if (recorded > 0) component.onDecisionRecorded?.call();
  }

  /// The whole region while it is loading, stale or failed.
  ///
  /// The page's own cards still render beneath the state, so a read in flight
  /// never removes the entrepreneur's objective form from the page.
  Component _state(Component body) => section(classes: 's3o', [
    _shell([
      section(classes: 's3o-section', [body]),
      ...component.trailingSections,
    ], rail: component.railLead),
  ]);

  /// The reading column, plus the rail when there is one.
  ///
  /// A single helper so the three early-return states and the loaded page share
  /// one definition of the layout. `rail` empty means the shell collapses to the
  /// column alone rather than reserving an empty sticky strip.
  Component _shell(List<Component> main, {List<Component> rail = const []}) {
    if (rail.isEmpty) {
      return div(classes: 's3o-main', main);
    }
    return div(classes: 's3o-shell', [
      div(classes: 's3o-main', main),
      aside(classes: 's3o-rail', rail),
    ]);
  }

  @override
  Component build(BuildContext context) {
    if (_loading) {
      return _state(
        const p(
          attributes: {'role': 'status'},
          [Component.text('Reading persisted research objectives…')],
        ),
      );
    }
    if (_staleMessage != null) {
      return _state(
        EmptyState(
          title: 'The confirmed source is not current',
          body: _staleMessage!,
          // A missing context is the one case the owner can fix from here, and
          // only on an explicit click. Re-read stays available either way.
          action: div(classes: 'row-actions', [
            if (_contextMissing)
              ActionButton(
                _buildingContext
                    ? 'Building business context…'
                    : 'Build business context',
                onClick: _buildingContext
                    ? null
                    : () {
                        _buildContext();
                      },
              ),
            ActionButton(
              'Re-read',
              variant: 'ghost',
              onClick: _buildingContext
                  ? null
                  : () {
                      _load();
                    },
            ),
          ]),
        ),
      );
    }
    if (_error != null) {
      return _state(
        EmptyState(
          title: 'Research objectives could not be read',
          body: _error!,
          action: ActionButton(
            'Retry',
            onClick: () {
              _load();
            },
          ),
        ),
      );
    }

    // Partitioned once, in list order, so every count on this page comes from
    // the same three lists and cannot disagree with the cards below.
    final approved = <BdjObjectiveProposal>[];
    final rejected = <BdjObjectiveProposal>[];
    final awaiting = <BdjObjectiveProposal>[];
    for (final proposal in _proposals) {
      switch (proposal.reviewState) {
        case BdjReviewState.approved:
          approved.add(proposal);
        case BdjReviewState.rejected:
          rejected.add(proposal);
        case BdjReviewState.pending:
        case BdjReviewState.unrecognised:
          awaiting.add(proposal);
      }
    }

    // The card's ordinal (`A01`…) is its position in the persisted list, not its
    // position in a partition: a proposal that moves from awaiting to approved
    // keeps the number the reader already saw.
    final ordinal = <String, int>{
      for (var index = 0; index < _proposals.length; index++)
        _proposals[index].proposalId: index + 1,
    };

    final mostSuggested = _proposals
        .where((row) => row.recommendation.status.isSourceConfirmed)
        .length;
    final updatedCount = _proposals
        .where((row) => _updatedProposalIds.contains(row.proposalId))
        .length;

    return section(classes: 's3o', [
      // ------------------------------------------------------------ header
      div(classes: 's3o-head', [
        div(classes: 's3o-head__text', [
          // No eyebrow here. It read "Stage 3 · Business review", which is the
          // page heading immediately above this card in the same words — the
          // stage number is already on the stepper and in the breadcrumb. The
          // card's own title is "Research objectives", so the two levels are
          // page heading then section heading, with nothing repeated between.
          h2(classes: 's3o-title', [Component.text('Research objectives')]),
          p(classes: 's3o-sub', [
            Component.text(
              'Six objectives apply to every assessment. Anything beyond them '
              'is a proposal from the governed BDJ pass, and every proposal '
              'waits for your decision before it joins the research scope.',
            ),
          ]),
        ]),
        div(classes: 's3o-head__actions', [
          ActionButton(
            'Refresh saved view',
            variant: 'ghost',
            onClick: _proposing
                ? null
                : () {
                    // A refresh is a fresh read, not the latest LLM pass: drop
                    // the "updated by this pass" markers before re-reading.
                    _updatedProposalIds.clear();
                    _lastRunExecution = null;
                    _load(quiet: true);
                  },
          ),
        ]),
      ]),

      _shell(
        // ---------------------------------------------------------- main
        [
          if (updatedCount > 0) _noticeCard(updatedCount),
          if (_notice != null)
            div(classes: 'card card--flat', [
              p(classes: 'muted', [Component.text(_notice!)]),
            ]),
          if (_proposing)
            const p(
              attributes: {'role': 'status'},
              [
                Component.text(
                  'Running the governed proposal pass. This may reuse an '
                  'existing attempt rather than dispatching a new one…',
                ),
              ],
            ),

          // ------------------------------------------------- Section A
          _sectionA(),

          // ------------------------------------------------- Section B
          _sectionB(
            // In-scope = everything not rejected, in persisted order.
            inScope: [
              for (final proposal in _proposals)
                if (proposal.reviewState != BdjReviewState.rejected) proposal,
            ],
            ordinal: ordinal,
          ),

          // ------------------------------------------------- earlier record
          if (!_scope.history.isEmpty) _earlierObjectivesSection(),

          // ------------------------------------------------- history
          _historySection(rejected: rejected, ordinal: ordinal),

          ...component.trailingSections,
        ],
        // ------------------------------------------------------------- rail
        rail: [
          // The execution status first: it answers "is the work this page
          // depends on running?" before the reader asks about scope.
          ...component.railLead,
          _scopeRail(
            approved: approved.length,
            awaiting: awaiting.length,
            rejected: rejected.length,
            mostSuggested: mostSuggested,
          ),
          _contextCard(),
          // A third card used to sit here titled "Business review status",
          // carrying an objectives/decided/rejected/validation checklist. Every
          // count on it was already in the scope rail above, and its title
          // collided with the execution panel's — two different cards on one
          // page claiming to be the business review status (D-H01 / D-M07).
        ],
      ),
    ]);
  }

  /// Section A — the six fixed objectives.
  ///
  /// Read-only on purpose. The set is a property of the instrument, so offering
  /// a remove control here would promise something the server would refuse; the
  /// only decision Stage 3 takes is on the proposals in Section B.
  Component _sectionA() => section(classes: 's3o-section', [
    div(classes: 's3o-section__head', [
      div(classes: 's3o-section__text', [
        p(classes: 's3o-kicker', [Component.text('Section A · Required')]),
        h3(classes: 's3o-section__title', [
          Component.text('Fixed research objectives'),
        ]),
        p(classes: 's3o-section__help', [
          Component.text(
            'The same six objectives apply to every assessment. They are not '
            'removed or replaced here, and a proposal that cites one is bound '
            'to it.',
          ),
        ]),
      ]),
      StatusBadge(
        '${fixedResearchObjectives.length} included',
        tone: 'neutral',
      ),
    ]),
    div(classes: 's3o-grid', [
      for (final objective in fixedResearchObjectives) _fixedTile(objective),
    ]),
    p(classes: 's3o-foot', [
      Icon('verified', size: 'sm'),
      Component.text(
        'All six are included in every assessment. Inclusion does not '
        'establish measurement validity.',
      ),
    ]),
  ]);

  Component _fixedTile(FixedObjective objective) => div(classes: 's3o-tile', [
    div(classes: 's3o-tile__top', [
      span(classes: 's3o-tile__id', [Component.text(objective.id)]),
      span(
        classes: 's3o-tile__info',
        attributes: {'title': objective.describes},
        [Icon('info', size: 'sm')],
      ),
    ]),
    span(classes: 's3o-tile__label', [Component.text(objective.label)]),
    span(classes: 's3o-tile__meta', [Component.text('Required')]),
    p(classes: 's3o-tile__desc', [Component.text(objective.describes)]),
  ]);

  /// Section B — the additional objectives the governed pass proposed.
  ///
  /// Awaiting and approved proposals share the section because they share a
  /// meaning: both are in scope. Rejected ones are excluded and move to the
  /// history card, which is the only place a rejection is shown.
  ///
  /// The cards keep the persisted list order rather than grouping by decision.
  /// Grouping would renumber the reader's list on every approval — `A03` would
  /// jump above `A01` the moment `A01` was accepted — and the ordinal is the
  /// only stable handle a reader has on a proposal.
  Component _sectionB({
    required List<BdjObjectiveProposal> inScope,
    required Map<String, int> ordinal,
  }) {
    return section(classes: 's3o-section', [
      div(classes: 's3o-section__head', [
        div(classes: 's3o-section__text', [
          p(classes: 's3o-kicker', [Component.text('Section B · Optional')]),
          h3(classes: 's3o-section__title', [
            Component.text('Additional research objectives'),
          ]),
          p(classes: 's3o-section__help', [
            Component.text(
              'Proposed from the confirmed business context. Each one is a '
              'candidate: approving records your direction and does not '
              'authorise question generation.',
            ),
          ]),
        ]),
        StatusBadge('${_proposals.length} proposed', tone: 'neutral'),
      ]),

      if (_proposals.isEmpty && !_proposing)
        // "Empty" has more than one cause and the reader is owed the right one.
        // Under `bdj-objective-generation/2` the server no longer distinguishes
        // "never ran" from "ran and found no gap" — both report AVAILABLE,
        // because a spent pass is not a state that withholds anything. So the
        // copy must not claim either one; it says what is stored and what an
        // empty result means.
        div(classes: 's3o-empty', [
          Component.text(switch (_generation.reason) {
            BdjGenerationReason.available =>
              'No objective proposal is stored for this confirmation. A '
                  'governed pass may not have been run here, or it may have '
                  'returned no genuine information gap — zero is a complete '
                  'answer, so no example or placeholder objective is shown in '
                  'its place.',
            BdjGenerationReason.awaitingDecision =>
              'A generated objective is awaiting your decision, so no new pass '
                  'is offered until it is approved or rejected.',
            BdjGenerationReason.inProgress =>
              'A governed pass is running for this confirmation. No proposal is '
                  'stored yet, and the result will appear here when it returns.',
            BdjGenerationReason.capacityExhausted =>
              'Three additional objectives are already approved for this '
                  'confirmation, which is the maximum. Reject one to free a '
                  'slot before generating again.',
            BdjGenerationReason.attemptsExhausted =>
              'This confirmed source has used all three generation attempts its '
                  'run holds, so no further pass is offered. Approval capacity '
                  'is a separate limit and may still have room; a new confirmed '
                  'revision starts a fresh run.',
            _ =>
              'No proposal is stored for this confirmation, and this page has '
                  'not been told whether a pass may run here. Nothing is '
                  'inferred from the empty list.',
          }),
        ])
      else if (inScope.isEmpty)
        const div(classes: 's3o-empty', [
          Component.text(
            'Every proposal for this confirmation has been rejected. The '
            'rejected records are listed under read-only history below.',
          ),
        ])
      else
        for (final proposal in inScope)
          _proposalCard(
            proposal,
            _decisions[proposal.proposalId],
            ordinal: ordinal[proposal.proposalId] ?? 0,
          ),

      // A repeat the server refused to store. Shown as a standing note rather
      // than only as a transient notice: the list is shorter than the pass asked
      // for, and a reader arriving after the notice faded would otherwise read
      // the short list as "the pass found nothing".
      if (_duplicates.isNotEmpty)
        p(classes: 's3o-inline-note', [
          Icon('info', size: 'sm'),
          Component.text(_duplicateSentence(_duplicates)),
        ]),

      // Selection, for the owner who wants several objectives added rather than
      // one card at a time. It is a staging area in front of the same decision
      // route: nothing is written until the action is pressed, and each write is
      // its own governed call with its own currentness check.
      if (inScope.any((row) => row.reviewState == BdjReviewState.pending))
        div(classes: 's3o-select', [
          div(classes: 's3o-select__row', [
            ActionButton(
              _addingSelected
                  ? 'Adding selected…'
                  : _selected.isEmpty
                  ? 'Add selected objectives'
                  : 'Add ${_selected.length} selected '
                        'objective${_selected.length == 1 ? '' : 's'}',
              variant: 'primary',
              onClick: _addingSelected || _selected.isEmpty
                  ? null
                  : addSelected,
            ),
            p(classes: 's3o-select__meta', [
              Component.text(
                _capacity.known
                    ? '${_capacity.approved} of ${_capacity.approveCap} '
                          'additional objectives approved · '
                          '${_capacity.canApproveMore} still available'
                    : 'The approval budget could not be read, so selection is '
                          'not available.',
              ),
            ]),
          ]),
          p(classes: 's3o-section__help', [
            Component.text(
              'Ticking an objective stages it; nothing is recorded until you '
              'press the button. Approving records your direction only — '
              'question generation needs its own permission on Stage 4.',
            ),
          ]),
        ]),

      // The generation control belongs here, under the proposals it creates.
      // It used to be drawn in the page header and only while the server
      // reported no recorded attempt for this context, so it *disappeared*
      // once a pass had run — which reads as "the feature is gone" rather than
      // "the pass is spent". It is now always drawn and explains its own state,
      // and it never re-enables a spent attempt: the server stays the authority
      // on eligibility.
      div(classes: 's3o-generate', [
        ActionButton(
          _proposing
              ? 'Generating objectives…'
              : 'Generate research objectives',
          variant: 'secondary',
          // Two independent refusals, both from the server: the ledger decides
          // whether an attempt is still available, and the approval budget
          // decides whether a pass could produce anything approvable. A control
          // that ignored the second would spend the one attempt to return
          // nothing.
          onClick: _proposing || !_generation.canGenerate || _capacity.exhausted
              ? null
              : _propose,
        ),
        p(classes: 's3o-section__help', [
          Component.text(switch (_generation.reason) {
            BdjGenerationReason.available =>
              _capacity.known
                  ? 'A governed pass proposes up to ${_capacity.propose} '
                        'additional objective(s) for this confirmation. '
                        '${_capacity.approved} of ${_capacity.approveCap} '
                        'additional objectives are approved, so '
                        '${_capacity.canApproveMore} more can be added. Every '
                        'proposal waits for your decision before it joins the '
                        'research scope.'
                  : 'A governed pass proposes up to one additional objective, and '
                        'up to three may be approved for this confirmation. Every '
                        'proposal waits for your decision before it joins the '
                        'research scope.',
            // A pending decision is not a spent pass. The earlier contract had
            // no way to say this, so the control stayed disabled forever after
            // the first pass; the difference is the whole point of the change.
            BdjGenerationReason.awaitingDecision =>
              'A generated objective is awaiting your decision. Approve or '
                  'reject it and the control returns, as long as capacity '
                  'remains — three additional objectives may be approved for '
                  'this confirmation.',
            BdjGenerationReason.capacityExhausted =>
              'Three additional objectives are already approved for this '
                  'confirmation, which is the maximum. Reject one to free a '
                  'slot, or change the confirmed source.',
            BdjGenerationReason.attemptsExhausted =>
              'This confirmed source has used all three generation attempts its '
                  'run holds. Approval capacity is separate and may still '
                  'remain; a new confirmed revision starts a fresh run.',
            BdjGenerationReason.inProgress =>
              'A pass is recorded as in progress for this confirmation. The '
                  'control stays disabled until that attempt reaches a terminal '
                  'state.',
            _ =>
              'Whether a pass can run for this confirmation could not be '
                  'established, so the control stays disabled rather than '
                  'inviting an attempt the server would refuse.',
          }),
        ]),
      ]),

      if (inScope.any((row) => row.reviewState == BdjReviewState.approved))
        p(classes: 's3o-inline-note', [
          Icon('info', size: 'sm'),
          Component.text(
            'An approved objective is a research direction, not evidence of '
            'demand. Question generation needs its own permission on Stage 4.',
          ),
        ]),
    ]);
  }

  /// The record of objectives from earlier confirmations.
  ///
  /// A confirmed revision is a rebuild: the earlier set is not in force and does
  /// not count toward this confirmation's three approvals. It is still part of
  /// the assessment's record, and a page that showed only "0 proposed" would be
  /// indistinguishable from an assessment where nothing was ever proposed.
  ///
  /// Collapsed by default, like the rejected list: this is a record, not a task,
  /// so it must not occupy the working view — but its count stays visible in the
  /// summary line so its existence is never hidden.
  Component _earlierObjectivesSection() {
    final history = _scope.history;
    return details(classes: 's3o-section s3o-section--history', [
      summary(classes: 's3o-section__head', [
        div(classes: 's3o-section__text', [
          p(classes: 's3o-kicker', [Component.text('Read-only record')]),
          h3(classes: 's3o-section__title', [
            Component.text('Earlier objectives (${history.proposed})'),
          ]),
          p(classes: 's3o-section__help', [
            Component.text(
              'Proposed under an earlier confirmation of this assessment: '
              '${history.approved} approved, ${history.rejected} rejected. '
              'A confirmed revision is a rebuild, so none of these is in force '
              'here and none counts toward the three approvals available at '
              'this revision.',
            ),
          ]),
        ]),
        StatusBadge('Not in force', tone: 'neutral'),
      ]),
      for (final entry in history.objectives)
        div(classes: 's3o-prop', [
          div(classes: 's3o-prop__top', [
            StatusBadge(
              'Revision ${entry.originRevision ?? '?'}',
              tone: 'neutral',
            ),
            StatusBadge(
              switch (entry.reviewState) {
                BdjReviewState.approved => 'Approved then',
                BdjReviewState.rejected => 'Rejected then',
                BdjReviewState.pending => 'Never decided',
                BdjReviewState.unrecognised => 'State unreadable',
              },
              tone: switch (entry.reviewState) {
                BdjReviewState.approved => 'success',
                BdjReviewState.rejected => 'danger',
                _ => 'neutral',
              },
            ),
          ]),
          p([Component.text(entry.researchObjective ?? '')]),
        ]),
    ]);
  }

  /// The rejected objectives, read-only.
  ///
  /// Shown even when empty, because "nothing was rejected" is a fact a reader
  /// checking the scope needs, and an absent section reads as "not checked".
  Component _historySection({
    required List<BdjObjectiveProposal> rejected,
    required Map<String, int> ordinal,
  }) =>
      // Collapsed by default. Rejected objectives are a record, not a task, so
      // they must not occupy the working view; the count stays visible in the
      // summary line so their existence is never hidden. `details`/`summary`
      // give keyboard operation and expanded-state semantics for free.
      details(classes: 's3o-section s3o-section--history', [
        summary(classes: 's3o-section__head', [
          div(classes: 's3o-section__text', [
            p(classes: 's3o-kicker', [Component.text('Read-only history')]),
            h3(classes: 's3o-section__title', [
              Component.text('Rejected objectives (${rejected.length})'),
            ]),
            p(classes: 's3o-section__help', [
              Component.text(
                'Excluded from the current research scope and from Stage 4. A '
                'rejection is a persisted record; re-running the pass does not '
                'undo it.',
              ),
            ]),
          ]),
        ]),
        if (rejected.isEmpty)
          const div(classes: 's3o-empty', [
            Component.text(
              'No objective has been rejected for this confirmation.',
            ),
          ])
        else
          for (final proposal in rejected)
            _proposalCard(
              proposal,
              _decisions[proposal.proposalId],
              ordinal: ordinal[proposal.proposalId] ?? 0,
              readOnly: true,
            ),
      ]);

  /// The rail's scope summary.
  Component _scopeRail({
    required int approved,
    required int awaiting,
    required int rejected,
    required int mostSuggested,
  }) {
    final total = _proposals.length;
    final decided = approved + rejected;
    final selected = fixedResearchObjectives.length + approved;
    final share = total == 0 ? 0.0 : decided / total;

    return div([
      p(classes: 's3o-rail__label', [Component.text('Current research scope')]),
      div(classes: 's3o-rail__card', [
        h4(classes: 's3o-rail__title', [Component.text('Research summary')]),
        p(classes: 's3o-rail__hint', [
          Component.text('Counts are of persisted rows on this confirmation.'),
        ]),
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [Component.text('Fixed objectives')]),
          span(classes: 's3o-row__value', [
            Component.text('${fixedResearchObjectives.length} · permanent'),
          ]),
        ]),
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [
            Component.text('Additional proposed'),
          ]),
          span(classes: 's3o-row__value', [Component.text('$total')]),
        ]),
        // One row, one fact. "3 approved" and "3 of 6 used" were two rows saying
        // the same thing, which is how a reader came to add them together. The
        // cap belongs beside the count it bounds, not in a separate line.
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [
            Component.text('Additional approved'),
          ]),
          span(classes: 's3o-row__value', [
            Component.text(
              _capacity.known
                  ? '$approved of ${_capacity.approveCap}'
                  : '$approved',
            ),
          ]),
        ]),
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [
            Component.text('Awaiting decision'),
          ]),
          span(classes: 's3o-row__value', [Component.text('$awaiting')]),
        ]),
        // CP-CAP-01: capacity and review progress are two different facts and
        // are now stated as two rows. The meter below counts *decisions taken*,
        // so it reaches 100% as soon as every generated proposal is decided --
        // including when one of three slots is used. Reading that 100% as
        // "capacity exhausted" is the mistake these rows exist to prevent.
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [
            Component.text('Remaining approval capacity'),
          ]),
          span(classes: 's3o-row__value', [
            Component.text(
              _capacity.known ? '${_capacity.canApproveMore}' : 'unknown',
            ),
          ]),
        ]),
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [
            Component.text('Proposal review progress'),
          ]),
          span(classes: 's3o-row__value', [
            Component.text('$decided of $total decided'),
          ]),
        ]),
        div(classes: 's3o-row', [
          span(classes: 's3o-row__label', [Component.text('Capacity status')]),
          span(classes: 's3o-row__value', [
            Component.text(
              !_capacity.known
                  ? 'Unknown'
                  : _capacity.exhausted
                  ? 'Reached'
                  : 'Available',
            ),
          ]),
        ]),
        div(classes: 's3o-row s3o-row--muted', [
          span(classes: 's3o-row__label', [
            Component.text('Rejected · history'),
          ]),
          span(classes: 's3o-row__value', [Component.text('$rejected')]),
        ]),
        if (mostSuggested > 0)
          div(classes: 's3o-row s3o-row--muted', [
            span(classes: 's3o-row__label', [
              Component.text('Source-confirmed'),
            ]),
            span(classes: 's3o-row__value', [Component.text('$mostSuggested')]),
          ]),
        div(classes: 's3o-meter', [
          div(
            classes: 's3o-meter__track',
            attributes: {
              'role': 'img',
              'aria-label':
                  '${(share * 100).round()} percent of proposals decided',
            },
            [
              div(
                classes: 's3o-meter__fill',
                attributes: {
                  'style': 'width: ${(share * 100).toStringAsFixed(0)}%',
                },
                const [],
              ),
            ],
          ),
          div(classes: 's3o-meter__legend', [
            span([Component.text('$decided of $total decided')]),
            span([Component.text('${(share * 100).round()}%')]),
          ]),
        ]),
        div(classes: 's3o-total', [
          span(classes: 's3o-total__label', [
            Component.text('Objectives in scope'),
          ]),
          span(classes: 's3o-total__value', [Component.text('$selected')]),
        ]),
        // The total is a sum of two differently-bounded groups, and the reader
        // is owed that arithmetic. Without it "9" sits under "3 of 6" and reads
        // as a cap of nine, or as nine approved — neither of which is true.
        p(classes: 's3o-rail__hint', [
          Component.text(
            '${fixedResearchObjectives.length} fixed (permanent, not proposed '
            'here) + $approved additional approved. The limit of '
            '${_capacity.known ? _capacity.approveCap : 6} applies to the '
            'additional group only.',
          ),
        ]),
      ]),
      if (_scope.hasDisclosure) _priorScopeCard(),
    ]);
  }

  /// What became of the objectives approved against the previous confirmation.
  ///
  /// This exists because of a specific silence. When the confirmed source moved
  /// from revision 24 to 25, three approved objectives stopped being listed and
  /// nothing said whether they had been judged inapplicable or simply dropped.
  /// Both readings were available and the page supported neither.
  ///
  /// It is a disclosure and is labelled as one: nothing here is in scope, nothing
  /// here can be decided, and nothing here counts toward the approval limit. The
  /// server sends `carry_forward: DISABLED` and this card states it rather than
  /// leaving the reader to infer it from the absence of buttons.
  Component _priorScopeCard() => div([
    p(classes: 's3o-rail__label', [Component.text('Previous confirmation')]),
    div(classes: 's3o-rail__card', [
      h4(classes: 's3o-rail__title', [
        Component.text('Scope that was not carried forward'),
      ]),
      p(classes: 's3o-rail__hint', [
        Component.text(
          _scope.previousConfirmationRevision == null
              ? 'These objectives were approved against an earlier confirmation.'
              : 'Approved against revision '
                    '${_scope.previousConfirmationRevision}, before the current '
                    'confirmed source.',
        ),
      ]),
      for (final prior in _scope.previousApproved)
        div(classes: 's3o-prior', [
          p(classes: 's3o-prior__title', [
            Component.text(
              (prior.researchObjective ?? '').isEmpty
                  ? 'Objective ${prior.proposalId.substring(0, 8)}'
                  : prior.researchObjective!,
            ),
          ]),
          if (prior.applicability != null)
            p(classes: 's3o-prior__body', [
              Component.text(prior.applicability!.explanation),
            ]),
        ]),
      if (_scope.previousChangedItems.isNotEmpty)
        p(classes: 's3o-rail__hint', [
          Component.text(
            'Changed since then: ${_scope.previousChangedItems.join(', ')}.',
          ),
        ]),
      p(classes: 's3o-rail__hint', [
        Component.text(
          'Not in scope: these do not count toward the limit and cannot be '
          'decided here. Automatic carry-forward is switched off, so an '
          'objective is never promoted to the new confirmation without a new '
          'decision.',
        ),
      ]),
    ]),
  ]);

  /// The confirmed business context this review is bound to.
  ///
  /// Collapsed by default: it is provenance, not something the reader decides
  /// on. The identifiers are shown because a stale-source report names them, and
  /// a reader comparing the two needs to see the same values.
  Component _contextCard() => details(classes: 's3o-context', [
    summary([
      Component.text('View confirmed business context'),
      Icon('chevron_right', size: 'sm'),
    ]),
    div(classes: 's3o-context__body', [
      div(classes: 's3o-row', [
        span(classes: 's3o-row__label', [Component.text('M2 assessment')]),
        span(classes: 's3o-row__value', [Component.text(_m2Id)]),
      ]),
      div(classes: 's3o-row', [
        span(classes: 's3o-row__label', [Component.text('Revision')]),
        span(classes: 's3o-row__value', [Component.text('$_revision')]),
      ]),
      div(classes: 's3o-row', [
        span(classes: 's3o-row__label', [Component.text('Confirmation')]),
        span(classes: 's3o-row__value', [Component.text(_confirmationId)]),
      ]),
      div(classes: 's3o-row', [
        span(classes: 's3o-row__label', [Component.text('Context')]),
        span(classes: 's3o-row__value', [Component.text(_contextId)]),
      ]),
      p(classes: 's3o-note', [
        Component.text(
          'Objectives are only proposed from a context that is current for this '
          'confirmation. If either side moves, this page stops showing '
          'proposals until it is re-read.',
        ),
      ]),
    ]),
  ]);

  Component _noticeCard(int updatedCount) {
    // A simulated pass is not a governed LLM result, and the heading must not
    // call it one. This card used to lead with "Latest governed LLM result
    // updated N research objectives" for every execution mode, and only *added*
    // a provenance line when the mode was live — so a synthetic pass was
    // labelled nothing at all and read exactly like a real model run. The
    // heading now follows the mode, and the synthetic case states in words that
    // no model was called.
    final simulated = _lastRunExecution?.isSimulated == true;
    final plural = updatedCount == 1 ? '' : 's';
    return div(
      classes: 'card card--flat',
      attributes: const {'role': 'status', 'aria-live': 'polite'},
      [
        p([
          Component.text(
            simulated
                ? 'Latest pass updated $updatedCount research '
                      'objective$plural; the updated objective(s) are '
                      'highlighted below.'
                : 'Latest governed LLM result updated $updatedCount research '
                      'objective$plural; the updated objective(s) are '
                      'highlighted below.',
          ),
        ]),
        if (simulated)
          p(classes: 'muted', [
            const Component.text(
              'Simulated pass — no cloud model was called. The records below '
              'come from a synthetic run kept for verification, not from live '
              'model evidence.',
            ),
          ])
        else if (_lastRunExecution != null)
          p(classes: 'muted', [
            const Component.text(
              'Source: live model result from TokenHarbour, not synthetic data.',
            ),
          ]),
      ],
    );
  }

  /// Persisted provenance of an already-stored proposal.
  ///
  /// Read from the row itself, so a page that only *reads* proposals still says
  /// which model produced them. Returns nothing when the server did not report
  /// it — an absent fact is never replaced by a guess.
  Component? _provenanceLine(String proposalId) {
    final read = _readbacks[proposalId];
    if (read == null) return null;
    final parts = <String>[
      if (read.executionMode.isNotEmpty) 'Execution mode ${read.executionMode}',
      if (read.modelProvider != null) read.modelProvider!,
      if (read.modelRequested != null)
        read.modelRequested == read.modelReturned
            ? 'model ${read.modelRequested}'
            : 'requested ${read.modelRequested} · returned ${read.modelReturned ?? 'none'}',
      if (read.promptVersion != null) 'prompt ${read.promptVersion}',
      if (read.validationStatus.isNotEmpty)
        'validation ${read.validationStatus}',
    ];
    if (parts.isEmpty) return null;
    return p(classes: 'muted', [Component.text(parts.join(' · '))]);
  }

  /// One proposal, as a card in Section B or in the read-only history.
  ///
  /// The card leads with what the reader must judge — the objective and the
  /// decision it still needs — and folds the provenance behind a disclosure.
  /// Nothing is dropped: the gap, the source citations, the execution
  /// provenance and the admission block all remain, one click away. The
  /// admission *state* stays in the badge row when it exists, because
  /// "admitted" and "held" change what the reader can do next and must not need
  /// a disclosure to be seen.
  Component _proposalCard(
    BdjObjectiveProposal proposal,
    BdjObjectiveDecision? decision, {
    required int ordinal,
    bool readOnly = false,
  }) {
    final recommendation = proposal.recommendation;
    final busy = _busyProposalId == proposal.proposalId;
    final isDecided = proposal.reviewState.hasDecision;
    final admission = decision?.admission;
    final provenance = _provenanceLine(proposal.proposalId);
    final updated = _updatedProposalIds.contains(proposal.proposalId);

    return div(classes: 's3o-prop', [
      div(classes: 's3o-prop__top', [
        // A tick is offered only where a decision is still outstanding. A
        // decided card keeps its badge and its read-only statement, so the two
        // cannot disagree about whether the owner still has a choice here.
        if (!readOnly && proposal.reviewState == BdjReviewState.pending)
          label(classes: 's3o-prop__select', [
            input(
              attributes: {
                'type': 'checkbox',
                if (_selected.contains(proposal.proposalId)) 'checked': '',
                if (_addingSelected) 'disabled': '',
              },
              events: events(
                onChange: (_) => _toggleSelected(proposal.proposalId),
              ),
            ),
            span([Component.text('Select')]),
          ]),
        span(classes: 's3o-prop__id', [
          Component.text('A${ordinal.toString().padLeft(2, '0')}'),
        ]),
        StatusBadge(
          recommendation.status.isSourceConfirmed
              ? 'Most suggested'
              : recommendation.status == BdjRecommendationStatus.suggested
              ? 'Suggested'
              : 'Unrecognised status',
          tone: recommendation.status.isSourceConfirmed ? 'action' : 'neutral',
          dot: true,
        ),
        StatusBadge(
          switch (proposal.reviewState) {
            BdjReviewState.approved => 'Approved by you',
            BdjReviewState.rejected => 'Rejected by you',
            BdjReviewState.pending => 'Pending review',
            BdjReviewState.unrecognised => 'Review state unreadable',
          },
          tone: switch (proposal.reviewState) {
            BdjReviewState.approved => 'success',
            BdjReviewState.rejected => 'danger',
            BdjReviewState.pending => 'warning',
            BdjReviewState.unrecognised => 'neutral',
          },
        ),
        if (isDecided && admission != null)
          StatusBadge(
            switch (admission.state) {
              BdjAdmissionState.admitted => 'Admitted',
              BdjAdmissionState.held => 'Admission held',
              BdjAdmissionState.notAdmissible => 'Not admissible',
              BdjAdmissionState.unrecognised => 'Admission unreadable',
            },
            tone: switch (admission.state) {
              BdjAdmissionState.admitted => 'success',
              BdjAdmissionState.held => 'warning',
              BdjAdmissionState.notAdmissible => 'danger',
              BdjAdmissionState.unrecognised => 'neutral',
            },
            dot: true,
          ),
        if (updated) StatusBadge('Updated by latest LLM pass', tone: 'action'),
        // Applicability is a separate axis from the decision badges above, and
        // it is drawn only when it has something to say. A decided objective
        // that no longer matches its source is the case this exists for: the
        // decision stands, and the owner still needs to know the ground moved.
        if (proposal.applicability != null &&
            proposal.applicability!.needsAttention)
          StatusBadge(
            proposal.applicability!.badgeLabel,
            tone: proposal.applicability!.tone,
            dot: true,
          ),
      ]),
      h4(classes: 's3o-prop__title', [
        Component.text(recommendation.researchObjective),
      ]),
      // The subtitle names the objective's *kind*, nothing else.
      //
      // It used to read "An additional objective you approved", and it rendered
      // for every additional objective whatever its `review_state` — so a
      // candidate still awaiting a decision, and objectives the owner had
      // rejected, each carried a claim of approval the record did not support.
      //
      // It is now shown only while the decision is genuinely outstanding, and it
      // names the kind rather than the decision. Once decided, the badge above is
      // the only statement about the decision, and this line disappears so the
      // two can never disagree.
      if (proposal.reviewState == BdjReviewState.pending)
        p(classes: 's3o-prop__body', [
          Component.text('Additional to the mandatory research objectives'),
        ]),
      if (recommendation.reason.isNotEmpty)
        p(classes: 's3o-prop__body', [Component.text(recommendation.reason)]),

      // Why this objective is or is not current scope, in the owner's words
      // rather than a code. It sits on the card, not behind "Supporting
      // information", because a scope problem is the thing to read first.
      if (proposal.applicability != null &&
          proposal.applicability!.needsAttention)
        p(classes: 's3o-prop__body s3o-prop__scope', [
          Component.text(proposal.applicability!.explanation),
        ]),

      details(classes: 's3o-details', [
        summary([Component.text('Supporting information')]),
        div(classes: 's3o-details__body', [
          if (recommendation.problem != null)
            p(classes: 's3o-prop__body', [
              Component.text('Confirmed gap: ${recommendation.problem}'),
            ]),
          if (recommendation.sourceRefs.isNotEmpty)
            div(classes: 'chips', [
              for (final ref in recommendation.sourceRefs)
                span(
                  classes: 'chip',
                  attributes: {
                    'title':
                        'answer revision ${ref.answerRevisionId} · item version '
                        '${ref.itemVersionId}',
                  },
                  [Component.text(ref.shortLabel)],
                ),
            ])
          else
            p(classes: 's3o-prop__body', [
              Component.text(
                'No source reference: this is an exploratory objective, not a '
                'source-confirmed gap.',
              ),
            ]),
          if (!recommendation.isProperlySourced)
            p(classes: 's3o-prop__body', [
              Component.text(
                'This proposal claims a source-confirmed gap but does not carry '
                'both a problem statement and a source reference. Treat it as '
                'unverified.',
              ),
            ]),
          // Provenance of the stored row, so a reader can tell a live model
          // result from a simulated one without running anything.
          ?provenance,
          // Decision and admission are rendered as two separate facts.
          if (isDecided && admission != null)
            div(classes: 'card card--flat stack stack--xs', [
              p([Component.text(admission.summary)]),
              if (admission.pendingRequirement != null)
                p(classes: 'muted', [
                  Component.text(admission.pendingRequirement!),
                ]),
              p(classes: 'muted', [
                Component.text(
                  'Question generation: '
                  '${admission.qgExecution ? 'authorised' : 'not authorised'} · '
                  'Fielding: '
                  '${admission.fieldingAuthorized ? 'authorised' : 'not authorised'}',
                ),
              ]),
              // Three different things, named separately, because an owner
              // reading this card needs to know which of them is waiting on
              // them. Before this line the block was read as "approval was not
              // enough, do something else" — which is wrong under contract 2.1:
              // the approval is the authority, the admission is a separate axis,
              // and eligibility is a property of the objective's measurement.
              p(classes: 'muted', [
                Component.text(
                  'Three separate things. Your approval is the authority for '
                  'this objective (contract 2.1) and is not repeated later. '
                  'Admission is a second, independent record: a refusal here is '
                  'a policy result, not an unfinished step of yours. QG '
                  'eligibility — whether this objective can be turned into a '
                  'fixed-option question at all — is reported check by check on '
                  'Stage 4, next to the objective.',
                ),
              ]),
            ])
          else if (isDecided)
            p(classes: 's3o-prop__body', [
              Component.text(
                'The decision is recorded. Its admission state could not be read '
                'back, so no downstream authority is claimed.',
              ),
            ]),
        ]),
      ]),

      if (!isDecided && !readOnly)
        div(classes: 's3o-prop__actions', [
          ActionButton(
            'Reject',
            variant: 'ghost',
            onClick: busy
                ? null
                : () {
                    _decide(proposal, 'REJECTED');
                  },
          ),
          ActionButton(
            'Approve objective',
            // `accent` rather than `primary`: the page's primary pill is ink,
            // which reads as a neutral control beside a destructive Reject.
            // The affirmative action takes the theme's blue action token.
            variant: 'accent',
            onClick: busy
                ? null
                : () {
                    _decide(proposal, 'APPROVED');
                  },
          ),
        ]),
      // Admission is a separate record from approval, and it is the one Stage 3
      // needs. It was previously shown as a state with no way to produce it, so
      // an approved objective could never become operative. The control appears
      // only where it is meaningful: the objective is approved and the stored
      // admission is not ADMITTED.
      if (!readOnly &&
          isDecided &&
          decision?.decision == 'APPROVED' &&
          admission?.state != BdjAdmissionState.admitted)
        div(classes: 's3o-prop__actions', [
          // Derive-only by decision (2026-11-29). There is no objective picker:
          // admission is the owner's approve/reject judgement about whether the
          // gap is worth researching, and which fixed construct it binds is the
          // policy's decision, not a field the owner has to fill in before the
          // one button they came here to press.
          ActionButton(
            'Admit objective',
            variant: 'accent',
            onClick: busy ? null : () => _admit(proposal),
          ),
          p(classes: 'muted', [
            Component.text(
              'Admission records that the gap this objective cites is worth '
              'researching. It is a separate record from your approval, and '
              'Stage 3 cannot resolve the objective until it exists. The server '
              'derives which fixed research construct this gap is admitted '
              'under; when its policy derives none, the admission is recorded '
              'without one and stays ineligible for question generation rather '
              'than being bound to a construct you did not choose.',
            ),
          ]),
        ]),
      if (busy)
        const p(
          attributes: {'role': 'status'},
          [Component.text('Recording your decision…')],
        ),
    ]);
  }
}
