// SITEWISE_VERIFICATION_DETAIL_REFINEMENT_V3
import 'dart:typed_data';

import 'package:file_selector/file_selector.dart';
import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/features/property_management/data/provider_workspace_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show SystemUiOverlayStyle;
import 'package:fyp/core/routing/app_routes.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/features/capture_360/presentation/pages/ar_capture_mobile_page.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/presentation/widgets/inspection_request_ui.dart';
import 'package:fyp/features/property_management/presentation/widgets/property_verification_progress.dart';
import 'package:fyp/features/property_management/presentation/widgets/provider_panorama_tour_section.dart';
import 'package:fyp/shared/presentation/components/provider_ui.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_confirm_dialog.dart';

/// Agent-only actions over the server-authorized assignment.
class ProviderAgentInspectionPanel extends StatefulWidget {
  const ProviderAgentInspectionPanel({
    super.key,
    required this.propertyId,
    this.listing,
    this.onSaved,
    this.onEdited,
    this.inspectionDetail,
    this.readOnly = false,
    this.loadError,
    this.onRetry,
  });
  final ProviderListing? listing;
  final int propertyId;
  final Future<void> Function()? onSaved;
  final VoidCallback? onEdited;
  final AgentListingDetail? inspectionDetail;
  final bool readOnly;

  /// Shell state supplied by the route while the authorized detail loads.
  /// The header stays mounted; only this content area changes.
  final Object? loadError;
  final VoidCallback? onRetry;
  @override
  State<ProviderAgentInspectionPanel> createState() => _InspectionState();
}

/// What one requirement row actually knows. `unknown` is a first-class state:
/// a readiness response that has not loaded is never presented as a pass.
enum _RequirementState { complete, incomplete, unknown, blocked, processing }

class _InspectionState extends State<ProviderAgentInspectionPanel>
    with WidgetsBindingObserver, RouteAware {
  PageRoute<dynamic>? _route;
  String status = '';
  String? error;
  bool busy = false, loading = true, saved = false;
  bool canCapture = false;
  bool _captureOpen = false;
  String? panoramaId;
  List<String> missingPropertyDetails = const [];
  List<Map<String, dynamic>> ownershipDocuments = const [];
  bool ownershipDocumentsLoaded = false;
  Map<String, dynamic>? ownershipEvidence;
  String? ownershipCorrectionReason;
  final Set<String> openingOwnershipDocuments = <String>{};
  // SITEWISE_READINESS_V1: authoritative prerequisites from FastAPI.
  bool serverReadinessKnown = false;
  List<String> submissionBlockers = const [];

  /// The backend's complete readiness verdict, kept verbatim. Requirement
  /// states are read from HERE, never re-derived from local widget state: an
  /// unsaved checkbox is not evidence, and a loading screen is not a pass.
  Map<String, dynamic>? readiness;

  /// Section anchors for the Next Action control. The action scrolls to the
  /// section that owns the outstanding requirement; it never starts a camera,
  /// submits, or confirms a document on the Agent's behalf.
  final GlobalKey _overviewKey = GlobalKey();
  final GlobalKey _ownershipKey = GlobalKey();
  final GlobalKey _detailsKey = GlobalKey();
  final GlobalKey _checklistKey = GlobalKey();
  final GlobalKey _panoramaKey = GlobalKey();

  /// The checklist starts collapsed so the first screen is a readable summary,
  /// not a wall of checkboxes. The Next Action control expands it on demand.
  bool _checksExpanded = false;
  bool _loaded = false;
  int _refreshRevision = 0;
  int tourRevision = 0;
  bool get standalone => widget.inspectionDetail != null;
  final checks = <String, bool>{
    'floor_area_verified': false,
    'condition_verified': false,
    'parking_verified': false,
    'accessibility_verified': false,
  };
  final note = TextEditingController();
  final floorArea = TextEditingController();
  final parkingNotes = TextEditingController();
  final accessNotes = TextEditingController();

  /// Read-only for the AGENT, which is not the same as the Owner edit lock.
  ///
  /// Accepting an assignment sets `agentInspectionActive`, which locks OWNER
  /// editing. Treating that flag as an Agent lock made a freshly accepted
  /// inspection render the historical progress view, hid every authorized
  /// capture callback and left the checklist looking permanently unloaded.
  /// Only an administrator review / publication / terminal workflow state
  /// actually closes the Agent's own verification form.
  bool get propertyLocked {
    final listing = widget.listing;
    if (listing == null) return widget.readOnly;
    final listingStatus = listing.status.trim().toLowerCase();
    final assignment =
        (status.isEmpty ? listing.assignmentStatus ?? '' : status)
            .trim()
            .toLowerCase();
    return listing.isPublished ||
        const <String>{
          'approved',
          'pending',
          'under_review',
          'verified',
        }.contains(listingStatus) ||
        const <String>{
          'submitted',
          'awaiting_review',
          'approved',
        }.contains(assignment);
  }

  /// Whether the Owner-created property's ownership evidence is in a state that
  /// permits the Agent to touch its details.
  ///
  /// Mirrors `owner_evidence_edit_block` in the backend: a readable ACTIVE
  /// document must have been submitted for verification, and no correction may
  /// be outstanding. `readiness` is the server's own verdict — the file is
  /// opened before `ownership_proof_uploaded` is set, so a document row whose
  /// file is missing does not pass. Unknown evidence never grants editing.
  ///
  /// An Agent-created listing has no owner account to supply the document, so
  /// it keeps its existing authorization and inspection rules.
  bool get ownerEvidenceAllowsEditing {
    final listing = widget.listing;
    if (listing == null) return false;
    if (!listing.isOwnerCreated) return true;
    final data = readiness;
    if (data == null) return false;
    final evidence = data['ownership_evidence'];
    final correction = evidence is Map
        ? evidence['correction_requested']
        : null;
    final submission = data['ownership_submission_status']?.toString() ?? '';
    return data['ownership_proof_uploaded'] == true &&
        (submission == 'pending' ||
            submission == 'under_review' ||
            submission == 'verified') &&
        (correction == null || '$correction'.trim().isEmpty);
  }

  bool get editable =>
      !widget.readOnly &&
      !propertyLocked &&
      (status == 'accepted' || status == 'needs_correction') &&
      ownerEvidenceAllowsEditing;
  int get confirmed => checks.values.where((value) => value).length;
  bool get allConfirmed => confirmed == checks.length;
  bool get canUseCapture =>
      editable && canCapture && !busy && !loading && !_captureOpen;

  bool get canReviewPending =>
      !widget.readOnly && !propertyLocked && !busy && !loading && !_captureOpen;

  /// The specific, honest reason capture is currently unavailable. The
  /// panorama section shows this instead of generic capture instructions.
  String get captureRestrictionReason {
    if (loading || busy) {
      return 'The verification request is still loading. Capture will be '
          'offered when the authoritative response arrives.';
    }
    if (status == 'requested' || status.isEmpty) {
      return 'Accept the verification request before starting a 360° capture.';
    }
    if (!ownerEvidenceAllowsEditing) {
      return 'The Property Owner must submit or correct the ownership evidence '
          'before capture is authorized.';
    }
    if (!canCapture) {
      return 'The backend has not authorized capture for this assignment.';
    }
    return '360° capture is not available in this workflow state.';
  }

  // SITEWISE_AGENT_INSPECTION_SUMMARY_V1
  // The four backend-confirmed checks are authoritative; not an eight-item
  // synthetic checklist. A discrepancy is recorded without erasing notes.
  static const labels = {
    'floor_area_verified': 'Floor area',
    'condition_verified': 'Physical condition',
    'parking_verified': 'Parking',
    'accessibility_verified': 'Access & entrance',
  };
  String reference(String key) => switch (key) {
    'floor_area_verified' =>
      widget.listing?.sizeSqft == null
          ? 'Check the unit size against the property information.'
          : 'Owner stated ${widget.listing!.sizeDisplay}; verify on site.',
    'condition_verified' => 'Inspect the space and report any differences.',
    'parking_verified' => 'Check actual parking access and conditions.',
    _ => 'Check entrance, visibility and physical access.',
  };

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    refresh();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        !loading &&
        !busy &&
        ModalRoute.of(context)?.isCurrent == true) {
      refresh(loadChecklist: !_loaded || saved);
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final route = ModalRoute.of(context);
    if (route is PageRoute && route != _route) {
      AppRoutes.pageObserver.unsubscribe(this);
      _route = route;
      AppRoutes.pageObserver.subscribe(this, route);
    }
  }

  @override
  void didPopNext() {
    refresh(loadChecklist: !_loaded || saved);
  }

  @override
  void dispose() {
    AppRoutes.pageObserver.unsubscribe(this);
    WidgetsBinding.instance.removeObserver(this);
    note.dispose();
    floorArea.dispose();
    parkingNotes.dispose();
    accessNotes.dispose();
    super.dispose();
  }

  Future<void> refresh({bool loadChecklist = true}) async {
    if (!mounted) return;
    final revision = ++_refreshRevision;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final data = await ProviderWorkspaceService.inspection(widget.propertyId);
      final form = (data['checklist'] as Map?) ?? {};
      if (!mounted || revision != _refreshRevision) return;
      setState(() {
        _loaded = true;
        status = '${data['assignment_status'] ?? ''}';
        canCapture = data['can_capture'] == true;
        ownershipDocuments = (data['ownership_documents'] as List? ?? const [])
            .whereType<Map>()
            .map((document) => Map<String, dynamic>.from(document))
            .toList(growable: false);
        ownershipDocumentsLoaded = true;
        final evidence = data['ownership_evidence'];
        ownershipEvidence = evidence is Map
            ? Map<String, dynamic>.from(evidence)
            : null;
        final correction = ownershipEvidence?['correction_requested'];
        ownershipCorrectionReason =
            correction is String && correction.isNotEmpty ? correction : null;
        updateTourEligibility(data);
        updateSubmissionReadiness(data);
        if (!loadChecklist) return;
        saved =
            data['checklist'] is Map && (data['checklist'] as Map).isNotEmpty;
        for (final key in checks.keys) {
          checks[key] = form[key] == true;
        }
        note.text = '${form['condition_notes'] ?? ''}';
        floorArea.text = '${form['observed_floor_area_sqft'] ?? ''}';
        parkingNotes.text = '${form['parking_notes'] ?? ''}';
        accessNotes.text = '${form['accessibility_notes'] ?? ''}';
      });
    } catch (e) {
      if (mounted && revision == _refreshRevision) {
        setState(() {
          canCapture = false;
          error = readableFailure(
            e,
            fallback: 'The verification status could not be loaded.',
          );
        });
      }
    } finally {
      if (mounted && revision == _refreshRevision) {
        setState(() => loading = false);
      }
    }
  }

  /// Preliminary verification only. The confirmation is bound to the exact
  /// document id by the backend; a replacement requires a fresh review.
  Future<void> confirmOwnershipEvidence() async {
    final documentId = ownershipEvidence?['current_document_id']?.toString();
    if (documentId == null || documentId.isEmpty || busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await ProviderWorkspaceService.confirmOwnershipEvidence(
        widget.propertyId,
        documentId,
      );
      // The service owns the shared notification. This screen only re-reads
      // its own inspection payload; no second revision bump or parent reload.
      await refresh(loadChecklist: false);
    } catch (e) {
      if (mounted) {
        setState(
          () => error = readableFailure(
            e,
            fallback: 'The ownership evidence could not be confirmed.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> requestOwnershipCorrection() async {
    if (busy) return;
    final controller = TextEditingController();
    final reason = await showDialog<String>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Request ownership correction'),
        content: TextField(
          controller: controller,
          maxLines: 4,
          maxLength: 2000,
          decoration: const InputDecoration(
            border: OutlineInputBorder(),
            hintText: 'Explain what must be corrected and why.',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              final value = controller.text.trim();
              if (value.length >= 5) Navigator.of(dialogContext).pop(value);
            },
            child: const Text('Request correction'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (reason == null) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await ProviderWorkspaceService.requestOwnershipCorrection(
        widget.propertyId,
        reason,
      );
      // One notification from the service; this is a local re-read only.
      await refresh(loadChecklist: false);
    } catch (e) {
      if (mounted) {
        setState(
          () => error = readableFailure(
            e,
            fallback: 'The correction request could not be sent.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> command(String action, [Map<String, dynamic>? body]) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await ProviderWorkspaceService.inspectionCommand(
        widget.propertyId,
        action,
        body ?? {},
      );
      // The service has already notified the shared revision, so the parent
      // detail page and dashboard revalidate through that single path. This
      // screen only re-reads its own inspection payload. Calling onEdited or
      // onSaved here bumped the revision a second time and fetched the parent
      // listing twice for the same command.
      await refresh(loadChecklist: true);
    } catch (e) {
      if (mounted) {
        setState(
          () => error = readableFailure(
            e,
            fallback: 'The request could not be completed.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> editProperty() async {
    if (!editable || busy || loading) return;
    // The shared form's Agent edit mode is reached through the dedicated
    // edit route: creation stays Owner-only, while this route is authorised
    // for the assigned Agent and refuses a missing/invalid property id.
    await Navigator.of(
      context,
    ).pushNamed('/provider/edit-property', arguments: '${widget.propertyId}');
    if (!mounted) return;
    widget.onEdited?.call();
    await widget.onSaved?.call();
    await refresh(loadChecklist: false);
  }

  Future<void> viewOwnershipDocument(Map<String, dynamic> document) async {
    final id = document['document_id']?.toString() ?? '';
    final filename =
        document['original_filename']?.toString() ?? 'ownership-proof';
    final mimeType =
        document['mime_type']?.toString() ?? 'application/octet-stream';
    if (id.isEmpty || openingOwnershipDocuments.contains(id)) return;
    setState(() => openingOwnershipDocuments.add(id));
    try {
      final bytes = await ServiceLocator.propertyVerification.downloadDocument(
        id,
      );
      if (!mounted || bytes.isEmpty) return;
      if (mimeType.startsWith('image/')) {
        await showDialog<void>(
          context: context,
          builder: (context) => Dialog(
            child: SafeArea(
              child: InteractiveViewer(
                child: Image.memory(
                  Uint8List.fromList(bytes),
                  fit: BoxFit.contain,
                ),
              ),
            ),
          ),
        );
      } else {
        final location = await getSaveLocation(suggestedName: filename);
        if (location == null || !mounted) return;
        await XFile.fromData(
          Uint8List.fromList(bytes),
          name: filename,
          mimeType: mimeType,
        ).saveTo(location.path);
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('Saved $filename so you can open it.')),
          );
        }
      }
    } catch (e) {
      if (mounted) {
        setState(
          () => error = readableFailure(
            e,
            fallback: 'Ownership evidence could not be opened.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => openingOwnershipDocuments.remove(id));
    }
  }

  Future<bool> save({bool announce = true}) async {
    if (busy || !editable) return false;
    final rawArea = floorArea.text.trim();
    final observedArea = double.tryParse(rawArea);
    if (rawArea.isNotEmpty &&
        (observedArea == null ||
            !observedArea.isFinite ||
            observedArea <= 0 ||
            observedArea > 10000000)) {
      setState(
        () => error =
            'Enter a valid observed area in square feet, or leave it blank.',
      );
      return false;
    }
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await ProviderWorkspaceService.saveInspection(widget.propertyId, {
        ...checks,
        'condition_notes': note.text.trim(),
        'observed_floor_area_sqft': observedArea,
        'parking_notes': parkingNotes.text.trim(),
        'accessibility_notes': accessNotes.text.trim(),
      });
      if (mounted) setState(() => saved = true);
      if (mounted && announce) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Verification draft saved.')));
      }
      // saveInspection already notified the shared revision; the parent page
      // revalidates from that signal. Re-fetch only this panel's requirements
      // so progress/readiness cannot stay stale.
      await refresh(loadChecklist: false);
      return true;
    } catch (e) {
      if (mounted) {
        setState(
          () => error = readableFailure(
            e,
            fallback: 'The verification draft could not be saved.',
          ),
        );
      }
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  /// Approved design: accepting is always an explicit, confirmed action.
  /// The confirmation only gates the call; the backend remains authoritative.
  Future<void> accept() async {
    final decision = await AgentAssignmentDialogs.accept(context);
    if (decision == null || !decision.confirmed || !mounted) return;
    await command('accept');
  }

  Future<void> decline() async {
    final decision = await AgentAssignmentDialogs.decline(context);
    if (decision == null || !decision.confirmed || !mounted) return;
    final note = decision.note?.trim() ?? '';
    if (note.length < 2) return;
    await command('decline', {'reason': note});
  }

  Widget optionalInput(
    TextEditingController controller,
    String label, {
    bool numeric = false,
  }) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: TextField(
      controller: controller,
      enabled: !busy && editable,
      maxLines: numeric ? 1 : 2,
      maxLength: numeric ? null : 2000,
      keyboardType: numeric
          ? const TextInputType.numberWithOptions(decimal: true)
          : null,
      onChanged: (_) {
        // Unsaved input is local dirty state. The shared revision is raised
        // only after the backend confirms the checklist save.
        setState(() => saved = false);
      },
      decoration: InputDecoration(labelText: label),
    ),
  );

  Future<void> reportDiscrepancy() async {
    final result = await showDialog<(String, String)>(
      context: context,
      builder: (context) => _DiscrepancyDialog(labels),
    );
    if (!mounted || result == null) return;
    final (key, observed) = result;
    final notes = switch (key) {
      'parking_verified' => parkingNotes,
      'accessibility_verified' => accessNotes,
      _ => note,
    };
    final previous = notes.text.trim();
    final entry = '${labels[key]} discrepancy: $observed';
    final revised = previous.isEmpty ? entry : '$previous\n$entry';
    if (revised.length > 2000) {
      setState(
        () => error = 'Shorten the existing notes before adding a discrepancy.',
      );
      return;
    }
    // The discrepancy is immediately persisted by save() below, which raises
    // the shared revision once. Do not mark the form dirty through onEdited.
    setState(() {
      checks[key] = false;
      notes.text = revised;
      saved = false;
    });
    await save();
  }

  Future<void> openCapture(CaptureIntent intent) async {
    final reviewing = intent == CaptureIntent.reviewPending;
    if (reviewing ? !canReviewPending : !canUseCapture) return;
    final allowCandidateChanges = editable;
    setState(() => _captureOpen = true);
    try {
      // The operation is explicit: Recapture 360° Tour archives the previous
      // attempt and starts fresh, Resume continues an unfinished attempt, and
      // Review reopens a pending candidate — the capture screen never guesses
      // between them. A completed tour stays available during replacement.
      final confirmed = await Navigator.of(context).pushNamed(
        '/owner/capture',
        arguments: ArCaptureRequest(
          propertyId: '${widget.propertyId}',
          title: widget.listing?.displayTitle,
          intent: intent,
          allowCandidateChanges: allowCandidateChanges,
        ),
      );
      // `true` is returned only when the stitched panorama was persisted and
      // confirmed. Opening, cancelling or failing the screen returns null.
      if (confirmed == true && mounted) {
        ServiceLocator.notifyPropertyMutation(widget.propertyId);
        setState(() => tourRevision++);
        await refresh(loadChecklist: false);
      }
    } finally {
      if (mounted) setState(() => _captureOpen = false);
    }
  }

  void updateSubmissionReadiness(Map<String, dynamic> data) {
    final readiness = data['submission_readiness'];
    if (readiness is! Map) {
      // Compatible with an older backend. Final server-side checks still apply.
      serverReadinessKnown = false;
      submissionBlockers = const [];
      this.readiness = null;
      return;
    }
    serverReadinessKnown = true;
    this.readiness = Map<String, dynamic>.from(readiness);
    submissionBlockers = [
      for (final reason in (readiness['blockers'] as List? ?? const []))
        if (reason is String && reason.trim().isNotEmpty) reason.trim(),
    ];
  }

  void updateTourEligibility(Map<String, dynamic> data) {
    final id = data['panorama_id'];
    panoramaId = id is String && id.isNotEmpty ? id : null;
    final missing = data['missing_required_fields'];
    if (missing is List) {
      missingPropertyDetails = missing.whereType<String>().toList();
    }
  }

  Future<void> submitInspection() async {
    if (busy ||
        loading ||
        !editable ||
        !allConfirmed ||
        missingPropertyDetails.isNotEmpty) {
      return;
    }
    if (!saved && !await save(announce: false)) return;
    if (!mounted) return;
    setState(() {
      busy = true;
      error = null;
    });
    late final String completedTour;
    late final bool acknowledged;
    try {
      final data = await ProviderWorkspaceService.inspection(widget.propertyId);
      if (!mounted) return;
      final id = data['panorama_id'];
      setState(() {
        updateTourEligibility(data);
        updateSubmissionReadiness(data);
      });
      if (serverReadinessKnown && submissionBlockers.isNotEmpty) {
        final reasons = submissionBlockers.join('\n');
        setState(() => error = 'Before submitting:\n$reasons');
        return;
      }
      if (missingPropertyDetails.isNotEmpty) {
        return;
      }
      if (id is! String || id.isEmpty) {
        setState(
          () => error =
              'Sync the 360° tour for this verification before submitting.',
        );
        return;
      }
      completedTour = id;
      acknowledged = data['population_requires_acknowledgement'] == true;
    } catch (e) {
      if (mounted) {
        setState(
          () => error = readableFailure(
            e,
            fallback: 'Could not check whether the verification is ready.',
          ),
        );
      }
      return;
    } finally {
      if (mounted) setState(() => busy = false);
    }
    final confirmed = await showSitewiseConfirmDialog(
      context,
      title: 'Submit verification?',
      message:
          'Send the checklist and 360° tour for Admin review.'
          '${acknowledged ? '\n\nPopulation data is unavailable. Submit without a population figure?' : ''}',
      confirmLabel: 'Submit verification',
    );
    if (!confirmed || !mounted || busy) return;
    await command('submit', {
      'panorama_id': completedTour,
      'acknowledge_unavailable_population': acknowledged,
    });
    if (!mounted || status != 'submitted') return;
    await Navigator.of(
      context,
    ).pushNamed('/provider/submission-success', arguments: widget.propertyId);
  }

  Future<void> previewSummary() async {
    if (!mounted) return;
    // Read from the current form. Preview never saves or submits silently.
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      backgroundColor: SitewiseM3.surface,
      builder: (sheetContext) => SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(18, 8, 18, 24),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text('Verification summary', style: SitewiseM3Type.h2),
                const SizedBox(height: 6),
                const Text(
                  'Review the four on-site checks and 360° tour before submission.',
                  style: TextStyle(color: SitewiseColors.muted),
                ),
                const SizedBox(height: 12),
                for (final entry in checks.entries)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      entry.value
                          ? Icons.check_circle_rounded
                          : Icons.radio_button_unchecked_rounded,
                      color: entry.value
                          ? SitewiseColors.success
                          : SitewiseColors.muted,
                    ),
                    title: Text(labels[entry.key]!),
                    subtitle: Text(
                      entry.value
                          ? 'Confirmed on site'
                          : 'Not confirmed yet / discrepancy reported',
                    ),
                  ),
                const Divider(),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(
                    Icons.threesixty,
                    color: SitewiseColors.action,
                  ),
                  title: const Text('360° Property Tour'),
                  subtitle: Text(
                    panoramaId == null
                        ? 'Not yet synced — required before submission'
                        : 'Panorama linked to this property',
                  ),
                ),
                if (floorArea.text.trim().isNotEmpty)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Observed floor area'),
                    subtitle: Text('${floorArea.text.trim()} sq ft'),
                  ),
                if (note.text.trim().isNotEmpty)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Verification findings'),
                    subtitle: Text(note.text.trim()),
                  ),
                if (parkingNotes.text.trim().isNotEmpty)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Parking notes'),
                    subtitle: Text(parkingNotes.text.trim()),
                  ),
                if (accessNotes.text.trim().isNotEmpty)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Access notes'),
                    subtitle: Text(accessNotes.text.trim()),
                  ),
                if (!saved)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 6),
                    child: Text(
                      'You have unsaved verification changes.',
                      style: TextStyle(color: SitewiseColors.warning),
                    ),
                  ),
                const SizedBox(height: 12),
                FilledButton(
                  onPressed: () => Navigator.pop(sheetContext),
                  child: const Text('Close summary'),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// One shared header for the property detail workflow, distinct from the
  /// Verification navigation destination.
  ProviderPageAppBar get _progressAppBar => const ProviderPageAppBar(
    title: 'Property Verification',
    subtitle: 'Review evidence, update details and submit.',
    eyebrow: '',
    systemOverlayStyle: SystemUiOverlayStyle.dark,
  );

  @override
  Widget build(BuildContext context) {
    final detail = widget.inspectionDetail;
    final listing = widget.listing;
    if (detail == null || listing == null) {
      // One persistent shell: loading, error and success differ only in the
      // body. The title, AppBar and safe area never unmount or change shape.
      return Scaffold(
        backgroundColor: providerCanvas,
        appBar: _progressAppBar,
        body: widget.loadError != null
            ? providerContent(
                children: <Widget>[
                  ProviderMessage(
                    title: 'Verification unavailable',
                    body: readableFailure(
                      widget.loadError!,
                      fallback: 'Unable to load the verification.',
                    ),
                    onRetry: widget.onRetry,
                  ),
                ],
              )
            : providerLoadingView(),
      );
    }

    // The route detail can arrive before the authorized inspection response.
    // Never mount a form with default values or actions during that interval.
    if (!_loaded && (loading || error != null)) {
      return Scaffold(
        backgroundColor: providerCanvas,
        appBar: _progressAppBar,
        body: loading
            ? providerLoadingView()
            : providerContent(
                children: <Widget>[
                  ProviderMessage(
                    title: 'Verification unavailable',
                    body: error ?? 'The verification could not be loaded.',
                    onRetry: () => refresh(),
                  ),
                ],
              ),
      );
    }

    // A submitted, approved or otherwise locked property is a status monitor.
    // The editable form is never mounted together with the progress view, so
    // no Save / Submit / capture control can re-open a locked inspection.
    final effectiveStatus = status.isNotEmpty
        ? status
        : (listing.assignmentStatus ?? '');
    // REQUEST mode: before acceptance there is no inspection form to edit.
    // Only the authorized response actions are offered.
    if (effectiveStatus == 'requested') {
      return Scaffold(
        backgroundColor: providerCanvas,
        appBar: _progressAppBar,
        body: providerContent(
          children: <Widget>[
            _InspectionOverview(listing: listing, detail: detail),
            const SizedBox(height: 12),
            _InspectionStatusCard(
              status: status,
              completed: confirmed,
              total: checks.length,
              ready: false,
              readinessKnown: serverReadinessKnown,
              blockers: submissionBlockers,
              panoramaId: panoramaId,
              awaitingOwner: ownershipCorrectionReason != null,
            ),
            const SizedBox(height: 12),
            ownershipEvidenceCard(),
            const SizedBox(height: 16),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: providerGutter),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: busy || loading ? null : decline,
                      icon: const Icon(Icons.close_outlined, size: 18),
                      label: const Text('Decline request'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: busy || loading ? null : accept,
                      icon: const Icon(Icons.check_rounded, size: 18),
                      label: const Text('Accept request'),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }
    final progressOnly =
        propertyLocked ||
        const <String>{
          'submitted',
          'awaiting_review',
          'approved',
        }.contains(effectiveStatus.toLowerCase());
    if (progressOnly) {
      // The listing can arrive before the assignment status. Do not report
      // "status unavailable" for an in-flight request: show the matching
      // skeleton until the backend actually answers.
      if (effectiveStatus.isEmpty && loading) {
        return Scaffold(
          backgroundColor: providerCanvas,
          appBar: _progressAppBar,
          body: providerLoadingView(),
        );
      }
      final photos = detail.photos.where(
        (photo) => photo.url.trim().isNotEmpty,
      );
      final photoUrl =
          photos.where((photo) => photo.isPrimary).firstOrNull?.url ??
          listing.imageUrl ??
          photos.firstOrNull?.url;
      return Scaffold(
        backgroundColor: providerCanvas,
        appBar: _progressAppBar,
        body: PropertyVerificationProgressView(
          listing: listing,
          photoUrl: photoUrl,
          status: status.isNotEmpty ? status : (listing.assignmentStatus ?? ''),
          published: listing.isPublished,
          readinessKnown: serverReadinessKnown || _loaded,
          checks: checks,
          checkLabels: labels,
          blockers: submissionBlockers,
          showOutstandingRequirementsCard: false,
          awaitingOwner: ownershipCorrectionReason != null,
          panoramaId: panoramaId,
          ownershipProofStatus: listing.ownershipProofStatus,
          ownershipCorrection: ownershipCorrectionReason,
          declineReason: listing.declineReason,
          milestoneTimes: <int, String?>{
            0: listing.submittedAt ?? listing.requestedAt,
            1: listing.respondedAt,
            2: listing.agentSubmittedAt ?? listing.inspectionUpdatedAt,
          },
          // The Agent may READ the Owner's evidence but never upload, replace
          // or confirm it from this progress view. The existing download
          // method re-checks access on every open.
          ownershipEvidence: OwnershipEvidenceViewData(
            submissionStatus: listing.ownershipSubmissionStatus ?? '',
            verificationStatus: listing.ownershipProofStatus ?? '',
            documentId: ownershipDocuments.isEmpty
                ? ''
                : '${ownershipDocuments.first['document_id'] ?? ''}',
            filename: ownershipDocuments.isEmpty
                ? ''
                : '${ownershipDocuments.first['original_filename'] ?? ''}',
            documentType: ownershipDocuments.isEmpty
                ? ''
                : '${ownershipDocuments.first['document_type'] ?? ''}',
            mimeType: ownershipDocuments.isEmpty
                ? ''
                : '${ownershipDocuments.first['mime_type'] ?? ''}',
            submittedBy: ownershipDocuments.isEmpty
                ? ''
                : '${ownershipDocuments.first['uploaded_by'] ?? ''}',
            submittedAt: ownershipDocuments.isEmpty
                ? ''
                : '${ownershipDocuments.first['uploaded_at'] ?? ''}',
            reason: ownershipCorrectionReason ?? '',
            confirmed: ownershipEvidence?['confirmed'] == true,
          ),
          onViewOwnershipDocument: ownershipDocuments.isEmpty
              ? null
              : () => viewOwnershipDocument(ownershipDocuments.first),
          // Existing panorama component: it mints fresh signed viewing URLs
          // and owns the interactive viewer. Read-only and no capture callback
          // keep a submitted/approved tour viewable but immutable.
          panoramaSection: ProviderPanoramaTourSection(
            propertyId: widget.propertyId,
            title: '360° Property Panorama',
            readOnly: true,
            onStartCapture: null,
            beforeSync: null,
            onSynced: null,
            assignedAgent: (listing.agentName ?? '').trim().isEmpty
                ? null
                : listing.agentName,
          ),
        ),
      );
    }

    // Active, authorized inspections keep the existing editable workflow.
    final canSubmit =
        !busy &&
        !loading &&
        editable &&
        allConfirmed &&
        missingPropertyDetails.isEmpty &&
        submissionBlockers.isEmpty &&
        panoramaId != null;
    final submitLabel = ownershipCorrectionReason != null
        ? 'Awaiting owner correction'
        : status == 'needs_correction'
        ? 'Resubmit to Administrator'
        : 'Submit to Administrator';
    return Scaffold(
      backgroundColor: providerCanvas,
      appBar: _progressAppBar,
      body: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(
          providerGutter,
          12,
          providerGutter,
          24,
        ),
        children: [
          KeyedSubtree(
            key: _overviewKey,
            child: _InspectionOverview(listing: listing, detail: detail),
          ),
          const SizedBox(height: 12),
          _InspectionStatusCard(
            status: status,
            completed: confirmed,
            total: checks.length,
            ready: serverReadinessKnown && submissionBlockers.isEmpty,
            readinessKnown: serverReadinessKnown,
            blockers: submissionBlockers,
            panoramaId: panoramaId,
            awaitingOwner: ownershipCorrectionReason != null,
          ),
          // The administrator's correction reason is the reason this screen is
          // editable again. It belongs above the work, not buried in a card.
          if (status == 'needs_correction' ||
              (listing.correctionNote ?? '').trim().isNotEmpty) ...[
            const SizedBox(height: 12),
            _CorrectionBanner(
              reason: (listing.correctionNote ?? '').trim(),
              requestedAt: listing.correctionAt,
            ),
          ],
          const SizedBox(height: 12),
          _nextActionCard(),
          const SizedBox(height: 20),
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: SitewiseM3.quiet,
              borderRadius: BorderRadius.circular(14),
            ),
            child: const Row(
              children: [
                Icon(
                  Icons.fact_check_outlined,
                  color: SitewiseColors.action,
                  size: 26,
                ),
                SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Verification tasks',
                        style: TextStyle(
                          fontFamily: kFontFamily,
                          fontSize: 18,
                          fontWeight: FontWeight.w800,
                          color: SitewiseM3.ink,
                        ),
                      ),
                      SizedBox(height: 4),
                      Text(
                        'Complete the required checks for this property.',
                        style: TextStyle(color: SitewiseM3.muted, height: 1.4),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          KeyedSubtree(key: _ownershipKey, child: ownershipEvidenceCard()),
          if (editable) ...[
            const SizedBox(height: 12),
            KeyedSubtree(key: _detailsKey, child: propertyDetailsCard()),
          ],
          const SizedBox(height: 12),
          KeyedSubtree(
            key: _checklistKey,
            child: _physicalInspectionSection(context),
          ),
          const SizedBox(height: 12),
          KeyedSubtree(
            key: _panoramaKey,
            child: ProviderPanoramaTourSection(
              key: ValueKey(tourRevision),
              propertyId: widget.propertyId,
              onStartCapture: canUseCapture ? openCapture : null,
              onReviewPending: canReviewPending
                  ? () => openCapture(CaptureIntent.reviewPending)
                  : null,
              onRecapture: canUseCapture
                  ? () => openCapture(CaptureIntent.recapture)
                  : null,
              captureRestrictionReason: canUseCapture
                  ? null
                  : captureRestrictionReason,
              beforeSync: canUseCapture ? () async => canUseCapture : null,
              onSynced: propertyLocked
                  ? null
                  : () => refresh(loadChecklist: false),
              readOnly: propertyLocked,
            ),
          ),
          const SizedBox(height: 20),
          const Text(
            'Supporting information',
            style: TextStyle(
              fontFamily: kFontFamily,
              fontSize: 20,
              fontWeight: FontWeight.w800,
              color: SitewiseM3.ink,
            ),
          ),
          const SizedBox(height: 10),
          _requirementsSummary(),
          const SizedBox(height: 12),
          if (status.isNotEmpty) ...[
            _verificationDisclosure(
              title: 'Verification timeline',
              icon: Icons.timeline_rounded,
              child: InspectionTimeline(
                status: status,
                published: listing.isPublished,
                compact: true,
              ),
            ),
            const SizedBox(height: 12),
          ],
          _InspectionOverview(
            listing: listing,
            detail: detail,
            detailsOnly: true,
          ),
          const SizedBox(height: 12),
          _accessCard(),
        ],
      ),
      bottomNavigationBar: progressOnly
          ? null
          : SafeArea(
              top: false,
              child: Container(
                decoration: const BoxDecoration(
                  color: SitewiseM3.surface,
                  border: Border(top: BorderSide(color: SitewiseM3.line)),
                ),
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 10),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _verificationActionPair(
                      OutlinedButton.icon(
                        onPressed: busy || loading || !editable
                            ? null
                            : () => save(),
                        style: _verificationOutlineStyle(),
                        icon: const Icon(Icons.save_outlined, size: 18),
                        label: const Text(
                          'Save Draft',
                          textAlign: TextAlign.center,
                        ),
                      ),
                      OutlinedButton.icon(
                        onPressed: busy || loading ? null : previewSummary,
                        style: _verificationOutlineStyle(),
                        icon: const Icon(Icons.visibility_outlined, size: 18),
                        label: const Text(
                          'Review',
                          textAlign: TextAlign.center,
                        ),
                      ),
                      minPairWidth: 270,
                    ),
                    const SizedBox(height: 8),
                    FilledButton.icon(
                      onPressed: canSubmit ? submitInspection : null,
                      style: _verificationFilledStyle(),
                      icon: Icon(
                        canSubmit
                            ? Icons.send_outlined
                            : Icons.lock_outline_rounded,
                        size: 20,
                      ),
                      label: Text(submitLabel, textAlign: TextAlign.center),
                    ),
                  ],
                ),
              ),
            ),
    );
  }

  /// Collapsible physical-inspection section. The summary stays visible while
  /// the four-check form is hidden until it is needed; the Next Action control
  /// expands this same section through its GlobalKey.
  Widget _physicalInspectionSection(BuildContext context) {
    final outstanding = checks.entries
        .where((entry) => !entry.value)
        .map((entry) => labels[entry.key]!)
        .join(', ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        InkWell(
          onTap: () => setState(() => _checksExpanded = !_checksExpanded),
          borderRadius: BorderRadius.circular(14),
          child: Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: SitewiseM3.quiet,
              border: Border.all(color: SitewiseM3.line),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Row(
              children: [
                const Icon(
                  Icons.fact_check_outlined,
                  color: SitewiseColors.action,
                  size: 22,
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Physical inspection checklist',
                        style: TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w800,
                          color: SitewiseM3.ink,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        outstanding.isEmpty
                            ? '$confirmed of ${checks.length} checks confirmed'
                            : '$confirmed of ${checks.length} confirmed · $outstanding outstanding',
                        style: const TextStyle(
                          fontSize: 12,
                          color: SitewiseM3.muted,
                        ),
                      ),
                    ],
                  ),
                ),
                Icon(
                  _checksExpanded
                      ? Icons.expand_less_rounded
                      : Icons.expand_more_rounded,
                  color: SitewiseColors.action,
                  size: 20,
                ),
              ],
            ),
          ),
        ),
        if (_checksExpanded) ...[
          const SizedBox(height: 12),
          checklist(context),
        ],
      ],
    );
  }

  /// Two equal-width actions on wide screens; stacked, full-width actions on
  /// narrow phones so neither label is truncated.
  Widget _verificationActionPair(
    Widget first,
    Widget second, {
    double minPairWidth = 240,
  }) => LayoutBuilder(
    builder: (context, constraints) {
      if (constraints.maxWidth < minPairWidth * 2 + 8) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[first, const SizedBox(height: 8), second],
        );
      }
      return Row(
        children: <Widget>[
          Expanded(child: first),
          const SizedBox(width: 8),
          Expanded(child: second),
        ],
      );
    },
  );

  ButtonStyle _verificationFilledStyle() => FilledButton.styleFrom(
    minimumSize: const Size(0, 52),
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
    backgroundColor: SitewiseColors.action,
    foregroundColor: Colors.white,
    disabledBackgroundColor: SitewiseM3.line,
    disabledForegroundColor: SitewiseM3.muted,
    textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
  );

  ButtonStyle _verificationOutlineStyle() => OutlinedButton.styleFrom(
    minimumSize: const Size(0, 48),
    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
    foregroundColor: SitewiseColors.action,
    side: const BorderSide(color: SitewiseM3.line),
    textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
  );

  Widget _verificationDisclosure({
    required String title,
    required IconData icon,
    required Widget child,
  }) => Container(
    decoration: BoxDecoration(
      color: SitewiseM3.surface,
      border: Border.all(color: SitewiseM3.line),
      borderRadius: BorderRadius.circular(16),
    ),
    child: ExpansionTile(
      tilePadding: const EdgeInsets.symmetric(horizontal: 14),
      childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
      shape: const RoundedRectangleBorder(),
      collapsedShape: const RoundedRectangleBorder(),
      leading: Icon(icon, color: SitewiseColors.action, size: 22),
      title: Text(
        title,
        style: const TextStyle(
          fontSize: 16,
          fontWeight: FontWeight.w700,
          color: SitewiseM3.ink,
        ),
      ),
      children: [child],
    ),
  );

  /// The title and address already appear in [_InspectionOverview]; repeating
  /// them here showed the same facts twice on one screen. This card now
  /// carries only the action that changes them.
  Widget propertyDetailsCard() => ProviderCard(
    title: 'Property details',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text(
          'Update the listing facts this verification depends on. Saved '
          'verification evidence is kept.',
          style: TextStyle(fontSize: 14, height: 1.4, color: SitewiseM3.muted),
        ),
        const SizedBox(height: 12),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton.icon(
            onPressed: busy || loading || !editable ? null : editProperty,
            icon: const Icon(Icons.edit_outlined, size: 18),
            label: const Text('Edit property'),
          ),
        ),
      ],
    ),
  );

  Widget ownershipEvidenceCard() => ProviderCard(
    title: 'Ownership evidence',
    child: !ownershipDocumentsLoaded
        ? const Text('Ownership evidence status is not available yet.')
        : ownershipDocuments.isEmpty
        ? const Text('No ownership document is available for this request.')
        : Column(
            children: [
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  ownershipCorrectionReason != null
                      ? 'Awaiting Owner Correction: $ownershipCorrectionReason'
                      : ownershipEvidence?['confirmed'] == true
                      ? 'Reviewed and confirmed by you. Confirmation is tied to this exact document.'
                      : 'Not yet reviewed — confirm the current document before submitting.',
                  style: TextStyle(
                    color: ownershipCorrectionReason != null
                        ? SitewiseColors.danger
                        : SitewiseM3.muted,
                  ),
                ),
              ),
              const SizedBox(height: 8),
              if (editable &&
                  ownershipDocuments.isNotEmpty &&
                  ownershipCorrectionReason == null)
                Row(
                  children: [
                    Expanded(
                      child: FilledButton.tonal(
                        onPressed: busy ? null : confirmOwnershipEvidence,
                        child: const Text('Confirm Ownership Evidence'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: OutlinedButton(
                        onPressed: busy ? null : requestOwnershipCorrection,
                        child: const Text('Request Ownership Correction'),
                      ),
                    ),
                  ],
                ),
              const SizedBox(height: 8),
              for (final document in ownershipDocuments)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(Icons.description_outlined),
                  title: Text(
                    document['original_filename']?.toString() ??
                        'Ownership document',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    document['mime_type']?.toString() ?? 'Document',
                  ),
                  trailing: IconButton(
                    tooltip: 'View ownership evidence',
                    onPressed:
                        openingOwnershipDocuments.contains(
                          document['document_id']?.toString(),
                        )
                        ? null
                        : () => viewOwnershipDocument(document),
                    icon:
                        openingOwnershipDocuments.contains(
                          document['document_id']?.toString(),
                        )
                        ? const SizedBox.square(
                            dimension: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.open_in_new),
                  ),
                ),
            ],
          ),
  );

  /// One requirement summary — the screen's ONLY progress indicator.
  ///
  /// The previous build rendered four competing indicators (a stepper, a status
  /// card with a count, this six-row list with a bar, and the checklist's own
  /// bar) and computed two of the six rows from local state, so an unknown
  /// server state or an empty pre-load list read as "complete". Every row here
  /// is now read from the backend's readiness verdict and can say
  /// Unknown / Blocked / Processing as well as Complete or Incomplete.

  /// Practical access guidance, kept strictly separate from recorded workflow
  /// state.
  ///
  /// Accepting an assignment establishes responsibility for the inspection —
  /// not that the Agent has visited, been given access, or entered. SiteWise
  /// records no access-confirmation step, so this card says how to arrange a
  /// legitimate visit and states plainly that no confirmation is stored. It
  /// never blocks a valid inspection, and it never claims access was granted.
  Widget _accessCard() {
    if (status != 'requested' &&
        status != 'accepted' &&
        status != 'needs_correction') {
      return const SizedBox.shrink();
    }
    final owner = widget.inspectionDetail?.owner;
    final name = owner?.displayName ?? '';
    final email = (owner?.email ?? '').trim();
    return ProviderCard(
      title: 'Property access',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (name.isEmpty)
            const Text(
              'The Owner is not named in this record.',
              style: TextStyle(fontSize: 13, color: SitewiseM3.muted),
            )
          else
            Text(
              'Owner: $name${email.isEmpty ? '' : ' · $email'}',
              style: const TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w600,
                color: SitewiseM3.ink,
              ),
            ),
          const SizedBox(height: 6),
          const Text(
            'Arrange the visit with the Owner. The Owner does not have to be '
            'present throughout, but access must be authorised before you '
            'inspect.',
            style: TextStyle(
              fontSize: 13,
              height: 1.45,
              color: SitewiseM3.muted,
            ),
          ),
          const SizedBox(height: 6),
          const Text(
            'SiteWise does not record an access confirmation, so this screen '
            'never reports access as confirmed.',
            style: TextStyle(
              fontSize: 11.5,
              height: 1.4,
              color: SitewiseM3.muted,
            ),
          ),
        ],
      ),
    );
  }

  Widget _requirementsSummary() {
    final items = _requirements();
    final done = items
        .where((item) => item.$2 == _RequirementState.complete)
        .length;
    final pending = items
        .where((item) => item.$2 == _RequirementState.unknown)
        .length;
    final summary = !serverReadinessKnown
        ? 'Checking the server readiness report…'
        : pending > 0
        ? '$done of ${items.length} requirements confirmed · $pending unknown'
        : '$done of ${items.length} requirements complete';
    return ProviderCard(
      title: 'Verification requirements',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(summary),
          const SizedBox(height: 8),
          for (final (label, state, note) in items)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    _requirementIcon(state),
                    size: 18,
                    color: _requirementColor(state),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          label,
                          style: const TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: SitewiseM3.ink,
                          ),
                        ),
                        if (note != null)
                          Text(
                            note,
                            style: const TextStyle(
                              fontSize: 12,
                              color: SitewiseM3.muted,
                            ),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    _requirementLabel(state),
                    style: TextStyle(
                      fontSize: 11.5,
                      fontWeight: FontWeight.w800,
                      color: _requirementColor(state),
                    ),
                  ),
                ],
              ),
            ),
          if (!saved && editable)
            const Padding(
              padding: EdgeInsets.only(top: 4),
              child: Text(
                'Local checklist changes are not saved evidence until you save.',
                style: TextStyle(fontSize: 11.5, color: SitewiseM3.muted),
              ),
            ),
        ],
      ),
    );
  }

  /// The six requirement groups the workflow already defines, each with the
  /// state the records support.
  List<(String, _RequirementState, String?)> _requirements() {
    final data = readiness;
    final unknown = data == null;
    final missingFields = _strings(data?['missing_property_fields']);
    final missingChecks = _strings(data?['missing_inspection_checks']);
    final running = _strings(data?['enrichment_running']);
    final evidence = data?['ownership_evidence'];
    final evidenceMap = evidence is Map ? evidence : const {};
    final correctionRequested = evidenceMap['correction_requested'];
    final evidenceConfirmed = evidenceMap['confirmed'] == true;
    final proofUploaded = data?['ownership_proof_uploaded'] == true;
    final photo = data?['primary_photo_available'] == true;
    final panorama = data?['panorama_confirmed'] == true;

    _RequirementState state(bool complete, {String? note}) => unknown
        ? _RequirementState.unknown
        : complete
        ? _RequirementState.complete
        : _RequirementState.incomplete;

    return [
      (
        'Ownership evidence',
        unknown
            ? _RequirementState.unknown
            : correctionRequested != null
            ? _RequirementState.blocked
            : evidenceConfirmed
            ? _RequirementState.complete
            : _RequirementState.incomplete,
        correctionRequested != null
            ? 'Correction requested from the Owner'
            : !proofUploaded
            ? 'No readable proof uploaded yet'
            : evidenceConfirmed
            ? null
            : 'Uploaded — your review is still required',
      ),
      (
        'Property information',
        state(missingFields.isEmpty),
        unknown || missingFields.isEmpty
            ? null
            : 'Missing ${missingFields.join(', ')}',
      ),
      (
        'Address and location',
        unknown
            ? _RequirementState.unknown
            : running.isNotEmpty
            ? _RequirementState.processing
            : _RequirementState.complete,
        unknown
            ? 'Readiness not reported by the server'
            : running.isNotEmpty
            ? 'Geospatial processing: ${running.join(', ')}'
            : null,
      ),
      (
        'Physical property inspection',
        state(missingChecks.isEmpty),
        unknown || missingChecks.isEmpty
            ? null
            : '${missingChecks.length} of ${checks.length} checks not saved',
      ),
      (
        'Property photographs',
        state(photo),
        unknown || photo ? null : 'A primary photograph is required',
      ),
      (
        '360° panorama',
        state(panorama),
        unknown || panorama ? null : 'No server-confirmed tour yet',
      ),
    ];
  }

  static List<String> _strings(Object? value) => value is List
      ? [
          for (final item in value)
            if ('${item ?? ''}'.trim().isNotEmpty) '$item'.trim(),
        ]
      : const [];

  String _requirementLabel(_RequirementState state) => switch (state) {
    _RequirementState.complete => 'Complete',
    _RequirementState.incomplete => 'Incomplete',
    _RequirementState.unknown => 'Unknown',
    _RequirementState.blocked => 'Blocked',
    _RequirementState.processing => 'Processing',
  };

  IconData _requirementIcon(_RequirementState state) => switch (state) {
    _RequirementState.complete => Icons.check_circle,
    _RequirementState.incomplete => Icons.radio_button_unchecked,
    _RequirementState.unknown => Icons.help_outline_rounded,
    _RequirementState.blocked => Icons.block,
    _RequirementState.processing => Icons.autorenew_rounded,
  };

  Color _requirementColor(_RequirementState state) => switch (state) {
    _RequirementState.complete => SitewiseColors.success,
    _RequirementState.incomplete => SitewiseM3.muted,
    _RequirementState.unknown => SitewiseM3.muted,
    _RequirementState.blocked => SitewiseColors.danger,
    _RequirementState.processing => SitewiseColors.action,
  };

  void _focus(GlobalKey key) {
    if (!mounted) return;
    if (key == _checklistKey && !_checksExpanded) {
      // The checklist is collapsed by default. Expand it first, then scroll
      // after the new body has been laid out so the target has its final size.
      setState(() => _checksExpanded = true);
      WidgetsBinding.instance.addPostFrameCallback((_) => _focus(key));
      return;
    }
    final target = key.currentContext;
    if (target == null) return;
    Scrollable.ensureVisible(
      target,
      duration: const Duration(milliseconds: 280),
      alignment: 0.05,
    );
  }

  /// The single recommended next action, derived from the backend's blockers.
  ///
  /// It only ever focuses an existing section. It never starts the camera,
  /// submits the inspection, or confirms ownership evidence.
  (String, IconData, GlobalKey?, VoidCallback?) _nextAction() {
    if (!serverReadinessKnown) {
      return (
        'Readiness not reported by the server',
        Icons.help_outline_rounded,
        null,
        null,
      );
    }
    final blocker = submissionBlockers.isEmpty
        ? null
        : submissionBlockers.first;
    if (blocker == null) {
      if (status == 'submitted') {
        return (
          'Submitted · awaiting administrator review',
          Icons.hourglass_top_rounded,
          null,
          null,
        );
      }
      return (
        'Review and submit the verification',
        Icons.fact_check_outlined,
        null,
        previewSummary,
      );
    }
    final text = blocker.toLowerCase();
    if (text.contains('ownership')) {
      return (
        'Review Ownership Evidence',
        Icons.verified_user_outlined,
        _ownershipKey,
        null,
      );
    }
    if (text.contains('property details')) {
      return (
        'Complete Property Details',
        Icons.edit_note_outlined,
        _detailsKey,
        null,
      );
    }
    if (text.contains('inspection checks')) {
      return (
        'Complete Verification Checklist',
        Icons.checklist_rounded,
        _checklistKey,
        null,
      );
    }
    if (text.contains('photograph')) {
      return (
        'Review Property Photographs',
        Icons.photo_camera_outlined,
        _overviewKey,
        null,
      );
    }
    if (text.contains('360')) {
      return (
        'Capture 360° Tour',
        Icons.threesixty_rounded,
        _panoramaKey,
        null,
      );
    }
    if (text.contains('geospatial')) {
      return (
        'View Processing Status',
        Icons.autorenew_outlined,
        _panoramaKey,
        null,
      );
    }
    if (text.contains('accepted')) {
      return (
        'Accept or decline the request',
        Icons.mark_email_unread_outlined,
        _checklistKey,
        null,
      );
    }
    return (
      'Resolve the outstanding requirement',
      Icons.report_problem_outlined,
      null,
      null,
    );
  }

  /// One clear recommended action above the requirement summary.
  Widget _nextActionCard() {
    final (label, icon, key, tap) = _nextAction();
    final onPressed = tap ?? (key == null ? null : () => _focus(key));
    return Container(
      decoration: BoxDecoration(
        color: SitewiseM3.quietStrong,
        border: Border.all(color: SitewiseM3.line),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onPressed,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(
              children: [
                Icon(icon, color: SitewiseColors.action, size: 24),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Next action',
                        style: TextStyle(
                          fontSize: 14,
                          color: SitewiseColors.action,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        label,
                        style: const TextStyle(
                          fontSize: 16,
                          color: SitewiseM3.ink,
                          fontWeight: FontWeight.w700,
                          height: 1.3,
                        ),
                      ),
                    ],
                  ),
                ),
                if (onPressed != null) ...[
                  const SizedBox(width: 8),
                  const Icon(
                    Icons.arrow_forward_rounded,
                    color: SitewiseColors.action,
                    size: 22,
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget checklist(BuildContext context) => ProviderCard(
    title: standalone
        ? 'Physical inspection checklist'
        : 'Property verification',
    child: loading
        ? const Center(child: CircularProgressIndicator())
        : Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                standalone && editable
                    ? 'Confirm the four physical checks'
                    : 'Request: ${status.replaceAll('_', ' ')}',
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                ),
              ),
              if (error != null) ...[
                const SizedBox(height: 8),
                Text(
                  error!,
                  style: const TextStyle(color: SitewiseColors.danger),
                ),
                const SizedBox(height: 8),
                Align(
                  alignment: Alignment.centerLeft,
                  child: OutlinedButton.icon(
                    onPressed: busy ? null : () => refresh(),
                    icon: const Icon(Icons.refresh_rounded, size: 16),
                    label: const Text('Retry'),
                  ),
                ),
                const Text(
                  'Previously saved checks are left intact. A failed lookup '
                  'is never shown as an unchecked or confirmed result.',
                  style: TextStyle(fontSize: 12, color: SitewiseColors.muted),
                ),
              ],
              if (status == 'requested') ...[
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: busy ? null : accept,
                  icon: const Icon(Icons.check),
                  label: const Text('Accept request'),
                ),
                OutlinedButton(
                  onPressed: busy ? null : decline,
                  child: const Text('Decline request'),
                ),
              ],
              if (editable) ...[
                // SITEWISE_AGENT_OWNERSHIP_HINT_V4
                if (serverReadinessKnown && submissionBlockers.isNotEmpty) ...[
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: SitewiseM3.paper,
                      border: Border.all(color: SitewiseM3.line),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Before sending to Admin',
                          style: TextStyle(fontWeight: FontWeight.w800),
                        ),
                        const SizedBox(height: 6),
                        for (final reason in submissionBlockers)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 5),
                            child: Text(
                              '• $reason',
                              style: const TextStyle(color: SitewiseM3.muted),
                            ),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 10),
                ],
                if (missingPropertyDetails.isNotEmpty) ...[
                  Text(
                    'Complete the missing property details before submitting: '
                    '${missingPropertyDetails.join(', ')}.',
                    style: const TextStyle(color: SitewiseColors.danger),
                  ),
                  const SizedBox(height: 6),
                  const Text('Use Edit property above to update them.'),
                ],
                const SizedBox(height: 12),
                // The single requirement summary above owns overall progress.
                // This line reports only what the four checkboxes hold locally,
                // and says so, because a tick is not saved evidence yet.
                Text(
                  saved
                      ? '$confirmed of ${checks.length} checks saved'
                      : '$confirmed of ${checks.length} checks ticked · not saved',
                  style: TextStyle(
                    fontWeight: FontWeight.w700,
                    color: saved && allConfirmed
                        ? SitewiseColors.success
                        : SitewiseM3.muted,
                  ),
                ),
                // SITEWISE_AGENT_COMPACT_UI_V1: dense, 48dp-accessible
                // check rows, without changing the four backend field names.
                for (final entry in checks.entries)
                  Container(
                    decoration: const BoxDecoration(
                      border: Border(
                        bottom: BorderSide(color: SitewiseM3.line),
                      ),
                    ),
                    child: CheckboxListTile(
                      dense: true,
                      visualDensity: VisualDensity.compact,
                      controlAffinity: ListTileControlAffinity.leading,
                      contentPadding: EdgeInsets.zero,
                      activeColor: SitewiseColors.action,
                      value: entry.value,
                      onChanged: busy || !editable
                          ? null
                          : (value) {
                              // Local dirty state only; no shared invalidation
                              // until save() receives a successful response.
                              setState(() {
                                checks[entry.key] = value ?? false;
                                saved = false;
                              });
                            },
                      title: Text(
                        labels[entry.key]!,
                        style: const TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w700,
                          color: SitewiseM3.ink,
                        ),
                      ),
                      subtitle: Text(
                        reference(entry.key),
                        style: const TextStyle(
                          fontSize: 12,
                          height: 1.3,
                          color: SitewiseM3.muted,
                        ),
                      ),
                    ),
                  ),
                ExpansionTile(
                  tilePadding: EdgeInsets.zero,
                  title: const Text('Add verification notes (optional)'),
                  children: [
                    optionalInput(note, 'Condition or other findings'),
                    optionalInput(
                      floorArea,
                      'Observed floor area (sq ft, optional)',
                      numeric: true,
                    ),
                    optionalInput(parkingNotes, 'Parking notes'),
                    optionalInput(accessNotes, 'Entrance and access notes'),
                  ],
                ),
                TextButton(
                  onPressed: busy ? null : reportDiscrepancy,
                  child: const Text('Report a discrepancy'),
                ),
                if (!standalone)
                  OutlinedButton(
                    onPressed: busy || saved ? null : save,
                    child: Text(saved ? 'Checklist saved' : 'Save checklist'),
                  ),
                if (standalone && panoramaId == null)
                  const Text('A synced 360° tour is required to submit.'),
                if (!allConfirmed)
                  Text(
                    'Still to confirm: ${checks.entries.where((entry) => !entry.value).map((entry) => labels[entry.key]).join(', ')}.',
                    style: const TextStyle(color: SitewiseColors.muted),
                  ),
              ],
              if (!editable &&
                  (status == 'submitted' || status == 'approved') &&
                  saved &&
                  error == null) ...[
                const SizedBox(height: 12),
                const Text(
                  'Saved physical inspection checks',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                for (final entry in checks.entries)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      entry.value
                          ? Icons.check_circle_outline
                          : Icons.radio_button_unchecked,
                      color: entry.value
                          ? SitewiseColors.success
                          : SitewiseM3.muted,
                    ),
                    title: Text(labels[entry.key]!),
                    subtitle: Text(entry.value ? 'Confirmed' : 'Not confirmed'),
                  ),
                if ([
                  note.text,
                  floorArea.text,
                  parkingNotes.text,
                  accessNotes.text,
                ].any((value) => value.trim().isNotEmpty)) ...[
                  const Divider(),
                  const Text(
                    'Recorded verification notes',
                    style: TextStyle(fontWeight: FontWeight.w700),
                  ),
                  for (final entry in <(String, String)>[
                    ('Condition or other findings', note.text),
                    ('Observed floor area (sq ft)', floorArea.text),
                    ('Parking notes', parkingNotes.text),
                    ('Entrance and access notes', accessNotes.text),
                  ])
                    if (entry.$2.trim().isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              entry.$1,
                              style: const TextStyle(
                                fontSize: 14,
                                color: SitewiseM3.muted,
                              ),
                            ),
                            Text(
                              entry.$2,
                              style: const TextStyle(
                                fontSize: 15,
                                color: SitewiseM3.ink,
                              ),
                            ),
                          ],
                        ),
                      ),
                ],
              ],
              if (status == 'submitted')
                const Text(
                  'Submitted for Admin review. Property details and verification evidence are locked.',
                ),
              if (status == 'declined')
                const Text('Request declined; Owner can reassign.'),
            ],
          ),
  );
}

// The loading silhouette lives in PropertyVerificationProgressSkeleton so the
// Agent and Owner progress destinations cannot drift apart while data loads.

class _InspectionStatusCard extends StatelessWidget {
  const _InspectionStatusCard({
    required this.status,
    required this.completed,
    required this.total,
    required this.ready,
    required this.blockers,
    required this.panoramaId,
    this.readinessKnown = false,
    this.awaitingOwner = false,
  });
  final String status;
  final bool awaitingOwner;
  final int completed;
  final int total;
  final bool ready;
  final bool readinessKnown;
  final List<String> blockers;
  final String? panoramaId;

  @override
  Widget build(BuildContext context) {
    // An empty status means the request has not answered yet. It is NOT a
    // failed verification, and an unread readiness report is NOT zero checks.
    final loading = status.isEmpty;
    final label = loading
        ? 'Loading verification status'
        : awaitingOwner
        ? 'Awaiting Owner Correction'
        : switch (status) {
            'requested' => 'Awaiting Verification',
            'submitted' => 'Awaiting Administrator Review',
            'needs_correction' => 'Corrections Required',
            'accepted' =>
              ready ? 'Ready for Submission' : 'Verification in Progress',
            _ => 'Verification status unavailable',
          };
    final historical = status == 'submitted';
    final known = !loading && readinessKnown;
    final good = ready && known && !awaitingOwner;
    final needsAttention = awaitingOwner || status == 'needs_correction';
    final tone = good
        ? SitewiseM3.green
        : needsAttention
        ? SitewiseM3.amber
        : SitewiseColors.action;
    final wash = good
        ? SitewiseM3.greenWash
        : needsAttention
        ? SitewiseM3.amberWash
        : SitewiseM3.quiet;
    final progress = total > 0
        ? (completed / total).clamp(0.0, 1.0).toDouble()
        : 0.0;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: SitewiseM3.surface,
        border: Border.all(color: SitewiseM3.line),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(9),
                decoration: BoxDecoration(
                  color: wash,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Icon(
                  good
                      ? Icons.check_circle_outline_rounded
                      : needsAttention
                      ? Icons.error_outline_rounded
                      : Icons.fact_check_outlined,
                  color: tone,
                  size: 22,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  label,
                  style: TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 18,
                    fontWeight: FontWeight.w800,
                    color: tone,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          if (!known)
            Text(
              loading
                  ? 'Checking verification status…'
                  : 'Check results are not available yet.',
              style: const TextStyle(fontSize: 16, color: SitewiseM3.ink),
            )
          else ...[
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Verification checks',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w600,
                      color: SitewiseM3.ink,
                    ),
                  ),
                ),
                Text(
                  '$completed / $total',
                  style: const TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    color: SitewiseM3.ink,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            ClipRRect(
              borderRadius: BorderRadius.circular(5),
              child: LinearProgressIndicator(
                value: progress,
                minHeight: 8,
                backgroundColor: SitewiseM3.line,
                color: good ? SitewiseM3.green : SitewiseColors.action,
                semanticsLabel: 'Verification checks completed',
                semanticsValue: '$completed of $total',
              ),
            ),
          ],
          if (panoramaId != null) ...[
            const SizedBox(height: 12),
            const Row(
              children: [
                Icon(
                  Icons.check_circle_outline_rounded,
                  color: SitewiseM3.green,
                  size: 20,
                ),
                SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Confirmed 360° panorama available',
                    style: TextStyle(
                      fontSize: 16,
                      color: SitewiseM3.green,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
          ],
          if (!loading && blockers.isNotEmpty) ...[
            const SizedBox(height: 12),
            Container(
              decoration: BoxDecoration(
                color: SitewiseM3.amberWash,
                borderRadius: BorderRadius.circular(12),
              ),
              child: ExpansionTile(
                tilePadding: const EdgeInsets.symmetric(horizontal: 12),
                childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
                shape: const RoundedRectangleBorder(),
                collapsedShape: const RoundedRectangleBorder(),
                iconColor: SitewiseM3.amber,
                collapsedIconColor: SitewiseM3.amber,
                leading: const Icon(
                  Icons.info_outline_rounded,
                  color: SitewiseM3.amber,
                  size: 20,
                ),
                title: Text(
                  historical
                      ? 'Requirements before submission'
                      : '${blockers.length} outstanding ${blockers.length == 1 ? 'requirement' : 'requirements'}',
                  style: const TextStyle(
                    fontSize: 16,
                    color: SitewiseM3.ink,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                children: [
                  for (final blocker in blockers)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Padding(
                            padding: EdgeInsets.only(top: 3),
                            child: Icon(
                              Icons.circle_outlined,
                              color: SitewiseM3.amber,
                              size: 15,
                            ),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              blocker,
                              style: const TextStyle(
                                fontSize: 16,
                                height: 1.4,
                                color: SitewiseM3.ink,
                              ),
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
      ),
    );
  }
}

/// The administrator's correction reason, shown above the work it re-opened.
class _CorrectionBanner extends StatelessWidget {
  const _CorrectionBanner({required this.reason, this.requestedAt});

  final String reason;
  final String? requestedAt;

  @override
  Widget build(BuildContext context) {
    final parsed = requestedAt == null ? null : DateTime.tryParse(requestedAt!);
    final date = parsed == null
        ? null
        : '${parsed.day}/${parsed.month}/${parsed.year}';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: SitewiseM3.amberWash,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: SitewiseM3.amber.withValues(alpha: 0.35)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(
            Icons.error_outline_rounded,
            color: SitewiseM3.amber,
            size: 22,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Corrections required',
                  style: TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: SitewiseM3.ink,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  reason.isEmpty
                      ? 'An administrator requires corrections before this '
                            'submission can be approved.'
                      : reason,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 15,
                    height: 1.45,
                    color: SitewiseM3.ink,
                  ),
                ),
                if (date != null) ...[
                  const SizedBox(height: 6),
                  Text(
                    'Requested $date',
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 13,
                      color: SitewiseM3.muted,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _InspectionOverview extends StatelessWidget {
  const _InspectionOverview({
    required this.listing,
    required this.detail,
    this.detailsOnly = false,
  });

  final ProviderListing listing;
  final AgentListingDetail detail;
  final bool detailsOnly;

  @override
  Widget build(BuildContext context) {
    if (detailsOnly) return _information(context);
    final photos = detail.photos.where((photo) => photo.url.trim().isNotEmpty);
    final photoUrl =
        photos.where((photo) => photo.isPrimary).firstOrNull?.url ??
        listing.imageUrl ??
        photos.firstOrNull?.url;
    const placeholder = ColoredBox(
      color: SitewiseM3.paper,
      child: Center(child: Icon(Icons.storefront_outlined)),
    );
    return _surface(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          SizedBox(
            width: 72,
            height: 84,
            child: ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: photoUrl == null || photoUrl.trim().isEmpty
                  ? placeholder
                  : Image.network(
                      photoUrl,
                      fit: BoxFit.cover,
                      errorBuilder: (_, _, _) => placeholder,
                    ),
            ),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  listing.displayTitle,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 18,
                    height: 1.3,
                    fontWeight: FontWeight.w800,
                    color: SitewiseM3.ink,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  listing.address.trim().isEmpty
                      ? 'Address not provided'
                      : listing.address,
                  style: const TextStyle(
                    fontSize: 14,
                    height: 1.4,
                    color: SitewiseM3.muted,
                  ),
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if ((listing.propertyType ?? '').trim().isNotEmpty)
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 5,
                        ),
                        decoration: BoxDecoration(
                          color: const Color(0xFFEFF6FF),
                          borderRadius: BorderRadius.circular(999),
                        ),
                        child: Text(
                          listing.propertyType!,
                          style: const TextStyle(
                            fontSize: 14,
                            color: SitewiseColors.action,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    Text(
                      listing.sizeDisplay,
                      style: const TextStyle(
                        fontSize: 14,
                        color: SitewiseM3.ink,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Text(
                  listing.rentDisplay,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 19,
                    fontWeight: FontWeight.w800,
                    color: SitewiseColors.action,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _information(BuildContext context) {
    final assignment = detail.assignment.raw;
    final facts = detail.facts;
    final assignedAt = DateTime.tryParse(
      '${assignment['requested_at'] ?? assignment['created_at'] ?? ''}',
    );
    final ownerName = detail.owner?.displayName.trim() ?? '';
    final rows = <(String, String, IconData)>[
      (
        'Property type',
        listing.propertyType ?? 'Not provided',
        Icons.storefront_outlined,
      ),
      ('Built-up area', listing.sizeDisplay, Icons.square_foot_rounded),
      ('Monthly rental', listing.rentDisplay, Icons.payments_outlined),
      (
        'Floor level',
        facts?.floorDescription ?? 'Not provided',
        Icons.layers_outlined,
      ),
      (
        'Unit position',
        facts?.unitPosition ?? 'Not provided',
        Icons.crop_free_rounded,
      ),
      (
        'Frontage',
        facts?.frontageFt == null
            ? 'Not provided'
            : '${facts!.frontageFt!.toStringAsFixed(1)} ft',
        Icons.straighten_rounded,
      ),
      ('Furnishing', facts?.furnishing ?? 'Not provided', Icons.chair_outlined),
      (
        'Owner-declared parking',
        facts?.hasParking == null
            ? 'Not sure'
            : facts!.hasParking!
            ? 'Available'
            : 'Not available',
        Icons.local_parking_rounded,
      ),
      (
        'Availability (owner-provided)',
        facts?.availability ?? 'Not provided',
        Icons.event_available_outlined,
      ),
      (
        'Minimum rental period (owner-provided)',
        facts?.leaseDurationNegotiable == true
            ? 'Negotiable'
            : facts?.leaseDurationMonths == null
            ? 'Not provided'
            : '${facts!.leaseDurationMonths} months',
        Icons.calendar_month_outlined,
      ),
      (
        'Rental deposit (owner-provided)',
        facts?.rentalDepositMyr == null
            ? 'Not provided'
            : 'RM ${facts!.rentalDepositMyr!.toStringAsFixed(2)}',
        Icons.account_balance_wallet_outlined,
      ),
      (
        'Landlord F&B permission (owner-provided)',
        facts?.landlordFnbPermission ?? 'Not provided',
        Icons.restaurant_rounded,
      ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _surface(
          child: Theme(
            data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              initiallyExpanded: false,
              tilePadding: EdgeInsets.zero,
              childrenPadding: EdgeInsets.zero,
              title: const Text(
                'Property information',
                style: TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  color: SitewiseM3.ink,
                ),
              ),
              children: [for (final row in rows) _fact(row.$1, row.$2, row.$3)],
            ),
          ),
        ),
        const SizedBox(height: 12),
        _surface(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'Assignment information',
                style: TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  color: SitewiseM3.ink,
                ),
              ),
              const SizedBox(height: 8),
              _fact(
                'Owner',
                ownerName.isEmpty ? 'Not recorded' : ownerName,
                Icons.person_outline_rounded,
              ),
              _fact(
                'Assigned on',
                assignedAt == null
                    ? 'Not recorded'
                    : MaterialLocalizations.of(
                        context,
                      ).formatMediumDate(assignedAt.toLocal()),
                Icons.calendar_today_outlined,
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _surface({required Widget child}) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: SitewiseM3.surface,
      borderRadius: BorderRadius.circular(16),
      border: Border.all(color: SitewiseM3.line),
    ),
    child: child,
  );

  Widget _fact(String label, String value, IconData icon) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 32,
              height: 32,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: const Color(0xFFEFF6FF),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(icon, size: 19, color: SitewiseColors.action),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final labelText = Text(
                    label,
                    style: const TextStyle(
                      fontSize: 14,
                      height: 1.4,
                      color: SitewiseM3.muted,
                    ),
                  );
                  final valueText = Text(
                    value,
                    style: const TextStyle(
                      fontSize: 15,
                      height: 1.35,
                      fontWeight: FontWeight.w700,
                      color: SitewiseM3.ink,
                    ),
                  );
                  if (constraints.maxWidth < 220 ||
                      MediaQuery.textScalerOf(context).scale(15) > 19) {
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        labelText,
                        const SizedBox(height: 3),
                        valueText,
                      ],
                    );
                  }
                  return Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(flex: 5, child: labelText),
                      const SizedBox(width: 12),
                      Expanded(
                        flex: 4,
                        child: Align(
                          alignment: Alignment.centerRight,
                          child: valueText,
                        ),
                      ),
                    ],
                  );
                },
              ),
            ),
          ],
        ),
      ),
      const Divider(height: 1, color: Color(0xFFF1F5F9)),
    ],
  );
}

class _DiscrepancyDialog extends StatefulWidget {
  const _DiscrepancyDialog(this.labels);
  final Map<String, String> labels;

  @override
  State<_DiscrepancyDialog> createState() => _DiscrepancyDialogState();
}

class _DiscrepancyDialogState extends State<_DiscrepancyDialog> {
  String? item;
  String detail = '';

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Report a discrepancy'),
    content: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text('Save your finding in the draft and reopen this check.'),
          DropdownButton<String>(
            isExpanded: true,
            value: item,
            hint: const Text('Choose a check'),
            items: widget.labels.entries
                .map(
                  (entry) => DropdownMenuItem(
                    value: entry.key,
                    child: Text(entry.value),
                  ),
                )
                .toList(),
            onChanged: (value) => setState(() => item = value),
          ),
          TextField(
            decoration: const InputDecoration(
              labelText: 'What did you observe?',
            ),
            maxLength: 500,
            maxLines: 3,
            onChanged: (value) => setState(() => detail = value.trim()),
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      FilledButton(
        onPressed: item == null || detail.isEmpty
            ? null
            : () => Navigator.of(context).pop((item!, detail)),
        child: const Text('Save discrepancy'),
      ),
    ],
  );
}
