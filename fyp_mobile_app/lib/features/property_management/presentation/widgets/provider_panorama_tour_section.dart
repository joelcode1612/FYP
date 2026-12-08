import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/core/utils/capture_log.dart';
import 'package:fyp/features/capture_360/application/frame_upload_queue.dart';
import 'package:fyp/features/capture_360/data/api_panorama_viewer_repository.dart';
import 'package:fyp/features/capture_360/data/sphere/sitewise_sphere_session_store.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_capture_session.dart'
    show CaptureSessionStatus;
import 'package:fyp/features/capture_360/presentation/pages/ar_capture_mobile_page.dart'
    show CaptureIntent;
import 'package:fyp/features/panorama_viewer/presentation/pages/panorama_fullscreen_page.dart';
import 'package:fyp/shared/presentation/components/provider_card_actions.dart';

/// The **360° Property Tour** section of the authorized Agent property
/// detail (spec §9).
///
/// A pending candidate comes from FastAPI and has its own review action.
/// The property preview uses the following sources in order:
///
///  1. the CANONICAL `fyp.panoramas` row through FastAPI — what SiteWise
///     actually holds, visible from any device;
///  2. the LOCAL draft — the file this device stitched, when the upload has
///     not been confirmed (or has never run);
///  3. nothing — the **Start 360° Capture** action.
///
/// A local-only draft is displayed only on the device that holds it ("Saved
/// on this device"); on another device the canonical read answers 404 and
/// the section never claims a panorama SiteWise has not received. Pending
/// uploads are resumed here (idempotently) so reopening the property
/// continues the synchronization. Fresh signed viewing URLs are minted on
/// every view — stored URLs expire and are never persisted.
class ProviderPanoramaTourSection extends StatefulWidget {
  const ProviderPanoramaTourSection({
    super.key,
    required this.propertyId,
    required this.onStartCapture,
    this.onReviewPending,
    this.onRecapture,
    this.beforeSync,
    this.onSynced,
    this.captureHint,
    this.readOnly = false,
    this.title = '360° Property Tour',
    this.captureDate,
    this.assignedAgent,
    this.captureRestrictionReason,
  });

  final int propertyId;
  final bool readOnly;

  /// The View Progress page gives the section its own explicit name. The
  /// default keeps every other existing caller's wording unchanged.
  final String title;

  /// Optional real facts shown beside the preview when the caller has them;
  /// absent values are omitted rather than guessed.
  final String? captureDate;
  final String? assignedAgent;

  /// Why capture is currently unavailable. Supplied by the caller that knows
  /// the authoritative workflow; shown instead of generic capture guidance.
  final String? captureRestrictionReason;

  final ValueChanged<CaptureIntent>? onStartCapture;
  final VoidCallback? onReviewPending;

  /// Starts a FRESH independent attempt while an existing panorama or
  /// unconfirmed candidate is retained. Never resumes the previous attempt.
  final VoidCallback? onRecapture;
  final Future<bool> Function()? beforeSync;
  final Future<void> Function()? onSynced;
  final String? captureHint;

  @override
  State<ProviderPanoramaTourSection> createState() =>
      _ProviderPanoramaTourSectionState();
}

class _ProviderPanoramaTourSectionState
    extends State<ProviderPanoramaTourSection> {
  bool _loading = true;
  bool _lookupFailed = false;
  bool _candidateLookupFailed = false;
  int _loadRevision = 0;
  String? _draftTourId;
  String? _stationId;
  CanonicalPanorama? _canonical;
  String? _localPanoramaPath;
  String? _previousPanoramaPath;
  bool _unfinishedCapture = false;
  bool _candidateAwaitingConfirmation = false;

  /// Server-reported lifecycle: none | in_progress | processing | failed |
  /// awaiting_confirmation | confirmed | cancelled | unavailable | unknown.
  String _backendState = 'unknown';
  FrameUploadQueueState? _queueState;
  bool _syncing = false;
  String? _syncError;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(ProviderPanoramaTourSection oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.propertyId != widget.propertyId ||
        oldWidget.readOnly != widget.readOnly ||
        (oldWidget.onReviewPending == null && widget.onReviewPending != null)) {
      unawaited(_load());
      return;
    }
    if (oldWidget.beforeSync == null &&
        widget.beforeSync != null &&
        !_loading &&
        !_syncing &&
        _localPanoramaPath != null &&
        _queueState?.panoramaConfirmed != true) {
      unawaited(_syncDraft());
    }
  }

  Future<void> _load() async {
    if (!mounted) return;
    setState(() => _loading = true);
    final pid = widget.propertyId;
    final revision = ++_loadRevision;

    VirtualTour? tour;
    try {
      tour = await ServiceLocator.tourRepo.latestInspectionCapture('$pid');
    } on Object catch (error) {
      CaptureLog.log('Tour draft lookup failed for $pid: $error');
    }

    // Restore any unfinished upload for this inspection.
    FrameUploadQueueState? queueState;
    final tourId = tour?.id;
    String? stationId;
    if (tourId != null && tourId.isNotEmpty) {
      try {
        stationId = await SitewiseSphereSessionStore.stationIdForTour(
          frameStore: ServiceLocator.frameStore,
          tourId: tourId,
        );
        queueState = await FrameUploadQueue.readState(
          ServiceLocator.frameStore,
          tourId,
          stationId: stationId,
        );
      } on Object {
        queueState = null;
      }
    }

    String? localPath;
    // The tour record's panorama pointer first...
    final tourPath = tour?.panoramaPath;
    if (tourPath != null &&
        tourPath.isNotEmpty &&
        await File(tourPath).exists()) {
      localPath = tourPath;
    }
    // ...then the capture session's own stitched record.
    String? cachedPanoramaId;
    var cancelled = false;
    if (tour != null) {
      try {
        final session = await SitewiseSphereSessionStore(
          frameStore: ServiceLocator.frameStore,
          tourId: tour.id,
          stationId: stationId,
        ).getSession(stationId ?? tour.id);
        cachedPanoramaId = session?.backendPanoramaId;
        cancelled = session?.status == CaptureSessionStatus.abandoned;
        final stitched = session?.localPanoramaPath;
        if (localPath == null &&
            stitched != null &&
            stitched.isNotEmpty &&
            await File(stitched).exists()) {
          localPath = stitched;
        }
      } on Object {
        // No session metadata: the file paths above stay authoritative.
      }
    }

    // The backend is authoritative for the whole lifecycle. One read replaces
    // the previous "active panorama then pending candidate" pair, which issued
    // two guaranteed 404s for a property that had never been captured and made
    // candidate discovery depend on this device's local cache.
    final lifecycle = await ServiceLocator.panoramaViews.stateForProperty(pid);
    CanonicalPanorama? canonical = lifecycle?.active;
    var lookupFailed = false;
    if (lifecycle == null) {
      // Older backend: keep the previous single-read behaviour.
      try {
        canonical = await ServiceLocator.panoramaViews.latestForProperty(pid);
      } on Object catch (error) {
        lookupFailed = true;
        CaptureLog.log('Canonical panorama read failed for $pid: $error');
      }
    }

    // An unfinished replacement is newer than the tour it will replace.
    // Keep the last saved file viewable without syncing it as the new attempt.
    String? previousPath;
    final unfinished = tour != null && tour.status != VirtualTourStatus.ready;
    if (unfinished && canonical == null) {
      try {
        final previous = await ServiceLocator.tourRepo
            .latestReadyInspectionCapture('$pid');
        final path = previous?.panoramaPath;
        if (path != null && path.isNotEmpty && await File(path).exists()) {
          previousPath = path;
        }
      } on Object catch (error) {
        CaptureLog.log('Previous tour lookup failed for $pid: $error');
      }
    }

    final cachedId = cachedPanoramaId ?? queueState?.panorama?.panoramaId;
    final unconfirmedCache = cachedId == null
        ? queueState?.panoramaConfirmed == true
        : cachedId != canonical?.panoramaId;

    // A pending candidate can only exist when a completed replacement newer
    // than the active tour exists server-side. When the canonical row is
    // already pinned and this device holds no newer unconfirmed attempt, the
    // probe cannot find anything and would only log a guaranteed 404 — skip
    // it. An unknown canonical read (lookupFailed) or no canonical row at all
    // keeps the probe, so genuine candidates are still discovered.
    final candidatePossible =
        lookupFailed || canonical == null || unconfirmedCache || cancelled;
    var candidateAwaitingConfirmation =
        lifecycle?.awaitingConfirmation ?? false;
    var candidateLookupFailed = false;
    if (lifecycle == null &&
        !widget.readOnly &&
        widget.onReviewPending != null &&
        candidatePossible) {
      try {
        candidateAwaitingConfirmation =
            await ServiceLocator.panoramaViews.pendingForProperty(pid) != null;
      } on Object catch (error) {
        candidateLookupFailed = true;
        CaptureLog.log('Pending panorama lookup failed for $pid: $error');
      }
    }

    if (candidateAwaitingConfirmation || unconfirmedCache || cancelled) {
      // A cached candidate is never the property's active preview.
      localPath = null;
    }
    if (!mounted || revision != _loadRevision) return;
    setState(() {
      _queueState = queueState;
      _localPanoramaPath = localPath;
      _previousPanoramaPath = previousPath;
      _unfinishedCapture = unfinished && !cancelled && !unconfirmedCache;
      _candidateLookupFailed = candidateLookupFailed;
      _candidateAwaitingConfirmation = candidateAwaitingConfirmation;
      _backendState = lifecycle?.state ?? 'unknown';
      _canonical = canonical;
      _lookupFailed = lookupFailed;
      _draftTourId = tourId;
      _stationId = stationId;
      _loading = false;
    });
    if (!candidateLookupFailed &&
        !_syncing &&
        widget.beforeSync != null &&
        localPath != null &&
        queueState?.panoramaConfirmed != true) {
      unawaited(_syncDraft());
      return;
    }
    if (!candidateAwaitingConfirmation &&
        !candidateLookupFailed &&
        !cancelled &&
        tourId != null &&
        queueState != null &&
        ((widget.onStartCapture != null && !queueState.panoramaConfirmed) ||
            (queueState.panoramaConfirmed &&
                queueState.panorama?.panoramaId == canonical?.panoramaId)) &&
        queueState.anyPending) {
      FrameUploadQueue.forTour(
        frameStore: ServiceLocator.frameStore,
        tourId: tourId,
        stationId: stationId,
      ).resumeInBackground();
    }
  }

  /// The honest status chip. "Saved to SiteWise" ONLY after FastAPI has
  /// confirmed the canonical row; a local-only draft never claims cloud
  /// state.
  String get _statusLabel {
    if (_candidateAwaitingConfirmation) return 'Awaiting confirmation';
    if (_syncing || (_queueState?.anyPending ?? false)) return 'Uploading';
    // Server lifecycle wins over local inference: a property with no session
    // must read "No 360° tour yet", never "Awaiting confirmation".
    if (_backendState == 'failed') return 'Capture failed';
    if (_backendState == 'processing') return 'Processing';
    if (_backendState == 'in_progress') return 'Capture in progress';
    if (_backendState == 'cancelled') return 'Capture cancelled';
    if (_unfinishedCapture) return 'Capture in progress';
    if (_localPanoramaPath != null &&
        _queueState?.panorama?.status == FrameUploadState.failedRetryable) {
      return 'Capture failed';
    }
    if (_canonical != null) {
      final verification = _canonical!.verificationStatus;
      // Administrator approval is separate from the Agent's confirmation.
      if (verification == 'approved' || _canonical!.publishedAt != null) {
        return 'Approved';
      }
      return 'Confirmed';
    }
    if (_hasLocalDraft || _previousPanoramaPath != null) return 'Processing';
    if (_localPanoramaPath != null) return 'Processing';
    if (_lookupFailed) return 'Tour status unavailable';
    return _draftTourId != null ? 'Capture draft' : 'No 360° tour yet';
  }

  String? get _viewableLocalPath => _canonical != null
      ? null
      : _hasLocalDraft
      ? _localPanoramaPath
      : _previousPanoramaPath;

  bool get _hasPanorama => _canonical != null || _viewableLocalPath != null;

  /// The operation the section's state actually calls for. The label next to
  /// each action always matches this intent, so "Recapture 360° tour" can
  /// never silently resume a completed attempt.
  CaptureIntent get _captureIntent {
    if (_unfinishedCapture) return CaptureIntent.resume;
    return _hasPanorama ? CaptureIntent.recapture : CaptureIntent.start;
  }

  bool get _canOpenCapture =>
      !widget.readOnly &&
      !_syncing &&
      !_candidateAwaitingConfirmation &&
      !_candidateLookupFailed &&
      widget.onStartCapture != null;

  Future<void> _syncDraft() async {
    final beforeSync = widget.beforeSync;
    final tourId = _draftTourId;
    final path = _localPanoramaPath;
    if (_syncing ||
        _candidateAwaitingConfirmation ||
        _candidateLookupFailed ||
        beforeSync == null ||
        tourId == null ||
        path == null) {
      return;
    }
    setState(() {
      _syncing = true;
      _syncError = null;
    });
    try {
      if (!await beforeSync() || !mounted) return;
      final frameStore = ServiceLocator.frameStore;
      final stationId =
          _stationId ??
          await SitewiseSphereSessionStore.stationIdForTour(
            frameStore: frameStore,
            tourId: tourId,
          );
      final queue = FrameUploadQueue.forTour(
        frameStore: frameStore,
        tourId: tourId,
        stationId: stationId,
      );
      final sessions = SitewiseSphereSessionStore(
        frameStore: frameStore,
        tourId: tourId,
        stationId: stationId,
      );
      await queue.reconcileFrames(
        await sessions.loadFrames(stationId),
        propertyId: widget.propertyId,
      );
      await queue.enqueuePanorama(path, propertyId: widget.propertyId);
      await queue.resume();
      await _load();
      if (!mounted) return;
      if (_queueState?.panoramaConfirmed != true) {
        setState(
          () => _syncError =
              'The tour is still on this device. Try syncing again.',
        );
      } else {
        await widget.onSynced?.call();
      }
    } catch (e) {
      if (mounted) {
        setState(
          () => _syncError = readableFailure(
            e,
            fallback: 'The tour could not sync.',
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _syncing = false);
    }
  }

  /// Real capture time from the canonical backend row, or an explicit value
  /// supplied by the caller. Never a fabricated timestamp.
  String? get _captureDateLabel {
    final explicit = widget.captureDate?.trim() ?? '';
    if (explicit.isNotEmpty) return explicit;
    final created = _canonical?.createdAt;
    if (created == null) return null;
    String two(int n) => n.toString().padLeft(2, '0');
    return '${created.year}-${two(created.month)}-${two(created.day)} '
        '${two(created.hour)}:${two(created.minute)}';
  }

  Color get _statusColor {
    if (_candidateAwaitingConfirmation) return SitewiseColors.warning;
    if (_canonical != null) return SitewiseColors.success;
    if (_viewableLocalPath != null) return SitewiseColors.warning;
    return SitewiseM3.muted;
  }

  @override
  Widget build(BuildContext context) {
    final localPreview = _viewableLocalPath;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: SitewiseM3.surface,
        borderRadius: BorderRadius.circular(SitewiseM3.radiusCard),
        border: Border.all(color: SitewiseM3.line),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.threesixty_outlined,
                size: 20,
                color: SitewiseColors.action,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  widget.title,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: SitewiseM3.ink,
                  ),
                ),
              ),
            ],
          ),
          if (_captureDateLabel != null ||
              (widget.assignedAgent ?? '').trim().isNotEmpty) ...[
            const SizedBox(height: 6),
            if (_captureDateLabel case final captured?)
              Text(
                'Captured $captured',
                style: const TextStyle(fontSize: 13, color: SitewiseM3.muted),
              ),
            if ((widget.assignedAgent ?? '').trim().isNotEmpty)
              Text(
                'Assigned Agent: ${widget.assignedAgent!.trim()}',
                style: const TextStyle(fontSize: 13, color: SitewiseM3.muted),
              ),
          ],
          const SizedBox(height: 12),
          if (!_loading)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: _statusColor.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(20),
              ),
              child: Text(
                _statusLabel,
                style: TextStyle(
                  color: _statusColor,
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          if (!_loading) const SizedBox(height: 12),
          if (!_loading && _candidateAwaitingConfirmation) ...[
            const Text('Your panorama is ready for review.'),
            const SizedBox(height: 8),
            ProviderCardActions(
              actions: [
                ProviderCardAction(
                  label: 'View panorama',
                  icon: Icons.panorama_outlined,
                  onPressed: widget.readOnly ? null : widget.onReviewPending,
                  emphasis: ProviderCardActionEmphasis.primary,
                ),
                if (widget.onRecapture != null)
                  ProviderCardAction(
                    label: 'Recapture',
                    icon: Icons.replay_outlined,
                    onPressed: widget.onRecapture,
                  ),
              ],
            ),
            const SizedBox(height: 12),
          ],
          if (!_loading && _candidateLookupFailed) ...[
            const Text('Could not check for a panorama awaiting confirmation.'),
            TextButton(onPressed: _load, child: const Text('Try again')),
          ],
          if (_loading)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 24),
              child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
            )
          else if (_hasPanorama) ...[
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: SizedBox(
                height: 220,
                child: localPreview != null
                    ? _LocalPanoramaBox(
                        path: localPreview,
                        onOpen: _openFullscreen,
                      )
                    : _canonical != null
                    ? _CanonicalPreview(
                        panoramaId: _canonical!.panoramaId,
                        onOpen: _openFullscreen,
                      )
                    : const Center(child: Text('Preview unavailable')),
              ),
            ),
            const SizedBox(height: 12),
            ProviderCardActions(
              actions: [
                ProviderCardAction(
                  label: 'View panorama',
                  icon: Icons.fullscreen_rounded,
                  onPressed: _openFullscreen,
                  emphasis: ProviderCardActionEmphasis.primary,
                ),
                // Upload/frame recovery stays automatic. It is not a separate
                // user-facing capture operation.
                if (_canOpenCapture || widget.onRecapture != null)
                  ProviderCardAction(
                    label: 'Recapture',
                    icon: Icons.replay_outlined,
                    onPressed:
                        widget.onRecapture ??
                        () => widget.onStartCapture?.call(
                          CaptureIntent.recapture,
                        ),
                  ),
              ],
            ),
          ] else if (_candidateAwaitingConfirmation ||
              _candidateLookupFailed) ...[
            if (_lookupFailed)
              const Text('The existing panorama could not be checked.'),
          ] else if (_lookupFailed) ...[
            const SizedBox(height: 12),
            const Text('Could not check whether this property has a tour.'),
            const SizedBox(height: 12),
            ProviderCardActions(
              actions: [
                ProviderCardAction(
                  label: 'Try again',
                  icon: Icons.refresh_outlined,
                  onPressed: _load,
                ),
              ],
            ),
          ] else if (widget.readOnly) ...[
            const Text(
              'No 360° panorama is available for this approved listing.',
              style: TextStyle(
                fontFamily: kFontFamily,
                fontSize: 13,
                color: SitewiseM3.muted,
              ),
            ),
          ] else ...[
            if (_canOpenCapture)
              const Text(
                'Capture the adaptive 360° tour (44 directions) for this '
                'property. The panorama is created on this device and saved '
                'as a draft automatically.',
                style: TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 13,
                  color: SitewiseM3.muted,
                  height: 1.45,
                ),
              )
            else
              Text(
                widget.captureRestrictionReason ??
                    '360° capture is not available for this property.',
                style: const TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 13,
                  color: SitewiseM3.muted,
                  height: 1.45,
                ),
              ),
            const SizedBox(height: 12),
            ProviderCardActions(
              actions: [
                if (_canOpenCapture)
                  ProviderCardAction(
                    // One capture operation. An unfinished attempt is
                    // resumed INTERNALLY via _captureIntent; no separate
                    // "Resume" control is shown and no saved frames are lost.
                    label: 'Capture',
                    icon: Icons.camera_alt_outlined,
                    onPressed: () =>
                        widget.onStartCapture?.call(_captureIntent),
                    emphasis: ProviderCardActionEmphasis.primary,
                  ),
              ],
            ),
          ],
          if (widget.captureHint case final hint?) Text(hint),
          if (_syncError case final message?) Text(message),
        ],
      ),
    );
  }

  bool get _hasLocalDraft =>
      _localPanoramaPath != null &&
      _localPanoramaPath!.isNotEmpty &&
      File(_localPanoramaPath!).existsSync();

  /// Fullscreen inspection: the LOCAL draft when this device holds it, the
  /// canonical signed fetch otherwise. The screen re-loads on return, so an
  /// upload that finished while the Agent was viewing is reflected.
  Future<void> _openFullscreen([Uint8List? previewBytes]) async {
    final localPath = _viewableLocalPath;
    if (previewBytes != null || localPath != null) {
      final bytes = previewBytes ?? await File(localPath!).readAsBytes();
      if (!mounted) return;
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => PanoramaFullscreenPage(bytes: bytes),
        ),
      );
      await _load();
      return;
    }
    final panoramaId = _canonical?.panoramaId;
    if (panoramaId == null || panoramaId.isEmpty) return;
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => _CanonicalFullscreenPage(panoramaId: panoramaId),
      ),
    );
    await _load();
  }
}

/// The section's capture hook, supplied by the property-detail page so the
/// capture flow stays the page's own navigation concern.
typedef StartCapture = void Function();

/// Reads the local panorama without blocking the UI thread.
class _LocalPanoramaBox extends StatelessWidget {
  const _LocalPanoramaBox({required this.path, required this.onOpen});

  final String path;
  final ValueChanged<Uint8List> onOpen;

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<Uint8List?>(
      future: File(path).readAsBytes(),
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const ColoredBox(
            color: Colors.black,
            child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
          );
        }
        final bytes = snap.data;
        if (bytes == null) {
          return const ColoredBox(
            color: Colors.black,
            child: Center(
              child: Text(
                'The local panorama file could not be read.',
                style: TextStyle(color: Colors.white70, fontSize: 12),
              ),
            ),
          );
        }
        return _PanoramaThumbnail(bytes: bytes, onTap: () => onOpen(bytes));
      },
    );
  }
}

/// Fetches and displays the canonical panorama for one backend panorama id.
/// The viewing URL is minted fresh on every load; an expired-URL response is
/// answered with ONE fresh mint before the honest failure is shown.
class _CanonicalPreview extends StatefulWidget {
  const _CanonicalPreview({required this.panoramaId, required this.onOpen});

  final String panoramaId;
  final VoidCallback onOpen;

  @override
  State<_CanonicalPreview> createState() => _CanonicalPreviewState();
}

class _CanonicalPreviewState extends State<_CanonicalPreview> {
  bool _loading = true;
  Uint8List? _bytes;
  String? _failure;
  bool _reResolvedExpiredUrl = false;

  static const _timeout = Duration(seconds: 20);

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final url = await ServiceLocator.panoramaViews.viewUrl(widget.panoramaId);
      final response = await http.get(Uri.parse(url)).timeout(_timeout);
      if (!mounted) return;
      final status = response.statusCode;
      if (status == 200 && response.bodyBytes.isNotEmpty) {
        setState(() {
          _bytes = response.bodyBytes;
          _loading = false;
        });
        return;
      }
      if (status == 401 || status == 403) {
        if (!_reResolvedExpiredUrl) {
          _reResolvedExpiredUrl = true;
          return _load();
        }
        setState(() {
          _loading = false;
          _failure = 'The SiteWise panorama link is not usable right now.';
        });
        return;
      }
      setState(() {
        _loading = false;
        _failure =
            'The SiteWise panorama could not be reached '
            '(server said $status).';
      });
    } on Object {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _failure = 'The SiteWise panorama could not be loaded.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const ColoredBox(
        color: Colors.black,
        child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
      );
    }
    final bytes = _bytes;
    if (bytes == null) {
      return ColoredBox(
        color: Colors.black,
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_off_outlined, color: Colors.white70),
              const SizedBox(height: 8),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                child: Text(
                  _failure ?? 'The SiteWise panorama could not be loaded.',
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: Colors.white70, fontSize: 12),
                ),
              ),
              const SizedBox(height: 8),
              TextButton.icon(
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded, size: 18),
                label: const Text('Try again'),
                style: TextButton.styleFrom(
                  minimumSize: const Size(0, 48),
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  foregroundColor: Colors.white,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
                  ),
                ),
              ),
            ],
          ),
        ),
      );
    }
    return _PanoramaThumbnail(bytes: bytes, onTap: widget.onOpen);
  }
}

class _PanoramaThumbnail extends StatelessWidget {
  const _PanoramaThumbnail({required this.bytes, required this.onTap});

  final Uint8List bytes;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.black,
      child: InkWell(
        onTap: onTap,
        child: Stack(
          fit: StackFit.expand,
          children: [
            Image.memory(bytes, fit: BoxFit.cover, excludeFromSemantics: true),
            const Align(
              alignment: Alignment.bottomRight,
              child: Padding(
                padding: EdgeInsets.all(12),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: Colors.black87,
                    borderRadius: BorderRadius.all(Radius.circular(18)),
                  ),
                  child: Padding(
                    padding: EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          Icons.fullscreen_rounded,
                          color: Colors.white,
                          size: 18,
                        ),
                        SizedBox(width: 6),
                        Text(
                          'Tap for full screen',
                          style: TextStyle(color: Colors.white, fontSize: 12),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Fullscreen canonical viewing: mints a fresh signed URL, retries an
/// expired link once, then hands the bytes to the interactive viewer.
class _CanonicalFullscreenPage extends StatefulWidget {
  const _CanonicalFullscreenPage({required this.panoramaId});

  final String panoramaId;

  @override
  State<_CanonicalFullscreenPage> createState() =>
      _CanonicalFullscreenPageState();
}

class _CanonicalFullscreenPageState extends State<_CanonicalFullscreenPage> {
  bool _loading = true;
  Uint8List? _bytes;
  String? _failure;
  bool _reResolvedExpiredUrl = false;

  static const _timeout = Duration(seconds: 30);

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final url = await ServiceLocator.panoramaViews.viewUrl(widget.panoramaId);
      final response = await http.get(Uri.parse(url)).timeout(_timeout);
      if (!mounted) return;
      if (response.statusCode == 200 && response.bodyBytes.isNotEmpty) {
        setState(() {
          _bytes = response.bodyBytes;
          _loading = false;
        });
        return;
      }
      if (response.statusCode == 401 || response.statusCode == 403) {
        if (!_reResolvedExpiredUrl) {
          _reResolvedExpiredUrl = true;
          return _load();
        }
        setState(() {
          _loading = false;
          _failure = 'The SiteWise panorama link is not usable right now.';
        });
        return;
      }
      setState(() {
        _loading = false;
        _failure =
            'The SiteWise panorama could not be reached '
            '(server said ${response.statusCode}).';
      });
    } on Object {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _failure = 'A network problem stopped the panorama from loading.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Scaffold(
        backgroundColor: Colors.black,
        body: Center(child: CircularProgressIndicator()),
      );
    }
    final bytes = _bytes;
    if (bytes == null) {
      return Scaffold(
        backgroundColor: Colors.black,
        appBar: AppBar(backgroundColor: Colors.black),
        body: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_off_outlined, color: Colors.white70),
              const SizedBox(height: 8),
              Text(
                _failure ?? 'The panorama could not be loaded.',
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.white70),
              ),
              const SizedBox(height: 12),
              TextButton.icon(
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded, size: 18),
                label: const Text('Try again'),
                style: TextButton.styleFrom(
                  minimumSize: const Size(0, 48),
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  foregroundColor: Colors.white,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
                  ),
                ),
              ),
            ],
          ),
        ),
      );
    }
    return PanoramaFullscreenPage(bytes: bytes);
  }
}
