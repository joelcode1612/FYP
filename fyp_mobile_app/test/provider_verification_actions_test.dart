// Focused regression coverage for the Agent verification card actions.
//
// The prior card rendered one generic action from ProviderAgentTask and used
// its default route. These tests pump the real card through the queue with a
// deterministic dashboard snapshot: no network, no auth and no database.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:fyp/features/dashboard/application/provider_dashboard_controller.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/presentation/pages/provider_tasks_mobile_page.dart';

ProviderListing _listing({
  required String assignmentStatus,
  String status = 'draft',
  String? nextAction,
  String? nextActionOwner,
  String? ownerUserId = '11111111-1111-1111-1111-111111111111',
  String? correctionAction,
  String? correctionNote,
}) {
  return ProviderListing(
    id: 11991,
    title: 'Jalan Ampang Corner Lot',
    address: 'Jalan Ampang, Kuala Lumpur',
    status: status,
    isPublished: false,
    rent: 6500,
    sizeSqft: 1200,
    propertyType: 'Retail',
    assignmentStatus: assignmentStatus,
    nextAction: nextAction,
    nextActionOwner: nextActionOwner,
    ownerUserId: ownerUserId,
    correctionAction: correctionAction,
    correctionNote: correctionNote,
  );
}

Future<void> _pumpQueue(
  WidgetTester tester,
  ProviderListing listing, {
  required List<RouteSettings> pushed,
}) async {
  final data = ProviderDashboardData(
    isAgent: true,
    firstName: 'Agent',
    listings: [listing],
    tasks: const [],
    agentTasks: buildAgentTasks([listing]),
  );
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        providerDashboardProvider.overrideWithValue(AsyncValue.data(data)),
      ],
      child: MaterialApp(
        home: const ProviderTasksMobilePage(),
        onGenerateRoute: (settings) {
          pushed.add(settings);
          return MaterialPageRoute<void>(
            settings: settings,
            builder: (_) => const SizedBox.shrink(),
          );
        },
      ),
    ),
  );
  await tester.pump();
}

void main() {
  testWidgets('a new assignment shows Reject and Accept, not View Status', (
    tester,
  ) async {
    final pushed = <RouteSettings>[];
    await _pumpQueue(
      tester,
      _listing(assignmentStatus: 'requested'),
      pushed: pushed,
    );

    expect(find.widgetWithText(OutlinedButton, 'Reject'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Accept'), findsOneWidget);
    expect(find.text('View Status'), findsNothing);
    expect(find.text('Review Request'), findsNothing);
    expect(pushed, isEmpty);
  });

  for (final testCase in <(String, ProviderListing)>[
    ('accepted', _listing(assignmentStatus: 'accepted')),
    (
      'awaiting owner evidence',
      _listing(
        assignmentStatus: 'accepted',
        nextAction: 'await_owner_proof',
        nextActionOwner: 'owner',
      ),
    ),
    (
      'awaiting geospatial processing',
      _listing(
        assignmentStatus: 'accepted',
        nextAction: 'wait_enrichment',
        nextActionOwner: 'system',
      ),
    ),
    ('administrator review', _listing(assignmentStatus: 'submitted')),
    (
      'administrator corrections',
      _listing(
        assignmentStatus: 'accepted',
        status: 'rejected',
        correctionAction: 'listing_information_requested',
        correctionNote: 'Add the unit number.',
      ),
    ),
  ]) {
    testWidgets('${testCase.$1} uses one Continue into verification', (
      tester,
    ) async {
      final pushed = <RouteSettings>[];
      await _pumpQueue(tester, testCase.$2, pushed: pushed);

      expect(find.widgetWithText(FilledButton, 'Continue'), findsOneWidget);
      expect(find.text('View Status'), findsNothing);
      expect(find.text('Arrange Access'), findsNothing);
      expect(find.text('View Progress'), findsNothing);

      await tester.tap(find.widgetWithText(FilledButton, 'Continue'));
      await tester.pumpAndSettle();

      expect(pushed, hasLength(1));
      expect(pushed.single.name, '/provider/inspection');
      expect(pushed.single.arguments, testCase.$2.id);
    });
  }
}
