import 'package:flutter/material.dart';

import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';

/// Presentation-only widgets for the approved inspection-request design.
///
/// These widgets carry no business logic: they receive the backend's own
/// assignment status and already-computed property values, so the Owner and
/// Agent screens share one visual language without a second request system.
/// Every colour comes from the shared SiteWise tokens.
///
/// Status vocabulary (from the backend, never invented here):
/// `requested` → Awaiting response, `accepted` → Accepted,
/// `declined` → Declined, `submitted` → Pending Admin review,
/// `approved` → Approved & published (only when the row is also published).
const Color _ink = SitewiseM3.ink;
const Color _muted = SitewiseM3.muted;
const Color _line = SitewiseM3.line;
const Color _blue = SitewiseColors.action;
const Color _blueWash = Color(0xFFEFF5FF);
const Color _blueBorder = Color(0xFFA8C3F7);
const Color _green = SitewiseColors.success;
const Color _greenWash = Color(0xFFE9F7F1);
const Color _greenBorder = Color(0xFFBFE6D4);
const Color _amber = SitewiseColors.warning;
const Color _amberWash = Color(0xFFFDF7EA);
const Color _amberBorder = Color(0xFFEFDDAE);
const Color _danger = Color(0xFFB42318);
const Color _dangerWash = Color(0xFFFFF4F3);
const Color _dangerBorder = Color(0xFFE9B4AE);
const Color _quietWash = Color(0xFFF3F5F8);

/// Visual weight of one inspection state.
enum InspectionTone { neutral, info, success, warning, danger }

/// Human labels, tones and explanations for the assignment lifecycle.
///
/// Approval and publication are separate backend conditions: the final stage
/// only reads "Approved & published" when both are satisfied.
abstract final class InspectionLifecycle {
  static const List<String> stageTitles = <String>[
    'Request sent',
    'Agent response',
    'Property inspection',
    'Administrator review',
    'Approved & published',
  ];

  static const List<String> _stageDescriptions = <String>[
    'Owner submitted the listing package.',
    'The Agent responds to the verification assignment.',
    'Review the evidence and complete the inspection, including the existing '
        '360° tour.',
    'The submitted verification is reviewed by an Administrator.',
    'Available to entrepreneurs after approval and publication.',
  ];

  static String label(String status, {bool published = false}) {
    return switch (status.trim().toLowerCase()) {
      'requested' => 'Awaiting response',
      'accepted' => 'Accepted',
      'declined' => 'Declined',
      'submitted' => 'Pending Admin review',
      'needs_correction' => 'Corrections required',
      'approved' => published ? 'Approved & published' : 'Approved',
      '' => 'Not requested',
      final other => other.replaceAll('_', ' '),
    };
  }

  static InspectionTone tone(String status, {bool published = false}) {
    return switch (status.trim().toLowerCase()) {
      'requested' => InspectionTone.warning,
      'submitted' => InspectionTone.warning,
      'accepted' => InspectionTone.info,
      'declined' => InspectionTone.danger,
      'needs_correction' => InspectionTone.danger,
      'approved' => published ? InspectionTone.success : InspectionTone.info,
      _ => InspectionTone.neutral,
    };
  }

  /// Index of the CURRENT stage; stages before it are done.
  ///
  /// `approved` without publication stops at Administrator review, because
  /// publication is a separate condition and must not be implied.
  static int stageIndex(String status, {bool published = false}) {
    return switch (status.trim().toLowerCase()) {
      'requested' => 1,
      'accepted' => 2,
      'needs_correction' => 2,
      'submitted' => 3,
      'approved' => published ? 5 : 4,
      'declined' => 1,
      _ => 0,
    };
  }

  static String explanation(String status, {String? declineReason}) {
    return switch (status.trim().toLowerCase()) {
      'requested' =>
        'The verification request has been sent. Wait for the Agent’s response. '
            'The property is not published.',
      'accepted' =>
        'The Agent has accepted the assignment. Editing is restricted while '
            'the verification is completed.',
      'declined' =>
        (declineReason != null && declineReason.trim().isNotEmpty)
            ? declineReason.trim()
            : 'The Agent declined this request. The property was not inspected '
                  'or published.',
      'submitted' =>
        'The verification has been submitted. An Administrator is reviewing it; '
            'editing is restricted.',
      'approved' =>
        'The property has completed Administrator approval and is read-only.',
      'needs_correction' =>
        'The Agent requested corrections. Follow the existing workflow before '
            'the verification can continue.',
      _ => 'Send a verification request to an Agent to begin verification.',
    };
  }

  static String stageDescription(int index) =>
      index >= 0 && index < _stageDescriptions.length
      ? _stageDescriptions[index]
      : '';
}

enum _StageState { done, current, upcoming, failed }

/// Vertical five-stage verification timeline.
///
/// The current stage comes from the backend assignment status; a declined
/// request marks the Agent-response stage as failed instead of complete, and
/// every later stage stays upcoming because nothing was inspected.
class InspectionTimeline extends StatelessWidget {
  const InspectionTimeline({
    super.key,
    required this.status,
    this.published = false,
    this.declineReason,
    this.compact = false,
  });

  final String status;
  final bool published;
  final String? declineReason;
  final bool compact;

  List<_StageState> get _states {
    final raw = status.trim().toLowerCase();
    final index = InspectionLifecycle.stageIndex(raw, published: published);
    return List<_StageState>.generate(InspectionLifecycle.stageTitles.length, (
      i,
    ) {
      if (raw == 'declined' && i == 1) return _StageState.failed;
      if (i < index) return _StageState.done;
      if (i == index) return _StageState.current;
      return _StageState.upcoming;
    });
  }

  @override
  Widget build(BuildContext context) {
    final states = _states;
    final raw = status.trim().toLowerCase();
    final declined = raw == 'declined';
    return Semantics(
      label:
          'Verification progress: ${InspectionLifecycle.label(status, published: published)}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          for (var i = 0; i < InspectionLifecycle.stageTitles.length; i++)
            _TimelineRow(
              title: InspectionLifecycle.stageTitles[i],
              description: i == 1 && declined
                  ? (declineReason != null && declineReason!.trim().isNotEmpty
                        ? declineReason!.trim()
                        : 'The Agent declined this request.')
                  : InspectionLifecycle.stageDescription(i),
              state: states[i],
              isLast: i == InspectionLifecycle.stageTitles.length - 1,
              compact: compact,
            ),
        ],
      ),
    );
  }
}

class _TimelineRow extends StatelessWidget {
  const _TimelineRow({
    required this.title,
    required this.description,
    required this.state,
    required this.isLast,
    required this.compact,
  });

  final String title;
  final String description;
  final _StageState state;
  final bool isLast;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final (
      Color dotColor,
      IconData dotIcon,
      Color titleColor,
    ) = switch (state) {
      _StageState.done => (_green, Icons.check_rounded, _ink),
      _StageState.current => (_blue, Icons.schedule_rounded, _ink),
      _StageState.failed => (_danger, Icons.close_rounded, _danger),
      _StageState.upcoming => (const Color(0xFFC3CBD8), Icons.circle, _muted),
    };
    final showDescription =
        !compact || state == _StageState.current || state == _StageState.failed;
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          SizedBox(
            width: 22,
            child: Column(
              children: <Widget>[
                Container(
                  width: 18,
                  height: 18,
                  margin: const EdgeInsets.only(top: 1),
                  decoration: BoxDecoration(
                    color: state == _StageState.upcoming
                        ? _quietWash
                        : dotColor,
                    shape: BoxShape.circle,
                    border: Border.all(
                      color: state == _StageState.upcoming
                          ? const Color(0xFFC3CBD8)
                          : dotColor,
                    ),
                  ),
                  child: Icon(
                    dotIcon,
                    size: state == _StageState.upcoming ? 7 : 11,
                    color: state == _StageState.upcoming
                        ? const Color(0xFFB6C1D1)
                        : Colors.white,
                  ),
                ),
                if (!isLast)
                  Expanded(
                    child: Container(
                      width: 2,
                      margin: const EdgeInsets.symmetric(vertical: 2),
                      color: state == _StageState.done ? _greenBorder : _line,
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: isLast ? 0 : 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    title,
                    style: TextStyle(
                      fontFamily: kFontFamily,
                      color: titleColor,
                      fontSize: 12.5,
                      height: 1.3,
                      fontWeight: state == _StageState.current
                          ? FontWeight.w800
                          : FontWeight.w700,
                    ),
                  ),
                  if (showDescription) ...[
                    const SizedBox(height: 1),
                    Text(
                      description,
                      style: TextStyle(
                        fontFamily: kFontFamily,
                        color: state == _StageState.failed ? _danger : _muted,
                        fontSize: 10.5,
                        height: 1.45,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Rounded status badge in the approved amber/blue/green/red palette.
class InspectionStatusPill extends StatelessWidget {
  const InspectionStatusPill({
    super.key,
    required this.label,
    this.tone = InspectionTone.neutral,
  });

  final String label;
  final InspectionTone tone;

  @override
  Widget build(BuildContext context) {
    final (Color fg, Color bg, Color border) = switch (tone) {
      InspectionTone.info => (_blue, _blueWash, _blueBorder),
      InspectionTone.success => (_green, _greenWash, _greenBorder),
      InspectionTone.warning => (_amber, _amberWash, _amberBorder),
      InspectionTone.danger => (_danger, _dangerWash, _dangerBorder),
      InspectionTone.neutral => (_muted, _quietWash, _line),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        border: Border.all(color: border),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        label,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          fontFamily: kFontFamily,
          color: fg,
          fontSize: 11,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

/// Compact property summary: thumbnail, title, rent, area and location.
class InspectionSummaryCard extends StatelessWidget {
  const InspectionSummaryCard({
    super.key,
    required this.title,
    this.imageUrl,
    this.rentLabel,
    this.areaLabel,
    this.locationLabel,
    this.onTap,
    this.trailing,
  });

  final String title;
  final String? imageUrl;
  final String? rentLabel;
  final String? areaLabel;
  final String? locationLabel;
  final VoidCallback? onTap;
  final Widget? trailing;

  Widget _thumbnail() {
    final url = imageUrl?.trim() ?? '';
    return ClipRRect(
      borderRadius: BorderRadius.circular(8),
      child: SizedBox(
        width: 62,
        height: 52,
        child: url.isEmpty
            ? const ColoredBox(
                color: _quietWash,
                child: Icon(Icons.storefront_outlined, size: 20, color: _muted),
              )
            : Image.network(
                url,
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => const ColoredBox(
                  color: _quietWash,
                  child: Icon(
                    Icons.storefront_outlined,
                    size: 20,
                    color: _muted,
                  ),
                ),
              ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final meta = <String>[
      if (rentLabel != null && rentLabel!.trim().isNotEmpty) rentLabel!.trim(),
      if (areaLabel != null && areaLabel!.trim().isNotEmpty) areaLabel!.trim(),
    ].join(' · ');
    final content = Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xFFDCE2EC)),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          _thumbnail(),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    color: _ink,
                    fontSize: 12.5,
                    height: 1.3,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                if (meta.isNotEmpty) ...[
                  const SizedBox(height: 2),
                  Text(
                    meta,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      color: _ink,
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
                if (locationLabel != null &&
                    locationLabel!.trim().isNotEmpty) ...[
                  const SizedBox(height: 2),
                  Row(
                    children: <Widget>[
                      const Icon(Icons.place_outlined, size: 12, color: _muted),
                      const SizedBox(width: 3),
                      Expanded(
                        child: Text(
                          locationLabel!.trim(),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontFamily: kFontFamily,
                            color: _muted,
                            fontSize: 10.5,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ],
            ),
          ),
          if (trailing != null) ...[const SizedBox(width: 6), trailing!],
        ],
      ),
    );
    if (onTap == null) return content;
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: content,
    );
  }
}

/// Result of a confirmation sheet.
class InspectionSheetResult {
  const InspectionSheetResult({required this.confirmed, this.note});

  final bool confirmed;
  final String? note;
}

/// Confirmation bottom sheet used before sending, accepting or declining a
/// request. Keyboard-safe: the sheet grows with the note field and respects
/// the view insets, so the actions stay reachable.
abstract final class InspectionConfirmSheet {
  static Future<InspectionSheetResult?> show(
    BuildContext context, {
    required String title,
    required String message,
    required String confirmLabel,
    String cancelLabel = 'Cancel',
    InspectionTone tone = InspectionTone.info,
    String? noteLabel,
    String? noteHint,
    bool noteRequired = false,
    int noteMinLength = 2,
  }) {
    return showModalBottomSheet<InspectionSheetResult>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (ctx) => _ConfirmSheetBody(
        title: title,
        message: message,
        confirmLabel: confirmLabel,
        cancelLabel: cancelLabel,
        tone: tone,
        noteLabel: noteLabel,
        noteHint: noteHint,
        noteRequired: noteRequired,
        noteMinLength: noteMinLength,
      ),
    );
  }
}

/// The two authorized request responses, shared by the card and the detail
/// panel so neither can diverge on wording or skip the required decline note.
abstract final class AgentAssignmentDialogs {
  static Future<InspectionSheetResult?> accept(BuildContext context) {
    return InspectionConfirmSheet.show(
      context,
      title: 'Accept this request?',
      message:
          'You will be responsible for reviewing the evidence and completing '
          'the property inspection. Owner editing becomes restricted according '
          'to the existing workflow.',
      confirmLabel: 'Accept request',
    );
  }

  static Future<InspectionSheetResult?> decline(BuildContext context) {
    return InspectionConfirmSheet.show(
      context,
      title: 'Decline verification request?',
      message:
          'The Owner will see the declined status. A short reason is required '
          'by the existing workflow.',
      confirmLabel: 'Decline request',
      tone: InspectionTone.danger,
      noteLabel: 'Response note',
      noteHint: 'Enter a short reason',
      noteRequired: true,
    );
  }
}

class _ConfirmSheetBody extends StatefulWidget {
  const _ConfirmSheetBody({
    required this.title,
    required this.message,
    required this.confirmLabel,
    required this.cancelLabel,
    required this.tone,
    this.noteLabel,
    this.noteHint,
    required this.noteRequired,
    required this.noteMinLength,
  });

  final String title;
  final String message;
  final String confirmLabel;
  final String cancelLabel;
  final InspectionTone tone;
  final String? noteLabel;
  final String? noteHint;
  final bool noteRequired;
  final int noteMinLength;

  @override
  State<_ConfirmSheetBody> createState() => _ConfirmSheetBodyState();
}

class _ConfirmSheetBodyState extends State<_ConfirmSheetBody> {
  final TextEditingController _note = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  void _confirm() {
    if (widget.noteLabel != null && widget.noteRequired) {
      if (_note.text.trim().length < widget.noteMinLength) {
        setState(
          () => _error =
              'Enter a short reason (at least ${widget.noteMinLength} characters).',
        );
        return;
      }
    }
    Navigator.of(context).pop(
      InspectionSheetResult(
        confirmed: true,
        note: widget.noteLabel == null ? null : _note.text.trim(),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final danger = widget.tone == InspectionTone.danger;
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: Container(
        decoration: const BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
        ),
        padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
        child: SafeArea(
          top: false,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Center(
                  child: Container(
                    width: 36,
                    height: 4,
                    decoration: BoxDecoration(
                      color: _line,
                      borderRadius: BorderRadius.circular(2),
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  widget.title,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    color: _ink,
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    height: 1.3,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  widget.message,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    color: _muted,
                    fontSize: 12.5,
                    height: 1.5,
                  ),
                ),
                if (widget.noteLabel != null) ...[
                  const SizedBox(height: 12),
                  Text(
                    widget.noteLabel!,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      color: _ink,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 6),
                  TextField(
                    controller: _note,
                    maxLines: 3,
                    maxLength: 500,
                    autofocus: false,
                    onChanged: (_) {
                      if (_error != null) setState(() => _error = null);
                    },
                    decoration: InputDecoration(
                      hintText: widget.noteHint,
                      filled: true,
                      fillColor: const Color(0xFFFCFDFF),
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 12,
                      ),
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(12),
                        borderSide: BorderSide(
                          color: _error == null ? _line : _dangerBorder,
                        ),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(12),
                        borderSide: BorderSide(
                          color: _error == null ? _line : _dangerBorder,
                        ),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(12),
                        borderSide: BorderSide(
                          color: _error == null ? _blue : _dangerBorder,
                          width: 1.4,
                        ),
                      ),
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 2),
                    Text(
                      _error!,
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        color: _danger,
                        fontSize: 10.5,
                        height: 1.4,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ],
                const SizedBox(height: 14),
                Row(
                  children: <Widget>[
                    Expanded(
                      child: TextButton(
                        onPressed: () => Navigator.of(context).pop(),
                        style: TextButton.styleFrom(
                          minimumSize: const Size(0, 48),
                          foregroundColor: _ink,
                        ),
                        child: Text(
                          widget.cancelLabel,
                          style: const TextStyle(
                            fontFamily: kFontFamily,
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      flex: 2,
                      child: FilledButton(
                        onPressed: _confirm,
                        style: FilledButton.styleFrom(
                          backgroundColor: danger ? _danger : _blue,
                          foregroundColor: Colors.white,
                          minimumSize: const Size(0, 48),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(12),
                          ),
                        ),
                        child: Text(
                          widget.confirmLabel,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontFamily: kFontFamily,
                            fontSize: 13,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Empty state for a filter that genuinely holds no requests.
class InspectionEmptyState extends StatelessWidget {
  const InspectionEmptyState({
    super.key,
    required this.title,
    required this.body,
    this.icon = Icons.inbox_outlined,
  });

  final String title;
  final String body;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 26),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: _line),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        children: <Widget>[
          Icon(icon, size: 26, color: _muted),
          const SizedBox(height: 8),
          Text(
            title,
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontFamily: kFontFamily,
              color: _ink,
              fontSize: 13,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            body,
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontFamily: kFontFamily,
              color: _muted,
              fontSize: 11.5,
              height: 1.5,
            ),
          ),
        ],
      ),
    );
  }
}
