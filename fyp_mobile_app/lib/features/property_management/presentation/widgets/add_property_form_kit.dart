import 'package:flutter/material.dart';

import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';

/// Presentation-only building blocks for the approved Add Property design.
///
/// These widgets carry no business logic: they receive already-computed values
/// and callbacks from the existing form state, so the Owner flow and the Agent
/// edit flow can share one visual language without a second implementation.
/// Every colour comes from the shared SiteWise tokens.

const Color _ink = SitewiseM3.ink;
const Color _muted = SitewiseM3.muted;
const Color _line = SitewiseM3.line;
const Color _blue = SitewiseColors.action;
const Color _blueSoft = Color(0xFFEFF5FF);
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
const Color _fieldBorder = Color(0xFFDCE2EC);
const Color _fieldFill = Color(0xFFFCFDFF);

/// Compact page header: back chevron, overline, title and one text action.
class AddPropertyHeader extends StatelessWidget {
  const AddPropertyHeader({
    super.key,
    required this.overline,
    required this.title,
    this.onBack,
    this.trailingLabel,
    this.onTrailing,
    this.trailingBusy = false,
  });

  final String overline;
  final String title;
  final VoidCallback? onBack;
  final String? trailingLabel;
  final VoidCallback? onTrailing;
  final bool trailingBusy;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(6, 8, 8, 10),
      child: Row(
        children: <Widget>[
          IconButton(
            tooltip: 'Back',
            onPressed: onBack,
            icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 18),
            color: _ink,
            visualDensity: VisualDensity.compact,
            style: IconButton.styleFrom(
              minimumSize: const Size(40, 40),
              padding: EdgeInsets.zero,
            ),
          ),
          const SizedBox(width: 2),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Text(
                  overline,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: Color(0xFF475569),
                    fontSize: 9,
                    height: 1.2,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1.1,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 19,
                    height: 1.15,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -0.4,
                  ),
                ),
              ],
            ),
          ),
          if (trailingLabel != null)
            TextButton(
              onPressed: trailingBusy ? null : onTrailing,
              style: TextButton.styleFrom(
                minimumSize: const Size(44, 44),
                padding: const EdgeInsets.symmetric(horizontal: 8),
                foregroundColor: _blue,
              ),
              child: trailingBusy
                  ? const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : Text(
                      trailingLabel!,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
            ),
        ],
      ),
    );
  }
}

/// `STEP n OF m` with the real draft status and the segmented progress track.
class AddPropertyStepProgress extends StatelessWidget {
  const AddPropertyStepProgress({
    super.key,
    required this.step,
    required this.total,
    required this.statusLabel,
    this.statusTone = AddPropertyStatusTone.neutral,
  });

  final int step;
  final int total;
  final String statusLabel;
  final AddPropertyStatusTone statusTone;

  @override
  Widget build(BuildContext context) {
    final current = step.clamp(1, total);
    final statusColor = switch (statusTone) {
      AddPropertyStatusTone.saved => _green,
      AddPropertyStatusTone.busy => _blue,
      AddPropertyStatusTone.error => _danger,
      AddPropertyStatusTone.neutral => _muted,
    };
    final statusIcon = switch (statusTone) {
      AddPropertyStatusTone.saved => Icons.check_circle_outline_rounded,
      AddPropertyStatusTone.busy => Icons.sync_rounded,
      AddPropertyStatusTone.error => Icons.error_outline_rounded,
      AddPropertyStatusTone.neutral => Icons.schedule_rounded,
    };
    return Semantics(
      label: 'Step $current of $total',
      excludeSemantics: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Text(
                'STEP $current OF $total',
                style: const TextStyle(
                  color: _blue,
                  fontSize: 10,
                  height: 1.2,
                  fontWeight: FontWeight.w800,
                  letterSpacing: 0.9,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: <Widget>[
                    Icon(statusIcon, size: 13, color: statusColor),
                    const SizedBox(width: 4),
                    Flexible(
                      child: Text(
                        statusLabel,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.right,
                        style: TextStyle(
                          color: statusColor,
                          fontSize: 11,
                          height: 1.2,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: List<Widget>.generate(total, (index) {
              final done = index < current - 1;
              final active = index == current - 1;
              return Expanded(
                child: Padding(
                  padding: EdgeInsets.only(right: index == total - 1 ? 0 : 5),
                  child: Container(
                    height: 3.5,
                    decoration: BoxDecoration(
                      color: active
                          ? _blue
                          : done
                          ? const Color(0xFF9DB8EC)
                          : _line,
                      borderRadius: BorderRadius.circular(3),
                    ),
                  ),
                ),
              );
            }),
          ),
        ],
      ),
    );
  }
}

enum AddPropertyStatusTone { neutral, saved, busy, error }

/// The step title and one-line purpose, outside the content card.
class AddPropertyPageIntro extends StatelessWidget {
  const AddPropertyPageIntro({
    super.key,
    required this.title,
    required this.subtitle,
  });

  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          title,
          style: const TextStyle(
            color: _ink,
            fontSize: 23,
            height: 1.2,
            fontWeight: FontWeight.w800,
            letterSpacing: -0.6,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          subtitle,
          style: const TextStyle(color: _muted, fontSize: 12.5, height: 1.45),
        ),
      ],
    );
  }
}

/// Section heading with an optional right-hand meta line (`4 required`).
class AddPropertySectionHeader extends StatelessWidget {
  const AddPropertySectionHeader({
    super.key,
    required this.title,
    this.meta,
    this.subtitle,
  });

  final String title;
  final String? meta;
  final String? subtitle;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(
              child: Text(
                title,
                style: const TextStyle(
                  color: _ink,
                  fontSize: 15,
                  height: 1.3,
                  fontWeight: FontWeight.w800,
                  letterSpacing: -0.2,
                ),
              ),
            ),
            if (meta != null) ...<Widget>[
              const SizedBox(width: 10),
              Padding(
                padding: const EdgeInsets.only(top: 2),
                child: Text(
                  meta!,
                  style: const TextStyle(
                    color: _muted,
                    fontSize: 10,
                    height: 1.3,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ],
        ),
        if (subtitle != null) ...<Widget>[
          const SizedBox(height: 4),
          Text(
            subtitle!,
            style: const TextStyle(color: _muted, fontSize: 11.5, height: 1.45),
          ),
        ],
      ],
    );
  }
}

/// Field caption with the real requirement indicator on the right.
class AddPropertyFieldLabel extends StatelessWidget {
  const AddPropertyFieldLabel({
    super.key,
    required this.label,
    this.required = false,
    this.showOptional = true,
  });

  final String label;
  final bool required;
  final bool showOptional;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Expanded(
          child: Text(
            label,
            style: const TextStyle(
              color: _ink,
              fontSize: 12,
              height: 1.35,
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
        const SizedBox(width: 8),
        if (required)
          const Text(
            'Required',
            style: TextStyle(
              color: _blue,
              fontSize: 10,
              height: 1.35,
              fontWeight: FontWeight.w700,
            ),
          )
        else if (showOptional)
          const Text(
            'Optional',
            style: TextStyle(
              color: _muted,
              fontSize: 10,
              height: 1.35,
              fontWeight: FontWeight.w600,
            ),
          ),
      ],
    );
  }
}

enum AddPropertyNoticeTone { info, success, warning, error }

/// Blue guidance, green confirmation, amber caution or red failure notice.
class AddPropertyNotice extends StatelessWidget {
  const AddPropertyNotice({
    super.key,
    required this.message,
    this.tone = AddPropertyNoticeTone.info,
  });

  final String message;
  final AddPropertyNoticeTone tone;

  @override
  Widget build(BuildContext context) {
    final (background, border, ink, icon) = switch (tone) {
      AddPropertyNoticeTone.info => (
        const Color(0xFFF5F8FF),
        const Color(0xFFD7E4FA),
        const Color(0xFF3F5373),
        Icons.info_outline_rounded,
      ),
      AddPropertyNoticeTone.success => (
        _greenWash,
        _greenBorder,
        const Color(0xFF0B5C46),
        Icons.check_circle_outline_rounded,
      ),
      AddPropertyNoticeTone.warning => (
        _amberWash,
        _amberBorder,
        const Color(0xFF7A4A0B),
        Icons.warning_amber_rounded,
      ),
      AddPropertyNoticeTone.error => (
        _dangerWash,
        _dangerBorder,
        _danger,
        Icons.error_outline_rounded,
      ),
    };
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(12, 11, 12, 11),
      decoration: BoxDecoration(
        color: background,
        border: Border.all(color: border),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(
            icon,
            size: 15,
            color: tone == AddPropertyNoticeTone.info
                ? const Color(0xFF2F5FD0)
                : ink,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: TextStyle(color: ink, fontSize: 11, height: 1.5),
            ),
          ),
        ],
      ),
    );
  }
}

/// Inline field error, matching the reference's warning-triangle treatment.
class AddPropertyFieldError extends StatelessWidget {
  const AddPropertyFieldError({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const Icon(Icons.warning_amber_rounded, size: 13, color: _danger),
        const SizedBox(width: 5),
        Expanded(
          child: Text(
            message,
            style: const TextStyle(
              color: _danger,
              fontSize: 10.5,
              height: 1.45,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ],
    );
  }
}

/// Compact label/value strip, used for the calculated rental rate.
class AddPropertyInfoRow extends StatelessWidget {
  const AddPropertyInfoRow({
    super.key,
    required this.label,
    required this.value,
    this.icon = Icons.calculate_outlined,
  });

  final String label;
  final String value;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 9),
      decoration: BoxDecoration(
        color: const Color(0xFFF6F8FC),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Row(
        children: <Widget>[
          Icon(icon, size: 13, color: _muted),
          const SizedBox(width: 7),
          Expanded(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: _muted, fontSize: 11),
            ),
          ),
          const SizedBox(width: 8),
          Text(
            value,
            style: const TextStyle(
              color: _ink,
              fontSize: 12,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }
}

/// Radio-style segmented choice used for property type and parking.
class AddPropertyChoiceTile extends StatelessWidget {
  const AddPropertyChoiceTile({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    this.enabled = true,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      selected: selected,
      button: true,
      label: label,
      child: InkWell(
        onTap: enabled ? onTap : null,
        borderRadius: BorderRadius.circular(12),
        child: Container(
          constraints: const BoxConstraints(minHeight: 50),
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          decoration: BoxDecoration(
            color: selected ? _blueSoft : Colors.white,
            border: Border.all(
              color: selected ? _blueBorder : _fieldBorder,
              width: selected ? 1.4 : 1,
            ),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(
            children: <Widget>[
              _RadioDot(selected: selected),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  label,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: selected ? _ink : const Color(0xFF475569),
                    fontSize: 12,
                    height: 1.3,
                    fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _RadioDot extends StatelessWidget {
  const _RadioDot({required this.selected});

  final bool selected;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 15,
      height: 15,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: Colors.white,
        border: Border.all(
          color: selected ? _blue : const Color(0xFFB6C1D1),
          width: selected ? 4.5 : 1.4,
        ),
      ),
    );
  }
}

/// One row of a review group: grey label, dark right-aligned value.
class AddPropertyReviewRow extends StatelessWidget {
  const AddPropertyReviewRow({
    super.key,
    required this.label,
    required this.value,
  });

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final labelWidget = Text(
            label,
            style: const TextStyle(color: _muted, fontSize: 12.5, height: 1.4),
          );
          final valueWidget = Text(
            value,
            textAlign: TextAlign.right,
            style: const TextStyle(
              color: _ink,
              fontSize: 12.5,
              height: 1.4,
              fontWeight: FontWeight.w600,
            ),
          );
          final stacked =
              constraints.maxWidth < 230 ||
              MediaQuery.textScalerOf(context).scale(12.5) > 17 ||
              value.length > 34;
          if (stacked) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                labelWidget,
                const SizedBox(height: 2),
                Align(alignment: Alignment.centerLeft, child: valueWidget),
              ],
            );
          }
          return Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(flex: 5, child: labelWidget),
              const SizedBox(width: 12),
              Expanded(
                flex: 6,
                child: Align(
                  alignment: Alignment.centerRight,
                  child: valueWidget,
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

/// A titled review group with its own Edit action.
class AddPropertyReviewGroup extends StatelessWidget {
  const AddPropertyReviewGroup({
    super.key,
    required this.title,
    required this.onEdit,
    required this.rows,
    this.editEnabled = true,
  });

  final String title;
  final VoidCallback onEdit;
  final List<AddPropertyReviewRow> rows;
  final bool editEnabled;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Row(
          children: <Widget>[
            Expanded(
              child: Text(
                title.toUpperCase(),
                style: const TextStyle(
                  color: Color(0xFF475569),
                  fontSize: 10,
                  height: 1.3,
                  fontWeight: FontWeight.w800,
                  letterSpacing: 0.9,
                ),
              ),
            ),
            TextButton(
              onPressed: editEnabled ? onEdit : null,
              style: TextButton.styleFrom(
                minimumSize: const Size(44, 36),
                padding: const EdgeInsets.symmetric(horizontal: 6),
                foregroundColor: _blue,
              ),
              child: const Text(
                'Edit',
                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
              ),
            ),
          ],
        ),
        const SizedBox(height: 2),
        ...rows,
      ],
    );
  }
}

/// Readiness checklist for the inspection request.
class AddPropertyChecklist extends StatelessWidget {
  const AddPropertyChecklist({
    super.key,
    required this.readyTitle,
    required this.pendingTitle,
    required this.items,
  });

  final String readyTitle;
  final String pendingTitle;
  final List<AddPropertyChecklistItem> items;

  @override
  Widget build(BuildContext context) {
    final allDone = items.every((item) => item.done);
    final background = allDone ? _greenWash : _amberWash;
    final border = allDone ? _greenBorder : _amberBorder;
    final accent = allDone ? _green : _amber;
    return Container(
      padding: const EdgeInsets.fromLTRB(13, 12, 13, 12),
      decoration: BoxDecoration(
        color: background,
        border: Border.all(color: border),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(
                allDone
                    ? Icons.check_circle_outline_rounded
                    : Icons.pending_outlined,
                size: 15,
                color: accent,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  allDone ? readyTitle : pendingTitle,
                  style: TextStyle(
                    color: accent,
                    fontSize: 12.5,
                    height: 1.3,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          for (final item in items)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Padding(
                    padding: const EdgeInsets.only(top: 1),
                    child: Icon(
                      item.done
                          ? Icons.check_circle_outline_rounded
                          : Icons.radio_button_unchecked_rounded,
                      size: 13,
                      color: item.done ? _green : _muted,
                    ),
                  ),
                  const SizedBox(width: 7),
                  Expanded(
                    child: Text(
                      item.label,
                      style: TextStyle(
                        color: item.done
                            ? const Color(0xFF25313F)
                            : const Color(0xFF6B5A32),
                        fontSize: 11.5,
                        height: 1.4,
                        fontWeight: item.done
                            ? FontWeight.w600
                            : FontWeight.w500,
                      ),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class AddPropertyChecklistItem {
  const AddPropertyChecklistItem(this.label, this.done);

  final String label;
  final bool done;
}

/// Green confirmation banner shown only after a real draft save succeeded.
class AddPropertyDraftBanner extends StatelessWidget {
  const AddPropertyDraftBanner({
    super.key,
    required this.label,
    this.reference,
    this.timestamp,
  });

  final String label;
  final String? reference;
  final String? timestamp;

  @override
  Widget build(BuildContext context) {
    final meta = <String>[
      if (reference != null && reference!.isNotEmpty) 'Ref $reference',
      if (timestamp != null && timestamp!.isNotEmpty) timestamp!,
    ].join(' · ');
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: BoxDecoration(
        color: _greenWash,
        border: Border.all(color: _greenBorder),
        borderRadius: BorderRadius.circular(11),
      ),
      child: Row(
        children: <Widget>[
          const Icon(Icons.check_circle_outline_rounded, size: 14, color: _green),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              label,
              style: const TextStyle(
                color: Color(0xFF0B5C46),
                fontSize: 11.5,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
          if (meta.isNotEmpty)
            Flexible(
              child: Text(
                meta,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                textAlign: TextAlign.right,
                style: const TextStyle(
                  color: Color(0xFF4B6B60),
                  fontSize: 10.5,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Bottom action area: quiet secondary action, filled SiteWise primary.
class AddPropertyActionBar extends StatelessWidget {
  const AddPropertyActionBar({
    super.key,
    this.secondaryLabel,
    this.onSecondary,
    required this.primaryLabel,
    this.onPrimary,
    this.primaryBusy = false,
    this.busyLabel,
    this.secondaryEnabled = true,
  });

  final String? secondaryLabel;
  final VoidCallback? onSecondary;
  final String primaryLabel;
  final VoidCallback? onPrimary;
  final bool primaryBusy;
  final String? busyLabel;
  final bool secondaryEnabled;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(top: BorderSide(color: _line)),
      ),
      child: Row(
        children: <Widget>[
          if (secondaryLabel != null) ...<Widget>[
            TextButton(
              onPressed: secondaryEnabled ? onSecondary : null,
              style: TextButton.styleFrom(
                minimumSize: const Size(56, 48),
                padding: const EdgeInsets.symmetric(horizontal: 10),
                foregroundColor: _ink,
              ),
              child: Text(
                secondaryLabel!,
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            const SizedBox(width: 6),
          ],
          Expanded(
            child: FilledButton(
              onPressed: primaryBusy ? null : onPrimary,
              style: FilledButton.styleFrom(
                backgroundColor: _blue,
                foregroundColor: Colors.white,
                disabledBackgroundColor: const Color(0xFFC9D2DF),
                disabledForegroundColor: Colors.white,
                minimumSize: const Size(0, 50),
                padding: const EdgeInsets.symmetric(horizontal: 12),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                ),
              ),
              child: primaryBusy
                  ? Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: <Widget>[
                        const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            valueColor: AlwaysStoppedAnimation<Color>(
                              Colors.white,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Flexible(
                          child: Text(
                            busyLabel ?? primaryLabel,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 13.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      ],
                    )
                  : Text(
                      primaryLabel,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13.5,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
            ),
          ),
        ],
      ),
    );
  }
}

/// White surface that groups one or more form sections.
class AddPropertySurface extends StatelessWidget {
  const AddPropertySurface({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: _line),
        borderRadius: BorderRadius.circular(16),
      ),
      clipBehavior: Clip.antiAlias,
      child: child,
    );
  }
}

/// Outlined field chrome shared by text inputs and select rows.
InputDecoration addPropertyFieldDecoration({
  String? hint,
  String? error,
  bool enabled = true,
}) {
  OutlineInputBorder border(Color color, [double width = 1]) {
    return OutlineInputBorder(
      borderRadius: BorderRadius.circular(12),
      borderSide: BorderSide(color: color, width: width),
    );
  }

  return InputDecoration(
    filled: true,
    fillColor: enabled ? _fieldFill : const Color(0xFFF3F5F8),
    isDense: true,
    contentPadding: const EdgeInsets.symmetric(horizontal: 13, vertical: 13),
    border: border(error == null ? _fieldBorder : _dangerBorder),
    enabledBorder: border(error == null ? _fieldBorder : _dangerBorder),
    disabledBorder: border(_fieldBorder),
    focusedBorder: border(error == null ? _blue : _dangerBorder, 1.5),
    hintText: hint,
    hintStyle: const TextStyle(
      color: Color(0xFF8A94A6),
      fontSize: 12.5,
      fontWeight: FontWeight.w400,
    ),
  );
}
