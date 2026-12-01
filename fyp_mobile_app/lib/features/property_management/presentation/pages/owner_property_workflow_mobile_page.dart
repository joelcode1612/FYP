// SITEWISE_OWNER_PROPERTIES_COMPACT_V2
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/dashboard/application/provider_dashboard_controller.dart';
import 'package:fyp/features/property_management/application/provider_listings_service.dart';
import 'package:fyp/features/listing/presentation/pages/entrepreneur_property_detail_mobile_page.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/presentation/widgets/inspection_request_ui.dart';
import 'package:fyp/features/property_management/presentation/widgets/owner_workflow_ui.dart';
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
    return _WorkflowData(
      listing: listing,
      proofStatus: response['ownership_proof_status']?.toString(),
      ownershipReview: response['ownership_review_status']?.toString(),
      ownershipCorrection:
          response['ownership_correction_requested']?.toString(),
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
    agents.sort((a, b) => a['name']!.toLowerCase().compareTo(b['name']!.toLowerCase()));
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
      title: 'Send inspection request?',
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
      await ServiceLocator.apiClient.post(
        '/api/v1/provider-flow/properties/${widget.listingId}/request-agent',
        {'agent_user_id': agent},
      );
      if (!mounted) return;
      ref.invalidate(providerDashboardProvider);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Agent request sent. The Agent must accept it first.'),
        ),
      );
      Navigator.of(context).pop(true);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = readableFailure(
        error,
        fallback: 'The inspection request could not be sent.',
      ));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = switch (widget.screen) {
      OwnerWorkflowScreen.request => 'Request Agent',
      OwnerWorkflowScreen.status => 'Inspection progress',
      OwnerWorkflowScreen.feedback => 'View Feedback',
      OwnerWorkflowScreen.reason => 'View Reason',
    };
    return Scaffold(
      backgroundColor: SitewiseM3.paper,
      appBar: ProviderPageAppBar(title: title),
      body: RefreshIndicator(
        onRefresh: _load,
        child: FutureBuilder<_WorkflowData>(
          future: _future,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done ||
                !snapshot.hasData) {
              return providerLoadingView();
            }
            if (snapshot.hasError) {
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
            final data = snapshot.data!;
            final listing = data.listing;
            final workflow = OwnerWorkflow.of(listing);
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
                  ProviderCard(
                    title: 'Unable to continue',
                    child: Text(_error!),
                  ),
                ],
              ],
            );
          },
        ),
      ),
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
    final previousDecline = listing.declineReason ??
        (_assignment?['decline_reason']?.toString());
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
                        color: item.$2 ? SitewiseColors.success : SitewiseM3.muted,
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
          label: Text(_busy ? 'Sending…' : 'Send inspection request'),
          style: FilledButton.styleFrom(
            backgroundColor: SitewiseColors.action,
            minimumSize: const Size(0, 50),
          ),
        ),
      ],
    );
  }

  Widget _statusBody(ProviderListing listing, _WorkflowData data) {
    final status = listing.assignmentStatus ?? listing.status;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        ProviderCard(
          title: 'Verification timeline',
          child: InspectionTimeline(
            status: status,
            published: listing.isActive,
            declineReason: listing.declineReason,
          ),
        ),
        const SizedBox(height: 12),
        ProviderCard(
          title: 'Recorded workflow facts',
          child: Column(
            children: <Widget>[
              _row('Agent', listing.agentName ?? _nameFromAssignment()),
              _row('Request sent', _date(listing.requestedAt)),
              _row('Agent response', _date(listing.respondedAt)),
              _row('Inspection submitted', _date(listing.agentSubmittedAt)),
              _row('On-site checks', listing.inspectionProgressDisplay),
              _row('Administrator review', _adminReview(listing)),
              _row('Publication', listing.isActive ? 'Published' : 'Not published'),
              if (listing.declineReason != null)
                _row('Decline reason', listing.declineReason!),
            ],
          ),
        ),
      ],
    );
  }

  Widget _feedbackBody(ProviderListing listing, _WorkflowData data) {
    final note = listing.correctionNote ??
        listing.ownershipCorrectionRequested ??
        data.ownershipCorrection;
    final ownerResponsible = listing.correctionAction ==
            'ownership_correction_requested_by_agent' ||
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
            onPressed: () => Navigator.of(context).pushNamed(
              '/provider/owner-requests',
            ),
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
            onPressed: () => Navigator.of(context).pushNamed(
              '/provider/add-property',
              arguments: '${listing.id}',
            ),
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

  String _adminReview(ProviderListing listing) => switch (listing.status) {
    'pending' => 'Pending Administrator review',
    'under_review' => 'Under Administrator review',
    'approved' => 'Approved',
    'rejected' => listing.hasCorrections ? 'Corrections required' : 'Rejected',
    _ => 'Not yet submitted',
  };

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
        if (snapshot.connectionState != ConnectionState.done || !snapshot.hasData) {
          return const Scaffold(body: Center(child: CircularProgressIndicator()));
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
  });

  final ProviderListing listing;
  final String? proofStatus;
  final String? ownershipReview;
  final String? ownershipCorrection;
}
