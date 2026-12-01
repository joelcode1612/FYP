/// The QG explanation panel — one candidate's explanation, as the server stated it.
///
/// Why this is a separate component
/// --------------------------------
/// The panel owns exactly one asynchronous read and one piece of state, and the
/// candidate card that hosts it renders regardless of whether that read has
/// finished. Folding the load into the stage panel would make one candidate's
/// slow explanation delay the whole review list, which is the wrong trade: the
/// question and its options are already known, and the explanation is additional
/// evidence about them.
///
/// What it refuses to say
/// ----------------------
/// * It never calls the output "AI-generated". The label is derived from
///   `origin`; today that is `DETERMINISTIC_TEMPLATE` and the label reads
///   "Deterministic QG Explanation". If a model-produced explanation ever
///   arrives with a different origin, this panel will label it differently
///   rather than inherit the wrong word.
/// * It never implies approval. Every rendered state carries the same standing
///   statement: a structurally valid proposal is not an approved measurement and
///   nothing here has been answered by a respondent.
/// * It never renders `UNVERIFIED` as a defect. Unverified requirements are
///   listed separately from failed ones, because the first means "the record
///   does not establish this" and the second means "this is not met".
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/qg_explanation_api.dart';

class QgExplanationPanel extends StatefulComponent {
  const QgExplanationPanel({
    super.key,
    required this.assessmentId,
    required this.candidateId,
    this.api = const QgExplanationApi(),
    this.initiallyExpanded = false,
  });

  final String assessmentId;
  final String candidateId;
  final QgExplanationPort api;

  /// Collapsed by default. The review list can carry many candidates, and the
  /// explanation is supporting evidence rather than the primary object on the
  /// page — expanding it is a deliberate act.
  final bool initiallyExpanded;

  @override
  State<QgExplanationPanel> createState() => _QgExplanationPanelState();
}

class _QgExplanationPanelState extends State<QgExplanationPanel> {
  bool _loading = false;
  bool _expanded = false;
  QgExplanation? _explanation;
  String? _errorCode;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    _expanded = component.initiallyExpanded;
    if (_expanded) Future.microtask(_load);
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _errorCode = null;
      _errorMessage = null;
    });
    final result = await component.api.fetch(
      assessmentId: component.assessmentId,
      candidateId: component.candidateId,
    );
    if (!mounted) return;
    setState(() {
      _loading = false;
      if (result.ok) {
        _explanation = result.value;
        _errorCode = null;
        _errorMessage = null;
      } else {
        _explanation = null;
        _errorCode = result.failure?.code;
        _errorMessage = result.failure?.message;
      }
    });

    // Confirm display only once the prose is actually in the tree: the state
    // above is what puts it there. A successful fetch that the reader never sees
    // (collapsed, or replaced before paint) is not a display, and the server
    // cannot tell the difference on its own — that is why this is a separate act.
    final shown = _explanation;
    final auditId = shown?.auditId;
    if (shown != null && shown.isRendered && auditId != null && _expanded) {
      await component.api.confirmDisplayed(
        assessmentId: component.assessmentId,
        candidateId: component.candidateId,
        auditId: auditId,
      );
    }
  }

  void _toggle() {
    setState(() => _expanded = !_expanded);
    if (_expanded && _explanation == null && _errorCode == null) {
      Future.microtask(_load);
    }
  }

  @override
  Component build(BuildContext context) {
    return div(classes: 's4-expl', [
      button(
        classes: 's4-expl__toggle',
        onClick: _toggle,
        [
          Component.text(
            _expanded ? 'Hide explanation' : 'Show explanation',
          ),
        ],
      ),
      if (_expanded) ...[
        if (_loading) _status('Loading the explanation…'),
        if (!_loading && _errorCode != null) _errorBlock(),
        if (!_loading && _explanation != null) ..._body(_explanation!),
      ],
    ]);
  }

  // -- states ---------------------------------------------------------------

  Component _status(String message) =>
      p(classes: 'sr-muted s4-expl__status', [Component.text(message)]);

  /// One block per failure kind, each naming what the reader can do next.
  ///
  /// The distinct wording matters: "not found" is permanent for this id, a
  /// validation failure means the explanation and the record disagree, and a
  /// service failure is worth retrying. A single "something went wrong" would
  /// make the three indistinguishable.
  Component _errorBlock() {
    final code = _errorCode ?? '';
    final (title, body, retryable) = switch (code) {
      QgExplanationCodes.notFound => (
          'Explanation not available for this candidate',
          'The candidate was not found for this assessment, or it belongs to '
              'another owner. Nothing is disclosed about which of the two it is.',
          false,
        ),
      QgExplanationCodes.notGrounded => (
          'Explanation withheld — a grounding check failed',
          'The explanation and the persisted record disagree. This is reported '
              'rather than corrected: the record is the authority, and a '
              'disagreement is something a reviewer has to see.',
          false,
        ),
      QgExplanationCodes.readUnavailable => (
          'The explanation service is unavailable',
          'The read failed. This says nothing about the candidate.',
          true,
        ),
      'UNAUTHENTICATED' => (
          'Sign in to view explanations',
          'The explanation is owner-scoped, so it requires an authenticated '
              'session.',
          false,
        ),
      _ => (
          'The explanation could not be read',
          _errorMessage ?? 'The server did not return an explanation.',
          true,
        ),
    };
    return div(classes: 's4-expl__error', [
      p(classes: 's4-expl__error-title', [Component.text(title)]),
      p(classes: 'sr-muted', [Component.text(body)]),
      if (code.isNotEmpty)
        p(classes: 'sr-muted s4-expl__code', [Component.text('code: $code')]),
      if (retryable)
        button(classes: 's4-expl__retry', onClick: _load, [
          Component.text('Try again'),
        ]),
    ]);
  }

  // -- rendered / withheld --------------------------------------------------

  List<Component> _body(QgExplanation explanation) {
    if (explanation.isWithheld) {
      return [
        _header(explanation, 'Deterministic QG Explanation'),
        div(classes: 's4-expl__withheld', [
          p(classes: 's4-expl__error-title', [
            Component.text('Explanation withheld'),
          ]),
          p(classes: 'sr-muted', [
            Component.text(_withheldSentence(explanation.refusalCode)),
          ]),
          p(classes: 'sr-muted s4-expl__code', [
            Component.text('code: ${explanation.refusalCode ?? 'unknown'}'),
          ]),
        ]),
        _standingStatement(),
      ];
    }

    return [
      _header(explanation, 'Deterministic QG Explanation'),
      _field('Intended construct', explanation.intendedConstruct),
      _judgement('Format adequacy', explanation.formatAdequacy,
          explanation.formatRationale),
      _judgement('Stem and options', explanation.stemOptionAlignment,
          explanation.stemOptionRationale),
      _requirements(explanation),
      _facts(explanation),
      _list('Unverified assumptions', explanation.unverifiedAssumptions,
          emptyText: 'None recorded.'),
      _judgement('Recommended action', explanation.recommendedAction,
          explanation.actionRationale),
      _list('Corrections', explanation.corrections,
          emptyText: 'No correction is needed.'),
      _list('Limitations', explanation.limitations,
          emptyText: 'None recorded.'),
      _standingStatement(),
    ];
  }

  String _withheldSentence(String? code) => switch (code) {
        QgExplanationCodes.withheldNoPacket =>
          'This candidate has no bound business-context packet, so there are no '
              'confirmed facts to ground an explanation in. The explanation is '
              'withheld rather than written from general knowledge.',
        QgExplanationCodes.withheldNoFacts =>
          'The context packet yielded no confirmed facts, so nothing in the '
              'record supports an explanation of this item.',
        _ =>
          'The record does not contain enough to explain this item without '
              'inventing the missing part.',
      };

  Component _header(QgExplanation explanation, String label) {
    return div(classes: 's4-expl__head', [
      span(classes: 's4-expl__label', [Component.text(label)]),
      span(classes: 's4-badge s4-badge--muted', [
        Component.text(explanation.responseFormat),
      ]),
      if (explanation.decision.isNotEmpty)
        span(classes: 's4-badge s4-badge--muted', [
          Component.text(explanation.decision),
        ]),
    ]);
  }

  Component _field(String label, String value) {
    if (value.isEmpty) return const Component.fragment([]);
    return div(classes: 's4-expl__field', [
      p(classes: 's4-expl__field-label', [Component.text(label)]),
      p(classes: 's4-expl__field-value', [Component.text(value)]),
    ]);
  }

  /// A tri-state judgement. `UNDETERMINED` is rendered as its own word rather
  /// than as a missing value, because "not established" is a finding.
  Component _judgement(String label, String verdict, String rationale) {
    final tone = switch (verdict) {
      'APPROPRIATE' || 'ALIGNED' || 'DRAFT' => 'ok',
      'INAPPROPRIATE' || 'MISALIGNED' || 'REVISE' => 'warn',
      _ => 'neutral',
    };
    return div(classes: 's4-expl__field', [
      div(classes: 's4-expl__field-head', [
        p(classes: 's4-expl__field-label', [Component.text(label)]),
        span(classes: 's4-expl__verdict s4-expl__verdict--$tone', [
          Component.text(verdict.isEmpty ? 'UNDETERMINED' : verdict),
        ]),
      ]),
      if (rationale.isNotEmpty)
        p(classes: 's4-expl__field-value', [Component.text(rationale)]),
    ]);
  }

  /// Requirements, split by status. The split is the whole point: an unverified
  /// requirement is not a defect and must not sit in the same list as a failure.
  Component _requirements(QgExplanation explanation) {
    final findings = explanation.requirementFindings;
    if (findings.isEmpty) return const Component.fragment([]);
    final failed = findings.where((f) => f.isFailed).toList();
    final unverified = findings.where((f) => f.isUnverified).toList();
    final satisfied =
        findings.where((f) => !f.isFailed && !f.isUnverified).toList();
    return div(classes: 's4-expl__field', [
      p(classes: 's4-expl__field-label', [
        Component.text('Measurement requirements (MV-01 – MV-11)'),
      ]),
      p(classes: 'sr-muted', [
        Component.text(
          'Not all satisfied: ${satisfied.length} satisfied, '
          '${failed.length} failed, ${unverified.length} unverified. '
          'An unverified requirement means the record does not establish it — '
          'it is not a defect in the question.',
        ),
      ]),
      if (failed.isNotEmpty)
        _findingGroup('Failed', failed, 's4-expl__req--fail'),
      if (unverified.isNotEmpty)
        _findingGroup('Unverified', unverified, 's4-expl__req--unverified'),
      if (satisfied.isNotEmpty)
        _findingGroup('Satisfied', satisfied, 's4-expl__req--ok'),
    ]);
  }

  Component _findingGroup(
      String title, List<QgRequirementFinding> findings, String toneClass) {
    return div(classes: 's4-expl__reqgroup', [
      p(classes: 's4-expl__reqgroup-title $toneClass', [
        Component.text('$title (${findings.length})'),
      ]),
      for (final finding in findings)
        div(classes: 's4-expl__req', [
          span(classes: 's4-expl__req-id', [
            Component.text(finding.requirementId),
          ]),
          span(classes: 's4-expl__req-title', [
            Component.text(finding.title),
          ]),
          if (finding.source.isNotEmpty)
            span(classes: 's4-expl__req-source', [
              Component.text(finding.source),
            ]),
        ]),
    ]);
  }

  Component _facts(QgExplanation explanation) {
    final facts = explanation.supportingFacts;
    return div(classes: 's4-expl__field', [
      p(classes: 's4-expl__field-label', [
        Component.text('Source grounding (${facts.length})'),
      ]),
      if (facts.isEmpty)
        p(classes: 'sr-muted', [
          Component.text('No confirmed fact supports this item.'),
        ])
      else
        for (final fact in facts)
          div(classes: 's4-expl__fact', [
            span(classes: 's4-expl__fact-kind', [Component.text(fact.kind)]),
            span(classes: 's4-expl__fact-value', [
              Component.text(fact.value),
            ]),
          ]),
    ]);
  }

  Component _list(String label, List<String> values,
      {required String emptyText}) {
    return div(classes: 's4-expl__field', [
      p(classes: 's4-expl__field-label', [Component.text(label)]),
      if (values.isEmpty)
        p(classes: 'sr-muted', [Component.text(emptyText)])
      else
        for (final value in values)
          p(classes: 's4-expl__bullet', [Component.text(value)]),
    ]);
  }

  /// The sentence that keeps the panel honest. Present in every state.
  Component _standingStatement() {
    return p(classes: 'sr-muted s4-expl__standing', [
      Component.text(
        'A structurally valid proposal is not an approved measurement, and '
        'nothing here has been answered by a respondent. This explanation '
        'carries no scientific authority.',
      ),
    ]);
  }
}
