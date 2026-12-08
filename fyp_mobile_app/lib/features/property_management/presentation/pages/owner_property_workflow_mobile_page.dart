// SITEWISE_OWNER_PROPERTIES_COMPACT_V2
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show SystemUiOverlayStyle;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/property_management/application/provider_listings_service.dart';
import 'package:fyp/features/property_management/data/provider_workspace_service.dart';
import 'package:fyp/features/listing/presentation/pages/entrepreneur_property_detail_mobile_page.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/presentation/widgets/inspection_request_ui.dart';
import 'package:fyp/features/property_management/presentation/widgets/owner_workflow_ui.dart';
import 'package:fyp/features/property_management/presentation/widgets/provider_panorama_tour_section.dart';
import 'package:fyp/features/property_management/presentation/widgets/property_verification_progress.dart';
import 'package:fyp/shared/presentation/components/provider_ui.dart';

/// Which property-specific Owner destination was requested.
enum OwnerWorkflowScreen { request, status, feedback, reason }

class OwnerWorkflowArgs {
  const OwnerWorkflowArgs(this.listingId, this.screen);

  final int listingId;
  final OwnerWorkflowScreen screen;

  /// A malformed direct route lands on a read-only status screen with id 0;
  /// the page then reports that the listing is outside this account's scope
  /// instead of inventing one.
  factory OwnerWorkflowArgs.from(Object? value) => value is OwnerWorkflowArgs
      ? value
      : const OwnerWorkflowArgs(0, OwnerWorkflowScreen.status);
}

/// One property's request, progress, feedback or decision — not the generic
/// Owner Requests list. All facts come from the authorized owner endpoints and
/// the single batch listing payload; nothing is inferred from a sample image.
class OwnerPropertyWorkflowMobilePage extends ConsumerStatefulWidget {
  const OwnerPropertyWorkflowMobilePage({
    super.key,
    required this.listingId,
    required this.screen,
  });

  final int listingId;
  final OwnerWorkflowScreen screen;

  @override
  ConsumerState<OwnerPropertyWorkflowMobilePage> createState() =>
      _OwnerPropertyWorkflowMobilePageState();
}

class _OwnerPropertyWorkflowMobilePageState
    extends ConsumerState<OwnerPropertyWorkflowMobilePage> {
  Future<_WorkflowData>? _future;

  /// The last successfully read data, kept so a background refresh never
  /// replaces the screen with a skeleton or a different header/body shape.
  _WorkflowData? _lastData;
  Map<String, dynamic>? _assignment;
  List<Map<String, String>> _agents = const [];
  String? _selectedAgent;
  String? _error;
  bool _busy = false;

  /// Created once so rebuilds never re-request the Agent directory.
  Future<void>? _agentsFuture;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final request = _read();
    if (!mounted) return;
    setState(() {
      _future = request;
      _error = null;
    });
    await settleRefresh(request);
  }

  Future<_WorkflowData> _read() async {
    final scope = await ProviderListingsService.load(AppRole.owner);
    final listing = scope.listings
        .where((row) => row.id == widget.listingId)
        .firstOrNull;
    if (listing == null) {
      throw StateError(
        'Listing ${widget.listingId} is not in the set this account may manage.',
      );
    }
    final response = await ServiceLocator.apiClient.get(
      '/api/v1/provider-flow/properties/${widget.listingId}/assignment',
    );
    final data = response['data'];
    if (mounted) {
      setState(() {
        _assignment = data is Map ? Map<String, dynamic>.from(data) : null;
      });
    }
    // The same authorized verification status endpoint the property-detail
    // screen uses. One private evidence read for this property id; failure
    // leaves the section in its honest "not available" state.
    VerificationStatusView? evidence;
    try {
      evidence = await ServiceLocator.propertyVerification.statusForProperty(
        '${widget.listingId}',
      );
    } on Object {
      evidence = null;
    }
    return _WorkflowData(
      listing: listing,
      proofStatus: response['ownership_proof_status']?.toString(),
      ownershipReview: response['ownership_review_status']?.toString(),
      ownershipCorrection: response['ownership_correction_requested']
          ?.toString(),
      evidence: evidence,
    );
  }

  Future<void> _loadAgents() async {
    final response = await ServiceLocator.apiClient.get(
      '/api/v1/provider-flow/agents',
    );
    final rows = response['data'];
    if (rows is! List) throw StateError('The Agent directory is unavailable.');
    final seen = <String>{};
    final agents = <Map<String, String>>[];
    for (final row in rows) {
      if (row is! Map) continue;
      final id = row['user_id']?.toString().trim() ?? '';
      final name = row['name']?.toString().trim() ?? '';
      if (id.isEmpty || name.isEmpty || !seen.add(id)) continue;
      agents.add({'id': id, 'name': name});
    }
    agents.sort(
      (a, b) => a['name']!.toLowerCase().compareTo(b['name']!.toLowerCase()),
    );
    if (!mounted) return;
    setState(() => _agents = agents);
  }

  Future<void> _sendRequest() async {
    final agent = _selectedAgent;
    if (agent == null) {
      setState(() => _error = 'Choose an Agent to continue.');
      return;
    }
    final confirmed = await InspectionConfirmSheet.show(
      context,
      title: 'Send verification request?',
      message:
          'The Agent receives the listing and ownership evidence for review. '
          'This does not publish the property.',
      confirmLabel: 'Send request',
    );
    if (confirmed?.confirmed != true || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ProviderWorkspaceService.requestAgent(widget.listingId, agent);
      if (!mounted) return;
      // One notification from the service reaches both Riverpod consumers
      // (through their listingsRevision listeners) and legacy revision
      // consumers. A direct ref.invalidate here duplicated the dashboard read.
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Agent request sent. The Agent must accept it first.'),
        ),
      );
      Navigator.of(context).pop(true);
    } catch (error) {
      if (!mounted) return;
      setState(
        () => _error = readableFailure(
          error,
          fallback: 'The verification request could not be sent.',
        ),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// View Progress and the other owner destinations share ONE Scaffold and
  /// one white AppBar. Only the body changes between states, so the header
  /// cannot flash or change geometry while data is loading or refreshing.
  ProviderPageAppBar get _appBar {
    if (widget.screen != OwnerWorkflowScreen.status) {
      final title = switch (widget.screen) {
        OwnerWorkflowScreen.request => 'Request Agent',
        OwnerWorkflowScreen.feedback => 'View Feedback',
        OwnerWorkflowScreen.reason => 'View Reason',
        OwnerWorkflowScreen.status => '',
      };
      return ProviderPageAppBar(title: title);
    }
    return const ProviderPageAppBar(
      title: 'Property Verification',
      subtitle: 'View Progress',
      eyebrow: '',
      subtitleStyle: TextStyle(
        fontFamily: kFontFamily,
        fontSize: 13,
        color: SitewiseM3.muted,
      ),
      systemOverlayStyle: SystemUiOverlayStyle.dark,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: SitewiseM3.paper,
      appBar: _appBar,
      body: RefreshIndicator(
        onRefresh: _load,
        child: FutureBuilder<_WorkflowData>(
          future: _future,
          builder: (context, snapshot) {
            if (snapshot.hasData) _lastData = snapshot.data;
            final refreshing = snapshot.connectionState != ConnectionState.done;
            if (refreshing && _lastData == null) {
              return widget.screen == OwnerWorkflowScreen.status
                  ? const PropertyVerificationProgressSkeleton()
                  : providerLoadingView();
            }
            if (snapshot.hasError && _lastData == null) {
              return providerContent(
                children: <Widget>[
                  ProviderMessage(
                    title: 'This property could not be opened',
                    body: readableFailure(
                      snapshot.error!,
                      fallback: 'Unable to open this property.',
                    ),
                    onRetry: _load,
                  ),
                ],
              );
            }
            final data = snapshot.data ?? _lastData!;
            return Stack(
              children: <Widget>[
                _content(data),
                if (refreshing)
                  const Positioned(
                    top: 0,
                    left: 0,
                    right: 0,
                    child: LinearProgressIndicator(minHeight: 2),
                  ),
                if (!refreshing && snapshot.hasError)
                  Positioned(
                    top: 0,
                    left: 16,
                    right: 16,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 8,
                      ),
                      decoration: BoxDecoration(
                        color: const Color(0xFFFFF4F3),
                        border: Border.all(color: const Color(0xFFE9B4AE)),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Row(
                        children: <Widget>[
                          const Expanded(
                            child: Text(
                              'The latest refresh failed. Showing the last '
                              'read values.',
                              style: TextStyle(
                                fontSize: 13,
                                color: Color(0xFFB42318),
                              ),
                            ),
                          ),
                          TextButton(
                            onPressed: _load,
                            child: const Text('Retry'),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _content(_WorkflowData data) {
    final listing = data.listing;
    final workflow = OwnerWorkflow.of(listing);
    if (widget.screen == OwnerWorkflowScreen.status) {
      return _statusBody(listing, data);
    }
    return providerContent(
      children: <Widget>[
        _summary(listing, workflow),
        const SizedBox(height: 12),
        switch (widget.screen) {
          OwnerWorkflowScreen.request => _requestBody(listing, data),
          OwnerWorkflowScreen.status => _statusBody(listing, data),
          OwnerWorkflowScreen.feedback => _feedbackBody(listing, data),
          OwnerWorkflowScreen.reason => _reasonBody(listing),
        },
        if (_error != null) ...<Widget>[
          const SizedBox(height: 12),
          ProviderCard(title: 'Unable to continue', child: Text(_error!)),
        ],
      ],
    );
  }

  Widget _summary(ProviderListing listing, OwnerWorkflow workflow) =>
      ProviderCard(
        title: 'Selected property',
        child: InspectionSummaryCard(
          title: listing.displayTitle,
          imageUrl: listing.imageUrl,
          rentLabel: listing.rentDisplay,
          areaLabel: listing.sizeDisplay,
          locationLabel: listing.address.isEmpty ? null : listing.address,
          trailing: InspectionStatusPill(
            label: workflow.displayLabel,
            tone: switch (workflow.lifecycle) {
              OwnerLifecycle.published => InspectionTone.success,
              OwnerLifecycle.declined ||
              OwnerLifecycle.corrections ||
              OwnerLifecycle.rejected => InspectionTone.danger,
              OwnerLifecycle.awaitingAgent ||
              OwnerLifecycle.pendingReview ||
              OwnerLifecycle.approvedUnpublished => InspectionTone.warning,
              _ => InspectionTone.info,
            },
          ),
        ),
      );

  Widget _requestBody(ProviderListing listing, _WorkflowData data) {
    final photoReady = (listing.photoCount ?? 0) > 0;
    final proofReady = data.proofStatus != null;
    final detailsReady = listing.missingRequiredFields.isEmpty;
    final items = <(String, bool)>[
      ('Property and rental details complete', detailsReady),
      ('Property photo uploaded', photoReady),
      ('Ownership evidence uploaded', proofReady),
      ('Agent selected', _selectedAgent != null),
    ];
    final ready = items.every((item) => item.$2);
    final previousDecline =
        listing.declineReason ?? (_assignment?['decline_reason']?.toString());
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        ProviderCard(
          title: 'Inspection readiness',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              for (final item in items)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 5),
                  child: Row(
                    children: <Widget>[
                      Icon(
                        item.$2
                            ? Icons.check_circle_outline_rounded
                            : Icons.radio_button_unchecked_rounded,
                        size: 16,
                        color: item.$2
                            ? SitewiseColors.success
                            : SitewiseM3.muted,
                      ),
                      const SizedBox(width: 8),
                      Expanded(child: Text(item.$1)),
                    ],
                  ),
                ),
              if (previousDecline != null && previousDecline.trim().isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    'Previous Agent decline: $previousDecline',
                    style: const TextStyle(color: Color(0xFFB42318)),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        ProviderCard(
          title: 'Assigned Agent',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              FutureBuilder<void>(
                future: _agentsFuture ??= _loadAgents(),
                builder: (context, result) {
                  if (result.connectionState == ConnectionState.waiting) {
                    return const LinearProgressIndicator(minHeight: 3);
                  }
                  if (result.hasError) {
                    return Text(
                      readableFailure(
                        result.error!,
                        fallback: 'The Agent directory is unavailable.',
                      ),
                    );
                  }
                  return DropdownButtonFormField<String>(
                    initialValue: _selectedAgent,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      labelText: 'Choose an available Agent',
                      border: OutlineInputBorder(),
                    ),
                    items: <DropdownMenuItem<String>>[
                      for (final agent in _agents)
                        DropdownMenuItem<String>(
                          value: agent['id'],
                          child: Text(agent['name']!),
                        ),
                    ],
                    onChanged: _busy
                        ? null
                        : (value) => setState(() => _selectedAgent = value),
                  );
                },
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        ProviderCard(
          title: 'Inspection only',
          child: const Text(
            'This requests an inspection. The property is not published; the '
            'Agent reviews the evidence, completes the inspection and the '
            'existing 360° tour, then submits to the Administrator.',
          ),
        ),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed: !ready || _busy ? null : _sendRequest,
          icon: const Icon(Icons.send_outlined),
          label: Text(_busy ? 'Sending…' : 'Send verification request'),
          style: FilledButton.styleFrom(
            backgroundColor: SitewiseColors.action,
            minimumSize: const Size(0, 50),
          ),
        ),
      ],
    );
  }

  /// The same private document viewer the property-detail page uses: one
  /// authenticated download through the existing verification service, no
  /// public URL and no second storage integration.
  Future<void> _previewOwnershipDocument(VerificationDocument document) async {
    try {
      final bytes = await ServiceLocator.propertyVerification.downloadDocument(
        document.documentId,
      );
      if (!mounted) return;
      final name = document.originalFilename.toLowerCase();
      final image =
          name.endsWith('.png') ||
          name.endsWith('.jpg') ||
          name.endsWith('.jpeg') ||
          name.endsWith('.webp');
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: Text(document.originalFilename),
          content: SizedBox(
            width: double.maxFinite,
            child: bytes.isEmpty
                ? const Text('The stored file is empty.')
                : image
                ? SingleChildScrollView(
                    child: Image.memory(Uint8List.fromList(bytes)),
                  )
                : Text('Private document downloaded (${bytes.length} bytes).'),
          ),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            readableFailure(
              error,
              fallback: 'The ownership proof could not be opened.',
            ),
          ),
        ),
      );
    }
  }

  Widget _statusBody(ProviderListing listing, _WorkflowData data) {
    final status = listing.assignmentStatus ?? listing.status;
    // The owner payload reports the backend's own check counts but not the
    // per-check names, so the completion card shows counts only. No requirement
    // label is fabricated to mirror the reference image.
    final countsKnown = listing.inspectionChecksTotal != null;
    final ownership = <VerificationDocument>[
      for (final doc
          in data.evidence?.documents ?? const <VerificationDocument>[])
        if (doc.isActive &&
            doc.verificationType == VerificationDimension.ownership)
          doc,
    ];
    final document = ownership.isEmpty ? null : ownership.first;
    return PropertyVerificationProgressView(
      listing: listing,
      photoUrl: listing.imageUrl,
      status: status,
      published: listing.isPublished,
      readinessKnown: countsKnown,
      completedOverride: listing.inspectionChecksCompleted,
      totalOverride: listing.inspectionChecksTotal,
      blockers: listing.submissionBlockers,
      declineReason: listing.declineReason,
      agentName: listing.agentName ?? _nameFromAssignment(),
      agency: _assignment?['agency_name']?.toString(),
      assignmentStatus: listing.assignmentStatus,
      ownershipProofStatus: data.proofStatus ?? listing.ownershipProofStatus,
      ownershipCorrection:
          data.ownershipCorrection ?? listing.ownershipCorrectionRequested,
      milestoneTimes: <int, String?>{
        0: listing.submittedAt ?? listing.requestedAt,
        1: listing.respondedAt,
        2: listing.agentSubmittedAt ?? listing.inspectionUpdatedAt,
      },
      // One private evidence read for this property id. Only the active
      // ownership document is offered; the existing viewer re-checks access.
      ownershipEvidence: OwnershipEvidenceViewData(
        submissionStatus: listing.ownershipSubmissionStatus ?? '',
        verificationStatus:
            data.evidence?.verification?.ownershipStatus.label ?? '',
        documentId: document?.documentId ?? '',
        filename: document?.originalFilename ?? '',
        documentType: document?.documentType ?? '',
        mimeType: document?.mimeType ?? '',
        submittedBy: data.evidence?.verification?.submittedBy ?? '',
        submittedAt:
            document?.uploadedAt ??
            data.evidence?.verification?.submittedAt ??
            '',
        reason:
            data.evidence?.verification?.latestNote ??
            data.ownershipCorrection ??
            '',
      ),
      onViewOwnershipDocument: document == null
          ? null
          : () => _previewOwnershipDocument(document),
      // Same panorama component the Agent uses. Read-only with no capture
      // callback: viewable when available, never recaptured from progress.
      panoramaSection: ProviderPanoramaTourSection(
        propertyId: listing.id,
        title: '360° Property Panorama',
        readOnly: true,
        onStartCapture: null,
        beforeSync: null,
        onSynced: null,
        assignedAgent: (listing.agentName ?? '').trim().isEmpty
            ? null
            : listing.agentName,
      ),
    );
  }

  Widget _feedbackBody(ProviderListing listing, _WorkflowData data) {
    final note =
        listing.correctionNote ??
        listing.ownershipCorrectionRequested ??
        data.ownershipCorrection;
    final ownerResponsible =
        listing.correctionAction == 'ownership_correction_requested_by_agent' ||
        (data.ownershipCorrection != null && listing.correctionNote == null);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        ProviderCard(
          title: 'Corrections required',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                note == null || note.trim().isEmpty
                    ? 'No correction note was recorded for this property.'
                    : note,
                style: const TextStyle(fontSize: 14, height: 1.5),
              ),
              const SizedBox(height: 10),
              _row('Recorded', _date(listing.correctionAt)),
              _row(
                'Responsible role',
                ownerResponsible ? 'Property Owner' : 'Assigned Agent',
              ),
              _row('Publication', 'Not published'),
            ],
          ),
        ),
        if (ownerResponsible) ...<Widget>[
          const SizedBox(height: 12),
          FilledButton.icon(
            onPressed: () =>
                Navigator.of(context).pushNamed('/provider/owner-requests'),
            icon: const Icon(Icons.description_outlined),
            label: const Text('Open ownership correction'),
            style: FilledButton.styleFrom(
              backgroundColor: SitewiseColors.action,
              minimumSize: const Size(0, 50),
            ),
          ),
        ],
      ],
    );
  }

  Widget _reasonBody(ProviderListing listing) => ProviderCard(
    title: 'Administrator decision',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          listing.rejectionReason == null ||
                  listing.rejectionReason!.trim().isEmpty
              ? 'No rejection reason was recorded for this property.'
              : listing.rejectionReason!,
          style: const TextStyle(fontSize: 14, height: 1.5),
        ),
        const SizedBox(height: 10),
        _row('Status', 'Rejected'),
        _row('Reviewed', _date(listing.correctionAt)),
        _row('Publication', 'Not published'),
        if (listing.canEdit) ...<Widget>[
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: () => Navigator.of(
              context,
            ).pushNamed('/provider/add-property', arguments: '${listing.id}'),
            icon: const Icon(Icons.edit_outlined),
            label: const Text('Edit and resubmit'),
          ),
        ],
      ],
    ),
  );

  String _nameFromAssignment() {
    final value = _assignment?['agent_name']?.toString().trim();
    return value == null || value.isEmpty ? 'Agent not named' : value;
  }

  String _date(String? value) {
    if (value == null || value.trim().isEmpty) return 'Not recorded';
    final parsed = DateTime.tryParse(value);
    if (parsed == null) return value;
    return '${parsed.year.toString().padLeft(4, '0')}-'
        '${parsed.month.toString().padLeft(2, '0')}-'
        '${parsed.day.toString().padLeft(2, '0')} '
        '${parsed.hour.toString().padLeft(2, '0')}:'
        '${parsed.minute.toString().padLeft(2, '0')}';
  }

  Widget _row(String label, String value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 6),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(
          width: 116,
          child: Text(
            label,
            style: const TextStyle(fontSize: 12, color: SitewiseM3.muted),
          ),
        ),
        Expanded(
          child: Text(
            value,
            style: const TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w600,
              color: SitewiseM3.ink,
            ),
          ),
        ),
      ],
    ),
  );
}

/// Guards View Listing: the public presentation opens only while the account's
/// own authorized listing row is still approved AND published. No stale cache,
/// no role impersonation and no public read for an unpublished property.
class OwnerPublicPreviewGate extends ConsumerWidget {
  const OwnerPublicPreviewGate({super.key, required this.listingId});

  final int listingId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return FutureBuilder<ProviderWorkspace>(
      future: ProviderListingsService.load(AppRole.owner),
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done ||
            !snapshot.hasData) {
          return const Scaffold(
            body: Center(child: CircularProgressIndicator()),
          );
        }
        final listing = snapshot.data!.listings
            .where((row) => row.id == listingId)
            .firstOrNull;
        if (listing == null || !listing.isActive) {
          return Scaffold(
            appBar: ProviderPageAppBar(title: 'View Listing'),
            body: providerContent(
              children: <Widget>[
                ProviderMessage(
                  title: 'Public listing unavailable',
                  body: listing == null
                      ? 'This property is not in the set this account may manage.'
                      : 'The property is not approved and published, so it has no public listing.',
                  onRetry: () => Navigator.of(context).pop(),
                  retryLabel: 'Back',
                ),
              ],
            ),
          );
        }
        return EntrepreneurPropertyDetailMobilePage(
          propertyId: '$listingId',
          ownerPreview: true,
        );
      },
    );
  }
}

class _WorkflowData {
  const _WorkflowData({
    required this.listing,
    this.proofStatus,
    this.ownershipReview,
    this.ownershipCorrection,
    this.evidence,
  });

  final ProviderListing listing;
  final String? proofStatus;
  final String? ownershipReview;
  final String? ownershipCorrection;
  final VerificationStatusView? evidence;
}
