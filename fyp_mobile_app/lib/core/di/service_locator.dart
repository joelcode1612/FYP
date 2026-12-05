import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/utils/capture_log.dart';
import 'package:fyp/features/capture_360/data/capture_frame_store.dart';
import 'package:fyp/features/profile/data/api_user_preferences_repository.dart';
import 'package:fyp/features/property_management/data/draft_request_store.dart';
import 'package:fyp/core/utils/draft_local_data_source.dart';
import 'package:fyp/features/onboarding/data/onboarding_local_data_source.dart';
import 'package:fyp/features/capture_360/data/opencv_panorama_stitcher_stub.dart'
    if (dart.library.io) 'package:fyp/features/capture_360/data/opencv_panorama_stitcher.dart';
import 'package:fyp/features/capture_360/data/api_virtual_tour_repository.dart';
import 'package:fyp/features/capture_360/data/api_panorama_viewer_repository.dart';
import 'package:fyp/core/di/mobile_api_client.dart';
import 'package:fyp/features/onboarding/data/onboarding_repository_impl.dart';
import 'package:fyp/features/capture_360/data/persistent_tour_repository.dart';
import 'package:fyp/features/authentication/data/supabase_auth_repository.dart';
import 'package:fyp/features/authentication/data/supabase_staff_mfa_repository.dart';
import 'package:fyp/features/assessment/application/assessment_session.dart';
import 'package:fyp/features/capture_360/application/capture_session_store.dart';
import 'package:fyp/features/assessment/application/draft_repository.dart';
import 'package:fyp/features/capture_360/application/panorama_capture_service.dart';
import 'package:fyp/features/capture_360/application/panorama_generation_service.dart';

/// Construction site for the platform-bound pieces: repositories, capture
/// services and file stores. Pages resolve *services* from here; all state
/// (auth, app-wide UI state, per-role dashboards) flows through Riverpod
/// providers declared in `shared_logic` and overridden at the composition
/// root by `application/providers.dart`, so the locator holds no state
/// singletons and nothing here needs swapping when tests substitute fakes.
///
/// The application-layer services (property, tour, auth, ...) live in
/// `shared_logic` so the Jaspr web app can instantiate the same
/// implementations from its own locator. Only platform-bound pieces
/// (AR, OpenCV, file stores, onboarding persistence) remain in this app.
abstract final class ServiceLocator {
  /// Property reads (list + detail).
  ///
  /// Non-final: a live build swaps this for [ApiPropertyRepository] in
  /// `sitewiseOverrides()` so the workspace reads the real catalogue instead
  /// of the bundled demo rows. It used to be a `final PropertyRepositoryImpl`,
  /// which is why every property screen kept showing fixtures even when the
  /// API was configured — the connection was never attempted, so a failure
  /// could never surface either.
  static PropertyRepository propertyRepo = PropertyRepositoryImpl();
  static final RecommendationRepositoryImpl recommendationRepo =
      RecommendationRepositoryImpl();

  /// One device-backed tour store shared by AR capture, frame-progress sync
  /// and panorama stitching. Keeping this instance common prevents the three
  /// lifecycle consumers from diverging after a process restart.
  static final PersistentTourRepository tourRepo = PersistentTourRepository(
    FileDraftLocalDataSource(),
  );

  /// Bearer-aware transport for the shared API repositories. Constructed
  /// lazily-on-read (cheap: one HttpClient total) and only consumed when
  /// `MobileConfig.usesLiveApi` gates the live provider overrides on — a
  /// demo build never touches the network through it.
  static final MobileApiClient apiClient = MobileApiClient();
  static final SitewiseNotificationService notifications =
      SitewiseNotificationService(ApiSitewiseNotificationRepository(apiClient));

  /// M2 assessment/research workspace transport. The research-question page
  /// resolves this through the locator; the repository itself is shared with
  /// the web app and carries no page state.
  static final ApiM2Repository m2 = ApiM2Repository(apiClient);

  /// Direct comparison of up to three selected properties (`/api/v1/compare`).
  static final ApiPropertyCompareRepository compareRepo =
      ApiPropertyCompareRepository(apiClient);

  /// Owner Add-Property lifecycle (PostgreSQL drafts, photos, My Properties).
  /// Non-final so widget tests can substitute an in-memory fake; a demo build
  /// never calls it because the Add Property page gates on the live config.
  static ApiOwnerListingRepository ownerListings = ApiOwnerListingRepository(
    apiClient,
    onMutated: () => listingsRevision.value++,
  );

  static const draftRequests = DraftRequestStore(FlutterSecureStorage());

  /// Bumped whenever the signed-in owner's listings change (draft saved, photo
  /// uploaded or removed). Spaces watches it, so returning from Add Property
  /// shows the new record instead of the list captured on first build.
  static final ValueNotifier<int> listingsRevision = ValueNotifier<int>(0);

  /// The property whose last successful mutation produced the current
  /// [listingsRevision]. Listeners can compare this id and revalidate only the
  /// affected record instead of every mounted card.
  static int? lastMutatedPropertyId;

  /// Single notification path for a persisted property mutation.
  ///
  /// Only call this AFTER the backend has confirmed the write. Unsaved form
  /// edits must never reach it: a revision bump is a shared fetch signal, not
  /// a local dirty-form flag.
  static void notifyPropertyMutation(int propertyId) {
    lastMutatedPropertyId = propertyId;
    listingsRevision.value++;
  }

  /// The signed-in account's own profile record (`PATCH /api/v1/users/me`).
  ///
  /// The provider profile sheet's only write goes through here so the field
  /// list stays in one place: the backend answers 403 for a payload that
  /// touches email, role or status, and this repository cannot express them.
  static final ApiUserRepository userRepo = ApiUserRepository(apiClient);

  /// Account preferences transport (`/api/v1/users/me/preferences`).
  /// Constructed here — screens never build repositories directly.
  static final ApiUserPreferencesRepository userPreferences =
      ApiUserPreferencesRepository(apiClient);

  /// Owner / Agent listing management over the existing staff endpoints
  /// (`GET /api/v1/staff/me/listings`, proposals, change requests, photos).
  ///
  /// Scope is decided server-side from `agent_listing_assignment`; the client
  /// never filters by agent id. The staff endpoints require AAL2, so a session
  /// that has not completed MFA receives the structured `staff_mfa_required`
  /// 403 — the provider workspace turns that into the MFA gate rather than a
  /// generic error.
  static final ApiAgentListingRepository agentListings =
      ApiAgentListingRepository(apiClient);

  /// The existing property-verification transport (evidence upload, submit,
  /// status) — the SAME subsystem the Admin review queue reads.
  static ApiPropertyVerificationRepository propertyVerification =
      ApiPropertyVerificationRepository(apiClient);

  /// Panorama upload for the AR 360° capture flow. Carries the stitched
  /// panorama to the backend and upserts the property's `virtual_tour` row,
  /// which is what the property-detail 360° viewer reads.
  static final ApiVirtualTourRepository virtualTours = ApiVirtualTourRepository(
    apiClient,
  );

  /// Authorized reads of the canonical 360° panorama (metadata + temporary
  /// viewing URL) for the viewers. The capture writes the record; this is how
  /// a screen shows the result the backend actually stored.
  static final ApiPanoramaViewerRepository panoramaViews =
      ApiPanoramaViewerRepository(apiClient);

  /// Mobile first-run onboarding persistence. Non-final so tests can swap in
  /// [InMemoryOnboardingLocalDataSource].
  static OnboardingRepositoryImpl onboardingRepo = OnboardingRepositoryImpl(
    FileOnboardingLocalDataSource(),
  );

  /// Authentication. Supabase Auth for the credentials, SiteWise for the
  /// role. Non-final so tests can inject a fake repository before
  /// `sitewiseOverrides()` reads it.
  static AuthService auth = AuthService(SupabaseAuthRepository());

  /// Second factor for the staff workspace (SiteWise's `REQUIRED_STAFF_AAL`).
  ///
  /// Supabase Auth owns the enrollment and the code exchange; this repository
  /// is only the transport plus the failure mapping the screen needs. The
  /// elevated session it produces is what makes the staff endpoints succeed —
  /// the gate is server-side (`require_property_owner`), so this screen can
  /// never grant an authority the backend would not.
  static StaffMfaRepository staffMfa = SupabaseStaffMfaRepository();

  /// Always built from the CURRENT [propertyRepo], so a swap in the
  /// composition root reaches every caller. `PropertyService` is a thin,
  /// stateless forwarder, so rebuilding it per read is free.
  static PropertyService get properties => PropertyService(propertyRepo);

  /// The repository behind [recommendations].
  ///
  /// Ranking stays on the demo repository (the recommendation module is out of
  /// scope for this integration), but **location analysis** is swapped by
  /// `sitewiseOverrides()` for the API-backed implementation in a live build.
  /// Without that swap the report and assessment-summary screens called
  /// `DemoData.analysisFor`, which falls back to the *first demo property* for
  /// any id it does not know — a live catalogue listing was therefore shown a
  /// fabricated report for a different property.
  static RecommendationRepository analysisRepo = recommendationRepo;

  /// A getter, not a `final`, so the swap above is picked up whenever a screen
  /// first reads it instead of depending on initialisation order.
  static RecommendationService get recommendations =>
      RecommendationService(analysisRepo);
  static final CaptureFrameStore frameStore = CaptureFrameStore();
  static final CaptureSessionStore captureSessions = CaptureSessionStore();

  /// Frame cleanup stays wired here: capture files live on the device, so the
  /// shared service takes only the purge hook, not the store itself.
  static final TourService tourService = TourService(
    tourRepo,
    purgeFrames: frameStore.deleteTour,
  );
  static final PanoramaGenerationService panoramas = PanoramaGenerationService(
    OpenCvPanoramaStitcher(),
    tourRepo,
  );

  static BusinessPreferences preferences = DemoData.defaultPreferences;

  /// Production draft store. Kept as the reset target for widget tests, which
  /// swap [drafts] for an in-memory implementation because the file store
  /// needs a platform channel that the test binding does not answer.
  static final ApplicationDraftRepository productionDrafts =
      ApplicationDraftRepository(FileDraftLocalDataSource());

  /// User-scoped draft persistence (preferences, assessment draft, remembered
  /// sign-in address). Non-sensitive data only — never passwords or tokens.
  /// Non-final so tests can inject a fake data source, exactly as they do for
  /// [onboardingRepo] and [auth].
  static ApplicationDraftRepository drafts = productionDrafts;

  /// Single assessment draft. Every mutation is written through to
  /// [drafts] (§4 of the brief), so an interrupted app resumes the flow
  /// instead of discarding typed work. Discard clears both copies.
  static final AssessmentSessionStore assessmentSession =
      AssessmentSessionStore(
        onPersist: (draft) {
          if (draft.property.id.isEmpty) {
            // Discard sentinel — clear the persisted copy.
            drafts.clearAssessment();
          } else {
            drafts.saveAssessment(
              AssessmentDraftData(
                propertyId: draft.property.id,
                concept: draft.concept,
                audience: draft.audience,
                budgetRm: draft.budgetRm,
                saved: draft.saved,
                property: draft.property,
              ),
            );
          }
        },
      );

  /// Upper bound on the boot-time draft read.
  ///
  /// `path_provider` answers through a platform channel. If that channel is
  /// unavailable (widget tests, an unsupported platform, a stuck plugin) the
  /// read can stay pending forever, and the startup gate — which deliberately
  /// holds the splash until drafts are rehydrated — would never navigate.
  /// Drafts are best-effort convenience data, so a stalled read must degrade
  /// to session-only state instead of blocking the app.
  static const Duration draftRestoreTimeout = Duration(seconds: 2);

  /// Boot-time draft restore. Runs once after the locator is first touched:
  /// rehydrates the entrepreneur's saved preferences and any in-progress
  /// assessment draft. Never throws and always completes within
  /// [draftRestoreTimeout] — a corrupt, missing or stalled draft degrades to
  /// the previous session-only behaviour, it must not block startup.
  static Future<void> restoreDrafts() =>
      _restoreDrafts().timeout(draftRestoreTimeout, onTimeout: () {});

  static Future<void> _restoreDrafts() async {
    try {
      final saved = await drafts.loadPreferences();
      if (saved != null && saved.businessType.isNotEmpty) {
        preferences = saved;
      }
    } catch (_) {
      // Keep [DemoData.defaultPreferences]; drafts must never break startup.
    }
    try {
      final data = await drafts.loadAssessment();
      final property = data?.property;
      // Restore only when the persisted snapshot carries the listing — an
      // id without its property would render an empty ghost draft.
      if (data != null && property != null && data.propertyId.isNotEmpty) {
        assessmentSession.restore(
          AssessmentDraft(
            property: property,
            concept: data.concept,
            audience: data.audience,
            budgetRm: data.budgetRm,
            saved: data.saved,
          ),
        );
      }
    } catch (_) {
      // No restored draft — the flow simply starts fresh.
    }
  }

  /// Re-scopes draft storage to the signed-in account (or back to `device`
  /// on sign-out). Called from the auth-state listeners in providers.dart.
  static void scopeDraftsToAccount(String? userId) {
    drafts.setAccount(userId);
    tourRepo.setAccount(userId);
  }

  /// Fresh panorama session over the 26 local capture targets.
  static PanoramaCaptureService newPanoramaCaptureService([
    CaptureConfig config = const CaptureConfig(),
  ]) {
    CaptureLog.enabled = config.enableLogs;
    return PanoramaCaptureService(CaptureTargetDataSource.targets, config);
  }
}
