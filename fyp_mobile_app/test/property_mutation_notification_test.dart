// Regression coverage for the single shared property-mutation signal.
//
// Unsaved form edits must never raise `listingsRevision`; only a confirmed
// backend mutation may do so. Listeners also need the affected property id so
// they can revalidate one record rather than every mounted card.
import 'package:flutter_test/flutter_test.dart';

import 'package:fyp/core/di/service_locator.dart';

void main() {
  test('a confirmed mutation raises the revision exactly once', () {
    final before = ServiceLocator.listingsRevision.value;
    final observed = <int>[];
    void listener() => observed.add(ServiceLocator.listingsRevision.value);

    ServiceLocator.listingsRevision.addListener(listener);
    addTearDown(() => ServiceLocator.listingsRevision.removeListener(listener));

    ServiceLocator.notifyPropertyMutation(42);

    expect(ServiceLocator.listingsRevision.value, before + 1);
    expect(observed, <int>[before + 1]);
  });

  test('the affected property id is published for targeted revalidation', () {
    ServiceLocator.notifyPropertyMutation(101);
    expect(ServiceLocator.lastMutatedPropertyId, 101);

    bool shouldReload(int screenId) {
      final mutated = ServiceLocator.lastMutatedPropertyId;
      return mutated == null || mutated == screenId;
    }

    expect(shouldReload(101), isTrue);
    expect(shouldReload(202), isFalse);
  });
}
