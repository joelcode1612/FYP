// SITEWISE_AGENT_LIFECYCLE_UI_V1
import 'package:flutter/material.dart';

import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';

/// Shared presentation for the Agent lifecycle.
///
/// Assigned Properties, Tasks, Agent Home and the Property Details footer all
/// read their colour, wash, icon and badge from here, so one state can never be
/// amber on one screen and grey on another.
Color agentLifecycleColor(AgentLifecycle lifecycle) => switch (lifecycle) {
  AgentLifecycle.published => SitewiseColors.success,
  AgentLifecycle.readyToSubmit => SitewiseColors.success,
  AgentLifecycle.declined ||
  AgentLifecycle.rejected ||
  AgentLifecycle.corrections => const Color(0xFFB42318),
  AgentLifecycle.pendingReview ||
  AgentLifecycle.awaitingOwnerProof ||
  AgentLifecycle.awaitingOwnerCorrection ||
  AgentLifecycle.approvedUnpublished => const Color(0xFF8A5A00),
  AgentLifecycle.unknown => SitewiseM3.muted,
  _ => SitewiseColors.action,
};

Color agentLifecycleWash(AgentLifecycle lifecycle) => switch (lifecycle) {
  AgentLifecycle.published => SitewiseM3.greenWash,
  AgentLifecycle.declined ||
  AgentLifecycle.rejected ||
  AgentLifecycle.corrections => const Color(0xFFFFF2F0),
  AgentLifecycle.pendingReview ||
  AgentLifecycle.awaitingOwnerProof ||
  AgentLifecycle.awaitingOwnerCorrection ||
  AgentLifecycle.approvedUnpublished => const Color(0xFFFDF5E6),
  AgentLifecycle.unknown => const Color(0xFFF2F4F7),
  _ => SitewiseM3.quiet,
};

IconData agentLifecycleIcon(AgentLifecycle lifecycle) => switch (lifecycle) {
  AgentLifecycle.request => Icons.mark_email_unread_outlined,
  AgentLifecycle.accepted => Icons.handshake_outlined,
  AgentLifecycle.draft => Icons.edit_note_outlined,
  AgentLifecycle.inspecting => Icons.fact_check_outlined,
  AgentLifecycle.awaitingOwnerProof ||
  AgentLifecycle.awaitingOwnerCorrection => Icons.verified_user_outlined,
  AgentLifecycle.awaitingEnrichment => Icons.autorenew_outlined,
  AgentLifecycle.readyToSubmit => Icons.send_outlined,
  AgentLifecycle.pendingReview => Icons.hourglass_top_rounded,
  AgentLifecycle.corrections => Icons.error_outline_rounded,
  AgentLifecycle.declined => Icons.cancel_outlined,
  AgentLifecycle.rejected => Icons.report_problem_outlined,
  AgentLifecycle.approvedUnpublished => Icons.task_alt_outlined,
  AgentLifecycle.published => Icons.public_outlined,
  AgentLifecycle.unknown => Icons.help_outline_rounded,
};

/// The one lifecycle badge. Used wherever a compact state is shown so a screen
/// cannot render a second, differently-worded status beside it.
class AgentLifecycleBadge extends StatelessWidget {
  const AgentLifecycleBadge({
    super.key,
    required this.workflow,
    this.compact = false,
  });

  final AgentWorkflow workflow;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final color = agentLifecycleColor(workflow.lifecycle);
    return Semantics(
      label: 'Agent workflow status: ${workflow.displayLabel}',
      child: Container(
        padding: EdgeInsets.symmetric(
          horizontal: compact ? 8 : 9,
          vertical: compact ? 4 : 5,
        ),
        decoration: BoxDecoration(
          color: agentLifecycleWash(workflow.lifecycle),
          borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
        ),
        child: Text(
          workflow.displayLabel,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: compact ? 10 : 10.5,
            fontWeight: FontWeight.w800,
            color: color,
          ),
        ),
      ),
    );
  }
}
