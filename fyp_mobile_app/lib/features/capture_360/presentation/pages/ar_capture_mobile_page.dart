import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
// The manifest mirror this page clears uses shared_logic's CapturedFrame
// shape; every capture-flow type below is the 38-target sphere entity, which
// is why shared's CapturedFrame is hidden and the sphere one is THE type.
import 'package:shared_logic/shared_logic.dart' hide CapturedFrame;
import 'package:shared_logic/shared_logic.dart' as manifest show CapturedFrame;

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/config/mobile_config.dart';
import 'package:fyp/core/errors/failures.dart';
import 'package:fyp/core/utils/capture_log.dart';
// The handoff stage enum is shared with the preview; the upload work itself
// now flows through [FrameUploadQueue].
import 'package:fyp/features/capture_360/application/backend_capture_coordinator.dart'
    show BackendCaptureCoordinator, BackendHandoffStage;
import 'package:fyp/features/capture_360/application/capture_panorama_generation_service.dart';
import 'package:fyp/features/capture_360/application/frame_upload_queue.dart';
import 'package:fyp/features/capture_360/data/repositories/sitewise_capture_repository.dart';
import 'package:fyp/features/capture_360/data/screen_awake.dart';
import 'package:fyp/features/capture_360/data/sphere/equirectangular_stitcher.dart';
import 'package:fyp/features/capture_360/data/sphere/sitewise_sphere_session_store.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_capture_session.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_supplement_policy.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_target.dart';
import 'package:fyp/features/capture_360/domain/virtual_tour/math/vectors.dart';
import 'package:fyp/features/capture_360/guide/presentation/screens/capture_guide_screen.dart';
import 'package:fyp/features/capture_360/presentation/sphere/screens/panorama_candidate_review_screen.dart';
import 'package:fyp/features/capture_360/presentation/sphere/screens/sphere_capture_screen.dart';
import 'package:fyp/features/capture_360/presentation/widgets/capture_theme.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_button.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_confirm_dialog.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_secondary_button.dart';

/// Why the capture screen was opened. The five operations the Agent can
/// request are distinguished explicitly so a recapture never silently
/// restores the previous attempt and a resume never re-captures.
enum CaptureIntent {
  /// First capture for a property — no previous attempt exists.
  start,

  /// Continue an unfinished attempt (or the processing it started).
  /// This is also the [continueProcessing] path: a complete station
  /// resumes the same durable backend job, never a second one.
  resume,

  /// Recapture 360° Tour: archive the previous attempt intact and start a
  /// fresh, independent capture. The active panorama reference is not
  /// touched before a candidate is accepted.
  recapture,

  /// Follow the in-flight panorama processing for this attempt.
  continueProcessing,

  /// Reopen the pending candidate review for a completed attempt.
  reviewPending,
}

/// What the capture screen was opened for. [title] names the tour record; a
/// bare property id (deep link) still works and falls back to a generic title.
class ArCaptureRequest {
  const ArCaptureRequest({
    required this.propertyId,
    this.title,
    this.intent = CaptureIntent.resume,
  });

  final String propertyId;
  final String? title;
  final CaptureIntent intent;
}

/// Guided 38-point 360° capture, driven by device rotation only.
///
/// The sphere's centre is the phone at all times: the 38 directions come from
/// the fixed layout in `sphere_target.dart`, the pose comes from the fused
/// rotation vector and the shutter fires inside a 2° alignment cone while the
/// phone is angularly still. There is no AR session, no plane detection and no
/// world anchor, so walking moves the whole sphere with the phone — only
/// rotation is tracked.
///
/// Once the 38th original JPEG is saved, this host owns the handoff: the
/// device stitches the 2:1 equirectangular panorama FIRST — the device
/// panorama is canonical — and only then talks to FastAPI. The finished
/// panorama is uploaded and confirmed through the signed panorama endpoints,
/// and the 38 originals are backed up afterwards through the resumable queue.
/// The server never re-stitches a device-generated capture.
class ArCaptureMobilePage extends StatefulWidget {
  const ArCaptureMobilePage({super.key, required this.request});

  final ArCaptureRequest request;

  @override
  State<ArCaptureMobilePage> createState() => _ArCaptureMobilePageState();
}

class _ArCaptureMobilePageState extends State<ArCaptureMobilePage>
    with WidgetsBindingObserver {
  SiteWiseCaptureRepository? _repository;
  SitewiseSphereSessionStore? _sessions;

  /// The durable per-photograph upload queue. Every saved photograph is
  /// queued here the moment it hits disk; the panorama joins it when the
  /// stitch completes. One instance per station, shared process-wide.
  FrameUploadQueue? _uploadQueue;

  String? _tourId;

  /// The capture station inside the tour. Normally the tour id; after an
  /// explicit recovery it is a fresh sibling so the incompatible station can
  /// be archived intact.
  String? _stationId;
  bool _preparing = true;
  bool _guideCompleted = false;
  bool _resumedComplete = false;
  Future<void>? _draftFuture;

  BackendHandoffStage? _handoffStage;
  int _captured = 0;
  int _processed = 0;
  int _total = kSphereTargetCount;
  int _requiredTargetCount = kSphereTargetCount;
  int _planVersion = kSphereCapturePlanVersion;
  bool _selectingPlan = false;

  /// The measured ceiling/floor band verdict after the 44-target tour, and
  /// whether the coverage review screen is currently showing. The review is
  /// evidence-driven: it runs once, before the first handoff, and only for a
  /// canonical session that has not been extended yet.
  SphereSupplementAssessment? _supplementAssessment;
  bool _coverageReviewActive = false;
  bool _authorizingSupplements = false;
  String? _supplementError;

  /// The session's own target geometry, set once the session is extended with
  /// the authorised supplements so the capture screen resumes under it.
  List<SphereTargetSpec>? _sessionTargets;

  /// The honest sentence for the current backend stage. Never a percentage:
  /// the worker reports stages, not progress within a stage.
  String? _statusLine;
  String? _failure;
  String? _setupError;
  bool _setupCanStartFresh = false;
  bool _freshStartInProgress = false;

  /// What failed, so the recovery screen offers the RIGHT recovery: a device
  /// stitch failure retries stitching (the originals are untouched); an
  /// upload failure retries the queue drain (the panorama is already on
  /// disk).
  String? _failureKind;

  /// The device-stitched panorama the draft workflow uploads. Set by the
  /// capture screen's `onPanoramaReady` callback or by the resume stitch;
  /// the canonical tour file is produced on this device, never on the server.
  String? _panoramaPath;

  bool _returnedAfterCapture = false;

  bool get _draftRunning => _draftFuture != null;

  /// Whether this capture's panorama comes from the backend worker.
  /// The canonical plan always does; only retired device-stitched sessions
  /// keep the old local path, and they are never selected for a new capture.
  bool get _isBackendStitched =>
      (_planVersion == kSphereEnhancedPlanVersion &&
          _requiredTargetCount == 56) ||
      planIsBackendStitched(_planVersion);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _prepare();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Keep the display awake for the rest of an active capture after the
    // app comes back (permission dialogs and task switches pause it).
    if (state == AppLifecycleState.resumed) {
      unawaited(ScreenAwake.reassert());
    }
  }

  @override
  void dispose() {
    // Leaving the capture screen — however it ends (completion return,
    // candidate cancellation, back navigation) — releases the screen-awake
    // request through the existing platform channel.
    unawaited(ScreenAwake.allowSleep());
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _prepare() async {
    final propertyId = widget.request.propertyId;
    if (propertyId.isEmpty) {
      setState(() {
        _setupError =
            'No property was supplied, so there is nothing to capture '
            'a tour for.';
        _preparing = false;
      });
      return;
    }
    try {
      // One unfinished capture per property. Reusing the draft is what makes
      // "resume" safe: a second tour for the same property would split the
      // saved frames across two records.
      final tour =
          await ServiceLocator.tourService.tourForPropertyDraft(propertyId) ??
          await ServiceLocator.tourService.createDraft(
            propertyId: propertyId,
            title: widget.request.title ?? '360° tour',
            frameCount: 0,
          );
      final frameStore = ServiceLocator.frameStore;
      // A recovered capture lives in a fresh sibling station. Read the pointer
      // BEFORE constructing the store so a reopened app resumes the current
      // attempt, never the archived one.
      final stationId = await SitewiseSphereSessionStore.stationIdForTour(
        frameStore: frameStore,
        tourId: tour.id,
      );

      // Engine check before anything opens: records without a session marker
      // were written by the retired 26-point flow and must not be resumed as a
      // 38-point session. A station the sphere flow has never touched (no
      // records at all) just starts normally.
      final isSphereEngine = await SitewiseSphereSessionStore.hasSessionMarker(
        frameStore: frameStore,
        tourId: tour.id,
        stationId: stationId,
      );
      if (!isSphereEngine) {
        final legacyRecords = await SiteWiseCaptureRepository(
          tourId: tour.id,
          frameStore: frameStore,
        ).loadRecords(stationId);
        if (legacyRecords.isNotEmpty) {
          if (!mounted) return;
          final restart = await showSitewiseConfirmDialog(
            context,
            title: 'Start the capture over?',
            message:
                'This tour was captured with the previous 26-point flow, which '
                'this app no longer runs. Its ${legacyRecords.length} saved '
                'photographs cannot be finished into a panorama. '
                'Start over deletes them and captures all $kSphereTargetCount points; Cancel '
                'keeps everything exactly as it is.',
            confirmLabel: 'Start over',
            destructive: true,
          );
          if (!restart) {
            if (!mounted) return;
            Navigator.of(context).pop();
            return;
          }
          await _purgeLegacyCapture(tour.id, stationId: stationId);
        }
      }

      final repository = SiteWiseCaptureRepository(
        tourId: tour.id,
        frameStore: frameStore,
        onProgress: (count) => _syncFrameCount(tour.id, count),
      );
      final sessions = SitewiseSphereSessionStore(
        frameStore: frameStore,
        tourId: tour.id,
        stationId: stationId,
      );
      // The durable per-photograph upload queue. One instance per station,
      // created before the camera starts so the FIRST photograph is already
      // queued before the second is shot. Quality verification is the
      // backend worker's job: the capture loop stays camera-only, which is
      // what keeps the UI isolate free of decode work.
      final uploadQueue = MobileConfig.usesLiveApi
          ? FrameUploadQueue.forTour(
              frameStore: frameStore,
              tourId: tour.id,
              stationId: stationId,
            )
          : null;

      // Publish the tour/station identity BEFORE reading saved metadata. An
      // incompatible saved plan must be recoverable by archiving this exact
      // station; if these fields stayed null until a successful read, the
      // recovery button could never be offered.
      _tourId = tour.id;
      _stationId = stationId;
      _repository = repository;
      _sessions = sessions;
      _uploadQueue = uploadQueue;

      // App-closed recovery: if all originals are already on disk, do not open
      // the camera or re-run the guide. The resume path saves the panorama
      // draft (stitching first if the previous launch never got to it), then
      // the queue resumes the remaining uploads.
      final restoredFrames = isSphereEngine
          ? await sessions.loadFrames(stationId)
          : const <CapturedFrame>[];
      final restoredSession = isSphereEngine
          ? await sessions.getSession(stationId)
          : null;
      final int count;
      final int version;
      try {
        count = restoredSession?.requiredTargetCount ?? kSphereTargetCount;
        version =
            restoredSession?.capturePlanVersion ?? kSphereCapturePlanVersion;
        if (!planVersionMatchesCount(version, count)) {
          throw StateError('Saved plan version and target count do not match.');
        }
      } on Object catch (error) {
        // Unsupported/legacy count: the frames must not be reinterpreted under
        // the current 44-target geometry. Offer the same explicit recovery as
        // an unreadable session.json.
        throw IncompatibleCaptureSessionFailure(
          'The saved capture plan for this station cannot be used. '
          'Your photographs are kept. ${readableFailure(error, fallback: 'unsupported plan')}',
        );
      }
      if (isSphereEngine &&
          restoredSession == null &&
          restoredFrames.isNotEmpty) {
        throw const IncompatibleCaptureSessionFailure(
          'Saved photographs have no capture plan. Your photographs are kept; '
          'start a new capture to leave this attempt intact.',
        );
      }
      final savedIds = <int>{};
      for (final frame in restoredFrames) {
        if (frame.targetId < 1 ||
            frame.targetId > count ||
            !savedIds.add(frame.targetId)) {
          throw const IncompatibleCaptureSessionFailure(
            'Saved photographs do not match the capture plan. Your '
            'photographs are kept; start a new capture to leave this attempt '
            'intact.',
          );
        }
      }
      final present = restoredFrames
          .where((f) => File(f.imagePath).existsSync())
          .length;
      final shouldResume = MobileConfig.usesLiveApi && present == count;

      // ---- Recapture 360° Tour: an explicit request for a fresh,
      // independent attempt. The previous attempt is rotated through
      // [_startFreshCapture] (archived intact, never deleted); the active
      // panorama reference and the original frames are not touched. An
      // UNFINISHED attempt is offered back to the Agent first — resume it,
      // or discard it explicitly before another attempt starts — and a
      // completed attempt whose candidate is still awaiting acceptance is
      // routed to the review instead of being archived away.
      if (widget.request.intent == CaptureIntent.recapture) {
        final hasAttempt =
            isSphereEngine &&
            restoredSession != null &&
            restoredFrames.isNotEmpty;
        if (hasAttempt && restoredFrames.length >= count) {
          final candidate = await _candidateState(tour.id, stationId);
          if (!mounted) return;
          if (!candidate.pending) {
            await _startFreshCapture(resetTourDraft: true);
            return;
          }
          // Candidate pending: fall through — the ready-resume path below
          // reopens the candidate review for this station.
        } else if (hasAttempt) {
          if (!mounted) return;
          final discard = await showSitewiseConfirmDialog(
            context,
            title: 'Resume the unfinished capture?',
            message:
                'A recapture attempt is still in progress '
                '(${restoredFrames.length} of $count photographs captured). '
                'Discarding archives it intact and starts a brand-new '
                'capture; resuming keeps every saved photograph.',
            confirmLabel: 'Discard and start over',
            destructive: true,
          );
          if (!mounted) return;
          if (!discard) {
            // Resume the unfinished attempt: ordinary preparation below.
          } else {
            await _startFreshCapture(resetTourDraft: true);
            return;
          }
        } else {
          // Nothing to preserve on this station: rotate so the request
          // always yields a clean attempt identity.
          if (!mounted) return;
          await _startFreshCapture(resetTourDraft: true);
          return;
        }
      }

      if (!mounted) return;
      // The screen stays awake through capture and panorama processing;
      // released at completion, cancellation, or disposal (see dispose).
      unawaited(ScreenAwake.keepOn());
      setState(() {
        _tourId = tour.id;
        _stationId = stationId;
        _repository = repository;
        _sessions = sessions;
        _uploadQueue = uploadQueue;
        _requiredTargetCount = count;
        _planVersion = version;
        _total = count;
        _guideCompleted = restoredSession != null;
        _resumedComplete = shouldResume;
        _preparing = false;
      });

      if (shouldResume) {
        // A backend-stitched session's panorama is downloaded to disk, so
        // "ready" is only trustworthy while that file still exists. The legacy
        // 38-target flow re-stitches instead, and has no downloaded artifact to
        // check.
        final backendStitched =
            (version == kSphereEnhancedPlanVersion && count == 56) ||
            planIsBackendStitched(version);
        if (restoredSession?.syncStatus == FrameSyncStatus.ready &&
            restoredSession?.panoramaSyncStatus == FrameSyncStatus.ready &&
            (!backendStitched ||
                (restoredSession?.localPanoramaPath != null &&
                    File(restoredSession!.localPanoramaPath!).existsSync()))) {
          // A completed, ready session with an unaccepted candidate reopens
          // the interactive candidate review instead of returning to the
          // inspection page — across app restarts, navigation away, and
          // processing that finished while the app was closed. The verdict
          // is read from FastAPI, not from local station state alone.
          if (backendStitched) {
            final propertyId = int.tryParse(widget.request.propertyId);
            final candidate = await _candidateState(tour.id, stationId);
            if (!mounted) return;
            if (candidate.pending &&
                candidate.sessionId != null &&
                candidate.candidatePath != null &&
                propertyId != null) {
              await _reviewCandidate(
                sessionId: candidate.sessionId!,
                propertyId: propertyId,
                candidatePath: candidate.candidatePath!,
                candidatePanoramaId: candidate.candidateId!,
              );
              return;
            }
            if (candidate.pending) {
              // A candidate awaits acceptance but cannot be reviewed
              // directly (unreadable local record). The handoff handshake
              // re-reads the authoritative backend state and opens the
              // review from its ready outcome.
              unawaited(_completeEnhanced());
              return;
            }
          }
          _returnAfterCapture();
        } else {
          unawaited(_resumeDraftFlow(restoredFrames, restoredSession));
        }
      } else if (uploadQueue != null && restoredFrames.isNotEmpty) {
        unawaited(() async {
          try {
            await uploadQueue.reconcileFrames(
              restoredFrames,
              propertyId: int.tryParse(propertyId),
            );
            await uploadQueue.resume();
          } on Object catch (error) {
            CaptureLog.log('Saved photo uploads could not resume: $error');
          }
        }());
      }
    } catch (error) {
      CaptureLog.log('Capture preparation failed: $error');
      if (!mounted) return;
      setState(() {
        _setupError = readableFailure(
          error,
          fallback: 'The capture session could not be prepared.',
        );
        _setupCanStartFresh =
            error is IncompatibleCaptureSessionFailure &&
            _tourId != null &&
            _stationId != null &&
            _sessions != null &&
            _repository != null;
        _preparing = false;
      });
    }
  }

  /// Explicit recovery: archive the incompatible station intact, then rebuild
  /// the capture screen against a fresh station in the same tour. No photo,
  /// manifest, panorama, session row or Supabase object is deleted.
  ///
  /// With [resetTourDraft] (the Recapture 360° Tour path) the previous
  /// attempt is rotated the same way Tour Preview's new-attempt action does:
  /// pending uploads are flushed best-effort first, the manifest mirror is
  /// cleared, and the tour record's draft pointer is detached — so the
  /// replacement capture gets its own attempt identity while the archived
  /// station and the active panorama reference stay untouched.
  Future<void> _startFreshCapture({bool resetTourDraft = false}) async {
    if (_freshStartInProgress) return;
    final tourId = _tourId;
    final sessions = _sessions;
    final repository = _repository;
    if (tourId == null || sessions == null || repository == null) return;
    setState(() => _freshStartInProgress = true);
    try {
      if (resetTourDraft) {
        // 1. Best-effort flush so the previous draft is safely in SiteWise.
        try {
          final propertyId = int.tryParse(widget.request.propertyId);
          await _uploadQueue?.reconcileFrames(
            await sessions.loadFrames(_stationId ?? tourId),
            propertyId: propertyId,
          );
          await _uploadQueue?.resume();
        } on Object {
          // The archive below keeps everything anyway.
        }
      }
      final archive = await sessions.archiveStation(
        reason: resetTourDraft ? 'previous' : 'unreadable-session',
      );
      CaptureLog.log('Previous capture station archived at $archive');
      final freshStationId = 'sphere-${DateTime.now().millisecondsSinceEpoch}';
      final frameStore = ServiceLocator.frameStore;
      final freshSessions = SitewiseSphereSessionStore(
        frameStore: frameStore,
        tourId: tourId,
        stationId: freshStationId,
      );
      // Record the fresh station BEFORE any session exists, so a restart after
      // this point reopens the new attempt instead of the archived one. This
      // is a pointer write; nothing is deleted.
      await freshSessions.markActiveStation();
      if (resetTourDraft) {
        // 2. Clear the manifest mirror so the capture host starts fresh.
        await frameStore.saveManifest(
          tourId,
          const <int, manifest.CapturedFrame>{},
        );
        // 3. Detach the archived panorama from the tour record: the property
        //    detail reads the CANONICAL row from SiteWise (untouched), and
        //    the replacement capture attaches the new file after acceptance.
        try {
          final saved = await ServiceLocator.tourRepo.tourById(tourId);
          if (saved != null) {
            await ServiceLocator.tourRepo.updateTour(
              VirtualTour(
                id: saved.id,
                propertyId: saved.propertyId,
                title: saved.title,
                sceneCount: 0,
                capturedAt: saved.capturedAt,
                published: saved.published,
                status: VirtualTourStatus.draft,
                frameCount: 0,
              ),
            );
          }
        } on Object catch (error) {
          // Detaching the local draft pointer is bookkeeping; the archived
          // station and the canonical panorama are intact either way.
          CaptureLog.log('Tour draft could not be detached: $error');
        }
      }
      setState(() {
        _stationId = freshStationId;
        _sessions = freshSessions;
        _uploadQueue = MobileConfig.usesLiveApi
            ? FrameUploadQueue.forTour(
                frameStore: frameStore,
                tourId: tourId,
                stationId: freshStationId,
              )
            : null;
        _setupError = null;
        _setupCanStartFresh = false;
        _failure = null;
        _failureKind = null;
        _resumedComplete = false;
        _handoffStage = null;
        _guideCompleted = false;
        _panoramaPath = null;
        _returnedAfterCapture = false;
        _requiredTargetCount = kSphereTargetCount;
        _planVersion = kSphereCapturePlanVersion;
        _total = kSphereTargetCount;
        _supplementAssessment = null;
        _coverageReviewActive = false;
        _authorizingSupplements = false;
        _supplementError = null;
        _sessionTargets = null;
        _preparing = false;
      });
    } on Object catch (error) {
      CaptureLog.log('Could not archive the previous station: $error');
      if (mounted) {
        setState(() {
          _setupError =
              'The previous capture could not be archived, so nothing was '
              'changed: ${readableFailure(error, fallback: 'storage error')}';
        });
      }
    } finally {
      if (mounted) setState(() => _freshStartInProgress = false);
    }
  }

  Future<void> _beginCapture() async {
    if (_selectingPlan || _guideCompleted) return;
    final sessions = _sessions;
    // After explicit recovery the station is a fresh sibling; keep the
    // session id equal to the station directory so the saved plan, the frame
    // rows and the upload queue all describe the same attempt.
    final id = _stationId ?? _tourId;
    if (sessions == null || id == null) return;
    setState(() => _selectingPlan = true);
    try {
      // Every new session runs the ONE canonical adaptive five-ring plan:
      // 36 primary targets on the 0°/±30° rings plus 8 polar targets at
      // ±65°, with target ids equal to the connected-sector capture order.
      // The retired plan-version selection (V4/V11/26/30/38/56) is gone;
      // historical sessions are restored from their persisted plan metadata
      // and are never re-planned.
      final count = kSphereTargetCount;
      final version = sitewisePlanVersionForCount(count);
      // The saved session is authoritative, even if it has zero frames.
      final saved = await sessions.createSession(
        sessionId: id,
        propertyId: int.tryParse(widget.request.propertyId),
        requiredTargetCount: count,
      );
      if (!mounted) return;
      setState(() {
        _requiredTargetCount = saved.requiredTargetCount;
        _planVersion = saved.capturePlanVersion;
        _total = saved.requiredTargetCount;
        _guideCompleted = true;
      });
      // Defensive: the store derives the version for a 44-target session, so
      // it must be the canonical plan. If a future store change breaks that,
      // fail loudly here rather than capturing against unexpected geometry.
      if (_planVersion != version) {
        throw StateError(
          'The session store saved plan $_planVersion for a new capture; '
          'expected the canonical plan $version.',
        );
      }
    } on Object catch (error) {
      CaptureLog.log('Capture plan could not be saved: $error');
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Could not save the capture plan. Please try again.'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _selectingPlan = false);
    }
  }

  /// Deletes the legacy 26-point station and its manifest mirror, so the
  /// 38-point flow starts from an empty directory. Only the station subtree is
  /// removed — the tour record and anything else in the tour directory stay.
  Future<void> _purgeLegacyCapture(
    String tourId, {
    required String stationId,
  }) async {
    try {
      final root = await ServiceLocator.frameStore.tourRoot(tourId);
      final stationDir = Directory(p.join(root, 'ar_capture', stationId));
      if (await stationDir.exists()) {
        await stationDir.delete(recursive: true);
      }
      await ServiceLocator.frameStore.saveManifest(
        tourId,
        const <int, manifest.CapturedFrame>{},
      );
      CaptureLog.log(
        'Legacy 26-point capture cleared for station $stationId in tour $tourId',
      );
    } catch (error) {
      CaptureLog.log('Legacy capture could not be cleared: $error');
      if (!mounted) return;
      setState(() {
        _setupError =
            'The previous capture could not be cleared, so the '
            '$kSphereTargetCount-point capture was not started: ${readableFailure(error, fallback: 'storage error')}';
        _preparing = false;
      });
    }
  }

  /// The tour record carries the real number of confirmed frames, so the
  /// preview and the owner's listings never claim progress that was not saved.
  Future<void> _syncFrameCount(String tourId, int count) async {
    try {
      final tour = await ServiceLocator.tourRepo.tourById(tourId);
      if (tour == null || tour.frameCount == count) return;
      await ServiceLocator.tourRepo.updateTour(
        tour.copyWith(frameCount: count, sceneCount: count),
      );
    } catch (error) {
      CaptureLog.log('Frame count could not be recorded: $error');
    }
  }

  /// Resumes an interrupted draft workflow after the app was closed with all
  /// 38 originals on disk.
  ///
  /// The device panorama is canonical, so the resume order mirrors the fresh
  /// capture: if the previous launch already stitched the panorama, that file
  /// becomes the draft; if it never got to stitch, the same on-device
  /// pipeline runs here first. Every not-yet-confirmed photograph (including
  /// any captured before the queue existed) is reconciled into the queue,
  /// which then drains in the background. Nothing is re-captured and the
  /// server is never asked to stitch.
  Future<void> _resumeDraftFlow(
    List<CapturedFrame> restoredFrames,
    CaptureSession? restoredSession,
  ) async {
    final tourId = _tourId;
    final sessions = _sessions;
    final repository = _repository;
    if (tourId == null || sessions == null || repository == null) return;
    final stationId = _stationId ?? tourId;
    final propertyId = int.tryParse(widget.request.propertyId);
    final saved = await sessions.getSession(stationId);
    // Adaptive and 56-target sessions are stitched by the backend worker from
    // the originals. A resumed one must go straight back to waiting on that
    // job: stitching locally would produce a second, different panorama and
    // the panorama endpoint refuses it for these modes anyway.
    final planVersion =
        saved?.capturePlanVersion ??
        restoredSession?.capturePlanVersion ??
        _planVersion;
    if ((saved?.requiredTargetCount ?? restoredSession?.requiredTargetCount) ==
                56 &&
            planVersion == kSphereEnhancedPlanVersion ||
        planIsBackendStitched(planVersion)) {
      await _completeEnhanced();
      return;
    }

    // Recovery never re-uploads what the backend already confirmed.
    var frames = restoredFrames;
    if (frames.isEmpty) {
      frames = await sessions.loadFrames(stationId);
    }
    await _uploadQueue?.reconcileFrames(frames, propertyId: propertyId);

    final stitched = restoredSession?.localPanoramaPath;
    if (stitched != null &&
        stitched.isNotEmpty &&
        await File(stitched).exists()) {
      _panoramaPath = stitched;
      await _savePanoramaDraft(stitched);
      return;
    }
    if (mounted) {
      setState(() {
        _handoffStage = BackendHandoffStage.processing;
        _processed = _requiredTargetCount;
        _total = _requiredTargetCount;
        _failure = null;
        _failureKind = null;
      });
    }
    try {
      final records = await repository.loadRecords(stationId);
      final result =
          await const PanoramaGenerationService(
            EquirectangularStitcher(),
          ).generate(
            records: records,
            total: saved?.requiredTargetCount ?? kSphereTargetCount,
            onStage: (String stage) {
              // Diagnostic only. The stitcher's stage wording ("Matching
              // overlaps: 12/38 pairs") is image-processing jargon; it is
              // logged and the screen keeps one plain sentence.
              CaptureLog.log('STITCH_STAGE: $stage');
            },
          );
      if (!result.success || result.panoramaPath == null) {
        if (mounted) {
          setState(() {
            _handoffStage = null;
            _failureKind = 'stitch';
            _failure =
                'We couldn\u2019t create your panorama. Your photographs are saved.';
          });
        }
        return;
      }
      _panoramaPath = result.panoramaPath;
      await sessions.savePanorama(
        sessionId: stationId,
        localPanoramaPath: result.panoramaPath,
        status: PanoramaGenerationStatus.ready,
        error: null,
      );
    } on Object catch (error, stack) {
      CaptureLog.log('Device stitch on resume failed: $error');
      CaptureLog.log('Device stitch on resume stack: $stack');
      if (mounted) {
        setState(() {
          _handoffStage = null;
          _failureKind = 'stitch';
          _failure =
              'We couldn\u2019t create your panorama. Your photographs are saved.';
        });
      }
      return;
    }
    await _savePanoramaDraft(_panoramaPath!);
  }

  /// The capture engine reports every planned photograph durable. Plan-driven
  /// sessions go straight to the backend handoff; the retired 38-target plan
  /// still finishes through the legacy device stitch on the saved originals.
  ///
  /// A canonical session at exactly the 44-target baseline pauses first: the
  /// coverage review measures the ceiling and floor bands from what was
  /// actually photographed, and only continues to the handoff when the
  /// geometry says nothing is missing — or when the agent declines the extra
  /// photographs. A session already extended (45/46 targets) goes straight
  /// through: its supplements were authorised deliberately.
  Future<void> _onCaptureEngineComplete() async {
    if (_isBackendStitched) {
      if (!_coverageReviewDone &&
          _planVersion == kSphereCapturePlanVersion &&
          _requiredTargetCount == kCanonicalCapturePlanTargetCount) {
        final needsReview = await _evaluateSupplementNeed();
        if (needsReview) {
          if (mounted) setState(() => _coverageReviewActive = true);
          return;
        }
      }
      await _completeEnhanced();
      return;
    }
    final sessions = _sessions;
    final id = _stationId ?? _tourId;
    if (sessions == null || id == null) return;
    await _resumeDraftFlow(
      await sessions.loadFrames(id),
      await sessions.getSession(id),
    );
  }

  /// Whether the coverage decision has already been made for this attempt.
  bool get _coverageReviewDone =>
      _requiredTargetCount > kCanonicalCapturePlanTargetCount ||
      _supplementAssessment != null;

  /// Measures the ceiling/floor bands from the saved frames' plan rows.
  ///
  /// Returns `true` when the review screen must be shown (a supplement is
  /// needed); `false` when the measured geometry needs nothing, in which case
  /// the assessment is still kept for the record.
  Future<bool> _evaluateSupplementNeed() async {
    final sessions = _sessions;
    final id = _stationId ?? _tourId;
    if (sessions == null || id == null) return false;
    try {
      final frames = await sessions.loadFrames(id);
      final targets = buildSitewiseSessionTargets(
        _requiredTargetCount,
        planVersion: _planVersion,
      );
      final directionsBydId = <int, Vec3>{
        for (final target in targets) target.targetId: target.direction,
      };
      final aims = <Vec3>[
        for (final frame in frames)
          if (directionsBydId[frame.targetId] != null)
            directionsBydId[frame.targetId]!,
      ];
      final assessment = assessSupplementNeed(
        aimDirections: aims,
        alreadyCapturedTargetIds: {
          for (final frame in frames) frame.targetId,
        },
      );
      _supplementAssessment = assessment;
      return assessment.anyNeeded;
    } on Object catch (error) {
      // A failed pre-check must not block the handoff: the backend worker
      // measures the real coverage anyway, and its report is the verdict a
      // panorama is judged against.
      CaptureLog.log('Coverage pre-check failed: $error');
      return false;
    }
  }

  /// The agent chose to capture the extra ceiling/floor photographs.
  ///
  /// Order matters: the backend session must exist (with its stored 44-target
  /// plan) before the supplements endpoint can extend it, so this opens the
  /// session idempotently with the SAME attempt key the upload queue uses,
  /// authorises the targets server-side, then raises the local manifest so
  /// the capture screen resumes under the extended geometry.
  Future<void> _authorizeAndCaptureSupplements() async {
    if (_authorizingSupplements) return;
    final sessions = _sessions;
    final tourId = _tourId;
    final stationId = _stationId ?? _tourId;
    final propertyId = int.tryParse(widget.request.propertyId);
    if (sessions == null || tourId == null || stationId == null) return;
    if (propertyId == null || !MobileConfig.usesLiveApi) {
      // Without a live backend there is nothing to authorise against; the
      // honest path is the ordinary handoff, whose report will show the thin
      // band. Say so instead of silently pretending it worked.
      if (mounted) {
        setState(() {
          _supplementError =
              'The extra ceiling/floor photographs need the Sitewise '
              'connection. Your capture continues without them.';
        });
      }
      return;
    }
    final requested = _supplementAssessment?.requestedTargetIds ?? const <int>[];
    if (requested.isEmpty) {
      await _continueAfterReview();
      return;
    }
    setState(() {
      _authorizingSupplements = true;
      _supplementError = null;
    });
    try {
      final coordinator = BackendCaptureCoordinator(
        client: ServiceLocator.apiClient,
        store: sessions,
      );
      // Open the backend session first — idempotently, under the queue's
      // attempt key, so the later handoff resolves the SAME session.
      final attemptKey = await FrameUploadQueue.attemptKeyFor(
        ServiceLocator.frameStore,
        tourId,
        stationId: stationId,
      );
      final sessionId = await coordinator.ensureSession(
        stationId: stationId,
        propertyId: propertyId,
        attemptKey: attemptKey,
        plan: planForSessionTargets(_requiredTargetCount, _planVersion),
      );
      final result = await coordinator.authorizeSupplementaryTargets(
        sessionId: sessionId,
        targetIds: requested,
      );
      if (result == null) {
        if (mounted) {
          setState(() {
            _authorizingSupplements = false;
            _supplementError =
                'The extra target could not be authorised. Your photographs '
                'are safe — you can continue without it or try again.';
          });
        }
        return;
      }
      final authorised = result['authorisedTargetIds'];
      final extendedCount =
          (result['expectedFrames'] as num?)?.toInt() ??
          _requiredTargetCount + requested.length;
      // The local manifest follows the backend's answer, never the request:
      // an id already carried is a no-op server-side.
      await sessions.extendRequiredTargetCount(
        sessionId: stationId,
        count: extendedCount,
      );
      setState(() {
        _requiredTargetCount = extendedCount;
        _total = extendedCount;
        _sessionTargets = buildSitewiseSessionTargets(
          extendedCount,
          planVersion: _planVersion,
        );
        _supplementAssessment = null;
        _coverageReviewActive = false;
        _authorizingSupplements = false;
        if (authorised is List && authorised.isEmpty) {
          _supplementError =
              'The target was already authorised; continue capturing it.';
        }
      });
      CaptureLog.log(
        'Supplementary targets authorised; the manifest now expects '
        '$extendedCount frames.',
      );
    } on Object catch (error) {
      CaptureLog.log('Supplement capture could not start: $error');
      if (mounted) {
        setState(() {
          _authorizingSupplements = false;
          _supplementError =
              'The extra target could not be authorised: '
              '${readableFailure(error, fallback: 'service error')}';
        });
      }
    }
  }

  /// The agent declines the extra photographs: continue to the ordinary
  /// handoff. The backend's measured coverage report will carry the same thin
  /// band this review measured — nothing is hidden.
  Future<void> _continueAfterReview() async {
    if (mounted) {
      setState(() => _coverageReviewActive = false);
    }
    await _completeEnhanced();
  }

  /// The backend handoff driver for a completed plan-driven capture.
  ///
  /// This used to call `queue.resume()` and then *immediately* check
  /// `panoramaSyncStatus` / `hasPanorama` / the local file. `resume()` only
  /// starts the drain, so the check ran before anything had happened and the
  /// screen fell through to "Retry Handoff" — while the backend was working
  /// perfectly. Worse, the old `finishEnhanced` polled for six minutes inside
  /// the drain and then threw, so a slow-but-healthy job always ended in that
  /// same failure.
  ///
  /// The handoff is now driven by [FrameUploadQueue.completeHandoff], which
  /// reports the real stage and returns `pending` — not `failed` — while the
  /// worker is still processing. Only a genuine failure reaches the Retry
  /// action, and that action resumes the same job rather than creating a new
  /// one.
  Future<void> _completeEnhanced() async {
    if (_draftRunning) return;
    final queue = _uploadQueue;
    final sessions = _sessions;
    final id = _stationId ?? _tourId;
    if (queue == null || sessions == null || id == null) return;
    final future = () async {
      try {
        if (mounted) {
          setState(() {
            _resumedComplete = true;
            _handoffStage = BackendHandoffStage.processing;
            _failure = null;
            _failureKind = null;
            _statusLine = 'Saving photographs…';
            // Counts are read from the device and the queue below; never
            // present the requirement as if it were already achieved.
            _processed = 0;
            _captured = 0;
            _total = _requiredTargetCount;
          });
        }
        final savedFrames = await sessions.loadFrames(id);
        final counts = await queue.captureCounts();
        if (mounted) {
          setState(() {
            _captured = counts.captured;
            _processed = counts.persisted;
            _total = counts.total;
          });
        }
        await queue.reconcileFrames(
          savedFrames,
          propertyId: int.tryParse(widget.request.propertyId),
        );
        // Up to three follow passes. A pass returns `pending` when the worker
        // is still running, which is a normal state, not an error: pause and
        // follow the same job again. Nothing here creates a second job, and
        // nothing here reports a failure for a job that is merely slow.
        for (var pass = 0; pass < 3; pass++) {
          if (!mounted) return;
          final outcome = await queue.completeHandoff(
            onStage: (stage, message) {
              if (!mounted) return;
              setState(() {
                _handoffStage = BackendHandoffStage.processing;
                _statusLine = message;
              });
            },
          );
          if (outcome.ready) {
            if (mounted) {
              setState(() {
                _handoffStage = BackendHandoffStage.ready;
                _statusLine = 'Review your new panorama…';
                _panoramaPath = outcome.localPath;
              });
            }
            final propertyId = int.tryParse(widget.request.propertyId);
            if (propertyId == null ||
                outcome.localPath == null ||
                outcome.localPath!.isEmpty ||
                outcome.panoramaId == null ||
                outcome.panoramaId!.isEmpty ||
                outcome.sessionId == null ||
                outcome.sessionId!.isEmpty) {
              _returnAfterCapture();
              return;
            }
            await _reviewCandidate(
              sessionId: outcome.sessionId!,
              propertyId: propertyId,
              candidatePath: outcome.localPath!,
              candidatePanoramaId: outcome.panoramaId!,
              qualityStatus: outcome.verificationStatus,
            );
            return;
          }
          if (outcome.pending) {
            if (mounted) {
              setState(() => _statusLine = outcome.message ?? _statusLine);
            }
            if (pass < 2) {
              await Future<void>.delayed(const Duration(seconds: 20));
              continue;
            }
            // Still running after the follow budget: keep the screen in its
            // working state with the honest message. The user can leave and
            // come back — the job is durable and the preview resumes it.
            if (mounted) {
              setState(() {
                _handoffStage = BackendHandoffStage.processing;
                _statusLine =
                    'Your panorama is still being created. You can leave this '
                    'screen — it will be here when you come back.';
              });
            }
            return;
          }
          // A genuine failure.
          if (mounted) {
            setState(() {
              _failure =
                  outcome.message ?? 'The panorama could not be created.';
              _failureKind = outcome.failureKind ?? _classifyFailure(_failure!);
              _handoffStage = null;
              _statusLine = null;
            });
          }
          return;
        }
      } on Object catch (error) {
        CaptureLog.log('Enhanced capture could not finish: $error');
        if (mounted) {
          setState(() {
            _failure = 'Your photos are saved. Retry to finish the panorama.';
            _failureKind = _classifyFailure('$error');
            _handoffStage = null;
            _statusLine = null;
          });
        }
      }
    }();
    _draftFuture = future;
    try {
      await future;
    } finally {
      if (identical(_draftFuture, future)) _draftFuture = null;
      if (mounted) setState(() {});
    }
  }

  /// Resolves the candidate-review state for one station from the
  /// authoritative sources: the candidate id comes from the durable queue
  /// document, the active panorama id comes from FastAPI. `pending` is true
  /// whenever a confirmed candidate is NOT the active panorama — including
  /// when the active id could not be read, because reopening the review is
  /// always the safe direction and never silently skips it. `sessionId` /
  /// `candidatePath` are null when the candidate cannot be reviewed
  /// directly, in which case the caller falls back to the handoff
  /// handshake, which re-reads everything from the backend.
  Future<
    ({
      bool pending,
      String? candidateId,
      String? sessionId,
      String? candidatePath,
    })
  >
  _candidateState(String tourId, String stationId) async {
    const none = (
      pending: false,
      candidateId: null,
      sessionId: null,
      candidatePath: null,
    );
    if (!MobileConfig.usesLiveApi) return none;
    String? candidateId;
    try {
      final state = await FrameUploadQueue.readState(
        ServiceLocator.frameStore,
        tourId,
        stationId: stationId,
      );
      candidateId = state.panorama?.panoramaId;
    } on Object catch (error) {
      CaptureLog.log('Candidate queue state could not be read: $error');
    }
    if (candidateId == null || candidateId.isEmpty) return none;
    final propertyId = int.tryParse(widget.request.propertyId);
    final activeId = propertyId != null
        ? await _activePanoramaId(propertyId)
        : null;
    if (activeId != null && activeId == candidateId) {
      // The candidate was accepted; it IS the active panorama.
      return none;
    }
    try {
      final session = await _sessions?.getSession(stationId);
      final sessionId = session?.backendSessionId;
      final candidatePath = session?.localPanoramaPath;
      if (sessionId != null &&
          sessionId.isNotEmpty &&
          candidatePath != null &&
          candidatePath.isNotEmpty &&
          await File(candidatePath).exists()) {
        return (
          pending: true,
          candidateId: candidateId,
          sessionId: sessionId,
          candidatePath: candidatePath,
        );
      }
    } on Object catch (error) {
      CaptureLog.log('Candidate session record could not be read: $error');
    }
    return (
      pending: true,
      candidateId: candidateId,
      sessionId: null,
      candidatePath: null,
    );
  }

  Future<String?> _activePanoramaId(int propertyId) async {
    try {
      final response = await ServiceLocator.apiClient.get(
        '/api/v1/provider-flow/properties/$propertyId/inspection',
      );
      final data = response['data'];
      if (data is Map && data['panorama_id'] is String) {
        final id = (data['panorama_id'] as String).trim();
        return id.isEmpty ? null : id;
      }
    } on Object catch (error) {
      CaptureLog.log('Active panorama lookup failed: $error');
    }
    return null;
  }

  /// Shows the interactive candidate preview. Viewing never activates the
  /// candidate; only the explicit Use this panorama action does. Advisory
  /// quality warnings from the backend's stored verification are fetched
  /// and displayed — they inform the Agent's manual recapture decision but
  /// never gate the acceptance, and their absence never blocks the review.
  Future<void> _reviewCandidate({
    required String sessionId,
    required int propertyId,
    required String candidatePath,
    required String candidatePanoramaId,
    String? qualityStatus,
  }) async {
    final sessions = _sessions;
    if (sessions == null) return;
    final activeId = await _activePanoramaId(propertyId);
    // Advisory quality evidence (existing backend verification only — no
    // new thresholds): a pass is stated plainly, warnings are named so the
    // Agent can decide whether to recapture. A failed read is not evidence.
    String? qualityLine;
    try {
      final response = await ServiceLocator.apiClient.get(
        '/api/v1/360/sessions/$sessionId/quality',
      );
      final quality = response['quality'];
      final panoramaQuality = quality is Map ? quality['panorama'] : null;
      if (panoramaQuality is Map) {
        final verdict = '${panoramaQuality['verdict'] ?? ''}';
        final warnings =
            (panoramaQuality['warning_count'] as num?)?.toInt() ?? 0;
        final errors = (panoramaQuality['error_count'] as num?)?.toInt() ?? 0;
        qualityLine = verdict == 'pass' && warnings == 0 && errors == 0
            ? 'Quality checks passed — no warnings.'
            : 'Quality advisory: $verdict'
                  '${warnings > 0 ? ' · $warnings warning(s)' : ''}'
                  '${errors > 0 ? ' · $errors issue(s)' : ''} — you decide '
                  'whether to recapture.';
      }
    } on Object {
      // The quality read is advisory; its absence never blocks the review.
    }
    if (!mounted) return;
    final accepted = await Navigator.of(context).push<bool>(
      MaterialPageRoute<bool>(
        builder: (_) => PanoramaCandidateReviewScreen(
          candidatePath: candidatePath,
          candidatePanoramaId: candidatePanoramaId,
          sessionId: sessionId,
          activePanoramaId: activeId,
          qualityStatus: qualityLine ?? qualityStatus,
          onConfirm: () async {
            final coordinator = BackendCaptureCoordinator(
              client: ServiceLocator.apiClient,
              store: sessions,
            );
            await coordinator.acceptPanoramaCandidate(
              sessionId: sessionId,
              panoramaId: candidatePanoramaId,
              expectedActivePanoramaId: activeId,
            );
            // Only after the backend committed the active reference does the
            // local draft pointer move to the accepted file.
            final tour = await ServiceLocator.tourRepo.tourById(_tourId ?? '');
            if (tour != null) {
              await ServiceLocator.tourRepo.updateTour(
                tour.copyWith(
                  panoramaPath: candidatePath,
                  status: VirtualTourStatus.ready,
                ),
              );
            }
            await sessions.savePanorama(
              sessionId: sessionId,
              localPanoramaPath: candidatePath,
              status: PanoramaGenerationStatus.ready,
              error: null,
            );
          },
          onCancel: () async {
            final coordinator = BackendCaptureCoordinator(
              client: ServiceLocator.apiClient,
              store: sessions,
            );
            await coordinator.cancelCaptureSession(sessionId);
            await _uploadQueue?.discardPanoramaCandidate();
            await sessions.savePanorama(
              sessionId: sessionId,
              localPanoramaPath: null,
              status: PanoramaGenerationStatus.failed,
              error: 'Recapture cancelled',
            );
          },
        ),
      ),
    );
    if (!mounted) return;
    // A back gesture also returns false: it leaves the candidate unconfirmed
    // and preserved, but still returns to the inspection screen.
    if (accepted == true || accepted == false) {
      _returnAfterCapture();
    }
  }

  Future<void> _onPanoramaReady(String panoramaPath) async {
    _panoramaPath = panoramaPath;
    if (_draftFuture != null || !MobileConfig.usesLiveApi) return;
    final future = _savePanoramaDraft(panoramaPath);
    _draftFuture = future;
    unawaited(
      future.whenComplete(() {
        if (identical(_draftFuture, future)) _draftFuture = null;
      }),
    );
    await future;
  }

  Future<void> _savePanoramaDraft(String panoramaPath) async {
    final tourId = _tourId;
    if (tourId == null) return;
    final propertyId = int.tryParse(widget.request.propertyId);
    if (propertyId == null) {
      if (mounted) {
        setState(() {
          _failure =
              'The property draft must be saved before the panorama can be '
              'attached to it. Your photographs and the panorama are kept '
              'on this device.';
        });
      }
      return;
    }
    if (mounted) {
      setState(() {
        _failure = null;
        _failureKind = null;
        _handoffStage = BackendHandoffStage.captured;
        _processed = _requiredTargetCount;
        _total = _requiredTargetCount;
      });
    }

    // Layer A — attach the draft to the tour record so the property detail
    // and the preview both find it after leaving this screen.
    try {
      final tour = await ServiceLocator.tourRepo.tourById(tourId);
      if (tour != null &&
          (tour.panoramaPath != panoramaPath ||
              tour.status != VirtualTourStatus.ready)) {
        await ServiceLocator.tourRepo.updateTour(
          tour.copyWith(
            panoramaPath: panoramaPath,
            status: VirtualTourStatus.ready,
          ),
        );
      }
    } on Object catch (error) {
      CaptureLog.log('Tour draft could not record the panorama: $error');
    }

    // Enqueue persists the upload record and starts the background worker.
    try {
      await _uploadQueue?.enqueuePanorama(panoramaPath, propertyId: propertyId);
      _uploadQueue?.resumeInBackground();
    } on Object catch (error) {
      CaptureLog.log('Saved panorama could not be queued: $error');
    }

    _returnAfterCapture();
  }

  /// The per-photograph upload hook: fired by the capture controller after
  /// each JPEG is safely on disk. Queueing is fire-and-forget — a slow
  /// network never blocks the next capture target.
  void _onFrameSaved(CapturedFrame frame) {
    final queue = _uploadQueue;
    if (queue == null) return;
    final propertyId = int.tryParse(widget.request.propertyId);
    unawaited(
      queue
          .enqueueFrame(frame, propertyId: propertyId)
          .catchError(
            (Object error) =>
                CaptureLog.log('Saved photo could not be queued: $error'),
          ),
    );
  }

  /// The single recovery action that fits the ACTUAL failure. A slow but
  /// healthy job produces no failure at all, so it never offers a button.
  ({String label, IconData icon, VoidCallback action})? _recoveryAction() {
    final failure = _failure;
    if (failure == null) return null;
    final kind = _failureKind ?? _classifyFailure(failure);
    final queue = _uploadQueue;
    switch (kind) {
      case 'coverage':
        return (
          label: 'Capture Missing Areas',
          icon: Icons.add_a_photo_outlined,
          action: _resumeCaptureForMissingTargets,
        );
      case 'connection':
        return (
          label: 'Retry Connection',
          icon: Icons.wifi_find_outlined,
          // Reconnect, finish the confirmed manifest, then carry straight on
          // to processing — no second button for the agent to find.
          action: () => unawaited(() async {
            await queue?.resume();
            await _completeEnhanced();
          }()),
        );
      case 'cloud':
        return (
          label: 'Retry Cloud Sync',
          icon: Icons.cloud_upload_outlined,
          action: () =>
              unawaited(queue?.retryCloudSync() ?? Future<int>.value(0)),
        );
      case 'download':
        return (
          label: 'Retry Download',
          icon: Icons.download_outlined,
          action: () => unawaited(_completeEnhanced()),
        );
      case 'upload':
        return (
          label: 'Retry Upload',
          icon: Icons.cloud_upload_outlined,
          action: () => unawaited(() async {
            await queue?.resume();
            await _completeEnhanced();
          }()),
        );
      case 'stitch':
        return (
          label: 'Retry Panorama Generation',
          icon: Icons.auto_awesome_outlined,
          action: () =>
              unawaited(_resumeDraftFlow(const <CapturedFrame>[], null)),
        );
      default:
        return (
          label: 'Retry Panorama Generation',
          icon: Icons.refresh,
          action: () => unawaited(_completeEnhanced()),
        );
    }
  }

  /// Failure-kind fallback for exceptions the queue did not classify.
  String _classifyFailure(String message) {
    final text = message.toLowerCase();
    if (text.contains('cloud') || text.contains('supabase')) return 'cloud';
    if (text.contains('download') || text.contains('saved to this device')) {
      return 'download';
    }
    if (text.contains('missing') ||
        text.contains('coverage') ||
        text.contains('recapture')) {
      return 'coverage';
    }
    if (text.contains('connect') ||
        text.contains('network') ||
        text.contains('service error')) {
      return 'connection';
    }
    if (text.contains('upload')) return 'upload';
    return 'generation';
  }

  /// Re-enters the SAME capture station for the targets still missing.
  /// The controller restores the saved manifest and photographs, so nothing
  /// is recaptured unnecessarily and no second session is created.
  void _resumeCaptureForMissingTargets() {
    if (!mounted) return;
    setState(() {
      _resumedComplete = false;
      _handoffStage = null;
      _failure = null;
      _failureKind = null;
      _statusLine = null;
      _coverageReviewActive = false;
      _guideCompleted = true;
    });
  }

  /// Return to the inspection route after the saved panorama is ready.
  /// The inspection screen owns the review and submission workflow and reloads
  /// its persisted tour data when this route completes.
  void _returnAfterCapture() {
    if (_returnedAfterCapture ||
        !mounted ||
        ModalRoute.of(context)?.isCurrent != true) {
      return;
    }
    _returnedAfterCapture = true;
    // Capture (and its processing follow-up) is complete: the screen-awake
    // request ends here as well as at disposal.
    unawaited(ScreenAwake.allowSleep());
    final navigator = Navigator.of(context);
    if (navigator.canPop()) {
      navigator.pop(true);
    } else {
      navigator.pushReplacementNamed(
        '/provider/inspection',
        arguments: widget.request.propertyId,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final repository = _repository;
    if (_setupError != null) {
      return Scaffold(
        appBar: AppBar(title: const Text('360° capture')),
        body: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              const Icon(Icons.threesixty_outlined, size: 48),
              const SizedBox(height: 12),
              Text(_setupError!, textAlign: TextAlign.center),
              const SizedBox(height: 16),
              if (_setupCanStartFresh) ...[
                SitewiseButton(
                  label: _freshStartInProgress
                      ? 'Archiving the old capture…'
                      : 'Start a new capture',
                  icon: Icons.camera_alt_outlined,
                  onPressed: _freshStartInProgress
                      ? null
                      : () => unawaited(_startFreshCapture()),
                ),
                const SizedBox(height: 12),
                SitewiseSecondaryButton(
                  label: 'Back',
                  icon: Icons.arrow_back_rounded,
                  onPressed: () => Navigator.of(context).pop(),
                ),
              ] else
                SitewiseButton(
                  label: 'Back',
                  onPressed: () => Navigator.of(context).pop(),
                ),
            ],
          ),
        ),
      );
    }
    if (_preparing || repository == null || _sessions == null) {
      return const Scaffold(
        backgroundColor: Colors.black,
        body: Center(child: CircularProgressIndicator()),
      );
    }

    // Completed capture, real backend processing and a finished tour share
    // one honest processing screen with the backend's own stage labels.
    // Recovery actions appear only for an actual failure.
    if (_resumedComplete || _handoffStage != null || _failure != null) {
      return _ProcessingStatusScreen(
        isReady: _handoffStage == BackendHandoffStage.ready,
        capturedCount: _captured,
        persistedCount: _processed,
        totalCount: _total,
        statusLine: _statusLine,
        failure: _failure,
        recovery: _recoveryAction(),
        // A plan-driven capture retries by resuming the SAME backend job:
        // uploads that are already confirmed are skipped, and an existing
        // panorama is downloaded rather than generated again.
        onView: _draftRunning ? null : _returnAfterCapture,
        onBack: _draftRunning ? null : () => Navigator.of(context).pop(),
      );
    }

    // Pre-capture instruction screen from the existing AR guide. The host
    // remains mounted so property, tour and frame-session state stay intact.
    // There is no plan selection: every new session runs the canonical
    // adaptive five-ring plan, so the guide starts the capture directly.
    if (!_guideCompleted) {
      return CaptureGuideScreen(
        showStartAction: true,
        onStartCapture: () => unawaited(_beginCapture()),
      );
    }
    // The coverage verification screen, shown once between the completed
    // 44-target tour and the first handoff. It states the measured ceiling
    // and floor band figures and lets the agent explicitly start (or decline)
    // the supplementary photographs — never a new capture mode, never a
    // silent retake.
    if (_coverageReviewActive && _supplementAssessment != null) {
      return _SupplementReviewScreen(
        assessment: _supplementAssessment!,
        busy: _authorizingSupplements,
        error: _supplementError,
        onCaptureSupplements: () =>
            unawaited(_authorizeAndCaptureSupplements()),
        onContinue: () => unawaited(_continueAfterReview()),
      );
    }

    final captureStationId = _stationId ?? _tourId;
    if (captureStationId == null) {
      return const Scaffold(
        backgroundColor: Colors.black,
        body: Center(child: CircularProgressIndicator()),
      );
    }
    // An extended session resumes under its own 45/46-target geometry; the
    // count in the key forces a fresh controller when the manifest grows, so
    // the guidance never keeps aiming at the finished 44-target tour.
    final List<SphereTargetSpec>? sessionTargets =
        _sessionTargets ??
        (_requiredTargetCount == kCanonicalCapturePlanTargetCount
            ? null
            : buildSitewiseSessionTargets(
                _requiredTargetCount,
                planVersion: _planVersion,
              ));
    return SphereCaptureScreen(
      // A keyed rebuild guarantees an explicit new capture gets a NEW
      // controller instead of reusing the failed one and its subscriptions.
      key: ValueKey<String>('sphere-$captureStationId-$_requiredTargetCount'),
      autoStart: true,
      planVersion: _planVersion,
      targets: sessionTargets,
      sessionId: captureStationId,
      repository: repository,
      sessions: _sessions,
      // Plan-driven captures hand off to the backend worker; the retired
      // 38-target plan still finishes through the legacy device stitch.
      onCaptureComplete: () => unawaited(_onCaptureEngineComplete()),
      // Every photograph is queued for Supabase upload the moment it lands.
      onFrameSaved: _onFrameSaved,
      // An unreadable saved plan is recovered explicitly here. The host
      // archives the old station before rebuilding this screen, so the
      // previous photographs and uploads remain intact.
      onStartNewCapture: () => unawaited(_startFreshCapture()),
    );
  }
}

/// The coverage verification screen between the 44-target tour and the
/// handoff.
///
/// It shows the measured ceiling and floor band coverage — the same ±55°
/// bands the backend report uses — and two explicit actions: capture the
/// supplementary photograph(s), or continue without them. The wording of the
/// headline is the specification's: "Additional ceiling or floor photographs
/// are needed to complete your 360° panorama." Nothing here is invented: the
/// figures come from the plan geometry and the documented lens, and the final
/// verdict on the stitched panorama comes from the backend worker.
class _SupplementReviewScreen extends StatelessWidget {
  const _SupplementReviewScreen({
    required this.assessment,
    required this.busy,
    required this.error,
    required this.onCaptureSupplements,
    required this.onContinue,
  });

  final SphereSupplementAssessment assessment;
  final bool busy;
  final String? error;
  final VoidCallback onCaptureSupplements;
  final VoidCallback onContinue;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      backgroundColor: CaptureColors.cameraChrome,
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 16, 24, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  const Icon(
                    Icons.threesixty,
                    color: CaptureColors.accentOnDark,
                    size: 26,
                  ),
                  const SizedBox(width: 8),
                  Text(
                    'SiteWise',
                    style: TextStyle(
                      color: Colors.white.withValues(alpha: 0.92),
                      fontSize: 15,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.2,
                    ),
                  ),
                  const SizedBox(width: 6),
                  const Text(
                    'Coverage check',
                    style: TextStyle(color: CaptureColors.mutedOnDark, fontSize: 15),
                  ),
                ],
              ),
              const Spacer(flex: 1),
              Icon(
                assessment.anyNeeded
                    ? Icons.add_a_photo_outlined
                    : Icons.check_circle_outline,
                color: assessment.anyNeeded
                    ? CaptureColors.accentOnDark
                    : Colors.greenAccent,
                size: 52,
              ),
              const SizedBox(height: 16),
              Text(
                assessment.anyNeeded
                    ? 'Additional ceiling or floor photographs are needed to '
                        'complete your 360° panorama.'
                    : 'Coverage looks complete.',
                textAlign: TextAlign.center,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 18,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 10),
              Text(
                assessment.message,
                textAlign: TextAlign.center,
                style: const TextStyle(
                  color: CaptureColors.mutedOnDark,
                  fontSize: 14,
                  height: 1.4,
                ),
              ),
              const SizedBox(height: 20),
              _BandRow(
                label: 'Ceiling',
                coverage: assessment.ceiling,
                needed: assessment.ceilingNeeded,
              ),
              const SizedBox(height: 8),
              _BandRow(
                label: 'Floor',
                coverage: assessment.floor,
                needed: assessment.floorNeeded,
              ),
              if (error != null) ...[
                const SizedBox(height: 16),
                Text(
                  error!,
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    color: Colors.orangeAccent,
                    fontSize: 13,
                    height: 1.4,
                  ),
                ),
              ],
              const Spacer(flex: 2),
              if (assessment.anyNeeded) ...[
                SitewiseButton(
                  label: busy
                      ? 'Authorising the extra target…'
                      : 'Capture the extra photograph${assessment.requestedTargetIds.length > 1 ? 's' : ''}',
                  icon: Icons.camera_alt_outlined,
                  onPressed: busy ? null : onCaptureSupplements,
                ),
                const SizedBox(height: 12),
                SitewiseSecondaryButton(
                  label: 'Continue without them',
                  icon: Icons.arrow_forward_rounded,
                  onPressed: busy ? null : onContinue,
                ),
              ] else ...[
                SitewiseButton(
                  label: 'Continue',
                  icon: Icons.arrow_forward_rounded,
                  onPressed: busy ? null : onContinue,
                ),
              ],
              const SizedBox(height: 8),
              Text(
                'The final coverage figures come from the stitching report, '
                'measured on the actual photographs.',
                textAlign: TextAlign.center,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: Colors.white.withValues(alpha: 0.55),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// One measured band on the review screen: label, single/double coverage and
/// whether the supplement is suggested.
class _BandRow extends StatelessWidget {
  const _BandRow({
    required this.label,
    required this.coverage,
    required this.needed,
  });

  final String label;
  final SphereBandCoverage coverage;
  final bool needed;

  @override
  Widget build(BuildContext context) {
    final single = (coverage.single * 100).toStringAsFixed(1);
    final double2 = (coverage.doubleCoverage * 100).toStringAsFixed(1);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.06),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          SizedBox(
            width: 76,
            child: Text(
              label,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 14,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          Expanded(
            child: Text(
              'covered $single% · seam overlap $double2%',
              style: const TextStyle(
                color: CaptureColors.mutedOnDark,
                fontSize: 13,
              ),
            ),
          ),
          Text(
            needed ? 'extra photo needed' : 'ok',
            style: TextStyle(
              color: needed ? Colors.orangeAccent : Colors.greenAccent,
              fontSize: 12,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

/// The user-facing progression for the backend handoff. Every message is a
/// complete sentence the app can show without translating a server exception.
class _ProcessingStatusScreen extends StatelessWidget {
  const _ProcessingStatusScreen({
    required this.isReady,
    required this.capturedCount,
    required this.persistedCount,
    required this.totalCount,
    required this.statusLine,
    required this.failure,
    required this.recovery,
    this.onView,
    this.onBack,
  });

  /// The worker produced a valid candidate; the stage comes from the host,
  /// never inferred from a status string.
  final bool isReady;

  /// Photographs on the device and photographs confirmed in PostgreSQL.
  final int capturedCount;
  final int persistedCount;
  final int totalCount;

  /// The backend's own stage label — never a fabricated percentage.
  final String? statusLine;
  final String? failure;
  final ({String label, IconData icon, VoidCallback action})? recovery;
  final VoidCallback? onView;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final ready = isReady && failure == null;
    final failed = failure != null;

    final String title;
    final String message;
    if (ready) {
      title = 'Your 360° panorama is ready';
      message =
          'Your panorama is saved in SiteWise, and your original photographs '
          'are stored safely.';
    } else if (failed) {
      title = 'Panorama could not be finished';
      message = failure!;
    } else {
      title = _stageLabel(statusLine);
      message =
          '$capturedCount of $totalCount photographs captured. '
          '$persistedCount saved on Sitewise.';
    }

    return Scaffold(
      appBar: AppBar(title: const Text('360° capture')),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(28),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Icon(
                    failed
                        ? Icons.error_outline
                        : ready
                        ? Icons.threesixty
                        : Icons.auto_awesome_outlined,
                    size: 64,
                    color: failed
                        ? theme.colorScheme.error
                        : theme.colorScheme.primary,
                  ),
                  const SizedBox(height: 24),
                  Text(
                    title,
                    textAlign: TextAlign.center,
                    style: theme.textTheme.headlineSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    message,
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodyLarge?.copyWith(
                      color: theme.colorScheme.onSurface.withValues(alpha: 0.78),
                    ),
                  ),
                  if (!ready && !failed) ...[
                    const SizedBox(height: 28),
                    // Indeterminate: the worker reports stages, not a
                    // percentage within a stage.
                    const LinearProgressIndicator(minHeight: 8),
                    const SizedBox(height: 12),
                    Text(
                      statusLine ?? 'Working on your panorama…',
                      textAlign: TextAlign.center,
                      style: theme.textTheme.bodyMedium,
                    ),
                    const SizedBox(height: 20),
                    const Center(
                      child: SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      ),
                    ),
                  ],
                  if (ready && onView != null) ...[
                    const SizedBox(height: 32),
                    SitewiseButton(
                      label: 'Back to Property Inspection',
                      icon: Icons.arrow_back_rounded,
                      onPressed: onView,
                    ),
                  ],
                  if (failed && recovery != null) ...[
                    const SizedBox(height: 32),
                    SitewiseButton(
                      label: recovery!.label,
                      icon: recovery!.icon,
                      onPressed: recovery!.action,
                    ),
                  ],
                  if (failed && onBack != null) ...[
                    const SizedBox(height: 12),
                    SitewiseSecondaryButton(
                      label: 'Back to Property',
                      icon: Icons.arrow_back_rounded,
                      onPressed: onBack,
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  /// Maps the backend's real stage sentence to the plain-language stage the
  /// agent sees. No stage is invented and no percentage is derived.
  String _stageLabel(String? line) {
    final text = (line ?? '').toLowerCase();
    if (text.contains('preview') || text.contains('preparing panorama')) {
      return 'Preparing panorama preview.';
    }
    if (text.contains('uploading your') ||
        (text.contains('upload') && text.contains('panorama'))) {
      return 'Preparing panorama preview.';
    }
    if (text.contains('saving photograph') ||
        (text.contains('upload') && !text.contains('panorama'))) {
      return 'Saving photographs.';
    }
    if (text.contains('coverage') || text.contains('spherical')) {
      return 'Checking capture coverage.';
    }
    if (text.contains('quality') ||
        text.contains('audit') ||
        text.contains('verif')) {
      return 'Checking panorama quality.';
    }
    if (text.contains('align') || text.contains('connection')) {
      return 'Aligning photographs.';
    }
    return 'Creating panorama.';
  }
}
