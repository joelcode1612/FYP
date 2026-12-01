import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/administration/data/admin_api.dart';
import 'package:sitewise_jaspr_web/features/administration/presentation/components/admin_ops_kit.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/dashboard_kit.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';

/// Admin Dashboard (`/admin`).
///
/// Presentation follows the approved `#admin` prototype: one compact page
/// header, four KPI tiles, a four-up chart row, a two-up secondary row and a
/// review/activity pair at the bottom. Every number, category, legend and link
/// still comes from `GET /api/v1/staff/dashboard` and the audit feed; nothing
/// here is hardcoded sample data.
@client
class DashboardPage extends StatefulComponent {
  const DashboardPage({super.key});

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  late Future<Map<String, dynamic>> _statistics = AppLocator.adminApi
      .dashboard();
  late Future<List<AuditEvent>> _activity = AppLocator.adminApi.listAudit();

  @override
  Component build(BuildContext context) => AppLayout(
    role: AppRole.admin,
    currentRoute: '/admin',
    title: 'Dashboard',
    // The page renders its own compact header so the shared page head does not
    // add a second, taller title block above the KPIs.
    showPageHead: false,
    child: div(classes: 'admin-dashboard', [
      header(classes: 'adx-head', [
        div(classes: 'adx-head__main', [
          span(classes: 'adx-overline', [const Component.text('Admin workspace')]),
          h1(classes: 'adx-title', [const Component.text('Dashboard')]),
          p(classes: 'adx-sub', [
            const Component.text(
              'Property, account and inspection activity across SiteWise.',
            ),
          ]),
        ]),
        div(classes: 'adx-head__actions', [
          const ActionLink(
            'Review queue',
            href: '/admin/listings',
            icon: 'playlist_add_check',
          ),
          const ActionLink(
            'Manage agents',
            href: '/admin/agents',
            variant: 'secondary',
            icon: 'support_agent',
          ),
          const ActionLink(
            'Manage users',
            href: '/admin/users',
            variant: 'secondary',
            icon: 'group',
          ),
        ]),
      ]),
      FutureBuilder<Map<String, dynamic>>(
        future: _statistics,
        builder: (context, snapshot) {
          if (snapshot.hasError) return _statisticsUnavailable();
          final data = snapshot.data;
          if (data == null) {
            return div(classes: 'adx-card', [
              const Skeleton(variant: 'row', count: 4),
            ]);
          }
          return Component.fragment([
            _kpis(data),
            _charts(data),
            _secondary(data),
          ]);
        },
      ),
      div(classes: 'adx-bottom', [
        FutureBuilder<Map<String, dynamic>>(
          future: _statistics,
          builder: (context, snapshot) {
            if (snapshot.hasError) return _reviewUnavailable();
            final data = snapshot.data;
            if (data == null) {
              return div(classes: 'adx-card', [
                div(classes: 'adx-card__head', [
                  h2(classes: 'adx-card__title', [
                    const Component.text('Awaiting property review'),
                  ]),
                ]),
                const Skeleton(variant: 'row', count: 3),
              ]);
            }
            return _reviewCard(data);
          },
        ),
        _activityCard(),
      ]),
    ]),
  );

  // --- States ----------------------------------------------------------

  void _reloadStatistics() {
    setState(() {
      _statistics = AppLocator.adminApi.dashboard();
    });
  }

  void _reloadActivity() {
    setState(() {
      _activity = AppLocator.adminApi.listAudit();
    });
  }

  Component _statisticsUnavailable() => div(classes: 'adx-card', [
    div(classes: 'adx-card__head', [
      h2(classes: 'adx-card__title', [
        const Component.text('Dashboard statistics'),
      ]),
    ]),
    const InlineEmpty('Statistics are unavailable.'),
    div(classes: 'adx-card__foot', [
      ActionButton(
        'Try again',
        variant: 'secondary',
        icon: 'refresh',
        onClick: _reloadStatistics,
      ),
    ]),
  ]);

  Component _reviewUnavailable() => div(classes: 'adx-card', [
    div(classes: 'adx-card__head', [
      h2(classes: 'adx-card__title', [
        const Component.text('Awaiting property review'),
      ]),
    ]),
    const InlineEmpty('Pending reviews are unavailable.'),
    div(classes: 'adx-card__foot', [
      ActionButton(
        'Try again',
        variant: 'secondary',
        icon: 'refresh',
        onClick: _reloadStatistics,
      ),
    ]),
  ]);

  // --- Sections --------------------------------------------------------

  Component _kpis(Map<String, dynamic> data) => div(classes: 'adx-kpis', [
    _kpi(
      'Total properties',
      data['total_properties'] as int,
      '/admin/listings',
      'domain',
    ),
    _kpi(
      'Published listings',
      data['published'] as int,
      '/admin/listings',
      'public',
    ),
    _kpi(
      'Pending property reviews',
      data['pending_reviews'] as int,
      '/admin/listings',
      'pending_actions',
    ),
    _kpi(
      'Registered users',
      data['registered_users'] as int,
      '/admin/users',
      'group',
    ),
  ]);

  Component _charts(Map<String, dynamic> data) {
    final total = data['total_properties'] as int;
    final published = data['published'] as int;
    final verification = _counts(data['verification']);
    final known = [
      'not_submitted',
      'pending',
      'under_review',
      'verified',
      'information_requested',
      'rejected',
    ];
    final other = verification.entries
        .where((entry) => !known.contains(entry.key))
        .fold(0, (sum, entry) => sum + entry.value);
    final states = _counts(data['states']).entries.toList()
      ..sort((first, second) => second.value.compareTo(first.value));
    final types = _counts(data['types']).entries.toList()
      ..sort((first, second) => second.value.compareTo(first.value));
    return div(classes: 'adx-grid adx-grid--4', [
      _panel(
        'Publication status',
        _donut([
          ('Published', published),
          ('Unpublished', total - published),
        ]),
      ),
      _panel(
        'Verification status',
        _bars([
          ('Not submitted', verification['not_submitted'] ?? 0),
          (
            'Awaiting review',
            (verification['pending'] ?? 0) +
                (verification['under_review'] ?? 0),
          ),
          ('Approved', verification['verified'] ?? 0),
          ('Needs correction', verification['information_requested'] ?? 0),
          ('Rejected', verification['rejected'] ?? 0),
          if (other > 0) ('Other status', other),
        ]),
      ),
      _panel(
        'Properties by state',
        div([
          _bars(
            states.take(6).map((entry) => (entry.key, entry.value)).toList(),
          ),
          if (states.length > 6)
            details([
              summary([const Component.text('View remaining states')]),
              _bars(
                states
                    .skip(6)
                    .map((entry) => (entry.key, entry.value))
                    .toList(),
                maximum: states.first.value,
              ),
            ]),
        ]),
      ),
      _panel(
        'Property type',
        _donut([for (final entry in types) (entry.key, entry.value)]),
      ),
    ]);
  }

  Component _secondary(Map<String, dynamic> data) => div(
    classes: 'adx-grid adx-grid--2',
    [
      _panel(
        'Registered accounts',
        _bars([
          for (final entry in _counts(data['roles']).entries)
            (
              switch (entry.key) {
                'admin' => 'Administrator',
                'owner' => 'Property owner',
                'unknown' => 'Role not recorded',
                _ => _label(entry.key),
              },
              entry.value,
            ),
        ]),
      ),
      _panel(
        'Agent inspection workload',
        _workload(
          _rows(data['workload']),
          data['workload_available'] == true,
        ),
      ),
    ],
  );

  Component _reviewCard(Map<String, dynamic> data) {
    final rows = _rows(data['reviews']);
    return div(classes: 'adx-card adx-card--flush', [
      div(classes: 'adx-card__head', [
        h2(classes: 'adx-card__title', [
          const Component.text('Awaiting property review'),
        ]),
        span(classes: 'adx-card__count', [Component.text('${rows.length}')]),
      ]),
      if (rows.isEmpty)
        const InlineEmpty('No properties are awaiting review.')
      else
        TableScroll(
          label: 'Pending property reviews',
          classes: 'adx-table-scroll',
          children: [
            table(classes: 'adx-table', [
              thead([
                tr([
                  _head('Property'),
                  _head('Location'),
                  _head('Assigned Agent'),
                  _head('Verification status'),
                  th(
                    classes: 'acts',
                    attributes: const {'scope': 'col'},
                    [const Component.text('Actions')],
                  ),
                ]),
              ]),
              tbody([
                for (final row in rows)
                  tr([
                    td([
                      Component.text(
                        row['name'] as String? ?? 'Unnamed property',
                      ),
                    ]),
                    td([Component.text(_location(row))]),
                    td([Component.text(row['agent'] as String? ?? 'Unassigned')]),
                    td([
                      StatusBadge(
                        row['status'] == 'under_review'
                            ? 'Under review'
                            : 'Awaiting review',
                        tone: 'warning',
                      ),
                    ]),
                    td(
                      classes: 'acts',
                      [
                        ActionLink(
                          'Review',
                          href: '/admin/listing-detail?id=${row['id']}',
                          variant: 'secondary',
                        ),
                      ],
                    ),
                  ]),
              ]),
            ]),
          ],
        ),
      div(classes: 'adx-card__foot', [
        ActionLink(
          'Open verification queue',
          href: '/admin/listings',
          variant: 'secondary',
          icon: 'arrow_forward',
        ),
      ]),
    ]);
  }

  Component _activityCard() => div(classes: 'adx-card', [
    div(classes: 'adx-card__head', [
      h2(classes: 'adx-card__title', [const Component.text('Recent activity')]),
    ]),
    FutureBuilder<List<AuditEvent>>(
      future: _activity,
      builder: (context, snapshot) {
        if (snapshot.hasError) {
          return Component.fragment([
            const InlineEmpty('Recent activity is unavailable.'),
            div(classes: 'adx-card__foot', [
              ActionButton(
                'Try again',
                variant: 'secondary',
                icon: 'refresh',
                onClick: _reloadActivity,
              ),
            ]),
          ]);
        }
        final events = snapshot.data;
        if (events == null) {
          return const Skeleton(variant: 'row', count: 3);
        }
        if (events.isEmpty) {
          return const InlineEmpty('No activity recorded yet.');
        }
        return ol(classes: 'adx-timeline', [
          for (final event in events.take(6))
            li([
              span(
                classes: 'adx-timeline__dot',
                attributes: const {'aria-hidden': 'true'},
                [],
              ),
              div(classes: 'adx-timeline__body', [
                strong([
                  Component.text(_label(event.action.split('.').last)),
                ]),
                span([
                  Component.text(
                    '${event.performedByEmail.isEmpty ? 'User not recorded' : event.performedByEmail} · ${_when(event.createdAt)}',
                  ),
                ]),
              ]),
            ]),
        ]);
      },
    ),
    div(classes: 'adx-card__foot', [
      ActionLink(
        'View all activity',
        href: '/admin/activity',
        variant: 'secondary',
      ),
    ]),
  ]);

  Component _panel(String title, Component child) => div(classes: 'adx-card', [
    div(classes: 'adx-card__head', [
      h2(classes: 'adx-card__title', [Component.text(title)]),
    ]),
    child,
  ]);

  Component _head(String label) => th(
    attributes: const {'scope': 'col'},
    [Component.text(label)],
  );
}

Map<String, int> _counts(Object? raw) => Map<String, int>.from(raw as Map);
List<Map<String, dynamic>> _rows(Object? raw) =>
    (raw as List).cast<Map<String, dynamic>>();

Component _kpi(String label, int value, String route, String icon) => AppLink(
  to: route,
  classes: 'adx-kpi',
  children: [
    span(classes: 'adx-kpi__icon', [Icon(icon, size: 'sm')]),
    span(classes: 'adx-kpi__copy', [
      span(classes: 'adx-kpi__label', [Component.text(label)]),
      span(classes: 'adx-kpi__value', [Component.text('$value')]),
    ]),
    span(classes: 'adx-kpi__go', [
      Icon('chevron_right', size: 'sm'),
    ]),
  ],
);

Component _bars(List<(String, int)> rows, {int? maximum}) {
  if (rows.isEmpty) return const InlineEmpty('No records yet.');
  final scale =
      maximum ?? rows.fold<int>(0, (max, row) => row.$2 > max ? row.$2 : max);
  return ul(classes: 'adx-bars', [
    for (final (label, count) in rows)
      li([
        span(classes: 'adx-bars__label', [Component.text(label)]),
        strong(classes: 'adx-bars__value', [Component.text('$count')]),
        div(
          classes: 'adx-track',
          attributes: const {'aria-hidden': 'true'},
          [
            if (scale > 0 && count > 0)
              span(attributes: {'style': 'width: ${count / scale * 100}%'}, []),
          ],
        ),
      ]),
  ]);
}

const _colors = [
  'var(--action)',
  '#64cfc6',
  'var(--warning)',
  '#a295e0',
  '#78a4a7',
  '#97a4bf',
];

Component _donut(List<(String, int)> rows) {
  final total = rows.fold(0, (sum, row) => sum + row.$2);
  var offset = 0;
  final segments = <String>[];
  for (final (index, row) in rows.indexed) {
    if (row.$2 == 0) continue;
    final start = offset / total * 100;
    offset += row.$2;
    segments.add(
      '${_colors[index % _colors.length]} $start% ${offset / total * 100}%',
    );
  }
  return div(classes: 'adx-donut-layout', [
    div(
      classes: 'adx-donut',
      attributes: {
        'aria-hidden': 'true',
        if (segments.isNotEmpty)
          'style': 'background: conic-gradient(${segments.join(', ')})',
      },
      [
        div(classes: 'adx-donut__hole', [
          div([
            span(classes: 'adx-donut__value', [Component.text('$total')]),
            span(classes: 'adx-donut__caption', [const Component.text('Total')]),
          ]),
        ]),
      ],
    ),
    ul(classes: 'adx-legend', [
      for (final (index, (label, count)) in rows.indexed)
        _legend(label, _colors[index % _colors.length], count: count),
    ]),
  ]);
}

Component _legend(String label, String color, {int? count}) => li([
  span(
    classes: 'adx-legend__key',
    attributes: {'style': 'background: $color'},
    [],
  ),
  span(classes: 'adx-legend__label', [Component.text(label)]),
  if (count != null) strong([Component.text('$count')]),
]);

Component _workload(List<Map<String, dynamic>> rows, bool available) {
  if (!available) return const InlineEmpty('Agent workload is unavailable.');
  if (rows.isEmpty) return const InlineEmpty('No Agents registered yet.');
  int count(Map<String, dynamic> row, String key) => row[key] as int? ?? 0;
  List<int> active(Map<String, dynamic> row) => [
    count(row, 'requested'),
    count(row, 'ongoing') + count(row, 'needs_correction'),
    count(row, 'pending_review'),
  ];
  int sum(List<int> values) => values.fold(0, (total, value) => total + value);
  rows = [...rows]
    ..sort((first, second) => sum(active(second)).compareTo(sum(active(first))));
  final max = sum(active(rows.first));
  const labels = [
    'Pending requests',
    'Inspections in progress',
    'Awaiting Admin review',
  ];
  Component item(Map<String, dynamic> row) {
    final counts = active(row);
    return li([
      span(classes: 'adx-bars__label', [Component.text('${row['name']}')]),
      strong(classes: 'adx-bars__value', [
        Component.text('${count(row, 'completed')} completed'),
      ]),
      div(
        classes: 'adx-track',
        attributes: const {'aria-hidden': 'true'},
        [
          for (final (index, value) in counts.indexed)
            if (max > 0 && value > 0)
              span(
                attributes: {
                  'style':
                      'width: ${value / max * 100}%; background: ${_colors[index]}',
                },
                [],
              ),
        ],
      ),
      span(classes: 'adx-bars__note', [
        Component.text(
          '${counts[0]} requested · ${counts[1]} in progress · ${counts[2]} awaiting review',
        ),
      ]),
    ]);
  }

  return div([
    ul(classes: 'adx-legend adx-legend--inline', [
      for (final (index, label) in labels.indexed)
        _legend(label, _colors[index]),
    ]),
    ul(classes: 'adx-bars', [for (final row in rows.take(6)) item(row)]),
    if (rows.length > 6)
      details([
        summary([const Component.text('View remaining Agents')]),
        ul(classes: 'adx-bars', [for (final row in rows.skip(6)) item(row)]),
      ]),
  ]);
}

String _location(Map<String, dynamic> row) {
  final parts = [row['city'], row['state']]
      .whereType<String>()
      .map((value) => value.trim())
      .where((value) => value.isNotEmpty)
      .toSet();
  return parts.isEmpty ? 'Location not recorded' : parts.join(', ');
}

String _label(String raw) {
  final value = raw.replaceAll('_', ' ').trim();
  return value.isEmpty
      ? 'Event not recorded'
      : '${value[0].toUpperCase()}${value.substring(1)}';
}

String _when(String raw) {
  final date = DateTime.tryParse(raw)?.toLocal();
  if (date == null) return 'Time not recorded';
  String two(int value) => value.toString().padLeft(2, '0');
  return '${two(date.day)}/${two(date.month)}/${date.year} · ${two(date.hour)}:${two(date.minute)}';
}
