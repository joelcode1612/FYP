import 'package:flutter/material.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:shared_logic/shared_logic.dart';

/// Inbox content presented from the existing notification bell.
class NotificationInboxSheet extends StatefulWidget {
  const NotificationInboxSheet({super.key, required this.service});
  final SitewiseNotificationService service;

  static Future<SitewiseNotification?> show(
    BuildContext context,
    SitewiseNotificationService service,
  ) => showModalBottomSheet<SitewiseNotification>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    backgroundColor: SitewiseM3.paper,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (_) => NotificationInboxSheet(service: service),
  );

  @override
  State<NotificationInboxSheet> createState() => _NotificationInboxSheetState();
}

class _NotificationInboxSheetState extends State<NotificationInboxSheet> {
  List<SitewiseNotification>? _items;
  Object? _error;
  bool _loading = true;
  bool _markingAll = false;
  bool _unreadOnly = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final rows = await widget.service.notifications();
      if (!mounted) return;
      setState(() {
        _items = rows;
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error;
          _loading = false;
        });
      }
    }
  }

  Future<void> _markAll() async {
    setState(() => _markingAll = true);
    try {
      await widget.service.markAllRead();
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _markingAll = false);
    }
  }

  Future<void> _open(SitewiseNotification item) async {
    try {
      await widget.service.markRead(item.id);
    } catch (_) {
      // Navigation remains useful if the read acknowledgement is offline.
    }
    if (mounted) Navigator.of(context).pop(item);
  }

  @override
  Widget build(BuildContext context) {
    final media = MediaQuery.of(context);
    final availableHeight = media.size.height - media.padding.top;
    final unreadCount = _items?.where((item) => !item.isRead).length;
    final visibleItems = (_items ?? const <SitewiseNotification>[])
        .where((item) => !_unreadOnly || !item.isRead)
        .toList(growable: false);
    final sheetHeight = _adaptiveHeight(
      availableHeight,
      visibleItems.length,
      hasError: _error != null,
      isEmpty: !_loading && _error == null && visibleItems.isEmpty,
    );

    return SizedBox(
      height: sheetHeight,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 12, 12),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Notifications',
                        style: SitewiseM3Type.h2.copyWith(fontSize: 21),
                      ),
                      if (!_loading &&
                          _error == null &&
                          unreadCount != null) ...[
                        const SizedBox(height: 3),
                        Text(
                          '$unreadCount unread',
                          style: const TextStyle(
                            fontFamily: kFontFamily,
                            fontSize: 12,
                            color: SitewiseM3.muted,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                Semantics(
                  button: true,
                  label: 'Close notifications',
                  child: IconButton(
                    tooltip: 'Close notifications',
                    onPressed: () => Navigator.of(context).pop(),
                    style: IconButton.styleFrom(
                      shape: const CircleBorder(),
                      backgroundColor: SitewiseM3.soft,
                      foregroundColor: SitewiseM3.ink,
                    ),
                    icon: const Icon(Icons.close_rounded),
                  ),
                ),
              ],
            ),
          ),
          if (_error == null) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
              child: Row(
                children: [
                  _filterChip(
                    'All',
                    selected: !_unreadOnly,
                    onTap: () {
                      setState(() => _unreadOnly = false);
                    },
                  ),
                  const SizedBox(width: 8),
                  _filterChip(
                    'Unread',
                    selected: _unreadOnly,
                    onTap: () {
                      setState(() => _unreadOnly = true);
                    },
                  ),
                  const Spacer(),
                  if ((unreadCount ?? 0) > 0)
                    TextButton(
                      onPressed: _markingAll ? null : _markAll,
                      child: Text(
                        _markingAll ? 'Updating…' : 'Mark all as read',
                      ),
                    ),
                ],
              ),
            ),
          ],
          const Divider(height: 1, color: SitewiseM3.divider),
          Expanded(
            child: RefreshIndicator(
              color: SitewiseM3.primary,
              onRefresh: _load,
              child: LayoutBuilder(
                builder: (context, constraints) => ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: EdgeInsets.zero,
                  children: [
                    if (_loading)
                      _loadingSkeleton()
                    else if (_error != null)
                      SizedBox(
                        height: constraints.maxHeight,
                        child: _errorState(),
                      )
                    else if (visibleItems.isEmpty)
                      SizedBox(
                        height: constraints.maxHeight,
                        child: _emptyState(),
                      )
                    else
                      ..._groupedNotifications(visibleItems),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  double _adaptiveHeight(
    double available,
    int itemCount, {
    required bool hasError,
    required bool isEmpty,
  }) {
    final maxHeight = available * .88;
    final minHeight = maxHeight < 260.0 ? maxHeight : 260.0;
    final contentHeight = _loading
        ? 480.0
        : hasError || isEmpty
        ? 350.0
        : 145.0 + (itemCount * 78.0) + (itemCount > 5 ? 24.0 : 0.0);
    return contentHeight.clamp(minHeight, maxHeight).toDouble();
  }

  Widget _filterChip(
    String label, {
    required bool selected,
    required VoidCallback onTap,
  }) => Semantics(
    button: true,
    selected: selected,
    child: InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        decoration: BoxDecoration(
          color: selected ? SitewiseM3.quiet : SitewiseM3.paper,
          borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
          border: Border.all(
            color: selected ? SitewiseM3.quiet : SitewiseM3.line,
          ),
        ),
        child: Text(
          label,
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 12,
            fontWeight: FontWeight.w700,
            color: selected ? SitewiseM3.primary : SitewiseM3.muted,
          ),
        ),
      ),
    ),
  );

  Widget _errorState() => Padding(
    padding: const EdgeInsets.all(24),
    child: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        const Icon(
          Icons.notifications_off_outlined,
          size: 42,
          color: SitewiseM3.muted,
          semanticLabel: 'Notification error',
        ),
        const SizedBox(height: 14),
        Text(
          'Unable to load notifications',
          textAlign: TextAlign.center,
          style: SitewiseM3Type.h2.copyWith(fontSize: 17),
        ),
        const SizedBox(height: 8),
        const Text(
          "We couldn't retrieve your notifications right now. Please try again.",
          textAlign: TextAlign.center,
          style: TextStyle(
            fontFamily: kFontFamily,
            color: SitewiseM3.muted,
            height: 1.45,
          ),
        ),
        const SizedBox(height: 18),
        FilledButton.icon(
          onPressed: _load,
          icon: const Icon(Icons.refresh_rounded, size: 18),
          label: const Text('Try again'),
        ),
      ],
    ),
  );

  Widget _emptyState() => const Padding(
    padding: EdgeInsets.all(24),
    child: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Icon(
          Icons.notifications_none_rounded,
          size: 44,
          color: SitewiseM3.primary,
          semanticLabel: 'Notifications',
        ),
        SizedBox(height: 14),
        Text(
          "You're all caught up",
          textAlign: TextAlign.center,
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 17,
            fontWeight: FontWeight.w700,
            color: SitewiseM3.ink,
          ),
        ),
        SizedBox(height: 8),
        Text(
          'New property updates and verification requests will appear here.',
          textAlign: TextAlign.center,
          style: TextStyle(
            fontFamily: kFontFamily,
            color: SitewiseM3.muted,
            height: 1.45,
          ),
        ),
      ],
    ),
  );

  Widget _loadingSkeleton() => Padding(
    padding: const EdgeInsets.fromLTRB(20, 8, 20, 8),
    child: Column(
      children: List.generate(4, (index) => const _NotificationSkeletonRow()),
    ),
  );

  List<Widget> _groupedNotifications(List<SitewiseNotification> items) {
    final children = <Widget>[];
    DateTime? previousDate;
    for (final item in items) {
      final localDate = item.createdAt.toLocal();
      final date = DateTime(localDate.year, localDate.month, localDate.day);
      if (previousDate == null || date != previousDate) {
        children.add(
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 6),
            child: Text(
              _dateGroupLabel(date),
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 11,
                fontWeight: FontWeight.w700,
                color: SitewiseM3.muted,
              ),
            ),
          ),
        );
        previousDate = date;
      }
      children.add(_notificationRow(item));
      children.add(
        const Divider(height: 1, indent: 68, color: SitewiseM3.divider),
      );
    }
    if (children.isNotEmpty) children.removeLast();
    return children;
  }

  Widget _notificationRow(SitewiseNotification item) => InkWell(
    onTap: () => _open(item),
    child: Padding(
      padding: const EdgeInsets.fromLTRB(20, 13, 18, 13),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 38,
            height: 38,
            decoration: const BoxDecoration(
              color: SitewiseM3.quiet,
              shape: BoxShape.circle,
            ),
            child: Icon(
              _iconFor(item.eventType),
              size: 20,
              color: SitewiseM3.primary,
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  item.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 13,
                    fontWeight: item.isRead ? FontWeight.w600 : FontWeight.w700,
                    color: SitewiseM3.ink,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  item.message,
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 12,
                    height: 1.4,
                    color: SitewiseM3.muted,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  '${item.propertyName ?? (item.propertyId == null ? 'Property update' : 'Property #${item.propertyId}')} · ${_relativeTimestamp(item.createdAt)}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 10,
                    color: SitewiseM3.muted,
                  ),
                ),
              ],
            ),
          ),
          if (!item.isRead) ...[
            const SizedBox(width: 8),
            Padding(
              padding: EdgeInsets.only(top: 5),
              child: Semantics(
                label: 'Unread',
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: SitewiseM3.primary,
                    shape: BoxShape.circle,
                  ),
                  child: SizedBox(width: 8, height: 8),
                ),
              ),
            ),
          ],
        ],
      ),
    ),
  );

  IconData _iconFor(String eventType) {
    final type = eventType.toLowerCase();
    if (type.contains('panorama') || type.contains('360')) {
      return Icons.threesixty_rounded;
    }
    if (type.contains('inspection')) return Icons.fact_check_outlined;
    if (type.contains('ownership') || type.contains('owner')) {
      return Icons.verified_user_outlined;
    }
    if (type.contains('agent') || type.contains('assignment')) {
      return Icons.assignment_ind_outlined;
    }
    if (type.contains('property') || type.contains('listing')) {
      return Icons.home_work_outlined;
    }
    return Icons.notifications_active_outlined;
  }

  String _dateGroupLabel(DateTime date) {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final difference = today.difference(date).inDays;
    if (difference == 0) return 'Today';
    if (difference == 1) return 'Yesterday';
    return '${_month(date.month)} ${date.day}, ${date.year}';
  }

  String _relativeTimestamp(DateTime value) {
    if (value.millisecondsSinceEpoch == 0) return 'Time unavailable';
    final difference = DateTime.now().difference(value.toLocal());
    if (difference.isNegative || difference.inMinutes < 1) return 'Just now';
    if (difference.inMinutes < 60) return '${difference.inMinutes}m ago';
    if (difference.inHours < 24) return '${difference.inHours}h ago';
    if (difference.inDays == 1) return 'Yesterday';
    if (difference.inDays < 7) return '${difference.inDays}d ago';
    final local = value.toLocal();
    return '${_month(local.month)} ${local.day}';
  }

  String _month(int month) => const [
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'May',
    'Jun',
    'Jul',
    'Aug',
    'Sep',
    'Oct',
    'Nov',
    'Dec',
  ][month - 1];
}

class _NotificationSkeletonRow extends StatelessWidget {
  const _NotificationSkeletonRow();

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 12),
    child: Column(
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const _SkeletonBlock(width: 38, height: 38, circular: true),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: const [
                  _SkeletonBlock(width: 170, height: 12),
                  SizedBox(height: 9),
                  _SkeletonBlock(width: double.infinity, height: 10),
                  SizedBox(height: 6),
                  _SkeletonBlock(width: 125, height: 10),
                ],
              ),
            ),
          ],
        ),
        const SizedBox(height: 14),
        const Divider(height: 1, color: SitewiseM3.divider),
      ],
    ),
  );
}

class _SkeletonBlock extends StatelessWidget {
  const _SkeletonBlock({
    required this.width,
    required this.height,
    this.circular = false,
  });

  final double width;
  final double height;
  final bool circular;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: width,
    height: height,
    child: DecoratedBox(
      decoration: BoxDecoration(
        color: SitewiseM3.line.withValues(alpha: .65),
        borderRadius: circular
            ? null
            : BorderRadius.circular(SitewiseM3.radiusPill),
        shape: circular ? BoxShape.circle : BoxShape.rectangle,
      ),
    ),
  );
}
