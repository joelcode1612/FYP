import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:test/test.dart';

/// Behavioural tests for the per-assessment change bus.
///
/// The bus is what replaced the per-mount refresh callbacks, so its contract is
/// what keeps the workflow from either going stale (a change nobody hears) or
/// thrashing (one read per keystroke). Each test below pins one of those two
/// failure modes.
void main() {
  group('AssessmentChangeBus revisions', () {
    test('a notify is monotonic and returns the new revision', () {
      final bus = AssessmentChangeBus();
      expect(bus.revisionOf('A'), 0);
      expect(bus.notify('A'), 1);
      expect(bus.notify('A', reason: 'x'), 2);
      expect(bus.revisionOf('A'), 2);
      expect(bus.reasonOf('A'), 'x');
    });

    test('an empty assessment id is never an assessment', () {
      final bus = AssessmentChangeBus();
      expect(bus.notify(''), 0);
      expect(bus.revisionOf(''), 0);
      expect(bus.attach('', () {}), 0);
      expect(bus.listenerCount(''), 0);
    });

    test('two assessments never observe each other', () {
      final bus = AssessmentChangeBus();
      var a = 0;
      var b = 0;
      bus.attach('A', () => a++);
      bus.attach('B', () => b++);
      bus.notify('A');
      return pump().then((_) {
        expect(a, 1);
        expect(b, 0);
      });
    });
  });

  group('AssessmentChangeBus delivery', () {
    test('a burst in one turn is delivered once, not once per write', () async {
      final bus = AssessmentChangeBus();
      var calls = 0;
      bus.attach('A', () => calls++);
      bus.notify('A');
      bus.notify('A');
      bus.notify('A');
      // Deferred: a writer adopts its own revision before listeners run.
      expect(calls, 0);
      await pump();
      expect(calls, 1);
    });

    test('attach reports the current revision so an attach is not a change',
        () {
      final bus = AssessmentChangeBus();
      bus.notify('A');
      bus.notify('A');
      expect(bus.attach('A', () {}), 2);
    });

    test('attaching the same listener twice still delivers once', () async {
      final bus = AssessmentChangeBus();
      var calls = 0;
      void listener() => calls++;
      bus.attach('A', listener);
      bus.attach('A', listener);
      expect(bus.listenerCount('A'), 1);
      bus.notify('A');
      await pump();
      expect(calls, 1);
    });

    test('a detached listener is never called again', () async {
      final bus = AssessmentChangeBus();
      var calls = 0;
      void listener() => calls++;
      bus.attach('A', listener);
      bus.notify('A');
      await pump();
      expect(calls, 1);

      bus.detach('A', listener);
      expect(bus.listenerCount('A'), 0);
      bus.notify('A');
      await pump();
      expect(calls, 1);
    });

    test('a listener may detach another mid-flush without breaking delivery',
        () async {
      final bus = AssessmentChangeBus();
      final order = <String>[];
      void second() => order.add('second');
      void first() {
        order.add('first');
        bus.detach('A', second);
      }

      bus.attach('A', first);
      bus.attach('A', second);
      bus.notify('A');
      await pump();
      // `first` ran; `second` was detached before its turn.
      expect(order, ['first']);
    });
  });

  group('writer self-suppression', () {
    test('adopting the published revision suppresses the writer own read',
        () async {
      final bus = AssessmentChangeBus();
      var reads = 0;
      var seen = 0;
      seen = bus.attach('A', () {
        final revision = bus.revisionOf('A');
        if (revision == seen) return;
        seen = revision;
        reads++;
      });

      // The writer publishes and adopts in the same turn, as
      // AssessmentChangeSync.publishChange does.
      final revision = bus.notify('A', reason: 'write');
      seen = revision;

      await pump();
      expect(reads, 0, reason: 'the writer already re-read what it changed');
    });

    test('a later change from elsewhere is still delivered after an adoption',
        () async {
      final bus = AssessmentChangeBus();
      var reads = 0;
      var seen = 0;
      seen = bus.attach('A', () {
        final revision = bus.revisionOf('A');
        if (revision == seen) return;
        seen = revision;
        reads++;
      });

      seen = bus.notify('A');
      await pump();
      expect(reads, 0);

      bus.notify('A', reason: 'someone else');
      await pump();
      expect(reads, 1);
    });
  });
}

/// Lets every scheduled microtask run.
Future<void> pump() => Future<void>.delayed(Duration.zero);
