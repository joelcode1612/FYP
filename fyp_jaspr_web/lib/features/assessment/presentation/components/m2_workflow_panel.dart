import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart'
    show M2Draft, AppFailure, NetworkFailure, ResponseFormatFailure;

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/m2_presentation_groups.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_sample_guidance.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/guided_assessment_presentation.dart';
// The four stage panels this file used to import (the BDJ objective proposals,
// the research candidate panel, the Stage 4 question review and the Stage 5
// questionnaire preview) were mounted only by the standalone branches removed
// above. The files themselves are untouched: ``research_workflow_panel.dart``
// keeps its own tests, and the other three are still mounted by the stage pages.
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart'
    show ActionButton, Skeleton;
import 'package:sitewise_jaspr_web/shared/presentation/components/map_dom.dart'
    show scrollDomIntoView;

/// PROJECT1 M2 research workflow surface.
///
/// Every value shown here comes from the authenticated FastAPI M2 router
/// (`/api/v1/m2/...`). Nothing is seeded from fixtures, and no step invents a
/// result when a call fails:
///
/// * questions and saved answers come from `GET /m2/assessments/{id}`
/// * answers are written by `PUT /m2/assessments/{id}/answers/{item_key}`
/// * confirmation is `POST /m2/assessments/{id}/review` then `.../confirm`
/// * subsequent research stages use the governed panels for objective proposals,
///   question review and questionnaire preview. Declaration confirmation does
///   not run BDJ or authorize question generation.
///
/// Activity History is a separate read-only surface and is linked, not
/// duplicated here.
class M2WorkflowPanel extends StatefulComponent {
  /// Optional deep link to one saved M2 assessment.
  final String assessmentId;

  /// DEF-11: when true the panel refuses to adopt any M2 assessment that was not
  /// named explicitly.
  ///
  /// Embedded in an assessment-specific workspace the "most recent assessment"
  /// fallback is wrong: it silently shows one assessment's answers under another
  /// assessment's heading.
  ///
  /// With this flag set and no [assessmentId], the panel renders an unbound
  /// notice and no editor, so an unlinked assessment cannot save M2 answers.
  final bool requireExplicitId;

  /// True when the panel is one section of the Assessment workspace.
  ///
  /// The standalone `/entrepreneur/m2-workflow` route was retired: the
  /// Assessment workspace is the only production surface, and it always mounts
  /// this panel embedded. The non-embedded branches below are therefore
  /// unreachable from the application; they are retained only until the owner
  /// decides whether their governed Stage 2/4/5 surfaces have a workspace
  /// equivalent. Nothing was deleted, and their services, records and
  /// permissions are untouched.
  final bool embedded;
  final String? marketplaceAssessmentId;

  /// V3 is a presentation choice only; the saved instrument remains authoritative.
  final bool presentationV3;
  final String propertyId;
  final void Function()? onDeclarationChanged;

  /// Called only after the whole Stage 2 sequence succeeds: answers saved,
  /// confirmation current, BCB verified and the host's readiness guard passed.
  ///
  /// The panel never navigates itself and never calls this on a write receipt
  /// alone. The host owns navigation and re-checks readiness before opening
  /// Stage 3, so a failed confirmation or a held BCB leaves the owner here.
  final void Function()? onSubmittedToStage3;

  /// Reports the loaded instrument so the host can retire its older
  /// workspace-level Continue control on Restored V3. The panel remains the
  /// only Stage 2 submission surface for that instrument.
  final void Function(bool restoredV3)? onInstrumentResolved;

  /// Called when answers were stored but the declaration was **not** confirmed.
  ///
  /// A tick is a write, not a confirmation. Stage 2 completes on the
  /// confirmation alone, so the assessment record and the readiness envelope
  /// are unchanged by a saved answer -- firing [onDeclarationChanged] for one
  /// made a single radio tick re-read the whole assessment and remount the
  /// page around the form, which is what the owner saw as a page reload.
  final void Function()? onAnswerSaved;
  final void Function()? onDeclarationEditing;

  const M2WorkflowPanel({
    super.key,
    this.assessmentId = '',
    this.requireExplicitId = false,
    this.embedded = false,
    this.marketplaceAssessmentId,
    this.presentationV3 = true,
    this.propertyId = '',
    this.onDeclarationChanged,
    this.onSubmittedToStage3,
    this.onInstrumentResolved,
    this.onAnswerSaved,
    this.onDeclarationEditing,
  });

  @override
  State<M2WorkflowPanel> createState() => _M2WorkflowState();
}

class _M2WorkflowState extends State<M2WorkflowPanel> {
  bool busy = true;
  String? error;
  String notice = '';

  /// Announces a persisted change to the assessment this panel belongs to.
  ///
  /// This panel publishes and never subscribes, on purpose. It owns the owner's
  /// in-progress draft (`_editorState`, `_draft`), and reloading on an unrelated
  /// change — a question decision recorded elsewhere, an execution finishing —
  /// would discard answers the owner has typed but not yet saved. A declaration
  /// confirmation is announced so every *other* surface (the workspace count,
  /// the stage rail, Stage 3's readiness) re-reads immediately.
  void _announce(String reason) {
    final id = component.marketplaceAssessmentId;
    if (id == null || id.isEmpty) return;
    AssessmentChangeBus.instance.notify(id, reason: reason);
  }

  List<Map<String, dynamic>> _assessments = const [];
  List<Map<String, dynamic>> _instruments = const [];
  M2Draft? _draft;
  String _selected = '';

  /// DEF-11: true when the panel is embedded and was given no verified M2 id.
  /// While set, no editor is rendered and therefore no answer can be saved.
  bool _unbound = false;

  // Per-item editor state: every item keeps its own state / codes / text so
  // switching between questions never loses an unsaved edit.
  final Map<String, String> _editorState = {};
  final Map<String, List<String>> _editorCodes = {};
  final Map<String, String> _editorText = {};

  /// COMPOSITE answers carry one value per declared field, so neither the
  /// single-code nor the single-text map can hold them. Values are stored in the
  /// shape the backend `value_schema` declares: String for ENUM/TEXT/AMOUNT_MYR,
  /// List&lt;String&gt; for MULTI, List&lt;Map&gt; for LIST. The schema, not this
  /// file, decides what exists — there is no second copy of the questionnaire.
  final Map<String, Map<String, dynamic>> _editorComposite = {};

  /// Questions the entrepreneur has actually touched in this session.
  ///
  /// Seeding an editor is not an edit. Without this, every unanswered question
  /// starts life as state ANSWERED while its stored state is empty, so a freshly
  /// opened assessment reported eleven dirty items and Save wrote eleven
  /// revisions of nothing.
  final Set<String> _touched = {};

  /// Set once a save round completes, so the status can name the revision
  /// without putting it in the primary message.
  int? _savedRevision;

  /// Autosave is enabled only for the assessment-embedded questionnaire.
  /// A generation token debounces rapid selections and text edits; requests are
  /// serialized by _saveAllDirty to preserve the M2 optimistic-revision contract.
  int _autoSaveTicket = 0;
  bool _autoSaveInFlight = false;
  bool _autoSaveQueued = false;
  bool _pauseReady = false;

  /// Kept for standalone M2 workflow's manual discard-edits action.
  ///
  /// The staged layout below does not render that action, so nothing assigns
  /// this field today. It is retained rather than deleted because the discard
  /// path is expected to return with the staged editor; removing it would also
  /// remove the only record of what the action was for.
  // ignore: unused_field
  bool _discardArmed = false;

  /// Whether the read-only review summary is expanded.
  bool _showReview = false;
  int? _reviewedRevision;

  /// Which instrument item the question card shows. The instrument decides how
  /// many there are; this index is only the position on screen.
  int _itemIndex = 0;

  /// The guided questionnaire holds the *identity* of the question on screen,
  /// not its position.
  ///
  /// Deterministic adaptive routing can add or drop questions between two
  /// answers, so an index would silently slide onto a different question.
  /// Keeping the item key means the same question stays on screen, and a key
  /// that is no longer applicable falls back to the first question.
  String? _guidedKey;
  bool _guidedReviewing = false;

  /// Supporting-details disclosure. `null` follows the default (closed on a
  /// question, open on the answer review); a value records what the owner did.
  bool? _supportOpen;
  final Set<String> _openSupportSections = {};

  final Set<String> _openM2Groups = {'location'};

  Map<String, dynamic>? _worksheet;

  /// UI-01: finding decisions persisted for the current revision, by finding id.
  /// Only codes the backend accepts are ever stored here.
  Map<String, String> _decisions = {};
  Map<String, dynamic>? _confirmation;

  /// The newest confirmation row, even when it is no longer current.
  ///
  /// `_confirmation` is only ever set for the revision currently saved. This
  /// field exists so the single Stage 2 action can tell "never confirmed" from
  /// "confirmed an earlier revision / confirmed then edited", which are the two
  /// states that must offer *re*confirmation rather than confirmation.
  Map<String, dynamic>? _latestConfirmation;

  Map<String, dynamic>? _contextStatus;

  /// The exact AI-processing terms this release discloses, read from the
  /// server. The client never composes them: it shows what it was given and
  /// echoes it back unchanged, because the server refuses any disagreement.
  Map<String, dynamic>? _aiDisclosure;
  String? _aiDisclosureError;

  /// The owner's AI-processing decision for the next confirmation.
  ///
  /// Starts false, always. The snapshot records an omitted control as
  /// NOT_GRANTED, so a pre-checked box would turn "did nothing" into a grant —
  /// and no consent may ever be inferred from the act of confirming.
  bool _aiConsent = false;

  /// Guided Stage 2 — one authoritative question at a time.
  ///
  /// The question sequence is the backend's own `M2Draft.items` order, narrowed
  /// to the questions the server currently reports as applicable. Nothing here
  /// decides applicability or routing: `applicable` and `effective_required` are
  /// read from the response, so when deterministic adaptive routing changes the
  /// sequence the count on screen changes with it.
  ///
  /// Supplementary composite fields are grouped into collapsible sections below
  /// the question instead of being rendered beside the first question, and the
  /// last screen is the answer review with the single Stage 2 submission action.
  Component _guidedDeclaration() {
    final draft = _draft!;
    final all = _items;
    final declared = [
      for (final item in all)
        if (guidedIsMainQuestion('${item['item_key']}')) item,
    ];
    // A payload without main questions keeps its previous grouped presentation
    // rather than an empty guided shell.
    if (declared.isEmpty) return _groupedDeclaration();

    final sequence = [
      for (final item in declared)
        if (_guidedInSequence(item)) item,
    ];
    final questions = sequence.isEmpty ? declared : sequence;

    bool answered(Map<String, dynamic> entry) =>
        !_isDirty(entry) &&
        draft.answers['${entry['item_key']}']?['answer_state'] == 'ANSWERED';

    final index = _guidedIndexOf(questions);
    final item = questions[index];
    final key = '${item['item_key']}';
    // Hold the question that is actually on screen. Without this the pointer
    // would stay unset, and a rebuild triggered by the autosave that stored the
    // answer would re-resolve the sequence and move the respondent off the
    // question they were reading. Moving on is an explicit Continue press,
    // never a side effect of persistence. Re-pinning is a no-op once the key is
    // held, and it repairs the pointer if adaptive routing dropped the question
    // that was previously shown.
    _guidedKey = key;

    final answeredCount = questions.where(answered).length;
    final outstanding = questions
        .where(
          (entry) => entry['effective_required'] == true && !answered(entry),
        )
        .length;
    final adaptive = [
      for (final entry in questions)
        if (_guidedGroupId('${entry['item_key']}') == 'adaptive') entry,
    ];
    final adaptiveAnswered = adaptive.where(answered).length;
    final confirmed = _m2StatusLabel() == 'Confirmed' && _dirtyCount() == 0;

    // CP-02: forward navigation is a function of persisted state, never a
    // constant. A required question must be answered *and* saved; an answer
    // still being written keeps the control disabled so a Continue press can
    // never race the request that stores it.
    final saving = busy || _autoSaveInFlight;
    final required = item['effective_required'] == true;
    final mode = _cardMode(item);
    final canContinue = _guidedReviewing ||
        (!saving &&
            !_isDirty(item) &&
            (answered(item) || !required || mode == 'no_input'));

    return div(classes: 'guided-m2', [
      div(classes: 'guided-m2__main stack stack--md', [
        if (error != null)
          div(
            classes: 'guided-m2__alert',
            attributes: const {'role': 'alert'},
            [Component.text(error!)],
          ),
        if (notice.isNotEmpty)
          p(classes: 'guided-m2__note', [Component.text(notice)]),
        if (_instrumentVersion == 'M2V2-20261122-1' &&
            component.marketplaceAssessmentId != null)
          ActionButton(
            'Switch to Restored V3',
            onClick: busy || _dirtyCount() > 0 ? null : _switchToRestoredV3,
          ),
        div(classes: 'guided-m2__card guided-card', [
          _guidedTop(key, index, answeredCount, questions.length),
          _guidedSegments(questions.length, answeredCount),
          if (_guidedReviewing)
            _guidedReview(questions, outstanding)
          else
            _itemEditor(
              draft,
              item,
              index,
              questions.length,
              showNavigation: false,
              guided: true,
              showHeader: false,
            ),
          _guidedFooter(
            item,
            canContinue,
            answered(item),
            index,
            questions.length,
            questions,
          ),
          _guidedSupportingDetails(expanded: _guidedReviewing),
          // Technical provenance stays available, collapsed, instead of being
          // the first line of the questionnaire.
          details(classes: 'guided-m2__provenance', [
            summary([Component.text('Questionnaire details')]),
            p([
              Component.text(
                'Instrument ${_instrumentVersion ?? '—'} · saved revision '
                '${draft.revision}',
              ),
            ]),
          ]),
        ]),
        // Autosave state and Pause live with the questionnaire, not in a
        // separate branch that only the non-presentation layout reached.
        _saveBar(),
        // Exactly one Stage 2 action, offered on the final review screen only.
        if (_isRestoredV3 && _guidedReviewing) _stage2ActionSection(),
      ]),
      aside(classes: 'guided-m2__rail', [
        _guidedProgressCard(
          answered: answeredCount,
          total: questions.length,
          outstanding: outstanding,
          adaptiveAnswered: adaptiveAnswered,
          adaptiveTotal: adaptive.length,
          confirmed: confirmed,
          firstKey: questions.isEmpty ? null : '${questions.first['item_key']}',
        ),
        _guidedPropertyCard(),
        _guidedAnswerCard(draft),
      ]),
    ]);
  }

  /// Whether the server currently places this main question in the sequence.
  ///
  /// `answerable` covers the normal case; `no_input` is kept so an instrument
  /// that declares a question without a control is still visible with its
  /// explanation instead of silently disappearing. `inapplicable` and
  /// `waiting` are excluded: one is excluded by routing, the other cannot be
  /// answered yet, and neither may block or lengthen the questionnaire.
  bool _guidedInSequence(Map<String, dynamic> item) {
    final mode = _cardMode(item);
    return mode == 'answerable' || mode == 'no_input';
  }

  /// Position of the held question inside the current sequence.
  ///
  /// The held key always wins while it is still part of the sequence, so an
  /// adaptive change never yanks the respondent off the question they are
  /// reading, and answering a question never advances by itself — only an
  /// explicit Continue or Previous press moves the pointer. A sequence that no
  /// longer contains the held question falls back to the first question.
  int _guidedIndexOf(List<Map<String, dynamic>> sequence) {
    final key = _guidedKey;
    if (key == null) return 0;
    final found = sequence.indexWhere((it) => '${it['item_key']}' == key);
    return found < 0 ? 0 : found;
  }

  void _goToQuestion(List<Map<String, dynamic>> sequence, int index) {
    if (index < 0 || index >= sequence.length) return;
    _guidedKey = '${sequence[index]['item_key']}';
  }

  /// The presentation group id the instrument places this key in, or null.
  String? _guidedGroupId(String key) {
    for (final group in _presentationGroups) {
      if (group.itemKeys.contains(key)) return group.id;
    }
    return null;
  }

  /// The compact category label comes from the instrument's own presentation
  /// group, so M2V2 and Restored V3 both describe themselves with the server's
  /// grouping rather than a hardcoded V3 label.
  String _guidedGroupCategory(String key) {
    for (final group in _presentationGroups) {
      if (group.itemKeys.contains(key)) return group.title;
    }
    return guidedCategory(key);
  }

  Component _guidedTop(String key, int index, int answered, int total) => div(
        classes: 'guided-m2__top',
        [
          span(
            classes: 'guided-m2__kicker',
            [
              Component.text(
                _guidedReviewing
                    ? 'Review'
                    : _guidedGroupCategory(key),
              ),
            ],
          ),
          span(
            classes: 'guided-m2__count',
            [
              Component.text(
                _guidedReviewing
                    ? 'Review · $answered of $total answered'
                    : 'Question ${index + 1} of $total',
              ),
            ],
          ),
        ],
      );

  Component _guidedSegments(int total, int answered) => div(
        classes: 'guided-m2__segments',
        attributes: {
          'role': 'progressbar',
          'aria-valuemin': '0',
          'aria-valuemax': '$total',
          'aria-valuenow': '$answered',
          'aria-label': 'Business questions answered',
        },
        [
          for (var i = 0; i < total; i++)
            span(
              classes: 'guided-m2__segment${i < answered ? ' is-done' : ''}',
              const [],
            ),
        ],
      );

  Component _guidedFooter(
    Map<String, dynamic> item,
    bool canContinue,
    bool isSaved,
    int index,
    int total,
    List<Map<String, dynamic>> sequence,
  ) {
    final savingNow = busy || _autoSaveInFlight;
    final status = _guidedStatusText(item, isSaved);
    final onLast = index == total - 1;
    return div(classes: 'guided-m2__footer', [
      // On the review screen the forward control already returns to the
      // questions, so a second "Previous" beside it would be the same action
      // twice with two different labels.
      if (!_guidedReviewing)
        ActionButton(
          'Previous',
          variant: 'secondary',
          icon: 'arrow_back',
          onClick: index == 0
              ? null
              : () => setState(() => _goToQuestion(sequence, index - 1)),
        ),
      span(
        classes: 'guided-m2__status${isSaved && !savingNow ? ' is-saved' : ''}',
        [Component.text(status)],
      ),
      ActionButton(
        _guidedReviewing
            ? 'Back to questions'
            : onLast
                ? 'Review answers'
                : 'Continue',
        icon: 'arrow_forward',
        onClick: canContinue
            ? () => setState(() {
                  if (_guidedReviewing) {
                    _guidedReviewing = false;
                  } else if (onLast) {
                    _guidedReviewing = true;
                  } else {
                    _goToQuestion(sequence, index + 1);
                  }
                })
            : null,
      ),
    ]);
  }

  String _guidedStatusText(Map<String, dynamic> item, bool isSaved) {
    final savingNow = busy || _autoSaveInFlight;
    final mode = _cardMode(item);
    final required = item['effective_required'] == true;
    if (savingNow || _isDirty(item)) return 'Saving answer…';
    if (isSaved) return '✓ Answer saved';
    if (mode == 'no_input') {
      return 'This question has no input in this instrument';
    }
    return !required
        ? 'Optional — you can continue'
        : 'Select an answer to continue';
  }

  Component _guidedProgressCard({
    required int answered,
    required int total,
    required int outstanding,
    required int adaptiveAnswered,
    required int adaptiveTotal,
    required bool confirmed,
    required String? firstKey,
  }) =>
      div(
        classes: 'guided-m2__panel',
        [
          h3([Component.text('Your progress')]),
          div(classes: 'guided-m2__big', [
            Component.text('$answered / $total'),
          ]),
          p(classes: 'small asw-muted', [
            Component.text('Main questions answered'),
          ]),
          _guidedSegments(total, answered),
          div(classes: 'guided-m2__row', [
            span([Component.text('Required outstanding')]),
            span([
              Component.text(
                outstanding == 0 ? 'None' : '$outstanding answer(s)',
              ),
            ]),
          ]),
          div(classes: 'guided-m2__row', [
            span([Component.text('Questions')]),
            span([Component.text('$answered of $total answered')]),
          ]),
          // Question completion is not declaration confirmation: the first is
          // about answers, the second about a persisted snapshot the server
          // produced. They are shown as two separate facts.
          div(classes: 'guided-m2__row', [
            span([Component.text('Declaration')]),
            span([
              Component.text(confirmed ? 'Confirmed' : 'Not confirmed'),
            ]),
          ]),
          if (adaptiveTotal > 0)
            div(classes: 'guided-m2__row', [
              span([Component.text('Adaptive follow-up')]),
              span([
                Component.text('$adaptiveAnswered of $adaptiveTotal answered'),
              ]),
            ]),
          ActionButton(
            'Review from first question',
            variant: 'secondary',
            onClick: () => setState(() {
              // Navigation only: no answer, revision or confirmation changes.
              _guidedKey = firstKey;
              _guidedReviewing = false;
            }),
          ),
        ],
      );

  Component _guidedPropertyCard() {
    final id = component.propertyId.trim();
    return div(classes: 'guided-m2__panel', [
      h3([Component.text('Selected property')]),
      if (id.isEmpty)
        p(classes: 'small asw-muted', [
          Component.text('No property id was supplied by this assessment.'),
        ])
      else ...[
        div(classes: 'guided-m2__row', [
          span([Component.text('Assessment property')]),
          span([Component.text(id)]),
        ]),
        p(classes: 'small asw-muted', [
          Component.text('Property details remain on the property page.'),
        ]),
      ],
    ]);
  }

  Component _guidedAnswerCard(M2Draft draft) {
    // The three declarations the rest of the workspace reads back: what the
    // business is, who it serves and what a customer is expected to spend.
    const labelled = <(String, String)>[
      ('Business concept', 'F2'),
      ('Target customers', 'F3'),
      ('Expected spending', 'F4'),
    ];
    final rows = <Component>[];
    for (final (label, key) in labelled) {
      final item = _items
          .where((entry) => '${entry['item_key']}' == key)
          .firstOrNull;
      if (item == null) continue;
      rows.add(div(classes: 'guided-m2__row', [
        span([Component.text(label)]),
        span([Component.text(_answerDisplay(item))]),
      ]));
    }
    return div(classes: 'guided-m2__panel', [
      h3([Component.text('Your answers')]),
      if (rows.isEmpty)
        p(classes: 'small asw-muted', [
          Component.text('No business concept has been saved yet.'),
        ])
      else
        ...rows,
      p(classes: 'small asw-muted', [
        Component.text('Return to a previous question to change it.'),
      ]),
    ]);
  }

  /// Supporting business details as collapsible sections.
  ///
  /// These are the instrument's own supplementary composite items, grouped into
  /// the six declarations the entrepreneur recognises. They are optional, they
  /// never gate a main question, and they stay reachable from the answer review
  /// — which is why the card is open on the review screen.
  Component _guidedSupportingDetails({required bool expanded}) {
    final sections = _guidedSupportSections();
    if (sections.isEmpty) return div(const []);
    final open = _supportOpen ?? expanded;
    return div(classes: 'guided-m2__support', [
      button(
        classes: 'guided-m2__support-head',
        attributes: {'type': 'button', 'aria-expanded': '$open'},
        onClick: () => setState(() => _supportOpen = !open),
        [
          span(
            classes: 'material-symbols-outlined',
            [Component.text('tune')],
          ),
          span(classes: 'guided-m2__support-title', [
            Component.text('Supporting business details'),
          ]),
          span(classes: 'guided-m2__support-note', [
            Component.text('Optional · add only what you already know'),
          ]),
          span(
            classes: 'material-symbols-outlined guided-m2__support-caret',
            [Component.text(open ? 'expand_less' : 'expand_more')],
          ),
        ],
      ),
      if (open)
        div(classes: 'guided-m2__support-body', [
          p(classes: 'guided-m2__hint', [
            Component.text(
              'These details add context to your declaration. They are not '
              'additional questions and nothing here blocks submission.',
            ),
          ]),
          for (final section in sections) _guidedSupportSection(section),
        ]),
    ]);
  }

  List<_GuidedSupport> _guidedSupportSections() {
    final out = <_GuidedSupport>[];
    Map<String, dynamic>? find(String key) {
      for (final item in _items) {
        if ('${item['item_key']}' == key) return item;
      }
      return null;
    }

    final details = find('V3_DETAILS');
    if (details != null && _applicable(details)) {
      final names = {
        for (final field in _compositeFields(details)) '${field['name']}',
      };
      void add(String title, List<String> fields, String hint) {
        final present = [
          for (final name in fields)
            if (names.contains(name)) name,
        ];
        if (present.isEmpty) return;
        out.add(_GuidedSupport(title, hint, details, present));
      }

      add(
        'Planned products',
        const ['products'],
        'The food and drink you plan to sell.',
      );
      add(
        'Service formats',
        const ['services'],
        'How customers will receive what you sell.',
      );
      add(
        'Business features',
        const ['features'],
        'Anything the outlet will offer customers.',
      );
      add(
        'Intended customer occasions',
        const ['occasion'],
        'When customers are most likely to visit.',
      );
      // The exact offer keeps its own gate: product, portion, price,
      // fulfilment and charge appear only once the offer is declared, and
      // pricing exploration stays a separate declaration.
      add(
        'Exact priced offer',
        const ['exact', 'product', 'portion', 'price', 'fulfil', 'charges'],
        'Only complete this if you have already decided a specific priced '
            'offer. Exploring prices does not require it.',
      );
    }

    final setup = find('V3_SETUP');
    if (setup != null && _applicable(setup)) {
      final fields = [
        for (final field in _compositeFields(setup)) '${field['name']}',
      ];
      if (fields.isNotEmpty)
        out.add(
          _GuidedSupport(
            'Monthly rental limit',
            'A ceiling for the rent you would commit to. It is not a '
                'commitment and it does not replace the spending range.',
            setup,
            fields,
          ),
        );
    }

    // Any other non-main item stays reachable: it is a field the instrument
    // added, and this file must not decide it is not worth showing. Its own
    // question text becomes the section title, and it renders with the same
    // schema-driven control as everywhere else.
    for (final item in _items) {
      final key = '${item['item_key']}';
      if (guidedIsMainQuestion(key)) continue;
      if (key == 'V3_DETAILS' || key == 'V3_SETUP') continue;
      if (!_applicable(item)) continue;
      out.add(
        _GuidedSupport(
          '${item['title'] ?? item['question_text'] ?? key}',
          '',
          item,
          const [],
        ),
      );
    }
    return out;
  }

  Component _guidedSupportSection(_GuidedSupport section) {
    final key = '${section.item['item_key']}';
    final draft = _draft!;
    final values = _editorComposite[key] ?? const <String, dynamic>{};
    final open = _openSupportSections.contains(section.title);
    if (key == 'V3_SETUP') {
      return _rentalBudgetSection(section, open);
    }
    final fields = _compositeFields(section.item);
    final answered = draft.answers[key]?['answer_state'] == 'ANSWERED';
    final wholeItem = section.fields.isEmpty;
    final provided = wholeItem
        ? (answered ? 1 : 0)
        : section.fields.where((name) {
            Map<String, dynamic>? field;
            for (final candidate in fields) {
              if ('${candidate['name']}' == name) field = candidate;
            }
            if (field == null) return false;
            return _compositeFilled('${field['type']}', values[name]);
          }).length;
    final total = wholeItem ? 1 : section.fields.length;
    return div(classes: 'guided-m2__section', [
      button(
        classes: 'guided-m2__section-head',
        attributes: {'type': 'button', 'aria-expanded': '$open'},
        onClick: () => setState(() {
          if (open) {
            _openSupportSections.remove(section.title);
          } else {
            _openSupportSections.add(section.title);
          }
        }),
        [
          span(classes: 'guided-m2__section-title', [
            Component.text(section.title),
          ]),
          span(
            classes: 'guided-m2__section-state${provided > 0 ? ' is-set' : ''}',
            [
              Component.text(
                provided == 0
                    ? 'Not provided'
                    : '$provided of $total answered',
              ),
            ],
          ),
          span(
            classes: 'material-symbols-outlined',
            [Component.text(open ? 'expand_less' : 'expand_more')],
          ),
        ],
      ),
      if (open)
        div(classes: 'guided-m2__section-body', [
          if (section.hint.isNotEmpty)
            p(classes: 'guided-m2__hint', [Component.text(section.hint)]),
          if (wholeItem)
            _itemEditor(
              draft,
              section.item,
              0,
              1,
              showNavigation: false,
              guided: true,
              showHeader: false,
              showPrompt: false,
            )
          else
            _compositeEditor(
              section.item,
              only: section.fields,
              showActions: false,
            ),
        ]),
    ]);
  }

  /// The optional rental limit keeps the instrument's V3_SETUP identity and
  /// autosave; only its presentation is specialised here. The header reads the
  /// persisted answer, while the body reads the live editor map.
  Component _rentalBudgetSection(_GuidedSupport section, bool open) {
    final item = section.item;
    final draft = _draft!;
    final answer = draft.answers['V3_SETUP'];
    final saved = answer is Map
        ? (answer['value_json'] ?? answer['value'])
        : null;
    final savedAmount = saved is Map ? saved['budget'] : null;
    final savedText = savedAmount is String
        ? savedAmount.trim()
        : savedAmount is num
        ? '$savedAmount'
        : '';
    final isSaved =
        answer is Map &&
        answer['answer_state'] == 'ANSWERED' &&
        savedText.isNotEmpty;
    final heading = savedText.isEmpty
        ? 'Not provided'
        : 'RM ${_formatRentalAmount(savedText)} / month';
    final status = _guidedStatusText(item, isSaved);
    return div(classes: 'guided-m2__section guided-m2__rental-budget', [
      button(
        classes: 'guided-m2__section-head guided-m2__rental-budget__head',
        attributes: {'type': 'button', 'aria-expanded': '$open'},
        onClick: () => setState(() {
          if (open) {
            _openSupportSections.remove(section.title);
          } else {
            _openSupportSections.add(section.title);
          }
        }),
        [
          span(
            classes: 'material-symbols-outlined guided-m2__rental-budget__icon',
            attributes: const {'aria-hidden': 'true'},
            [Component.text('account_balance_wallet')],
          ),
          span(
            classes: 'guided-m2__section-title guided-m2__rental-budget__title',
            [Component.text('Monthly Rental Budget')],
          ),
          span(classes: 'guided-m2__rental-budget__optional', [
            Component.text('Optional'),
          ]),
          span(
            classes:
                'guided-m2__section-state guided-m2__rental-budget__state'
                '${savedText.isEmpty ? '' : ' is-set'}',
            [Component.text(heading)],
          ),
          span(
            classes: 'material-symbols-outlined',
            attributes: const {'aria-hidden': 'true'},
            [Component.text(open ? 'expand_less' : 'expand_more')],
          ),
        ],
      ),
      if (open)
        div(classes: 'guided-m2__section-body guided-m2__rental-budget__body', [
          p(classes: 'guided-m2__rental-budget__question', [
            Component.text(
              'What is the maximum monthly rent you would consider for '
              'your business premises?',
            ),
          ]),
          _compositeEditor(item, only: section.fields, showActions: false),
          span(
            classes:
                'guided-m2__status guided-m2__rental-budget__status'
                '${isSaved ? ' is-saved' : ''}',
            attributes: const {'role': 'status', 'aria-live': 'polite'},
            [Component.text(status)],
          ),
          p(classes: 'guided-m2__hint guided-m2__rental-budget__guidance', [
            Component.text(
              'This amount is optional. It records a ceiling for '
              'research, not a rental commitment.',
            ),
          ]),
        ]),
    ]);
  }

  String _formatRentalAmount(String raw) {
    final parts = raw.trim().split('.');
    final whole = parts.first;
    final grouped = whole.replaceAllMapped(
      RegExp(r'\B(?=(\d{3})+(?!\d))'),
      (match) => ',',
    );
    if (parts.length == 2 && parts[1] == '00') return grouped;
    return parts.length == 2 ? '$grouped.${parts[1]}' : grouped;
  }

  /// A compact review of the questions in the current sequence, with an Edit
  /// action that returns to the actual server-provided question rather than a
  /// mock card.
  Component _guidedReview(
    List<Map<String, dynamic>> questions,
    int outstanding,
  ) {
    final rows = <Component>[
      for (final item in questions)
        _guidedReviewRow(
          guidedHeading('${item['item_key']}', '${item['question_text'] ?? ''}'),
          _answerDisplay(item),
          () => setState(() {
            _guidedKey = '${item['item_key']}';
            _guidedReviewing = false;
          }),
        ),
    ];
    return div(classes: 'guided-m2__review', [
      h2([Component.text('Review your business description')]),
      p(classes: 'guided-m2__hint', [
        Component.text(
          'Check what you saved. Submitting confirms these answers and '
          'prepares the research objectives stage.',
        ),
      ]),
      if (outstanding > 0)
        div(
          classes: 'guided-m2__alert',
          attributes: const {'role': 'alert'},
          [
            Component.text(
              '$outstanding required answer(s) are still outstanding. Answer '
              'them before submitting.',
            ),
          ],
        ),
      ...rows,
    ]);
  }

  Component _guidedReviewRow(String title, String value, VoidCallback edit) =>
      div(classes: 'guided-m2__review-row', [
        div([
          h4([Component.text(title)]),
          p([Component.text(value)]),
        ]),
        ActionButton('Edit', variant: 'secondary', onClick: edit),
      ]);

  /// The saved answer in the server's own option language. Never a seeded or
  /// guessed value: an unanswered item says so explicitly.
  String _answerDisplay(Map<String, dynamic> item) {
    final key = '${item['item_key']}';
    final answer = _draft?.answers[key];
    if (answer == null || answer['answer_state'] != 'ANSWERED') {
      return 'Not answered';
    }
    final values = answer['value_json'];
    if (values is List) {
      if (values.isEmpty) return 'Not answered';
      return values.map((v) => _optionLabel(item, '$v')).join(', ');
    }
    final text = '$values';
    return text.isEmpty ? 'Not answered' : _optionLabel(item, text);
  }

  String _optionLabel(Map<String, dynamic> item, String code) {
    final labels = item['option_labels'];
    if (labels is Map && labels[code] != null) return '${labels[code]}';
    for (final option in _options(item)) {
      if ('${option['code']}' == code) return '${option['label'] ?? code}';
    }
    return code;
  }

  Component? _guidedHintSpan(String key, String code) {
    final hint = guidedOptionHint(key, code);
    return hint == null
        ? null
        : span(classes: 'guided-m2__answer-hint', [Component.text(hint)]);
  }

  /// The deterministic draft concept for the currently saved revision.
  ///
  /// Read-only by contract: the endpoint behind it creates no confirmation and
  /// no persisted business context, so reading it is not a step towards
  /// confirming and cannot make the M2-21 control legal by accident. It is
  /// labelled with the revision it was built from, and dropped the moment the
  /// draft moves on, so the card can never describe a revision that is no
  /// longer saved.
  Map<String, dynamic>? _conceptPreview;
  String? _conceptPreviewError;
  bool _conceptPreviewLoading = false;
  int _conceptPreviewTicket = 0;

  int _request = 0;

  @override
  void initState() {
    super.initState();
    _selected = component.assessmentId;
    Future.microtask(_bootstrap);
  }

  // --- loading -------------------------------------------------------------

  Future<void> _bootstrap() async {
    final request = ++_request;
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      final rows = await AppLocator.m2.assessments();
      if (!mounted || request != _request) return;
      _assessments = rows;

      // DEF-11: embedded mode never adopts an assessment it was not given.
      // No `rows.first`, no "newest", no owner match — an unverified link is
      // reported as unbound instead of guessed.
      if (component.requireExplicitId && _selected.isEmpty) {
        if (rows.isEmpty) {
          _instruments = await AppLocator.m2.instruments();
          if (!mounted || request != _request) return;
        }
        setState(() => _unbound = true);
        return;
      }

      if (rows.isEmpty) {
        _instruments = await AppLocator.m2.instruments();
        if (!mounted || request != _request) return;
      } else {
        final id = _selected.isNotEmpty
            ? _selected
            : rows.first['id'] as String;
        await _openInternal(id, request);
        return;
      }
    } catch (_) {
      if (mounted && request == _request) {
        setState(() {
          error =
              'The M2 service did not return saved assessments or instruments. '
              'No substitute questionnaire was loaded. The M2 router is only '
              'mounted when M2_UPSTREAM_ENABLED is true and its database '
              'target resolves to Dss.';
        });
      }
    } finally {
      if (mounted && request == _request) setState(() => busy = false);
    }
  }

  Future<void> _switchToRestoredV3() async {
    final draft = _draft;
    if (draft == null ||
        component.marketplaceAssessmentId == null ||
        busy ||
        _dirtyCount() > 0)
      return;
    setState(() => busy = true);
    try {
      final response = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/${draft.id}/restored-v3-switch',
        method: 'POST',
        body: {
          'marketplace_assessment_id': component.marketplaceAssessmentId,
          'expected_revision': draft.revision,
        },
      );
      final body = response['body'];
      if (response['ok'] != true ||
          body is! Map ||
          body['m2_assessment_id'] is! String) {
        throw StateError(
          'The versioned switch was not confirmed. Your existing questionnaire remains available.',
        );
      }
      await _openInternal(body['m2_assessment_id'] as String, ++_request);
      component.onDeclarationChanged?.call();
      _announce('RESTORED_V3_VERSIONED_SWITCH');
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _open(String id) async {
    final request = ++_request;
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      await _openInternal(id, request);
    } catch (_) {
      if (mounted && request == _request) {
        setState(() => error = 'This saved M2 assessment could not be loaded.');
      }
    } finally {
      if (mounted && request == _request) setState(() => busy = false);
    }
  }

  Future<void> _openInternal(String id, int request) async {
    final draft = await AppLocator.m2.read(id);
    if (!mounted || request != _request) return;
    setState(() {
      _selected = id;
      _draft = draft;
      _worksheet = null;
      _decisions = {};
      _confirmation = null;
      _latestConfirmation = null;
      _contextStatus = null;
      // A preview belongs to one assessment at one revision. Opening another
      // assessment must not leave the previous concept on screen, even for the
      // moment before its own preview arrives.
      _conceptPreview = null;
      _conceptPreviewError = null;
      _itemIndex = 0;
      _seedEditors(draft);
    });
    component.onInstrumentResolved?.call(_isRestoredV3);
    // The preview is an M2V2-only surface. Restored V3 submits straight to the
    // deterministic persisted context, so it must not issue a concept-preview
    // request at all (that route answers 409 for this instrument).
    if (!_isRestoredV3) unawaited(_loadConceptPreview());
    // Restored V3 no longer offers the AI-processing permission on this screen,
    // so it must not fetch the disclosure terms either: an unread disclosure is
    // a request nobody asked for. The terms are still read by the review path
    // (`_reviewDeclarations`), which is the only surface that shows the control.
    // CP-10 DEF-06 state restoration: worksheet and confirmation are server
    // state and must survive a reload. Without this, 'Save research
    // objective' was permanently dead after any reload while the server
    // honestly refuses a duplicate confirm — the objective was unreachable.
    if (!component.embedded) {
      try {
        final sheet = await AppLocator.m2.worksheet(draft);
        if (!mounted || request != _request) return;
        if (sheet['revision'] == draft.revision) {
          _worksheet = sheet;
        }
      } catch (_) {
        // No worksheet is available; do not fabricate one.
      }
    }
    try {
      // One read answers both questions: `latestConfirmation` keeps a stale row
      // that `currentConfirmation` would discard, so the action can offer
      // "Reconfirm" instead of "Confirm" after an answer moved the revision.
      final latest = await AppLocator.m2.latestConfirmation(draft.id);
      if (!mounted || request != _request) return;
      if (latest != null) {
        _latestConfirmation = latest;
        if (latest['is_current'] != false &&
            latest['assessment_revision'] == draft.revision) {
          _confirmation = latest;
        }
      }
    } catch (_) {
      // No confirmation exists yet for this revision; the confirm button
      // remains the legitimate path. Nothing is fabricated.
    }
    // A confirmation was restored, so a persisted context may already exist for
    // it. Read it now so returning to this page shows the context instead of
    // "no action taken yet in this session". Read-only; no build, no confirm.
    if (mounted && _confirmation != null) {
      await _restoreContextStatus(request);
    }
    if (mounted) setState(() {});
  }

  Future<void> _create(String instrumentId) async {
    final request = ++_request;
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      final draft = await AppLocator.m2.create(instrumentId);
      if (!mounted || request != _request) return;
      final rows = await AppLocator.m2.assessments();
      if (!mounted || request != _request) return;
      setState(() {
        _assessments = rows;
        _draft = draft;
        _selected = draft.id;
        _seedEditors(draft);
        notice =
            'Created M2 assessment ${draft.id} at revision ${draft.revision}.';
      });
    } catch (_) {
      if (mounted && request == _request) {
        setState(
          () => error =
              'A new M2 assessment could not be created. The instrument must be '
              'an authorized, active version and the M2 database target must be '
              'Dss.',
        );
      }
    } finally {
      if (mounted && request == _request) setState(() => busy = false);
    }
  }

  // --- editor --------------------------------------------------------------

  List<Map<String, dynamic>> get _items {
    final draft = _draft;
    if (draft == null) return const [];
    return [
      for (final raw in draft.items)
        if ((raw['answer_kind'] as String? ?? '') != 'ACTION' &&
            (!_isRestoredV3 || raw['applicable'] == true))
          raw,
    ];
  }

  /// UI-03: the server resolves conditional items (M2V1-05/10/11) and returns
  /// `effective_options` + `option_labels` + `applicable` at item level. The
  /// static `option_values.options` is EMPTY for those items, so reading it
  /// offered nothing (or a stale set) and the PUT was refused with 422
  /// "Answer must match one registered option value." The resolved view is
  /// authoritative; the static list is only a fallback for older payloads.
  List<Map<String, dynamic>> _options(Map<String, dynamic> item) {
    // DD-063: a GEO item is answered from the approved GEO_V1 catalogue, which
    // the server attaches as `effective_geography` when the stored definition
    // declares AUTHORITY_UNVERIFIED. The catalogue's own `area_ref` is the
    // option code and its jurisdiction name is the label; no area is invented.
    // When no catalogue is served the single "not decided" choice remains the
    // only authorized answer, because the backend would refuse anything else.
    if ((item['answer_kind'] as String? ?? '') == 'GEO') {
      final areas = _geography(item)?['areas'];
      final options = <Map<String, dynamic>>[
        for (final area in areas is List ? areas : const [])
          if (area is Map && area['area_ref'] is String)
            {
              'code': area['area_ref'] as String,
              'label': area['jurisdiction'] is String
                  ? area['jurisdiction'] as String
                  : area['area_ref'] as String,
            },
      ];
      if (options.isNotEmpty) {
        return [
          ...options,
          {'code': 'UNDECIDED', 'label': 'Not decided yet'},
        ];
      }
      return const [
        {'code': 'UNDECIDED', 'label': 'Not decided yet'},
      ];
    }
    final labels = item['option_labels'];
    final effective = item['effective_options'];
    if (effective is List) {
      return [
        for (final code in effective)
          if (code is String)
            {
              'code': code,
              'label': labels is Map && labels[code] is String
                  ? labels[code] as String
                  : code,
            },
      ];
    }
    final values = item['option_values'];
    if (values is! Map) return const [];
    final options = values['options'];
    if (options is! List) return const [];
    return [
      for (final raw in options)
        if (raw is Map && raw['code'] is String) raw.cast<String, dynamic>(),
    ];
  }

  /// Server authority on whether a conditional item currently accepts an answer.
  bool _applicable(Map<String, dynamic> item) => item['applicable'] != false;

  Map<String, dynamic> _rules(Map<String, dynamic> item) {
    final values = item['option_values'];
    if (values is Map && values['rules'] is Map) {
      return (values['rules'] as Map).cast<String, dynamic>();
    }
    return const {};
  }

  /// The verified geography catalogue for a GEO item, or null when none applies.
  ///
  /// DD-063: the server serves the approved GEO_V1 catalogue as
  /// `effective_geography` when the stored definition declares
  /// AUTHORITY_UNVERIFIED. A stored verified block is used when the server sends
  /// no overlay, so an instrument that ships its own catalogue keeps working.
  Map<String, dynamic>? _geography(Map<String, dynamic> item) {
    final served = item['effective_geography'];
    if (served is Map && served['status'] == 'VERIFIED') {
      return served.cast<String, dynamic>();
    }
    final stored = _rules(item)['geography'];
    if (stored is Map && stored['status'] == 'VERIFIED') {
      return stored.cast<String, dynamic>();
    }
    return null;
  }

  /// The question this one depends on, per the instrument's own rule.
  String? _parentKey(Map<String, dynamic> item) {
    final rules = _rules(item);
    final parent = rules['source_item'] ?? rules['requires_priority'];
    return parent is String ? parent : null;
  }

  /// Why a card looks the way it does.
  ///
  /// `applicable` alone is not enough: it is false both when the parent has not
  /// been answered yet and when the parent's answer genuinely excludes this
  /// question. Those are different situations for the entrepreneur, and an empty
  /// `effective_options` cannot tell them apart either — a conditional item with
  /// no eligible children is not the same as one waiting on its parent.
  // --- COMPOSITE items ------------------------------------------------------
  //
  // The instrument's `option_values.value_schema` is the single source of truth
  // for which fields exist, what type each holds, and which are conditionally
  // required. Nothing here restates a question or an option code.

  /// The declared field contract, or null when the item is not a usable composite.
  Map<String, dynamic>? _compositeSchema(Map<String, dynamic> item) {
    if ((item['answer_kind'] as String? ?? '') != 'COMPOSITE') return null;
    final options = item['option_values'];
    if (options is! Map) return null;
    final schema = options['value_schema'];
    if (schema is! Map) return null;
    final fields = schema['fields'];
    if (fields is! List || fields.isEmpty) return null;
    return {
      'fields': fields,
      'conditional_required': schema['conditional_required'],
    };
  }

  List<Map<String, dynamic>> _compositeFields(Map<String, dynamic> item) {
    final schema = _compositeSchema(item);
    if (schema == null) return const <Map<String, dynamic>>[];
    return [
      for (final field in schema['fields'] as List)
        if (field is Map) Map<String, dynamic>.from(field),
    ];
  }

  Map<String, dynamic>? _compositeRule(Map<String, dynamic> item, String name) {
    final rules = _compositeSchema(item)?['conditional_required'];
    if (rules is! List) return null;
    for (final rule in rules) {
      if (rule is Map && rule['field'] == name && rule['when'] is Map) {
        return Map<String, dynamic>.from(rule);
      }
    }
    return null;
  }

  /// Does a `when` clause hold for the values currently entered?
  bool _compositeConditionMet(
    Map<String, dynamic> when,
    Map<String, dynamic> values,
  ) {
    final actual = values['${when['field']}'];
    if (when.containsKey('equals')) return '$actual' == '${when['equals']}';
    if (when.containsKey('in')) {
      final allowed = when['in'];
      return allowed is List && allowed.map((e) => '$e').contains('$actual');
    }
    if (when.containsKey('non_empty')) {
      final filled = actual is List
          ? actual.isNotEmpty
          : actual is String && actual.trim().isNotEmpty;
      return filled;
    }
    if (when.containsKey('contains')) {
      final target = '${when['contains']}';
      return actual is List && actual.map((e) => '$e').contains(target);
    }
    return false;
  }

  /// Required either unconditionally, or because a conditional rule fires.
  /// A conditional rule must never make its field universally mandatory.
  bool _compositeFieldRequired(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Map<String, dynamic> values,
  ) {
    if (field['required'] == true) return true;
    final rule = _compositeRule(item, '${field['name']}');
    if (rule == null) return false;
    return _compositeConditionMet(
      Map<String, dynamic>.from(rule['when'] as Map),
      values,
    );
  }

  /// A conditionally-gated field is shown once its rule fires, or when it
  /// already holds a saved value — a stored answer is never hidden from view.
  /// The field's label as the form shows it.
  ///
  /// A declared `label` always wins. Otherwise the field name is humanised, with
  /// the one case the name alone would misread: `amount_myr` is money, and
  /// "Amount myr" tells the reader nothing about the unit.
  String _compositeFieldLabel(Map<String, dynamic> field) {
    final declared = field['label'];
    if (declared is String && declared.trim().isNotEmpty) return declared;
    if ('${field['type']}' == 'AMOUNT_MYR') return 'Amount (RM)';
    return _humanise('${field['name']}');
  }

  bool _compositeFilled(String type, Object? value) {
    if (type == 'MULTI' || type == 'LIST')
      return value is List && value.isNotEmpty;
    return value is String && value.trim().isNotEmpty;
  }

  /// The exact reason this composite cannot be saved yet, or null when valid.
  String? _compositeError(
    Map<String, dynamic> item,
    Map<String, dynamic> values,
  ) {
    for (final field in _compositeFields(item)) {
      final name = '${field['name']}';
      final type = '${field['type']}';
      // The message must name the field the way the form does, or the reader
      // has to translate an internal key back into a label they can see.
      final fieldLabel = _compositeFieldLabel(field);
      final value = values[name];
      if (!_compositeFilled(type, value)) {
        if (_compositeFieldRequired(item, field, values))
          return '$fieldLabel is required.';
        continue;
      }
      if (type == 'AMOUNT_MYR') {
        // Exact decimal text, never a double: the amount is money, and binary
        // floating point cannot represent 0.10 or 12.50 exactly.
        if (!RegExp(r'^\d{1,9}(\.\d{1,2})?$').hasMatch('$value'.trim())) {
          return '$fieldLabel must be an amount in RM with at most two decimals, '
              'for example 12.50.';
        }
      }
      final maxLength = field['max_length'];
      if (type == 'TEXT' &&
          maxLength is int &&
          value is String &&
          value.length > maxLength) {
        return '$fieldLabel must be $maxLength characters or fewer.';
      }
    }
    return null;
  }

  /// Serialise exactly the declared fields, omitting blanks. An absent optional
  /// field stays absent; it is never sent as an empty string.
  Map<String, dynamic> _compositeValue(
    Map<String, dynamic> item,
    Map<String, dynamic> values,
  ) {
    final out = <String, dynamic>{};
    for (final field in _compositeFields(item)) {
      final name = '${field['name']}';
      final type = '${field['type']}';
      final value = values[name];
      if (!_compositeFilled(type, value)) continue;
      if (type == 'MULTI') {
        out[name] = [for (final v in value as List) '$v'];
      } else if (type == 'LIST') {
        out[name] = [
          for (final row in value as List)
            if (row is Map)
              {
                for (final e in row.entries)
                  if ('${e.value}'.trim().isNotEmpty) '${e.key}': e.value,
              },
        ];
      } else if (type == 'AMOUNT_MYR') {
        out[name] = '$value'.trim();
      } else {
        out[name] = value;
      }
    }
    return out;
  }

  void _setComposite(Map<String, dynamic> item, String name, Object? value) {
    final key = item['item_key'] as String;
    setState(() {
      final current = _editorComposite[key] ?? <String, dynamic>{};
      _editorComposite[key] = {...current, name: value};
      if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
          key == 'V3_DETAILS' &&
          name == 'services') {
        _editorComposite[key] =
            reconcileV3OfferAfterServiceChange(_editorComposite[key]!);
      }
      _touched.add(key);
      // Editing a field IS an answer. Without this an item that had been
      // skipped (NOT_PROVIDED) kept that state through every keystroke, so the
      // Save control stayed disabled and the value could never be stored --
      // the owner saw a question they could not answer or save.
      if (_answerable(item)) _editorState[key] = 'ANSWERED';
    });
    _scheduleAutoSave(textInput: true);
  }

  String _humanise(String code) {
    final text = code.replaceAll('_', ' ').toLowerCase();
    return text.isEmpty ? code : text[0].toUpperCase() + text.substring(1);
  }

  String _cardMode(Map<String, dynamic> item) {
    if (_applicable(item)) {
      final kind = item['answer_kind'] as String? ?? '';
      final hasInput =
          kind == 'TEXT' || kind == 'COMPOSITE' || _options(item).isNotEmpty;
      return hasInput ? 'answerable' : 'no_input';
    }
    final parent = _parentKey(item);
    if (parent == null) return 'inapplicable';
    final answer = _draft?.answers[parent];
    final parentAnswered =
        answer != null && answer['answer_state'] == 'ANSWERED';
    return parentAnswered ? 'inapplicable' : 'waiting';
  }

  String _parentTitle(Map<String, dynamic> item) {
    final parent = _parentKey(item);
    if (parent == null) return 'the earlier question';
    for (final other in _draft?.items ?? const <Map<String, dynamic>>[]) {
      if (other['item_key'] == parent) {
        return '$parent — ${other['title'] ?? ''}'.trim();
      }
    }
    return parent;
  }

  String _cardStatusLabel(Map<String, dynamic> item, String mode) {
    final requiredness = item['requiredness'] as String? ?? '';
    switch (mode) {
      case 'waiting':
        return 'Waiting on an earlier answer';
      case 'inapplicable':
        return 'Not applicable';
      case 'no_input':
        return 'No options in this instrument version';
      default:
        if (requiredness == 'OPTIONAL') return 'Optional';
        if (requiredness == 'CONDITIONAL') return 'Required if it applies';
        return 'Required';
    }
  }

  /// A skip is only offered when the backend actually accepts NOT_PROVIDED.
  bool _canSkip(Map<String, dynamic> item) {
    final requiredness = item['requiredness'] as String? ?? '';
    if (requiredness == 'REQUIRED') return false;
    return _allowedStates(item).contains('NOT_PROVIDED');
  }

  List<String> _allowedStates(Map<String, dynamic> item) {
    final raw = item['allowed_states'];
    var states = raw is List
        ? [
            for (final s in raw)
              if (s is String) s,
          ]
        : <String>['ANSWERED', 'NOT_PROVIDED'];
    if (states.isEmpty) states = ['ANSWERED', 'NOT_PROVIDED'];
    if (!_applicable(item)) {
      // validate_m2_answer rejects ANSWERED on an inapplicable conditional item,
      // so only the two non-substantive states may be offered.
      final allowed = [
        for (final s in states)
          if (s == 'NOT_APPLICABLE' || s == 'NOT_PROVIDED') s,
      ];
      // Never expose ANSWERED here: it can only fail server validation. If the
      // instrument omits both non-substantive states, NOT_PROVIDED is the
      // universally legal fallback.
      return allowed.isEmpty ? const ['NOT_PROVIDED'] : allowed;
    }
    return states;
  }

  /// True when this card can still produce an ANSWERED record.
  ///
  /// A skip is a record, not a lock. `NOT_PROVIDED` and `SKIPPED_OPTIONAL`
  /// stay inside the item's allowed states precisely so the owner may change
  /// their mind, and M2V2-18's own rule says an unanswered hypothesis "is a
  /// valid outcome and is never treated as a defect" -- which only holds if
  /// answering it later is still possible. Keying the editor's `disabled` flag
  /// off `state == 'ANSWERED'` made a single click on "Not applicable"
  /// permanent: the fields greyed out and Save stayed disabled forever.
  bool _answerable(Map<String, dynamic> item) =>
      _editable(item) && _allowedStates(item).contains('ANSWERED');

  bool _editable(Map<String, dynamic> item) {
    if (!_applicable(item)) return false;
    final kind = item['answer_kind'] as String? ?? '';
    if (kind == 'TEXT') return true;
    if (kind == 'COMPOSITE') return _compositeSchema(item) != null;
    if (kind == 'GEO') return _options(item).isNotEmpty;
    if (kind != 'SINGLE' && kind != 'MULTI') return false;
    return _options(item).isNotEmpty;
  }

  /// Whether the item's *state* may be recorded even when its value cannot be
  /// edited. An inapplicable conditional item must still be recordable as
  /// NOT_APPLICABLE, otherwise the assessment can never be completed: the
  /// notice would name a state that no control can set.
  bool _stateRecordable(Map<String, dynamic> item) =>
      _applicable(item) ? _editable(item) : true;

  /// Seeds every item's editor from the server truth. A saved answer seeds
  /// its item's state and value (accepting either `value_json` or `value`,
  /// per UI-11); a dependent selection the current parent answers no longer
  /// allow is dropped instead of silently retained (UI-03).
  void _seedEditors(M2Draft draft, {Set<String> preserve = const <String>{}}) {
    // Saving one question must not throw away edits the entrepreneur has made to
    // another. `preserve` names the items whose editor state is kept verbatim;
    // everything else is re-seeded from the server's authoritative answer.
    final keepState = {..._editorState};
    final keepCodes = {..._editorCodes};
    final keepText = {..._editorText};
    final keepComposite = {
      for (final e in _editorComposite.entries) e.key: {...e.value},
    };
    final keepTouched = {..._touched};
    _touched.clear();
    _editorState.clear();
    _editorCodes.clear();
    _editorText.clear();
    _editorComposite.clear();
    for (final raw in draft.items) {
      if ((raw['answer_kind'] as String? ?? '') == 'ACTION') continue;
      final key = raw['item_key'] as String;
      if (preserve.contains(key)) {
        _editorState[key] = keepState[key] ?? 'ANSWERED';
        _editorCodes[key] = keepCodes[key] ?? const <String>[];
        _editorText[key] = keepText[key] ?? '';
        _editorComposite[key] = keepComposite[key] ?? <String, dynamic>{};
        if (keepTouched.contains(key)) _touched.add(key);
        continue;
      }
      var state = _applicable(raw) ? 'ANSWERED' : 'NOT_APPLICABLE';
      final codes = <String>[];
      var text = '';
      final answer = draft.answers[key];
      if (answer is Map) {
        final saved = answer['answer_state'];
        if (saved is String && saved.isNotEmpty) state = saved;
        final allowed = _options(raw).map((o) => o['code']).toSet();
        final value = answer['value_json'] ?? answer['value'];
        if (value is List) {
          for (final v in value) {
            if (allowed.isEmpty || allowed.contains('$v')) codes.add('$v');
          }
        } else if (value is String && value.isNotEmpty) {
          text = value;
          if (allowed.isEmpty || allowed.contains(value)) codes.add(value);
        } else if (value is Map &&
            (raw['answer_kind'] as String? ?? '') == 'GEO') {
          // DD-063: a stored GEO answer is the structured catalogue entry, while
          // the editor works in area references. Seed the selection from it so a
          // reload shows the area the entrepreneur already chose.
          final ref = value['area_ref'];
          if (ref is String && (allowed.isEmpty || allowed.contains(ref))) {
            codes.add(ref);
          }
        }
      }
      _editorState[key] = state;
      _editorCodes[key] = codes;
      _editorText[key] = text;
      if ((raw['answer_kind'] as String? ?? '') == 'COMPOSITE') {
        // Seeded verbatim from the server: an unseen field keeps whatever the
        // backend stored rather than being silently dropped.
        final stored = answer is Map
            ? (answer['value_json'] ?? answer['value'])
            : null;
        _editorComposite[key] = stored is Map
            ? {for (final e in stored.entries) '${e.key}': e.value}
            : <String, dynamic>{};
      }
    }
  }

  /// The exact value the API receives for the current editor state.
  ///
  /// DEF-UX-01: GEO used to be sent as a bare string like SINGLE, which fell
  /// through to the MULTI branch and sent `["UNDECIDED"]` — rejected by the
  /// backend, because `value == 'UNDECIDED'` is compared to a string. It is now
  /// serialized explicitly: `UNDECIDED` stays the literal string the validator
  /// accepts, and a selected area becomes the exact
  /// `{jurisdiction, area_ref, catalogue_version}` entry from the served GEO_V1
  /// catalogue (DD-063). One serializer, used by both the save and the dirty
  /// check, so the two can never disagree.
  Object? _editorValue(Map<String, dynamic> item, String state) {
    if (state != 'ANSWERED') return null;
    final kind = item['answer_kind'] as String? ?? '';
    final key = item['item_key'] as String;
    final codes = _editorCodes[key] ?? const <String>[];
    if (kind == 'TEXT') return (_editorText[key] ?? '').trim();
    if (kind == 'COMPOSITE') {
      return _compositeValue(
        item,
        _editorComposite[key] ?? const <String, dynamic>{},
      );
    }
    if (kind == 'GEO') {
      if (codes.isEmpty) return null;
      final code = codes.first;
      if (code == 'UNDECIDED') return 'UNDECIDED';
      final areas = _geography(item)?['areas'];
      for (final area in areas is List ? areas : const []) {
        if (area is Map && area['area_ref'] == code) {
          return {
            'jurisdiction': area['jurisdiction'],
            'area_ref': area['area_ref'],
            'catalogue_version': area['catalogue_version'],
          };
        }
      }
      // A code with no catalogue entry is not sendable; the backend refuses any
      // area that is not registered, so nothing is invented here.
      return null;
    }
    if (kind == 'SINGLE') {
      return codes.isEmpty ? null : codes.first;
    }
    return List<String>.unmodifiable(codes);
  }

  /// Mark an edited response for automatic persistence. The tick is rendered
  /// from server-acknowledged M2 answers, never optimistic local UI state.
  void _scheduleAutoSave({bool textInput = false}) {
    if (!component.embedded) return;
    component.onDeclarationEditing?.call();
    _pauseReady = false;
    final ticket = ++_autoSaveTicket;
    Future<void>.delayed(
      Duration(milliseconds: textInput ? 900 : 450),
      () async {
        if (!mounted || ticket != _autoSaveTicket) return;
        if (busy || _autoSaveInFlight) {
          _autoSaveQueued = true;
          return;
        }
        _autoSaveInFlight = true;
        try {
          await _saveAllDirty();
        } finally {
          _autoSaveInFlight = false;
          if (mounted && _autoSaveQueued) {
            _autoSaveQueued = false;
            _scheduleAutoSave();
          }
        }
      },
    );
  }

  /// Pause is a non-destructive action. Autosaved answers remain in Dss and
  /// the assessment may be reopened later. Never mark M2 confirmed here.
  Future<void> _pauseForNow() async {
    if (busy || _autoSaveInFlight || _draft == null) return;
    ++_autoSaveTicket; // Cancel a pending debounce before flushing.
    if (_dirtyCount() > 0) await _saveAllDirty();
    if (!mounted) return;
    if (_dirtyCount() > 0 || error != null) {
      setState(() {
        _pauseReady = false;
        error ??=
            'Some answers could not be saved. Please retry before leaving.';
      });
      return;
    }
    setState(() {
      _pauseReady = true;
      notice =
          'Your draft is saved. You can return to it later; this is not '
          'confirmation or permanent discard.';
    });
  }

  /// Does this card hold an edit the server has not accepted yet?
  bool _isDirty(Map<String, dynamic> item) {
    final draft = _draft;
    if (draft == null) return false;
    final key = item['item_key'] as String;
    // Nothing the entrepreneur has not touched can be an unsaved edit.
    if (!_touched.contains(key)) return false;
    final answer = draft.answers[key];
    final savedState = answer is Map
        ? (answer['answer_state'] as String? ?? '')
        : '';
    final state = _editorState[key] ?? savedState;
    if (state != savedState) return true;
    final saved = answer is Map
        ? (answer['value_json'] ?? answer['value'])
        : null;
    return !_sameValue(_editorValue(item, state), saved);
  }

  bool _sameValue(Object? a, Object? b) {
    if (a is Map && b is Map) {
      // DD-063: a GEO value is a structured entry. Dart prints a Map in insertion
      // order, so comparing their toString() would report a false dirty state
      // whenever the server returned the keys in a different order.
      if (a.length != b.length) return false;
      for (final key in a.keys) {
        if (!b.containsKey(key)) return false;
        if (!_sameValue(a[key], b[key])) return false;
      }
      return true;
    }
    if (a is List && b is List) {
      if (a.length != b.length) return false;
      for (var i = 0; i < a.length; i++) {
        if ('${a[i]}' != '${b[i]}') return false;
      }
      return true;
    }
    return '${a ?? ''}' == '${b ?? ''}';
  }

  Future<void> _saveAnswer(
    Map<String, dynamic> item, {
    String? overrideState,
  }) async {
    final draft = _draft;
    if (draft == null || busy) return;
    if (!_editable(item) && !_stateRecordable(item)) return;
    final key = item['item_key'] as String;
    final state =
        overrideState ??
        _editorState[key] ??
        (!_applicable(item) ? 'NOT_APPLICABLE' : 'ANSWERED');
    // A composite is validated here as well as in the button, because the
    // autosave path reaches this method without going through the button.
    if (state == 'ANSWERED' &&
        (item['answer_kind'] as String? ?? '') == 'COMPOSITE') {
      final problem = _compositeError(
        item,
        _editorComposite[key] ?? const <String, dynamic>{},
      );
      if (problem != null) {
        setState(() {
          // The card owns field-level messages, so the key is marked as being
          // edited: otherwise the save button is refused with the sentence
          // appearing only in the panel status line, away from the field.
          _touched.add(key);
          error = problem;
        });
        return;
      }
    }
    // UI-12 / DEF-UX-01: SINGLE and GEO are bare strings; MULTI is a list;
    // TEXT is its trimmed text.
    final Object? value = _editorValue(item, state);
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      // Capture unsaved work in OTHER cards before the draft is replaced.
      final preserved = <String>{
        for (final other in draft.items)
          if ((other['item_key'] as String? ?? '') != key && _isDirty(other))
            other['item_key'] as String,
      };
      final updated = await AppLocator.m2.save(
        draft,
        key,
        state,
        value,
        marketplaceAssessmentId: component.marketplaceAssessmentId,
      );
      if (!mounted) return;
      setState(() {
        _draft = updated;
        _confirmation = null;
        _reviewedRevision = null;
        _showReview = false;
        _seedEditors(updated, preserve: preserved);
        // A new revision invalidates decisions recorded against the old one.
        _decisions = {};
        _worksheet = null;
        notice = preserved.isEmpty
            ? 'Answer saved successfully.'
            : 'Answer saved successfully. ${preserved.length} other unsaved '
                  'edit(s) were kept.';
      });
      // A stored answer is a new revision, so the M2V2 concept preview (when
      // present) must follow it. Restored V3 has no concept-preview endpoint.
      if (!_isRestoredV3) unawaited(_loadConceptPreview());
      if (_dirtyCount() == 0) component.onAnswerSaved?.call();
    } catch (_) {
      if (mounted) {
        setState(
          () => error =
              'The answer was not saved. A stale revision or an invalid value '
              'is rejected by the server; reload the assessment before retrying.',
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  // --- workflow ------------------------------------------------------------

  // The evaluation trigger and its handler moved to the research stage
  // (`Project1ResearchStagePanel._runBusinessReview`). Two buttons calling
  // `bdj/evaluate` meant two places could spend an authorization for the same
  // confirmed revision, and the one on this panel sat on the stage that does not
  // read the result. This panel keeps the findings display and the finding
  // decisions, which belong to the declaration review.

  /// Findings on the current worksheet that still lack a persisted
  /// `KEEP_ORIGINAL` decision. Confirmation is refused by the backend while any
  /// remain, so the control stays disabled rather than inviting a 409.
  List<String> get _undecidedFindingIds {
    final sheet = _worksheet;
    if (sheet == null) return const [];
    return [
      for (final f in (sheet['findings'] as List? ?? const []))
        if (f is Map &&
            f['id'] is String &&
            _decisions[f['id']] != 'KEEP_ORIGINAL')
          f['id'] as String,
    ];
  }

  Future<void> _confirm() async {
    final draft = _draft;
    final sheet = _worksheet;
    if (draft == null || sheet == null || busy) return;
    if (_undecidedFindingIds.isNotEmpty) {
      setState(
        () => error =
            'Each current finding needs a recorded KEEP_ORIGINAL decision before '
            'confirmation. REVIEW_LATER is not confirmation.',
      );
      return;
    }
    final findings = [
      for (final f in (sheet['findings'] as List? ?? const []))
        if (f is Map && f['id'] is String) f['id'] as String,
    ];
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      await AppLocator.m2.review(
        draft,
        marketplaceAssessmentId: component.marketplaceAssessmentId,
      );
      final result = await AppLocator.m2.confirm(draft, findings);
      if (!mounted) return;
      setState(() {
        _confirmation = result;
        notice =
            'Business details confirmed. Question generation is a separate step.';
      });
      _announce('m2-declaration-confirmed');
    } catch (_) {
      if (mounted) {
        setState(
          () => error =
              'Confirmation was refused. It requires a current review and an '
              'explicit acknowledgement of every candidate finding.',
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  /// Embedded Stage 2: entrepreneur confirmation must precede BDJ.
  /// Does not run deterministic or cloud BDJ. The backend must implement the
  /// corrected confirmation-first contract and refuse stale/unauthorized input.
  /// This method does not update legacy marketplace stage timestamps.
  String _confirmationError(Object failure) {
    if (failure is AppFailure) {
      var message = switch (failure.statusCode) {
        401 =>
          'Your session has expired. Sign in again, then reload saved declarations.',
        403 || 404 =>
          'This assessment is unavailable to your account. Reopen an assessment you own.',
        409 =>
          'Your saved answers or confirmation status have changed. Refresh and review them before trying again.',
        422 =>
          'One or more answers no longer match the current questions. Review and save them again.',
        _ =>
          failure is NetworkFailure
              ? 'The connection failed. The save outcome is unverified; reload saved confirmation before retrying.'
              : failure is ResponseFormatFailure
              ? 'The service response could not be verified. Reload saved confirmation before retrying.'
              : 'The confirmation service is unavailable. Your saved answers are retained; reload before retrying.',
      };
      final code = failure.backendCode;
      if (code != null && RegExp(r'^[A-Za-z0-9_.:-]{1,100}$').hasMatch(code))
        message += ' Reference: $code.';
      return message;
    }
    return 'The service response could not be verified. Reload saved confirmation before retrying.';
  }

  Future<void> _reviewDeclarations() async {
    if (_draft == null || busy || _autoSaveInFlight) return;
    _autoSaveTicket++;
    if (_dirtyCount() > 0) await _saveAllDirty();
    if (!mounted || _draft == null || _dirtyCount() > 0 || error != null)
      return;
    final draft = _draft!;
    setState(() {
      busy = true;
      error = null;
      _showReview = false;
    });
    try {
      await AppLocator.m2.review(
        draft,
        marketplaceAssessmentId: component.marketplaceAssessmentId,
      );
      if (!mounted ||
          _draft?.id != draft.id ||
          _draft?.revision != draft.revision)
        return;
      setState(() {
        _reviewedRevision = draft.revision;
        _showReview = true;
      });
      // The permission is offered next to the confirm action, so its terms are
      // fetched with the review rather than on every panel build.
      await _loadAiDisclosure();
    } catch (failure) {
      if (mounted) setState(() => error = _confirmationError(failure));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  /// Read the disclosed AI-processing terms before offering the control.
  ///
  /// Read-only. Nothing is granted by reading it, and a failure leaves the
  /// control unavailable rather than showing invented terms.
  Future<void> _loadAiDisclosure() async {
    if (_aiDisclosure != null) return;
    try {
      final terms = await AppLocator.m2.aiProcessingDisclosure();
      if (!mounted) return;
      setState(() {
        _aiDisclosure = terms;
        _aiDisclosureError = null;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _aiDisclosureError =
            'The AI-processing terms could not be read. The permission cannot '
            'be offered without them, and confirming without it grants nothing.';
      });
    }
  }

  /// The echo the server will compare against its own disclosure.
  ///
  /// Only an affirmative decision produces this map. Omission is the honest
  /// representation of "not granted", so nothing is sent unless the box is
  /// checked *and* the terms were actually displayed.
  Map<String, dynamic>? _aiConsentEcho() {
    final terms = _aiDisclosure;
    if (!_aiConsent || terms == null) return null;
    return {
      'granted': true,
      'disclosure_version': terms['contract_version'],
      'provider': terms['provider'],
      'purpose': terms['purpose'],
      'endpoint': terms['endpoint'],
      'model': terms['model'],
    };
  }

  /// The AI-processing permission, immediately before the confirm action.
  ///
  /// Unchecked on every render and every reload: the decision belongs to the
  /// owner, and a default of "yes" would make silence look like agreement.
  Component _aiConsentControl() {
    final terms = _aiDisclosure;
    return div(classes: 'stack stack--sm', [
      p(classes: 'small asw-muted', [
        Component.text(
          'Confirming the declaration grants nothing downstream. Sending the '
          'confirmed information to an external AI model to derive research '
          'objectives is a separate permission, asked for separately.',
        ),
      ]),
      if (terms == null)
        p(classes: 'small', [
          Component.text(
            _aiDisclosureError ??
                'Reading the AI-processing terms before offering the choice…',
          ),
        ])
      else ...[
        label(classes: 'ops-checkrow', [
          input(
            type: InputType.checkbox,
            checked: _aiConsent,
            events: events(
              onClick: () => setState(() => _aiConsent = !_aiConsent),
            ),
          ),
          span([
            Component.text(
              'I allow ${terms['provider']} to process the confirmed business '
              'information of this assessment with model ${terms['model']} in '
              'order to derive research objectives.',
            ),
          ]),
        ]),
        p(classes: 'small asw-muted', [
          Component.text('Recipient: ${terms['endpoint']}'),
        ]),
        p(classes: 'small asw-muted', [
          Component.text('Purpose: ${terms['purpose']}'),
        ]),
        p(classes: 'small asw-muted', [
          Component.text(
            'Information sent: '
            '${(terms['data_shared'] as List? ?? const []).join(', ')}.',
          ),
        ]),
        p(classes: 'small asw-muted', [
          Component.text(
            'Attempts covered by this permission: ${terms['max_attempts']}. '
            '${terms['note'] ?? ''}',
          ),
        ]),
      ],
    ]);
  }

  Future<void> _confirmDeclarationBeforeBdj() async {
    final draft = _draft;
    if (draft == null || busy || _autoSaveInFlight) return;
    if (_dirtyCount() != 0 || _reviewedRevision != draft.revision) {
      setState(
        () => error =
            'You have unsaved changes. Save your answers before submitting.',
      );
      return;
    }
    // Nothing is unsaved (checked above), so cancelling a pending autosave
    // debounce cannot lose an edit. It does stop one from writing *after* the
    // confirmation and moving the revision out from under it.
    _autoSaveTicket++;
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      // No finding acknowledgements are required to confirm entrepreneur
      // declarations. BDJ findings belong to the NEXT stage.
      // ``aiProcessing`` is omitted unless the owner checked the box, so an
      // untouched control records NOT_GRANTED rather than a silent grant.
      final consent = _aiConsentEcho();
      // The POST's own receipt is the primary evidence. `confirm()` recomputes
      // the snapshot digest locally and refuses a response that does not carry
      // exactly the snapshot it just wrote, so a success here proves the server
      // stored this revision. It is therefore adopted immediately, before any
      // follow-up read: a committed confirmation must never be displayed as
      // unverified merely because a later read has not caught up yet.
      final receipt = await AppLocator.m2.confirm(
        draft,
        const <String>[],
        marketplaceAssessmentId: component.marketplaceAssessmentId,
        aiProcessing: consent,
      );
      if (!mounted) return;
      setState(() {
        _confirmation = receipt;
        _showReview = false;
        // The confirmation is recorded; nothing is still in flight from the
        // owner's point of view. Holding `busy` through the reconciliation
        // below would hide the outcome behind "Working…" for up to a second.
        busy = false;
        notice =
            'Business declaration confirmed at revision ${draft.revision}. '
            'Confirmation did not run BDJ. Open Stage 3 to continue.';
      });
      component.onDeclarationChanged?.call();
      _announce('m2-declaration-confirmed');
      // Then settle against the server, bounded, exactly as the workspace
      // settles readiness after a write. This is presentation only: it replaces
      // the receipt with the persisted row and moves `_draft` to the revision
      // the server now holds. A read that lands before the write is visible --
      // or before a queued autosave has bumped the revision -- is a timing
      // fact, not a failed confirmation.
      await _settleConfirmedRevision(draft);
    } catch (failure) {
      // A 200 whose snapshot the client cannot verify is NOT success, and it is
      // not repaired by re-reading: the receipt is the only evidence that the
      // bytes stored are the bytes reviewed, so an unverifiable receipt must
      // stay an error (m2_confirmation_first_test.dart pins this). What is
      // fixed here is the opposite case: a receipt that verified is no longer
      // discarded because a subsequent read disagreed.
      if (!mounted) return;
      final code = failure is AppFailure ? failure.backendCode : null;
      // ``M2_ALREADY_CONFIRMED_OR_CHANGED`` is raised by ``mark_confirmed`` when
      // the revision is already confirmed *or* when it moved. Those are not the
      // same situation, and "reload saved declarations" is the wrong advice for
      // the first one: the owner's confirmation already succeeded, so there is
      // nothing left to do but continue. Ask the server which it is, and report
      // that -- never the guess.
      if (code == 'M2_ALREADY_CONFIRMED_OR_CHANGED') {
        final alreadyConfirmed = await _settleConfirmedRevision(draft);
        if (!mounted) return;
        if (alreadyConfirmed) {
          setState(() {
            _showReview = false;
            notice =
                'Revision ${draft.revision} is already confirmed, so '
                'nothing further was written. Open Stage 3 to continue.';
          });
          component.onDeclarationChanged?.call();
          _announce('m2-declaration-confirmed');
          return;
        }
        // The revision moved instead: the confirmation is not current, so the
        // original refusal stands and reloading is the right advice.
      }
      setState(() => error = _confirmationError(failure));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  /// Re-read the confirmation just written and adopt the persisted row.
  ///
  /// Returns true when the server reports a current confirmation at [draft]'s
  /// revision. The retry is bounded and identical in shape to the workspace's
  /// post-write readiness retry: the write is committed by the time the POST
  /// returns, but a read issued immediately afterwards can still race the
  /// transaction's visibility. A failed read is retried; it never unmakes the
  /// confirmation and it never becomes the user's problem to fix by reloading.
  Future<bool> _settleConfirmedRevision(M2Draft draft) async {
    for (var attempt = 0; attempt < 4; attempt++) {
      if (attempt > 0) {
        await Future<void>.delayed(Duration(milliseconds: 150 * attempt));
      }
      if (!mounted) return false;
      try {
        final persisted = await AppLocator.m2.currentConfirmation(draft.id);
        if (!mounted) return false;
        if (persisted == null ||
            persisted['assessment_revision'] != draft.revision) {
          continue;
        }
        M2Draft? current;
        try {
          current = await AppLocator.m2.read(draft.id);
        } catch (_) {
          current = null;
        }
        if (!mounted) return false;
        setState(() {
          _confirmation = persisted;
          if (current != null && current.revision == draft.revision) {
            _draft = current;
          }
        });
        return true;
      } catch (_) {
        // Retry. The confirmation stands; only the read failed.
      }
    }
    return false;
  }

  /// Required answers still outstanding for the Restored V3 questionnaire.
  ///
  /// The same schema-driven item list the editor renders is used here, so a
  /// conditional question that the server ruled inapplicable is not counted
  /// against the entrepreneur.
  List<String> _missingRestoredAnswers(M2Draft draft) => [
    for (final item in _items)
      if (item['effective_required'] == true &&
          draft.answers[item['item_key']]?['answer_state'] != 'ANSWERED')
        '${item['item_key']}',
  ];

  /// The three states of the single Stage 2 primary action.
  ///
  /// They are states of the *same* action, not three buttons: the owner sees
  /// one control whose label says what pressing it will do next.
  _Stage2Action get _stage2Action {
    final draft = _draft;
    if (draft == null) return _Stage2Action.confirm;
    final confirmation = _confirmation;
    if (confirmation != null &&
        confirmation['assessment_revision'] == draft.revision &&
        _dirtyCount() == 0) {
      return _Stage2Action.continueToObjectives;
    }
    // A confirmation exists but does not cover the saved answers — either the
    // revision moved after it, or an answer was edited after it. Both are
    // "reconfirm", and neither may be presented as a first confirmation.
    if (_latestConfirmation != null) return _Stage2Action.reconfirm;
    return _Stage2Action.confirm;
  }

  /// One bounded, server-authoritative Stage 2 submission.
  ///
  /// The order is deliberate: save -> review -> current confirmation -> BCB
  /// verification -> state refresh -> navigation. The confirmation is reused
  /// when it already exists, so a retry can never write a second snapshot.
  /// Navigation is the last step and is skipped on every held or failed BCB.
  ///
  /// This is the only confirmation path for both instruments. M2V2 keeps the
  /// same save/review/confirm order it had behind its separate review panel;
  /// only Restored V3 additionally verifies a persisted business context,
  /// because only Restored V3 has one built by the confirm route.
  Future<void> _submitStage2() async {
    final startDraft = _draft;
    if (startDraft == null || busy || _autoSaveInFlight) {
      return;
    }
    // Nothing is unsaved once _saveAllDirty returns; cancelling the debounce
    // also stops a late autosave from moving the revision under the review.
    _autoSaveTicket++;
    if (_dirtyCount() > 0) await _saveAllDirty();
    if (!mounted) return;
    final draft = _draft;
    if (draft == null) return;
    final missing = _missingRestoredAnswers(draft);
    if (missing.isNotEmpty || error != null) {
      setState(() {
        error ??=
            'Complete and save every required answer before submitting '
            '(outstanding: ${missing.join(', ')}).';
      });
      return;
    }
    setState(() {
      busy = true;
      error = null;
      notice = _isRestoredV3
          ? 'Verifying answers, confirmation and business context…'
          : 'Verifying answers and the declaration…';
    });
    try {
      // Server-side review validation still runs on every submission. It is a
      // read/record step against this revision, not a confirmation.
      await AppLocator.m2.review(
        draft,
        marketplaceAssessmentId: component.marketplaceAssessmentId,
      );
      Map<String, dynamic> confirmation;
      Map<String, dynamic>? current;
      try {
        current = await AppLocator.m2.currentConfirmation(draft.id);
      } catch (_) {
        current = null;
      }
      if (current != null && current['assessment_revision'] == draft.revision) {
        confirmation = current;
      } else {
        try {
          confirmation = await AppLocator.m2.confirm(
            draft,
            const <String>[],
            marketplaceAssessmentId: component.marketplaceAssessmentId,
            // Always null on this path now: the permission is no longer offered
            // here, so `_aiConsent` cannot become true and no AI authorisation
            // is implied by submitting. Kept as an explicit argument so the
            // payload says "no authorisation" rather than omitting the field.
            aiProcessing: _aiConsentEcho(),
          );
        } on AppFailure catch (failure) {
          // A concurrent or earlier confirmation is not a failed submission.
          // Settle against the server instead of writing another snapshot.
          if (failure.backendCode != 'M2_ALREADY_CONFIRMED_OR_CHANGED') {
            rethrow;
          }
          final settled = await _settleConfirmedRevision(draft);
          final persisted = _confirmation;
          if (!settled ||
              persisted == null ||
              persisted['assessment_revision'] != draft.revision) {
            rethrow;
          }
          confirmation = persisted;
        }
      }
      if (confirmation['assessment_id'] != draft.id ||
          confirmation['assessment_revision'] != draft.revision) {
        throw const FormatException(
          'We could not verify confirmation of your latest answers. Review them before trying again.',
        );
      }
      Map<String, dynamic>? verified;
      if (_isRestoredV3) {
        verified = await _verifyRestoredContext(draft, confirmation);
      }
      if (!mounted) return;
      setState(() {
        _confirmation = confirmation;
        _latestConfirmation = confirmation;
        if (verified != null) {
          _contextStatus = verified['status'] as Map<String, dynamic>;
        }
        _showReview = false;
        _reviewedRevision = null;
        busy = false;
        notice = verified != null
            ? 'Your business details have been saved successfully. '
                  'Opening Stage 3.'
            : 'Business declaration confirmed at revision ${draft.revision}. '
                  'Opening Stage 3.';
      });
      component.onDeclarationChanged?.call();
      _announce(
        verified != null
            ? 'RESTORED_V3_SUBMITTED_BCB_PERSISTED'
            : 'm2-declaration-confirmed',
      );
      component.onSubmittedToStage3?.call();
    } catch (failure) {
      if (!mounted) return;
      setState(() => error = _stage2Error(failure));
    } finally {
      if (mounted && busy) setState(() => busy = false);
    }
  }

  /// Move to Stage 3 for a declaration that is already confirmed.
  ///
  /// Deliberately write-free: no review event, no confirmation snapshot, no
  /// context build. It re-reads the persisted context and refuses to navigate
  /// when that context is not current, because Stage 3 reads the context and a
  /// stale one would show the owner findings for answers they have since
  /// changed. Repeating the click is therefore harmless — the only thing this
  /// path can create is another read.
  Future<void> _continueToObjectives() async {
    final draft = _draft;
    final confirmation = _confirmation;
    if (draft == null || busy || _autoSaveInFlight) return;
    if (confirmation == null ||
        confirmation['assessment_revision'] != draft.revision) {
      setState(
        () => error =
            'The saved answers changed after the declaration was confirmed. '
            'Reconfirm the declaration before continuing.',
      );
      return;
    }
    setState(() {
      busy = true;
      error = null;
      notice = 'Verifying the confirmed declaration…';
    });
    try {
      Map<String, dynamic>? verified;
      if (_isRestoredV3) {
        verified = await _verifyRestoredContext(draft, confirmation);
      }
      if (!mounted) return;
      setState(() {
        if (verified != null) {
          _contextStatus = verified['status'] as Map<String, dynamic>;
        }
        busy = false;
        notice = verified != null
            ? 'Your business details have been saved successfully. '
                  'Opening Stage 3.'
            : 'Declaration confirmed at revision ${draft.revision}. '
                  'Opening Stage 3.';
      });
      component.onSubmittedToStage3?.call();
    } catch (failure) {
      if (!mounted) return;
      setState(() => error = _stage2Error(failure));
    } finally {
      if (mounted && busy) setState(() => busy = false);
    }
  }

  /// Verify that the confirmation has one current, compatible persisted BCB.
  ///
  /// The status endpoint supplies revision/currency/compatibility; the context
  /// read supplies identity, packet hash and authority. A missing context is
  /// recovered through the existing idempotent build route, which replays an
  /// existing immutable packet instead of creating a second confirmation.
  Future<Map<String, dynamic>> _verifyRestoredContext(
    M2Draft draft,
    Map<String, dynamic> confirmation,
  ) async {
    final confirmationId = confirmation['id'];
    if (confirmationId is! String || !_uuidPattern.hasMatch(confirmationId)) {
      throw const FormatException(
        'The confirmation carried no verifiable identity.',
      );
    }
    final receipt = confirmation['business_context'];
    String? expectedId;
    if (receipt is Map) {
      if (receipt['status'] == 'PERSISTED') {
        final id = receipt['context_id'];
        if (id is! String || !_uuidPattern.hasMatch(id)) {
          throw const FormatException(
            'The confirmation named an invalid business context id.',
          );
        }
        if (receipt['builder_version'] != _restoredContextVersion) {
          throw const FormatException(
            'The confirmation built a business context with another contract.',
          );
        }
        expectedId = id;
      } else if (receipt['status'] == 'HELD') {
        // A held build is still recoverable without re-confirming.
        expectedId = null;
      }
    }

    // `context_compatible` is computed by rebuilding the packet. A backend
    // process loaded before Restored V3 registration reports the known
    // contract as CONTRACT_UNREGISTERED even though the build row is PERSISTED
    // and points at the current immutable packet. That exact reason is accepted
    // from status; packet readback below is still attempted, and every other
    // incompatibility refuses navigation.
    bool current(Map<String, dynamic> status) =>
        status['status'] == 'PERSISTED' &&
        status['context_id'] is String &&
        status['source_is_current'] == true &&
        status['builder_version'] == _restoredContextVersion;

    Map<String, dynamic>? status;
    try {
      status = await AppLocator.m2.contextStatus(
        draft.id,
        confirmationId,
        draft.revision,
      );
    } catch (_) {
      status = null;
    }
    if (status == null ||
        !current(status) ||
        (expectedId != null && status['context_id'] != expectedId)) {
      // Same backend service as the confirm route, reached through its
      // existing idempotent route. It never writes a confirmation snapshot.
      final built = await AppLocator.m2.buildContext(
        draft.id,
        confirmationId,
        draft.revision,
      );
      expectedId = built.id;
      status = await AppLocator.m2.contextStatus(
        draft.id,
        confirmationId,
        draft.revision,
      );
      if (!current(status) || status['context_id'] != expectedId) {
        throw StateError(
          'The business context is not current and compatible after recovery.',
        );
      }
    }

    final contextId = status['context_id'] as String;
    final reason = status['context_incompatible_reason'];
    if (reason != null && reason != 'CONTRACT_UNREGISTERED') {
      throw StateError(
        'The persisted business context is incompatible ($reason).',
      );
    }
    var verification = 'PACKET_VERIFIED';
    Object? context;
    try {
      context = await AppLocator.m2.readContext(
        draft.id,
        confirmationId,
        draft.revision,
        contextId,
      );
      final data = (context as dynamic).data as Map<String, dynamic>;
      final packet = data['packet'];
      if (packet is! Map ||
          packet['schema_version'] != 'sitewise-business-context/1' ||
          packet['context_version'] != _restoredContextVersion ||
          data['context_id'] != contextId ||
          data['assessment_id'] != draft.id ||
          data['confirmation_id'] != confirmationId ||
          data['assessment_revision'] != draft.revision) {
        throw const FormatException(
          'We could not verify your saved business details. Please refresh and try again.',
        );
      }
    } on AppFailure catch (failure) {
      // Only the exact stale-process refusal is tolerated, and only when the
      // status row already names a current Restored V3 packet. Restarting 8090
      // is the owner's action; until then this is the honest, bounded fallback.
      if (failure.backendCode != 'BCB_CONTRACT_VERSION_UNSUPPORTED' ||
          reason != 'CONTRACT_UNREGISTERED') {
        rethrow;
      }
      verification = 'STATUS_VERIFIED_PACKET_READ_HELD_BY_STALE_PROCESS';
    }
    return {
      'context_id': contextId,
      'status': status,
      'context': context,
      'verification': verification,
    };
  }

  /// Actionable copy for a Stage 2 action that did not reach Stage 3.
  ///
  /// Every message answers the three questions an owner actually has when this
  /// fails, in this order, and never in jargon:
  ///
  /// 1. **Did it go through?** — "nothing was confirmed" / "it is unverified".
  /// 2. **Is my work safe?** — "your saved answers are kept".
  /// 3. **What do I do?** — the one action that resolves this state.
  ///
  /// A backend reference code is appended when the server sent one, so the same
  /// sentence can be quoted in a bug report. No branch says "held" without
  /// saying what was and was not written: "held" alone was the defect this
  /// replaced — a cause-less fallback that could only mean "the client could not
  /// classify what happened", while hiding the cause from whoever had to
  /// diagnose it.
  String _stage2Error(Object failure) {
    if (failure is AppFailure) {
      final String message;
      if (failure.statusCode == 401) {
        message =
            'You are signed out, so the submission was not sent: nothing was '
            'confirmed and your saved answers are unchanged. Sign in again, '
            'then press the button once.';
      } else if (failure.statusCode == 403 || failure.statusCode == 404) {
        message =
            'This assessment is not available to your account, so the '
            'submission was refused: nothing was confirmed. Reopen an '
            'assessment you own and try again.';
      } else if (failure.statusCode == 422) {
        message =
            'The server rejected one of the answers: it no longer matches the '
            'conditions the questionnaire asks, so nothing was confirmed. '
            'Review the flagged answer, save it, then press the button again.';
      } else if (failure.statusCode == 409) {
        message =
            'The server refused the submission because the saved answers and '
            'the confirmation it holds no longer agree. Nothing new was '
            'confirmed and your saved answers are kept. Reload the page, check '
            'the declaration, then press the button again.';
      } else if (failure is NetworkFailure) {
        message =
            'The page could not reach the service, so it does not know whether '
            'the confirmation was written. Your saved answers are kept. Reload '
            'before pressing again: the declaration may already be confirmed, '
            'and this page will then show "Continue to Stage 3".';
      } else if (failure is ResponseFormatFailure) {
        message =
            'The service answered with something this page could not verify, '
            'so nothing is treated as confirmed. Your saved answers are kept. '
            'Reload before pressing again.';
      } else {
        message =
            'The confirmation service failed on its side, so nothing was '
            'confirmed. Your saved answers are kept. Reload, then press the '
            'button again.';
      }
      final code = failure.backendCode;
      if (code != null && RegExp(r'^[A-Za-z0-9_.:-]{1,100}$').hasMatch(code)) {
        return '$message Reference: $code.';
      }
      return message;
    }
    if (failure is FormatException || failure is StateError) {
      // These are this client's own binding checks: the response parsed, but it
      // did not describe the assessment/revision/context it was asked about.
      // The check's own sentence is the cause, so it is shown — stripped of the
      // exception type, which tells the owner nothing.
      return 'The confirmation could not be verified: ${_sentenceOf(failure)} '
          'Nothing is treated as confirmed and your saved answers are kept. '
          'Reload before pressing the button again.';
    }
    return 'This page could not read the service\'s answer, so nothing was '
        'confirmed and your saved answers are kept. Reload before pressing the '
        'button again. Reference: UNEXPECTED_RESPONSE_SHAPE.';
  }

  /// The message of a thrown object as one readable sentence.
  ///
  /// `FormatException.toString()` is `FormatException: …` and
  /// `StateError.toString()` is `Bad state: …`. Neither prefix is information
  /// the owner can use, so only the sentence after it is kept, terminated once.
  String _sentenceOf(Object failure) {
    var text = failure.toString();
    final prefix = text.indexOf(': ');
    if (prefix != -1 && prefix < 24) text = text.substring(prefix + 2);
    text = text.trim();
    if (text.isEmpty) return 'the response did not match this assessment.';
    return text.endsWith('.') ? text : '$text.';
  }

  /// UI-01: persist one permitted finding decision through the existing route.
  ///
  /// The backend accepts exactly two codes. `KEEP_ORIGINAL` means the
  /// declaration stands as written — it is NOT scientific approval, NOT proof
  /// the declaration is correct, and NOT resolution of the uncertainty.
  /// `REVIEW_LATER` is recorded but never satisfies confirmation.
  Future<void> _decide(String findingId, String decision) async {
    final draft = _draft;
    if (draft == null || busy) return;
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      final result = await AppLocator.m2.decide(
        draft,
        findingId,
        decision,
        _uuid4(),
      );
      if (!mounted) return;
      final event = result['event'];
      final saved = event is Map && event['decision'] is String
          ? event['decision'] as String
          : decision;
      setState(() {
        _decisions = {..._decisions, findingId: saved};
        notice = saved == 'KEEP_ORIGINAL'
            ? 'Decision recorded: the declaration stands as written. This is not '
                  'scientific approval and does not resolve the uncertainty.'
            : 'Decision recorded: review deferred. REVIEW_LATER does not satisfy '
                  'confirmation.';
      });
    } catch (_) {
      if (mounted) {
        setState(
          () => error =
              'The finding decision was refused. Reload the current revision and '
              'choose one of the two permitted decisions.',
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _uuid4() {
    final rnd = Random.secure();
    final bytes = List<int>.generate(16, (_) => rnd.nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    final hex = bytes
        .map((byte) => byte.toRadixString(16).padLeft(2, '0'))
        .join();
    return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
  }

  /// Restore the persisted BCB status when a confirmed assessment is reopened.
  ///
  /// Read-only by construction: this calls the status endpoint and never the
  /// build endpoint, so merely opening the page cannot create a context, bump an
  /// attempt counter or write a revision. The entrepreneur is not asked to
  /// confirm again — a confirmation already exists and is the precondition for
  /// reading, not something the read should produce.
  ///
  /// Failure is silent on purpose: an unavailable optional context status must
  /// not prevent the saved declaration from being displayed.
  Future<void> _restoreContextStatus(int request) async {
    final draft = _draft;
    final confirmation = _confirmation;
    if (draft == null || confirmation == null) return;
    try {
      final status = await AppLocator.m2.contextStatus(
        draft.id,
        confirmation['id'] as String,
        draft.revision,
      );
      if (!mounted || request != _request) return;
      setState(() => _contextStatus = status);
    } catch (_) {
      // No persisted context, or the status surface is unavailable. Leave the
      // field null rather than inventing a state.
    }
  }

  /// One readable sentence for the persisted context, or null when there is
  /// nothing to say. STALE is called out explicitly: a context built from an
  /// earlier revision is not the same thing as a current one, and the raw
  /// `source_is_current` boolean is not a sentence an entrepreneur can act on.
  String? _contextSummary() {
    final status = _contextStatus;
    if (status == null) return null;
    final state = status['status'];
    final contextId = status['context_id'];
    final current = status['source_is_current'] == true;
    final lastCode = status['last_code'];
    switch (state) {
      case 'PERSISTED':
        if (!current) {
          final reason = status['context_incompatible_reason'];
          return 'Business context ${contextId ?? ''} needs revalidation: its '
              'saved source bindings do not match the current confirmed context'
              '${reason == null ? '' : ' ($reason)'}. The declaration revision '
              'alone does not establish applicability.';
        }
        return 'Business context ${contextId ?? ''} is persisted and current '
            'for this confirmation.';
      case 'HELD':
        return 'Business context is HELD${lastCode == null ? '' : ' ($lastCode)'}'
            '. No context was built.';
      case 'FAILED':
        return 'Business context build FAILED'
            '${lastCode == null ? '' : ' ($lastCode)'}.';
      case 'PENDING':
        return 'Business context build is pending.';
      default:
        return 'Business context status: $state'
            '${lastCode == null ? '' : ' ($lastCode)'}.';
    }
  }

  /// Read the draft concept preview for the saved revision.
  ///
  /// `expected_revision` is the revision the card labels itself with, so the
  /// preview can never be presented against a revision it was not built from:
  /// the server refuses a mismatch with 409 rather than answering with whatever
  /// happens to be current. The request is read-only, which is why it is safe to
  /// run on open and after every successful save instead of behind a control the
  /// entrepreneur has to remember to press.
  Future<void> _loadConceptPreview() async {
    final draft = _draft;
    if (draft == null) return;
    final revision = draft.revision;
    final ticket = ++_conceptPreviewTicket;
    setState(() {
      _conceptPreviewLoading = true;
      _conceptPreviewError = null;
    });
    try {
      final body = await AppLocator.m2.conceptPreview(draft.id, revision);
      if (!mounted || ticket != _conceptPreviewTicket) return;
      // The draft may have advanced — or been replaced by another assessment —
      // while this request was in flight. A preview for a superseded revision
      // is stale by definition, so it is discarded rather than shown under the
      // current revision number.
      if (_draft?.id != draft.id || _draft?.revision != revision) return;
      setState(() {
        _conceptPreview = body;
        _conceptPreviewError = null;
      });
    } catch (failure) {
      if (!mounted || ticket != _conceptPreviewTicket) return;
      if (_draft?.id != draft.id || _draft?.revision != revision) return;
      setState(() {
        _conceptPreview = null;
        _conceptPreviewError = _conceptPreviewFailure(failure);
      });
    } finally {
      if (mounted && ticket == _conceptPreviewTicket) {
        setState(() => _conceptPreviewLoading = false);
      }
    }
  }

  /// Why the preview is absent, in terms the reader can act on.
  ///
  /// The endpoint separates a stale revision from an instrument that is not
  /// available to this account. Collapsing those into one sentence would tell
  /// the entrepreneur to reload when reloading cannot possibly help.
  String _conceptPreviewFailure(Object failure) {
    const tail = 'No confirmation and no business context were created.';
    if (failure is AppFailure) {
      final code = failure.backendCode;
      switch (code) {
        case 'M2_PREVIEW_STALE_REVISION':
          return 'The saved answers changed while the preview was being read, '
              'so it was discarded rather than shown against the wrong '
              'revision. $tail';
        case 'CONCEPT_PREVIEW_UNSUPPORTED_INSTRUMENT':
          return 'This assessment is not on the M2 V2 instrument, and the '
              'deterministic concept preview is defined for M2 V2 only. $tail';
        case 'M2_INSTRUMENT_UNAVAILABLE':
        case 'INSTRUMENT_UNAUTHORIZED':
          return 'The instrument version behind this assessment is not usable '
              'by this account, so no concept could be projected. $tail';
      }
      if (failure.statusCode == 404) {
        return 'This assessment is not readable by the signed-in account, so '
            'no concept was projected. $tail';
      }
      if (failure is NetworkFailure) {
        return 'The concept preview could not be reached. The saved answers are '
            'unaffected. $tail';
      }
      final reason = code ?? failure.statusCode?.toString();
      return 'The concept preview could not be read'
          '${reason == null ? '' : ' ($reason)'}. $tail';
    }
    return 'The concept preview could not be read. $tail';
  }

  /// The question text behind an item key, so a gap names the question the
  /// entrepreneur actually saw rather than an internal code alone.
  String _itemLabel(String key) {
    for (final item in _draft?.items ?? const <Map<String, dynamic>>[]) {
      if (item['item_key'] != key) continue;
      final title = item['title'] ?? item['question_text'];
      return title is String && title.isNotEmpty ? '$key — $title' : key;
    }
    return key;
  }

  List<String> _keyList(Object? raw) => [
    for (final entry in raw is List ? raw : const [])
      if (entry is String) entry,
  ];

  Future<void> _readContextStatus() async {
    final draft = _draft;
    final confirmation = _confirmation;
    if (draft == null || confirmation == null || busy) return;
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    try {
      final status = await AppLocator.m2.contextStatus(
        draft.id,
        confirmation['id'] as String,
        draft.revision,
      );
      if (!mounted) return;
      setState(() => _contextStatus = status);
    } catch (_) {
      if (mounted) {
        setState(
          () => error =
              'The business-context status could not be read. Persisted BCB is '
              'default-off and requires verified tenant/concept/geography/'
              'purpose bindings.',
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  // --- rendering -----------------------------------------------------------

  /// True while the very first read is in flight and nothing has been resolved.
  ///
  /// Distinct from [busy], which is also raised by saves and switches that have
  /// content on screen.
  bool get _bootstrapping =>
      busy && _draft == null && _assessments.isEmpty && _instruments.isEmpty;

  /// The chooser's shape before anything is known: same containers, skeletons.
  Component _chooserSkeleton() => div(
    classes: 'stack',
    attributes: const {'aria-busy': 'true'},
    [
      const Skeleton(variant: 'text'),
      const Skeleton(variant: 'row', count: 2),
    ],
  );

  Component _statusLine() {
    if (_bootstrapping) {
      return p(
        classes: 'sr-muted',
        attributes: const {'role': 'status', 'aria-live': 'polite'},
        [Component.text('Loading your business declaration…')],
      );
    }
    if (busy) {
      return p(classes: 'sr-muted', [Component.text('Working…')]);
    }
    if (error != null) {
      return p(classes: 'm1-error', [Component.text(error!)]);
    }
    if (notice.isNotEmpty) {
      return p(classes: 'm1-feedback', [Component.text(notice)]);
    }
    return p(classes: 'sr-muted', [
      Component.text('No action taken yet in this session.'),
    ]);
  }

  Component _chooser() {
    // The chooser names what the server returned. While the first read is still
    // in flight it knows nothing, and its empty branch ("no saved assessment and
    // no authorized instrument") is a conclusion the page has not earned yet.
    if (_bootstrapping) return _chooserSkeleton();
    if (_assessments.isNotEmpty) {
      return div(classes: 'stack', [
        p(classes: 'sr-muted', [
          Component.text(
            'Saved M2 assessments for this account (server list).',
          ),
        ]),
        for (final row in _assessments)
          button(
            classes:
                'sr-button${row['id'] == _selected ? ' sr-button--primary' : ''}',
            attributes: {'type': 'button'},
            onClick: busy ? null : () => _open(row['id'] as String),
            [
              Component.text(
                '${row['id']} · revision ${row['revision'] ?? '—'}',
              ),
            ],
          ),
      ]);
    }
    if (_instruments.isEmpty) {
      return p(classes: 'sr-muted', [
        Component.text(
          'No saved M2 assessment and no authorized instrument version was '
          'returned, so there is nothing to open. No questionnaire is created '
          'locally.',
        ),
      ]);
    }
    return div(classes: 'stack', [
      p(classes: 'sr-muted', [
        Component.text(
          'Start an M2 assessment from an authorized instrument version. The '
          'instrument, not this page, defines the questions.',
        ),
      ]),
      for (final row in _instruments)
        button(
          classes: 'sr-button',
          attributes: {'type': 'button'},
          onClick: busy ? null : () => _create(row['id'] as String),
          [
            Component.text(
              '${row['code'] ?? row['id']} · ${row['version_tag'] ?? ''} · '
              '${row['approval_state'] ?? ''}',
            ),
          ],
        ),
    ]);
  }

  Component _editor() {
    final draft = _draft;
    if (draft == null) {
      return p(classes: 'sr-muted', [
        Component.text('Select or create an M2 assessment to load its items.'),
      ]);
    }
    final items = _items;
    if (items.isEmpty) {
      return p(classes: 'sr-muted', [
        Component.text(
          'This instrument version exposes no questionnaire items.',
        ),
      ]);
    }
    // The instrument, not this page, defines the items and their order. What
    // this panel decides is only how they are presented: one question at a
    // time in the same card layout the Stage 2 questionnaire uses, instead of
    // every item stacked as its own editor. Eleven stacked editors made the
    // page read like a debug dump and hid the question that was actually being
    // answered.
    final index = _itemIndex.clamp(0, items.length - 1);
    final savedCount = items
        .where((item) => draft.answers.containsKey(item['item_key']))
        .length;
    // Progress is measured against what confirmation actually requires: an
    // applicable question marked effective_required by the server. Counting
    // inapplicable conditionals as "missing" made a complete draft look
    // unfinished, and counting raw saves flattered an empty one.
    final requiredItems = items
        .where((item) => item['effective_required'] == true)
        .toList();
    final requiredAnswered = requiredItems
        .where(
          (item) =>
              (draft.answers[item['item_key']]?['answer_state']) == 'ANSWERED',
        )
        .length;
    final requiredTotal = requiredItems.length;
    return div(classes: 'asw-qlayout m2q', [
      // Left: the instrument's own item list.
      aside(classes: 'asw-qnav', [
        div(classes: 'asw-qnav__head', [
          div(classes: 'asw-qnav__headrow', [
            h3(classes: 'asw-qnav__title', [
              Component.text('Questions (${items.length})'),
            ]),
            span(classes: 'asw-qnav__position', [
              Component.text('${index + 1} of ${items.length}'),
            ]),
          ]),
          p(
            classes: 'small asw-muted',
            attributes: const {'aria-live': 'polite'},
            [
              Component.text(
                '$requiredAnswered of $requiredTotal required answered · '
                '$savedCount saved',
              ),
            ],
          ),
          div(
            classes: 'asw-qnav__rail',
            attributes: const {'aria-hidden': 'true'},
            [
              div(
                classes: 'asw-qnav__fill',
                styles: Styles(
                  width: Unit.percent(
                    requiredTotal == 0
                        ? 0
                        : requiredAnswered / requiredTotal * 100,
                  ),
                ),
                const [],
              ),
            ],
          ),
        ]),
        nav(
          classes: 'asw-qnav__list',
          attributes: const {'aria-label': 'Choose a questionnaire item'},
          [
            for (final (i, item) in items.indexed)
              button(
                classes: 'asw-qnav__item${i == index ? ' is-current' : ''}',
                attributes: {
                  'type': 'button',
                  if (i == index) 'aria-current': 'step',
                },
                events: events(onClick: () => setState(() => _itemIndex = i)),
                [
                  span(classes: 'asw-qnav__label', [
                    Component.text(item['item_key'] as String? ?? '—'),
                  ]),
                  if ((item['question_text'] as String? ?? '').isNotEmpty)
                    span(classes: 'asw-qnav__text', [
                      Component.text(item['question_text'] as String),
                    ]),
                  span(classes: 'asw-qnav__state', [
                    Component.text(
                      _isDirty(item)
                          ? '…'
                          : draft.answers[item['item_key']]?['answer_state'] ==
                                'ANSWERED'
                          ? '✓'
                          : '',
                    ),
                  ]),
                ],
              ),
          ],
        ),
        div(classes: 'asw-qnav__foot', [
          Component.text(
            'Assessment ${draft.id} · revision ${draft.revision}. The '
            'instrument defines these items and their order.',
          ),
        ]),
      ]),

      // Right: the current item.
      div(classes: 'asw-qcard', [
        _itemEditor(draft, items[index], index, items.length),
      ]),
    ]);
  }

  /// One instrument item in the question-card layout: the item key as the
  /// card's code, the prompt, the server-reported requiredness, the answer
  /// state the instrument allows, the option set and this item's own save
  /// control. Every value still comes from the server; nothing is inferred.
  /// Choices come from the declared `values`, or from the saved answer of the
  /// item named by `values_from` — never from a hardcoded option list.
  List<String> _compositeChoices(Map<String, dynamic> field) {
    final declared = field['values'];
    if (declared is List) return [for (final v in declared) '$v'];
    final source = field['values_from'];
    if (source is String) {
      final answer = _draft?.answers[source];
      final value = answer is Map
          ? (answer['value_json'] ?? answer['value'])
          : null;
      if (value is List) return [for (final v in value) '$v'];
    }
    return const <String>[];
  }

  /// The instrument version the declaration is being written against.
  ///
  /// Sample guidance is written for one instrument, so it is gated on this
  /// value rather than on the page or the assessment.
  String? get _instrumentVersion {
    final instrument = _draft?.data['instrument'];
    if (instrument is! Map) return null;
    final tag = instrument['version_tag'];
    return tag is String ? tag : null;
  }

  /// Restored V3 is the only instrument whose Stage 2 submits directly to a
  /// deterministic persisted business context. M2V2 keeps the older
  /// review/confirm/concept-preview flow byte-for-byte.
  bool get _isRestoredV3 => _instrumentVersion == 'M2V3-RESTORED-06c074e10dc6';

  static const _restoredContextVersion = 'BCB-RESTORED-V3/1';
  static final RegExp _uuidPattern = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  );

  /// The option codes currently selected for another item.
  ///
  /// Unsaved edits win over the saved answer: an owner who has just ticked a
  /// category must see that category's product examples immediately, without
  /// waiting for a save round. Composite items keep their values elsewhere, so
  /// this reads both shapes.
  List<String> _selectedCodesOf(String itemKey) {
    final live = _editorCodes[itemKey];
    if (live != null && live.isNotEmpty) return live;
    final answer = _draft?.answers[itemKey];
    if (answer is! Map) return const <String>[];
    final value = answer['value_json'] ?? answer['value'];
    if (value is List) return [for (final v in value) '$v'];
    return const <String>[];
  }

  /// A clearly labelled example block, rendered outside the editable control.
  ///
  /// It is an `aside` so it is not mistaken for part of the form, and it
  /// carries no `for`, no input and no handler: nothing here can become a
  /// stored answer.
  Component _sampleGuidance(M2SampleGuidance guidance) => aside(
    classes: 'asw-sample',
    attributes: {'aria-label': 'Example guidance'},
    [
      p(classes: 'asw-sample__label', [Component.text(guidance.heading)]),
      for (final line in guidance.lines)
        p(classes: 'asw-sample__text', [Component.text(line)]),
      p(classes: 'asw-sample__note', [
        Component.text(
          'Example only. This information will not be saved as your answer or '
          'used as customer evidence.',
        ),
      ]),
    ],
  );

  /// The declared fields of a composite item.
  ///
  /// [only] narrows the render to a named subset so one item can be presented
  /// as several contextual sections without duplicating the schema or the
  /// controls. [showActions] is false when the surrounding surface owns
  /// persistence (the guided questionnaire autosaves).
  Component _compositeEditor(
    Map<String, dynamic> item, {
    List<String>? only,
    bool showActions = true,
  }) {
    final key = item['item_key'] as String? ?? '';
    final values = _editorComposite[key] ?? const <String, dynamic>{};
    final state = _editorState[key] ?? 'ANSWERED';
    // Only complain about what the entrepreneur has actually started editing.
    final problem = _touched.contains(key)
        ? _compositeError(item, values)
        : null;
    final fields = [
      for (final field in _compositeFields(item))
        if (only == null || only.contains('${field['name']}')) field,
    ];
    return div(classes: 'asw-composite', [
      // Every declared field is rendered. The schema has one conditional idea —
      // `conditional_required` — and it governs requiredness, not existence:
      // hiding an optional field until its trigger fires made "details" (declared,
      // 4000 characters) impossible to write whenever the review was CONFIRMED.
      for (final field in fields)
        _compositeField(item, field, values, state),
      if (problem != null && showActions)
        p(
          classes: 'small',
          attributes: {'role': 'alert'},
          [Component.text(problem)],
        ),
      if (showActions)
        div(classes: 'row', [
          button(
            classes: 'sr-button sr-button--primary',
            attributes: {'type': 'button', 'id': 'm2-save-$key'},
            onClick: (busy || state != 'ANSWERED' || problem != null)
                ? null
                : () => _saveAnswer(item),
            [Component.text('Save answer')],
          ),
          if (_canSkip(item))
            button(
              classes: 'sr-button',
              attributes: {'type': 'button'},
              onClick: busy
                  ? null
                  : () => _saveAnswer(item, overrideState: 'NOT_PROVIDED'),
              [Component.text('Not applicable')],
            ),
        ]),
    ]);
  }

  Component _compositeField(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Map<String, dynamic> values,
    String state,
  ) {
    final key = item['item_key'] as String? ?? '';
    final name = '${field['name']}';
    final type = '${field['type']}';
    final fieldLabel = _compositeFieldLabel(field);
    final required = _compositeFieldRequired(item, field, values);
    final disabled = !_answerable(item);
    final value = values[name];
    final id = 'm2-$key-$name';
    if (key == 'V3_SETUP' && name == 'budget' && type == 'AMOUNT_MYR') {
      return _rentalBudgetField(item, field, value, id);
    }
    if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
        key == 'V3_DETAILS') {
      if (['product', 'portion', 'price', 'fulfil', 'charges'].contains(name) &&
          values['exact'] != 'YES')
        return const Component.fragment([]);
      if (field['ui_checkbox'] == true)
        return div(classes: 'm2-exact-offer', [
          label([
            input<bool>(
              type: InputType.checkbox,
              checked: value == 'YES',
              disabled: disabled,
              events: events(
                onChange: (_) =>
                    _setComposite(item, name, value == 'YES' ? 'NO' : 'YES'),
              ),
            ),
            Component.text(fieldLabel),
          ]),
          if (name == 'exact')
            p(classes: 'small asw-muted', [
              Component.text(
                value == 'YES'
                    ? 'Complete offer terms enable exact-price acceptability '
                          'research (O03 validation). Enter the product, '
                          'quantity, price, service format and charge condition; '
                          'a spending range such as F4 is not an exact offer.'
                    : 'Pricing exploration (O03) remains available without an '
                          'exact offer: questions can ask which price and '
                          'charge information customers need before judging '
                          'value. Tick this only if you have decided a specific '
                          'priced offer.',
              ),
            ]),
        ]);
    }
    // A single-choice field stores one String; a multi-choice field stores a
    // List. Reading only the List form left every composite radio group
    // unselected when the item was reopened, so a saved `CONFIRMED` review or a
    // saved `PRICED` decision looked unanswered — and the example keyed to that
    // choice contradicted the control beside it.
    final selected = value is List
        ? [for (final v in value) '$v']
        : (value == null ? const <String>[] : ['$value']);

    Component choice(String code, bool multi) =>
        label(classes: 'asw-answer${selected.contains(code) ? ' is-on' : ''}', [
          input<bool>(
            type: multi ? InputType.checkbox : InputType.radio,
            name: id,
            // Each choice needs its own id: one shared id across a radio or
            // checkbox group is invalid HTML and leaves `for` pointing at
            // nothing, so a label click would not reliably toggle its input.
            attributes: {'id': '$id-${code.toLowerCase()}'},
            checked: selected.contains(code),
            disabled: disabled,
            events: events(
              onChange: (_) {
                if (multi) {
                  final next = [...selected];
                  if (next.contains(code)) {
                    next.remove(code);
                  } else {
                    next.add(code);
                  }
                  if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
                      key == 'V3_DETAILS') {
                    const exclusive = {'Not decided', 'None planned'};
                    if (exclusive.contains(code) && next.contains(code)) {
                      next
                        ..clear()
                        ..add(code);
                    } else if (!exclusive.contains(code)) {
                      next.removeWhere(exclusive.contains);
                    }
                  }
                  _setComposite(item, name, next);
                } else {
                  _setComposite(item, name, code);
                }
              },
            ),
          ),
          Component.text(_humanise(code)),
        ]);

    // `for` is only meaningful when the field renders one input carrying that
    // id. A choice group or a list has no single target, and pointing `for` at a
    // non-existent element is worse than having no `for` at all.
    final singleInput = type != 'ENUM' && type != 'MULTI' && type != 'LIST';
    return div(classes: 'asw-composite__field', [
      label(
        attributes: {if (singleInput) 'for': id},
        [Component.text(required ? '$fieldLabel *' : fieldLabel)],
      ),
      // The charge condition is the term owners most often leave ambiguous.
      // Naming the difference here keeps "I have not decided" from reading as
      // "no extra charge" — only the explicit declaration completes the offer.
      if (_instrumentVersion == 'M2V3-RESTORED-06c074e10dc6' &&
          key == 'V3_DETAILS' &&
          name == 'charges')
        p(classes: 'small asw-muted', [
          Component.text(
            '“All charges included” declares the charge condition and completes '
            'the offer. “Additional charges not yet specified” and “Not '
            'decided” are honest answers, but the total price is still open, '
            'so exact-price validation stays held.',
          ),
        ]),
      if (type == 'ENUM' || type == 'MULTI')
        // Grouped so a supporting section can lay its choices out in columns
        // without the field's own label joining the grid.
        div(classes: 'asw-composite__choices', [
          for (final code in _compositeChoices(field))
            choice(code, type == 'MULTI'),
        ])
      else if (type == 'LIST')
        _compositeList(item, field, values, state)
      else if (type == 'AMOUNT_MYR')
        // Money stays a single-line numeric field: a newline is not part of an
        // amount, and the decimal keyboard hint only means something on an input.
        input<String>(
          type: InputType.text,
          value: value is String ? value : '',
          attributes: {
            'id': id,
            'aria-label': fieldLabel,
            'inputmode': 'decimal',
            'placeholder': '0.00',
          },
          events: events<String>(onInput: (v) => _setComposite(item, name, v)),
        )
      else
        // TEXT is arbitrary text. A single-line input silently drops newlines,
        // so a note the entrepreneur wrote on two lines came back as one — the
        // stored value must be what was typed, not what an <input> can hold.
        textarea(
          rows: field['max_length'] is int && (field['max_length'] as int) > 200
              ? 4
              : 1,
          classes: 'm1-textarea',
          attributes: {'id': id, 'aria-label': fieldLabel},
          events: events<String>(onInput: (v) => _setComposite(item, name, v)),
          [Component.text(value is String ? value : '')],
        ),
      // Guidance sits outside the control, so it stays readable while the owner
      // types and can never be mistaken for the value. It is shown only when an
      // example matches the decision and selections currently in force.
      if (m2SampleGuidance(
            instrumentVersion: _instrumentVersion,
            itemKey: key,
            fieldName: name,
            values: values,
            selectedCodes: _selectedCodesOf,
          )
          case final guidance?)
        _sampleGuidance(guidance),
    ]);
  }

  Component _rentalBudgetField(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Object? value,
    String id,
  ) {
    final name = '${field['name']}';
    final current = value is String ? value : '';
    final disabled = !_answerable(item);
    final clearDisabled = disabled || current.trim().isEmpty;
    const quickAmounts = {
      '2000': 'RM 2,000',
      '3000': 'RM 3,000',
      '5000': 'RM 5,000',
      '10000': 'RM 10,000',
    };
    bool selected(String amount) {
      final typed = double.tryParse(current.trim());
      final option = double.tryParse(amount);
      return typed != null && option != null && typed == option;
    }

    return div(
      classes: 'asw-composite__field guided-m2__rental-budget__field',
      [
        label(
          attributes: {'for': id},
          [Component.text('Maximum Monthly Rent')],
        ),
        div(classes: 'guided-m2__rental-budget__amount', [
          span(classes: 'guided-m2__rental-budget__prefix', [
            Component.text('RM'),
          ]),
          input<String>(
            type: InputType.text,
            value: current,
            disabled: disabled,
            attributes: {
              'id': id,
              'aria-label': 'Maximum Monthly Rent',
              'inputmode': 'decimal',
              'placeholder': '0.00',
              'autocomplete': 'off',
            },
            events: events<String>(
              onInput: (v) => _setComposite(item, name, v),
            ),
          ),
          span(classes: 'guided-m2__rental-budget__suffix', [
            Component.text('/ month'),
          ]),
        ]),
        div(classes: 'guided-m2__rental-budget__quick', [
          for (final entry in quickAmounts.entries)
            button(
              classes:
                  'sr-button sr-button--quiet guided-m2__rental-budget__chip'
                  '${selected(entry.key) ? ' is-selected' : ''}',
              attributes: {
                'type': 'button',
                'aria-pressed': '${selected(entry.key)}',
                if (disabled) 'disabled': 'true',
              },
              onClick: disabled
                  ? null
                  : () => _setComposite(item, name, entry.key),
              [Component.text(entry.value)],
            ),
        ]),
        button(
          classes: 'sr-button sr-button--quiet guided-m2__rental-budget__clear',
          attributes: {
            'type': 'button',
            'aria-label': 'Clear monthly rent input',
            if (clearDisabled) 'disabled': 'true',
          },
          onClick: clearDisabled ? null : () => _setComposite(item, name, ''),
          [Component.text('Clear input')],
        ),
      ],
    );
  }

  Component _compositeList(
    Map<String, dynamic> item,
    Map<String, dynamic> field,
    Map<String, dynamic> values,
    String state,
  ) {
    final name = '${field['name']}';
    final raw = values[name];
    final rows = raw is List
        ? [
            for (final row in raw)
              if (row is Map) Map<String, dynamic>.from(row),
          ]
        : <Map<String, dynamic>>[];
    final itemFields = field['item_fields'] is List
        ? [
            for (final sub in field['item_fields'] as List)
              if (sub is Map) Map<String, dynamic>.from(sub),
          ]
        : <Map<String, dynamic>>[];
    final disabled = !_answerable(item);

    return div(classes: 'asw-composite__list', [
      for (var i = 0; i < rows.length; i++)
        div(classes: 'asw-composite__row', [
          for (final sub in itemFields)
            label([
              Component.text('${sub['label'] ?? _humanise('${sub['name']}')}'),
              input<String>(
                type: InputType.text,
                value: rows[i]['${sub['name']}'] is String
                    ? rows[i]['${sub['name']}'] as String
                    : '',
                attributes: {'aria-label': '${sub['name']} $i'},
                events: events<String>(
                  onInput: (v) {
                    final next = [
                      for (final row in rows) {...row},
                    ];
                    next[i] = {...next[i], '${sub['name']}': v};
                    _setComposite(item, name, next);
                  },
                ),
              ),
            ]),
          button(
            classes: 'sr-button',
            attributes: {'type': 'button'},
            onClick: disabled
                ? null
                : () {
                    final next = [
                      for (final row in rows) {...row},
                    ]..removeAt(i);
                    _setComposite(item, name, next);
                  },
            [Component.text('Remove')],
          ),
        ]),
      button(
        classes: 'sr-button',
        attributes: {'type': 'button'},
        onClick: disabled
            ? null
            : () {
                final next = [
                  for (final row in rows) {...row},
                  <String, dynamic>{},
                ];
                _setComposite(item, name, next);
              },
        [Component.text('Add ${_humanise(name)} entry')],
      ),
    ]);
  }

  Component _itemEditor(
    M2Draft draft,
    Map<String, dynamic> item,
    int index,
    int total, {
    bool showNavigation = true,
    bool guided = false,
    bool showHeader = true,
    bool showPrompt = true,
  }) {
    final key = item['item_key'] as String? ?? '';
    final kind = item['answer_kind'] as String? ?? '';
    final options = _options(item);
    final editable = _editable(item);
    final multi = kind == 'MULTI';
    final codes = _editorCodes[key] ?? const <String>[];
    final saved = draft.answers.containsKey(key) && !_isDirty(item);
    final mode = _cardMode(item);
    return div(
      attributes: {'id': 'm2-item-$key'},
      [
        // The guided card already states the category and the position, so the
        // editor's own code/position header would print the same count twice.
        if (showHeader)
          div(classes: 'asw-qcard__header', [
            span(classes: 'asw-qcard__code', [Component.text(key)]),
            span(classes: 'asw-qcard__position', [
              Component.text('Question ${index + 1} of $total'),
            ]),
            if (_isDirty(item))
              span(classes: 'small asw-muted', [
                Component.text(
                  component.embedded
                      ? '· saving automatically…'
                      : '· unsaved changes',
                ),
              ]),
          ]),
        if (guided) ...[
          if (showPrompt)
            h2(classes: 'guided-m2__question', [
              Component.text(
                guidedHeading(key, '${item['question_text'] ?? ''}'),
              ),
            ]),
          if (guidedQuestionHint(key) case final hint?)
            p(classes: 'guided-m2__hint', [Component.text(hint)]),
          if ('${item['selection_reason'] ?? ''}'.trim().isNotEmpty)
            div(classes: 'guided-m2__why', [
              span(
                classes: 'material-symbols-outlined',
                [Component.text('info')],
              ),
              div([
                span([Component.text("Why we're asking this")]),
                Component.text('${item['selection_reason']}'),
              ]),
            ]),
        ] else if (showPrompt)
          h2(classes: 'asw-qcard__prompt', [
            Component.text(item['question_text'] as String? ?? ''),
          ]),
        div(classes: 'asw-qcard__meta', [
          span(classes: 'asw-qcard__required', [
            Component.text(_cardStatusLabel(item, mode)),
          ]),
          span(classes: 'small asw-muted', [
            Component.text(
              mode == 'answerable'
                  ? (multi
                        ? 'Select all that apply.'
                        : 'Choose one answer only.')
                  : '',
            ),
          ]),
        ]),
        if (mode == 'waiting')
          _infoNotice(
            'Answer ${_parentKey(item) ?? 'the earlier question'} first',
            'This question depends on ${_parentTitle(item)}. Its options appear '
                'once that answer is saved.',
          ),
        if (mode == 'inapplicable')
          _infoNotice(
            'Not applicable',
            'This question does not apply given your answer to '
                '${_parentTitle(item)}. You can move on.',
          ),
        if (mode == 'no_input')
          _infoNotice(
            'No answer set in this instrument version',
            'Nothing can be selected here. This is a property of the instrument, '
                'not a problem with your answer.',
          ),
        if (mode == 'inapplicable' && saved)
          _infoNotice(
            'A previous answer no longer applies',
            'You answered this before ${_parentTitle(item)} changed. It is not '
                'used while the question does not apply, and it has not been '
                'deleted.',
            action: (
              'Mark as not applicable',
              () => _saveAnswer(item, overrideState: 'NOT_APPLICABLE'),
            ),
          ),
        if (mode == 'answerable' && !editable)
          _infoNotice(
            'No answer set in this instrument version',
            'Nothing can be selected here.',
          ),
        div(classes: 'asw-qcard__answers', [
          if (mode == 'answerable' && kind == 'COMPOSITE')
            _compositeEditor(item, showActions: !guided)
          else if (mode == 'answerable' && kind == 'TEXT')
            textarea(
              rows: 5,
              classes: 'm1-textarea',
              attributes: {'aria-label': key},
              onInput: (value) {
                setState(() {
                  _editorText[key] = value;
                  _touched.add(key);
                });
                _scheduleAutoSave(textInput: true);
              },
              [Component.text(_editorText[key] ?? '')],
            )
          else if (mode == 'answerable')
            for (final option in options)
              label(
                classes: guided
                    ? 'guided-m2__answer${codes.contains(option['code']) ? ' is-on' : ''}'
                    : 'asw-answer${codes.contains(option['code']) ? ' is-on' : ''}',
                [
                  input<bool>(
                    type: multi ? InputType.checkbox : InputType.radio,
                    name: 'm2-$key',
                    checked: codes.contains(option['code']),
                    // A skipped single/multi item keeps ANSWERED among its
                    // allowed states, so the same rule applies here: the
                    // choice stays open and picking one re-opens the answer.
                    disabled: !_answerable(item),
                    events: events(
                      onChange: (_) {
                        setState(() {
                          final code = option['code'] as String;
                          final current = [
                            ...(_editorCodes[key] ?? const <String>[]),
                          ];
                          if (multi) {
                            current.contains(code)
                                ? current.remove(code)
                                : current.add(code);
                          } else {
                            current
                              ..clear()
                              ..add(code);
                          }
                          _editorCodes[key] = current;
                          _touched.add(key);
                          _editorState[key] = 'ANSWERED';
                        });
                        _scheduleAutoSave();
                      },
                    ),
                  ),
                  if (guided && guidedOptionIcon(key, '${option['code']}') != null)
                    span(
                      classes: 'material-symbols-outlined guided-m2__answer-icon',
                      attributes: const {'aria-hidden': 'true'},
                      [
                        Component.text(
                          guidedOptionIcon(key, '${option['code']}')!,
                        ),
                      ],
                    ),
                  span(
                    classes: guided
                        ? 'guided-m2__answer-text'
                        : 'asw-answer__label',
                    [
                      span(
                        classes: guided
                            ? 'guided-m2__answer-title'
                            : 'asw-answer__label',
                        [
                          Component.text(
                            '${option['label'] ?? option['code']}',
                          ),
                        ],
                      ),
                      if (guided)
                        ?_guidedHintSpan(key, '${option['code'] ?? ''}'),
                    ],
                  ),
                ],
              ),
        ]),
        if (guided)
          details(classes: 'guided-m2__original', [
            summary([
              Component.text('Original question wording · $key'),
            ]),
            p([Component.text('${item['question_text'] ?? ''}')]),
          ]),
        // No "skip for now" affordance: an optional item is either answered or
        // left unanswered, and leaving it unanswered is already a valid state the
        // review step reports. An explicit skip button added a second way to say
        // the same thing, and a NOT_PROVIDED toggle that could be flipped back and
        // forth made the saved state harder to read than the answer itself.
        if (showNavigation)
          div(classes: 'asw-qcard__footer', [
            div(classes: 'asw-qcard__group', [
              ActionButton(
                'Previous',
                variant: 'secondary',
                onClick: index == 0
                    ? null
                    : () => setState(() => _itemIndex = index - 1),
              ),
            ]),
            div(classes: 'asw-qcard__group', [
              // One primary action per card: the forward step while there is one,
              // and the save itself on the last item. Two dark buttons side by side
              // read as a choice between two equally weighted actions, which is not
              // what this card offers.
              if (!component.embedded)
                ActionButton(
                  busy ? 'Saving…' : 'Save answer',
                  variant: index < total - 1 ? 'secondary' : 'primary',
                  icon: 'save',
                  onClick: busy ? null : () => _saveAnswer(item),
                ),
              if (index < total - 1)
                ActionButton(
                  'Next question',
                  icon: 'arrow_forward',
                  onClick: () => setState(() => _itemIndex = index + 1),
                ),
            ]),
          ]),
        // Kept visible on purpose: this card writes to the real M2 router, and
        // the endpoint is how a reviewer checks that claim.
        if (!component.embedded)
          p(classes: 'small asw-muted m2q__endpoint', [
            Component.text(
              'Writes PUT /api/v1/m2/assessments/{id}/answers/$key',
            ),
          ]),
      ],
    );
  }

  Component _infoNotice(
    String title,
    String body, {
    (String, void Function())? action,
  }) => div(classes: 'notice', [
    p([Component.text(title)]),
    p(classes: 'small asw-muted', [Component.text(body)]),
    if (action != null)
      ActionButton(action.$1, variant: 'secondary', onClick: action.$2),
  ]);

  /// Candidate BDJ evaluation panel — **retained, no longer mounted**.
  ///
  /// Stage 2 simplification removed this block from the Stage 2 surface: the
  /// business review runs from Stage 3, which is the stage that reads its
  /// result, and a Stage 2 panel that lists findings invited the owner to
  /// resolve Stage 3 work before leaving Stage 2. The builder is kept verbatim
  /// because deleting a governed surface needs the owner's approval, and the
  /// findings/decision contract it renders is still live on the Stage 3 side.
  ///
  /// It was previously mounted from `build()` for a confirmed revision after
  /// having been unreachable (DD-039). Pressing its button dispatched a real
  /// governed model call under the adopted ruleset and required a real-data
  /// authorization; that route is untouched and still reachable from Stage 3.
  // ignore: unused_element
  Component _bdj() {
    final sheet = _worksheet;
    final findings = [
      for (final f in (sheet?['findings'] as List? ?? const []))
        if (f is Map) f.cast<String, dynamic>(),
    ];
    return div(classes: 'stack', [
      h2([Component.text('Business description and candidate BDJ')]),
      p(classes: 'sr-muted', [
        Component.text(
          'The business review is run from Stage 3, which is the stage that '
          'reads its result. This panel shows the findings already recorded for '
          'the confirmed revision and the two decisions the backend accepts; it '
          'does not dispatch a provider call.',
        ),
      ]),
      if (sheet == null)
        p(classes: 'sr-muted', [
          Component.text('No evaluation has been read for this revision.'),
        ])
      else ...[
        p(classes: 'sr-muted', [
          Component.text(
            'Worksheet at revision ${sheet['revision']} · findings '
            '${findings.length}',
          ),
        ]),
        for (final f in findings) _findingCard(f),
        if (findings.isEmpty)
          p(classes: 'sr-muted', [
            Component.text(
              'The ruleset recorded no candidate issue. That is not a viability '
              'or completeness judgement.',
            ),
          ]),
      ],
    ]);
  }

  /// UI-01: one finding with its real source references and the two decisions
  /// the backend actually accepts. No other code is offered.
  Component _findingCard(Map<String, dynamic> f) {
    final id = f['id'] as String? ?? '';
    final decided = _decisions[id];
    final draft = _draft;
    final byId = <String, String>{};
    final answerOf = <String, Map>{};
    if (draft != null) {
      draft.answers.forEach((key, value) {
        if (value is Map) {
          answerOf[key] = value;
          final rid = value['id'];
          if (rid is String) byId[rid] = key;
        }
      });
    }
    final refs = f['source_answer_ids'] is List
        ? f['source_answer_ids'] as List
        : const [];
    final items = [for (final r in refs) byId['$r'] ?? '—'];
    final values = [
      for (final r in refs)
        if (byId['$r'] != null)
          '${byId['$r']} = ${jsonEncode(answerOf[byId['$r']]?['value_json'] ?? answerOf[byId['$r']]?['value'])}',
    ];
    return div(classes: 'stack', [
      p([
        Component.text(
          '${f['rule_id'] ?? 'rule'} · ${f['issue_type'] ?? ''} · finding $id',
        ),
      ]),
      p(classes: 'sr-muted', [
        Component.text('Source items: ${items.join(', ')}'),
      ]),
      p(classes: 'sr-muted', [
        Component.text(
          'Declared values: ${values.isEmpty ? '—' : values.join(' · ')}',
        ),
      ]),
      p([Component.text('${f['explanation'] ?? ''}')]),
      p(classes: 'sr-muted', [
        Component.text(
          'Not proven: ${f['not_proven'] ?? '—'} · Next: '
          '${f['next_action'] ?? '—'} · state ${f['review_state'] ?? '—'}',
        ),
      ]),
      p(classes: 'sr-muted', [
        Component.text(
          decided == null
              ? 'No decision recorded for this revision.'
              : 'Recorded decision: $decided',
        ),
      ]),
      div(classes: 'stack', [
        button(
          classes: 'sr-button',
          attributes: {'type': 'button'},
          onClick: busy || decided != null || id.isEmpty
              ? null
              : () => _decide(id, 'KEEP_ORIGINAL'),
          [Component.text('Keep original declaration')],
        ),
        button(
          classes: 'sr-button',
          attributes: {'type': 'button'},
          onClick: busy || decided != null || id.isEmpty
              ? null
              : () => _decide(id, 'REVIEW_LATER'),
          [Component.text('Review later')],
        ),
      ]),
      p(classes: 'sr-muted', [
        Component.text(
          '"Keep original" means the declaration stands as written. It is not '
          'approval, not proof the declaration is correct, and not resolution of '
          'the uncertainty.',
        ),
      ]),
    ]);
  }

  /// What still blocks confirmation, in the entrepreneur's terms.
  ///
  /// Mirrors the server's rule (`effective_required` on applicable items) but
  /// never decides confirmation itself — the backend still validates.
  List<Map<String, dynamic>> _unresolvedRequired() {
    final draft = _draft;
    if (draft == null) return const [];
    return [
      for (final item in draft.items)
        if (item['effective_required'] == true &&
            (draft.answers[item['item_key']]?['answer_state']) != 'ANSWERED')
          item,
    ];
  }

  // ignore: unused_element
  Component _confirmationSection() {
    final result = _confirmation;
    final unresolved = _unresolvedRequired();
    return div(classes: 'stack', [
      h2([Component.text('Confirmation and business context')]),
      if (unresolved.isEmpty)
        p(classes: 'small asw-muted', [
          Component.text('Every required question has an answer.'),
        ])
      else
        div(classes: 'm1-notice', [
          p([
            Component.text(
              '${unresolved.length} required question(s) still need an answer '
              'before this can be confirmed:',
            ),
          ]),
          for (final item in unresolved)
            p(classes: 'small asw-muted', [
              Component.text(
                '${item['item_key']} — ${item['title'] ?? item['question_text'] ?? ''}',
              ),
            ]),
        ]),
      button(
        classes: 'sr-button',
        attributes: {'type': 'button'},
        onClick: busy || _worksheet == null || _undecidedFindingIds.isNotEmpty
            ? null
            : _confirm,
        [Component.text('Record review + confirmation')],
      ),
      if (_worksheet != null && _undecidedFindingIds.isNotEmpty)
        div(classes: 'm1-notice', [
          Component.text(
            '${_undecidedFindingIds.length} current finding(s) still need a '
            'recorded KEEP_ORIGINAL decision. Confirmation stays disabled until '
            'the backend prerequisites are met.',
          ),
        ]),
      if (result != null)
        p(classes: 'sr-muted', [
          Component.text(
            'Confirmation ${result['id']} · revision '
            '${result['assessment_revision']} · snapshot digest '
            '${result['snapshot_digest']} · qj_handoff_authorized = '
            '${result['snapshot_json'] is Map ? (result['snapshot_json'] as Map)['qj_handoff_authorized'] : '—'}',
          ),
        ]),
      button(
        classes: 'sr-button',
        attributes: {'type': 'button'},
        onClick: busy || result == null ? null : _readContextStatus,
        [Component.text('Read business-context status')],
      ),
      if (_contextStatus != null)
        p(classes: 'sr-muted', [
          Component.text(
            'BCB status ${_contextStatus!['status']} · attempts '
            '${_contextStatus!['attempt_count']} · source current '
            '${_contextStatus!['source_is_current']} · last code '
            '${_contextStatus!['last_code'] ?? 'none'}',
          ),
        ]),
    ]);
  }

  @override
  Component build(BuildContext context) => section(classes: 'stack stack--md', [
    // No page heading, stepper or per-stage body here. This panel is only ever
    // mounted embedded inside a stage page that already carries the heading and
    // the stepper, so the standalone branch was unreachable: every production
    // and test mount site passes ``embedded: true``. The four bodies it used to
    // render (Stage 3 objectives, Stage 4, Stage 5 and the stepper) were removed
    // with it rather than left as dead code (D-M08).
    //
    // The session line is only for the states that have no questionnaire to
    // report into: once a guided declaration is on screen, its own alert and
    // autosave status carry the same information in context, and a "no action
    // taken yet" sentence above the first question is noise.
    if (_draft == null || _presentationGroups.isEmpty || _unbound) _statusLine(),
    if (_unbound) _unboundNotice(),
    // The chooser names what the server returned. Before the first read settles
    // it knows nothing, and its empty branch ("no saved assessment and no
    // authorized instrument") is a conclusion the page has not earned yet — so
    // the loading branch renders skeletons instead of that sentence and the
    // instrument buttons that go with it.
    if (!_unbound && _draft == null) _chooser(),
    if (_draft != null && _presentationGroups.isNotEmpty)
      component.presentationV3 ? _guidedDeclaration() : _groupedDeclaration(),
    if (_draft != null && _presentationGroups.isEmpty) ...[
      p(classes: 'small asw-muted', [
        Component.text(
          'M2 status: ${_m2StatusLabel()}'
          '${_savedRevision == null ? '' : ' · saved at revision $_savedRevision'}',
        ),
      ]),
      _saveBar(),
      _editor(),
      // One primary action for every instrument. The declaration review panel
      // and the "Business description and candidate BDJ" panel are no longer
      // mounted anywhere: the review is performed by this action server-side,
      // and BDJ belongs to Stage 3, which is the stage that reads its result.
      _stage2ActionSection(),
    ],
  ]);

  List<M2PresentationGroup> get _presentationGroups => m2PresentationGroups(
    _instrumentVersion,
    _items.map((item) => '${item['item_key']}'),
  );

  /// Reuse the existing schema-driven controls and persistence path. Only the
  /// presentation changes: ten expandable cards and one right status rail.
  Component _groupedDeclaration() {
    final draft = _draft!;
    final items = _items;
    final groups = _presentationGroups;
    final required = items
        .where((item) => item['effective_required'] == true)
        .toList();
    bool saved(Map<String, dynamic> item) =>
        !_isDirty(item) &&
        draft.answers[item['item_key']]?['answer_state'] == 'ANSWERED';
    final answered = required.where(saved).length;
    final percent = required.isEmpty
        ? 0
        : (answered * 100 / required.length).round();
    return div(classes: 'm2-declaration', [
      div(classes: 'm2-declaration__main stack stack--md', [
        div(classes: 'm2-declaration__intro', [
          h2([Component.text('Tell us about your business')]),
          if (_instrumentVersion == 'M2V2-20261122-1' &&
              component.marketplaceAssessmentId != null)
            div(classes: 'm1-notice', [
              p([
                Component.text(
                  'This is the historical 19-item M2V2 questionnaire. Restored V3 has a 12-question bank: five fixed questions, at most two adaptive follow-ups and conditional D1. Your existing answers and confirmations will remain in history.',
                ),
              ]),
              ActionButton(
                'Switch to Restored V3',
                onClick: busy || _dirtyCount() > 0 ? null : _switchToRestoredV3,
              ),
            ]),
          // The Restored V3 technical banner ("12 question definitions · 5
          // fixed + up to 2 adaptive + conditional D1 …") is deliberately not
          // rendered: it described the instrument's construction to the
          // entrepreneur, who is answering questions, not auditing the
          // questionnaire. The instrument version and saved revision remain on
          // the line below, which is provenance for the form rather than a
          // specification of it.
          p(classes: 'asw-muted', [
            Component.text(
              _isRestoredV3
                  ? 'Work through each group, then submit once every required '
                        'answer is saved. Choose an undecided answer where it is '
                        'offered; you do not need to invent details.'
                  : 'Work through each group, then review your declaration. '
                        'Choose an undecided answer where it is offered; you do '
                        'not need to invent details.',
            ),
          ]),
          p(classes: 'small asw-muted', [
            Component.text(
              'Saved business details.',
            ),
          ]),
          div(classes: 'actions-row', [
            ActionButton(
              'Expand all groups',
              variant: 'secondary',
              onClick: () => setState(() {
                _openM2Groups.addAll(groups.map((group) => group.id));
              }),
            ),
            ActionButton(
              'Collapse all groups',
              variant: 'secondary',
              onClick: () => setState(_openM2Groups.clear),
            ),
          ]),
        ]),
        for (final (groupIndex, group) in groups.indexed)
          section(
            classes: 'm2-declaration__group',
            attributes: {'id': 'm2-section-${group.id}'},
            [
              button(
                classes: 'm2-declaration__group-toggle',
                attributes: {
                  'type': 'button',
                  'aria-expanded': '${_openM2Groups.contains(group.id)}',
                  'aria-controls': 'm2-group-${group.id}',
                },
                onClick: () => setState(() {
                  if (!_openM2Groups.add(group.id))
                    _openM2Groups.remove(group.id);
                }),
                [
                  span(classes: 'm2-declaration__number', [
                    Component.text('${groupIndex + 1}'.padLeft(2, '0')),
                  ]),
                  span(classes: 'm2-declaration__group-title', [
                    Component.text(group.title),
                  ]),
                  span(classes: 'm2-declaration__group-state', [
                    Component.text(
                      '${items.where((item) => group.itemKeys.contains(item['item_key'])).where(saved).length}'
                      ' / ${group.itemKeys.length} saved',
                    ),
                  ]),
                  span(
                    attributes: const {'aria-hidden': 'true'},
                    [
                      Component.text(
                        _openM2Groups.contains(group.id) ? '−' : '+',
                      ),
                    ],
                  ),
                ],
              ),
              div(
                classes: 'm2-declaration__group-body',
                attributes: {
                  'id': 'm2-group-${group.id}',
                  if (!_openM2Groups.contains(group.id)) 'hidden': '',
                },
                [
                  for (final (index, item) in items.indexed)
                    if (group.itemKeys.contains(item['item_key']))
                      div(
                        classes: 'm2-declaration__item',
                        key: ValueKey(item['item_key']),
                        [
                          _itemEditor(
                            draft,
                            item,
                            index,
                            items.length,
                            showNavigation: false,
                          ),
                        ],
                      ),
                ],
              ),
            ],
          ),
        _stage2ActionSection(),
      ]),
      aside(
        classes: 'm2-declaration__rail',
        attributes: const {'aria-label': 'Declaration progress'},
        [
          h2([Component.text('Declaration progress')]),
          p(classes: 'm2-declaration__percent', [Component.text('$percent%')]),
          div(
            classes: 'm2-declaration__progress',
            attributes: {
              'role': 'progressbar',
              'aria-valuemin': '0',
              'aria-valuemax': '100',
              'aria-valuenow': '$percent',
              'aria-label': 'Saved required answers',
            },
            [
              div(
                styles: Styles(width: Unit.percent(percent.toDouble())),
                const [],
              ),
            ],
          ),
          p(classes: 'small asw-muted', [
            Component.text(
              '$answered of ${required.length} required answers saved',
            ),
          ]),
          p(
            classes:
                _stage2Action == _Stage2Action.continueToObjectives
                ? 'm2-declaration__complete'
                : 'small asw-muted',
            [
              Component.text(
                _stage2Action == _Stage2Action.continueToObjectives
                    ? '✓ Business declaration confirmed'
                    : 'Not confirmed for the current answers',
              ),
            ],
          ),
          nav(
            attributes: const {'aria-label': 'Business declaration groups'},
            [
              for (final group in groups)
                a(
                  href: '#m2-section-${group.id}',
                  classes: 'm2-declaration__jump',
                  events: events(
                    onClick: () {
                      setState(() => _openM2Groups.add(group.id));
                      // Wait until the expanded controls have rendered before
                      // scrolling. The router handles fragment links itself.
                      Timer.run(() {
                        if (mounted)
                          scrollDomIntoView('m2-section-${group.id}');
                      });
                    },
                  ),
                  [
                    span([Component.text(group.title)]),
                    span(classes: 'm2-declaration__complete', [
                      Component.text(
                        items
                                .where(
                                  (item) =>
                                      group.itemKeys.contains(item['item_key']),
                                )
                                .every(saved)
                            ? '✓'
                            : '○',
                      ),
                    ]),
                  ],
                ),
            ],
          ),
          _saveBar(),
          p(classes: 'small asw-muted', [
            Component.text(
              'You can save your answers and return later. Submit your answers when you are ready to continue.',
            ),
          ]),
        ],
      ),
    ]);
  }

  /// The deterministic draft concept, shown before the M2-21 confirm control.
  ///
  /// This is the pre-confirmation view of what the saved answers currently
  /// amount to. It is deliberately separate from the M2V2-12 review action:
  /// review is a server-side record written against a revision, whereas this
  /// card is a read-only projection of that same revision. Confirming from here
  /// is impossible — the card has no confirm control, and the endpoint it reads
  /// cannot create a confirmation or a business context.
  Component _conceptPreviewCard() {
    final draft = _draft;
    if (draft == null) return div(const []);
    final preview = _conceptPreview;
    final current =
        preview != null &&
        preview['assessment_id'] == draft.id &&
        preview['assessment_revision'] == draft.revision;
    final text = preview?['preview_text'];
    return div(classes: 'stack stack--sm', [
      h3([Component.text('Draft concept preview')]),
      p(classes: 'small asw-muted', [
        Component.text(
          'Business summary based on your saved answers. '
          'Reading it writes nothing.',
        ),
      ]),
      if (_conceptPreviewLoading && preview == null)
        p(classes: 'small asw-muted', [
          Component.text('Building the preview from the saved answers…'),
        ]),
      if (_conceptPreviewError != null)
        div(classes: 'm1-notice', [Component.text(_conceptPreviewError!)]),
      if (current && text is String && text.trim().isNotEmpty) ...[
        div(classes: 'm1-notice', [
          p([Component.text(text.trim())]),
        ]),
        p(classes: 'small asw-muted', [
          Component.text(
            'Revision ${preview['assessment_revision']} · '
            'contract ${preview['contract_version']} · '
            'instrument ${_previewInstrument(preview)} · '
            'confirmed revision ${preview['confirmed_revision'] ?? 'none'}',
          ),
        ]),
      ] else if (current)
        div(classes: 'm1-notice', [
          Component.text(
            'No description can be projected yet: the saved answers do not '
            'supply any of the fields the concept is built from. Answering more '
            'questions will fill it in.',
          ),
        ]),
      if (current) ..._previewGaps(preview),
      div(classes: 'actions-row', [
        ActionButton(
          'Refresh preview',
          variant: 'secondary',
          onClick: busy || _conceptPreviewLoading ? null : _loadConceptPreview,
        ),
        if (_conceptPreviewLoading)
          p(classes: 'small asw-muted', [Component.text('Refreshing…')]),
      ]),
      p(classes: 'small asw-muted', [
        Component.text(
          'This card creates no confirmation and no business context.'
          '${current ? ' Server-reported: creates_confirmation = '
                    '${preview['creates_confirmation']}, creates_business_context = '
                    '${preview['creates_business_context']}, model_invoked = '
                    '${preview['model_invoked']}.' : ''}',
        ),
      ]),
    ]);
  }

  /// Instrument identity, so the preview names the version it was projected
  /// from rather than implying every M2 assessment produces the same concept.
  String _previewInstrument(Map<String, dynamic> preview) {
    final instrument = preview['instrument'];
    if (instrument is! Map) return '—';
    final tag = instrument['version_tag'];
    final approval = instrument['approval_state'];
    if (tag is! String) return '—';
    return approval is String ? '$tag ($approval)' : tag;
  }

  /// Every gap the projection reports, each kind kept separate.
  ///
  /// "Not decided" is a decision the entrepreneur made, so it is never listed as
  /// missing information. "Not applicable" is the instrument's own ruling, not an
  /// omission. Merging the kinds would turn a deliberate answer into a defect.
  List<Component> _previewGaps(Map<String, dynamic> preview) {
    final undecided = _keyList(preview['undecided_inputs']);
    final skipped = _keyList(preview['skipped_inputs']);
    final absent = _keyList(preview['absent_inputs']);
    final notApplicable = _keyList(preview['not_applicable_inputs']);
    final unmapped = _keyList(preview['unmapped_item_keys']);
    if (undecided.isEmpty &&
        skipped.isEmpty &&
        absent.isEmpty &&
        notApplicable.isEmpty &&
        unmapped.isEmpty) {
      return [
        p(classes: 'small asw-muted', [
          Component.text(
            'No gaps reported: every projection input is accounted for.',
          ),
        ]),
      ];
    }
    return [
      if (undecided.isNotEmpty)
        _previewGapGroup(
          'Not decided yet — recorded as undecided, not as missing',
          undecided,
        ),
      if (skipped.isNotEmpty)
        _previewGapGroup('Deliberately not provided', skipped),
      if (absent.isNotEmpty) _previewGapGroup('Never answered', absent),
      if (notApplicable.isNotEmpty)
        _previewGapGroup('Not applicable to these answers', notApplicable),
      if (unmapped.isNotEmpty)
        _previewGapGroup(
          'Answered, but outside the concept projection',
          unmapped,
        ),
    ];
  }

  Component _previewGapGroup(String heading, List<String> keys) =>
      div(classes: 'stack stack--xs', [
        p(classes: 'small', [Component.text('$heading (${keys.length})')]),
        for (final key in keys)
          p(classes: 'small asw-muted', [Component.text(_itemLabel(key))]),
      ]);

  /// Review-then-confirm, using the existing M2-20 / M2-21 endpoints —
  /// **retained, no longer mounted**.
  ///
  /// Stage 2 now exposes one context-aware primary action instead of this
  /// panel plus a separate confirm button. The action performs the review and
  /// the confirmation server-side in that same order, so the endpoints and
  /// their validation are unchanged; only the two-step presentation is gone.
  /// The builder is kept because deleting it needs the owner's approval and
  /// because it is the readable record of the copy the single action replaces.
  // ignore: unused_element
  Component _reviewSection() {
    final draft = _draft;
    if (draft == null) return div(const []);
    final confirmed = _m2StatusLabel() == 'Confirmed';
    return section(classes: 'panel asw-inline', [
      h2([Component.text('Business declaration review')]),
      p([Component.text('Saved business details (revision ${draft.revision})')]),
      if (_confirmation != null)
        p([
          Component.text(
            'Confirmation ${_confirmation!['id']} · revision ${_confirmation!['assessment_revision']}',
          ),
        ]),
      // Persisted business context for the confirmation above, restored when the
      // page opens. Read-only: it reports what already exists and never starts a
      // build. Absent until a context has actually been persisted, so it cannot
      // imply a context that does not exist.
      if (_confirmation != null && _contextSummary() != null)
        p(classes: 'small asw-muted', [Component.text(_contextSummary()!)]),
      div(classes: 'panel__body stack stack--md', [
        if (confirmed)
          p(classes: 'small asw-muted', [
            Component.text(
              'This business declaration is confirmed. Editing an answer will '
              'make the confirmation stale until it is reviewed again.',
            ),
          ])
        else ...[
          p(classes: 'small asw-muted', [
            Component.text(
              'Check the answers below, then confirm. Saving a draft never '
              'confirms the declaration.',
            ),
          ]),
          // Shown before the M2V2-12 review action and before M2-21 confirm:
          // the entrepreneur reads the concept the questionnaire produced and
          // corrects the answers, rather than confirming to find out.
          _conceptPreviewCard(),
          if (_showReview)
            for (final item in draft.items)
              if (item['answer_kind'] != 'ACTION' &&
                  draft.answers.containsKey(item['item_key']))
                p(classes: 'small', [
                  Component.text(
                    '${item['item_key']} · '
                    '${draft.answers[item['item_key']]?['answer_state']} · '
                    '${draft.answers[item['item_key']]?['value_json'] ?? '—'}',
                  ),
                ]),
          ActionButton(
            'Review business declaration',
            variant: 'secondary',
            onClick: busy || _autoSaveInFlight ? null : _reviewDeclarations,
          ),
          if (_showReview) _aiConsentControl(),
          if (_showReview)
            ActionButton(
              'Confirm business declaration',
              icon: 'verified',
              onClick:
                  busy ||
                      _autoSaveInFlight ||
                      _dirtyCount() > 0 ||
                      _reviewedRevision != draft.revision
                  ? null
                  : _confirmDeclarationBeforeBdj,
            ),
        ],
      ]),
    ]);
  }

  /// The single Stage 2 action, whose label is the next thing it will do.
  ///
  /// No concept preview, no review summary, no AI-processing permission and no
  /// separate confirm button are mounted here. The one action performs the
  /// review and the confirmation server-side, then opens Stage 3 only after the
  /// persisted context has been verified. When the declaration is already
  /// confirmed and current it becomes a write-free "Continue" instead, so a
  /// second click can never write a second snapshot.
  ///
  /// The AI-processing permission is deliberately *not* offered beside this
  /// button. Clicking submit is a declaration about business answers, not
  /// authorisation to send them to an external model, and a checkbox here made
  /// the two look like one act. The permission is requested where the external
  /// call actually happens — the Stage 3/4 generation action, which has its own
  /// single-use consent grant route (`POST …/qg-consents`).
  Component _stage2ActionSection() {
    final draft = _draft;
    if (draft == null) return div(const []);
    final action = _stage2Action;
    // The disabled state is the duplicate-submission protection: while a submit
    // or an autosave is in flight the button cannot be pressed again. It also
    // refuses to invite a submission while a required answer the server says
    // applies is still missing or unsaved — the server would reject it, and the
    // owner would read that rejection as a failure of their declaration.
    final blocked = busy ||
        _autoSaveInFlight ||
        _dirtyCount() > 0 ||
        _outstandingRequiredAnswers > 0;
    return ActionButton(
      switch (action) {
        _Stage2Action.confirm => 'Submit & Continue to Stage 3',
        _Stage2Action.reconfirm => 'Reconfirm & Continue to Stage 3',
        _Stage2Action.continueToObjectives => 'Continue to Stage 3',
      },
      icon: action == _Stage2Action.continueToObjectives ? 'verified' : null,
      onClick: blocked
          ? null
          : action == _Stage2Action.continueToObjectives
          ? _continueToObjectives
          : _submitStage2,
    );
  }

  /// Required answers still missing among the questions the server says apply.
  ///
  /// An inapplicable or not-yet-applicable question is never counted: the
  /// instrument excluded it from this assessment, so requiring an answer would
  /// make the declaration impossible to complete.
  int get _outstandingRequiredAnswers {
    final draft = _draft;
    if (draft == null) return 0;
    var missing = 0;
    for (final item in _items) {
      if (item['effective_required'] != true) continue;
      if (!_guidedInSequence(item)) continue;
      final stored = draft.answers['${item['item_key']}'];
      final answered =
          !_isDirty(item) && stored?['answer_state'] == 'ANSWERED';
      if (!answered) missing++;
    }
    return missing;
  }

  /// The M2 record's own status, independent of the five marketplace stages.
  String _m2StatusLabel() {
    final draft = _draft;
    if (draft == null) return 'Not started';
    final assessment = (draft.data['assessment'] as Map?) ?? const {};
    final confirmed = assessment['confirmed_revision'];
    if ((confirmed != null && confirmed == draft.revision) ||
        _confirmation?['assessment_revision'] == draft.revision)
      return 'Confirmed';
    final missing = draft.items
        .where(
          (item) =>
              item['effective_required'] == true &&
              (draft.answers[item['item_key']]?['answer_state']) != 'ANSWERED',
        )
        .length;
    if (missing == 0) {
      // One action now serves both instruments, so the status says the same
      // thing for both: the next press confirms, it does not "submit".
      return 'Required answers complete — ready to confirm';
    }
    return 'Draft in progress — $missing required answer(s) outstanding';
  }

  /// The Assessment tab's persistent action area.
  ///
  /// Saving here writes every changed answer through the existing revision API.
  /// It is explicitly **not** confirmation: no review event, no snapshot, no
  /// downstream stage is started. Pausing stores the draft and offers the way
  /// back; it never confirms, never builds a BCB and never calls a model.
  Component _saveBar() => div(classes: 'guided-m2__savebar', [
    div(classes: 'guided-m2__savebar-state', [
      span(
        classes: 'guided-m2__savebar-dot'
            '${error != null
                ? ' is-error'
                : busy || _autoSaveInFlight
                    ? ' is-saving'
                    : _dirtyCount() > 0
                        ? ' is-pending'
                        : ' is-clean'}',
        const [],
      ),
      span([
        Component.text(
          error != null
              ? 'Save failed — action required'
              : busy || _autoSaveInFlight
                  ? 'Saving answers…'
                  : _dirtyCount() > 0
                      ? 'Changes waiting to save'
                      : 'Draft up to date',
        ),
      ]),
    ]),
    div(classes: 'guided-m2__savebar-actions', [
      ActionButton(
        'Pause for now',
        icon: 'save',
        variant: 'secondary',
        onClick: busy || _autoSaveInFlight ? null : _pauseForNow,
      ),
      if (_pauseReady)
        a(href: '/entrepreneur/assessments', classes: 'sr-button', [
          Component.text('Return to assessments'),
        ]),
    ]),
    p(classes: 'guided-m2__savebar-note', [
      Component.text(
        'You can save your answers and return later. Pausing does not confirm '
        'your business declaration or start the next stage.',
      ),
    ]),
  ]);

  int _dirtyCount() {
    final draft = _draft;
    if (draft == null) return 0;
    return draft.items.where(_isDirty).length;
  }

  /// Persist every changed answer, one revision at a time.
  ///
  /// Deliberately not a batch: the existing contract is one answer per request
  /// with an optimistic revision check, and inventing a multi-answer endpoint
  /// would be a new contract. Failures are reported individually and nothing is
  /// ever rolled back silently — the revision that succeeded stays saved.
  Future<void> _saveAllDirty() async {
    if (_draft == null || busy) return;
    // Item keys sort in dependency order (M2V1-04 before 05, 09 before 10 before
    // 11), so a parent is always written before the child that depends on it.
    final dirtyKeys = [
      for (final item in _draft!.items)
        if (_isDirty(item)) item['item_key'] as String,
    ]..sort();
    if (dirtyKeys.isEmpty) {
      setState(() {
        error = null;
        notice = 'No changes to save.';
      });
      component.onAnswerSaved?.call();
      return;
    }
    setState(() {
      busy = true;
      error = null;
      notice = '';
    });
    var saved = 0;
    final failed = <String>[];
    final failureMessages = <String>[];
    final skipped = <String>[];
    for (final key in dirtyKeys) {
      Map<String, dynamic>? fresh;
      for (final candidate in _draft!.items) {
        if (candidate['item_key'] == key) {
          fresh = candidate;
          break;
        }
      }
      if (fresh == null) continue;
      final state = _editorState[key] ?? 'ANSWERED';
      // An earlier save in this same round may have changed the parent and made
      // this item inapplicable. Submitting the stale value would be rejected.
      if (state == 'ANSWERED' && !_applicable(fresh)) {
        skipped.add(key);
        continue;
      }
      final value = _editorValue(fresh, state);
      try {
        final updated = await AppLocator.m2.save(
          _draft!,
          key,
          state,
          value,
          marketplaceAssessmentId: component.marketplaceAssessmentId,
        );
        if (!mounted) return;
        _draft = updated;
        _confirmation = null;
        _reviewedRevision = null;
        _showReview = false;
        _worksheet = null;
        _decisions = {};
        saved++;
      } catch (failure) {
        failed.add(key);
        if (failure is AppFailure) {
          final code = failure.backendCode;
          final guidance = code == 'REVISION_CONFLICT'
              ? 'Refresh your assessment.'
              : failure.userMessage;
          failureMessages.add('$guidance${code == null ? '' : ' ($code)'}');
        } else {
          failureMessages.add('The answer could not be verified.');
        }
      }
    }
    if (!mounted) return;
    setState(() {
      if (_draft != null) {
        // An edit made while a network save was in flight must not be lost
        // when the authoritative response re-seeds the editor.
        final changedAfterRequest = {
          for (final item in _draft!.items)
            if (_isDirty(item)) item['item_key'] as String,
        };
        _seedEditors(
          _draft!,
          preserve: {...failed, ...skipped, ...changedAfterRequest},
        );
      }
      busy = false;
      _savedRevision = _draft?.revision;
      if (failed.isEmpty && skipped.isEmpty) {
        notice = 'Assessment draft saved successfully.';
      } else if (failed.isEmpty) {
        notice =
            'Assessment draft saved. ${skipped.length} answer(s) no longer '
            'apply and were left unchanged.';
      } else {
        error =
            'Draft partially saved: $saved stored, ${failed.length} not '
            'stored (${failed.join(', ')}). Your edits for those questions are '
            'kept. ${failureMessages.toSet().join(' ')}';
      }
    });
    if (_dirtyCount() == 0) component.onAnswerSaved?.call();
    // Only re-read when something was actually stored: a fully failed round
    // leaves the revision untouched, and refetching would replace a readable
    // preview with a spinner for no new information.
    if (saved > 0 && !_isRestoredV3) unawaited(_loadConceptPreview());
  }

  /// Abandon unsaved editor state. Stored answers are untouched.
  // ignore: unused_element
  void _discardEdits() {
    final draft = _draft;
    if (draft == null) return;
    setState(() {
      _seedEditors(draft);
      _discardArmed = false;
      error = null;
      notice = 'Unsaved edits discarded. Stored answers are unchanged.';
    });
  }

  /// DEF-11 unbound state.
  ///
  /// Deliberately contains **no** questionnaire and **no** save control. The
  /// directive requires that an assessment without a verified M2 link shows a
  /// clear message rather than an editable instrument — showing one would let
  /// an entrepreneur answer into a record that does not belong to this
  /// assessment.
  Component _unboundNotice() => div(classes: 'bdj-empty', [
    p(classes: 'bdj-empty__title', [
      Component.text(
        'This assessment is not linked to an M2 research assessment',
      ),
    ]),
    p(classes: 'bdj-empty__body', [
      Component.text(
        'No verified link exists between this location assessment and an M2 '
        'business-declaration record, so no questionnaire is shown and no '
        'answer can be saved here. The panel will not borrow another '
        'assessment\'s answers.',
      ),
    ]),
    p(classes: 'bdj-empty__body', [
      Component.text(
        'Existing M2 assessments are untouched. This page will show the '
        'questionnaire once a verified link exists; until then no answer can '
        'be written from here.',
      ),
    ]),
  ]);
}

/// Reconcile a Restored V3 `V3_DETAILS` answer after the service formats change.
///
/// Of all the offer fields only `fulfil` can become incompatible: the frozen
/// engine requires it to be one of the declared `services`. Features are
/// independent context, and product / portion / price / charges remain valid
/// while a compatible service format still exists. Clearing the whole offer on
/// every service tick silently destroyed answers the owner had just entered
/// and left O03 permanently held.
///
/// When `fulfil` really is invalidated the offer can no longer satisfy
/// `exactReady()`, so `exact` returns to NO and must be re-declared; we never
/// guess a replacement service format. The input map is never mutated.
Map<String, dynamic> reconcileV3OfferAfterServiceChange(
  Map<String, dynamic> values,
) {
  final chosen = values['services'];
  final fulfil = values['fulfil'];
  final stillValid = fulfil is String &&
      fulfil.isNotEmpty &&
      chosen is List &&
      chosen.map((e) => '$e').contains(fulfil);
  if (fulfil is String && !stillValid) {
    final next = Map<String, dynamic>.from(values)..remove('fulfil');
    next['exact'] = 'NO';
    return next;
  }
  return values;
}

/// What the single Stage 2 primary action will do when pressed.
///
/// The label is derived from this, never stored: the state is a function of the
/// saved revision, the persisted confirmation and whether any answer is dirty,
/// so the button cannot drift out of step with the declaration it describes.
enum _Stage2Action {  /// No confirmation exists for this assessment at all.
  confirm,

  /// A confirmation exists but does not cover the saved answers — it was made
  /// at an earlier revision, or an answer was edited after it was made.
  reconfirm,

  /// The saved answers are confirmed and nothing is unsaved. Pressing this
  /// only re-verifies the persisted context and opens Stage 3; it writes
  /// nothing, so it is safe to press twice.
  continueToObjectives,
}

/// One collapsible section of the supporting business details.
///
/// The section names a subset of one composite item's declared fields. It never
/// declares a field itself: `fields` only selects which of the server's fields
/// are shown together, so the schema stays the single source of truth.
class _GuidedSupport {
  final String title;
  final String hint;
  final Map<String, dynamic> item;
  final List<String> fields;

  const _GuidedSupport(this.title, this.hint, this.item, this.fields);
}
