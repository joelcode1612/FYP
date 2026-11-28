import 'package:fyp/features/capture_360/domain/sphere/adaptive_sphere_plan.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_plan_geometry.dart';

// Plan 12 — the canonical adaptive five-ring capture plan.
//
// ## What this plan is
//
// One production capture plan for every new SiteWise session. It replaces the
// capture-mode selection that used to offer V4, V11 and the retired fixed
// layouts: a new session is always created under plan 12, and historical
// sessions keep the plan version saved with them.
//
// ## The five rings (the reference configuration)
//
// | Ring        | Pitch | Yaw spacing | Targets |
// |-------------|-------|-------------|---------|
// | Upper polar | +65°  | 90°         | 4       |
// | Upper       | +30°  | 30°         | 12      |
// | Middle      | 0°    | 30°         | 12      |
// | Lower       | −30°  | 30°         | 12      |
// | Lower polar | −65°  | 90°         | 4       |
//
// The three main rings share the same yaw positions (0°, 30°, …, 330°) and the
// polar rings sit directly above and below ring targets at 0°, 90°, 180° and
// 270°. 36 primary targets cover the surrounding scene; the 8 polar targets
// extend coverage towards the ceiling and the floor.
//
// ## Identity and sequence
//
// Target ids ARE the capture order: id 1 is the first photograph, id 44 the
// last. The sequence is the connected-sector order — two neighbouring middle
// frames first, then their upper and lower counterparts and the first polar
// pair, then sector by sector (middle → upper → polar → lower → polar) — so
// horizontal and vertical image connections exist before the photographer has
// turned a quarter of the way round, and no guided step swings the camera
// further than the sector requires.
//
// ## What completing the plan does and does not prove
//
// Capturing all 44 photographs satisfies the plan's geometry, but it does not
// by itself prove full spherical coverage: overlap is verified against real
// image content by the backend matcher, and the coverage report comes from the
// worker, never from a photograph count. The polar rings leave the zenith and
// nadir to the polar frames' upper edges; when a room's measured lens cannot
// bridge that band, coverage verification reports the hole and a manual
// zenith/nadir supplement is offered rather than a false "complete".
//
// ## The transitions without a visible predecessor
//
// At the documented 51.08° × 65° frame, entering a polar target from the ring
// frame beneath it (35° of pitch) and crossing directly from an upper frame to
// a lower frame inside a capped sector (60° of pitch) leave the previous
// target's centre outside the photograph. These steps are computed by
// [canonicalCapturePlanTransitions] and published through
// [AdaptiveSpherePlan.previousVisibilityExempt]; the capture guidance reports
// them instead of pretending every step keeps the predecessor in frame. They
// are transitions, not coverage gaps: each polar frame still shares a wide
// content band with the ring frame at its own yaw, and each upper→lower step
// is bridged by the frames already on the sphere.

/// Plan version of the canonical adaptive five-ring capture plan.
const int kCanonicalCapturePlanVersion = 12;

/// Target count. Fixed: 36 primary + 8 polar.
const int kCanonicalCapturePlanTargetCount = 44;

/// Pitch of the upper and lower rings.
const double kCanonicalCapturePlanRingPitchDeg = 30;

/// Pitch of the upper and lower polar rings.
const double kCanonicalCapturePlanPolarPitchDeg = 65;

/// Pitch of the optional direct zenith / nadir supplementary targets.
const double kCanonicalCeilingPitchDeg = 90;
const double kCanonicalFloorPitchDeg = -90;

/// Target id of the supplementary direct-ceiling photograph.
const int kCanonicalCeilingTargetId = 45;

/// Target id of the supplementary direct-floor photograph.
const int kCanonicalFloorTargetId = 46;

/// Highest target count a canonical session may carry: the 44 baseline plus
/// at most one ceiling and one floor supplement. A session never needs more.
const int kCanonicalMaxTargetCount = 46;

/// The supplementary target ids a session may carry beyond the baseline,
/// after measured coverage evidence authorised them.
const Set<int> kCanonicalSupplementaryTargetIds = <int>{
  kCanonicalCeilingTargetId,
  kCanonicalFloorTargetId,
};

/// Pitch (degrees of absolute elevation) above which a target is a pole shot.
///
/// Matches the backend stitcher's rule: at this elevation the horizontal
/// component of the aim collapses, yaw is undefined, and guidance must speak
/// in tilt only.
const double kPoleSafePitchDeg = 80;

/// Yaw positions of the three main rings.
const List<double> kCanonicalCapturePlanRingYaws = <double>[
  0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330,
];

/// Yaw positions of the upper and lower polar rings.
const List<double> kCanonicalCapturePlanPolarYaws = <double>[0, 90, 180, 270];

/// The row type is shared with the other plan tables.
typedef CanonicalCapturePlanTarget = PlanTarget;

/// The canonical table, in capture order: target id equals capture position.
///
/// This order is the contract between the mobile guidance, the persisted plan
/// payload, frame registration and the backend matcher. The connected-sector
/// reference order is exactly 1…44.
const List<CanonicalCapturePlanTarget> kCanonicalCapturePlanTable = <CanonicalCapturePlanTarget>[
  // Seed sector: two neighbouring middle frames, their upper and lower
  // counterparts, and the first polar pair — horizontal and vertical
  // alignment exist before the photographer turns away from the start.
  CanonicalCapturePlanTarget(1, 'middle', 0, 0),
  CanonicalCapturePlanTarget(2, 'middle', 30, 0),
  CanonicalCapturePlanTarget(3, 'upper', 0, 30),
  CanonicalCapturePlanTarget(4, 'upper', 30, 30),
  CanonicalCapturePlanTarget(5, 'upper_polar', 0, 65),
  CanonicalCapturePlanTarget(6, 'lower', 0, -30),
  CanonicalCapturePlanTarget(7, 'lower', 30, -30),
  CanonicalCapturePlanTarget(8, 'lower_polar', 0, -65),
  // Sector 60°.
  CanonicalCapturePlanTarget(9, 'middle', 60, 0),
  CanonicalCapturePlanTarget(10, 'upper', 60, 30),
  CanonicalCapturePlanTarget(11, 'lower', 60, -30),
  // Sector 90°: carries the second polar pair.
  CanonicalCapturePlanTarget(12, 'middle', 90, 0),
  CanonicalCapturePlanTarget(13, 'upper', 90, 30),
  CanonicalCapturePlanTarget(14, 'upper_polar', 90, 65),
  CanonicalCapturePlanTarget(15, 'lower', 90, -30),
  CanonicalCapturePlanTarget(16, 'lower_polar', 90, -65),
  // Sector 120°.
  CanonicalCapturePlanTarget(17, 'middle', 120, 0),
  CanonicalCapturePlanTarget(18, 'upper', 120, 30),
  CanonicalCapturePlanTarget(19, 'lower', 120, -30),
  // Sector 150°.
  CanonicalCapturePlanTarget(20, 'middle', 150, 0),
  CanonicalCapturePlanTarget(21, 'upper', 150, 30),
  CanonicalCapturePlanTarget(22, 'lower', 150, -30),
  // Sector 180°: third polar pair.
  CanonicalCapturePlanTarget(23, 'middle', 180, 0),
  CanonicalCapturePlanTarget(24, 'upper', 180, 30),
  CanonicalCapturePlanTarget(25, 'upper_polar', 180, 65),
  CanonicalCapturePlanTarget(26, 'lower', 180, -30),
  CanonicalCapturePlanTarget(27, 'lower_polar', 180, -65),
  // Sector 210°.
  CanonicalCapturePlanTarget(28, 'middle', 210, 0),
  CanonicalCapturePlanTarget(29, 'upper', 210, 30),
  CanonicalCapturePlanTarget(30, 'lower', 210, -30),
  // Sector 240°.
  CanonicalCapturePlanTarget(31, 'middle', 240, 0),
  CanonicalCapturePlanTarget(32, 'upper', 240, 30),
  CanonicalCapturePlanTarget(33, 'lower', 240, -30),
  // Sector 270°: last polar pair.
  CanonicalCapturePlanTarget(34, 'middle', 270, 0),
  CanonicalCapturePlanTarget(35, 'upper', 270, 30),
  CanonicalCapturePlanTarget(36, 'upper_polar', 270, 65),
  CanonicalCapturePlanTarget(37, 'lower', 270, -30),
  CanonicalCapturePlanTarget(38, 'lower_polar', 270, -65),
  // Sector 300°.
  CanonicalCapturePlanTarget(39, 'middle', 300, 0),
  CanonicalCapturePlanTarget(40, 'upper', 300, 30),
  CanonicalCapturePlanTarget(41, 'lower', 300, -30),
  // Sector 330°: the loop closes back onto target 1.
  CanonicalCapturePlanTarget(42, 'middle', 330, 0),
  CanonicalCapturePlanTarget(43, 'upper', 330, 30),
  CanonicalCapturePlanTarget(44, 'lower', 330, -30),
];

/// The optional supplementary directions, appended after the 44 baseline
/// targets only when measured coverage demands them. Target 45 looks straight
/// up at the ceiling, target 46 straight down at the floor; both keep yaw 0
/// because yaw is meaningless at the poles. They are never part of the
/// initial tour — a session starts with 44 and is extended later, in response
/// to evidence, never in anticipation.
const List<CanonicalCapturePlanTarget> kCanonicalSupplementaryTargets = <CanonicalCapturePlanTarget>[
  CanonicalCapturePlanTarget(
    kCanonicalCeilingTargetId,
    'ceiling',
    0,
    kCanonicalCeilingPitchDeg,
  ),
  CanonicalCapturePlanTarget(
    kCanonicalFloorTargetId,
    'floor',
    0,
    kCanonicalFloorPitchDeg,
  ),
];

/// The canonical table extended with the supplementary targets whose ids are
/// in [supplementaryTargetIds], in id order.
///
/// Unknown ids throw: an unrecognised target must never silently enter the
/// manifest the backend validates against.
List<CanonicalCapturePlanTarget> canonicalTableWithSupplements(
  Iterable<int> supplementaryTargetIds,
) {
  final requested = supplementaryTargetIds.toSet();
  final unknown = requested.difference(kCanonicalSupplementaryTargetIds);
  if (unknown.isNotEmpty) {
    throw ArgumentError.value(
      unknown,
      'supplementaryTargetIds',
      'Not a supplementary ceiling/floor target id (${kCanonicalSupplementaryTargetIds.join(", ")}).',
    );
  }
  return <CanonicalCapturePlanTarget>[
    ...kCanonicalCapturePlanTable,
    for (final target in kCanonicalSupplementaryTargets)
      if (requested.contains(target.targetId)) target,
  ];
}

/// Every consecutive transition of the canonical table, projected into the
/// active target's camera frame.
List<PlanTransition> canonicalCapturePlanTransitions(
  SphereCameraProfile camera, {
  List<CanonicalCapturePlanTarget> table = kCanonicalCapturePlanTable,
}) => planTransitions(camera, table: table);

/// Summary of [canonicalCapturePlanTransitions].
({double worstFraction, List<int> failures, double minimumOverlap})
canonicalCapturePlanAudit(
  SphereCameraProfile camera, {
  List<CanonicalCapturePlanTarget> table = kCanonicalCapturePlanTable,
}) => planAudit(camera, table: table);

/// Builds the canonical plan for [profile].
///
/// The baseline count is fixed at 44; [supplementaryTargetIds] appends the
/// authorised ceiling/floor supplements (45/46) when a session was extended
/// after a coverage review. The transition audit runs against the actual
/// profile so the plan's notes and visibility exemptions describe the lens the
/// device really has, and coverage metrics come from the sampled projection in
/// the shared geometry layer rather than from yaw/pitch differences.
AdaptiveSpherePlan buildCanonicalCapturePlan({
  SphereCameraProfile? profile,
  PlanConstraints constraints = const PlanConstraints(),
  Iterable<int> supplementaryTargetIds = const <int>[],
}) {
  final camera = profile ?? SphereCameraProfile.assumed();
  final table = canonicalTableWithSupplements(supplementaryTargetIds);
  final rings = planRingsFor(table);
  final metrics = evaluateRings(rings, camera);
  final notes = <String>[];
  final exempt = <int>{};
  for (final transition in canonicalCapturePlanTransitions(camera, table: table)) {
    if (!transition.isVisible) exempt.add(transition.currentId);
  }
  // A supplementary pole shot is explicitly walked to, not reached from the
  // previous target: no transition can keep its predecessor in frame, and the
  // shutter must not demand it. Publishing them as exempt keeps the guidance
  // honest instead of pretending a 130° swing is aimable in one step.
  exempt.addAll(supplementaryTargetIds);
  if (exempt.isNotEmpty) {
    notes.add(
      'At this lens ${exempt.length} of ${table.length - 1} '
      'transitions cannot keep the previous photograph centred in frame: '
      'targets ${exempt.join(", ")}. Each affected frame still shares a wide '
      'content band with the frames already on the sphere; coverage is '
      'verified by the backend matcher, not by this sequence.',
    );
  }
  if (!metrics.satisfies(constraints)) {
    notes.add(
      'Coverage check at this lens: single '
      '${(metrics.singleCoverage * 100).toStringAsFixed(1)}%, double '
      '${(metrics.doubleCoverage * 100).toStringAsFixed(1)}%, minimum '
      'neighbour overlap '
      '${(metrics.minimumNeighbourOverlap * 100).toStringAsFixed(1)}%.',
    );
  }
  return AdaptiveSpherePlan(
    planVersion: kCanonicalCapturePlanVersion,
    camera: camera,
    rings: List<PlanRingSpec>.unmodifiable(rings),
    targets: planTargetsFor(table),
    captureOrder: List<int>.unmodifiable(<int>[
      for (final target in table) target.targetId,
    ]),
    metrics: metrics,
    constraints: constraints,
    notes: List<String>.unmodifiable(notes),
    previousVisibilityExempt: Set<int>.unmodifiable(exempt),
  );
}

/// The canonical plan for the documented device camera, evaluated once.
final AdaptiveSpherePlan kCanonicalCapturePlan = buildCanonicalCapturePlan();

/// The plan for a calibrated camera, or the canonical plan when the platform
/// did not report intrinsics.
AdaptiveSpherePlan canonicalCapturePlanFor(SphereCameraProfile? profile) =>
    profile == null || !profile.isCalibrated
    ? kCanonicalCapturePlan
    : buildCanonicalCapturePlan(profile: profile);
