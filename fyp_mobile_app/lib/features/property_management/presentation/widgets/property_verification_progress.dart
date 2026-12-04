// SITEWISE_PROPERTY_VERIFICATION_PROGRESS_V1
//
// Presentation-only read-only progress view for the property verification
// workflow. Every value shown here is handed in by the caller from the
// authorized backend payload; this file owns no business rules, makes no
// requests and invents no requirement, timestamp or completion count.
//
// Both roles open this view from an existing View Progress action:
//  * Agent  -> ProviderAgentInspectionPanel (locked / submitted records)
//  * Owner  -> OwnerPropertyWorkflowMobilePage(screen: status)
//
// It deliberately has no edit, submit or capture control: a locked record is
// presented as a status monitor, never as a second editable inspection form.
import 'package:flutter/material.dart';

import '../../../../core/theme/sitewise_m3.dart';
import '../../../../core/theme/sitewise_theme.dart';
import '../../domain/entities/provider_models.dart';
import 'inspection_request_ui.dart'
    show InspectionLifecycle, InspectionStatusPill, InspectionTone;

const Color _ink = SitewiseM3.ink;
const Color _muted = SitewiseM3.muted;
const Color _line = SitewiseM3.line;
const Color _blue = SitewiseColors.action;
const Color _blueWash = SitewiseM3.quietStrong;
const Color _green = SitewiseM3.green;
const Color _greenWash = SitewiseM3.greenWash;
const Color _amber = SitewiseM3.amber;
const Color _amberWash = SitewiseM3.amberWash;
const Color _red = Color(0xFFB42318);
const Color _redWash = Color(0xFFFFF4F3);
const Color _quietWash = Color(0xFFF3F5F8);

const double _cardRadius = 12;
const double _gutter = 16;
const double _sectionGap = 16;

/// The backend's ownership-evidence facts, as delivered by the existing
/// verification status endpoint or the Agent's authorized inspection payload.
///
/// Every field is a real value from one of those payloads. An absent value
/// stays absent — this class never supplies a filename, date or status.
class OwnershipEvidenceViewData {
  const OwnershipEvidenceViewData({
    this.submissionStatus = '',
    this.documentId = '',
    this.filename = '',
    this.documentType = '',
    this.mimeType = '',
    this.submittedBy = '',
    this.submittedAt = '',
    this.verificationStatus = '',
    this.reason = '',
    this.confirmed = false,
  });

  final String submissionStatus;
  final String documentId;
  final String filename;
  final String documentType;
  final String mimeType;
  final String submittedBy;
  final String submittedAt;
  final String verificationStatus;
  final String reason;
  final bool confirmed;
}

/// One read-only progress presentation.
///
/// [status] is the backend assignment status. [checks] and [checkLabels] come
/// from the same saved inspection record that produced the counts; when a role
/// has no per-check labels in its payload the completion card shows only the
/// real count rather than fabricating requirement names.
class PropertyVerificationProgressView extends StatelessWidget {
  const PropertyVerificationProgressView({
    super.key,
    required this.listing,
    this.photoUrl,
    this.status = '',
    this.published = false,
    this.readinessKnown = false,
    this.checks = const <String, bool>{},
    this.checkLabels = const <String, String>{},
    this.completedOverride,
    this.totalOverride,
    this.blockers = const <String>[],
    this.awaitingOwner = false,
    this.panoramaId,
    this.agentName,
    this.agency,
    this.assignmentStatus,
    this.ownershipProofStatus,
    this.ownershipCorrection,
    this.milestoneTimes = const <int, String?>{},
    this.declineReason,
    this.ownershipEvidence,
    this.onViewOwnershipDocument,
    this.panoramaSection,
  });

  final ProviderListing listing;
  final String? photoUrl;
  final String status;
  final bool published;
  final bool readinessKnown;
  final Map<String, bool> checks;
  final Map<String, String> checkLabels;

  /// Roles whose payload carries counts but not per-check names (the Owner
  /// row) supply the backend's own counts here. No requirement is invented to
  /// fill the gap.
  final int? completedOverride;
  final int? totalOverride;
  final List<String> blockers;
  final bool awaitingOwner;
  final String? panoramaId;
  final String? agentName;
  final String? agency;
  final String? assignmentStatus;
  final String? ownershipProofStatus;
  final String? ownershipCorrection;
  final Map<int, String?> milestoneTimes;
  final String? declineReason;

  /// Evidence fields from the existing authorized endpoint. The callback is
  /// the caller's existing document viewer, so download permissions and
  /// storage integration stay exactly where they are.
  final OwnershipEvidenceViewData? ownershipEvidence;
  final VoidCallback? onViewOwnershipDocument;

  /// The existing panorama component, already bound to this property id. It
  /// owns the preview, signed viewing URL and interactive fullscreen viewer;
  /// this page only places it in the required order.
  final Widget? panoramaSection;

  String get _effectiveStatus {
    final value = status.trim().isEmpty
        ? (assignmentStatus ?? '').trim()
        : status.trim();
    return value;
  }

  int get _completed => checks.values.where((value) => value).length;

  bool get _ownerEvidenceOutstanding {
    final value = (ownershipProofStatus ?? '').trim().toLowerCase();
    return value.isEmpty
        ? listing.ownershipProofUploaded == false
        : value == 'missing' ||
              value == 'unverified' ||
              value == 'needs_correction';
  }

  String get _statusTitle {
    if (awaitingOwner) return 'Awaiting Owner Correction';
    return switch (_effectiveStatus.toLowerCase()) {
      'submitted' ||
      'awaiting_review' ||
      'pending' => 'Awaiting Administrator Review',
      'requested' when _ownerEvidenceOutstanding => 'Awaiting Owner Evidence',
      'requested' => 'Awaiting Agent Response',
      'accepted' => 'Inspection in Progress',
      'needs_correction' => 'Correction Required',
      'declined' => 'Request Declined',
      'approved' when !published => 'Approved — Awaiting Publication',
      'approved' when published => 'Approved and Published',
      '' => 'Verification Status Unavailable',
      final other => InspectionLifecycle.label(other),
    };
  }

  String get _statusBody {
    if (_effectiveStatus.isEmpty) {
      return 'The verification status could not be read for this property.';
    }
    return switch (_effectiveStatus.toLowerCase()) {
      'submitted' || 'awaiting_review' || 'pending' =>
        'The property inspection has been completed and submitted. The '
            'Administrator is reviewing the result.',
      'requested' when _ownerEvidenceOutstanding =>
        'The property owner has been asked to provide ownership evidence '
            'before the inspection can continue.',
      'requested' =>
        'The inspection request was sent and the assigned Agent has not '
            'responded yet.',
      'accepted' =>
        'The Agent is completing the on-site inspection against the recorded '
            'checks.',
      'needs_correction' =>
        'The Agent requested corrections. Follow the existing workflow before '
            'the inspection can continue.',
      'declined' =>
        (declineReason ?? '').trim().isEmpty
            ? 'The Agent declined this inspection request.'
            : declineReason!.trim(),
      'approved' when !published =>
        'The Administrator approved the property. Publication is recorded '
            'separately and has not happened yet.',
      'approved' when published =>
        'The property was approved by the Administrator and is published to '
            'entrepreneurs.',
      _ =>
        'This property is in the ${InspectionLifecycle.label(_effectiveStatus).toLowerCase()} state recorded by the backend.',
    };
  }

  InspectionTone get _statusTone {
    if (awaitingOwner) return InspectionTone.danger;
    return switch (_effectiveStatus.toLowerCase()) {
      'submitted' ||
      'awaiting_review' ||
      'pending' ||
      'requested' => InspectionTone.warning,
      'accepted' || 'approved' => InspectionTone.info,
      'needs_correction' || 'declined' => InspectionTone.danger,
      '' => InspectionTone.neutral,
      _ => InspectionTone.neutral,
    };
  }

  @override
  Widget build(BuildContext context) {
    final raw = _effectiveStatus.toLowerCase();
    final finished = raw == 'approved';
    return ListView(
      padding: const EdgeInsets.fromLTRB(_gutter, 12, _gutter, 28),
      children: <Widget>[
        _propertySummary(),
        const SizedBox(height: _sectionGap),
        _statusPanel(),
        const SizedBox(height: _sectionGap),
        if (readinessKnown) _completionCard(),
        const SizedBox(height: _sectionGap),
        _timelineCard(),
        const SizedBox(height: _sectionGap),
        _ownershipEvidenceCard(),
        const SizedBox(height: _sectionGap),
        panoramaSection ?? _panoramaUnavailableCard(),
        const SizedBox(height: _sectionGap),
        _collapsed(
          icon: Icons.domain_outlined,
          title: 'Property Information',
          children: _propertyInformation(),
        ),
        const SizedBox(height: _sectionGap),
        _collapsed(
          icon: Icons.people_alt_outlined,
          title: 'Assignment Information',
          children: _assignmentInformation(),
        ),
        const SizedBox(height: _sectionGap),
        _collapsed(
          icon: Icons.fact_check_outlined,
          title: 'Verification Requirements',
          children: _verificationRequirements(),
        ),
        if (!finished && blockers.isNotEmpty) ...<Widget>[
          const SizedBox(height: _sectionGap),
          _card(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                const Text(
                  'Outstanding requirements',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: _ink,
                  ),
                ),
                const SizedBox(height: 8),
                for (final blocker in blockers)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        const Icon(
                          Icons.radio_button_unchecked,
                          size: 16,
                          color: _amber,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            blocker,
                            style: const TextStyle(fontSize: 14, color: _ink),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ],
      ],
    );
  }

  Widget _propertySummary() {
    final address = listing.address.trim();
    final type = (listing.propertyType ?? '').trim();
    return _card(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: SizedBox(width: 70, height: 70, child: _thumbnail()),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  listing.displayTitle,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 16,
                    height: 1.25,
                    fontWeight: FontWeight.w800,
                    color: _ink,
                  ),
                ),
                if (address.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 4),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      const Padding(
                        padding: EdgeInsets.only(top: 1),
                        child: Icon(
                          Icons.place_outlined,
                          size: 14,
                          color: _muted,
                        ),
                      ),
                      const SizedBox(width: 4),
                      Expanded(
                        child: Text(
                          address,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 13,
                            height: 1.3,
                            color: _muted,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: 6),
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    Text(
                      listing.rentDisplay,
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w800,
                        color: _blue,
                      ),
                    ),
                    if (listing.sizeDisplay.trim().isNotEmpty)
                      Text(
                        listing.sizeDisplay,
                        style: const TextStyle(fontSize: 13, color: _muted),
                      ),
                    if (type.isNotEmpty)
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 8,
                          vertical: 3,
                        ),
                        decoration: BoxDecoration(
                          color: _blueWash,
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Text(
                          type,
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: _blue,
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _thumbnail() {
    final url = photoUrl?.trim() ?? '';
    if (url.isEmpty) {
      return const ColoredBox(
        color: _quietWash,
        child: Center(
          child: Icon(Icons.storefront_outlined, size: 26, color: _muted),
        ),
      );
    }
    return Image.network(
      url,
      fit: BoxFit.cover,
      errorBuilder: (_, _, _) => const ColoredBox(
        color: _quietWash,
        child: Center(
          child: Icon(Icons.storefront_outlined, size: 26, color: _muted),
        ),
      ),
    );
  }

  Widget _statusPanel() {
    final (Color wash, Color border, IconData icon) = switch (_statusTone) {
      InspectionTone.success => (_greenWash, _green, Icons.verified_rounded),
      InspectionTone.info => (_blueWash, _blue, Icons.schedule_rounded),
      InspectionTone.warning => (_amberWash, _amber, Icons.schedule_rounded),
      InspectionTone.danger => (_redWash, _red, Icons.error_outline_rounded),
      InspectionTone.neutral => (_quietWash, _line, Icons.info_outline),
    };
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: wash,
        border: Border.all(color: border.withValues(alpha: .45)),
        borderRadius: BorderRadius.circular(_cardRadius),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(icon, color: border, size: 22),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  _statusTitle,
                  style: TextStyle(
                    fontSize: 16,
                    height: 1.25,
                    fontWeight: FontWeight.w800,
                    color: border,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  _statusBody,
                  style: const TextStyle(
                    fontSize: 14,
                    height: 1.45,
                    color: _ink,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _completionCard() {
    final completed = completedOverride ?? _completed;
    final total = totalOverride ?? checks.length;
    final fraction = total == 0 ? 0.0 : completed / total;
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              const Icon(Icons.checklist_rounded, size: 20, color: _blue),
              const SizedBox(width: 10),
              const Expanded(
                child: Text(
                  'Inspection Completion',
                  style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    color: _ink,
                  ),
                ),
              ),
              if (total > 0)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: completed == total ? _greenWash : _blueWash,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: Text(
                    '$completed / $total checks completed',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      color: completed == total ? _green : _blue,
                    ),
                  ),
                ),
            ],
          ),
          if (total > 0) ...<Widget>[
            const SizedBox(height: 10),
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: fraction,
                minHeight: 8,
                backgroundColor: _quietWash,
                color: completed == total ? _green : _blue,
              ),
            ),
          ],
          if (checkLabels.isNotEmpty) ...<Widget>[
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                for (final entry in checks.entries)
                  SizedBox(
                    width: 150,
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Icon(
                          entry.value
                              ? Icons.check_circle_rounded
                              : Icons.radio_button_unchecked_rounded,
                          size: 17,
                          color: entry.value ? _green : _muted,
                        ),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            checkLabels[entry.key] ?? entry.key,
                            style: const TextStyle(
                              fontSize: 13,
                              height: 1.3,
                              color: _ink,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ],
          if (panoramaId != null)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(
                children: const <Widget>[
                  Icon(Icons.view_in_ar_outlined, size: 16, color: _blue),
                  SizedBox(width: 6),
                  Text(
                    '360° panorama confirmed',
                    style: TextStyle(fontSize: 13, color: _ink),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _timelineCard() {
    final raw = _effectiveStatus.toLowerCase();
    final index = InspectionLifecycle.stageIndex(raw, published: published);
    final failedStage = raw == 'declined' ? 1 : -1;
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: const <Widget>[
              Icon(Icons.account_tree_outlined, size: 20, color: _blue),
              SizedBox(width: 10),
              Expanded(
                child: Text(
                  'Verification Progress',
                  style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    color: _ink,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          for (var i = 0; i < InspectionLifecycle.stageTitles.length; i++)
            _milestone(
              index: i,
              // Approval and publication are separate backend facts. The last
              // milestone must not claim publication when only approval is
              // recorded.
              title: i == 4 && raw == 'approved' && !published
                  ? 'Approved — Awaiting Publication'
                  : InspectionLifecycle.stageTitles[i],
              description: i == 1 && raw == 'declined'
                  ? (declineReason ?? 'The Agent declined this request.')
                  : i == 4 && raw == 'approved' && !published
                  ? 'The Administrator approved the property. Publication '
                        'is recorded separately and has not happened yet.'
                  : InspectionLifecycle.stageDescription(i),
              state: i == failedStage
                  ? _Milestone.failed
                  : i < index
                  ? _Milestone.done
                  : i == index
                  ? _Milestone.current
                  : _Milestone.pending,
              timestamp: milestoneTimes[i],
              isLast: i == InspectionLifecycle.stageTitles.length - 1,
            ),
        ],
      ),
    );
  }

  Widget _milestone({
    required int index,
    required String title,
    required String description,
    required _Milestone state,
    required String? timestamp,
    required bool isLast,
  }) {
    final (Color colour, IconData icon) = switch (state) {
      _Milestone.done => (_green, Icons.check_circle_rounded),
      _Milestone.current => (_blue, Icons.schedule_rounded),
      _Milestone.failed => (_red, Icons.error_outline_rounded),
      _Milestone.pending => (const Color(0xFFCBD5E1), Icons.circle_outlined),
    };
    final stamp = (timestamp ?? '').trim();
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          SizedBox(
            width: 26,
            child: Column(
              children: <Widget>[
                Icon(icon, size: 20, color: colour),
                if (!isLast)
                  Expanded(
                    child: Container(
                      width: 2,
                      margin: const EdgeInsets.symmetric(vertical: 3),
                      color: state == _Milestone.done
                          ? _greenWash
                          : const Color(0xFFE2E8F0),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Container(
              margin: EdgeInsets.only(bottom: isLast ? 0 : 14),
              padding: EdgeInsets.only(
                left: state == _Milestone.current ? 10 : 0,
                right: state == _Milestone.current ? 8 : 0,
                top: state == _Milestone.current ? 6 : 0,
                bottom: state == _Milestone.current ? 6 : 0,
              ),
              decoration: state == _Milestone.current
                  ? BoxDecoration(
                      color: _blueWash,
                      borderRadius: BorderRadius.circular(8),
                    )
                  : null,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    title,
                    style: TextStyle(
                      fontSize: 14,
                      height: 1.3,
                      fontWeight: state == _Milestone.current
                          ? FontWeight.w800
                          : FontWeight.w700,
                      color: state == _Milestone.pending ? _muted : _ink,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    description,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.4,
                      color: state == _Milestone.failed ? _red : _muted,
                    ),
                  ),
                  if (stamp.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 3),
                    Text(
                      _formatStamp(stamp),
                      style: const TextStyle(fontSize: 12, color: _muted),
                    ),
                  ],
                  const SizedBox(height: 4),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: InspectionStatusPill(
                      label: switch (state) {
                        _Milestone.done => 'Completed',
                        _Milestone.current when index == 4 && published =>
                          'Published',
                        _Milestone.current when index == 4 => 'Approved',
                        _Milestone.current => 'In progress',
                        _Milestone.failed => 'Action required',
                        _Milestone.pending => 'Pending',
                      },
                      tone: switch (state) {
                        _Milestone.done => InspectionTone.success,
                        _Milestone.current => InspectionTone.info,
                        _Milestone.failed => InspectionTone.danger,
                        _Milestone.pending => InspectionTone.neutral,
                      },
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Ownership evidence is a dedicated section, never folded into the
  /// requirements list. Upload/replace controls are deliberately absent: only
  /// the Owner may submit proof, and the existing download endpoint re-checks
  /// access on every view.
  Widget _ownershipEvidenceCard() {
    final evidence = ownershipEvidence;
    final status = (evidence?.verificationStatus ?? '').trim().toLowerCase();
    final submission = (evidence?.submissionStatus ?? '').trim().toLowerCase();
    final hasDocument = (evidence?.documentId ?? '').isNotEmpty;
    final label = status == 'verified'
        ? 'Verified'
        : status == 'rejected'
        ? 'Rejected'
        : status == 'information_requested'
        ? 'Correction Required'
        : submission == 'under_review'
        ? 'Under Review'
        : hasDocument
        ? 'Evidence Submitted'
        : 'Awaiting Owner Evidence';
    final tone = status == 'verified'
        ? InspectionTone.success
        : status == 'rejected' || status == 'information_requested'
        ? InspectionTone.danger
        : submission == 'under_review'
        ? InspectionTone.info
        : hasDocument
        ? InspectionTone.warning
        : InspectionTone.neutral;
    final filename = (evidence?.filename ?? '').trim();
    final type = (evidence?.documentType ?? '').trim();
    final mime = (evidence?.mimeType ?? '').trim();
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              const Icon(
                Icons.account_balance_outlined,
                size: 20,
                color: _blue,
              ),
              const SizedBox(width: 10),
              const Expanded(
                child: Text(
                  'Ownership Evidence',
                  style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    color: _ink,
                  ),
                ),
              ),
              InspectionStatusPill(label: label, tone: tone),
            ],
          ),
          if (!hasDocument) ...<Widget>[
            const SizedBox(height: 10),
            const Text(
              'Ownership evidence required',
              style: TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w800,
                color: _ink,
              ),
            ),
            const SizedBox(height: 4),
            const Text(
              'The Property Owner has not submitted ownership documents. '
              'Verification cannot continue until the required evidence is '
              'provided.',
              style: TextStyle(fontSize: 13, height: 1.45, color: _muted),
            ),
          ],
          const SizedBox(height: 12),
          if (hasDocument) ...<Widget>[
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: <Widget>[
                Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(
                    color: _blueWash,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: Icon(
                    mime.startsWith('image/')
                        ? Icons.image_outlined
                        : Icons.description_outlined,
                    size: 22,
                    color: _blue,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        filename.isEmpty ? 'Ownership document' : filename,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w700,
                          color: _ink,
                        ),
                      ),
                      if (type.isNotEmpty)
                        Text(
                          type,
                          style: const TextStyle(fontSize: 13, color: _muted),
                        ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
          ],
          if ((evidence?.submittedBy ?? '').trim().isNotEmpty)
            _fact('Submitted by', evidence!.submittedBy.trim()),
          if ((evidence?.submittedAt ?? '').trim().isNotEmpty)
            _fact('Submitted', _formatStamp(evidence!.submittedAt.trim())),
          _fact(
            'Verification status',
            status.isEmpty
                ? 'Not yet verified'
                : status == 'verified'
                ? 'Verified'
                : status.replaceAll('_', ' '),
          ),
          if (evidence?.confirmed == true)
            _fact('Agent review', 'Confirmed by the assigned Agent'),
          if ((evidence?.reason ?? '').trim().isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                evidence!.reason.trim(),
                style: const TextStyle(fontSize: 13, height: 1.4, color: _red),
              ),
            ),
          if (hasDocument && onViewOwnershipDocument != null) ...<Widget>[
            const SizedBox(height: 12),
            SizedBox(
              height: 48,
              child: OutlinedButton.icon(
                onPressed: onViewOwnershipDocument,
                icon: const Icon(Icons.open_in_new, size: 18),
                label: const Text('View Ownership Document'),
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// Used only if a caller has not supplied the existing panorama component.
  /// It states availability without inventing a preview image.
  Widget _panoramaUnavailableCard() => _card(
    child: Row(
      children: <Widget>[
        const Icon(Icons.threesixty_outlined, size: 20, color: _blue),
        const SizedBox(width: 10),
        Expanded(
          child: Text(
            panoramaId == null
                ? 'No 360° panorama is available for this property.'
                : 'A 360° panorama is available for this property.',
            style: const TextStyle(fontSize: 14, color: _ink),
          ),
        ),
      ],
    ),
  );

  Widget _collapsed({
    required IconData icon,
    required String title,
    required List<Widget> children,
  }) {
    return _card(
      child: ExpansionTile(
        minTileHeight: 48,
        initiallyExpanded: false,
        leading: Icon(icon, size: 20, color: _blue),
        title: Text(
          title,
          style: const TextStyle(
            fontSize: 15,
            fontWeight: FontWeight.w700,
            color: _ink,
          ),
        ),
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: children,
            ),
          ),
        ],
      ),
    );
  }

  List<Widget> _propertyInformation() => <Widget>[
    _fact('Property', listing.displayTitle),
    _fact(
      'Address',
      listing.address.trim().isEmpty ? 'Not provided' : listing.address.trim(),
    ),
    _fact('Monthly rent', listing.rentDisplay),
    _fact('Floor space', listing.sizeDisplay),
    _fact(
      'Property type',
      (listing.propertyType ?? '').trim().isEmpty
          ? 'Not provided'
          : listing.propertyType!,
    ),
    _fact(
      'Photographs',
      listing.photoCount == null ? 'Not reported' : '${listing.photoCount}',
    ),
    _fact(
      'Missing required fields',
      listing.missingRequiredFields.isEmpty
          ? 'None recorded'
          : listing.missingRequiredFields.join(', '),
    ),
  ];

  List<Widget> _assignmentInformation() => <Widget>[
    _fact(
      'Assigned Agent',
      (agentName ?? listing.agentName ?? '').trim().isEmpty
          ? 'Not named'
          : (agentName ?? listing.agentName)!.trim(),
    ),
    _fact(
      'Agency',
      (agency ?? '').trim().isEmpty ? 'Not provided' : agency!.trim(),
    ),
    _fact(
      'Assignment status',
      (assignmentStatus ?? listing.assignmentStatus ?? '').trim().isEmpty
          ? 'No assignment recorded'
          : (assignmentStatus ?? listing.assignmentStatus)!.trim(),
    ),
    _fact('Requested', _formatOptional(listing.requestedAt)),
    _fact('Agent responded', _formatOptional(listing.respondedAt)),
    _fact('Inspection submitted', _formatOptional(listing.agentSubmittedAt)),
    _fact('Checklist updated', _formatOptional(listing.inspectionUpdatedAt)),
  ];

  List<Widget> _verificationRequirements() => <Widget>[
    _fact('Ownership evidence', _ownershipText()),
    _fact('Panorama', panoramaId == null ? 'Not confirmed' : 'Confirmed'),
    _fact('On-site checks', listing.inspectionProgressDisplay),
    // Saved physical results from the authorized inspection response. An
    // unchecked item is "Not confirmed", never a fabricated pass.
    for (final check in checks.entries)
      _fact(
        checkLabels[check.key] ?? check.key,
        check.value ? 'Confirmed' : 'Not confirmed',
      ),
    if ((ownershipCorrection ?? '').trim().isNotEmpty)
      _fact('Ownership correction', ownershipCorrection!.trim()),
    if (blockers.isNotEmpty) _fact('Outstanding', blockers.join('; ')),
  ];

  String _ownershipText() {
    final status = (ownershipProofStatus ?? listing.ownershipProofStatus ?? '')
        .trim();
    if (status.isNotEmpty) return status;
    if (listing.ownershipProofUploaded == true) return 'Uploaded';
    return 'Not reported';
  }

  Widget _fact(String label, String value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(
          width: 108,
          child: Text(
            label,
            style: const TextStyle(fontSize: 13, color: _muted),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            value,
            style: const TextStyle(fontSize: 13, height: 1.4, color: _ink),
          ),
        ),
      ],
    ),
  );

  Widget _card({required Widget child}) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: SitewiseM3.surface,
      border: Border.all(color: _line),
      borderRadius: BorderRadius.circular(_cardRadius),
    ),
    child: child,
  );

  static String _formatOptional(String? value) {
    final text = (value ?? '').trim();
    if (text.isEmpty) return 'Not recorded';
    return _formatStamp(text);
  }

  static String _formatStamp(String value) {
    final parsed = DateTime.tryParse(value);
    if (parsed == null) return value;
    String two(int n) => n.toString().padLeft(2, '0');
    return '${parsed.year}-${two(parsed.month)}-${two(parsed.day)} '
        '${two(parsed.hour)}:${two(parsed.minute)}';
  }
}

enum _Milestone { done, current, pending, failed }

/// Skeleton whose card silhouettes match the loaded progress screen, so the
/// header and body do not visibly change shape when data arrives. No counts,
/// percentages or status words are shown before the backend answers.
class PropertyVerificationProgressSkeleton extends StatelessWidget {
  const PropertyVerificationProgressSkeleton({super.key});

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.fromLTRB(_gutter, 12, _gutter, 28),
    children: <Widget>[
      _block(height: 88),
      const SizedBox(height: _sectionGap),
      _block(height: 78),
      const SizedBox(height: _sectionGap),
      _block(height: 96),
      const SizedBox(height: _sectionGap),
      _block(height: 260),
      const SizedBox(height: _sectionGap),
      _block(height: 52),
      const SizedBox(height: _sectionGap),
      _block(height: 52),
      const SizedBox(height: _sectionGap),
      _block(height: 52),
    ],
  );

  Widget _block({required double height}) => Container(
    height: height,
    decoration: BoxDecoration(
      color: SitewiseM3.surface,
      border: Border.all(color: _line),
      borderRadius: BorderRadius.circular(_cardRadius),
    ),
    child: Padding(
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Container(
            height: 12,
            width: 140,
            decoration: BoxDecoration(
              color: _quietWash,
              borderRadius: BorderRadius.circular(6),
            ),
          ),
          const SizedBox(height: 10),
          Container(
            height: 10,
            width: double.infinity,
            decoration: BoxDecoration(
              color: _quietWash,
              borderRadius: BorderRadius.circular(5),
            ),
          ),
          const SizedBox(height: 6),
          Container(
            height: 10,
            width: 180,
            decoration: BoxDecoration(
              color: _quietWash,
              borderRadius: BorderRadius.circular(5),
            ),
          ),
        ],
      ),
    ),
  );
}
