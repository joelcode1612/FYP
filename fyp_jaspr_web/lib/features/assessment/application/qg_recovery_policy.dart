/// Recovery-surface policy for the Stage 4 question-generation panel.
///
/// CP-B08B/CP-B08C: the panel must expose exactly one recovery popup and
/// exactly one retry operation. Those decisions used to be ad-hoc fields and
/// branches inside the widget, which made them impossible to exercise without a
/// browser and let a second surface drift in unnoticed (the legacy
/// `_generationPanel` card). They now live here as pure functions and one small
/// state object, so every recovery scenario is directly testable.
library;

import '../data/qg_generation_api.dart';

/// How many outstanding measurement slots the server will allow a retry to ask
/// for.
///
/// A slot is objective + purpose + ordinal. The cumulative generation scope is
/// the authority; the campaign-verdict calculation is only a fallback for older
/// servers that do not publish a scope. A slot the server marks unrecoverable
/// must never be counted, because asking for it spends budget on work the
/// backend will refuse or duplicate.
int qgRecoveryEligibleQuantity({
  QgGenerationScope? scope,
  QgRecoveryReport? report,
}) {
  if (scope != null) return scope.eligible;
  if (report == null) return 0;
  final ids = <String>[];
  for (final round in report.rounds.reversed) {
    for (final verdict in round.verdicts) {
      final id = verdict.objectiveId.trim();
      if (verdict.recoverable && id.isNotEmpty && !ids.contains(id)) {
        ids.add(id);
      }
    }
  }
  if (ids.isEmpty) return 0;
  // A verdict list longer than the reported shortfall would over-ask.
  return report.remaining < ids.length ? report.remaining : ids.length;
}

/// The identity of one finished campaign outcome.
///
/// The popup is offered once per identity. Everything that changes what the
/// owner is being asked to authorise belongs in the identity: the campaign, the
/// counts, the outcome, the recovery rounds and the failure mix. A different
/// campaign is a different decision and must be shown on its own merits; the
/// same campaign re-read after a rebuild must not reopen an answered notice.
///
/// An unconfirmed dispatch is its own decision, identified by the exact set of
/// ids the server named, because the owner is being asked about authority that
/// may already have been spent rather than about work that did not happen.
String qgRecoveryOutcomeIdentity({
  List<String> blockingUnknownDispatchIds = const [],
  String campaignId = '',
  QgRecoveryReport? report,
}) {
  if (blockingUnknownDispatchIds.isNotEmpty) {
    return 'unconfirmed|${blockingUnknownDispatchIds.join(',')}';
  }
  if (report == null) return '';
  final categories = report.failureCategories.entries
      .map((entry) => '${entry.key}=${entry.value}')
      .join(',');
  return [
    campaignId,
    '${report.requested}',
    '${report.persisted}',
    '${report.remaining}',
    report.outcome,
    '${report.recoveryRoundsUsed}',
    '${report.maximumRecoveryRounds}',
    categories,
  ].join('|');
}

/// Whether this state warrants a recovery popup at all.
///
/// A hold on an unconfirmed dispatch is not a shortfall — nothing can be retried
/// until the owner answers it — so it opens on its own rather than waiting to be
/// found. A shortfall opens only when the server says at least one remaining
/// slot is eligible and no other operation owns the surface.
bool shouldAutoOpenQgRecovery({
  required bool hasBlockingUnknownDispatches,
  required bool canStartRecovery,
  QgRecoveryReport? report,
  int eligible = 0,
}) {
  if (hasBlockingUnknownDispatches) return true;
  if (report == null || report.remaining <= 0) return false;
  if (eligible <= 0) return false;
  return canStartRecovery;
}

/// The retry control's label, or `null` when no retry can honestly be offered.
///
/// "Retry 0" is not an action. When nothing is eligible the surface must explain
/// why instead of rendering a button that cannot dispatch.
///
/// [scopeBacked] distinguishes a quantity the server's cumulative scope named
/// from one inferred from per-objective verdicts; the former is exact, so the
/// label says so.
String? qgRetryActionLabel(int eligible, {bool scopeBacked = true}) =>
    eligible > 0
    ? 'Retry $eligible ${scopeBacked ? 'eligible ' : ''}missing '
          'question${eligible == 1 ? '' : 's'}'
    : null;

/// The sentence that tells the owner what a retry would and would not touch.
///
/// Saved questions are never at risk from a targeted retry, and the sentence
/// must not promise a retry that cannot happen.
String qgRecoverySavedSentence({
  required int eligible,
  required int generated,
}) {
  if (eligible <= 0) {
    return generated == 0
        ? 'No generated questions are saved, and no remaining question is '
              'currently eligible for retry.'
        : 'Your $generated saved question${generated == 1 ? '' : 's'} will be '
              'preserved. No remaining question is currently eligible for '
              'retry.';
  }
  if (generated == 0) {
    return 'No generated questions are saved. Retrying will only target the '
        'remaining eligible questions.';
  }
  return 'Your $generated saved question${generated == 1 ? '' : 's'} will be '
      'preserved. Retrying will only target the remaining eligible '
      'question${eligible == 1 ? '' : 's'}.';
}

/// The single authority over whether the recovery popup is open.
///
/// Two independent facts decide it: whether this state deserves a popup at all,
/// and whether this exact outcome was already answered. Keeping both in one
/// object is what makes "one popup, shown once per outcome" a property that can
/// be asserted instead of hoped for. A widget holds one of these; nothing else
/// may track the same state.
final class QgRecoveryPopupGate {
  String? _handledIdentity;
  bool _open = false;

  bool get isOpen => _open;
  String? get handledIdentity => _handledIdentity;

  /// Offers the popup for [identity] if it is warranted and not yet answered.
  ///
  /// Returns true only when this call is the one that opened it, so the caller
  /// can schedule exactly one state update. A second render of the same outcome
  /// returns false and changes nothing.
  bool offer({
    required String identity,
    required bool hasBlockingUnknownDispatches,
    required bool canStartRecovery,
    QgRecoveryReport? report,
    required int eligible,
  }) {
    if (_open) return false;
    if (!shouldAutoOpenQgRecovery(
      hasBlockingUnknownDispatches: hasBlockingUnknownDispatches,
      canStartRecovery: canStartRecovery,
      report: report,
      eligible: eligible,
    )) {
      return false;
    }
    if (identity.isEmpty || identity == _handledIdentity) return false;
    _handledIdentity = identity;
    _open = true;
    return true;
  }

  /// Opens the popup on the owner's explicit request.
  ///
  /// Deliberately does not touch [_handledIdentity]: asking to see the dialog
  /// again is not a new outcome, and re-opening it must not make the scheduler
  /// believe a fresh one arrived.
  bool openByRequest() {
    if (_open) return false;
    _open = true;
    return true;
  }

  /// Closes the dialog. The identity stays handled, so closing preserves the
  /// acknowledgement and a rebuild cannot reopen what the owner just dismissed.
  void close() => _open = false;

  /// A different assessment is a different campaign history.
  void reset() {
    _handledIdentity = null;
    _open = false;
  }
}
