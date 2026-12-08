import 'dart:async';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/dashboard_kit.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// The administrative property directory.
///
/// `fyp.rental_properties` is the canonical source, so every property is
/// listed — published, unpublished, imported, owner- or agent-created, draft,
/// rejected and pending — whether or not a verification record exists.
///
/// [scope] selects the workspace the tab belongs to:
/// * `all` — the full directory (the default tab);
/// * `queue` — only the submissions that actually await a decision.
///
/// Both are applied server-side, so the counts, the rows and the pagination
/// always describe the same set.
class ReviewSplit extends StatefulComponent {
  const ReviewSplit({super.key, this.scope = 'all'});

  /// `all` or `queue`.
  final String scope;

  @override
  State<ReviewSplit> createState() => _ReviewSplitState();
}

typedef _ReviewData = ({
  VerificationQueuePage? page,
  VerificationQueueFilters filters,
  String? busy,
  String? notice,
  String? error,
  bool loading,
});

class _ReviewSplitState extends State<ReviewSplit> {
  /// Rows per page. The directory is paginated, so a shorter page keeps the
  /// table compact without hiding any record.
  static const int _pageSize = 7;

  VerificationDimension _dimension = VerificationDimension.listing;
  String _query = '';
  String _propertyType = '';

  bool get _queueScope => component.scope == 'queue';

  @override
  void initState() {
    super.initState();
    Future.microtask(() {
      if (!mounted) return;
      unawaited(_notifier.loadReviewPage(filters: _defaultFilters()));
    });
  }

  /// The filters this tab starts from: the scope and the page size.
  VerificationQueueFilters _defaultFilters() => VerificationQueueFilters(
    scope: _queueScope ? 'queue' : null,
    limit: _pageSize,
  );

  AdminNotifier get _notifier => context.read(adminNotifierProvider.notifier);

  void _setStatus(PropertyVerificationStatus? status) {
    final current = _notifier.reviewFilters;
    final next = _dimension == VerificationDimension.listing
        ? current.copyWith(
            listingStatus: status,
            clearListingStatus: status == null,
            offset: 0,
          )
        : current.copyWith(
            ownershipStatus: status,
            clearOwnershipStatus: status == null,
            offset: 0,
          );
    unawaited(_notifier.setReviewFilters(next));
  }

  void _applyQuery({String? propertyType}) {
    final q = _query.trim();
    // Read the value passed by the change handler so the filter applies even
    // when the rebuild carrying the new state has not run yet.
    final type = (propertyType ?? _propertyType).trim();
    unawaited(
      _notifier.setReviewFilters(
        _notifier.reviewFilters.copyWith(
          q: q,
          clearQ: q.isEmpty,
          propertyType: type,
          clearPropertyType: type.isEmpty,
          offset: 0,
        ),
      ),
    );
  }

  void _setSort(String sort) {
    if (sort.isEmpty) return;
    unawaited(
      _notifier.setReviewFilters(
        _notifier.reviewFilters.copyWith(sort: sort, offset: 0),
      ),
    );
  }

  void _setLifecycle(String value) {
    unawaited(
      _notifier.setReviewFilters(
        _notifier.reviewFilters.copyWith(
          lifecycle: value,
          clearLifecycle: value.isEmpty,
          offset: 0,
        ),
      ),
    );
  }

  void _setSource(String value) {
    unawaited(
      _notifier.setReviewFilters(
        _notifier.reviewFilters.copyWith(
          source: value,
          clearSource: value.isEmpty,
          offset: 0,
        ),
      ),
    );
  }

  void _setState(String value) {
    unawaited(
      _notifier.setReviewFilters(
        _notifier.reviewFilters.copyWith(
          state: value,
          clearState: value.isEmpty,
          offset: 0,
        ),
      ),
    );
  }

  /// Applies one of the submission-date windows as an ISO-8601 lower bound.
  void _setSubmittedWindow(String value) {
    final current = _notifier.reviewFilters;
    final from = value.isEmpty
        ? null
        : DateTime.now()
              .subtract(Duration(days: int.parse(value)))
              .toIso8601String();
    unawaited(
      _notifier.setReviewFilters(
        current.copyWith(
          submittedFrom: from,
          clearSubmittedFrom: from == null,
          offset: 0,
        ),
      ),
    );
  }

  /// The submission window currently applied, when it matches a preset.
  String _submittedWindow(VerificationQueueFilters filters) {
    final from = filters.submittedFrom;
    if (from == null || from.isEmpty) return '';
    final parsed = DateTime.tryParse(from);
    if (parsed == null) return '';
    final days = DateTime.now().difference(parsed).inDays;
    for (final window in const [30, 90, 365]) {
      if ((days - window).abs() <= 2) return '$window';
    }
    return '';
  }

  void _toggleOrder() {
    final current = _notifier.reviewFilters;
    unawaited(
      _notifier.setReviewFilters(
        current.copyWith(
          order: current.order == 'asc' ? 'desc' : 'asc',
          offset: 0,
        ),
      ),
    );
  }

  void _turnPage(int delta) {
    final current = _notifier.reviewFilters;
    final target = current.offset + delta;
    if (target < 0) return;
    unawaited(_notifier.setReviewFilters(current.copyWith(offset: target)));
  }

  /// Clears one dimension's status filter without touching the other.
  void _clearDimensionFilter(VerificationDimension dimension) {
    final current = _notifier.reviewFilters;
    unawaited(
      _notifier.setReviewFilters(
        dimension == VerificationDimension.listing
            ? current.copyWith(clearListingStatus: true, offset: 0)
            : current.copyWith(clearOwnershipStatus: true, offset: 0),
      ),
    );
  }

  void _resetFilters() {
    setState(() {
      _query = '';
      _propertyType = '';
    });
    unawaited(_notifier.setReviewFilters(_defaultFilters()));
  }

  @override
  Component build(BuildContext context) {
    final data = context.watch(
      adminNotifierProvider.select(
        (state) => (
          page: state.reviewPage,
          filters: state.reviewFilters,
          busy: state.busyAction,
          notice: state.reviewNotice,
          error: state.error,
          loading: state.loading,
        ),
      ),
    );
    final items = data.page?.items ?? const <VerificationQueueRow>[];

    return div(classes: 'alx-review', [
      if (data.notice != null)
        div(classes: 'alx-notice', [
          span(classes: 'grow', [Component.text(data.notice!)]),
          ActionButton(
            'Dismiss',
            variant: 'ghost',
            onClick: () => _notifier.clearReviewNotice(),
          ),
        ]),
      if (data.error != null)
        div(classes: 'alx-notice alx-notice--danger', [
          span(classes: 'grow', [Component.text(data.error!)]),
        ]),
      _overview(data),
      _controls(data),
      _filters(data),
      _directory(data, items),
    ]);
  }

  Component _stat(String label, String value, String iconName) =>
      div(classes: 'alx-stat', [
        Icon(iconName, size: 'sm'),
        span(classes: 'alx-stat__copy', [
          span(classes: 'alx-stat__label', [Component.text(label)]),
          span(classes: 'alx-stat__value', [Component.text(value)]),
        ]),
      ]);

  /// Directory overview. The numbers come from the server and deliberately
  /// ignore the status tab, so they do not collapse when one status is
  /// selected.
  Component _overview(_ReviewData data) {
    final summary = data.page?.summary ?? VerificationQueueSummary.empty;
    final loaded = data.page != null;
    String value(int count) => loaded ? '$count' : '—';

    return div(classes: 'alx-overview', [
      div(classes: 'alx-overview__intro', [
        h2(classes: 'alx-overview__title', [
          const Component.text('Property overview'),
        ]),
        p(classes: 'alx-overview__note', [
          const Component.text(
            'Counts follow the current search and location filters. The '
            'status chips do not narrow them.',
          ),
        ]),
      ]),
      div(classes: 'alx-stats', [
        _stat('Total properties', value(summary.total), 'inventory_2'),
        _stat('Published', value(summary.published), 'public'),
        _stat('Drafts', value(summary.drafts), 'edit_note'),
        _stat(
          'Awaiting review',
          value(summary.awaitingReview),
          'pending_actions',
        ),
      ]),
    ]);
  }

  Component _controls(_ReviewData data) {
    final filters = data.filters;
    // Only states that actually occur in scope are offered, so a filter can
    // never be selected for a value no property has.
    final states =
        (data.page?.stateCounts ?? const <String, int>{}).keys.toList()..sort();
    return div(classes: 'alx-toolbar', [
      div(classes: 'alx-search', [
        const Icon('search', size: 'sm'),
        input(
          type: InputType.search,
          attributes: {
            'value': _query,
            'placeholder':
                'Search ID, title, address, city, state or submitter',
            'aria-label': 'Search property listings',
          },
          events: events<String>(
            onInput: (value) => setState(() => _query = value),
          ),
        ),
        button(
          classes: 'btn btn--primary',
          events: events(onClick: _applyQuery),
          attributes: {
            'type': 'button',
            'aria-label': 'Apply search and property type',
          },
          [const Component.text('Search')],
        ),
      ]),
      select(
        id: 'alx-property-type',
        classes: 'alx-select',
        attributes: {'aria-label': 'Filter by property type'},
        events: events<List<String>>(
          onInput: (values) {
            final value = values.isEmpty ? '' : values.first;
            setState(() => _propertyType = value);
            _applyQuery(propertyType: value);
          },
        ),
        [
          for (final entry in const {
            '': 'All property types',
            'Shop lot': 'Shop lot',
            'Retail space': 'Retail space',
          }.entries)
            option(
              value: entry.key,
              attributes: _propertyType == entry.key
                  ? const {'selected': ''}
                  : null,
              [Component.text(entry.value)],
            ),
        ],
      ),
      _dropdown('Filter by property lifecycle', filters.lifecycle ?? '', const {
        '': 'All statuses',
        'published': 'Published',
        'approved': 'Approved, not published',
        'draft': 'Draft',
        'pending': 'Pending',
        'rejected': 'Rejected',
      }, _setLifecycle),
      _dropdown('Filter by property source', filters.source ?? '', const {
        '': 'All sources',
        'imported': 'Imported catalogue',
        'owner': 'Owner created',
        'agent': 'Agent created',
        'platform': 'Unattributed',
      }, _setSource),
      _dropdown('Filter by state', filters.state ?? '', {
        '': 'All states',
        for (final state in states)
          state: '${data.page!.stateCounts[state]} · $state',
      }, _setState),
      _dropdown(
        'Submitted within',
        _submittedWindow(filters),
        const {
          '': 'Any submission date',
          '30': 'Last 30 days',
          '90': 'Last 90 days',
          '365': 'Last 12 months',
        },
        _setSubmittedWindow,
      ),
      _dropdown('Sort listings by', filters.sort, const {
        'submitted_at': 'Submission date',
        'updated_at': 'Last updated',
        'created_at': 'Date added',
        'title': 'Property title',
        'monthly_rent': 'Monthly rent',
      }, _setSort),
      ActionButton(
        filters.order == 'asc' ? 'Ascending' : 'Descending',
        variant: 'secondary',
        icon: filters.order == 'asc' ? 'arrow_upward' : 'arrow_downward',
        onClick: data.busy == null ? _toggleOrder : null,
      ),
      if (!_isPristine(data.filters) ||
          _query.isNotEmpty ||
          _propertyType.isNotEmpty)
        ActionButton(
          'Clear filters',
          variant: 'ghost',
          icon: 'filter_alt_off',
          onClick: _resetFilters,
        ),
    ]);
  }

  /// Pristine means "no filter beyond this tab's own scope".
  bool _isPristine(VerificationQueueFilters filters) =>
      filters.q == null &&
      filters.listingStatus == null &&
      filters.ownershipStatus == null &&
      filters.lifecycle == null &&
      filters.source == null &&
      filters.propertyType == null &&
      filters.state == null &&
      filters.city == null &&
      filters.submittedFrom == null &&
      filters.submittedTo == null &&
      filters.offset == 0 &&
      filters.sort == _defaultFilters().sort &&
      filters.order == _defaultFilters().order;

  Component _dropdown(
    String labelText,
    String value,
    Map<String, String> options,
    void Function(String) onChanged,
  ) {
    return select(
      classes: 'alx-select',
      attributes: {'aria-label': labelText},
      events: events<List<String>>(
        onInput: (values) => onChanged(values.isEmpty ? '' : values.first),
      ),
      [
        for (final entry in options.entries)
          option(
            value: entry.key,
            attributes: value == entry.key ? const {'selected': ''} : null,
            [Component.text(entry.value)],
          ),
      ],
    );
  }

  Component _filters(_ReviewData data) {
    final page = data.page;
    final active = _dimension == VerificationDimension.listing
        ? data.filters.listingStatus
        : data.filters.ownershipStatus;

    // "All statuses" is the count for this dimension's scope with its own
    // filter removed — never the already-filtered page total.
    final defs = <(PropertyVerificationStatus?, String, int?)>[
      (null, 'All statuses', page?.countAll(_dimension)),
      (
        PropertyVerificationStatus.notSubmitted,
        'Not submitted',
        page?.countOf(_dimension, PropertyVerificationStatus.notSubmitted),
      ),
      (
        PropertyVerificationStatus.pending,
        'Awaiting review',
        page?.countOf(_dimension, PropertyVerificationStatus.pending),
      ),
      (
        PropertyVerificationStatus.underReview,
        'Under review',
        page?.countOf(_dimension, PropertyVerificationStatus.underReview),
      ),
      (
        PropertyVerificationStatus.verified,
        'Verified',
        page?.countOf(_dimension, PropertyVerificationStatus.verified),
      ),
      (
        PropertyVerificationStatus.rejected,
        'Rejected',
        page?.countOf(_dimension, PropertyVerificationStatus.rejected),
      ),
      (
        PropertyVerificationStatus.informationRequested,
        'Info requested',
        page?.countOf(
          _dimension,
          PropertyVerificationStatus.informationRequested,
        ),
      ),
    ];

    // The OTHER dimension's filter is still applied server-side. Showing it
    // makes sure a reviewer can never be puzzled by records that a filter they
    // cannot see has removed.
    final hiddenDimension = _dimension == VerificationDimension.listing
        ? VerificationDimension.ownership
        : VerificationDimension.listing;
    final hiddenStatus = hiddenDimension == VerificationDimension.ownership
        ? data.filters.ownershipStatus
        : data.filters.listingStatus;

    return div(classes: 'alx-filterbar', [
      span(classes: 'alx-filterbar__label', [
        const Component.text('Verification type'),
      ]),
      for (final dimension in VerificationDimension.values)
        button(
          classes:
              'alx-chip${_dimension == dimension ? ' is-active' : ''}',
          attributes: {
            'type': 'button',
            'aria-pressed': (_dimension == dimension).toString(),
          },
          events: events(
            onClick: () => setState(() => _dimension = dimension),
          ),
          [Component.text(dimension.label)],
        ),
      span(classes: 'alx-filterbar__sep', []),
      span(classes: 'alx-filterbar__label', [
        const Component.text('Review status'),
      ]),
      for (final (status, text, count) in defs)
        button(
          classes: 'alx-chip${status == active ? ' is-active' : ''}',
          attributes: {
            'type': 'button',
            'aria-pressed': (status == active).toString(),
          },
          events: events(onClick: () => _setStatus(status)),
          [
            Component.text(text),
            if (count != null)
              span(classes: 'alx-chip__count', [Component.text('$count')]),
          ],
        ),
      if (hiddenStatus != null) ...[
        span(classes: 'alx-filterbar__sep', []),
        button(
          classes: 'alx-chip alx-chip--clear is-active',
          attributes: {'type': 'button'},
          events: events(
            onClick: () => _clearDimensionFilter(hiddenDimension),
          ),
          [
            Component.text(
              '${hiddenDimension.label} · ${hiddenStatus.label}',
            ),
            span(classes: 'alx-chip__count', [const Component.text('×')]),
          ],
        ),
      ],
    ]);
  }

  Component _directory(_ReviewData data, List<VerificationQueueRow> items) {
    return div(classes: 'alx-directory', [
      div(classes: 'alx-directory__head', [
        div([
          h2(classes: 'alx-directory__title', [
            Component.text(
              _queueScope ? 'Verification queue' : 'Property directory',
            ),
          ]),
          p(classes: 'alx-directory__count', [
            Component.text(_countLine(data)),
          ]),
        ]),
        ActionButton(
          data.loading ? 'Refreshing…' : 'Refresh',
          variant: 'secondary',
          icon: 'refresh',
          onClick: data.loading
              ? null
              : () => unawaited(
                  _notifier.loadReviewPage(filters: _notifier.reviewFilters),
                ),
        ),
      ]),
      if (items.isEmpty)
        div(classes: 'alx-empty', [
          EmptyState(
            title: data.loading
                ? 'Loading property listings…'
                : data.error != null && data.page == null
                ? 'Could not load the directory'
                : _queueScope
                ? 'Nothing awaiting a decision'
                : 'No properties match',
            body: data.loading
                ? 'Reading the latest property records.'
                : data.error != null && data.page == null
                ? 'The server has not returned the list. Try refreshing.'
                : _queueScope
                ? 'Every submission has been decided. Properties that were '
                      'never submitted are listed under All properties.'
                : 'Try a different search, lifecycle, source or status.',
            action:
                data.error != null && data.page == null && !data.loading
                ? ActionButton(
                    'Try again',
                    variant: 'primary',
                    onClick: () => unawaited(
                      _notifier.loadReviewPage(
                        filters: _notifier.reviewFilters,
                      ),
                    ),
                  )
                : null,
          ),
        ])
      else
        TableScroll(
          classes: 'alx-table-scroll',
          label: _queueScope ? 'Verification queue' : 'Property directory',
          children: [
            table(classes: 'alx-table', [
              thead([
                tr([
                  _column('Property'),
                  _column('Rent and area', classes: 'num'),
                  _column('Verification'),
                  _column('Publication'),
                  _column('Action', classes: 'acts'),
                ]),
              ]),
              tbody([for (final item in items) _queueRow(item)]),
            ]),
          ],
        ),
      _pager(data),
    ]);
  }

  String _countLine(_ReviewData data) {
    final total = data.page?.total;
    if (total == null) return 'Property directory';
    return '$total ${total == 1 ? 'property' : 'properties'} found';
  }

  Component _column(String label, {String? classes}) => th(
    classes: classes,
    attributes: {'scope': 'col'},
    [Component.text(label)],
  );

  Component _queueRow(VerificationQueueRow item) {
    final href =
        '/admin/listing-detail?id=${Uri.encodeComponent('${item.propertyId}')}';
    final canReview = _queueScope && item.isActionable;
    final location = [item.city, item.state]
        .whereType<String>()
        .map((part) => part.trim())
        .where((part) => part.isNotEmpty)
        .toSet()
        .join(', ');
    final submitter = switch (item.source) {
      'owner' => 'Owner',
      'agent' => 'Agent',
      'imported' => 'Imported catalogue',
      _ => null,
    };
    // The API's submitter name is joined from the Owner account.
    final ownerName = item.source == 'owner'
        ? item.submitterName?.trim()
        : null;
    final submittedBy = ownerName != null && ownerName.isNotEmpty
        ? 'Owner · $ownerName'
        : (submitter ?? 'Not provided');
    final meta = [
      'ID ${item.propertyId}',
      _displayPropertyType(item.propertyType),
      if (location.isNotEmpty) location,
      submittedBy,
    ].join(' · ');
    final photo = item.primaryPhotoUrl;
    return tr(key: ValueKey(item.propertyId), [
      td([
        div(classes: 'alx-property', [
          span(classes: 'alx-property__thumb', [
            if (photo != null && photo.trim().isNotEmpty)
              img(src: photo.trim(), alt: '', attributes: {'loading': 'lazy'})
            else
              const Icon('storefront', size: 'sm'),
          ]),
          div(classes: 'alx-property__copy', [
            AppLink(
              to: href,
              classes: 'alx-property__name',
              children: [
                span(
                  attributes: {'title': item.displayName},
                  [Component.text(item.displayName)],
                ),
              ],
            ),
            span(
              classes: 'alx-property__meta',
              attributes: {'title': meta},
              [Component.text(meta)],
            ),
          ]),
        ]),
      ]),
      td(classes: 'num', [
        div(classes: 'alx-rent', [
          strong([
            Component.text(
              item.monthlyRent == null
                  ? 'Rent not provided'
                  : 'RM ${_quantity(item.monthlyRent!)}',
            ),
          ]),
          span([
            Component.text(
              item.builtUpAreaSqft == null
                  ? 'Area not provided'
                  : '${_quantity(item.builtUpAreaSqft!)} sq ft',
            ),
          ]),
        ]),
      ]),
      td([_verificationPill(item)]),
      td([
        Pill(
          item.isPublished ? 'Published' : 'Not published',
          tone: item.isPublished ? 'success' : 'neutral',
        ),
      ]),
      td(classes: 'acts', [
        ActionLink(
          canReview ? 'Review' : 'View details',
          href: href,
          variant: canReview ? 'secondary' : 'ghost',
        ),
      ]),
    ]);
  }

  String _quantity(double value) =>
      value.toStringAsFixed(value == value.roundToDouble() ? 0 : 2);

  Component _verificationPill(VerificationQueueRow item) {
    final (label, tone) = switch (item.listingStatus) {
      PropertyVerificationStatus.verified => ('Approved', 'success'),
      PropertyVerificationStatus.pending => ('Awaiting review', 'warning'),
      PropertyVerificationStatus.underReview => ('Under review', 'action'),
      PropertyVerificationStatus.rejected => ('Rejected', 'danger'),
      PropertyVerificationStatus.informationRequested => (
        'Information requested',
        'warning',
      ),
      PropertyVerificationStatus.notSubmitted => switch (item.agentStage) {
        'requested' || 'accepted' => ('Awaiting verification', 'warning'),
        _ when item.lifecycle == 'draft' => ('Draft', 'neutral'),
        _ => ('Not submitted', 'neutral'),
      },
    };
    return Pill(label, tone: tone);
  }

  Component _pager(_ReviewData data) {
    final page = data.page;
    if (page == null) return Component.fragment([]);
    final from = page.total == 0 ? 0 : page.offset + 1;
    final to = (page.offset + page.limit).clamp(0, page.total);
    final current = page.limit == 0 ? 1 : page.offset ~/ page.limit + 1;
    final pages = page.limit == 0
        ? 1
        : (page.total + page.limit - 1) ~/ page.limit;
    final hasPrev = data.filters.offset > 0;
    final hasNext = data.filters.offset + page.limit < page.total;

    return div(classes: 'alx-pager', [
      span(classes: 'alx-pager__status', [
        Component.text(
          'Showing $from–$to of ${page.total} · Page $current of $pages',
        ),
      ]),
      if (page.total > page.limit)
        div(classes: 'alx-pager__actions', [
          ActionButton(
            'Previous',
            onClick: hasPrev ? () => _turnPage(-page.limit) : null,
            variant: 'secondary',
            icon: 'chevron_left',
          ),
          ActionButton(
            'Next',
            onClick: hasNext ? () => _turnPage(page.limit) : null,
            variant: 'secondary',
            icon: 'chevron_right',
          ),
        ]),
    ]);
  }
}

String _displayPropertyType(String? value) {
  final normalized = value?.replaceAll(RegExp(r'\s+'), '').toLowerCase();
  if (normalized == 'shoplot') return 'Shop lot';
  if (normalized == 'retailspace') return 'Retail space';
  return value?.trim().isNotEmpty == true ? value!.trim() : 'Type not provided';
}
