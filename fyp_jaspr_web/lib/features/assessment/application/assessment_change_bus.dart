import 'dart:async';

import 'package:jaspr/jaspr.dart';

/// The resources a persisted write can actually invalidate.
///
/// A change signal used to mean "re-read everything this page derives", so
/// ticking one question re-read the assessment record, the readiness payload
/// and the panel's own list — three requests for a write that moved one tick.
/// [scopesFor] maps the write's own reason to the resources that can have
/// changed, which is what lets a listener refresh narrowly without inventing a
/// second event channel.
///
/// It is deliberately a *conservative* map: an unrecognised or empty reason
/// resolves to [ChangeScope.all], because a wrong narrow scope would leave
/// verified content stale, which is worse than one extra read.
enum ChangeScope {
  /// The assessment record: stage counters, requirements, progress percent.
  record,

  /// `/workflow-readiness`: which checkpoints are enterable.
  readiness,

  /// The question list, its decisions and the selected count.
  questions,

  /// The confirmed question pool and Stage 5 preparation readiness.
  pool,

  /// Adaptive routing / EGD-CS policy in force.
  routing,

  /// Publication readiness, release identity and fielding authorization.
  release,

  /// Collection state: respondent target and progress.
  collection,

  /// A measurement chart and its evidence panel.
  measurement,

  /// One question's explanation.
  explanation;

  /// Every scope. Used for an unknown reason, and by listeners that genuinely
  /// derive from all of them.
  static const Set<ChangeScope> all = {
    record,
    readiness,
    questions,
    pool,
    routing,
    release,
    collection,
    measurement,
    explanation,
  };
}

/// What [reason] can have invalidated.
///
/// The mapping follows the write, not the page: a question tick cannot complete
/// a stage, so it does not scope `record`; confirming the pool can, so it does.
Set<ChangeScope> scopesFor(String reason) {
  if (reason.isEmpty) return ChangeScope.all;
  if (reason.startsWith('stage4-question-')) {
    // A tick, a decision or a rejection moves the question and the pool count.
    return const {
      ChangeScope.questions,
      ChangeScope.pool,
      ChangeScope.readiness,
    };
  }
  if (reason == 'qg-generation-finished') {
    // A finished run persists question rows *and* can move the assessment
    // record: the stage counters and the stepper ticks are derived from the
    // record, not from the candidate list. Announcing only the narrow `qg-`
    // scope left Stage 2/3 painted with the class they had before the run, so
    // the step stayed a number until the reader reloaded the page.
    //
    // This is deliberately its own reason rather than widening the `qg-` prefix
    // below: a per-question tick during a run cannot complete a stage, and
    // re-reading the record for every one of them would trade a stale tick for
    // a duplicate request per question.
    return const {
      ChangeScope.record,
      ChangeScope.questions,
      ChangeScope.pool,
      ChangeScope.readiness,
    };
  }
  if (reason.startsWith('qg-') || reason == 'candidate-revised') {
    return const {
      ChangeScope.questions,
      ChangeScope.pool,
      ChangeScope.readiness,
    };
  }
  if (reason == 'stage4-pool-confirmed') {
    // The confirmed pool is what completes Stage 4, so the record can move.
    return const {
      ChangeScope.pool,
      ChangeScope.questions,
      ChangeScope.readiness,
      ChangeScope.record,
    };
  }
  if (reason.startsWith('m2-') || reason.startsWith('objective-')) {
    return const {ChangeScope.record, ChangeScope.readiness};
  }
  if (reason.startsWith('stage5-') ||
      reason.startsWith('publication-') ||
      reason.startsWith('target-') ||
      reason.startsWith('routing-')) {
    return const {
      ChangeScope.release,
      ChangeScope.collection,
      ChangeScope.routing,
      ChangeScope.readiness,
      ChangeScope.record,
    };
  }
  if (reason.startsWith('measurement-')) {
    return const {ChangeScope.measurement, ChangeScope.readiness};
  }
  if (reason.startsWith('explanation-')) {
    return const {ChangeScope.explanation};
  }
  return ChangeScope.all;
}

/// A per-assessment change signal.
///
/// Every successful write against an assessment bumps one monotonic counter for
/// that assessment. Widgets that render derived state subscribe and re-read when
/// the counter moves, instead of every write site having to remember to call
/// every other widget's refresh callback.
///
/// ## Why a counter and not the M2 confirmation revision
///
/// The server's confirmation revision only moves when the declaration is
/// re-confirmed. Several objective approvals, question decisions, generations
/// and publications can all land inside one confirmed revision, so comparing
/// revisions would miss every one of them. This counter is client-side and moves
/// on every successful write, whatever the server's revision does.
///
/// ## Why notifications are scheduled, not synchronous
///
/// A write handler bumps the counter and then adopts the returned value (see
/// [AssessmentChangeSync.publishChange]). If listeners ran inside [notify], the
/// writer's own listener would observe a revision it had not adopted yet and
/// start a second read of data it is already re-reading. Deferring to a
/// microtask lets the writer adopt first, and lets a burst of writes in one turn
/// collapse into a single notification — which is what keeps a five-question
/// save from becoming five reads.
///
/// ## What this is not
///
/// It carries no data and is not a cache. It is a "something moved" signal; the
/// authoritative payload is always re-read from the server. It also does not
/// cross browser tabs or users — that needs a server-side revision token and is
/// deliberately out of scope here.
class AssessmentChangeBus {
  AssessmentChangeBus();

  /// The process-wide bus. One instance is enough because the key is the
  /// assessment id, so two assessments never observe each other.
  static final AssessmentChangeBus instance = AssessmentChangeBus();

  final Map<String, _Channel> _channels = <String, _Channel>{};
  final List<void Function()> _allListeners = [];
  void attachAll(void Function() listener) {
    if (!_allListeners.contains(listener)) _allListeners.add(listener);
  }

  void detachAll(void Function() listener) => _allListeners.remove(listener);

  /// The revision currently recorded for [assessmentId]. Zero when nothing has
  /// been published (including for an empty id, which is not an assessment).
  int revisionOf(String assessmentId) =>
      assessmentId.isEmpty ? 0 : (_channels[assessmentId]?.revision ?? 0);

  /// The last reason published for [assessmentId]. Diagnostics only: no
  /// behaviour depends on it, so a mislabelled write cannot corrupt state.
  String reasonOf(String assessmentId) =>
      assessmentId.isEmpty ? '' : (_channels[assessmentId]?.reason ?? '');

  /// Records that the persisted state of [assessmentId] changed.
  ///
  /// Returns the new revision. A writer that is about to re-read the same data
  /// itself should adopt it with [AssessmentChangeSync.adoptChange] (or call
  /// [AssessmentChangeSync.publishChange], which does both) so its own write
  /// does not schedule a second read.
  int notify(String assessmentId, {String reason = ''}) {
    if (assessmentId.isEmpty) return 0;
    final channel = _channels.putIfAbsent(assessmentId, _Channel.new);
    channel.revision += 1;
    channel.reason = reason;
    if (!channel.scheduled) {
      channel.scheduled = true;
      scheduleMicrotask(() => _flush(channel));
    }
    return channel.revision;
  }

  void _flush(_Channel channel) {
    channel.scheduled = false;
    for (final listener in List<void Function()>.of(_allListeners)) {
      if (_allListeners.contains(listener)) listener();
    }
    // A copy, because a listener may detach itself (or another) while running.
    // Membership is re-checked before each call: a widget that disposed during
    // this flush must not be invoked at all, rather than relying on its own
    // `mounted` guard to make a dead call harmless.
    for (final listener in List<void Function()>.of(channel.listeners)) {
      if (!channel.listeners.contains(listener)) continue;
      listener();
    }
  }

  /// Subscribes [listener] and returns the revision current at subscription, so
  /// a widget starts "up to date" instead of treating its own attach as a
  /// change. Subscribing twice with the same listener is a no-op.
  int attach(String assessmentId, void Function() listener) {
    if (assessmentId.isEmpty) return 0;
    final channel = _channels.putIfAbsent(assessmentId, _Channel.new);
    if (!channel.listeners.contains(listener)) {
      channel.listeners.add(listener);
    }
    return channel.revision;
  }

  void detach(String assessmentId, void Function() listener) {
    if (assessmentId.isEmpty) return;
    _channels[assessmentId]?.listeners.remove(listener);
  }

  /// How many listeners are attached to [assessmentId]. Tests use this to prove
  /// a disposed widget left nothing behind.
  int listenerCount(String assessmentId) => assessmentId.isEmpty
      ? 0
      : (_channels[assessmentId]?.listeners.length ?? 0);
}

class _Channel {
  int revision = 0;
  String reason = '';
  bool scheduled = false;
  final List<void Function()> listeners = <void Function()>[];
}

/// Adds "re-read when this assessment changes" to a Jaspr [State].
///
/// The host provides [onAssessmentChanged] and calls [attachChangeSyncTo] with
/// the marketplace assessment id. The mixin guarantees:
///
///  * **One read at a time.** A burst of changes produces at most one trailing
///    read, so a five-question save does not become five concurrent reads that
///    can land out of order and overwrite each other.
///  * **No double read after your own write.** [publishChange] bumps the bus
///    *and* adopts the new revision, so the write handler's own re-read is the
///    only read it causes.
///  * **No read after dispose.** Every entry point checks [mounted], and
///    [detachChangeSync] removes the listener.
///  * **No loop.** A read never publishes, so a refresh cannot re-trigger
///    itself.
mixin AssessmentChangeSync<T extends StatefulComponent> on State<T> {
  /// Re-read the authoritative state. Must not write to the server.
  Future<void> onAssessmentChanged();

  /// Reason-scoped variant of [onAssessmentChanged].
  ///
  /// A listener that derives from more than one resource overrides this to
  /// refresh only what [scopesFor] says the write could have moved. The default
  /// keeps the reason-agnostic behaviour, so existing listeners are unaffected
  /// and cannot start under-reading.
  Future<void> onAssessmentChangedFor(String reason) => onAssessmentChanged();

  String _attachedKey = '';

  /// The assessment this State last *finished reading*, including one it has
  /// since detached from.
  ///
  /// Kept apart from [_attachedKey] so a re-attachment can tell "I have never
  /// read this assessment" (adopt the current revision and do nothing) from
  /// "I read it at revision N and the bus has moved since" (that change was
  /// missed and must be recovered).
  String _lastSyncKey = '';
  int _seenRevision = 0;
  bool _refreshInFlight = false;
  bool _refreshQueued = false;

  /// The assessment this State is currently subscribed to, or empty.
  String get changeSyncKey => _attachedKey;

  /// Subscribes to [assessmentId], replacing any previous subscription.
  ///
  /// Safe to call on every build: a repeat call with the same id does nothing.
  ///
  /// ## Recovering a change that happened while detached
  ///
  /// `attach` returns the revision current at subscription, which is the right
  /// seed for a *first* attachment: the caller has just read the server, so
  /// adopting it prevents a pointless second read. It is the wrong seed for a
  /// re-attachment, because a revision that moved while nothing was listening
  /// would be adopted as already seen and never re-read — the reader keeps a
  /// stale record (and a stale stage tick) until the page is reloaded.
  ///
  /// So a re-attachment to the assessment this State had already read at an
  /// older revision schedules exactly one coalesced refresh. It runs through
  /// [_runChangeRefresh], which already collapses concurrent triggers, so a
  /// burst of missed changes still costs one read.
  void attachChangeSyncTo(String assessmentId) {
    if (assessmentId.isEmpty) return;
    if (_attachedKey == assessmentId) return;
    final previousKey = _lastSyncKey;
    final previousSeen = _seenRevision;
    detachChangeSync();
    _attachedKey = assessmentId;
    _seenRevision = AssessmentChangeBus.instance.attach(
      assessmentId,
      _handleChange,
    );
    _lastSyncKey = assessmentId;
    if (previousKey == assessmentId && _seenRevision > previousSeen) {
      unawaited(_runChangeRefresh());
    }
  }

  void detachChangeSync() {
    if (_attachedKey.isEmpty) return;
    AssessmentChangeBus.instance.detach(_attachedKey, _handleChange);
    _attachedKey = '';
  }

  /// Marks [revision] as already seen. Used by a writer that has re-read (or is
  /// about to re-read) the state it changed.
  void adoptChange(int revision) {
    if (revision > _seenRevision) _seenRevision = revision;
  }

  /// Announces that this State just persisted a change to the assessment, and
  /// adopts the resulting revision so the State does not read twice.
  ///
  /// [reason] is diagnostic only — see [AssessmentChangeBus.reasonOf].
  int publishChange({String reason = ''}) {
    if (_attachedKey.isEmpty) return 0;
    final revision = AssessmentChangeBus.instance.notify(
      _attachedKey,
      reason: reason,
    );
    adoptChange(revision);
    return revision;
  }

  void _handleChange() {
    if (!mounted) return;
    final revision = AssessmentChangeBus.instance.revisionOf(_attachedKey);
    if (revision == _seenRevision) return;
    // Adopt before awaiting: a second change during the read must schedule a
    // trailing read, not be swallowed by this one.
    _seenRevision = revision;
    unawaited(_runChangeRefresh());
  }

  Future<void> _runChangeRefresh() async {
    if (_refreshInFlight) {
      _refreshQueued = true;
      return;
    }
    _refreshInFlight = true;
    try {
      do {
        _refreshQueued = false;
        if (!mounted) return;
        await onAssessmentChangedFor(
          AssessmentChangeBus.instance.reasonOf(_attachedKey),
        );
      } while (_refreshQueued && mounted);
    } finally {
      _refreshInFlight = false;
    }
  }
}
