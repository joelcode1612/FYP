import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';

/// Regression suite for the Stage 2/3 "tick never arrives" defect.
///
/// The stepper paints `✓` from the persisted assessment record only
/// (`stage.isComplete`, i.e. `status == 'complete'`). It re-reads that record
/// when the change bus reports a write whose scope includes
/// [ChangeScope.record]. Two gaps left the tick stale until a manual reload:
///
///  1. a change published while this State was detached was adopted as
///     "already seen" on reattachment, so nothing ever re-read it;
///  2. a finished QG run announced nothing that included the record, so a run
///     that moved a stage could not repaint the stepper.
///
/// These tests pin both, and pin the narrow scopes that must *not* widen.

class _Probe extends StatefulComponent {
  const _Probe({this.onState});

  final void Function(_ProbeState)? onState;

  @override
  State<_Probe> createState() => _ProbeState();
}

class _ProbeState extends State<_Probe> with AssessmentChangeSync<_Probe> {
  int refreshes = 0;
  String lastReason = '';

  @override
  void initState() {
    super.initState();
    component.onState?.call(this);
  }

  @override
  Future<void> onAssessmentChanged() async {
    refreshes += 1;
  }

  @override
  Future<void> onAssessmentChangedFor(String reason) async {
    refreshes += 1;
    lastReason = reason;
  }

  @override
  Component build(BuildContext context) => div([]);
}

void main() {
  group('assessment change sync', () {
    testComponents('a change published while detached is re-read on '
        'reattachment', (tester) async {
      const id = 'cp07-detach-recovery';
      late _ProbeState state;
      tester.pumpComponent(_Probe(onState: (s) => state = s));

      // First attachment: the caller has just read the server, so the current
      // revision is adopted and no read is issued.
      state.attachChangeSyncTo(id);
      await tester.pump();
      expect(state.refreshes, 0);

      // The panel detaches, and a confirmation lands elsewhere.
      state.detachChangeSync();
      AssessmentChangeBus.instance.notify(
        id,
        reason: 'm2-declaration-confirmed',
      );
      await tester.pump();
      expect(
        state.refreshes,
        0,
        reason: 'a detached listener must not be called',
      );

      // Reattachment must recover the missed revision, exactly once.
      state.attachChangeSyncTo(id);
      await tester.pump();
      expect(state.refreshes, 1);
      expect(state.lastReason, 'm2-declaration-confirmed');
    });

    testComponents('reattachment without an intervening change reads nothing',
        (tester) async {
      const id = 'cp07-quiet-reattach';
      late _ProbeState state;
      tester.pumpComponent(_Probe(onState: (s) => state = s));

      state.attachChangeSyncTo(id);
      await tester.pump();
      state.detachChangeSync();
      state.attachChangeSyncTo(id);
      await tester.pump();

      expect(state.refreshes, 0);
    });

    testComponents('a first attachment adopts instead of reading', (tester) async {
      const id = 'cp07-first-attach';
      AssessmentChangeBus.instance.notify(id, reason: 'm2-declaration-confirmed');
      late _ProbeState state;
      tester.pumpComponent(_Probe(onState: (s) => state = s));

      state.attachChangeSyncTo(id);
      await tester.pump();

      expect(
        state.refreshes,
        0,
        reason: 'the caller has just read; adopting must not cost a second read',
      );
    });

    testComponents('a missed burst collapses into one recovery read',
        (tester) async {
      const id = 'cp07-burst';
      late _ProbeState state;
      tester.pumpComponent(_Probe(onState: (s) => state = s));

      state.attachChangeSyncTo(id);
      await tester.pump();
      state.detachChangeSync();
      for (var i = 0; i < 5; i++) {
        AssessmentChangeBus.instance.notify(id, reason: 'm2-declaration-confirmed');
      }
      state.attachChangeSyncTo(id);
      await tester.pump();

      expect(state.refreshes, 1);
    });
  });

  group('scope of a finished generation', () {
    test('a finished run includes the record, because a run can move a stage',
        () {
      final scopes = scopesFor('qg-generation-finished');

      expect(scopes, contains(ChangeScope.record));
      expect(scopes, contains(ChangeScope.questions));
      expect(scopes, contains(ChangeScope.readiness));
    });

    test('a per-question tick stays narrow and never re-reads the record', () {
      final scopes = scopesFor('stage4-question-selected');

      expect(scopes, isNot(contains(ChangeScope.record)));
    });

    test('an ordinary qg read stays narrow too', () {
      final scopes = scopesFor('qg-candidate-revised');

      expect(scopes, isNot(contains(ChangeScope.record)));
    });

    test('an unrecognised reason still refreshes everything', () {
      expect(scopesFor(''), ChangeScope.all);
      expect(scopesFor('something-new'), ChangeScope.all);
    });
  });
}
