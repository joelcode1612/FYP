import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:universal_web/web.dart' as web;

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/administration/presentation/components/admin_ops_kit.dart';
import 'package:sitewise_jaspr_web/features/administration/data/admin_api.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/dashboard_kit.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';

/// Administrator **Login History** — `/admin/activity`.
///
/// The only records shown are successful sign-ins read from Supabase Auth by
/// `GET /api/v1/staff/audit/login-history` (administrator + MFA protected).
/// Every filter is applied by the backend before pagination. When that audit
/// source is not exposed on the deployment the page says so: it never shows
/// zero counts or invented rows, and it never falls back to `last_login`.
@client
class AdminLoginHistoryPage extends StatefulComponent {
  const AdminLoginHistoryPage({super.key});

  @override
  State<AdminLoginHistoryPage> createState() => _LoginHistoryState();
}

class _LoginHistoryState extends State<AdminLoginHistoryPage> {
  static const _roles = <(String, String)>[
    ('all', 'All roles'),
    ('admin', 'Administrator'),
    ('owner', 'Property Owner'),
    ('agent', 'Agent'),
    ('entrepreneur', 'Entrepreneur'),
  ];
  static const _periods = <(String, String)>[
    ('all', 'All available dates'),
    ('today', 'Today'),
    ('7d', 'Last 7 days'),
    ('30d', 'Last 30 days'),
  ];
  static const _pageSize = 25;
  static const _exportCap = 200;
  static const _months = [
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
  ];

  LoginHistoryPage? _data;
  bool _loading = true;
  String? _error;
  int _loadSequence = 0;
  String _role = 'all';
  String _period = 'all';
  String _search = '';
  String _committedSearch = '';
  int _searchEpoch = 0;
  Timer? _debounce;
  int _currentPage = 1;
  bool _exporting = false;
  String? _exportMessage;
  bool _exportFailed = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    // Invalidate in-flight responses so a late result cannot overwrite a
    // newer filter state after this component is gone.
    _loadSequence++;
    _debounce?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    final sequence = ++_loadSequence;
    setState(() => _loading = true);
    try {
      final snapshot = await AppLocator.adminApi.fetchLoginHistory(
        page: _currentPage,
        pageSize: _pageSize,
        search: _committedSearch,
        role: _role,
        period: _period,
      );
      if (!mounted || sequence != _loadSequence) return;
      setState(() {
        _data = snapshot;
        _loading = false;
        _error = null;
      });
    } catch (error) {
      if (!mounted || sequence != _loadSequence) return;
      setState(() {
        _loading = false;
        _error = AdminApi.message(error);
      });
    }
  }

  void _restart({int page = 1}) {
    _debounce?.cancel();
    setState(() => _currentPage = page);
    unawaited(_load());
  }

  void _onSearchInput(String value) {
    _search = value;
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), () {
      if (!mounted) return;
      setState(() => _committedSearch = _search);
      _restart();
    });
  }

  void _clearFilters() {
    setState(() {
      _role = 'all';
      _period = 'all';
      _search = '';
      _committedSearch = '';
      _searchEpoch++;
    });
    _restart();
  }

  bool get _hasFilters =>
      _role != 'all' || _period != 'all' || _committedSearch.isNotEmpty;

  /// Malaysia Time (UTC+8) regardless of the browser's own timezone.
  DateTime _myt(String iso) {
    final parsed = DateTime.tryParse(iso)?.toUtc();
    return parsed == null
        ? DateTime.fromMillisecondsSinceEpoch(
            0,
            isUtc: true,
          ).add(const Duration(hours: 8))
        : parsed.add(const Duration(hours: 8));
  }

  String _dateInMyt(String iso) {
    final value = _myt(iso);
    return '${value.day} ${_months[value.month - 1]} ${value.year}';
  }

  String _timeInMyt(String iso) {
    final value = _myt(iso);
    final hh = value.hour.toString().padLeft(2, '0');
    final mm = value.minute.toString().padLeft(2, '0');
    return '$hh:$mm MYT';
  }

  Future<void> _exportCsv() async {
    if (_exporting) return;
    setState(() {
      _exporting = true;
      _exportMessage = null;
      _exportFailed = false;
    });
    try {
      final snapshot = await AppLocator.adminApi.fetchLoginHistory(
        page: 1,
        pageSize: _exportCap,
        search: _committedSearch,
        role: _role,
        period: _period,
      );
      if (!mounted) return;
      if (!snapshot.available) {
        setState(() {
          _exporting = false;
          _exportFailed = true;
          _exportMessage = 'Export unavailable: ${snapshot.detail}';
        });
        return;
      }
      _saveCsv(
        AdminApi.loginHistoryCsv(
          snapshot.events,
          dateInMyt: _dateInMyt,
          timeInMyt: _timeInMyt,
        ),
      );
      setState(() {
        _exporting = false;
        _exportMessage =
            'Downloaded ${snapshot.events.length} matching sign-ins'
            '${snapshot.total > snapshot.events.length ? ' of ${snapshot.total} (export limit: $_exportCap rows)' : ''}.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _exporting = false;
        _exportFailed = true;
        _exportMessage = 'Export failed: ${AdminApi.message(error)}';
      });
    }
  }

  void _saveCsv(String csv) {
    final blob = web.Blob(
      [utf8.encode(csv).toJS].toJS,
      web.BlobPropertyBag(type: 'text/csv;charset=utf-8'),
    );
    final url = web.URL.createObjectURL(blob);
    web.HTMLAnchorElement()
      ..href = url
      ..download = 'sitewise-login-history.csv'
      ..click();
    web.URL.revokeObjectURL(url);
  }

  Component _selectField(
    String labelText,
    List<(String, String)> values,
    String current,
    void Function(String) onChanged,
  ) => Field(
    labelText: labelText,
    child: select(
      attributes: {'aria-label': labelText},
      events: events<List<String>>(
        onInput: (values) {
          final next = values.firstOrNull;
          if (next != null && next != current) onChanged(next);
        },
      ),
      [
        for (final (key, label) in values)
          option(
            value: key,
            attributes: key == current ? const {'selected': ''} : null,
            [Component.text(label)],
          ),
      ],
    ),
  );

  Component _filters() => div(classes: 'sa-filter-area', [
    div(classes: 'sa-filter-grid', [
      div(classes: 'sa-search-field', [
        SearchInput(
          key: ValueKey('lh-search-$_searchEpoch'),
          label: 'Search users',
          placeholder: 'Name or email…',
          ariaLabel: 'Search login history by user name or email',
          onInput: _onSearchInput,
        ),
      ]),
      _selectField('Account role', _roles, _role, (value) {
        setState(() => _role = value);
        _restart();
      }),
      _selectField('Date range', _periods, _period, (value) {
        setState(() => _period = value);
        _restart();
      }),
    ]),
    if (_hasFilters)
      div(classes: 'sa-filter-bottom', [
        span(classes: 'sa-filter-active', [
          const Icon('filter_alt', size: 'sm'),
          const Component.text('Filters applied'),
        ]),
        ActionButton('Clear filters', variant: 'ghost', onClick: _clearFilters),
      ]),
  ]);

  Component _summary() {
    final summary = _data?.summary;
    final known = summary?.available == true;
    String value(int? count) => known && count != null ? '$count' : '—';
    return div(classes: 'lh-summary', [
      StatCard(
        label: "Today's sign-ins",
        value: value(summary?.today),
        icon: 'login',
        note: known ? null : 'Audit source unavailable',
      ),
      StatCard(
        label: 'Unique users today',
        value: value(summary?.uniqueToday),
        icon: 'groups',
        note: known && summary?.uniqueToday == null
            ? 'Could not be counted exactly'
            : known
            ? null
            : 'Audit source unavailable',
      ),
      StatCard(
        label: 'Sign-ins in the last 7 days',
        value: value(summary?.last7Days),
        icon: 'calendar_month',
        note: known ? null : 'Audit source unavailable',
      ),
    ]);
  }

  Component _table() {
    final data = _data;
    if (_loading && data == null) {
      return div(classes: 'sa-state lh-inline-loading', [
        const Icon('progress_activity', size: 'sm'),
        const Component.text('Loading sign-ins…'),
      ]);
    }
    if (data != null && !data.available) {
      return div(classes: 'sa-state', [
        Callout(
          'Login records are unavailable: ${data.detail}',
          tone: 'danger',
          icon: 'error',
        ),
        ActionButton(
          'Retry',
          variant: 'secondary',
          onClick: () => unawaited(_load()),
        ),
      ]);
    }
    if (_error != null && data == null) {
      return div(classes: 'sa-state', [
        Callout(
          'Login history could not be loaded: $_error',
          tone: 'danger',
          icon: 'error',
        ),
        ActionButton(
          'Try again',
          variant: 'secondary',
          onClick: () => unawaited(_load()),
        ),
      ]);
    }
    if (data == null || data.events.isEmpty) {
      return div(classes: 'sa-state', [
        InlineEmpty(
          _hasFilters
              ? 'No recorded sign-ins match the selected filters.'
              : 'No sign-ins have been recorded in the available history.',
        ),
        if (_hasFilters)
          ActionButton(
            'Clear filters',
            variant: 'secondary',
            onClick: _clearFilters,
          ),
      ]);
    }
    return TableScroll(
      classes: 'sa-table-scroll',
      label: 'Login history',
      children: [
        table(classes: 'sa-table', [
          thead([
            tr([
              th([const Component.text('User')]),
              th([const Component.text('Account role')]),
              th([const Component.text('Login date')]),
              th([const Component.text('Login time')]),
              th([const Component.text('Status')]),
            ]),
          ]),
          tbody([
            for (final event in data.events)
              tr([
                td([
                  div(classes: 'sa-person-cell', [
                    span(classes: 'sa-person-primary', [
                      Component.text(event.userLabel),
                    ]),
                    if (event.name.trim().isNotEmpty &&
                        event.email.trim().isNotEmpty)
                      span(classes: 'sa-person-muted', [
                        Component.text(event.email),
                      ]),
                  ]),
                ]),
                td([Component.text(event.role ?? 'Not recorded')]),
                td([Component.text(_dateInMyt(event.createdAt))]),
                td([Component.text(_timeInMyt(event.createdAt))]),
                td([StatusBadge('Successful', tone: 'success', dot: true)]),
              ]),
          ]),
        ]),
      ],
    );
  }

  Component _pager() {
    final data = _data;
    if (data == null || !data.available || data.total == 0) {
      return const span([]);
    }
    final lastPage = (data.total / data.pageSize).ceil();
    final current = data.page;
    final firstRow = (current - 1) * data.pageSize + 1;
    final lastRow = (current * data.pageSize).clamp(0, data.total);
    return div(classes: 'sa-pager', [
      span(classes: 'sa-pager-summary', [
        Component.text('Showing $firstRow–$lastRow of ${data.total} sign-ins'),
      ]),
      div(classes: 'sa-pager-actions', [
        ActionButton(
          'Previous',
          variant: 'secondary',
          onClick: _loading || current <= 1
              ? null
              : () => _restart(page: current - 1),
        ),
        span(classes: 'sa-page-current', [
          Component.text('$current / $lastPage'),
        ]),
        ActionButton(
          'Next',
          variant: 'secondary',
          onClick: _loading || current >= lastPage
              ? null
              : () => _restart(page: current + 1),
        ),
      ]),
    ]);
  }

  @override
  Component build(BuildContext context) {
    final data = _data;
    return AppLayout(
      role: AppRole.admin,
      currentRoute: '/admin/activity',
      title: 'Login History',
      eyebrow: 'Security & access',
      subtitle: 'Monitor user sign-in activity across SiteWise.',
      actions: [
        ActionButton(
          'Refresh',
          variant: 'secondary',
          icon: 'refresh',
          onClick: _loading ? null : () => unawaited(_load()),
        ),
        ActionButton(
          _exporting ? 'Exporting…' : 'Export CSV',
          variant: 'secondary',
          icon: 'download',
          onClick: _exporting || data != null && !data.available
              ? null
              : () => unawaited(_exportCsv()),
        ),
      ],
      child: div(classes: 'sa-page stack stack--sections', [
        if (_exportMessage != null)
          Callout(
            _exportMessage!,
            tone: _exportFailed ? 'danger' : 'success',
            icon: _exportFailed ? 'error' : 'download_done',
          ),
        if (_error != null && data != null)
          Callout(
            'Refresh failed: $_error. Last loaded sign-ins remain visible.',
            tone: 'warning',
            icon: 'warning',
          ),
        _summary(),
        section(classes: 'sa-panel', [
          div(classes: 'sa-panel-head', [
            div(classes: 'sa-heading-copy', [
              h2([const Component.text('Sign-in records')]),
              p([
                const Component.text(
                  'Successful sign-ins recorded by Supabase Auth',
                ),
              ]),
            ]),
            span(classes: 'sa-total', [
              Component.text(
                data == null
                    ? (_loading ? 'Loading…' : 'Unavailable')
                    : data.available
                    ? '${data.total} matching ${data.total == 1 ? 'sign-in' : 'sign-ins'}'
                    : 'Source unavailable',
              ),
            ]),
          ]),
          _filters(),
          if (data?.notes.isNotEmpty == true)
            div(classes: 'sa-notes', [
              for (final note in data!.notes)
                p([const Icon('info', size: 'sm'), Component.text(note)]),
            ]),
          _table(),
          _pager(),
        ]),
        if (data?.historyFrom != null)
          p(classes: 'sa-readonly', [
            const Icon('info', size: 'sm'),
            Component.text(
              'Available sign-in history begins ${_dateInMyt(data!.historyFrom!)} '
              '(Malaysia Time). This is the deployed retention window, not '
              'lifetime account history.',
            ),
          ])
        else
          p(classes: 'sa-readonly', [
            const Icon('info', size: 'sm'),
            const Component.text(
              'The available history boundary could not be determined. '
              'Read-only audit access · Administrator MFA required.',
            ),
          ]),
      ]),
    );
  }
}
