import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';
import '../../../core/di/service_locator.dart';
import '../../../core/routing/app_routes.dart';
import '../../../core/config/cq_development_access.dart';
import 'package:fyp/features/assessment/presentation/viewmodels/cq_view_model.dart';
import 'package:fyp/features/assessment/presentation/cq_error_message.dart';
import 'package:fyp/features/assessment/presentation/widgets/cq_ui_primitives.dart';
import 'questionnaire_screen.dart';
import 'synthetic_inspection_page.dart';

/// UI-only refresh of the existing authenticated invitation workflow.
/// Never constructs invitations or authorizes customer fielding on the client.
class CqInvitationsPage extends ConsumerStatefulWidget {
  const CqInvitationsPage({super.key});

  @override
  ConsumerState<CqInvitationsPage> createState() => _CqInvitationsPageState();
}

class _CqInvitationsPageState extends ConsumerState<CqInvitationsPage>
    with WidgetsBindingObserver {
  /// Fixed fallbacks. They never incorporate server, transport or decoder text.
  static const _genericLoadError =
      'We could not load your questionnaires. Pull down to try again.';
  static const _genericOpenError =
      'That questionnaire could not be opened. Pull down to try again.';

  /// CP08: how often a visible list re-reads the server. Short enough that a
  /// questionnaire published while the screen is open appears without the
  /// respondent acting, long enough not to poll aggressively. No WebSocket.
  static const _autoRefreshInterval = Duration(seconds: 30);

  bool busy = true;
  bool _refreshing = false;
  Timer? _autoRefresh;

  /// Set when the backend refused this account's session.
  ///
  /// A 30-second timer that keeps firing after a sign-out is not a refresh, it
  /// is an unauthenticated request loop: every tick produced another 401 that
  /// the page could only report as a message the respondent had already read.
  /// Polling is therefore suspended on an authentication refusal and re-armed
  /// by the first load that authenticates again.
  bool _sessionLost = false;
  String? message;
  List<CqInvitation> invitations = [];
  List<Map<String, dynamic>> developerRuns = [];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    Future.microtask(_load);
    _armAutoRefresh();
  }

  /// CP08: automatically pick up newly distributed questionnaires while the
  /// list is on screen, so publication does not require a manual pull.
  void _armAutoRefresh() {
    _autoRefresh?.cancel();
    _autoRefresh = Timer.periodic(_autoRefreshInterval, (_) {
      if (mounted && !_refreshing && !_sessionLost) _load(silent: true);
    });
  }

  @override
  void dispose() {
    _autoRefresh?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Returning to the app re-reads immediately instead of waiting for the
    // next tick, which is when a respondent is most likely to look. It must not
    // resurrect a loop the sign-out already stopped.
    if (state == AppLifecycleState.resumed && mounted && !_sessionLost) {
      _load(silent: true);
    }
  }

  /// Re-read invitations. [silent] is used by pull-to-refresh: the gesture
  /// already shows progress, so blanking the list first would make the page
  /// flash empty and jump under the user's finger.
  Future<void> _load({bool silent = false}) async {
    if (!mounted || _refreshing) return;
    _refreshing = true;
    setState(() {
      if (!silent) {
        busy = true;
        invitations = [];
        // Only a full load clears the notice. A pull-to-refresh keeps the last
        // known state on screen until the new result replaces it, so the banner
        // does not blink out and back.
        message = null;
      }
    });
    try {
      final result = await ref.read(cqRepositoryProvider).invitations();
      if (!mounted) return;
      setState(() {
        invitations = result.invitations;
        // Plain language on purpose. `reason` names which authorisation step
        // refused this account, so the respondent is not told "not approved"
        // when the real cause is that distribution never reached them.
        const reasons = {
          'CQ_FIELDING_AUTHORIZATION_REQUIRED':
              'This questionnaire has not been distributed yet. The owner can retry distribution from the questionnaire screen.',
          'CQ_CONSENT_NOTICE_NOT_APPROVED':
              'Customer participation is held until the privacy notice and retention policy are authorized.',
          'CQ_PRODUCTION_CONSENT_VERSION_STALE':
              'The authorized privacy notice does not match this release. The owner must resolve the policy binding.',
          'NO_INVITATION_FOR_ACCOUNT':
              'No questionnaire invitation is assigned to this signed-in account. Publication alone does not invite respondents.',
        };
        message =
            reasons[result.reason] ??
            (result.state == 'held'
                ? 'Questionnaires are not open for this account yet. They will '
                      'appear here once they have been distributed.'
                : result.state == 'empty'
                ? 'You have no questionnaires to answer right now.'
                : null);
      });
      if (_sessionLost) {
        // The session is usable again (a fresh sign-in, or a token the transport
        // managed to refresh). Resume the loop the refusal stopped, so a
        // respondent who signs back in does not have to leave the page open and
        // wait for nothing.
        _sessionLost = false;
        _armAutoRefresh();
      }
    } on UnauthorizedFailure catch (e) {
      // No authenticated session: stop asking. The message stays on screen and
      // a manual pull-to-refresh still works, so recovery does not depend on a
      // timer that would only repeat the same refusal.
      _sessionLost = true;
      _autoRefresh?.cancel();
      if (mounted) {
        setState(() => message = e.userMessage);
      }
    } on AppFailure catch (e) {
      // Never render e.message: it is whatever the API or transport produced.
      logCqFailure('invitations load', e);
      if (mounted) {
        setState(
          () => message = cqErrorMessage(e, fallback: _genericLoadError),
        );
      }
    } catch (e) {
      logCqFailure('invitations load', e);
      if (mounted) {
        setState(() => message = _genericLoadError);
      }
    } finally {
      _refreshing = false;
      if (mounted) setState(() => busy = false);
    }
    // Separate optional capability, and a developer-only endpoint. An ordinary
    // account must not call it at all. The previous code fetched it
    // unconditionally and only hid the *result* behind `CqDevelopmentAccess`,
    // so every ordinary session issued one request per load and per 30-second
    // refresh: 401 with no lab bearer, 404 SYNTHETIC_PREVIEW_DISABLED when
    // authenticated. The gate belongs on the request, not on the rendering.
    if (CqDevelopmentAccess.enabled) {
      try {
        final runs = await ApiSyntheticInspectionRepository(
          ServiceLocator.apiClient,
        ).runs();
        if (mounted) setState(() => developerRuns = runs);
      } catch (_) {
        if (mounted) setState(() => developerRuns = []);
      }
    } else if (developerRuns.isNotEmpty && mounted) {
      setState(() => developerRuns = []);
    }
  }

  Future<void> _open(CqInvitation invitation) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final repository = ref.read(cqRepositoryProvider);
      if (invitation.sessionId == null) {
        final session = await repository.start(invitation, 'EN');
        if (mounted) {
          await Navigator.of(context).pushNamed(
            AppRoutes.assessmentQuestionnaire,
            arguments: session.id,
          );
        }
      } else if (invitation.sessionSummary.state ==
          CqInvitationState.paused) {
        // Reuse the exact persisted id. The page verifies PAUSED before it
        // calls the existing resume operation; no second session is created.
        if (mounted) {
          await Navigator.of(context).pushNamed(
            AppRoutes.assessmentQuestionnaire,
            arguments: CqSessionRouteArgs(
              invitation.sessionId!,
              resumeOnLoad: true,
            ),
          );
        }
      } else {
        final session = await repository.read(invitation.sessionId!);
        if (mounted) {
          await Navigator.of(context).pushNamed(
            AppRoutes.assessmentQuestionnaire,
            arguments: session.id,
          );
        }
      }
      // Returning from pause, completion or viewing re-reads the authoritative
      // invitation list so the card status is never a stale local guess.
      if (mounted) await _load(silent: true);
    } on AppFailure catch (e) {
      logCqFailure('invitation open', e);
      if (mounted) {
        setState(
          () => message = cqErrorMessage(e, fallback: _genericOpenError),
        );
      }
    } catch (e) {
      logCqFailure('invitation open', e);
      if (mounted) {
        setState(() => message = _genericOpenError);
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  ({String detail, String action, IconData icon, bool enabled})
  _cardPresentation(CqInvitation invitation) {
    final summary = invitation.sessionSummary;
    return switch (summary.state) {
      CqInvitationState.notStarted => (
        detail: 'Ready to start.',
        action: 'Start questionnaire',
        icon: Icons.play_arrow_rounded,
        enabled: true,
      ),
      CqInvitationState.inProgress => (
        detail: 'In progress. Continue from your saved question.',
        action: 'Continue questionnaire',
        icon: Icons.arrow_forward_rounded,
        enabled: true,
      ),
      CqInvitationState.paused => (
        detail:
            'Paused — ${summary.savedAnswerCount} saved answers retained.',
        action: 'Resume questionnaire',
        icon: Icons.play_circle_outline_rounded,
        enabled: true,
      ),
      CqInvitationState.submitted => (
        detail: summary.lifecycleStatus == 'EVIDENCE_INSUFFICIENT'
            ? 'Submitted — evidence incomplete. ${summary.savedAnswerCount} saved answers.'
            : 'Submitted. ${summary.savedAnswerCount} saved answers.',
        action: 'View submission',
        icon: Icons.visibility_outlined,
        enabled: true,
      ),
      CqInvitationState.screenedOut => (
        detail: 'Participation ended. No completion claim is made.',
        action: 'View outcome',
        icon: Icons.block_rounded,
        enabled: invitation.sessionId != null,
      ),
      CqInvitationState.withdrawn => (
        detail: 'Participation withdrawn.',
        action: 'Withdrawn',
        icon: Icons.exit_to_app_outlined,
        enabled: false,
      ),
      CqInvitationState.unavailable => (
        detail: 'This questionnaire is currently unavailable.',
        action: 'Unavailable',
        icon: Icons.error_outline,
        enabled: false,
      ),
    };
  }

  @override
  Widget build(BuildContext context) => CqPageFrame(
    // Pull down to re-read invitations. There is no Refresh button: the gesture
    // is the whole affordance, and the list is always scrollable so it works
    // even when the only child is the held/empty notice.
    onRefresh: () => _load(silent: true),
    children: [
      const CqHero(
        title: 'Questionnaire invitations',
        subtitle: 'Choose a questionnaire to start, or continue one you began.',
      ),
      if (CqDevelopmentAccess.enabled)
        const CqNotice(
          message: 'Test mode — these are not real customer responses',
          tone: CqNoticeTone.warning,
          messageKey: Key('cq-development-session'),
        ),
      if (busy) const LinearProgressIndicator(),
      if (message != null)
        CqNotice(
          message: message!,
          tone: CqNoticeTone.warning,
          messageKey: const Key('cq-invitations-state'),
        ),
      ...invitations.map((invitation) {
        final card = _cardPresentation(invitation);
        return CqPanel(
          title: invitation.title,
          icon: Icons.assignment_outlined,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                card.detail,
                key: ValueKey(
                  'cq-invitation-status-${invitation.sessionId ?? "new"}',
                ),
                style: const TextStyle(color: CqUiColors.secondary),
              ),
              const SizedBox(height: 14),
              CqFullWidthAction(
                text: card.action,
                icon: card.icon,
                actionKey: ValueKey(
                  'cq-invitation-action-${invitation.sessionId ?? "new"}',
                ),
                onPressed: busy || !card.enabled
                    ? null
                    : () => _open(invitation),
              ),
            ],
          ),
        );
      }),
      for (final run in developerRuns)
        CqPanel(
          title: 'Developer-only synthetic inspection',
          child: Column(
            children: [
              const Text(
                'SYNTHETIC / NOT REPORTABLE — separate from participation',
              ),
              TextButton(
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) =>
                        SyntheticInspectionPage(runId: run['run_id'] as String),
                  ),
                ),
                child: const Text('Inspect stored test records'),
              ),
            ],
          ),
        ),
    ],
  );
}
