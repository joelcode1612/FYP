import 'package:jaspr/jaspr.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage3_evidence_review.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage3_evidence_review_view.dart';

/// Evidence-led Stage 3 within the existing assessment workspace.
class ResearchObjectiveSelectionPage extends StatelessComponent {
  final String assessmentId;
  final Future<Stage3EvidenceReview> Function(String) load;
  const ResearchObjectiveSelectionPage({
    required this.assessmentId,
    this.load = loadStage3EvidenceReview,
    super.key,
  });
  @override
  Component build(BuildContext context) =>
      Stage3EvidenceReviewView(assessmentId: assessmentId, load: load);
}
