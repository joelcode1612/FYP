import 'dart:math' as math;

import 'package:fyp/features/capture_360/domain/sphere/adaptive_sphere_plan.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_capture_plan.dart';
import 'package:fyp/features/capture_360/domain/sphere/sphere_target.dart';
import 'package:fyp/features/capture_360/domain/virtual_tour/math/vectors.dart';

// The supplementary ceiling/floor decision.
//
// Completing the 44-target tour satisfies the plan's geometry but does not by
// itself prove the ceiling and floor bands are covered well enough to stitch:
// the ±65° polar frames leave the extreme bands to their frame edges, and on a
// real room the floor band is the one that comes up short. This module decides
// — from the plan's target directions and the documented lens, sampled on an
// equal-area grid — whether target 45 (direct ceiling) or target 46 (direct
// floor) is worth a photograph.
//
// It is a guidance decision, not a measurement: the honest figures a panorama
// is judged against come from the backend worker's footprint coverage over the
// actual images. This pre-check exists so the agent is only asked to climb
// under the tripod (or hold the phone over the floor point) when the geometry
// says the photograph is needed — never as ritual, and never silently skipped
// when the geometry says otherwise.

/// Latitude band (degrees) that defines the ceiling and floor regions, the
/// same bands the backend coverage report measures.
const double kSupplementBandDeg = 55.0;

/// A band fully covered at least once still needs a seam band: below this
/// double-coverage fraction the supplement is offered even when nothing is
/// uncovered, because single-covered seams cannot be blended.
const double kSupplementMinimumDouble = 0.50;

/// Latitude rows sampled inside each band; columns follow the equal-area rule,
/// so the sampling is denser in longitude near the pole exactly as the area is.
const int _kBandRows = 7;
const int _kMaxColumns = 48;

/// One band's measured coverage, on the equal-area band grid.
class SphereBandCoverage {
  const SphereBandCoverage({
    required this.single,
    required this.doubleCoverage,
    required this.sampleCount,
  });

  /// Fraction of band samples covered by at least one photograph.
  final double single;

  /// Fraction covered by at least two — the blendable seam band.
  final double doubleCoverage;

  final int sampleCount;

  bool get fullyCovered => single >= 1.0;
  bool get hasSeamBand => doubleCoverage >= kSupplementMinimumDouble;
}

/// The supplement decision for one completed session.
class SphereSupplementAssessment {
  const SphereSupplementAssessment({
    required this.ceiling,
    required this.floor,
    required this.ceilingNeeded,
    required this.floorNeeded,
  });

  final SphereBandCoverage ceiling;
  final SphereBandCoverage floor;

  /// True when the geometry says the direct ceiling photograph (target 45)
  /// would measurably improve the panorama.
  final bool ceilingNeeded;

  /// Same, for the direct floor photograph (target 46).
  final bool floorNeeded;

  bool get anyNeeded => ceilingNeeded || floorNeeded;

  /// The ids to request from the backend, in id order.
  List<int> get requestedTargetIds => <int>[
    if (ceilingNeeded) kCanonicalCeilingTargetId,
    if (floorNeeded) kCanonicalFloorTargetId,
  ];

  /// What the review screen says. States the measured figures and the
  /// consequence, never a rounded "complete".
  String get message {
    if (!anyNeeded) {
      return 'Ceiling coverage ${(ceiling.single * 100).toStringAsFixed(1)}% and '
          'floor coverage ${(floor.single * 100).toStringAsFixed(1)}% of the '
          'edge bands, with seam overlap on both. No extra photographs are '
          'needed.';
    }
    final parts = <String>[];
    if (ceilingNeeded) {
      parts.add(
        'the ceiling band is ${(ceiling.single * 100).toStringAsFixed(1)}% '
        'covered with ${(ceiling.doubleCoverage * 100).toStringAsFixed(1)}% '
        'seam overlap',
      );
    }
    if (floorNeeded) {
      parts.add(
        'the floor band is ${(floor.single * 100).toStringAsFixed(1)}% '
        'covered with ${(floor.doubleCoverage * 100).toStringAsFixed(1)}% '
        'seam overlap',
      );
    }
    return 'Additional ceiling or floor photographs are needed to complete '
        'your 360° panorama: ${parts.join(" and ")}.';
  }
}

/// Samples of one band, in the start device frame.
(List<Vec3>, List<double>) _bandSamples({required bool ceiling}) {
  final directions = <Vec3>[];
  final weights = <double>[];
  for (var row = 0; row < _kBandRows; row++) {
    final zLow = ceiling
        ? math.sin(kSupplementBandDeg * math.pi / 180) +
              (1 - math.sin(kSupplementBandDeg * math.pi / 180)) * row / _kBandRows
        : -math.sin(kSupplementBandDeg * math.pi / 180) -
              (1 - math.sin(kSupplementBandDeg * math.pi / 180)) *
                  (row + 1) /
                  _kBandRows;
    final zHigh = ceiling
        ? math.sin(kSupplementBandDeg * math.pi / 180) +
              (1 - math.sin(kSupplementBandDeg * math.pi / 180)) *
                  (row + 1) /
                  _kBandRows
        : -math.sin(kSupplementBandDeg * math.pi / 180) -
              (1 - math.sin(kSupplementBandDeg * math.pi / 180)) * row / _kBandRows;
    final z = (zLow + zHigh) / 2;
    final radial = math.sqrt(math.max(0.0, 1.0 - z * z));
    final columns = math.max(4, (_kMaxColumns * radial).round());
    for (var column = 0; column < columns; column++) {
      final phi = (column + 0.5) * (2 * math.pi / columns);
      directions.add(Vec3(radial * math.cos(phi), z, radial * math.sin(phi)));
      // Equal-area weighting: band area ∝ Δz, identical for every row here,
      // and column arc ∝ radial. Rows are equally spaced in z, so the weight
      // is the column count share of the row — normalised below anyway.
      weights.add(1.0 / columns);
    }
  }
  return (List<Vec3>.unmodifiable(directions), weights);
}

/// Camera basis whose optical axis is [forward], with a stable fallback at the
/// poles where yaw is undefined.
(Vec3, Vec3, Vec3) _basis(Vec3 forward) {
  final f = forward.normalized;
  var right = f.cross(const Vec3(0, 1, 0));
  if (right.length < 1e-6) right = const Vec3(1, 0, 0);
  right = right.normalized;
  return (f, right, right.cross(f));
}

/// Whether one photograph's footprint contains [direction].
bool _frameSees(
  Vec3 forward,
  SphereCameraProfile camera,
  Vec3 direction,
) {
  final (f, right, up) = _basis(forward);
  final depth = direction.dot(f);
  if (depth <= 1e-9) return false;
  if ((direction.dot(right) / depth).abs() > camera.halfWidthRatio) return false;
  if ((direction.dot(up) / depth).abs() > camera.halfHeightRatio) return false;
  return true;
}

SphereBandCoverage _measureBand(
  List<Vec3> aims,
  SphereCameraProfile camera, {
  required bool ceiling,
}) {
  final (samples, weights) = _bandSamples(ceiling: ceiling);
  if (samples.isEmpty) {
    return const SphereBandCoverage(
      single: 0,
      doubleCoverage: 0,
      sampleCount: 0,
    );
  }
  var singleWeight = 0.0;
  var doubleWeight = 0.0;
  var totalWeight = 0.0;
  for (var i = 0; i < samples.length; i++) {
    var count = 0;
    for (final aim in aims) {
      if (_frameSees(aim, camera, samples[i])) count++;
    }
    totalWeight += weights[i];
    if (count >= 1) singleWeight += weights[i];
    if (count >= 2) doubleWeight += weights[i];
  }
  return SphereBandCoverage(
    single: totalWeight <= 0 ? 0 : singleWeight / totalWeight,
    doubleCoverage: totalWeight <= 0 ? 0 : doubleWeight / totalWeight,
    sampleCount: samples.length,
  );
}

/// Decides whether targets 45/46 are needed, from the directions the session
/// actually photographed.
///
/// [aimDirections] are the unit aim vectors of the captured frames in the
/// start device frame — the controller takes them straight from the plan rows
/// whose photograph exists. The shutter's 2° alignment cone means the captured
/// axis is within 2° of the plan row; the projection below is deliberately the
/// same one the live overlay and the planner use, so the pre-check cannot
/// disagree with the guidance about what a frame covers.
///
/// [alreadyCapturedTargetIds] lists supplements already photographed: a
/// session never asks twice for the same photograph, so an already-captured
/// supplement is never "needed" again even if its band measures thin — the
/// honest verdict then comes from the backend's report on the real images.
SphereSupplementAssessment assessSupplementNeed({
  required List<Vec3> aimDirections,
  SphereCameraProfile? camera,
  Set<int> alreadyCapturedTargetIds = const <int>{},
}) {
  final profile = camera ?? SphereCameraProfile.assumed();
  final ceiling = _measureBand(aimDirections, profile, ceiling: true);
  final floor = _measureBand(aimDirections, profile, ceiling: false);
  final ceilingMeasured =
      !ceiling.fullyCovered || !ceiling.hasSeamBand;
  final floorMeasured = !floor.fullyCovered || !floor.hasSeamBand;
  return SphereSupplementAssessment(
    ceiling: ceiling,
    floor: floor,
    ceilingNeeded:
        ceilingMeasured &&
        !alreadyCapturedTargetIds.contains(kCanonicalCeilingTargetId),
    floorNeeded:
        floorMeasured &&
        !alreadyCapturedTargetIds.contains(kCanonicalFloorTargetId),
  );
}

/// Degrees between a captured frame's aim and its plan row — used by the
/// review screen to say how far off a photograph was. Exposed here so the
/// constant stays beside the decision that relies on the alignment cone.
double aimDeviationDeg(Vec3 aim, double yawDeg, double pitchDeg) =>
    angleBetweenDeg(aim, sphereDirection(yawDeg, pitchDeg));

/// Re-exported for callers that want the band constant next to the policy.
const double kSupplementVerticalFovDeg = kSphereAssumedVerticalFovDeg;
