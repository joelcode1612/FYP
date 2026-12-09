/// Read-only Adaptive Routing recovery disclosure for Stage 4.
///
/// Extracted from `stage4_adaptive_routing_panel.dart` so a render test can
/// drive the exact composition the UI uses. It renders only what
/// [AdaptiveRecoveryView] classified from authoritative backend fields; it never
/// offers an action, because no recovery dispatch is implemented behind one.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/adaptive_recovery_status.dart';

class AdaptiveRecoveryDisclosure extends StatelessComponent {
  const AdaptiveRecoveryDisclosure({required this.view, super.key});

  final AdaptiveRecoveryView view;

  @override
  Component build(BuildContext context) {
    final gloss = view.path == null ? null : adaptiveRecoveryPathGloss(view.path!);
    return div(classes: 's4d-ar__stage', [
      h4([Component.text('Adaptive Routing recovery')]),
      div(classes: 'message', [
        p([
          span(
            classes: view.isAttention ? 'is-warn' : 'is-muted',
            [
              Component.text(
                switch (view.state) {
                  AdaptiveRecoveryState.required => 'Recovery required',
                  AdaptiveRecoveryState.outdated => 'Result not current',
                  AdaptiveRecoveryState.unavailable => 'Status unavailable',
                  _ => 'Recovery',
                },
              ),
            ],
          ),
        ]),
        p([Component.text(view.description)]),
        if (view.path != null)
          p([
            strong([Component.text('Recommended path: ')]),
            code([Component.text(view.path!)]),
            if (gloss != null) Component.text(' — $gloss'),
          ]),
        if (view.path != null && gloss == null)
          p(classes: 'muted', [
            Component.text(
              'This screen does not describe that path; the code is shown '
              'verbatim so it can be quoted.',
            ),
          ]),
        if (view.categories.isNotEmpty)
          p([
            strong([Component.text('Reported categories: ')]),
            Component.text(view.categories.join(', ')),
          ]),
        if (view.affectedResults > 0)
          p([Component.text('Affected stored results: ${view.affectedResults}')]),
        p(classes: 'muted', [
          Component.text(
            'No recovery is dispatched from this screen. Re-evaluation is an '
            'owner-initiated Adaptive Routing execution, and this disclosure '
            'never reports it as completed.',
          ),
        ]),
      ]),
    ]);
  }
}
