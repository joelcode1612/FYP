import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_report.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/business_description.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/chart_spec.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/chart_preview.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/explanation_candidate.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/measurement_chart_preview.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/q01_synthetic_preview.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/question_charts.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/report_composition.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_measurement.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_next_actions.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/synthetic_preview_gate.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/chart_spec_view.dart';
import 'package:sitewise_jaspr_web/features/recommendations/data/full_analysis_actions.dart';

/// Summary phrase used for a question distribution; tied maxima stay tied.
String tieSafeLeadingAnswerSummary(ChartSpecModel? spec) {
  if (spec == null || spec.options.isEmpty) return '';
  final highest = spec.options.map((entry) => entry.count).reduce(
      (left, right) => left > right ? left : right);
  final leaders = spec.options.where((entry) => entry.count == highest).toList();
  if (leaders.length > 1) {
    return ' · tied highest count: ${leaders.map((entry) => entry.displayLabel).join(', ')}';
  }
  return ' · highest count: ${leaders.single.displayLabel}';
}

/// Step 5 — the assembled assessment report, laid out as the supplied
/// `SiteWise_Final_Report.html` document: a numbered section index, a sticky
/// jump bar, KPI strip, then one card per section.
///
/// **Nothing here is invented.** Every figure comes from the report payload
/// (`GET /api/v1/assessments/{id}/report`), from the persisted assessment
/// record, or from the decisions the entrepreneur made in Step 4. Where the
/// payload marks a section unavailable, the section renders the server's own
/// reason instead of a placeholder number — which is exactly what the source
/// document's "no admitted results" states are for.
///
/// The Step-4 decisions are **session-only** (no endpoint persists them yet),
/// so the decision register is labelled as such rather than presented as a
/// stored history.
final class AssessmentReportView extends StatelessComponent {
  final AssessmentReportPayload report;
  final AssessmentRecord record;

  /// The question register derived in Step 4, reused here so the report and
  /// the review step can never disagree about which questions exist.
  final List<({String id, String question, String group})> register;

  /// `id → 'approve' | 'reject'`, from this session only.
  final Map<String, String> decisions;

  /// Label/value pairs for the declared business (Step 2 answers, formatted).
  final List<(String, String)> scope;

  /// The research objective shown in Step 4.
  final String objective;

  /// Questions the entrepreneur added themselves in Step 4.
  final List<String> extraQuestions;

  /// Admitted `chart-spec/1` for the R03 questionnaire section.
  ///
  /// `null` in V1: no adopted report-admission adapter exists, so the backend
  /// cannot produce an admitted spec. The section then renders its held state
  /// instead of a chart. A spec that is not `RENDERABLE` is also refused here,
  /// so a caller cannot smuggle a withheld measurement into the report.
  final ChartSpecModel? chartSpec;

  /// Development-only synthetic Q01 demonstration, rendered inside this same
  /// report beside R03.
  ///
  /// `null` in every production build: the caller supplies it only when the
  /// development gate is open. It is deliberately a **separate** parameter from
  /// [chartSpec] so the two can never be confused — [chartSpec] is the
  /// admitted-measurement path and is gated on `isReportAdmissible`, while this
  /// one is a demonstration and is gated on `isSyntheticPreview`. Neither can
  /// satisfy the other's check.
  final Q01SyntheticPreview? q01Preview;

  /// Development-only diagnostic readback of a **real** EE-01 measurement,
  /// rendered in the same R03 questionnaire section as the held notice.
  ///
  /// `null` in every production build, and `null` whenever the fixture is not a
  /// held, non-disclosing payload. It is a third, separate parameter on purpose:
  /// [chartSpec] is the admitted path, [q01Preview] is a synthetic
  /// demonstration, and this one is a measured-but-withheld readback. None can
  /// satisfy another's gate, so a withheld measurement can never be mistaken
  /// for an admitted finding.
  ///
  /// Supplying it is not enough for it to be drawn — see [_boundMeasurement].
  final MeasurementChartPreview? measurementChart;

  /// Development-only synthetic chart previews for the measured slots.
  ///
  /// `null` in every production build. Supplied only when the caller's synthetic
  /// gate is open **and** the server answered the preview endpoint for this
  /// campaign — the server enforces its own module switch and per-run developer
  /// grant, so this parameter can widen what is *drawn* but never what is
  /// *authorized*. Every spec here is `SYNTHETIC_PREVIEW_ONLY` with a `HELD`
  /// admission block; [ChartPreviewSlot.isDrawable] refuses anything else, so a
  /// withheld spec cannot be drawn by passing it.
  final ChartPreviewBundle? chartPreviews;

  /// The fixed-question register for this section: thirteen rows in instrument
  /// order, each carrying its own measurement state.
  ///
  /// `null` when the register could not be read, in which case the section
  /// keeps its older, coarser presentation. When present it supersedes
  /// [chartPreviews] — the register contains the same measured slots plus the
  /// questions that were never measured, and drawing both would print two
  /// denominators for one question.
  ///
  /// Supplying it does not authorise a chart. A row is drawn only when the
  /// backend said `MEASURED` **and** attached a spec whose render state
  /// discloses counts; every other row renders its own refusal sentence. The
  /// admission block on every row stays `HELD`, so nothing here becomes a
  /// finding.
  final QuestionCharts? questionCharts;
  final VoidCallback? onRefreshReport;
  final VoidCallback? onPrepareObjectiveExplanation;
  final String? objectiveExecutionMessage;

  /// The server-rendered explanation for the questionnaire item in this section.
  ///
  /// `null` in V1's production path: every Q01–Q13 item is instrument-gated, so
  /// no explanation is admitted. When supplied, only a *withheld* explanation is
  /// drawn here — it discloses no figure, so it is safe in a production report.
  /// A substantive but unadmitted explanation renders nothing at all; see
  /// [ExplanationPanel.isRenderable]. The backend decides the prose; this page
  /// only places it beneath the chart it explains.
  final ExplanationPanel? explanation;

  /// Dev-only explanation cards for the isolated synthetic preview.
  ///
  /// A production build compiles the gate to false, so this list can never be
  /// drawn by the ordinary report. It exists so the same card component can be
  /// exercised with deterministic, mocked-AI and fallback wording without
  /// changing A10 or persisting an admitted row.
  final List<ExplanationPanel> syntheticExplanations;

  /// The confirmed business description bound to this assessment (RP-13).
  ///
  /// `null` when the caller could not read it. A non-null value with
  /// [BusinessDescription.isAvailable] replaces the Step-2 draft rows in section
  /// 02, because a confirmed declaration is a better source than the workspace
  /// input it was built from. A non-null value with
  /// [BusinessDescription.isNotYetConfirmed] renders an explicit "not yet
  /// confirmed" state instead of a blank card.
  final BusinessDescription? businessDescription;

  /// The measurement readback, but only when it belongs to **this** record.
  ///
  /// A measurement card names a campaign, a policy, a funnel and a chart
  /// identity. Drawing it under another assessment's heading would attribute
  /// one assessment's measurement to another, which is the exact error the
  /// report must never make. So the binding is enforced here rather than
  /// trusted from the caller:
  ///
  /// * the provenance must name this assessment, and
  /// * the chart's own `campaign_id` must be the campaign the provenance names.
  ///
  /// A caller that hands over the wrong assessment's readback gets nothing
  /// rendered — not a warning, because a warning would still confirm that some
  /// other measurement exists.
  MeasurementChartPreview? get _boundMeasurement {
    final preview = measurementChart;
    if (preview == null) return null;
    if (preview.provenance.assessmentId != record.assessmentId) return null;
    if (preview.chart.campaignId != preview.provenance.campaignId) return null;
    return preview;
  }

  /// The EE-01 measurement association, but only when the payload it arrived in
  /// is **this** record's report.
  ///
  /// [report] is supplied by the caller, so it could in principle describe a
  /// different assessment. Section 05 attributes a cohort, a campaign and a
  /// hold reason to the assessment above it, so the identity is checked here
  /// rather than trusted — the same rule [_boundMeasurement] applies to a
  /// chart. An empty payload id is tolerated because a report assembled by an
  /// older server does not carry one; a *different* id is not.
  ReportMeasurement? get _boundAssociation {
    final association = report.measurement;
    if (association == null) return null;
    final payloadId = report.assessmentId;
    if (payloadId.isNotEmpty && payloadId != record.assessmentId) return null;
    return association;
  }

  /// What authority this document carries.
  ///
  /// Derived only from backend facts — the assessment payload's
  /// `report_access` block and the composition's own `admission` block. The
  /// view never decides admission; it reports the decision the server made,
  /// and treats every ambiguous answer as a draft.
  ReportAuthority get _authority => ReportAuthority.derive(
    pageAccessible: record.reportPageAccessible,
    payloadReleaseAuthorized: record.reportReleaseAuthorized,
    composition: composition,
  );

  /// Where Back goes. The report is reached from the entry page and from the
  /// step-5 checkpoint, so the caller names the destination rather than the
  /// document assuming one.
  final String backLabel;
  final VoidCallback onBack;

  /// Where Back goes when the caller can name a route.
  ///
  /// The in-place report lives inside the workspace and returns by clearing its
  /// own state, so it passes `null`. The standalone route has no state to clear
  /// — it is addressed by `?assessment=` and would simply re-resolve the same
  /// record — so it passes a location and the control renders as a real link.
  /// A callback that silently failed to navigate would leave the reader on a
  /// page whose only exit does nothing.
  final String? backHref;

  const AssessmentReportView({
    super.key,
    required this.report,
    required this.record,
    required this.register,
    required this.decisions,
    required this.scope,
    required this.objective,
    required this.extraQuestions,
    this.chartSpec,
    this.q01Preview,
    this.measurementChart,
    this.chartPreviews,
    this.questionCharts,
    this.onRefreshReport,
    this.onPrepareObjectiveExplanation,
    this.objectiveExecutionMessage,
    this.businessDescription,
    this.explanation,
    this.composition,
    this.syntheticExplanations = const [],
    this.backLabel = 'Back',
    this.backHref,
    required this.onBack,
  });

  /// The backend's own nine-section composition, or `null` when it could not
  /// be read.
  ///
  /// It is the authority on section availability and on the A10 state behind
  /// each section. When it is absent the view still renders — it keeps its own
  /// ordering and the payload-derived coverage — but section 08 says the
  /// composition could not be read rather than presenting its own guess as the
  /// backend's answer.
  final ReportComposition? composition;

  /// Section id, index, title, one-line purpose. The nav and the sections read
  /// the same list, so a section can never exist without a jump target.
  ///
  /// Seven presentation sections, in reading order. This numbering is the
  /// document's own: it is **not** the backend's section identity. The
  /// composition still arrives keyed by the server's `01`–`09` contract, and
  /// [_bodyFor] maps those onto these seven — so `03` here is the location
  /// section while the backend's `03` is the findings section, and the two must
  /// never be confused. Backend identities are preserved untouched in
  /// [ReportComposition] and in the provenance disclosure.
  static const List<(String, String, String, String)> _sections = [
    (
      'asw-rpt-overview',
      '01',
      'Assessment Overview',
      'What this report covers and what it can safely conclude.',
    ),
    (
      'asw-rpt-business',
      '02',
      'Business Description',
      'The business you confirmed, at the version this report used.',
    ),
    (
      'asw-rpt-evidence',
      '03',
      'Location and Business Environment',
      'Measured location evidence, the requirement checks and the model output.',
    ),
    (
      'asw-rpt-customer-research',
      '04',
      'Customer Research Overview',
      'Questionnaire scope, research objectives and participation evidence.',
    ),
    (
      'asw-rpt-questionnaire',
      '05',
      'Customer Questionnaire Findings',
      'The released questionnaire, question by question, as measured.',
    ),
    (
      'asw-rpt-summary',
      '06',
      'Research Summary and Recommendations',
      'What the verified results support, and what to consider next.',
    ),
    (
      'asw-rpt-methodology',
      '07',
      'Methodology and Limitations',
      'Sources, coverage, versions and what this report may not claim.',
    ),
  ];

  @override
  Component build(BuildContext context) {
    return div(classes: 'asw-rpt asw-rpt--reference', [
      link(
        rel: 'stylesheet',
        href: '/sitewise_assessment_report.css?v=20261207',
      ),
      aside(
        classes: 'asw-rpt__rail',
        attributes: const {'aria-label': 'Report contents'},
        [
          div(classes: 'asw-rpt__brand', [
            span(classes: 'asw-rpt__brandmark', [Component.text('S')]),
            div([
              strong([Component.text('SiteWise')]),
              small([Component.text('ASSESSMENT REPORT')]),
            ]),
          ]),
          _jumpBar(),
          p(classes: 'asw-rpt__railfoot', [
            Component.text(
              'Evidence and sources remain attached to each section. ${_authority.label}.',
            ),
          ]),
        ],
      ),
      div(classes: 'asw-rpt__document', [
        _toolbar(),
        _cover(),
        _demonstrationDisclosure(),
        _authorityBanner(),
        for (final (id, index, title, purpose) in _sections)
          _section(id, index, title, purpose, _bodyFor(id)),
        _nextActions(),
        _actions(),
      ]),
    ]);
  }

  // ------------------------------------------------------------------ chrome

  Component _cover() => header(classes: 'asw-rpt__cover', [
    p(classes: 'asw-rpt__eyebrow', [
      Component.text('SiteWise · AI-assisted decision support'),
    ]),
    h1([Component.text('Business Demand Suitability Report')]),
    p(classes: 'asw-rpt__coverintro', [
      Component.text(
        'Business context, location evidence and customer research in one traceable assessment.',
      ),
    ]),
    dl(classes: 'asw-rpt__covermeta', [
      _def('Assessment', record.assessmentId),
      _def('Assessment location', record.property?.title ?? record.propertyId),
      _def('Report status', _authority.label),
    ]),
  ]);

  /// The report's single demonstration disclosure.
  ///
  /// Stated once, at the header, and nowhere else. Every question card, chart
  /// caption, finding and AI interpretation used to repeat its own version of
  /// this sentence, which made a business report read like a test log. The
  /// consolidation is presentation only: it removes repetition, not meaning.
  /// A reader who stops after the header still knows the responses are
  /// simulated, so nothing below is presented as collected customer evidence.
  Component _demonstrationDisclosure() => div(classes: 'asw-rpt__disclosure', [
    p(classes: 'asw-rpt__disclosuretitle', [
      Component.text('Demonstration Report'),
    ]),
    p(classes: 'asw-rpt__disclosurebody', [
      Component.text(
        'This report demonstrates SiteWise\u2019s customer research analysis '
        'and decision-support capabilities using simulated customer responses.',
      ),
    ]),
    p(classes: 'asw-rpt__disclosurenote', [
      Component.text(
        'Question-level interpretations are presented in reader-friendly form; '
        'the original validated responses are retained unchanged for audit.',
      ),
    ]),
  ]);

  Component _toolbar() {
    final generated = _date(report.generatedAt);
    return div(classes: 'asw-rpt__bar', [
      // The destination is the caller's to name: this document is reached both
      // from inside the workspace (back to the checkpoint) and from its own
      // route (back to the reports directory). A hardcoded "workspace" told a
      // reader on the standalone route to go somewhere they had never been.
      if (backHref != null)
        AppLink(
          to: backHref!,
          classes: 'asw-rpt__backlink',
          children: [Component.text('← $backLabel')],
        )
      else
        button(
          classes: 'asw-rpt__backlink',
          attributes: const {'type': 'button'},
          events: events(onClick: onBack),
          [Component.text('← $backLabel')],
        ),
      div(classes: 'asw-rpt__docid', [
        span(classes: 'asw-rpt__docmark', [Component.text('S')]),
        span(classes: 'asw-rpt__docname', [
          Component.text('Sitewise · Assessment report'),
        ]),
      ]),
      div(classes: 'asw-rpt__barleft', [
        // The authority pill leads: a reader must know whether they are looking
        // at a draft or a released document before reading a single figure.
        Pill(_authority.label, tone: _authority.tone),
        span(classes: 'asw-rpt__stamp', [
          Component.text('Report assembled $generated'),
        ]),
        Pill(
          record.isCompleted ? 'Assessment complete' : 'Assessment in progress',
          tone: record.isCompleted ? 'success' : 'warning',
        ),
        Pill(_preferencesChipLabel, tone: 'neutral'),
      ]),
      div(classes: 'asw-rpt__barright', [
        ActionButton(
          'Print / Save PDF',
          variant: 'secondary',
          icon: 'print',
          onClick: printPage,
        ),
      ]),
    ]);
  }

  /// The one-paragraph statement of what this document is, and the backend
  /// facts that decided it.
  ///
  /// This is deliberately not a dismissible notice. The report is rebuilt on
  /// every read, so its authority can change between two visits; a reader who
  /// dismissed the banner would never learn that the second visit was a
  /// different document. The technical disclosure is present but collapsed,
  /// because the governing contract ids are evidence for an auditor, not
  /// reading matter for an entrepreneur.
  Component _authorityBanner() {
    final authority = _authority;
    final toneClass = switch (authority.tone) {
      'success' => 'is-released',
      'danger' => 'is-contradictory',
      'warning' => 'is-warning',
      _ => 'is-draft',
    };
    return div(classes: 'asw-rpt__authority $toneClass', [
      div(classes: 'asw-rpt__authorityhead', [
        span(classes: 'asw-rpt__authoritylabel', [
          Component.text(authority.label),
        ]),
      ]),
      p(classes: 'asw-rpt__authoritybody', [Component.text(authority.summary)]),
      if (authority.technical.isNotEmpty)
        details(classes: 'asw-rpt__authoritydetail', [
          summary(classes: 'asw-rpt__authoritysummary', [
            Component.text('How this status was decided'),
          ]),
          dl(classes: 'asw-rpt__authorityfacts', [
            for (final entry in authority.technical.entries) ...[
              dt([Component.text(entry.key)]),
              dd([Component.text(entry.value)]),
            ],
          ]),
        ]),
    ]);
  }

  /// The jump bar for the whole document: one chip per section, in order.
  ///
  /// Every section is listed. A chip that scrolls to a section which is not
  /// drawn would be a dead control, so the two lists are the same [_sections]
  /// constant and cannot drift apart.
  Component _jumpBar() => nav(
    classes: 'asw-rpt__nav',
    attributes: const {'aria-label': 'Jump to a report section'},
    [
      span(classes: 'asw-rpt__navlabel', [Component.text('Report sections')]),
      for (final section in _sections)
        a(classes: 'asw-rpt__navlink', href: '#${section.$1}', [
          span(classes: 'asw-rpt__navindex', [Component.text(section.$2)]),
          span([Component.text(section.$3)]),
        ]),
    ],
  );

  Component _section(
    String id,
    String index,
    String title,
    String purpose,
    List<Component> body,
  ) => section(
    classes: 'asw-rpt__section',
    attributes: {'id': id, 'aria-labelledby': '$id-heading'},
    [
      div(classes: 'asw-rpt__sechead', [
        span(classes: 'asw-rpt__secindex', [Component.text(index)]),
        div(classes: 'asw-rpt__seccopy', [
          h2(
            classes: 'asw-rpt__sectitle',
            attributes: {'id': '$id-heading'},
            [Component.text(title)],
          ),
          p(classes: 'asw-rpt__secdesc', [Component.text(purpose)]),
        ]),
      ]),
      ...body,
    ],
  );

  /// The report is a read-only destination; the checkpoint owns stage
  /// completion. The footer only links onward to the next section.
  /// The report states the next-action mapping reads.
  ///
  /// Every field is an observation, not an inference: the business-description
  /// status the backend returned, the measurement status, whether any evidence
  /// group carries a measured value, and whether both report authorities
  /// authorize release. A null description is *not* read as "missing" — the
  /// payload's own questionnaire section has to say so too, because "the server
  /// did not send it" and "nothing was recorded" are different facts.
  NextActionFacts get _nextActionFacts {
    final description = businessDescription;
    final confirmed =
        (description?.isAvailable ?? false) ||
        report.requirementsVersion > 0 ||
        (report.questionnaire.available &&
            report.questionnaire.asMap?['source'] == 'M2_CONFIRMATION');
    final held = description?.isHeld ?? false;
    return NextActionFacts(
      businessConfirmed: confirmed,
      businessHeld: held,
      businessMissing: !confirmed && !held && !report.questionnaire.available,
      propertyAvailable: report.property.available,
      measurementStatus: _boundAssociation?.status,
      locationEvidenceAvailable: report.evidenceGroups.any(
        (group) => AssessmentReportPayload.measuredMetrics(group) > 0,
      ),
      explanationPresent: report.explanation.available,
      reportReleased: _authority.isReleased,
    );
  }

  /// "What to do next", derived from [_nextActionFacts].
  ///
  /// Placed before the footer rather than after section 09 so a reader reaches
  /// it having just read the limitations it refers to — the actions explain
  /// what to do about the gaps above them.
  Component _nextActions() {
    final actions = ReportNextActions.derive(_nextActionFacts);
    if (actions.isEmpty) return const Component.empty();
    return section(
      classes: 'asw-rpt__next',
      attributes: const {'aria-labelledby': 'asw-rpt-next-title'},
      [
        h2(
          classes: 'asw-rpt__nexttitle',
          attributes: const {'id': 'asw-rpt-next-title'},
          [Component.text('What to do next')],
        ),
        p(classes: 'asw-rpt__nextintro', [
          Component.text(
            'These follow from the states above. Each one names the report '
            'state it comes from, so you can check it rather than take it on '
            'trust.',
          ),
        ]),
        ol(classes: 'asw-rpt__nextlist', [
          for (final action in actions)
            li(classes: 'asw-rpt__nextitem', [
              div(classes: 'asw-rpt__nexthead', [
                span(classes: 'asw-rpt__nextstep', [
                  Component.text(action.title),
                ]),
                Pill(
                  action.isRequired ? 'Required first' : 'Recommended',
                  tone: action.isRequired ? 'warning' : 'neutral',
                ),
              ]),
              p(classes: 'asw-rpt__nextdetail', [
                Component.text(action.detail),
              ]),
              p(classes: 'asw-rpt__nextbasis', [
                Component.text('From: ${action.basis}'),
              ]),
            ]),
        ]),
      ],
    );
  }

  Component _actions() => div(classes: 'asw-rpt__actions', [
    if (backHref != null)
      ActionLink(backLabel, href: backHref!, variant: 'secondary')
    else
      ActionButton(
        backLabel,
        variant: 'secondary',
        icon: 'arrow_back',
        onClick: onBack,
      ),
    div(classes: 'asw-rpt__actionright', [
      span(classes: 'asw-rpt__footnote', [
        Component.text(
          'Printing uses the browser dialog, so the PDF matches this page.',
        ),
      ]),
      button(
        classes: 'asw-rpt__pagerlink asw-rpt__pagerlink--next',
        attributes: const {'type': 'button'},
        events: events(onClick: () => scrollToId('asw-rpt-methodology')),
        [Component.text('Next: 07 Methodology and Limitations →')],
      ),
    ]),
  ]);

  // ----------------------------------------------------------------- bodies

  List<Component> _bodyFor(String id) => switch (id) {
    'asw-rpt-overview' => _overview(),
    'asw-rpt-business' => _business(),
    'asw-rpt-evidence' => _evidence(),
    'asw-rpt-customer-research' => _customerResearchOverview(),
    'asw-rpt-questionnaire' => _questionnaire(),
    'asw-rpt-summary' => _researchSummary(),
    _ => _methodology(),
  };

  /// The five authorised visit-intention answer codes.
  ///
  /// These are the frozen instrument's codes, not labels. Classification reads
  /// them, never the display text, so a relabelled option cannot silently move
  /// a respondent between categories.
  static const Set<String> _positiveInterestCodes = {'DEF_YES', 'PROB_YES'};
  static const Set<String> _undecidedCodes = {'UNSURE'};
  static const Set<String> _negativeInterestCodes = {'PROB_NO', 'DEF_NO'};

  /// Drawing a development preview never authorises a customer finding.
  List<QuestionChartRow> get _admittedQuestionRows {
    final charts = questionCharts;
    if (charts == null || charts.assessmentId != record.assessmentId) {
      return const [];
    }
    return charts.questions.where(_isAdmittedQuestion).toList(growable: false);
  }

  bool _isAdmittedQuestion(QuestionChartRow row) {
    final charts = questionCharts;
    final spec = row.spec;
    if (charts == null ||
        charts.assessmentId != record.assessmentId ||
        charts.bindingStatus != 'READ' ||
        spec == null ||
        !row.isDrawable ||
        !spec.isReportAdmissible ||
        spec.admission.status != 'ADMITTED' ||
        !spec.admission.realReportable ||
        spec.questionId != row.questionId ||
        spec.constructId != row.constructId ||
        spec.campaignId != charts.campaignId ||
        (row.questionVersion != null && row.questionVersion != spec.questionVersion)) {
      return false;
    }
    final snapshot = row.snapshot;
    if (snapshot?.questionVersion != null &&
        snapshot!.questionVersion != spec.questionVersion) {
      return false;
    }
    final origin = spec.sourceProvenance.toUpperCase();
    return ![
      'SYNTHETIC',
      'TEST_FIXTURE',
      'DEVELOPER',
      'ISOLATED',
    ].any(origin.contains);
  }

  bool _isPreviewQuestion(QuestionChartRow row) =>
      questionCharts?.previewEnabled == true &&
      row.isDrawable &&
      row.spec?.isSyntheticPreview == true &&
      questionCharts?.assessmentId == record.assessmentId &&
      questionCharts?.bindingStatus == 'READ' &&
      row.spec?.campaignId == questionCharts?.campaignId &&
      row.spec?.questionId == row.questionId &&
      (row.questionVersion == null || row.questionVersion == row.spec?.questionVersion) &&
      (row.snapshot?.questionVersion == null || row.snapshot?.questionVersion == row.spec?.questionVersion);

  List<Component> _questionnaireScope() {
    final charts = questionCharts;
    final rows = charts?.questions ?? const <QuestionChartRow>[];
    final objectives = <String>{};
    for (final row in rows) {
      final identity = row.objectiveId ?? row.researchObjective;
      if (identity.trim().isNotEmpty) objectives.add(identity);
    }
    return [
      _card(icon: 'checklist', title: 'Research objectives and questionnaire scope', children: [
        if (charts == null || rows.isEmpty)
          p(classes: 'asw-rpt__note', [Component.text(
            'The released questionnaire inventory is unavailable. No question count or objective coverage is inferred.',
          )])
        else ...[
          dl(classes: 'asw-rpt__defs', [
            _def('Released questions', '${rows.length}'),
            _def('Question order', 'Canonical published questionnaire order; one report card per question.'),
            _def('Release', charts.releaseId ?? 'Not reported by the server'),
            _def('Response formats', rows.map((row) => _responseKindText(row.responseKind)).toSet().join(', ')),
          ]),
          if (objectives.isNotEmpty)
            ul([for (final objective in objectives) li([Component.text(objective)])]),
          p(classes: 'asw-rpt__note', [Component.text(
            'These objective references describe questionnaire design and measurement purpose. '
            'A listed question does not establish research coverage or evidence sufficiency. '
            'Results remain question-specific; no objective score, weighting or pooled percentage is calculated.',
          )]),
        ],
      ]),
    ];
  }

  String _questionFinding(QuestionChartRow row, ChartSpecModel? spec) {
    if (spec == null) return 'No key finding is disclosed. See the question-specific evidence state above.';
    if (spec.measurement.substantive <= 0) {
      return 'No substantive response denominator is available; no ranking or customer-demand conclusion is reported.';
    }
    final leaders = spec.options.where((entry) => spec.highestOptions.contains(entry.code));
    if (leaders.isEmpty) return 'No option ranking is reported. Read the stored question-specific distribution.';
    return 'Largest recorded option count: ${leaders.map((entry) =>
      '${entry.displayLabel}: ${entry.count}${entry.percentageText == null ? '' : ' (${entry.percentageText}%)'}').join('; ')}. '
      'Denominator V = ${spec.measurement.substantive}. These are stated responses, not predicted demand.';
  }

  Component _fixedQuestionLimitations(QuestionChartRow row, ChartSpecModel? spec) {
    final limits = <String>[
      if (row.coverageLimitation.isNotEmpty) row.coverageLimitation,
      if (spec != null) ...spec.limitations.where((text) =>
          !text.startsWith('SYNTHETIC TECHNICAL TEST ONLY.')),
      if (row.explanation?.insufficientEvidence == true)
        'The stored explanation marks this question as insufficient evidence.',
    ];
    return _copySlot('Evidence limitations', limits.isEmpty
        ? 'No further question-specific limitations were supplied. Report admission and questionnaire-wide limitations still apply.'
        : limits.toSet().join(' '));
  }

  /// Section 04 — who was asked, and how their stated interest divides.
  ///
  /// Deterministic throughout: the counts come from one authorised chart spec's
  /// own option rows, and the categories are a fixed mapping over the frozen
  /// response codes. No model is asked to classify a respondent, and nothing
  /// here is an estimate — every number is a respondent count the backend
  /// already measured.
  ///
  /// The unclassified remainder belongs to V (substantive answers), not to
  /// skipped or refused states outside that denominator.
  List<Component> _customerResearchOverview() => [
    ..._questionnaireScope(),
    ..._customerResearchParticipation(),
  ];

  List<Component> _customerResearchParticipation() {
    final technical=questionCharts?.technicalSummary ?? const <String,dynamic>{};
    if(technical['source']=='PERSISTED_SYNTHETIC_RUNTIME' && technical['production_admitted']==false){
      return [
        _card(icon:'groups',title:'Questionnaire participation',children:[
          div(classes:'asw-rpt__kpis',[
            _kpi(icon:'groups',label:'Participants',value:'${technical['respondents']}',foot:'Distinct participants recorded for this questionnaire.'),
            _kpi(icon:'task_alt',label:'Submitted questionnaires',value:'${technical['submitted']}',foot:'Submitted responses on record.'),
            _kpi(icon:'receipt_long',label:'Submission receipts',value:'${technical['submission_receipts']}',foot:'Recorded by the questionnaire runtime.'),
          ]),
          p(classes:'asw-rpt__note',[Component.text('Question-specific distributions and their denominators appear below. Each question is reported on its own; no combined score or pooled percentage is calculated.')]),
        ]),
      ];
    }
    final respondents = record.respondentCount;
    final responses = record.responseCount;
    // The existing Concept Intent measurement contract supplies the construct
    // and complete codebook. Shared option codes alone cannot identify it.
    // Ambiguous or newly defined instruments keep their question distributions
    // without acquiring a guessed customer-interest classification.
    QuestionChartRow? intentRow;
    ChartSpecModel? intent;
    final candidates = <QuestionChartRow>[];
    for (final row in _admittedQuestionRows) {
      final spec = row.spec!;
      final codes = spec.options.map((opt) => opt.code.toUpperCase()).toSet();
      final requiredCodes = {
        ..._positiveInterestCodes,
        ..._undecidedCodes,
        ..._negativeInterestCodes,
      };
      final classified = spec.options
          .where((entry) => requiredCodes.contains(entry.code.toUpperCase()))
          .fold<int>(0, (sum, entry) => sum + entry.count);
      if (row.constructId == 'D01_CONCEPT_INTENT' &&
          codes.containsAll(requiredCodes) &&
          classified <= spec.measurement.substantive) {
        candidates.add(row);
      }
    }
    if (candidates.length == 1) {
      intentRow = candidates.single;
      intent = intentRow.spec;
    }

    final kpis = <Component>[
      _kpi(
        icon: 'groups',
        label: 'Total respondents',
        value: respondents == null ? '—' : '$respondents',
        foot: respondents == null
            ? 'The questionnaire store did not report a respondent count.'
            : 'Registered on the released questionnaire for this assessment.',
      ),
      _kpi(
        icon: 'how_to_reg',
        label: 'Eligible respondents',
        value: intent == null ? '—' : '${intent.measurement.qualified}',
        foot: intent == null
            ? 'No authorised visit-intention measurement was released.'
            : 'Qualified for this question under the frozen screening rules.',
        tone: 'teal',
      ),
      _kpi(
        icon: 'task_alt',
        label: 'Completed questionnaires',
        value: responses == null ? '—' : '$responses',
        foot: responses == null
            ? 'No submission count was reported.'
            : 'Submitted a completed questionnaire.',
        tone: 'teal',
      ),
      _kpi(
        icon: 'rule',
        label: 'Valid responses',
        value: intent == null ? '—' : '${intent.measurement.substantive}',
        foot: intent == null
            ? 'Valid responses are counted only for a measured question.'
            : 'Substantive answers to this question — the V denominator for '
                  'every share below.',
      ),
    ];

    if (intent == null || intentRow == null) {
      return [
        div(classes: 'asw-rpt__kpis', kpis),
        _empty(
          title:
              'No authorised visit-intention measurement for this assessment',
          body:
              'This section classifies stated visit intention from one '
              'authorised question. No such question is admitted to this '
              'report with an unambiguous classification binding yet, so no '
              'interest split is shown — an empty split '
              'would read as a measured zero.',
          foot:
              'Interest is classified only from a released, measured and '
              'admitted question. It is never inferred from other answers.',
        ),
      ];
    }

    // A respondent may pick more than one code on a multi-select question, so
    // summing codes would count that person twice. The distribution is still
    // shown, but the per-person classification is refused rather than fudged.
    final perRespondent = intent.responseKind != ChartResponseKind.multiSelect;
    final byCode = {
      for (final option in intent.options) option.code.toUpperCase(): option,
    };
    int countOf(Set<String> codes) => perRespondent
        ? codes.fold(0, (sum, key) => sum + (byCode[key]?.count ?? 0))
        : 0;
    final positive = countOf(_positiveInterestCodes);
    final undecided = countOf(_undecidedCodes);
    final negative = countOf(_negativeInterestCodes);
    final valid = intent.measurement.substantive;
    final unclassified = perRespondent
        ? (valid - positive - undecided - negative)
        : 0;

    String share(int count) =>
        valid <= 0 ? '—' : '${(count * 100 / valid).toStringAsFixed(1)}%';

    return [
      div(classes: 'asw-rpt__kpis', kpis),
      if (!perRespondent)
        _card(
          icon: 'info',
          title: 'Stated interest is not classified for this question',
          trailing: const Pill('Multi-select', tone: 'warning'),
          children: [
            p(classes: 'asw-rpt__note', [
              Component.text(
                'This question allows more than one answer per respondent, so '
                'counting answer codes would count one person twice. The '
                'distribution is printed in section 05 and no per-respondent '
                'classification is claimed here.',
              ),
            ]),
          ],
        )
      else
        _card(
          icon: 'thumb_up',
          title: 'Potential Customers — Stated Interest',
          trailing: Pill('$valid valid response(s)', tone: 'neutral'),
          children: [
            _legend(
              'Positive interest',
              'success',
              '$positive respondent(s) · ${share(positive)} — answered '
                  '${_interestCodesSentence(_positiveInterestCodes)}.',
            ),
            _legend(
              'Undecided',
              'warning',
              '$undecided respondent(s) · ${share(undecided)} — answered UNSURE.',
            ),
            _legend(
              'Negative interest',
              'danger',
              '$negative respondent(s) · ${share(negative)} — answered '
                  '${_interestCodesSentence(_negativeInterestCodes)}.',
            ),
            _legend(
              'Unclassified',
              'neutral',
              '$unclassified respondent(s) · ${share(unclassified)} — other '
                  'substantive response codes. Skipped, could-not-judge and '
                  'refused states remain separate in section 05.',
            ),
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Denominator: ')]),
              Component.text(
                'every share is a count over V = $valid valid response(s) to '
                '${intentRow.questionId}. Q ${intent.measurement.qualified} '
                'qualified, S ${intent.measurement.shown} shown, '
                'A ${intent.measurement.answered} answered.',
              ),
            ]),
            p(classes: 'asw-rpt__note', [
              strong([Component.text('What this does not mean: ')]),
              Component.text(
                'stated interest is a declaration, not a visit and not a '
                'purchase. Nothing here forecasts demand, revenue or the '
                'probability of commercial success.',
              ),
            ]),
          ],
        ),
      _card(
        icon: 'straighten',
        title: 'Measurement Coverage',
        trailing: Pill(
          intent.measurement.shown <= 0 ? 'No denominator' : 'Reported',
          tone: intent.measurement.shown <= 0 ? 'warning' : 'neutral',
        ),
        children: [
          p(classes: 'asw-rpt__note', [
            Component.text(
              intent.measurement.shown <= 0
                  ? 'No respondent reached this question, so no coverage share '
                        'is calculable. That is an absent denominator, not a '
                        'coverage of zero.'
                  : 'Valid responses are '
                        '${(valid * 100 / intent.measurement.shown).toStringAsFixed(1)}% '
                        'of the ${intent.measurement.shown} respondent(s) shown '
                        'this question, and '
                        '${intent.measurement.qualified <= 0 ? '—' : '${(valid * 100 / intent.measurement.qualified).toStringAsFixed(1)}%'} '
                        'of the ${intent.measurement.qualified} who qualified.',
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            Component.text(
              'Coverage is reported per question. It is not a completion rate '
              'for the questionnaire and it is not a response-quality score.',
            ),
          ]),
        ],
      ),
    ];
  }

  static String _interestCodesSentence(Set<String> codes) => codes.join(' or ');

  /// Section 06 — what the verified results support, and what to do next.
  ///
  /// Every sentence is derived from a stored state: an admitted question's own
  /// counts, the backend's finding state, and the requirement-check tally. The
  /// narrative text that appears here is the **already admitted** per-question
  /// explanation, quoted verbatim — this section never asks a model to write a
  /// new one, and never computes a value it then describes.
  List<Component> _researchSummary() {
    final charts = questionCharts;
    if(charts?.technicalSummary['source']=='PERSISTED_SYNTHETIC_RUNTIME'){
      return [
        _card(icon:'insights',title:'Research summary',children:[
          p(classes:'asw-rpt__note',[Component.text('${charts!.technicalSummary['submitted']} submitted questionnaires are attached to this assessment. ${charts.questions.where((row)=>row.isDrawable).length} question distributions are reported independently; no objective score or pooled percentage is calculated.')]),
          p(classes:'asw-rpt__note',[Component.text('Read each distribution with its original wording, population and denominator. A stated preference describes a response, not a purchase.')]),
          for(final limitation in charts.researchLimitations) p(classes:'asw-rpt__note',[Component.text(limitation)]),
          _copySlot('Next evidence steps','Resolve the declared measurement gaps and obtain the required production measurement and report-admission authority before drawing business conclusions. Preserve alternative-question measurements separately.'),
        ]),
      ];
    }
    final drawn = _admittedQuestionRows;
    final checks = report.requirementMatching;
    final findings = composition?.byIndex('03');

    final explained = [
      for (final row in drawn)
        if (row.explanationProse != null) row,
    ];

    return [
      _card(
        icon: 'insights',
        title: 'Key customer research findings',
        trailing: Pill(
          drawn.isEmpty ? 'No admitted findings' : '${drawn.length} measured',
          tone: drawn.isEmpty ? 'warning' : 'success',
        ),
        children: drawn.isEmpty
            ? [
                p(classes: 'asw-rpt__note', [
                  Component.text(
                    'No question in the released questionnaire has an admitted '
                    'measurement for this assessment, so there is no finding to '
                    'summarise. This is an absence of measurement, not a '
                    'measured absence of interest.',
                  ),
                ]),
              ]
            : [
                for (final row in drawn)
                  div(classes: 'asw-rpt__def', [
                    dt([Component.text(row.questionId)]),
                    dd([
                      Component.text(
                    '${row.title.isEmpty ? 'Question wording not recorded.' : row.title} '
                        '· V ${row.denominator?.v ?? '—'} valid response(s)'
                        '${tieSafeLeadingAnswerSummary(row.spec)}',
                      ),
                    ]),
                  ]),
                p(classes: 'asw-rpt__note', [
                  Component.text(
                    'Each line is one question\'s own measurement. These are '
                    'separate results: no cross-question score is computed, and '
                    'no question is combined with another.',
                  ),
                ]),
              ],
      ),
      _card(
        icon: 'report_problem',
        title: 'Important business concerns',
        trailing: Pill(
          findings == null
              ? 'Not read'
              : _findingStateLabel(findings.findingState),
          tone: findings == null
              ? 'warning'
              : findings.findingState == 'ZERO_FINDINGS_VALID'
              ? 'success'
              : 'neutral',
        ),
        children: [
          p(classes: 'asw-rpt__note', [
            Component.text(
              findings?.detail ??
                  'The business-findings evaluation could not be read for this '
                      'assessment, so this report asserts neither a concern nor '
                      'its absence.',
            ),
          ]),
        ],
      ),
      _card(
        icon: 'fact_check',
        title: 'Evidence-supported considerations',
        trailing: Pill(
          checks.total == 0
              ? 'Nothing checked'
              : '${checks.matched} / ${checks.total}',
          tone: checks.total == 0 ? 'warning' : 'neutral',
        ),
        children: [
          p(classes: 'asw-rpt__note', [
            Component.text(
              checks.total == 0
                  ? 'No requirement could be checked from the stored location '
                        'data, so no consideration is drawn from it.'
                  : '${checks.matched} requirement(s) are supported by a stored '
                        'value, ${checks.mismatched} are not met, and '
                        '${checks.unknown} could not be verified because the '
                        'needed measurement is absent.',
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            Component.text(
              'A location match is a comparison against a benchmark. It is not '
              'a probability of commercial success.',
            ),
          ]),
        ],
      ),
      _card(
        icon: 'checklist',
        title: 'Practical recommendations',
        trailing: const Pill('From the states above', tone: 'neutral'),
        children: [
          for (final line in _recommendationLines(checks, drawn.length))
            p(classes: 'asw-rpt__note', [Component.text('• $line')]),
        ],
      ),
      _card(
        icon: 'block',
        title: 'Unresolved limitations',
        trailing: Pill(
          '${charts?.heldCount ?? 0} held · ${charts?.notMeasuredCount ?? 0} not measured',
          tone: 'neutral',
        ),
        children: [
          p(classes: 'asw-rpt__note', [
            Component.text(
              '${charts?.heldCount ?? 0} question(s) hold evidence that may not '
              'be disclosed, and ${charts?.notMeasuredCount ?? 0} have no '
              'measurement. Neither is counted as a zero anywhere in this '
              'report.',
            ),
          ]),
          if (explained.isNotEmpty)
            p(classes: 'asw-rpt__note', [
              Component.text(
                'Narrative for ${explained.length} question(s) comes from the '
                'admitted explanation record bound to each chart. It explains '
                'the stored value; it does not calculate it.',
              ),
            ]),
        ],
      ),
    ];
  }

  /// Recommendation lines derived from the tallies, never from a model.
  List<String> _recommendationLines(RequirementMatching checks, int measured) {
    final lines = <String>[];
    if (checks.mismatched > 0) {
      lines.add(
        'Reconsider the ${checks.mismatched} requirement(s) the stored data '
        'does not meet before committing to this location.',
      );
    }
    if (checks.unknown > 0) {
      lines.add(
        'Measure the evidence behind the ${checks.unknown} requirement(s) that '
        'could not be verified; they are unresolved, not satisfied.',
      );
    }
    if (measured == 0) {
      lines.add(
        'Resolve measurement and report-admission requirements before treating '
        'customer interest as a report finding: no question has an admitted measurement yet.',
      );
    }
    if (lines.isEmpty) {
      lines.add(
        'No unmet or unverified requirement and at least one admitted customer '
        'measurement is on record; the next step is a decision, not more data.',
      );
    }
    lines.add(
      'Keep the stated-interest figures as declarations: they are not visits, '
      'not purchases and not a demand forecast.',
    );
    return lines;
  }

  static String _findingStateLabel(String? state) => switch (state) {
    'ZERO_FINDINGS_VALID' => 'No finding',
    'NO_FINDINGS_RECORDED' => 'Not evaluated',
    'EVALUATION_NOT_EXECUTED' => 'Not run',
    'FINDINGS_ACCEPTED_WITHHELD' => 'Withheld',
    'FINDINGS_WITHHELD' => 'Withheld',
    _ => 'Unknown',
  };

  /// Section 07 — sources, coverage, admission and what may not be claimed.
  List<Component> _methodology() => [..._sources(), ..._coverage()];

  /// The header chip's preference label, from the same source the KPI reads.
  ///
  /// ``requirementsVersion`` is 0 whenever stage 2 was satisfied by an M2
  /// confirmation, so keying the chip off it alone printed "No preferences
  /// saved" beside a KPI that counted nineteen of them. The chip and the KPI
  /// must not be able to disagree about the same fact.
  String get _preferencesChipLabel {
    final data = report.questionnaire.asMap;
    if (report.requirementsVersion > 0) {
      return 'Preferences v${report.requirementsVersion}';
    }
    if (report.questionnaire.available &&
        data?['source'] == 'M2_CONFIRMATION') {
      return 'Preferences confirmed · r${data?['assessment_revision']}';
    }
    return 'No preferences saved';
  }

  List<Component> _overview() {
    final groups = report.evidenceGroups;
    final measuredGroups = groups
        .where((group) => AssessmentReportPayload.measuredMetrics(group) > 0)
        .length;
    final checks = report.requirementMatching;
    // The answers may live on the M2 confirmed review rather than in the
    // marketplace requirements form, and the server now says which. When it
    // does, the count is the answered-item count it reports — not the number of
    // keys in this map, which would print the size of the summary instead of
    // the number of answers.
    final questionnaireData = report.questionnaire.asMap;
    final answeredItems = questionnaireData?['answered_items'];
    final preferencesFromReview =
        questionnaireData?['source'] == 'M2_CONFIRMATION';
    final preferenceCount = answeredItems is int
        ? answeredItems
        : (questionnaireData?.length ?? 0);

    return [
      div(classes: 'asw-rpt__kpis', [
        _kpi(
          icon: 'fact_check',
          label: 'Saved preference answers',
          value: preferenceCount == 0 ? '—' : '$preferenceCount',
          foot: preferenceCount == 0
              ? 'Step 2 has no saved answers for this assessment.'
              : preferencesFromReview
              ? 'Confirmed in the business review · revision '
                    '${questionnaireData?['assessment_revision']}'
              : 'Declared in Step 2 · preferences v${report.requirementsVersion}',
        ),
        _kpi(
          icon: 'travel_explore',
          label: 'Evidence groups with data',
          value: groups.isEmpty ? '—' : '$measuredGroups / ${groups.length}',
          foot: groups.isEmpty
              ? 'No location analysis is stored for this property.'
              : 'Catchment, access and competitor metrics.',
          tone: 'teal',
        ),
        _kpi(
          icon: 'rule',
          label: 'Requirement checks supported',
          value: checks.total == 0
              ? '—'
              : '${checks.matched} / ${checks.total}',
          foot: checks.total == 0
              ? 'Nothing could be checked from the stored data.'
              : '${checks.mismatched} not met · ${checks.unknown} not verified',
        ),
        // No "overall suitability score" KPI. No approved composite scoring
        // contract exists, so the only honest value was "Not established" — a
        // placeholder occupying the most prominent slot in the report and
        // implying a score is merely pending. The absence is stated once, in
        // section 06, where it can be explained.
      ]),
      _card(
        icon: 'menu_book',
        title: 'How to read this report',
        trailing: Pill('Decision support', tone: 'neutral'),
        children: [
          _legend('Supported', 'success', 'A stored value satisfies the rule.'),
          _legend(
            'Not met',
            'danger',
            'A stored value fails the rule — worth reconsidering.',
          ),
          _legend(
            'Not verified',
            'warning',
            'The data needed to judge this was not measured.',
          ),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Interpretation rule: ')]),
            Component.text(
              'stated interest is not purchasing behaviour, and a location '
              'match is not a forecast. Every figure here traces to a stored '
              'record you can inspect in Steps 2–4.',
            ),
          ]),
          // The full data-origin disclosure lives here, once, rather than as a
          // banner over every chart. It appears whenever a demonstration
          // surface is actually mounted, so a reader can always find out where
          // the responses came from — and it is absent from a report that shows
          // no demonstration data.
          if (chartPreviews != null || q01Preview != null)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('${ChartSpecView.demoModeLabel}: ')]),
              Component.text(ChartSpecView.dataOriginDisclosure),
            ]),
        ],
      ),
    ];
  }

  List<Component> _business() {
    final confirmed = businessDescription;
    final property = record.property;

    // A confirmed context is the authoritative description. It is shown on its
    // own, because printing the Step-2 draft beside it would present two
    // versions of the same declaration and leave the reader to pick one.
    if (confirmed != null && confirmed.isAvailable) {
      return [
        _confirmedBusinessCard(confirmed),
        if (property != null) _boundPropertyCard(property),
      ];
    }

    // Nothing confirmed yet. Say which prerequisite is missing rather than
    // showing an empty card, and never fall back to another assessment's text.
    if (confirmed != null && confirmed.isNotYetConfirmed) {
      return [
        _empty(
          title: 'No confirmed business description yet',
          body:
              confirmed.detail ??
              'This assessment has no confirmed business declaration, so '
                  'there is no description to report. Confirm your business '
                  'details to populate this section.',
          foot:
              'Nothing is inferred here. A description appears only after the '
              'declaration is confirmed and its stored context is verified.',
        ),
        if (property != null) _boundPropertyCard(property),
      ];
    }

    // A context exists but the service declined to serve it. This is a
    // refusal, not an absence: the reader did confirm a declaration and the
    // readback refused it for a named reason. Rendering it as "nothing is
    // stored" told them their declaration was missing when it was in fact
    // held, so every non-available status gets its own state card here and
    // only a genuinely missing response may fall through to the empty state.
    if (confirmed != null && confirmed.hasState) {
      return [
        _businessStateCard(confirmed),
        if (property != null) _boundPropertyCard(property),
      ];
    }

    if (scope.isEmpty) {
      return [
        _empty(
          title: 'No business description is stored',
          body:
              report.questionnaire.reason ??
              'No business declaration is available to this report yet, so '
                  'there is nothing to describe.',
        ),
      ];
    }
    return [
      _card(
        icon: 'storefront',
        title: 'Declared business',
        trailing: Pill('From Step 2', tone: 'neutral'),
        children: [
          dl(classes: 'asw-rpt__defs', [
            for (final (label, value) in scope)
              div(classes: 'asw-rpt__def', [
                dt([Component.text(label)]),
                dd([Component.text(value)]),
              ]),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Version: ')]),
            Component.text(
              'preferences v${report.requirementsVersion}. The report reads the '
              'saved answers only; changing them in Step 2 changes this '
              'section on the next read.',
            ),
          ]),
        ],
      ),
      if (property != null) _boundPropertyCard(property),
    ];
  }

  /// The refusal state for section 02, naming the check that refused it.
  ///
  /// The backend separates "never confirmed" from "confirmed, then failed
  /// verification". The second is a held state with a stable reason code.
  /// Printing the empty-state sentence for it told the reader nothing was
  /// declared when something was, so the held state gets its own card: the
  /// code is shown verbatim so the state can be traced, and the sentence comes
  /// from a closed map — an unrecognised code is reported as unrecognised
  /// rather than guessed at.
  Component _businessStateCard(BusinessDescription held) {
    final (title, body) = _businessStateCopy(held.reasonCode);
    final detail = held.detail?.trim();
    return _card(
      icon: 'info',
      title: 'Business description held',
      trailing: Pill('Not shown', tone: 'warning'),
      children: [
        p(classes: 'asw-rpt__note', [
          strong([Component.text('$title ')]),
          Component.text(body),
        ]),
        if (detail != null && detail.isNotEmpty)
          p(classes: 'asw-rpt__note', [Component.text(detail)]),
        p(classes: 'asw-rpt__note', [
          strong([Component.text('Reason code: ')]),
          Component.text(held.reasonCode ?? held.status),
        ]),
        p(classes: 'asw-rpt__note', [
          Component.text(
            'Nothing is inferred here. This is a read-only verification of the '
            'stored declaration: the record has not been changed, and no '
            'description is substituted from another assessment.',
          ),
        ]),
      ],
    );
  }

  /// Why a confirmed description was withheld, in the report's own words.
  ///
  /// One entry per code the service can emit. The fallback is deliberately
  /// vague — inventing a cause for an unknown code would be worse than saying
  /// the state is unrecognised.
  static (String, String) _businessStateCopy(String? code) => switch (code) {
    'BCB_CONTEXT_SOURCE_CHANGED' => (
      'The confirmed description no longer matches its source.',
      'Your confirmed answers or research objectives have changed since '
          'this description was built, so it cannot be re-derived and '
          're-verified. The report will not print a description it cannot '
          'check against the confirmation it came from.',
    ),
    'BCB_CONTEXT_UNCERTAINTY_SUPERSEDED' => (
      'The research objective this description was built on has been '
          'replaced.',
      'A newer objective version now governs this assessment, so the '
          'stored description no longer reproduces.',
    ),
    'BCB_CONTEXT_UNCERTAINTY_ABSENT' => (
      'The research objective this description was built on is no longer '
          'present.',
      'The objective version the description was bound to cannot be found, '
          'so the stored description cannot be re-verified.',
    ),
    'BCB_CONTEXT_HISTORICAL_INCOMPATIBLE' => (
      'This business description was created using an earlier version '
          'and could not be verified.',
      'The current rules could not reproduce it. Nothing was rewritten '
          'to make it fit.',
    ),
    'BCB_STORED_INTEGRITY_INVALID' || 'BCB_PACKET_INTEGRITY_INVALID' => (
      'The saved business description could not be verified and is not '
          'shown as confirmed.',
      'Its saved details do not match its recorded hash.',
    ),
    'BCB_PERSISTENCE_UNAVAILABLE' => (
      'Unable to load your saved business description.',
      'We could not check whether a description exists.',
    ),
    'BCB_CONTRACT_VERSION_UNSUPPORTED' ||
    'BCB_CONTRACT_INSTRUMENT_MISMATCH' => (
      'This business description is incompatible with the current '
          'report version.',
      'It could not be verified against the current rules.',
    ),
    'BCB_BINDING_SCOPE_INVALID' => (
      'The saved business description does not match this assessment or '
          'confirmation.',
      'It was saved for another assessment, owner or confirmation, so it '
          'is not shown here.',
    ),
    _ => (
      'Unable to display the confirmed business description.',
      'The service returned an unrecognised state, so it is not '
          'interpreted.',
    ),
  };

  /// The confirmed declaration, with its own provenance and limitations.
  ///
  /// Every row names the M2 answer it came from, so a reader can trace a
  /// sentence back to the revision that produced it. The limitations are the
  /// packet's own, unedited: this section is a declaration, not a verified fact.
  Component _confirmedBusinessCard(BusinessDescription confirmed) {
    final source = confirmed.source;
    final revision = source['assessment_revision'];
    return _card(
      icon: 'storefront',
      title: 'Confirmed business description',
      trailing: Pill('Confirmed declaration', tone: 'success'),
      children: [
        div(classes: 'asw-rpt__legend', [
          StatusBadge('ENTREPRENEUR_CONFIRMED', tone: 'neutral'),
          span(classes: 'asw-rpt__legendtext', [
            Component.text(
              'Your own confirmed description. Not independently verified, and '
              'not a finding about the market.',
            ),
          ]),
        ]),
        dl(classes: 'asw-rpt__defs', [
          for (final row in confirmed.rows)
            div(classes: 'asw-rpt__def', [
              dt([Component.text(row.label)]),
              dd([
                Component.text(row.text ?? row.code ?? ''),
                if (row.text != null && row.code != null)
                  span(classes: 'asw-rpt__sub', [
                    Component.text(' · ${row.code}'),
                  ]),
                if (row.source['item_key'] is String)
                  span(classes: 'asw-rpt__sub', [
                    Component.text(' · ${row.source['item_key']}'),
                  ]),
              ]),
            ]),
        ]),
        if (confirmed.uncertainty != null)
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Confirmed uncertainty: ')]),
            Component.text(confirmed.uncertainty!.text),
          ]),
        p(classes: 'asw-rpt__note', [
          strong([Component.text('Source: ')]),
          Component.text(
            'confirmation ${_short(source['confirmation_id'])}, revision '
            '${revision ?? '—'}, context ${_short(source['context_id'])}, '
            'packet ${_short(source['packet_hash'])}. The description is '
            're-verified against its stored hash on every read, so a changed '
            'source shows as unavailable rather than as a stale sentence.',
          ),
        ]),
        if (confirmed.limitations.isNotEmpty) ...[
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Limitations of this description: ')]),
          ]),
          ul(classes: 'asw-rpt__list', [
            for (final limitation in confirmed.limitations)
              li([Component.text(limitation)]),
          ]),
        ],
      ],
    );
  }

  /// The verification label this record actually supports.
  ///
  /// The catalogue mapper maps every imported row to
  /// `VerificationStatus.pending`, because the catalogue table has no
  /// administrator-verification column. That is the right defensive default, but
  /// it renders "Pending review" — which implies a review is queued and will
  /// happen — for listings the dataset itself marks
  /// `PU_RESEARCH_ONLY_NOT_VERIFIED`, meaning they are research-only and have
  /// never been verified. Those are different claims and the stronger one is the
  /// true one, so the raw token wins. DD-164.
  String _verificationLabel(CommercialProperty property) {
    final researchOnly = property.tags.any(
      (t) => t.contains('PU_RESEARCH_ONLY_NOT_VERIFIED'),
    );
    return researchOnly
        ? 'Research only — not verified'
        : property.verification.label;
  }

  /// The catalogue record the assessment is bound to, when there is one.
  Component _boundPropertyCard(CommercialProperty property) => _card(
    icon: 'home_work',
    title: 'Bound property',
    trailing: Pill('Catalogue record', tone: 'neutral'),
    children: [
      dl(classes: 'asw-rpt__defs', [
        _def('Listing', property.title),
        _def('Address', '${property.address}, ${property.city}'),
        _def('Property type', property.propertyType),
        _def('Monthly rent', property.rentalDisplay),
        _def('Floor area', '${property.sizeSqft.toStringAsFixed(0)} sq ft'),
        _def('Verification', _verificationLabel(property)),
      ]),
    ],
  );

  /// Section 03, from the composed state rather than from a fixed sentence.
  ///
  /// The five states this can be in are different facts and the copy says which
  /// one it is. "No finding" is a result; "no evaluation" is the absence of a
  /// result; "withheld" is a result the report may not show.
  List<Component> _questionnaire() {
    final respondents = record.respondentCount;
    final responses = record.responseCount;

    // Rendered beneath the R03 chart in both branches. A substantive but
    // unadmitted explanation yields an empty list, so nothing appears — the
    // report never publishes an unadmitted finding through explanation text.
    //
    // The register, when it could be read, carries one explanation state per
    // question (`QuestionChartRow.explanationLine`). This section-level card is
    // then suppressed: it is bound to no chart, so printing it beside thirteen
    // charts would show one question's narrative above another question's bars.
    // It survives only as the fallback for a payload whose register failed.
    final register = questionCharts;
    if (register != null) return _fixedQuestionRegister(register);
    final panel = explanation;
    final explanationCards =
        register == null && panel != null && panel.isRenderable
        ? _explanationSection(panel)
        : const <Component>[];

    // The only route that can supply these panels is the dev-gated harness.
    // Each card is labelled synthetic and never claims report admission.
    final syntheticCards = syntheticPreviewEnabled
        ? syntheticExplanations
              .where((candidate) => candidate.isSyntheticPreviewRenderable)
              .expand(
                (candidate) => _explanationSection(candidate, synthetic: true),
              )
              .toList(growable: false)
        : const <Component>[];

    // R03 is reserved by the specification for the Q05 concept-intent
    // distribution as a horizontal bar chart. It renders only from an admitted
    // chart-spec; anything else keeps the section in its held state.
    final admitted = chartSpec;

    // The fixed-question register. It is the section's substance when it could
    // be read: thirteen panels in instrument order, one per frozen question.
    // When it is present the older `chart-previews` block is not also drawn —
    // both describe the same measured slots, and printing two denominators for
    // one question is the confusion this section exists to avoid.
    // (`register` is read above, because the section-level explanation card is
    // suppressed when the register is present.)
    final registerPanels = register == null
        ? const <Component>[]
        : _fixedQuestionRegister(register);

    if (admitted != null && admitted.isReportAdmissible) {
      return [
        ChartSpecView(
          spec: admitted,
          note:
              'Counts are respondent counts within V. The share column is '
              'printed from the admitted measurement line, not recomputed here.',
        ),
        ...explanationCards,
        ...syntheticCards,
        ...registerPanels,
      ];
    }

    // Only a readback that names *this* assessment may be drawn here.
    final measurement = _boundMeasurement;

    // What the backend resolved for this assessment — marketplace → M2 →
    // campaign → frozen snapshot, identity and admission only. It is what
    // separates "nothing was measured" from "something was measured and is
    // withheld", which the specification's default notice conflated.
    final association = _boundAssociation;

    return [
      ..._measurementStateSection(
        association,
        respondents,
        responses,
        includePreviews: register == null,
      ),
      ...explanationCards,
      ...syntheticCards,
      // Q01 sits in the same section as R03 because it is the other
      // questionnaire-derived distribution. It is a demonstration, so it is
      // appended *after* the held R03 state and never replaces it.
      if (measurement != null) ..._measurementChartSection(measurement),
      // F08 / CP-R10: the synthetic Q01 demonstration renders only when the
      // development gate is open. The boundary is enforced *here*, not left to
      // the caller that currently passes `null`: a future caller that hands in
      // a fixture on a production build must not be able to leak synthetic
      // evidence into an entrepreneur-facing report.
      if (q01Preview != null && syntheticPreviewEnabled)
        ..._q01PreviewSection(q01Preview!),
      ...registerPanels,
    ];
  }

  /// R03's state, driven by the server's measurement association.
  ///
  /// Four different facts used to print as one sentence. They are now four
  /// sentences, because a reader acts differently on each:
  ///
  /// * the assessment has no M2 confirmation → no campaign can exist;
  /// * the confirmation exists but owns no campaign → nothing was fielded;
  /// * a campaign and frozen snapshots exist, and admission is withheld →
  ///   evidence exists and may not be disclosed;
  /// * the questionnaire store could not be read → we did not look
  ///   successfully, which is not the same as finding nothing.
  ///
  /// None of them renders an empty chart. An empty chart reads as a measured
  /// zero, and for the third case that would be a false statement about a
  /// cohort that answered.
  List<Component> _measurementStateSection(
    ReportMeasurement? association,
    int? respondents,
    int? responses, {

    /// Whether this call may also draw the older per-slot preview block.
    ///
    /// False when the fixed-question register is present: the register already
    /// describes every measured slot, so drawing the previews too would show
    /// the same distribution twice with two different denominators.
    bool includePreviews = true,
  }) {
    final participation = respondents == null && responses == null
        ? null
        : 'Participation on record: ${respondents ?? 0} registered '
              'respondent(s), ${responses ?? 0} submitted response(s) — '
              'participation is not a distribution.';

    // No section, or a report composed without a resolver: the specification's
    // own notice, unchanged. This is the only branch that may still say "no
    // admitted measurement line exists", because here we genuinely do not know.
    if (association == null ||
        association.status == ReportMeasurement.statusNotResolved) {
      return [
        _empty(
          title: 'Concept interest — results unavailable',
          body:
              'Concept-interest results cannot currently be displayed. Missing '
              'results are not treated as zero responses.',
          foot: participation == null
              ? 'These results are not yet approved for inclusion in the '
                    'report.'
              : '$participation These results are not yet approved for '
                    'inclusion in the report.',
        ),
      ];
    }

    if (!association.evidenceExists) {
      return [
        _empty(
          title: _measurementAbsentTitle(association),
          body: association.reason,
          foot: participation ?? _measurementAbsentFoot(association),
        ),
      ];
    }

    // HELD. The association is real, the numbers are not disclosable.
    final identity = association.identity;
    final slots = association.slots;
    return [
      _card(
        icon: 'query_stats',
        title: 'Concept interest — results unavailable',
        trailing: const Pill('Results unavailable', tone: 'warning'),
        children: [
          div(classes: 'asw-rpt__legend', [
            StatusBadge(
              _statusLabel(association.reasonCode ?? 'WITHHELD_NOT_AUTHORIZED'),
              tone: 'warning',
            ),
          ]),
          p(classes: 'asw-rpt__note', [Component.text(association.reason)]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Measurement association: ')]),
            Component.text(
              [
                ?association.cohortLabel,
                if (identity?.snapshotId case final id?)
                  'snapshot ${_shortId(id)}',
                if (identity?.campaignId case final id?)
                  'campaign ${_shortId(id)}',
                if (identity?.questionVersion case final version?)
                  'instrument $version',
                'M2 assessment ${_shortId(identity?.m2AssessmentId ?? '')}',
              ].join(' · '),
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Why no chart: ')]),
            Component.text(
              'The counts and the shares exist and are withheld — they are not '
              'zero. Drawing the axis without them would read as a measured '
              'zero for every option, so the section reports the association '
              'and the hold instead.',
            ),
          ]),
          if (slots.length > 1)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Frozen slots measured: ')]),
              Component.text(
                '${slots.map((slot) => slot.slotId).join(', ')} — '
                '${slots.length} slots, each at its own cutoff. Slots that were '
                'never shown are not zero demand; they were not asked.',
              ),
            ]),
          if (participation != null)
            p(classes: 'asw-rpt__note', [Component.text(participation)]),
        ],
      ),
      // Developer diagnostic, below the hold and never instead of it. The hold
      // is the report's statement; this is an inspection aid that says so.
      if (includePreviews && chartPreviews != null)
        ..._chartPreviewSection(chartPreviews!),
    ];
  }

  /// Response distribution for the measured slots of this campaign.
  ///
  /// Only [ChartPreviewSlot.isDrawable] slots are charted. A `NOT_SHOWN` slot
  /// and a slot whose contract requires an approved stimulus are *described*,
  /// never drawn: an empty axis would read as a measured zero, and for those two
  /// states that is exactly the false statement the report must avoid.
  ///
  /// Presentation is a business report — a small `Demo Mode` chip, a coverage
  /// line and per-question metadata. The states behind it are untouched: every
  /// slot here is still `SYNTHETIC_PREVIEW_ONLY` or held, and none is admitted
  /// into R02 or R08.
  List<Component> _chartPreviewSection(ChartPreviewBundle bundle) {
    final drawn = bundle.drawable.length;
    return [
      _card(
        icon: 'insights',
        title: 'Response distribution by question',
        trailing: const Pill(ChartSpecView.demoModeLabel, tone: 'neutral'),
        children: [
          p(classes: 'asw-rpt__note', [
            Component.text(
              'Distribution of the saved questionnaire responses for each '
              'measured question. These figures illustrate the measurement '
              'pipeline; they are not admitted findings, and the hold above is '
              'unchanged.',
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Coverage: ')]),
            Component.text(
              '$drawn of ${bundle.slots.length} measured questions charted. '
              'Campaign ${_shortId(bundle.campaignId)} · contract '
              '${bundle.contractVersion}.',
            ),
          ]),
          // Gate 3: a slot may have more than one stored snapshot. Say so,
          // because "the measurement" would be a different claim when the
          // server selected one revision out of several.
          if (bundle.multiRevision.isNotEmpty)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Revision selection: ')]),
              Component.text(
                '${bundle.multiRevision.map((slot) => '${slot.slotId} (${slot.candidates})').join(', ')} '
                'hold more than one frozen snapshot. One was selected by '
                '${bundle.selectionPolicy ?? 'the server policy'}; the evidence '
                'is not pinned to a report revision, so a later snapshot '
                'replaces it on the next read.',
              ),
            ]),
          for (final slot in bundle.slots) ...[
            div(classes: 'asw-rpt__legend', [
              StatusBadge(
                _slotStateLabel(slot),
                tone: slot.isDrawable ? 'neutral' : 'warning',
              ),
            ]),
            p(classes: 'asw-rpt__note', [
              strong([Component.text('${slot.slotId} · ')]),
              Component.text(
                [
                  ?slot.cutoff,
                  if (slot.snapshotId case final id?)
                    'snapshot ${_shortId(id)}',
                  if (slot.funnel case final funnel?)
                    'Q ${funnel.qualified} · S ${funnel.shown} · '
                        'A ${funnel.answered} · V ${funnel.substantive}',
                ].join(' · '),
              ),
            ]),
            if (slot.isDrawable)
              ChartSpecView(
                spec: slot.spec!,
                note:
                    'V is the denominator for every share shown; the share '
                    'column is the saved diagnostic line, not an authorised '
                    'estimate.',
              )
            else
              p(classes: 'asw-rpt__note', [Component.text(slot.stateLine)]),
          ],
        ],
      ),
    ];
  }

  /// Human label for a slot's state. The wire codes
  /// (`SYNTHETIC_PREVIEW_ONLY`, `NOT_SHOWN`, …) stay in the API payload and in
  /// the evidence record; a business report prints the meaning, not the enum.
  static String _slotStateLabel(ChartPreviewSlot slot) {
    if (slot.isDrawable) return ChartSpecView.demoModeLabel;
    if (slot.isNotShown) return 'Not shown';
    if (slot.isMissingStimulus) return 'Unavailable';
    return 'Held';
  }

  // ------------------------------------------------- fixed question register

  /// The label the fixed-question block carries when any panel is drawn.
  ///
  /// Deliberately not [ChartSpecView.demoModeLabel]. That chip sits on a single
  /// figure and says "this figure is a demonstration"; this one heads a block of
  /// thirteen panels and says what the block is — sample questionnaire data, not
  /// a customer study. Both are presentation only: neither changes a render
  /// state, and neither lifts an admission block.
  static const String demoModePanelLabel =
      'Questionnaire results';

  /// The standardized disclosure the report now states once, at the top.
  ///
  /// Every validated explanation carries this sentence verbatim in its
  /// `limitations` field, because the provider was required to emit it. The
  /// report-level [_demonstrationDisclosure] already says the same thing, so
  /// repeating it inside every question card is what made a business report
  /// read like a test log.
  ///
  /// The filter below matches this **exact prefix only**. It is deliberately
  /// not a keyword filter: any question-specific limitation that follows the
  /// prefix survives untouched, and a field that is nothing but the prefix
  /// renders no limitations section at all rather than an empty one.
  ///
  /// The persisted response is never altered — this is a presentation filter
  /// applied at render time, so the stored record, its receipts and its
  /// validation result remain exactly what the provider returned.
  static const String standardExplanationDisclosure =
      'Synthetic technical testing evidence only. These simulated responses do '
      'not establish real customer demand, market preferences or financial '
      'viability. Production report admission remains held.';

  /// Removes [standardExplanationDisclosure] when it leads the text.
  ///
  /// Returns the remaining, question-specific limitation, or an empty string
  /// when the disclosure was the whole field. Anything that does not begin with
  /// the exact sentence is returned unchanged, so no substantive restriction on
  /// interpreting customer demand is ever filtered out by accident.
  static String withoutStandardDisclosure(String text) {
    final trimmed = text.trim();
    if (!trimmed.startsWith(standardExplanationDisclosure)) return trimmed;
    return trimmed.substring(standardExplanationDisclosure.length).trim();
  }

  /// Questionnaire Results — one panel per question in the released manifest.
  ///
  /// This is the section's substance whenever the register could be read. Every
  /// released question appears whether or not it was fielded, because omitting
  /// an unmeasured question would make the section's shape depend on the data,
  /// and a shorter section reads as "nothing to report" rather than "this was
  /// not measured".
  ///
  /// The list is whatever the server sent: a fixed baseline instrument, a
  /// revised release, or an adaptive QG V7 questionnaire with a different number
  /// of questions. Nothing here assumes thirteen rows, and no question id is
  /// hardcoded — the panels are built from `charts.questions` in the order the
  /// released manifest declares.
  ///
  /// A panel is drawn only from a `MEASURED` row carrying a spec that discloses
  /// counts. Every other row prints its own refusal sentence — never an empty
  /// axis, which would read as a measured zero for each option.
  List<Component> _fixedQuestionRegister(QuestionCharts charts) {
    final rows = charts.questions;
    final total = rows.length;
    final admitted = rows.where(_isAdmittedQuestion).length;
    final previews = rows.where(_isPreviewQuestion).length;
    final drawn = admitted + previews;
    final held = charts.heldCount;
    final unmeasured = charts.notMeasuredCount;
    final unchartable = charts.notChartableCount;
    final unknownState = charts.unknownStateCount;
    final campaign = charts.campaignId;

    return [
      _card(
        icon: 'checklist',
        title: 'Questionnaire Results',
        trailing: admitted > 0
            ? Pill(
                '$admitted question results approved for inclusion',
                tone: 'success',
              )
            : previews > 0
            ? const Pill(demoModePanelLabel, tone: 'neutral')
            : const Pill('No chart available', tone: 'warning'),
        children: [
          for (final limitation in charts.researchLimitations.where((text) =>
              !text.startsWith('Synthetic technical testing only.')))
            p(classes: 'asw-rpt__note', [Component.text(limitation)]),
          if (onRefreshReport != null)
            div(classes:'asw-rpt__actions',[
              if(onRefreshReport != null)
                button(events:events(onClick:onRefreshReport),[Component.text('Refresh report evidence')]),
            ]),
          p(classes: 'asw-rpt__note', [
            Component.text(
              total == 0
                  ? 'No verified released questionnaire inventory is available. '
                        'No question count or customer finding is inferred.'
                  : 'This report lists every question in the questionnaire '
                        'released for this assessment — $total in this release. '
                        'A question with no evidence says so rather than '
                        'disappearing, so a shorter list never reads as good '
                        'news.',
            ),
          ]),
          if (total > 0)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Measurement coverage: ')]),
              Component.text(
                [
                  '$drawn of $total questions carry a drawable distribution',
                  if (admitted > 0)
                    '$admitted question results are approved for inclusion',
                  if (previews > 0)
                    '$previews are simulated responses, not findings',
                  'Results for $held '
                      '${held == 1 ? 'question' : 'questions'} cannot currently be '
                      'disclosed.',
                  'No measurement results for $unmeasured '
                      '${unmeasured == 1 ? 'question' : 'questions'} in this '
                      'campaign.',
                  // Not "no evidence": the question was asked, but its contract
                  // has no question-level distribution to draw. Omitting the
                  // bucket made the parts sum to less than the instrument.
                  if (unchartable > 0)
                    '$unchartable '
                        '${unchartable == 1 ? 'question does' : 'questions do'} not '
                        'support individual charts.',
                  if (unknownState > 0)
                    'The status of $unknownState '
                        '${unknownState == 1 ? 'question' : 'questions'} could not '
                        'be verified.',
                ].join('; '),
              ),
              Component.text(
                '.${campaign == null ? '' : ' Campaign ${_shortId(campaign)}.'}'
                '${charts.selectionPolicy == null ? '' : ' Snapshot selection: ${charts.selectionPolicy}.'}',
              ),
            ]),
          // The explanation hold, stated once for the section. Without this a
          // reader meets one identical "withheld" sentence per question and has
          // to guess whether they are N failures or one decision.
          if (!charts.explanationModuleEnabled)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Explanations: ')]),
              Component.text(
                'Explanations are not currently available. '
                '${charts.explanationMessage ?? 'The explanation module is not activated for this assessment.'} '
                'This does not establish whether responses were collected.',
              ),
            ]),
          // The switch is the server's, so the honest sentence is about the
          // server rather than about the questions. With it off no row can
          // carry a spec, and saying so prevents "nothing measured" being read
          // into thirteen states that were never given the chance to draw.
          if (!charts.previewEnabled)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Chart rendering: ')]),
              Component.text(
                'This server is not running the development preview switch. '
                'Customer questionnaire results approved for inclusion may '
                'still be shown; simulated responses are not shown. Each other '
                'question retains its '
                'reported measurement state.',
              ),
            ]),
          if (charts.bindingStatus != 'READ')
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Campaign binding: ')]),
              Component.text(
                'No campaign could be resolved for this assessment'
                '${charts.bindingReason == null ? '' : ' (${charts.bindingReason})'}'
                ', so no question can have a frozen snapshot. This is a fact '
                'about the assessment, not a measured zero.',
              ),
            ]),
          div(classes: 'asw-rpt__questiongrid', [
            for (final entry in rows.indexed)
              _fixedQuestionPanel(entry.$2, number: entry.$1 + 1),
          ]),
        ],
      ),
    ];
  }

  /// One panel: identity, contract metadata, chart area, narrative slots.
  ///
  /// The eight blocks the specification requires are all present and always in
  /// the same order, so two panels can be compared by reading down rather than
  /// by hunting for a field that one of them happens to carry.
  Component _fixedQuestionPanel(QuestionChartRow row, {required int number}) {
    final snapshot = row.snapshot;
    final admitted = _isAdmittedQuestion(row);
    final preview = _isPreviewQuestion(row);
    final drawn = admitted || preview;
    final spec = drawn ? row.spec : null;

    return div(classes: 'asw-rpt__q', attributes: {
      'data-question-id': row.questionId, 'data-question-number': '$number',
    }, [
      div(classes: 'asw-rpt__qhead', [
        span(classes: 'asw-rpt__qid', [Component.text('Question $number')]),
        h4(classes: 'asw-rpt__qtitle', [
          Component.text(
            row.title.isEmpty
                ? 'No frozen wording was recorded for this question.'
                : row.title,
          ),
        ]),
        if (!preview) StatusBadge(
          admitted
              ? 'Result approved for inclusion'
              : preview
              ? demoModePanelLabel
              : row.isDrawable
              ? 'Results unavailable · source or approval not verified'
              : _questionStateLabel(row),
          tone: admitted ? 'success' : _questionStateTone(row),
        ),
      ]),
      p(classes: 'asw-rpt__qobjective', [
        strong([Component.text('Research objective: ')]),
        Component.text(row.researchObjective.isEmpty
            ? 'Not declared by the frozen instrument.'
            : row.researchObjective),
      ]),
      if (row.contextAwareExplanation?.boundTo(row) == true &&
          row.contextAwareExplanation!.hasExpectationComparison)
        _expectationComparisonPanel(row),
      // Chart area. A drawn panel uses the same renderer as every other chart in
      // the report, so the bars, the accessible table and the limitations list
      // are identical wherever a figure appears.
      if (drawn)
        ChartSpecView(
          spec: row.spec!,
          reportDisclosureShown: preview,
          note: admitted
              ? 'Counts and shares are the stored, admitted question-level measurement. '
                    'They describe stated responses, not predicted customer behaviour.'
              : 'Counts are respondents within V. The share column is the saved '
                    'diagnostic line, not an authorised estimate; the admission block '
                    'above is unchanged.',
        )
      else
        p(classes: 'asw-rpt__qstate', [
          Component.text(
            row.isDrawable
                ? 'A measurement was supplied, but its source binding or report admission '
                      'is not verified for this question. No result is disclosed.'
                : row.stateLine,
          ),
        ]),
      _copySlot('Key measured finding', _questionFinding(row, spec)),
      _fixedQuestionLimitations(row, spec),
      ..._fixedQuestionCopy(row, discloseNarrative: drawn),
      _fixedQuestionTechnicalEvidence(row, spec, snapshot),
    ]);
  }

  /// The one narrative slot a question row carries.
  ///
  /// It used to be three: Explanation, Interpretation and Score. Only the first
  /// was ever populated — the other two printed "not yet available" under every
  /// question, because no contract produces them. Three labelled slots where two
  /// are permanently empty is the report promising analysis it does not have, so
  /// the two placeholders are gone and the surviving slot is named for what it
  /// actually contains: an explanation of the measured value and what it means
  /// for the business.
  ///
  /// The Explanation slot is not a fixed sentence. The server answers one state
  /// per question (`BOUND`, `HELD_MODULE`, `NO_RESULT`, `STALE`, …) and
  /// [QuestionChartRow.explanationLine] renders it, so a switched-off module and
  /// a measurement nobody explained stay distinguishable. Prose is printed only
  /// when the narrative and the drawn chart name the same EE-01 readback hash;
  /// `explanationProse` enforces that.
  List<Component> _fixedQuestionCopy(
    QuestionChartRow row, {
    bool discloseNarrative = false,
  }) => [
    div(classes: 'asw-rpt__qcopy', [
      if (discloseNarrative && row.entrepreneurExplanation?.boundTo(row) == true)
        _entrepreneurNarrative(row.entrepreneurExplanation!)
      else if (discloseNarrative && row.contextAwareExplanation?.boundTo(row) == true)
        _contextAwareInsight(row.contextAwareExplanation!),
      if (discloseNarrative && row.entrepreneurExplanation?.boundTo(row) == true) ...[
        // The panel above is the narrative. Nothing is restated below it.
      ] else if (discloseNarrative && row.contextAwareExplanation?.boundTo(row) == true &&
          row.contextAwareExplanation?.isGenuineLlm == true) ...[
        // The context panel above is the narrative. Raw technical echoes stay
        // in the existing expandable evidence section, without duplication.
      ] else if (discloseNarrative &&
          row.explanation?.boundToChart(row.spec?.evidenceContextHash) != true &&
          row.offlineExplanation['candidate'] is Map &&
          row.offlineExplanation['validation_status']=='valid' &&
          row.offlineExplanation['context_hash']==row.spec?.evidenceContextHash &&
          row.snapshot?.snapshotId != null &&
          row.offlineExplanation['snapshot_id']==row.snapshot?.snapshotId &&
          row.offlineExplanation['origin']=='AUTHORIZED_OFFLINE_FIXTURE' &&
          row.offlineExplanation['admitted']==false) ...[
        // A prepared fallback, not a model output. The distinction is stated
        // in words rather than left to a badge, because a reader who mistakes
        // this for an AI interpretation has been misled about provenance even
        // if every number beside it is correct.
        _copySlot(
          'Prepared interpretation',
          'This text is a standard interpretation assembled from the recorded '
              'measurement by SiteWise. It is not an AI-generated reading of '
              'these responses.',
        ),
        _copySlot('What the responses recorded',
          '${(row.offlineExplanation['candidate'] as Map)['observation_interpretation']}'),
        _copySlot('Research interpretation',
          '${(row.offlineExplanation['candidate'] as Map)['research_interpretation']}'),
        _copySlot('Business implication',
          '${(row.offlineExplanation['candidate'] as Map)['planning_implication']}'),
        if (withoutStandardDisclosure(
                '${(row.offlineExplanation['candidate'] as Map)['limitations']}')
            case final text when text.isNotEmpty)
          _copySlot('Limitations', text),
      ] else if (discloseNarrative &&
          row.explanation?.boundToChart(row.spec?.evidenceContextHash) ==
              true) ...[
        _copySlot(
          row.spec?.isSyntheticPreview == true
              ? 'Historical technical LLM explanation'
              : row.explanation?.interpretationScope?.contains('CONTEXT_AWARE') == true
                  ? 'Validated context-aware AI explanation'
                  : 'Historical explanation',
          row.explanationLine,
        ),
        if (row.explanation?.research case final text?
            when text.trim().isNotEmpty)
          _copySlot(
            row.spec?.isSyntheticPreview == true
                ? 'Historical technical interpretation'
                : 'Research interpretation',
            text,
          ),
        if (row.explanation?.planning case final text?
            when text.trim().isNotEmpty)
          _copySlot(
            row.spec?.isSyntheticPreview == true
                ? 'Historical technical implications'
                : 'Business implications',
            text,
          ),
        if (row.explanation?.limitations case final text?
            when withoutStandardDisclosure(text).isNotEmpty)
          _copySlot(
            'Limitations',
            withoutStandardDisclosure(text),
          ),
        if (row.explanation?.summary case final text?
            when text.trim().isNotEmpty && row.spec?.isSyntheticPreview != true)
          _copySlot('Summary', text),
        // Source classification stays; internal execution identifiers move out
        // of the entrepreneur-facing report. The result id, registry hash and
        // validation code are still persisted and still returned by the API —
        // this only stops them heading a business page.
        if (row.explanation?.resultId != null)
          _copySlot(
            'Interpretation source',
            'AI-generated from the recorded responses'
                '${row.explanation?.modelReturned == null ? '' : ' · model ${row.explanation!.modelReturned}'}'
                '${row.explanation?.validationStatus == null ? '' : ' · validation ${row.explanation!.validationStatus}'}',
          ),
      ] else ...[
        _copySlot(
          row.spec?.isSyntheticPreview == true
              ? 'Historical technical LLM explanation'
              : 'Explanation unavailable',
          !discloseNarrative &&
                  row.explanation?.state == QuestionExplanationState.bound
              ? 'An explanation was supplied, but its measurement or disclosure binding '
                    'does not match this question. No substantive narrative is shown.'
              : row.explanationLine,
        ),
        if (row.spec?.isSyntheticPreview != true)
          _copySlot('Explanation status',
            'No matching validated question-specific interpretation is available. Chart availability is independent of explanation availability.'),
      ],
    ]),
  ];

  Component _expectationComparisonPanel(QuestionChartRow row) {
    final demo = row.contextAwareExplanation!;
    final comparison = demo.comparison;
    final codes = comparison['expected_codes'] is List
        ? (comparison['expected_codes'] as List).map((v) => '$v').toList()
        : const <String>[];
    final items = comparison['items'] is List
        ? (comparison['items'] as List).whereType<Map>().toList()
        : const <Map>[];
    final options = row.spec!.options;
    String labelFor(String code) {
      for (final option in options) {
        if (option.code == code) return option.displayLabel;
      }
      return code;
    }
    return section(classes: 'asw-rpt__expectation', [
      h5(classes: 'asw-rpt__expectationtitle', [Component.text('Entrepreneur expectation and observed comparison')]),
      div(classes: 'asw-rpt__expectationgrid', [
        div(classes: 'asw-rpt__expectationcard', [
          span(classes: 'asw-rpt__expectationlabel', [Component.text('Entrepreneur expectation')]),
          div(classes: 'asw-rpt__expectationvalue', [Component.text(codes.isEmpty
              ? 'No current confirmed expected response is available.'
              : codes.map(labelFor).join(' · '))]),
        ]),
        div(classes: 'asw-rpt__expectationcard', [
          span(classes: 'asw-rpt__expectationlabel', [Component.text('Actual observed selections')]),
          for (final item in items)
            div(classes: 'asw-rpt__expectationvalue', [Component.text(
              '${item['label'] ?? item['code']}: ${item['count']} of ${item['denominator']} '
              'substantive responses${item['percentage'] == null ? '' : ' · ${item['percentage']}%'}')]),
          if (items.isEmpty)
            div(classes: 'asw-rpt__expectationvalue', [Component.text('No substantive comparison is available.')]),
        ]),
      ]),
      div(classes: 'asw-rpt__comparisonstate', [
        strong([Component.text('Deterministic comparison: ')]),
        Component.text('${_comparisonLabel(comparison['state'])} · '
            '${comparison['criterion'] ?? 'No comparison rule supplied.'}'),
      ]),
    ]);
  }

  Component _contextAwareInsight(ContextAwareDemonstration demo) {
    final fields = demo.sections;
    String value(String key) => fields[key]?.toString().trim() ?? '';
    final limitations = fields['limitations'] is List
        ? (fields['limitations'] as List).map((v) => '$v').where((v) =>
            v.trim().isNotEmpty &&
            !v.startsWith('Synthetic technical demonstration only;') &&
            !v.startsWith('No admission for production reporting')) .toList()
        : const <String>[];
    final entries = <(String, String)>[
      ('Customer research findings', value('customer_research_findings')),
      ('Entrepreneur expectation comparison', value('expectation_comparison')),
      ('Research objective and purpose', value('research_objective')),
      ('Interpretation for the confirmed concept', value('concept_interpretation')),
      ('Business implications', value('business_implications')),
    ];
    return section(classes: 'asw-rpt__insight', [
      div(classes: 'asw-rpt__insighthead', [
        h5(classes: 'asw-rpt__insighttitle', [Component.text('Context-aware interpretation')]),
        span(classes: 'asw-rpt__source', [Component.text(demo.isGenuineLlm
            ? 'LLM-generated interpretation' : 'Deterministic offline interpretation')]),
      ]),
      for (final entry in entries)
        if (entry.$2.isNotEmpty)
          div(classes: 'asw-rpt__insightsection', [
            span(classes: 'asw-rpt__expectationlabel', [Component.text(entry.$1)]),
            p(classes: 'asw-rpt__insighttext', [Component.text(entry.$2)]),
          ]),
      if (limitations.isNotEmpty)
        aside(classes: 'asw-rpt__insightlimitations', [
          strong([Component.text('Evidence limitations')]),
          for (final limitation in limitations) p(classes: 'asw-rpt__insighttext', [Component.text(limitation)]),
        ]),
      p(classes: 'asw-rpt__provenance', [Component.text(
        demo.isGenuineLlm
            ? 'Generated from the evaluation dataset; not admitted as a market finding.'
            : 'Deterministic offline template · no LLM execution · not admitted as a market finding.')]),
    ]);
  }

  /// The reader-facing interpretation of one measured question.
  ///
  /// Every sentence here is the model's own, returned by the server for a live,
  /// validated, context-bound result. This widget chooses the order and the
  /// headings and nothing else: it does not rewrite, shorten or complete the
  /// prose, and it prints no figure the narrative did not already contain. The
  /// measurement itself is drawn above by the chart, so the two are read
  /// together.
  Component _entrepreneurNarrative(EntrepreneurNarrative narrative) {
    final entries = <(String, String)>[
      ('What the answers recorded', narrative.observation),
      ('Compared with your expectation', narrative.expectation),
      ('What this means for the business', narrative.implication),
      ('In one line', narrative.summary),
    ];
    final concept = narrative.concept;
    final conceptBits = <String>[
      if ('${concept['business_type'] ?? ''}'.trim().isNotEmpty)
        '${concept['business_type']}'.trim(),
      if ('${concept['customer_segment'] ?? ''}'.trim().isNotEmpty)
        'targeting ${concept['customer_segment']}'.trim(),
      if ('${concept['spend_band'] ?? ''}'.trim().isNotEmpty)
        'at ${concept['spend_band']}'.trim(),
      if ('${concept['location'] ?? ''}'.trim().isNotEmpty)
        'in ${concept['location']}'.trim(),
    ];
    return section(classes: 'asw-rpt__insight', [
      div(classes: 'asw-rpt__insighthead', [
        h5(classes: 'asw-rpt__insighttitle', [
          Component.text('Interpretation of the simulated answers'),
        ]),
        span(classes: 'asw-rpt__source', [
          Component.text(narrative.isGenuineLlm
              ? 'Written by the AI from this measurement'
              : 'Deterministic summary · no AI interpretation'),
        ]),
      ]),
      if (conceptBits.isNotEmpty)
        p(classes: 'asw-rpt__provenance', [
          Component.text('Confirmed concept: ${conceptBits.join(' · ')}'),
        ]),
      if (narrative.finding.isNotEmpty)
        p(classes: 'asw-rpt__insighttext', [
          strong([Component.text(narrative.finding)]),
        ]),
      for (final entry in entries)
        if (entry.$2.isNotEmpty)
          div(classes: 'asw-rpt__insightsection', [
            span(classes: 'asw-rpt__expectationlabel', [Component.text(entry.$1)]),
            p(classes: 'asw-rpt__insighttext', [Component.text(entry.$2)]),
          ]),
      if (narrative.limitations.isNotEmpty)
        aside(classes: 'asw-rpt__insightlimitations', [
          strong([Component.text('What this evidence cannot tell you')]),
          for (final limitation in narrative.limitations)
            p(classes: 'asw-rpt__insighttext', [Component.text(limitation)]),
        ]),
      p(classes: 'asw-rpt__provenance', [
        Component.text(narrative.isGenuineLlm
            ? 'Interpreted from the simulated evaluation dataset by '
                  '${narrative.execution['model_returned']}; not admitted as a market finding.'
            : 'No AI interpretation is bound to this measurement.'),
      ]),
    ]);
  }

  Component _fixedQuestionTechnicalEvidence(
    QuestionChartRow row, ChartSpecModel? spec, QuestionChartSnapshot? snapshot) =>
      details(classes: 'asw-rpt__qdetail', [
        _technicalDisclosureSummary(),
        dl(classes: 'asw-rpt__defs', [
          _def('Question identity', row.questionId),
          _def('Published question version', row.questionVersion ?? snapshot?.questionVersion ?? 'Not reported'),
          _def('Measurement intent / purpose', _joinOr([row.measurementIntentId, row.questionPurpose], 'Not recorded')),
          _def('Research objective', row.researchObjective.isEmpty ? 'Not declared.' : row.researchObjective),
          _def('Construct / response type', '${row.constructId.isEmpty ? '—' : row.constructId} · ${_responseKindText(row.responseKind)}'),
          _def('Instrument gate', row.instrumentGate ?? 'No gate declared'),
          _def('Q/S/A/V and scope', spec == null ? 'Unavailable: no authorized question-specific measurement.' :
            'Q ${spec.measurement.qualified} · S ${spec.measurement.shown} · A ${spec.measurement.answered} · V ${spec.measurement.substantive} · ${spec.denominatorScope}'),
          _def('Snapshot / cutoff', snapshot == null ? 'Unavailable' :
            'snapshot ${snapshot.snapshotId ?? '—'} · ${snapshot.cutoff ?? spec?.cutoff.toIso8601String() ?? 'cutoff unavailable'}'),
          _def('Evidence context / source', spec == null ? 'Unavailable' : '${spec.evidenceContextHash} · ${spec.sourceProvenance}'),
          if (spec != null) _def('Full source limitations', spec.limitations.join(' ')),
          if (spec != null) _def('Admission gates', spec.admission.gates.join(' · ')),
          _def('Explanation result / model', _joinOr([row.explanation?.resultId, row.explanation?.modelReturned], 'No persisted result')),
          _def('Prompt / validation', _joinOr([row.explanation?.interpretationScope, row.explanation?.validationStatus], 'No persisted prompt validation')),
          if (row.contextAwareExplanation?.isGenuineLlm == true)
            _def('Exact model measurement echoes', row.explanation?.observation ?? 'Unavailable'),
          if (row.entrepreneurExplanation != null)
            _def('Narrative prompt / model', _joinOr([
              row.entrepreneurExplanation?.execution['prompt_version']?.toString(),
              row.entrepreneurExplanation?.execution['model_returned']?.toString(),
              row.entrepreneurExplanation?.execution['result_id']?.toString(),
            ], 'No persisted reader-facing narrative')),
          _def('Permitted interpretation', row.permittedClaim.isEmpty ? 'Not declared.' : row.permittedClaim),
          _def('Prohibited interpretation', row.prohibitedInference.isEmpty ? 'Not declared.' : row.prohibitedInference),
        ]),
      ]);

  static String _comparisonLabel(Object? state) => switch (state) {
    'EXPECTED_CODE_TIED_FOR_HIGHEST' => 'Expected option tied for the most selections',
    'EXPECTED_CODE_HIGHEST_COUNT' => 'Expected option received the most selections',
    'EXPECTED_CODE_NOT_HIGHEST' => 'Other options received more selections',
    'EXPECTED_CODE_ZERO_SELECTIONS' => 'Expected option was not selected',
    'MULTIPLE_EXPECTED_CODES_PER_OPTION' => 'Each expected option is compared separately',
    'NOT_COMPARABLE_NOT_SHOWN' => 'Not comparable: question was not shown',
    'INSUFFICIENT_EVIDENCE' => 'Insufficient substantive evidence',
    'NON_SUBSTANTIVE_EXPECTED_CODE' => 'Expected option represents nonresponse',
    'EXPECTATION_UNAVAILABLE' => 'No confirmed expectation is available',
    'EXPECTATION_BINDING_INVALID' => 'Expectation could not be verified',
    _ => 'Comparison unavailable',
  };

  Component _technicalDisclosureSummary() =>
      summary(classes: 'asw-rpt__qdetailsummary', [
        span([Component.text('Technical evidence and provenance')]),
        span(classes: 'asw-rpt__chevron', [Component.text('⌄')]),
      ]);

  static String _joinOr(List<String?> values, String fallback) {
    final joined = values.whereType<String>().where((v) => v.trim().isNotEmpty).join(' · ');
    return joined.isEmpty ? fallback : joined;
  }

  Component _copySlot(String label, String sentence) =>
      div(classes: 'asw-rpt__qcopyslot', [
        span(classes: 'asw-rpt__qcopylabel', [Component.text(label)]),
        span(classes: 'asw-rpt__qcopytext', [Component.text(sentence)]),
      ]);

  /// A panel's state in the reader's terms.
  static String _questionStateLabel(QuestionChartRow row) {
    if (row.isDrawable) return demoModePanelLabel;
    switch (row.state) {
      case QuestionChartState.measured:
        return 'Results exist · no chart available';
      case QuestionChartState.measuredHeld:
        return 'Results unavailable';
      case QuestionChartState.notMeasured:
        return 'No measurement results';
      case QuestionChartState.notShown:
        return 'Not shown';
      case QuestionChartState.notChartable:
        return 'Individual chart not available';
      case QuestionChartState.withheldNotAuthorized:
      case QuestionChartState.unauthorizedClaim:
        return 'Results unavailable';
      case QuestionChartState.unavailableMissingApprovedStimulus:
        return 'Information unavailable';
      case QuestionChartState.contractUnavailable:
        return 'Information unavailable';
      case QuestionChartState.unknown:
        return 'Status could not be verified';
    }
  }

  /// `warning` for anything a reader might otherwise mistake for a zero result,
  /// `neutral` for a plain absence, `danger` for a state this build cannot read.
  static String _questionStateTone(QuestionChartRow row) {
    if (row.isDrawable) return 'neutral';
    switch (row.state) {
      case QuestionChartState.measuredHeld:
      case QuestionChartState.withheldNotAuthorized:
      case QuestionChartState.unauthorizedClaim:
      case QuestionChartState.unavailableMissingApprovedStimulus:
        return 'warning';
      case QuestionChartState.unknown:
        return 'danger';
      default:
        return 'neutral';
    }
  }

  /// The frozen response type, said in words. Unknown tokens are made readable
  /// rather than hidden, so a new contract type appears as itself instead of
  /// being mislabelled as one of the known ones.
  static String _responseKindText(String wire) {
    switch (wire) {
      case 'multi_select_with_exclusive_terminals':
        return 'Multi-select, with exclusive terminal options';
      case 'multi_select':
        return 'Multi-select';
      case 'single_select':
      case 'nominal_single':
        return 'Single select';
      case 'ordinal_single':
        return 'Ordinal, single answer';
      case 'ordinal_matrix':
        return 'Ordinal matrix, one rating per feature';
      case '':
        return 'Not recorded.';
      default:
        final words = wire.replaceAll('_', ' ').trim();
        return words.isEmpty
            ? 'Not recorded.'
            : '${words[0].toUpperCase()}${words.substring(1)}';
    }
  }

  static String _shortId(String value) =>
      value.length <= 8 ? value : '${value.substring(0, 8)}…';

  /// Presentation-only label for a server state. The wire value itself is
  /// unchanged; only what the badge prints is made readable.
  static String _statusLabel(String value) => switch (value) {
    'WITHHELD_NOT_AUTHORIZED' => 'Results not approved for display',
    'SYNTHETIC_PREVIEW_ONLY' => 'Simulated research preview only',
    _ => value,
  };

  String _measurementAbsentTitle(ReportMeasurement association) {
    switch (association.status) {
      case ReportMeasurement.statusNoM2Link:
        return 'Concept interest — no confirmed business details';
      case ReportMeasurement.statusUnavailable:
        return 'Concept interest — information unavailable';
      default:
        return 'Concept interest — no responses collected yet';
    }
  }

  String _measurementAbsentFoot(ReportMeasurement association) {
    switch (association.status) {
      case ReportMeasurement.statusUnavailable:
        // Deliberately not a restatement of the server's reason, which is
        // already the body of this card. The reader's next question is what to
        // do about it, and the answer is specific: the association is resolved
        // on every read, so a re-read is enough — nothing was lost.
        return 'The association is resolved again on every report read, so '
            're-reading once the store is reachable recovers it. Until then '
            'this section claims nothing about the questionnaire either way.';
      case ReportMeasurement.statusNoM2Link:
        return 'Stage 2 must be confirmed before a questionnaire campaign can '
            'be associated with this assessment.';
      default:
        return 'No questionnaire has been fielded for the confirmed business '
            'behind this assessment.';
    }
  }

  /// The server-rendered explanation for this section's item, in the report's
  /// own card layout.
  ///
  /// The prose arrives already composed by the backend from hash-pinned
  /// templates; this method places it and adds no sentence of its own. Only a
  /// withheld explanation or an admitted one reaches here —
  /// [ExplanationPanel.isRenderable] has already refused everything else.
  List<Component> _explanationSection(
    ExplanationPanel panel, {
    bool synthetic = false,
  }) {
    // A module-level refusal is not a withheld item. It says nothing was
    // measured, so it must not borrow the withheld card's state badge or its
    // "Explanation source" line — both would imply an item was considered.
    if (panel.moduleHeld) {
      return [
        _card(
          icon: 'notes',
          title: 'Explanations',
          trailing: const Pill('Unavailable', tone: 'neutral'),
          children: [
            p(classes: 'asw-rpt__note', [
              strong([Component.text(panel.headline)]),
            ]),
            p(classes: 'asw-rpt__note', [Component.text(panel.observation)]),
          ],
        ),
      ];
    }
    return [
      _card(
        icon: 'notes',
        title: panel.questionId == null
            ? (synthetic ? 'Explanation · simulated preview' : 'Explanation')
            : synthetic
            ? '${panel.questionId} · simulated preview'
            : '${panel.questionId} · explanation',
        trailing: synthetic
            ? const Pill('Simulated research preview', tone: 'neutral')
            : Pill(
                panel.isReportAdmissible
                    ? 'Approved for inclusion'
                    : 'Explanation unavailable',
                tone: panel.isReportAdmissible ? 'success' : 'warning',
              ),
        children: [
          div(classes: 'asw-rpt__legend', [
            StatusBadge(
              _statusLabel(
                synthetic
                    ? 'SYNTHETIC_PREVIEW_ONLY'
                    : panel.state ?? 'WITHHELD_NOT_AUTHORIZED',
              ),
              tone: synthetic
                  ? 'neutral'
                  : panel.isReportAdmissible
                  ? 'success'
                  : 'warning',
            ),
            span(classes: 'asw-rpt__legendtext', [
              Component.text(
                synthetic
                    ? 'Simulated responses — not actual customer research'
                    : panel.stateLabel,
              ),
            ]),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text(panel.headline)]),
          ]),
          p(classes: 'asw-rpt__note', [Component.text(panel.observation)]),
          p(classes: 'asw-rpt__note', [Component.text(panel.research)]),
          p(classes: 'asw-rpt__note', [Component.text(panel.planning)]),
          if (withoutStandardDisclosure(panel.limitations).isNotEmpty)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Limitations: ')]),
              Component.text(withoutStandardDisclosure(panel.limitations)),
            ]),
          if (panel.missingEvidenceReferences.isNotEmpty)
            p(classes: 'asw-rpt__note', [
              strong([Component.text('Still required: ')]),
              Component.text(panel.missingEvidenceReferences.join(' · ')),
            ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Explanation source: ')]),
            Component.text(
              'registry ${panel.registryVersion ?? '—'} '
              '(${_shortHash(panel.registrySha256)}), producer '
              '${panel.producer.isEmpty ? '—' : panel.producer}, '
              'authority ${panel.authority}. The wording is generated by the '
              'backend from pinned templates; it adds no measurement.',
            ),
          ]),
        ],
      ),
    ];
  }

  static String _shortHash(String? value) {
    if (value == null || value.isEmpty) return '—';
    return value.length <= 12 ? value : '${value.substring(0, 12)}…';
  }

  /// The measured-but-withheld readback for R03, in this report's own layout.
  ///
  /// Unlike the Q01 preview this is not a demonstration of geometry: the
  /// measurement behind it is real, ran under EE-01 as a restricted principal,
  /// and its funnel is printed from the persisted snapshot. What it does **not**
  /// have is authority — no admitted report source exists — so the chart renders
  /// the withheld notice, the gates are listed, and no count or percentage is
  /// disclosed. It therefore adds evidence to R03 without turning it into a
  /// finding.
  List<Component> _measurementChartSection(MeasurementChartPreview preview) {
    final chart = preview.chart;
    final provenance = preview.provenance;
    return [
      _card(
        icon: 'query_stats',
        title:
            '${chart.questionId} · ${chart.constructId.replaceAll('_', ' ').toLowerCase()} — measurement preview',
        trailing: const Pill('Results unavailable', tone: 'warning'),
        children: [
          div(classes: 'asw-rpt__legend', [
            StatusBadge(
              _statusLabel('WITHHELD_NOT_AUTHORIZED'),
              tone: 'warning',
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            Component.text(
              'Measurement results exist but are not yet approved for this '
              'report. The source is simulated; counts and shares are not '
              'shown.',
            ),
          ]),
          ChartSpecView(spec: chart),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Funnel at the cutoff: ')]),
            Component.text(preview.funnelSentence),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Open gates: ')]),
            Component.text(chart.admission.gates.join(' · ')),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Data sources and measurement details: ')]),
            Component.text(
              '${provenance.slot} under ${provenance.rule}, campaign '
              '${provenance.campaignId.substring(0, 8)}…, policy '
              '${provenance.policyVersion}. Chart identity is bound to EE-01 '
              'readback context '
              '${provenance.evidenceContextHash.substring(0, 12)}…, so this '
              'chart cannot be attached to a different measurement.',
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('What this is not: ')]),
            Component.text(
              'not customer-demand evidence, not an admitted finding, and not a '
              'percentage. The measurement is synthetic and the admission block '
              'is held, so nothing here may be quoted as a result.',
            ),
          ]),
        ],
      ),
    ];
  }

  /// The development-only Q01 synthetic demonstration, in this report's own
  /// layout: one card, the report's card head, the shared `ChartSpecView` for
  /// the chart, and the report's note/list styles for the prose.
  ///
  /// It is rendered from [q01Preview], which the caller supplies only when the
  /// development gate is open. Because the fixture's chart is
  /// `SYNTHETIC_PREVIEW_ONLY` with a `HELD` admission block, this section can
  /// draw bars without ever becoming report-admissible.
  ///
  /// F08 / CP-R10: the method also refuses itself when the development gate is
  /// closed. The gate is enforced at the call site *and* here, so a direct
  /// invocation cannot bypass it — a synthetic chart is a visual claim about a
  /// measurement, and it must never appear in a production report because one
  /// caller forgot to pass `null`.
  List<Component> _q01PreviewSection(Q01SyntheticPreview preview) {
    if (!syntheticPreviewEnabled) return const [];
    final chart = preview.chart;
    return [
      _card(
        icon: 'science',
        title: 'Q01 · Area connection — ${chart.questionVersion}',
        trailing: const Pill(ChartSpecView.demoModeLabel, tone: 'neutral'),
        children: [
          p(classes: 'asw-rpt__note', [Component.text(preview.submarker)]),
          ChartSpecView(spec: chart),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Valid respondents: ')]),
            Component.text(
              '${preview.respondents} synthetic respondents gave a valid Q01 '
              'answer, of whom ${preview.exclusiveOnly} selected only an '
              'exclusive alternative. ${preview.affiliationSelections} '
              'affiliation selections were made across them '
              '(${preview.overlapSelections} of them overlapping), so the '
              'categories sum above V and are not a partition.',
            ),
          ]),
          p(classes: 'asw-rpt__note', [
            strong([Component.text('Exclusive alternatives: ')]),
            Component.text(preview.exclusiveNote),
          ]),
          _q01Interpretation(preview),
        ],
      ),
    ];
  }

  /// Deterministic interpretation: the registry's own `valid` template filled
  /// with this fixture's counts. Affiliation and exclusive alternatives are
  /// listed separately, because the instrument requires them counted apart.
  Component _q01Interpretation(
    Q01SyntheticPreview preview,
  ) => div(classes: 'asw-rpt__card asw-rpt__card--sub', [
    h4(classes: 'asw-rpt__cardtitle', [
      Component.text('Rule-based explanation'),
    ]),
    p(classes: 'asw-rpt__note', [
      Component.text(
        'Registry template ${preview.templateId}, filled with the counts '
        'above. Not model output and not new wording.',
      ),
    ]),
    ul(classes: 'asw-rpt__list', [
      for (final statement in preview.affiliation)
        li([Component.text(statement.text)]),
    ]),
    p(classes: 'asw-rpt__note', [
      strong([Component.text('Exclusive alternatives, counted separately: ')]),
      Component.text(
        preview.exclusive
            .map((alternative) => '${alternative.label} ${alternative.count}')
            .join(' · '),
      ),
    ]),
    p(classes: 'asw-rpt__note', [Component.text(preview.productionBehaviour)]),
  ]);

  List<Component> _evidence() {
    final checks = report.requirementMatching;
    final groups = report.evidenceGroups;
    final association = report.researchAssociation.asMap;
    final explanation = report.explanation.asMap;

    return [
      _card(
        icon: 'travel_explore',
        title: 'Measured location evidence',
        trailing: Pill(
          report.evidenceCategories.available ? 'Coverage only' : 'Unavailable',
          tone: report.evidenceCategories.available ? 'neutral' : 'warning',
        ),
        children: [
          if (groups.isEmpty)
            _emptyInline(
              report.evidenceCategories.reason ??
                  'No analysed location evidence exists for this property.',
            )
          else
            div(classes: 'asw-rpt__coveragebars', [
              for (final group in groups) _coverageMetric(group),
            ]),
        ],
      ),
      details(
        classes: 'asw-rpt__disclosure',
        attributes: const {'open': ''},
        [
          summary(classes: 'asw-rpt__disclosuresummary', [
            span([
              Component.text('Requirement checks & scoring contract status'),
            ]),
            span(classes: 'asw-rpt__chevron', [Component.text('⌄')]),
          ]),
          div(classes: 'asw-rpt__disclosurebody', [
            _card(
              icon: 'rule',
              title: 'Requirement checks',
              trailing: Pill(
                checks.total == 0
                    ? 'Nothing to check'
                    : '${checks.matched} supported · ${checks.mismatched} not met',
                tone: checks.mismatched > 0 ? 'warning' : 'success',
              ),
              children: [
                if (checks.checks.isEmpty)
                  _emptyInline(
                    checks.note.isEmpty
                        ? 'No requirement could be checked from the stored data.'
                        : checks.note,
                  )
                else
                  div(classes: 'table-scroll', [
                    table(classes: 'asw-rpt__table', [
                      thead([
                        tr([
                          th([Component.text('Check')]),
                          th([Component.text('Verdict')]),
                          th([Component.text('What the data says')]),
                        ]),
                      ]),
                      tbody([
                        for (final check in checks.checks)
                          tr([
                            td([
                              span(classes: 'asw-rpt__who', [
                                Component.text(check.label),
                              ]),
                            ]),
                            td([
                              StatusBadge(
                                check.verdictLabel,
                                tone: check.verdictTone,
                              ),
                            ]),
                            td([
                              span(classes: 'asw-rpt__sub', [
                                Component.text(check.detail),
                              ]),
                            ]),
                          ]),
                      ]),
                    ]),
                  ]),
                if (checks.note.isNotEmpty)
                  p(classes: 'asw-rpt__note', [Component.text(checks.note)]),
              ],
            ),
            // No "Overall suitability: Not established" pill. It advertised an
            // absent composite score in the most prominent place in the section
            // and read as "pending", when in fact no such contract exists and
            // none is planned here. The research index below is the only
            // model-derived figure this report has, and it is labelled as what
            // it is.
            div(classes: 'asw-rpt__contract', [
              h4([Component.text('Research index')]),
              p([
                Component.text(
                  checks.note.isEmpty
                      ? 'No approved scoring contract is attached to this report.'
                      : checks.note,
                ),
              ]),
              p([
                Component.text(
                  'The research index below is a match-to-business-type value, '
                  'not a probability of success.',
                ),
              ]),
            ]),
          ]),
        ],
      ),
      div(classes: 'asw-rpt__two', [
        _card(
          icon: 'insights',
          title: 'Research model association',
          trailing: Pill(
            report.researchAssociation.available ? 'Available' : 'Unavailable',
            tone: report.researchAssociation.available ? 'success' : 'warning',
          ),
          children: [
            if (!report.researchAssociation.available)
              _emptyInline(
                report.researchAssociation.reason ??
                    'The research model produced no score for this property.',
              )
            else ...[
              div(classes: 'asw-rpt__score', [
                Component.text(_number(association?['score'])),
              ]),
              p(classes: 'asw-rpt__body', [
                Component.text(_scoreMeaning(association?['score_meaning'])),
              ]),
              dl(classes: 'asw-rpt__defs', [
                _def('Base value', _number(association?['base_value'])),
                _def(
                  'Model version',
                  '${association?['model_version'] ?? '—'}',
                ),
                _def('Feature set', '${association?['feature_set'] ?? '—'}'),
              ]),
            ],
          ],
        ),
        _card(
          icon: 'psychology',
          title: 'Model explanation (SHAP)',
          trailing: Pill(
            report.explanation.available ? 'Available' : 'Unavailable',
            tone: report.explanation.available ? 'success' : 'warning',
          ),
          children: [
            if (!report.explanation.available)
              _emptyInline(
                report.explanation.reason ??
                    'No verified SHAP explanation is stored for this property.',
              )
            else ...[
              _legend(
                'Strongest support',
                'success',
                _factorText(explanation?['strongest_positive']),
              ),
              _legend(
                'Strongest drag',
                'danger',
                _factorText(explanation?['strongest_negative']),
              ),
              p(classes: 'asw-rpt__note', [
                Component.text(
                  'Explainer: ${explanation?['explainer'] ?? '—'} · '
                  'background ${explanation?['background_size'] ?? '—'} rows · '
                  'additivity ${explanation?['additivity_ok'] == true ? 'verified' : 'not verified'}.',
                ),
              ]),
            ],
          ],
        ),
      ]),
      p(classes: 'asw-rpt__footnote', [
        Component.text(
          'Coverage and requirement checks are separate facts. A filled bar '
          'never means the location is suitable, and an unavailable source '
          'is never shown as a measured zero.',
        ),
      ]),
    ];
  }

  /// One measured-evidence bar. The count is taken from the payload only; a
  /// group with no measured values gets an explicit unavailable treatment
  /// instead of a zero-width bar that could be read as a real result.
  Component _coverageMetric(Map<String, dynamic> group) {
    final label = '${group['label'] ?? group['key'] ?? 'Group'}';
    final measured = AssessmentReportPayload.measuredMetrics(group);
    final total = AssessmentReportPayload.totalMetrics(group);
    final percent = total == 0 ? 0 : (measured * 100 / total).round();
    final tone = total == 0 || measured == 0
        ? 'unavailable'
        : measured >= total
        ? 'success'
        : 'warning';
    final note = tone == 'success'
        ? 'Metrics present; not a suitability verdict.'
        : tone == 'warning'
        ? 'Partial coverage · the remaining metrics were not measured.'
        : 'No measured values are available for this group.';

    return div(classes: 'asw-rpt__cm', [
      div(classes: 'asw-rpt__cmtop', [
        span(classes: 'asw-rpt__cmlabel', [Component.text(label)]),
        span(classes: 'asw-rpt__cmvalue', [
          Component.text(
            tone == 'unavailable' ? 'Not captured' : '$measured / $total',
          ),
        ]),
      ]),
      div(
        classes: tone == 'unavailable'
            ? 'asw-rpt__cmtrack asw-rpt__cmtrack--unavailable'
            : 'asw-rpt__cmtrack',
        attributes: {
          'role': 'img',
          'aria-label': tone == 'unavailable'
              ? '$label: no measured values available'
              : '$label: $measured of $total metrics measured',
        },
        tone == 'unavailable'
            ? const []
            : [
                div(
                  classes: 'asw-rpt__cmfill asw-rpt__cmfill--$tone',
                  attributes: {'style': 'width: $percent%'},
                  [],
                ),
              ],
      ),
      p(
        classes: tone == 'success'
            ? 'asw-rpt__cmnote'
            : 'asw-rpt__cmnote asw-rpt__cmnote--$tone',
        [Component.text(note)],
      ),
    ]);
  }

  List<Component> _coverage() {
    final rows = <(String, ReportSection)>[
      ('Business preferences', report.questionnaire),
      ('Property listing', report.property),
      ('Listing media', report.listingMedia),
      ('Geospatial features', report.geospatialFeatures),
      ('Location evidence', report.evidenceCategories),
      ('Research association', report.researchAssociation),
      ('Model explanation', report.explanation),
    ];
    final composed = composition;
    return [
      if (composed != null)
        _card(
          icon: 'fact_check',
          title: 'Measurement Coverage',
          trailing: Pill('${composed.sections.length}', tone: 'neutral'),
          children: [
            // The per-section table is audit evidence, not reading matter. It
            // duplicated the document's own seven headings while numbering them
            // by the backend's nine identities, so a reader comparing the two
            // lists found a numbering that disagreed with the page in front of
            // them. It stays — the provenance the report exists to disclose —
            // but behind a disclosure, with the readable summary leading.
            details(classes: 'asw-rpt__techdetail', [
              summary(classes: 'asw-rpt__techsummary', [
                Component.text(
                  'Backend section states (${composed.sections.length})',
                ),
              ]),
              div(classes: 'table-scroll', [
                table(classes: 'asw-rpt__table', [
                  thead([
                    tr([
                      th([Component.text('Backend #')]),
                      th([Component.text('Backend section')]),
                      th([Component.text('State')]),
                      th([Component.text('Reason')]),
                    ]),
                  ]),
                  tbody([
                    for (final section in composed.sections)
                      tr([
                        td([Component.text(section.index)]),
                        td([Component.text(section.title)]),
                        td([
                          StatusBadge(
                            _availabilityLabel(section.availability),
                            tone: _availabilityTone(section.availability),
                          ),
                        ]),
                        td([Component.text(section.reasonCode)]),
                      ]),
                  ]),
                ]),
              ]),
            ]),
            // The tally is over all nine sections, including this one. It is
            // printed from the server's own count rather than recomputed here,
            // so a client cannot disagree with the document it is showing.
            if (composed.counts.isNotEmpty)
              p(classes: 'asw-rpt__note', [
                strong([Component.text('Coverage: ')]),
                Component.text(_countsSentence(composed.counts)),
              ]),
            if (!composed.releaseAuthorized)
              p(classes: 'asw-rpt__note', [
                strong([Component.text('Admission: ')]),
                Component.text(
                  composed.countsDisclosed
                      ? 'a measurement in this document carries its own '
                            'admission decision, so that measurement is shown. '
                            'Releasing the report as a whole is a separate act '
                            'and is not authorized.'
                      : 'no report-admission decision is adopted, so this '
                            'document composes states and sources only. It does '
                            'not publish a measurement.',
                ),
              ]),
            // Contract ids, gate counts and revision markers are evidence for
            // an auditor, not reading matter for an entrepreneur. They stay in
            // the document — collapsing them would hide the provenance the
            // report exists to disclose — but behind a disclosure, so the
            // readable summary above leads.
            if (composed.instrument.isNotEmpty || composed.revisions.isNotEmpty)
              details(classes: 'asw-rpt__techdetail', [
                summary(classes: 'asw-rpt__techsummary', [
                  Component.text('Technical provenance'),
                ]),
                p(classes: 'asw-rpt__note', [
                  strong([Component.text('Composed by the backend: ')]),
                  Component.text(
                    'each state is decided from the A10 section contract, the '
                    'measurement association and the confirmed business '
                    'description — contract ${composed.contractVersion}. Gate '
                    'identities ${composed.instrument['gate_identities_total']}, '
                    'closed ${composed.instrument['gates_closed']}; decisions '
                    'adopted ${composed.instrument['decisions_adopted']} of '
                    '${composed.instrument['decisions_total']}.',
                  ),
                ]),
                if (composed.revisions.isNotEmpty)
                  p(classes: 'asw-rpt__note', [
                    strong([Component.text('Versions: ')]),
                    Component.text(_revisionsSentence(composed.revisions)),
                  ]),
              ]),
          ],
        )
      else
        _card(
          icon: 'fact_check',
          title: 'Measurement Coverage',
          trailing: const Pill('Not read', tone: 'warning'),
          children: [
            p(classes: 'asw-rpt__note', [
              Component.text(
                'The backend composition could not be read for this report, so '
                'the section states below are derived from the report payload '
                'alone. That is a degraded view, not an empty report.',
              ),
            ]),
          ],
        ),
      div(classes: 'asw-rpt__coverage', [
        for (final (label, section) in rows)
          div(
            classes:
                'asw-rpt__cov${section.available ? '' : ' asw-rpt__cov--off'}',
            [
              span(classes: 'asw-rpt__covlabel', [Component.text(label)]),
              StatusBadge(
                section.available ? 'Included' : 'Not available',
                tone: section.available ? 'success' : 'warning',
              ),
              if (!section.available && (section.reason ?? '').isNotEmpty)
                span(classes: 'asw-rpt__covreason', [
                  Component.text(section.reason!),
                ]),
            ],
          ),
      ]),
      p(classes: 'asw-rpt__note', [
        Component.text(
          'The payload rows are computed from this read, not from a frozen '
          'snapshot: the report is assembled each time it is opened.',
        ),
      ]),
    ];
  }

  /// "1 available, 4 administrative, 1 pending, 1 withheld, 1 unavailable,
  /// 1 not applicable" — only the states that occur, so a zero is never read as
  /// a finding.
  static String _countsSentence(Map<String, dynamic> counts) {
    const labels = <String, String>{
      SectionAvailability.available: 'available',
      SectionAvailability.administrative: 'administrative',
      SectionAvailability.partial: 'partial',
      SectionAvailability.pending: 'pending measurement',
      SectionAvailability.withheld: 'withheld',
      SectionAvailability.unavailable: 'unavailable',
      SectionAvailability.notApplicable: 'not applicable',
    };
    final parts = <String>[];
    var total = 0;
    for (final entry in labels.entries) {
      final count = (counts[entry.key] as num?)?.toInt() ?? 0;
      total += count;
      if (count > 0) parts.add('$count ${entry.value}');
    }
    if (parts.isEmpty) return 'no sections counted';
    return 'of $total sections, ${parts.join(', ')}.';
  }

  /// The two numbers a reader would otherwise reconcile by eye.
  static String _revisionsSentence(Map<String, dynamic> revisions) {
    final form = revisions['marketplace_requirements_form_version'];
    final confirmation = revisions['m2_confirmation_revision'];
    return 'business-description form version ${form ?? '—'} (a form-schema '
        'generation marker, not a revision counter); research record confirmed '
        'at revision ${confirmation ?? '—'}.';
  }

  /// Human label for a composed state. The wire token is never printed as-is.
  static String _availabilityLabel(String availability) =>
      switch (availability) {
        SectionAvailability.available => 'Available',
        SectionAvailability.administrative => 'Administrative',
        SectionAvailability.partial => 'Partial',
        SectionAvailability.pending => 'Pending',
        SectionAvailability.withheld => 'Withheld',
        SectionAvailability.notApplicable => 'Not applicable',
        _ => 'Unavailable',
      };

  static String _availabilityTone(String availability) =>
      switch (availability) {
        SectionAvailability.available => 'success',
        SectionAvailability.administrative => 'neutral',
        SectionAvailability.partial => 'neutral',
        SectionAvailability.pending => 'neutral',
        SectionAvailability.withheld => 'warning',
        SectionAvailability.notApplicable => 'neutral',
        _ => 'warning',
      };

  List<Component> _sources() => [
    _card(
      icon: 'source',
      title: 'Source trail',
      children: [
        div(classes: 'table-scroll', [
          table(classes: 'asw-rpt__table', [
            thead([
              tr([
                th([Component.text('Source')]),
                th([Component.text('Role in this report')]),
                th([Component.text('This read')]),
              ]),
            ]),
            tbody([
              for (final (source, role, state) in const [
                (
                  'Step 2 business preferences',
                  'Declared business description',
                  'Loaded',
                ),
                (
                  'Property catalogue record',
                  'Listing facts and verification state',
                  'Loaded',
                ),
                (
                  'Analysed location evidence',
                  'Measured catchment, access and competitor metrics',
                  'Loaded when available',
                ),
                (
                  'Persisted SHAP explanation',
                  'Model association and feature attribution',
                  'Loaded when available',
                ),
                (
                  'Customer questionnaire responses',
                  'Customer questionnaire results approved for inclusion',
                  'Not attached',
                ),
              ])
                tr([
                  td([Component.text(source)]),
                  td([Component.text(role)]),
                  td([Component.text(state)]),
                ]),
            ]),
          ]),
        ]),
      ],
    ),
    _card(
      icon: 'report',
      title: 'Still missing from this report',
      trailing: Pill(
        report.missingInformation.isEmpty
            ? 'Nothing missing'
            : '${report.missingInformation.length}',
        tone: report.missingInformation.isEmpty ? 'success' : 'warning',
      ),
      children: [
        if (report.missingInformation.isEmpty)
          _emptyInline('Every section of this report is backed by stored data.')
        else
          ul(classes: 'asw-rpt__list asw-rpt__list--warn', [
            for (final gap in report.missingInformation)
              li([Component.text(gap)]),
          ]),
        p(classes: 'asw-rpt__note', [
          strong([Component.text('Export: ')]),
          Component.text(
            report.exportReason ??
                'A printable copy is produced by the browser print dialog.',
          ),
        ]),
      ],
    ),
    p(classes: 'asw-rpt__footnote', [
      Component.text(
        'This report is decision support. It is not verified fact, not '
        'regulatory advice, and not a prediction of business performance. '
        'Licensing, extraction, venting and grease-trap requirements still '
        'need official confirmation.',
      ),
    ]),
  ];

  // ------------------------------------------------------------------ pieces

  Component _kpi({
    required String icon,
    required String label,
    required String value,
    required String foot,
    String tone = 'blue',
  }) => div(classes: 'asw-rpt__kpi asw-rpt__kpi--$tone', [
    span(classes: 'asw-rpt__kpiicon', [Icon(icon, size: 'sm')]),
    span(classes: 'asw-rpt__kpilabel', [Component.text(label)]),
    span(classes: 'asw-rpt__kpivalue', [Component.text(value)]),
    span(classes: 'asw-rpt__kpifoot', [Component.text(foot)]),
  ]);

  Component _card({
    required String icon,
    required String title,
    required List<Component> children,
    Component? trailing,
  }) => section(classes: 'asw-rpt__card', [
    div(classes: 'asw-rpt__cardhead', [
      span(classes: 'asw-rpt__cardicon', [Icon(icon, size: 'sm')]),
      h3(classes: 'asw-rpt__cardtitle', [Component.text(title)]),
      ?trailing,
    ]),
    ...children,
  ]);

  Component _legend(String label, String tone, String text) =>
      div(classes: 'asw-rpt__legend', [
        StatusBadge(label, tone: tone),
        span(classes: 'asw-rpt__legendtext', [Component.text(text)]),
      ]);

  Component _def(String label, String value) => div(classes: 'asw-rpt__def', [
    dt([Component.text(label)]),
    dd([Component.text(value)]),
  ]);

  Component _empty({
    required String title,
    required String body,
    String? foot,
  }) => div(classes: 'asw-rpt__empty', [
    span(classes: 'asw-rpt__emptyicon', [Icon('info', size: 'sm')]),
    div(classes: 'asw-rpt__emptycopy', [
      strong([Component.text(title)]),
      p([Component.text(body)]),
      if (foot != null)
        span(classes: 'asw-rpt__emptyfoot', [Component.text(foot)]),
    ]),
  ]);

  Component _emptyInline(String text) =>
      div(classes: 'asw-rpt__emptyinline', [Component.text(text)]);

  /// The model's own `score_meaning` code, said in a sentence. The backend
  /// emits a machine token (`..._NOT_business_success_probability`) precisely
  /// so no surface can dress the index up as a success probability — printing
  /// the token raw is correct but unreadable, so the known token is expanded
  /// and anything unrecognised is passed through verbatim rather than guessed.
  static String _scoreMeaning(Object? value) {
    final raw = value is String ? value : '';
    if (raw.contains('NOT_business_success_probability')) {
      return "A research index of how strongly this location's measured "
          'features associate with the positive label in the training data. '
          'It is not a probability of business success, a revenue forecast, '
          'or a customer-volume estimate.';
    }
    return raw.isEmpty ? 'No score meaning was returned.' : raw;
  }

  static String _factorText(Object? factor) {
    if (factor is Map) {
      final label = factor['label'] ?? factor['feature'] ?? factor['name'];
      final value = factor['value'] ?? factor['shap'] ?? factor['contribution'];
      if (label != null && value != null) return '$label ($value)';
      if (label != null) return '$label';
    }
    return factor == null
        ? 'No single feature dominates this score.'
        : '$factor';
  }

  static String _number(Object? value) {
    if (value is num) {
      return value == value.roundToDouble()
          ? value.toStringAsFixed(0)
          : value.toStringAsFixed(2);
    }
    return value == null ? '—' : '$value';
  }

  /// An identifier shortened for prose. A full UUID in a sentence pushes the
  /// meaning off the line; the first twelve characters are enough to recognise
  /// a value a reader can look up in full elsewhere.
  static String _short(Object? value) {
    if (value is! String || value.isEmpty) return '—';
    return value.length <= 12 ? value : '${value.substring(0, 12)}…';
  }

  static String _date(String? iso) {
    if (iso == null || iso.length < 16) return 'just now';
    return iso.substring(0, 16).replaceFirst('T', ' ');
  }
}
