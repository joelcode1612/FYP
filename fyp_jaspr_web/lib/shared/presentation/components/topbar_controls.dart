import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';
import 'package:sitewise_jaspr_web/features/authentication/application/workspaces.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// Header controls ported from the Flutter web tree's
/// `web_topbar.dart`: listing search, the notification bell and the avatar
/// menu (profile + demo role switch).
///
/// Behavioural notes:
/// * Dialogs/panels start closed, so the static server render contains only
///   the buttons; data futures run in the browser once opened.
/// * Navigation uses plain links (`?id=` query params), so every result works
///   without JavaScript.
/// * Role switching is navigation to the other role's home route. The role
///   displayed comes from the URL (see `roleForPath`), not from mutable
///   client state, so the sidebar and the page always agree after a switch.

String detailRouteFor(AppRole role) => switch (role) {
  AppRole.admin => '/admin/listing-detail',
  AppRole.owner => '/owner/property-detail',
  AppRole.entrepreneur => '/entrepreneur/property-detail',
  AppRole.agent => '/agent/property-detail',
};

String profileRouteFor(AppRole role) => switch (role) {
  AppRole.admin => '/admin/profile',
  AppRole.owner => '/owner/profile',
  AppRole.entrepreneur => '/entrepreneur/profile',
  AppRole.agent => '/agent/profile',
};

({String name, String email}) profileFor(AppRole role) => switch (role) {
  AppRole.admin => (name: 'Aina Razak', email: 'aina@sitewise.my'),
  AppRole.owner => (name: 'Daniel Wong', email: 'daniel@wongproperties.my'),
  AppRole.entrepreneur => (name: 'Sarah Lim', email: 'sarah@nasihouse.my'),
  // No agent account has been issued, so there is no address to show. Inventing
  // one would make the demo identity look like a real login.
  AppRole.agent => (name: 'Agent Aina', email: 'No account issued'),
};

/// The three header controls, rendered in the topbar's right-hand slot.
class TopbarControls extends StatelessComponent {
  final AppRole role;

  const TopbarControls({super.key, required this.role});

  @override
  Component build(BuildContext context) {
    return div(classes: 'topbar__controls', [
      SearchControl(role: role),
      NotificationControl(role: role),
      AvatarMenu(role: role),
    ]);
  }
}

// --- Search -------------------------------------------------------------------

class SearchControl extends StatefulComponent {
  final AppRole role;
  const SearchControl({super.key, required this.role});

  @override
  State<SearchControl> createState() => SearchControlState();
}

class SearchControlState extends State<SearchControl> {
  bool _open = false;
  String _query = '';

  // SiteWise navbar search: stable future, timeout, error handling, retry.
  // Keep one request while the user types. The auth bridge itself has a
  // 15-second network timeout; this also bounds higher-level delays.
  Future<List<CommercialProperty>>? _listingsFuture;

  Future<List<CommercialProperty>> _loadListings() =>
      AppLocator.properties.listings().timeout(const Duration(seconds: 22));

  void _openSearch() => setState(() {
    _listingsFuture ??= _loadListings();
    _open = true;
  });

  void _retrySearch() => setState(() {
    _listingsFuture = _loadListings();
  });

  @override
  Component build(BuildContext context) {
    return div([
      button(
        classes: 'icon-btn',
        attributes: const {
          'type': 'button',
          'aria-label': 'Search listings',
          // W-01: tell assistive tech this opens a dialog, and whether it is open.
          'aria-haspopup': 'dialog',
        },
        events: events(onClick: _openSearch),
        [Icon('search')],
      ),
      if (_open)
        div(
          classes: 'overlay',
          events: events(onClick: () => setState(() => _open = false)),
          [
            // Stop clicks inside the dialog from closing the overlay.
            // W-01: role/aria-modal make it an actual modal dialog; the Escape
            // handler on the container is what lets a keyboard user leave it.
            div(
              classes: 'dialog dialog--wide',
              attributes: const {
                'role': 'dialog',
                'aria-modal': 'true',
                'aria-label': 'Search listings',
              },
              events: {
                ...events(onClick: () {}),
                'keydown': (event) {
                  final key = (event as dynamic).key;
                  if (key == 'Escape' || key == 'Esc') {
                    setState(() => _open = false);
                  }
                },
              },
              [
                div(classes: 'dialog__head', [
                  input(
                    type: InputType.text,
                    classes: 'input',
                    attributes: {
                      'placeholder': 'Search locations, areas, listings…',
                      // Move focus into the panel on open — the W-01 defect was
                      // that focus stayed on the trigger and Tab walked behind
                      // the overlay.
                      'autofocus': '',
                    },
                    events: events<String>(
                      onInput: (value) => setState(() => _query = value),
                    ),
                  ),
                  button(
                    classes: 'icon-btn',
                    attributes: {'type': 'button', 'aria-label': 'Close'},
                    events: events(
                      onClick: () => setState(() => _open = false),
                    ),
                    [Icon('close', size: 'sm')],
                  ),
                ]),
                _SearchResults(
                  query: _query,
                  role: component.role,
                  future: _listingsFuture!,
                  onRetry: _retrySearch,
                ),
              ],
            ),
          ],
        ),
    ]);
  }
}

class _SearchResults extends StatelessComponent {
  final String query;
  final AppRole role;
  final Future<List<CommercialProperty>> future;
  final void Function() onRetry;
  const _SearchResults({
    required this.query,
    required this.role,
    required this.future,
    required this.onRetry,
  });

  @override
  Component build(BuildContext context) {
    return FutureBuilder<List<CommercialProperty>>(
      future: future,
      builder: (context, snapshot) {
        // A failed Future never has data: without this branch the modal
        // incorrectly shows 'Loading listings…' forever.
        if (snapshot.hasError) {
          return div(classes: 'dialog__empty', attributes: const {
            'role': 'alert',
          }, [
            p([Component.text('Unable to load listings.')]),
            p(classes: 'small muted', [
              Component.text('${snapshot.error}'),
            ]),
            button(
              classes: 'btn btn--secondary',
              attributes: const {'type': 'button'},
              events: events(onClick: onRetry),
              [Component.text('Retry search')],
            ),
          ]);
        }
        if (!snapshot.hasData) {
          return div(classes: 'dialog__loading', [
            Component.text('Loading listings…'),
          ]);
        }
        final q = query.trim().toLowerCase();
        final items = snapshot.data!
            .where(
              (property) =>
                  q.isEmpty ||
                  '${property.title} ${property.city} ${property.address}'
                      .toLowerCase()
                      .contains(q),
            )
            // Do not mount hundreds of DOM nodes in a small modal.
            .take(20)
            .toList();
        if (items.isEmpty) {
          return div(classes: 'dialog__empty', [Component.text('No matches.')]);
        }
        final detail = detailRouteFor(role);
        return ul(classes: 'result-list', [
          for (final property in items)
            li([
              AppLink(
                to: '$detail?id=${property.id}',
                classes: 'result-list__item',
                children: [
                  div(classes: 'grow', [
                    div(classes: 'result-list__title', [
                      Component.text(property.title),
                    ]),
                    div(classes: 'small muted', [
                      Component.text(
                        '${property.city} · ${property.rentalDisplay}',
                      ),
                    ]),
                  ]),
                  if (property.hasSuitabilityScore)
                    div(classes: 'metric text-action', [
                      Component.text(property.suitabilityScore.toStringAsFixed(0)),
                    ]),
                ],
              ),
            ]),
        ]);
      },
    );
  }
}

// --- Notifications ------------------------------------------------------------

class NotificationControl extends StatefulComponent {
  final AppRole role;
  const NotificationControl({super.key, required this.role});

  @override
  State<NotificationControl> createState() => NotificationControlState();
}

class NotificationControlState extends State<NotificationControl> {
  bool _open = false;

  String get _panelTitle => switch (component.role) {
    AppRole.admin || AppRole.owner || AppRole.agent => 'Notifications',
    AppRole.entrepreneur => 'Top picks for you',
  };

  Future<List<({String title, String subtitle, String id, String route, String timestamp, bool isRead, String? notificationId})>> _items() async {
    switch (component.role) {
      case AppRole.admin || AppRole.owner || AppRole.agent:
        final items = await AppLocator.notifications.notifications(limit: 50);
        return [
          for (final item in items)
            (
              title: item.title,
              subtitle: '${item.message}${item.propertyName == null ? '' : ' · ${item.propertyName}'}',
              id: '${item.propertyId ?? ''}',
              route: component.role == AppRole.admin
                  ? '/admin/listing-detail'
                  : component.role == AppRole.agent
                      ? '/agent/property-detail'
                      : '/owner/property-detail',
              timestamp: item.createdAt.toLocal().toString(),
              isRead: item.isRead,
              notificationId: item.id,
            ),
        ];
      case AppRole.entrepreneur:
        final recs = await AppLocator.recommendations.ranked(
          AppLocator.preferences,
        );
        return [
          for (final r in recs.take(5))
            (
              title: r.property.title,
              subtitle: r.reason,
              id: r.property.id,
              route: '/entrepreneur/property-detail',
              timestamp: '',
              isRead: true,
              notificationId: null,
            ),
        ];
    }
  }

  Future<int> _unreadCount() => component.role == AppRole.entrepreneur
      ? Future.value(0)
      : AppLocator.notifications.unreadCount();

  void _markRead(String id) async {
    try {
      await AppLocator.notifications.markRead(id);
    } catch (_) {
      // Navigation still works if the acknowledgement is temporarily offline.
    }
  }

  @override
  Component build(BuildContext context) {
    return div([
      FutureBuilder<int>(future: _unreadCount(), builder: (context, snapshot) => button(
        classes: 'icon-btn',
        attributes: {
          'type': 'button',
          'aria-label': snapshot.hasData && snapshot.data! > 0
              ? '$_panelTitle · ${snapshot.data} unread'
              : _panelTitle,
          'aria-haspopup': 'dialog',
        },
        events: events(onClick: () => setState(() => _open = true)),
        [Icon('notifications'), if ((snapshot.data ?? 0) > 0) span(classes: 'badge', [Component.text('${snapshot.data}')])],
      )),
      if (_open)
        div(
          classes: 'overlay',
          events: events(onClick: () => setState(() => _open = false)),
          [
            div(
              classes: 'dialog',
              attributes: {
                'role': 'dialog',
                'aria-modal': 'true',
                'aria-label': _panelTitle,
              },
              events: {
                ...events(onClick: () {}),
                'keydown': (event) {
                  final key = (event as dynamic).key;
                  if (key == 'Escape' || key == 'Esc') {
                    setState(() => _open = false);
                  }
                },
              },
              [
                div(classes: 'dialog__title', [Component.text(_panelTitle)]),
                _NotificationList(future: _items(), role: component.role, onNotificationTap: _markRead),
              ],
            ),
          ],
        ),
    ]);
  }
}

class _NotificationList extends StatelessComponent {
  final Future<List<({String title, String subtitle, String id, String route, String timestamp, bool isRead, String? notificationId})>> future;
  final AppRole role;
  final void Function(String)? onNotificationTap;
  const _NotificationList({required this.future, required this.role, this.onNotificationTap});

  @override
  Component build(BuildContext context) {
    return FutureBuilder<
      List<({String title, String subtitle, String id, String route, String timestamp, bool isRead, String? notificationId})>
    >(
      future: future,
      builder: (context, snapshot) {
        if (!snapshot.hasData) {
          if (snapshot.hasError) {
            return div(classes: 'dialog__empty', [
              Component.text('Notifications are temporarily unavailable.'),
            ]);
          }
          return div(classes: 'dialog__loading', [Component.text('Loading…')]);
        }
        if (snapshot.data!.isEmpty) {
          return div(classes: 'dialog__empty', [
            Component.text('Nothing needs attention.'),
          ]);
        }
        return ul(classes: 'result-list', [
          for (final item in snapshot.data!)
            li([
              div(
                events: item.notificationId == null
                    ? null
                    : events(onClick: () => onNotificationTap?.call(item.notificationId!)),
                [AppLink(
                to: '${item.route}?id=${item.id}',
                classes: 'result-list__item',
                children: [
                  div(classes: 'grow', [
                    div(classes: 'result-list__title', [
                      Component.text(item.title),
                    ]),
                    div(classes: 'small muted', [
                      Component.text(item.timestamp.isEmpty ? item.subtitle : '${item.isRead ? '' : 'Unread · '}${item.subtitle} · ${item.timestamp}'),
                    ]),
                  ]),
                  span(classes: 'ms', [Component.text('chevron_right')]),
                ],
              )],
              ),
            ]),
        ]);
      },
    );
  }
}

// --- Avatar menu --------------------------------------------------------------

class AvatarMenu extends StatefulComponent {
  final AppRole role;
  const AvatarMenu({super.key, required this.role});

  @override
  State<AvatarMenu> createState() => AvatarMenuState();
}

/// Presentation-only avatar initial, never an account identifier.
///
/// Every other avatar in the app already guards the blank case (admin users,
/// user detail, agent list, profile pages). This one did not, so an account with
/// no display name crashed the shared topbar. Guarding here as well as at the
/// profile lookup means a future placeholder cannot reintroduce the crash.
String _avatarInitial(String name) {
  final trimmed = name.trim();
  return trimmed.isEmpty ? '?' : trimmed.substring(0, 1);
}

class AvatarMenuState extends State<AvatarMenu> {
  bool _open = false;

  @override
  Component build(BuildContext context) {
    final account = WebAuth.profile;
    final fallback = profileFor(component.role);
    // `/auth/me` spells the name `full_name`; the SSR session cookie mirrors it
    // as `name`. Accept either and fall back to the role's placeholder rather
    // than casting a missing field to String.
    //
    // An account can exist with NO display name: a freshly provisioned identity
    // comes back from `/auth/me` with `full_name: ""`, and `??` only falls back
    // on null, so the empty string used to survive. It then reached
    // `substring(0, 1)` below, which throws RangeError and takes the whole
    // topbar down for every authenticated page. Treat blank as absent.
    final rawName = (account?['full_name'] ?? account?['name']) as String?;
    final resolvedName = (rawName == null || rawName.trim().isEmpty)
        ? fallback.name
        : rawName;
    final profile = account == null
        ? fallback
        : (
            name: resolvedName,
            email: (account['email'] ?? fallback.email) as String,
          );
    return div(classes: 'avatar-menu', [
      button(
        classes: 'avatar-menu__trigger',
        attributes: {
          'type': 'button',
          'aria-label': profile.name,
          'aria-haspopup': 'true',
        },
        events: events(onClick: () => setState(() => _open = !_open)),
        [
          div(classes: 'avatar', [
            Component.text(_avatarInitial(profile.name)),
          ]),
          span(classes: 'ms ms--sm muted', [
            Component.text('keyboard_arrow_down'),
          ]),
        ],
      ),
      if (_open)
        div(
          classes: 'overlay overlay--menu',
          events: events(onClick: () => setState(() => _open = false)),
          [
            div(
              classes: 'menu',
              attributes: const {
                'role': 'dialog',
                'aria-modal': 'true',
                'aria-label': 'Account menu',
              },
              events: {
                ...events(onClick: () {}),
                'keydown': (event) {
                  final key = (event as dynamic).key;
                  if (key == 'Escape' || key == 'Esc') {
                    setState(() => _open = false);
                  }
                },
              },
              [
                div(classes: 'menu__head', [
                  div(classes: 'menu__name', [Component.text(profile.name)]),
                  div(classes: 'small muted', [
                    Component.text(
                      '${profile.email} · ${component.role.label}',
                    ),
                  ]),
                ]),
                div(classes: 'menu__divider', []),
                AppLink(
                  to: profileRouteFor(component.role),
                  classes: 'menu__item',
                  children: [Component.text('View profile')],
                ),
                div(classes: 'menu__divider', []),
                // Every workspace this session may open: the server-assigned
                // role, plus anything the in-session access request granted. A
                // grant is labelled rather than hidden, because it is not
                // persisted and does not widen what the API will answer.
                for (final role in Workspaces.openable)
                  AppLink(
                    to: role.homeRoute,
                    classes:
                        'menu__item${role == component.role ? ' menu__item--current' : ''}',
                    children: [
                      Component.text(
                        '${role.label}'
                        '${Workspaces.isDemoGrant(role) ? ' · demo' : ''}'
                        '${role == component.role ? ' ✓' : ''}',
                      ),
                    ],
                  ),
                button(
                  classes: 'menu__item',
                  events: events(
                    onClick: () async {
                      // A comparison shortlist belongs to the signed-in
                      // account; never leave it for the next identity.
                      context
                          .read(appNotifierProvider.notifier)
                          .clearCompared();
                      await WebAuth.signout();
                    },
                  ),
                  [Component.text('Sign out')],
                ),
              ],
            ),
          ],
        ),
    ]);
  }
}
