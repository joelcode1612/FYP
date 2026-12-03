import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:panorama_viewer/panorama_viewer.dart';

import 'package:fyp/features/capture_360/data/sphere/panorama_file_check.dart';
import 'package:fyp/features/panorama_viewer/presentation/pages/panorama_fullscreen_page.dart';
import 'package:fyp/features/capture_360/presentation/widgets/capture_theme.dart';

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
  });

  final String? candidatePath;
  final String candidatePanoramaId;
  final Future<Uint8List> Function(String panoramaId) loadPreview;
  final String? activePanoramaId;
  final String? qualityStatus;
  final Future<void> Function(String? localPath)? onConfirm;
  final Future<void> Function()? onCancel;

  @override
  State<PanoramaCandidateReviewScreen> createState() =>
      _PanoramaCandidateReviewScreenState();
}

class _PanoramaCandidateReviewScreenState
    extends State<PanoramaCandidateReviewScreen> {
  bool _working = false;
  String? _error;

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

  Future<void> _confirm() async {
    final confirm = widget.onConfirm;
    if (_working || confirm == null || _candidateBytes == null) return;
    setState(() {
      _working = true;
      _error = null;
    });
    try {
      await confirm(_usableLocalPath);
      if (mounted) Navigator.of(context).pop(true);
    } on Object catch (error) {
      if (!mounted) return;
      setState(() {
        _working = false;
        _error = 'The panorama could not be accepted: $error';
      });
    }
  }

  Future<void> _cancel() async {
    final cancel = widget.onCancel;
    if (_working || cancel == null) return;
    setState(() {
      _working = true;
      _error = null;
    });
    try {
      await cancel();
      if (mounted) Navigator.of(context).pop(false);
    } on Object catch (error) {
      if (!mounted) return;
      setState(() {
        _working = false;
        _error = 'The capture could not be cancelled: $error';
      });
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
                          onPressed: _working || bytes == null
                              ? null
                              : _openCandidateFullscreen,
                          icon: const Icon(Icons.fullscreen_rounded),
                          label: const Text('Full screen'),
                        ),
                      ),
                      if (widget.activePanoramaId != null) ...[
                        const SizedBox(width: 8),
                        Expanded(
                          child: OutlinedButton.icon(
                            onPressed: _working ? null : _openActiveFullscreen,
                            icon: const Icon(Icons.compare_rounded),
                            label: const Text('View existing'),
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
                  ],
                  const SizedBox(height: 12),
                  if (widget.onConfirm != null)
                    FilledButton.icon(
                      onPressed: _working || bytes == null ? null : _confirm,
                      icon: _working
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.check_rounded),
                      label: const Text('Use this panorama'),
                    ),
                  if (widget.onCancel != null)
                    TextButton(
                      onPressed: _working ? null : _cancel,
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
