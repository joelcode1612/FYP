import 'package:flutter/material.dart';
import 'package:fyp/core/routing/app_routes.dart';
import 'package:fyp/shared/presentation/layouts/mobile_app_shell.dart';
import 'cq_session_page.dart';
import 'viewmodels/cq_view_model.dart';

/// Route argument for opening one authoritative session. [resumeOnLoad] is
/// used only by a paused invitation card; the page still verifies the server's
/// PAUSED view before calling the existing resume lifecycle operation.
class CqSessionRouteArgs {
  const CqSessionRouteArgs(this.sessionId, {this.resumeOnLoad = false});
  final String sessionId;
  final bool resumeOnLoad;
}

/// Route compatibility: assessmentId now carries a persisted CQ session UUID.
/// Historical local preview drafts are deliberately not read or uploaded.
class QuestionnaireScreen extends StatelessWidget {
  final String assessmentId;
  final CqViewModel? viewModel;
  final bool resumeOnLoad;
  const QuestionnaireScreen({
    super.key,
    required this.assessmentId,
    this.viewModel,
    this.resumeOnLoad = false,
  });
  @override
  Widget build(BuildContext context) => MobileAppShell(
    title: 'Questionnaire',
    // Opened from the invitation list, so the invitation tab stays selected
    // behind the questionnaire.
    currentRoute: AppRoutes.assessmentHome,
    body: CqSessionPage(
      sessionId: assessmentId,
      viewModel: viewModel,
      resumeOnLoad: resumeOnLoad,
    ),
  );
}
