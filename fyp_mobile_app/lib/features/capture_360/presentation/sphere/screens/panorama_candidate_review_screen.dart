import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:panorama_viewer/panorama_viewer.dart';
import 'package:shared_logic/shared_logic.dart' show AppFailure;

import 'package:fyp/features/capture_360/data/sphere/panorama_file_check.dart';
import 'package:fyp/features/panorama_viewer/presentation/pages/panorama_fullscreen_page.dart';
import 'package:fyp/features/capture_360/presentation/widgets/capture_theme.dart';

/// Authoritative result of reconciling an uncertain acceptance with the server.
enum PanoramaAcceptanceResolution { accepted, pending, unresolved }

/// Review an unconfirmed panorama candidate before it replaces the active tour.
///
/// The viewer is interactive (horizontal/vertical drag, pinch zoom) and can
/// open the existing panorama alongside it. Nothing is activated by viewing;
/// only [onConfirm] changes the backend assignment.
class PanoramaCandidateReviewScreen extends StatefulWidget {
  const PanoramaCandidateReviewScreen({
    super.key,
    this.candidatePath,
    required this.candidatePanoramaId,
    required this.loadPreview,
    this.activePanoramaId,
    this.qualityStatus,
    required this.onConfirm,
    required this.onCancel,
    this.onReconcile,
  });

  final String? candidatePath;
  final String candidatePanoramaId;
  final Future<Uint8List> Function(String panoramaId) loadPreview;
  final String? activePanoramaId;
  final String? qualityStatus;
  final Future<void> Function(String? localPath)? onConfirm;
  final Future<void> Function()? onCancel;

  /// Retrieves the authoritative lifecycle after an uncertain write. The
  /// callback returns whether this candidate is already active, still waiting
  /// for confirmation, or could not be established.
  final Future<PanoramaAcceptanceResolution> Function()? onReconcile;

  @override
  State<PanoramaCandidateReviewScreen> createState() =>
      _PanoramaCandidateReviewScreenState();
}

class _PanoramaCandidateReviewScreenState
    extends State<PanoramaCandidateReviewScreen> {
  bool _working = false;
  bool _reconciling = false;
  String? _error;

  bool get _busy => _working || _reconciling;

  bool _loading = true;
  Uint8List? _candidateBytes;
  String? _usableLocalPath;

  @override
  void initState() {
    super.initState();
    unawaited(_loadCandidate());
  }

  Future<Uint8List> _downloadPreview(String panoramaId) async {
    final bytes = await widget.loadPreview(panoramaId);
    if (PanoramaFileCheck.inspectBytes(bytes) != PanoramaFileIssue.none) {
      throw StateError('Panorama preview unavailable');
    }
    return bytes;
  }

  Future<void> _loadCandidate({bool retry = false}) async {
    setState(() {
      _loading = true;
      _error = null;
      _candidateBytes = null;
      _usableLocalPath = null;
    });
    Uint8List? bytes;
    String? localPath;
    final path = retry ? null : widget.candidatePath;
    if (path != null) {
      try {
        final cached = await File(path).readAsBytes();
        if (PanoramaFileCheck.inspectBytes(cached) == PanoramaFileIssue.none) {
          bytes = cached;
          localPath = path;
        }
      } on FileSystemException {
        // Use the authorized download if the local cache is unavailable.
      }
    }
    try {
      bytes ??= await _downloadPreview(widget.candidatePanoramaId);
    } on Object {
      // Keep the review open so the Agent can retry the download.
    }
    if (!mounted) return;
    setState(() {
      _candidateBytes = bytes;
      _usableLocalPath = localPath;
      _loading = false;
    });
  }

  Future<PanoramaAcceptanceResolution> _checkServerState() async {
    final reconcile = widget.onReconcile;
    if (reconcile == null) return PanoramaAcceptanceResolution.unresolved;
    try {
      return await reconcile();
    } on Object {
      return PanoramaAcceptanceResolution.unresolved;
    }
  }

  Future<void> _resolveAfterAcceptance() async {
    setState(() {
      _reconciling = true;
      _error = 'Acceptance could not yet be confirmed. Checking status…';
    });
    final resolution = await _checkServerState();
    if (!mounted) return;
    setState(() => _reconciling = false);
    switch (resolution) {
      case PanoramaAcceptanceResolution.accepted:
        Navigator.of(context).pop(true);
      case PanoramaAcceptanceResolution.pending:
        setState(
          () => _error = 'Acceptance is still awaiting confirmation. You can retry.',
        );
      case PanoramaAcceptanceResolution.unresolved:
        setState(
          () => _error = 'Acceptance could not yet be confirmed. Check status to continue.',
        );
    }
  }

  Future<void> _resolveAfterCancel() async {
    setState(() {
      _reconciling = true;
      _error = 'Cancellation could not yet be confirmed. Checking status…';
    });
    final resolution = await _checkServerState();
    if (!mounted) return;
    setState(() => _reconciling = false);
    switch (resolution) {
      case PanoramaAcceptanceResolution.accepted:
        // The candidate became active; the previous panorama was replaced by
        // the server. Returning true keeps the refreshed verification state.
        Navigator.of(context).pop(true);
      case PanoramaAcceptanceResolution.pending:
        setState(
          () => _error = 'Cancellation is still pending. Check status or retry.',
        );
      case PanoramaAcceptanceResolution.unresolved:
        setState(
          () => _error = 'Cancellation could not yet be confirmed. Check status to continue.',
        );
    }
  }

  Future<void> _checkStatus() async {
    if (_busy) return;
    await _resolveAfterAcceptance();
  }

  Future<void> _confirm() async {
    final confirm = widget.onConfirm;
    if (_busy || confirm == null || _candidateBytes == null) return;
    setState(() {
      _working = true;
      _error = null;
    });
    try {
      await confirm(_usableLocalPath);
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (error) {
      if (!mounted) return;
      setState(() => _working = false);
      final uncertain = error is AppFailure && error.outcomeUnknown;
      if (uncertain) {
        await _resolveAfterAcceptance();
        return;
      }
      setState(() => _error = 'The panorama could not be accepted: $error');
    }
  }

  Future<void> _cancel() async {
    final cancel = widget.onCancel;
    if (_busy || cancel == null) return;
    setState(() {
      _working = true;
      _error = null;
    });
    try {
      await cancel();
      if (mounted) Navigator.of(context).pop(false);
    } on Object {
      if (!mounted) return;
      setState(() => _working = false);
      // A definite "already active" conflict is reconciled too: the correct
      // next screen is the inspection view with the newly active panorama.
      await _resolveAfterCancel();
    }
  }

  Future<void> _openCandidateFullscreen() async {
    final bytes = _candidateBytes;
    if (bytes == null) return;
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => PanoramaFullscreenPage(bytes: bytes),
      ),
    );
  }

  Future<void> _openActiveFullscreen() async {
    final id = widget.activePanoramaId;
    if (id == null || id.isEmpty) return;
    try {
      final bytes = await _downloadPreview(id);
      if (!mounted) return;
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => PanoramaFullscreenPage(bytes: bytes),
        ),
      );
    } on Object {
      if (!mounted) return;
      setState(() => _error = 'The existing panorama could not be loaded.');
    }
  }

  Widget _previewUnavailable() {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'The panorama preview could not be loaded.',
              textAlign: TextAlign.center,
              style: TextStyle(color: CaptureColors.mutedOnDark),
            ),
            TextButton(
              onPressed: () => _loadCandidate(retry: true),
              child: const Text('Try again'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bytes = _candidateBytes;
    return Scaffold(
      backgroundColor: CaptureColors.cameraChrome,
      appBar: AppBar(
        backgroundColor: CaptureColors.cameraChrome,
        foregroundColor: Colors.white,
        title: const Text('Review new panorama'),
      ),
      body: Column(
        children: [
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : bytes == null
                ? _previewUnavailable()
                : PanoramaViewer(
                    sensorControl: SensorControl.orientation,
                    // The full-resolution backend panorama is preserved in
                    // storage and uploaded as evidence; the interactive
                    // preview decodes a memory-appropriate 2048-wide image
                    // once and reuses the cached decode across rebuilds
                    // instead of decoding a ~64-megapixel bitmap on the GPU.
                    child: Image.memory(
                      bytes,
                      fit: BoxFit.cover,
                      cacheWidth: 2048,
                      errorBuilder: (_, _, _) {
                        if (identical(bytes, _candidateBytes)) {
                          WidgetsBinding.instance.addPostFrameCallback((_) {
                            if (mounted && identical(bytes, _candidateBytes)) {
                              setState(() => _candidateBytes = null);
                            }
                          });
                        }
                        return _previewUnavailable();
                      },
                    ),
                  ),
          ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (widget.qualityStatus case final status?) ...[
                    Text(
                      'Quality verification: $status',
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        color: CaptureColors.mutedOnDark,
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 4),
                  ],
                  Text(
                    widget.activePanoramaId == null
                        ? 'Awaiting confirmation'
                        : 'Your existing panorama is still active.',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      color: CaptureColors.mutedOnDark,
                      fontSize: 12,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: _busy || bytes == null
                              ? null
                              : _openCandidateFullscreen,
                          icon: const Icon(Icons.fullscreen_rounded),
                          label: const Text('Full screen'),
                          style: OutlinedButton.styleFrom(
                            foregroundColor: CaptureColors.cameraInk,
                            disabledForegroundColor: CaptureColors.mutedOnDark
                                .withValues(alpha: 0.38),
                            side: const BorderSide(
                              color: CaptureColors.mutedOnDark,
                            ),
                          ),
                        ),
                      ),
                      if (widget.activePanoramaId != null) ...[
                        const SizedBox(width: 8),
                        Expanded(
                          child: OutlinedButton.icon(
                            onPressed: _busy ? null : _openActiveFullscreen,
                            icon: const Icon(Icons.compare_rounded),
                            label: const Text('View existing'),
                            style: OutlinedButton.styleFrom(
                              foregroundColor: CaptureColors.cameraInk,
                              disabledForegroundColor: CaptureColors.mutedOnDark
                                  .withValues(alpha: 0.38),
                              side: const BorderSide(
                                color: CaptureColors.mutedOnDark,
                              ),
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      _error!,
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        color: CaptureColors.warn,
                        fontSize: 12,
                      ),
                    ),
                    if (widget.onReconcile != null && !_reconciling)
                      TextButton.icon(
                        onPressed: _busy ? null : _checkStatus,
                        icon: const Icon(Icons.refresh_rounded, size: 16),
                        label: const Text('Check status'),
                      ),
                  ],
                  const SizedBox(height: 12),
                  if (widget.onConfirm != null)
                    FilledButton.icon(
                      onPressed: _busy || bytes == null ? null : _confirm,
                      icon: _busy
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.check_rounded),
                      label: Text(
                        _reconciling ? 'Checking status…' : 'Use this panorama',
                      ),
                    ),
                  if (widget.onCancel != null)
                    TextButton(
                      onPressed: _busy ? null : _cancel,
                      style: TextButton.styleFrom(
                        foregroundColor: CaptureColors.cameraInk,
                        disabledForegroundColor: CaptureColors.mutedOnDark
                            .withValues(alpha: 0.38),
                      ),
                      child: Text(
                        widget.activePanoramaId == null
                            ? 'Cancel capture'
                            : 'Cancel recapture',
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
}
