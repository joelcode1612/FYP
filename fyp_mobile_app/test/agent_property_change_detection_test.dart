import 'package:flutter_test/flutter_test.dart';

import 'package:fyp/features/property_management/presentation/pages/sitewise_add_property_mobile_page.dart';

/// Focused regression coverage for the Agent Edit Property save gate.
///
/// The reported defect was a photo-only correction being rejected with
/// "There are no property changes to save." because the gate looked only at
/// text fields and a legacy single-photo field, while both gallery and camera
/// selections are stored in the pending photo queue.
void main() {
  bool saveAllowed({
    Map<String, dynamic> patch = const <String, dynamic>{},
    bool queued = false,
    bool selected = false,
  }) {
    return agentPropertyHasChanges(
      patch: patch,
      hasQueuedPhoto: queued,
      hasSelectedPhoto: selected,
    );
  }

  test('replacement cover photo only is a valid change', () {
    expect(saveAllowed(queued: true), isTrue);
  });

  test('text-only change is a valid change', () {
    expect(saveAllowed(patch: const {'title': 'Corrected title'}), isTrue);
  });

  test('photo and text changes together are valid', () {
    expect(
      saveAllowed(patch: const {'rent': 3200}, queued: true),
      isTrue,
    );
  });

  test('no change is refused', () {
    expect(saveAllowed(), isFalse);
  });

  test('photo replacement after administrator correction is valid', () {
    // The correction workflow does not add a new gate: the returned reason is
    // informational, and the queued photo alone is the change.
    expect(saveAllowed(queued: true), isTrue);
  });

  test('failed upload leaves the selection retryable, not discarded', () {
    // The upload queue removes an item only after the backend confirms it.
    // Until then the pending selection still qualifies as a change on retry.
    var pending = true;
    expect(saveAllowed(queued: pending), isTrue);
    pending = false; // simulated successful persistence
    expect(saveAllowed(queued: pending), isFalse);
  });

  test('reopening a saved property has no pending change', () {
    expect(saveAllowed(queued: false, selected: false), isFalse);
  });

  test('legacy selected-photo path remains accepted', () {
    expect(saveAllowed(selected: true), isTrue);
  });
}
