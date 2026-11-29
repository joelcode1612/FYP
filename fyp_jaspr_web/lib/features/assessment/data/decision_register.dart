/// Section 04's decision register, as the server composes it.
///
/// The report view used to build this section from two things it held itself:
/// the question register derived in Step 4 and an in-memory map of the
/// entrepreneur's clicks. It therefore printed *"these decisions are held in
/// this browser session. No endpoint persists them yet"* — which was false.
/// `m2_bdj_objective_proposals`, `m2_bdj_objective_admissions` and
/// `m2_qg_candidate_reviews` persist every one of them, and the server composes
/// them into `report-composition` section 04 with a register state and one item
/// per row at the authority it actually reached.
///
/// This model is the read side of that payload. It carries no derivation: the
/// state, the counts and each row's own status come from the server, so the
/// page cannot disagree with an export or an audit read about which decisions
/// exist.
///
/// Two properties matter for honesty and are enforced by the parser:
///
/// * **Nothing is upgraded.** [DecisionRegisterItem.state] is the row's stored
///   status verbatim — `APPROVED` for a proposal, `WORTH_RESEARCHING` for an
///   admission, `VALIDATED` for a candidate. A proposal the owner approved *for
///   review* is not rendered as an admitted research objective.
/// * **Historical is labelled, not hidden.** [DecisionRegister.isPresent] is
///   true only when a row exists at the confirmed revision this report
///   describes; [DecisionRegister.supersededCount] reports how many exist at
///   earlier revisions, so a reader sees the history without being told it
///   applies to this revision.
library;

/// One row of the register.
class DecisionRegisterItem {
  const DecisionRegisterItem({
    required this.kind,
    required this.kindLabel,
    required this.id,
    required this.label,
    required this.state,
    required this.detail,
    required this.objectiveId,
    required this.assessmentRevision,
  });

  /// `OBJECTIVE` | `OBJECTIVE_PROPOSAL` | `OBJECTIVE_ADMISSION` | `QUESTION`.
  final String kind;

  /// The server's own heading for [kind], so the page does not keep a second
  /// copy of the vocabulary.
  final String kindLabel;

  final String id;

  /// The objective text, the proposal's research objective, or the objective
  /// code. `null` when the row carries none.
  final String? label;

  /// The row's stored status. Never synthesised here.
  final String? state;

  /// Secondary status detail (recommendation, validation, policy disposition).
  final String? detail;

  final String? objectiveId;
  final int? assessmentRevision;

  /// True when the row is bound to the revision this report describes. The
  /// server only emits current rows today; the field is kept so a future
  /// historical row cannot be mistaken for a current one.
  bool get isCurrent => assessmentRevision != null;

  static DecisionRegisterItem fromJson(Map<String, dynamic> json) {
    final revision = json['assessment_revision'];
    return DecisionRegisterItem(
      kind: '${json['kind'] ?? ''}',
      kindLabel: '${json['kind_label'] ?? json['kind'] ?? ''}',
      id: '${json['id'] ?? ''}',
      label: json['label'] as String?,
      state: json['state'] as String?,
      detail: json['detail'] as String?,
      objectiveId: json['objective_id'] as String?,
      assessmentRevision: revision is num ? revision.toInt() : null,
    );
  }
}

/// The register state and the rows for one confirmed revision.
class DecisionRegister {
  const DecisionRegister({
    required this.contractVersion,
    required this.state,
    required this.m2ConfirmationRevision,
    required this.counts,
    required this.supersededCounts,
    required this.items,
  });

  /// `DECISION_REGISTER_PRESENT` — at least one row at the confirmed revision.
  static const present = 'DECISION_REGISTER_PRESENT';

  /// `DECISIONS_SUPERSEDED` — rows exist, but only at earlier revisions.
  static const superseded = 'DECISIONS_SUPERSEDED';

  /// `NO_DECISION_RECORDED` — nothing at this revision and nothing earlier.
  static const none = 'NO_DECISION_RECORDED';

  /// `NO_M2_LINK` — the assessment has no confirmed M2 research record.
  static const noLink = 'NO_M2_LINK';

  /// `DECISION_REGISTER_UNAVAILABLE` — the store could not be read. Distinct
  /// from [none]: an unreadable store is not an absence.
  static const unavailable = 'DECISION_REGISTER_UNAVAILABLE';

  /// `M2_REVISION_UNRESOLVED` — no current confirmed revision to bind to.
  static const revisionUnresolved = 'M2_REVISION_UNRESOLVED';

  final String contractVersion;
  final String state;

  /// The M2 revision the rows are bound to — the one this report describes.
  final int? m2ConfirmationRevision;

  /// Per-kind counts, kept apart: proposals, admissions, candidates and
  /// objectives are four different kinds of authority, so one total would let
  /// "3 items" stand for any mix of them.
  final Map<String, int> counts;

  /// Rows recorded before this revision. Counted, never rendered as current.
  final Map<String, int> supersededCounts;

  final List<DecisionRegisterItem> items;

  bool get isPresent => state == present;
  bool get isSuperseded => state == superseded;

  /// True when the store was read and held nothing, at any revision.
  bool get isEmpty => state == none;

  /// True when the report must not claim either way.
  bool get isUnestablished =>
      state == unavailable || state == revisionUnresolved;

  int get supersededCount =>
      supersededCounts.values.fold(0, (sum, value) => sum + value);

  int get proposals => counts['proposals'] ?? 0;
  int get proposalsApproved => counts['proposals_approved'] ?? 0;
  int get admissions => counts['admissions'] ?? 0;
  int get questions => counts['questions'] ?? 0;
  int get objectives => counts['objectives'] ?? 0;
  int get objectivesVerified => counts['objectives_verified'] ?? 0;

  static Map<String, int> _intMap(Object? raw) {
    if (raw is! Map) return const {};
    return {
      for (final entry in raw.entries)
        if (entry.value is num) '${entry.key}': (entry.value as num).toInt(),
    };
  }

  /// Parse the `decision_register` block plus the section's `items`.
  ///
  /// Returns `null` when the server did not send a register at all, which is
  /// what a section composed before this contract existed looks like. The view
  /// then keeps its older presentation rather than pretending to have read it.
  static DecisionRegister? fromSectionJson(
    Map<String, dynamic>? registerJson,
    List<dynamic> itemsJson,
  ) {
    if (registerJson == null) return null;
    final revision = registerJson['m2_confirmation_revision'];
    return DecisionRegister(
      contractVersion: '${registerJson['contract_version'] ?? ''}',
      state: '${registerJson['state'] ?? none}',
      m2ConfirmationRevision: revision is num ? revision.toInt() : null,
      counts: _intMap(registerJson['counts']),
      supersededCounts: _intMap(registerJson['superseded_counts']),
      items: [
        for (final entry in itemsJson)
          if (entry is Map)
            DecisionRegisterItem.fromJson(Map<String, dynamic>.from(entry)),
      ],
    );
  }
}
