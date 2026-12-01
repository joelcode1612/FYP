import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart' show AppRole;

import 'package:sitewise_jaspr_web/features/property_verification/presentation/components/admin_review_split.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';

/// Administrative property directory and verification queue.
@client
class ListingsPage extends StatefulComponent {
  const ListingsPage({super.key});

  @override
  State<ListingsPage> createState() => _ListingsPageState();
}

class _ListingsPageState extends State<ListingsPage> {
  _ListingsTab _tab = _ListingsTab.allProperties;

  Component _tabButton({
    required _ListingsTab tab,
    required String label,
    required String icon,
  }) {
    final selected = _tab == tab;
    return button(
      classes: 'alx-tab${selected ? ' is-active' : ''}',
      attributes: {'type': 'button', 'aria-pressed': selected.toString()},
      events: events(onClick: () => setState(() => _tab = tab)),
      [
        Icon(icon, size: 'sm'),
        span([Component.text(label)]),
      ],
    );
  }

  @override
  Component build(BuildContext context) {
    return AppLayout(
      role: AppRole.admin,
      currentRoute: '/admin/listings',
      title: 'Property listings',
      showPageHead: false,
      child: div(classes: 'admin-listings-v2', [
        header(classes: 'alx-head', [
          div(classes: 'alx-head__main', [
            span(classes: 'alx-overline', [
              Component.text('Admin / Property management'),
            ]),
            h1(classes: 'alx-title', [Component.text('Property listings')]),
            p(classes: 'alx-sub', [
              Component.text(
                'Review the property directory and clear outstanding verification requests.',
              ),
            ]),
          ]),
          div(classes: 'alx-head__actions', [
            div(classes: 'alx-tabs', [
              _tabButton(
                tab: _ListingsTab.allProperties,
                label: 'All properties',
                icon: 'inventory_2',
              ),
              _tabButton(
                tab: _ListingsTab.verificationQueue,
                label: 'Verification queue',
                icon: 'domain_verification',
              ),
            ]),
          ]),
        ]),
        if (_tab == _ListingsTab.allProperties)
          const ReviewSplit(key: ValueKey('all-properties'), scope: 'all')
        else
          const ReviewSplit(
            key: ValueKey('verification-queue'),
            scope: 'queue',
          ),
      ]),
    );
  }
}

enum _ListingsTab { allProperties, verificationQueue }
