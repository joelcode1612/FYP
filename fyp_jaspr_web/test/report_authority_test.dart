import 'package:sitewise_jaspr_web/features/assessment/data/report_composition.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_next_actions.dart';
import 'package:test/test.dart';

/// A composition carrying only the admission facts these tests read.
ReportComposition _composition({
  required bool releaseAuthorized,
  bool countsDisclosed = false,
  int admittedSlots = 0,
  String? reasonCode,
  String scope = 'NONE',
}) {
  return ReportComposition(
    contractVersion: 'report-composition/1',
    sections: const [],
    instrument: const {},
    admission: {
      'report_release_authorized': releaseAuthorized,
      'counts_disclosed': countsDisclosed,
      'admitted_measurement_slots': admittedSlots,
      'disclosure_scope': scope,
      if (reasonCode != null) 'reason_code': reasonCode,
    },
    countsDisclosed: countsDisclosed,
    counts: const {},
    revisions: const {},
  );
}

void main() {
  group('ReportAuthority', () {
    test('a composed report with no admitted measurement is a draft', () {
      final authority = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: false,
        composition: _composition(
          releaseAuthorized: false,
          reasonCode: 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
        ),
      );
      expect(authority.state, ReportAuthorityState.draftWithheld);
      expect(authority.isReleased, isFalse);
      expect(authority.isDraft, isTrue);
      // The backend's own reason travels with the status.
      expect(authority.reasonCode, 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE');
      expect(authority.label, contains('Draft'));
    });

    test('an admitted measurement makes it a partial disclosure, not a release',
        () {
      final authority = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: false,
        composition: _composition(
          releaseAuthorized: false,
          countsDisclosed: true,
          admittedSlots: 2,
          scope: 'PER_MEASUREMENT_ADMISSION',
          reasonCode: 'REPORT_RELEASE_NOT_AUTHORIZED',
        ),
      );
      expect(authority.state, ReportAuthorityState.draftPartialDisclosure);
      expect(authority.isReleased, isFalse);
      expect(authority.admittedSlots, 2);
      expect(authority.summary, contains('2 measurements'));
    });

    test('release requires both authorities, and both agreeing yields released',
        () {
      final authority = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: true,
        composition: _composition(releaseAuthorized: true),
      );
      expect(authority.state, ReportAuthorityState.released);
      expect(authority.isReleased, isTrue);
      expect(authority.tone, 'success');
    });

    test('one authority claiming release is a contradiction, not a release', () {
      final payloadOnly = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: true,
        composition: _composition(releaseAuthorized: false),
      );
      expect(payloadOnly.state, ReportAuthorityState.contradictory);
      expect(payloadOnly.isReleased, isFalse, reason: 'fails closed');

      final compositionOnly = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: false,
        composition: _composition(releaseAuthorized: true),
      );
      expect(compositionOnly.state, ReportAuthorityState.contradictory);
      expect(compositionOnly.isReleased, isFalse, reason: 'fails closed');
    });

    test('an unreadable composition is unverified and never released', () {
      final authority = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: true,
        composition: null,
      );
      expect(authority.state, ReportAuthorityState.unverified);
      expect(authority.isReleased, isFalse,
          reason: 'a release claim without an admission block is not a release');
    });

    test('an inaccessible report is unavailable regardless of other facts', () {
      final authority = ReportAuthority.derive(
        pageAccessible: false,
        payloadReleaseAuthorized: true,
        composition: _composition(releaseAuthorized: true),
      );
      expect(authority.state, ReportAuthorityState.unavailable);
      expect(authority.isReleased, isFalse);
    });

    test('a persisted snapshot does not change the authority', () {
      // snapshot_persisted is a different fact and is deliberately not an input
      // to this derivation; two records identical in admission facts must
      // produce identical authority whatever their snapshot state.
      final a = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: false,
        composition: _composition(releaseAuthorized: false),
      );
      final b = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: false,
        composition: _composition(releaseAuthorized: false),
      );
      expect(a.state, b.state);
      expect(a.technical.containsKey('snapshot_persisted'), isFalse);
    });

    test('the governing facts are exposed for the technical disclosure', () {
      final authority = ReportAuthority.derive(
        pageAccessible: true,
        payloadReleaseAuthorized: false,
        composition: _composition(
          releaseAuthorized: false,
          scope: 'NONE',
          reasonCode: 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
        ),
      );
      expect(authority.technical['disclosure_scope'], 'NONE');
      expect(authority.technical['report_composition.report_release_authorized'],
          'false');
      expect(authority.technical['report_access.release_authorized'], 'false');
    });
  });

  group('ReportNextActions', () {
    NextActionFacts facts({
      bool businessConfirmed = true,
      bool businessHeld = false,
      bool businessMissing = false,
      bool propertyAvailable = true,
      String? measurementStatus,
      bool locationEvidenceAvailable = true,
      bool explanationPresent = true,
      bool reportReleased = false,
    }) => NextActionFacts(
      businessConfirmed: businessConfirmed,
      businessHeld: businessHeld,
      businessMissing: businessMissing,
      propertyAvailable: propertyAvailable,
      measurementStatus: measurementStatus,
      locationEvidenceAvailable: locationEvidenceAvailable,
      explanationPresent: explanationPresent,
      reportReleased: reportReleased,
    );

    test('the fully-satisfied record asks only for the admission decision', () {
      final actions = ReportNextActions.derive(facts(
        measurementStatus: 'HELD',
        reportReleased: true,
      ));
      // HELD still asks for the withholding to be explained, but nothing about
      // business context, property or evidence is raised.
      expect(actions.map((a) => a.title),
          isNot(contains('Confirm your business information')));
      expect(actions.map((a) => a.title),
          isNot(contains('Record an admission decision before citing this report')));
    });

    test('no business review is a required first step, before anything else',
        () {
      final actions = ReportNextActions.derive(facts(
        businessConfirmed: false,
        businessMissing: true,
        measurementStatus: 'NOT_RESOLVED',
        locationEvidenceAvailable: false,
      ));
      expect(actions.first.title, 'Confirm your business information');
      expect(actions.first.isRequired, isTrue);
    });

    test('a held business description is a different fix from a missing one', () {
      final actions = ReportNextActions.derive(facts(
        businessConfirmed: false,
        businessHeld: true,
      ));
      final titles = actions.map((a) => a.title).toList();
      expect(titles, contains('Resolve the held business description'));
      expect(titles, isNot(contains('Confirm your business information')));
    });

    test('NO_CAMPAIGN recommends a campaign and never asserts a finding', () {
      final actions = ReportNextActions.derive(facts(
        measurementStatus: 'NO_CAMPAIGN',
      ));
      final campaign = actions.firstWhere(
          (a) => a.title.contains('customer research campaign'));
      expect(campaign.kind, NextActionKind.recommended);
      expect(campaign.basis, contains('NO_CAMPAIGN'));
      // It must not present the absence as a business conclusion.
      expect(campaign.detail.toLowerCase(), isNot(contains('unsuitable')));
    });

    test('missing location evidence is worded as an input gap, not a verdict',
        () {
      final actions = ReportNextActions.derive(facts(
        measurementStatus: 'HELD',
        locationEvidenceAvailable: false,
      ));
      final evidence = actions.firstWhere(
          (a) => a.title.contains('location evidence'));
      expect(evidence.detail, contains('cannot judge'));
      expect(evidence.detail, contains('not reporting that the location is '
          'unsuitable'));
    });

    test('a draft always ends with the admission action, and it is required',
        () {
      final actions = ReportNextActions.derive(facts(
        measurementStatus: 'HELD',
        reportReleased: false,
      ));
      expect(actions.last.title,
          'Record an admission decision before citing this report');
      expect(actions.last.isRequired, isTrue);
    });

    test('a released report carries no admission action', () {
      final actions = ReportNextActions.derive(facts(reportReleased: true));
      expect(
        actions.map((a) => a.title),
        isNot(contains('Record an admission decision before citing this report')),
      );
    });

    test('the list is capped and keeps the highest-priority items', () {
      final actions = ReportNextActions.derive(facts(
        businessConfirmed: false,
        businessMissing: true,
        propertyAvailable: false,
        measurementStatus: 'NO_M2_LINK',
        locationEvidenceAvailable: false,
      ));
      expect(actions.length, lessThanOrEqualTo(5));
      expect(actions.first.title, 'Confirm your business information');
    });

    test('every action names the report state that produced it', () {
      final actions = ReportNextActions.derive(facts(
        businessConfirmed: false,
        businessMissing: true,
        propertyAvailable: false,
        measurementStatus: 'NO_CAMPAIGN',
        locationEvidenceAvailable: false,
      ));
      expect(actions, isNotEmpty);
      for (final action in actions) {
        expect(action.basis.trim(), isNotEmpty,
            reason: '${action.title} must be traceable');
        expect(action.detail.trim(), isNotEmpty);
      }
    });

    test('no action is produced when every state is satisfied and released',
        () {
      final actions = ReportNextActions.derive(facts(
        measurementStatus: null,
        reportReleased: true,
      ));
      expect(actions, isEmpty);
    });
  });
}
