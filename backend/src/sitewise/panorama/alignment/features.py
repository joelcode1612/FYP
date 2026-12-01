"""ORB-primary feature extraction, with SIFT as a selective fallback.

## Why ORB runs first

ORB is roughly an order of magnitude cheaper than SIFT on the same frame and
its binary descriptors match with a Hamming distance, so the *designated*
neighbour pairs — the ones the capture plan says must connect — are all
attempted with ORB before anything expensive happens. Most well-exposed
interior pairs connect on ORB alone.

ORB is not, however, a substitute for SIFT on the frames that are genuinely
hard: a dim corner, a low-contrast ceiling, or a repeated tile pattern. For
those, and only those, the caller escalates to SIFT (see
``matching.verify_pair_cascaded``). That keeps the common case fast without
lowering the verification bar where it matters — the fallback is decided by a
measured verdict, never by a feature count.

## The cache

Incremental matching means the same photograph is matched against several
neighbours, and the worker re-runs a session after a failure. Re-detecting
features every time costs about 25 ms (ORB) to 120 ms (SIFT) per 1 MP frame;
caching them turns the second and later passes into a disk read.

The cache key covers the file's identity, the decode resolution, the
detector and that detector's parameters, so a replaced photograph, a
switched detector or a changed threshold can never be served a stale
descriptor set. When the caller supplies the content SHA-256 the key is
built from the CHECKSUM (plus size) instead of the path and mtime: the
worker stages each job's photographs under a fresh scratch path, so a
path-keyed entry could never be shared between jobs — and a checksum-keyed
entry is shared between the incremental ``/match`` path and the worker for
the same bytes. The cache lives under ``backend/var/alignment_cache`` —
derived data only, never a source of truth, safe to delete at any time.

Extraction is single-flight per cache key: with parallel pair matching
(§9) several worker threads can reach for the same frame's features at the
same instant, and all but the first wait on an event and then read the
winner's stored result instead of duplicating the decode + detect work.
The cache directory is bounded — the oldest entries are evicted past
``SITEWISE_ALIGNMENT_CACHE_MAX_ENTRIES`` (default 512, 0 disables) — and
hit/miss/extraction counters are exposed through
:func:`cache_metrics_snapshot` so a job report can show how much work the
cache actually saved (§13).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger("sitewise.panorama.alignment.features")

try:  # OpenCV is optional at import time so the package stays importable.
    import cv2
except Exception:  # pragma: no cover - exercised only on a broken install
    cv2 = None  # type: ignore[assignment]

#: Long side of the image features run on. 0.6–1.0 MP keeps ≈2 000 stable
#: features on an indoor frame while bounding both time and memory.
MATCHING_LONG_SIDE_PX = 1_024
#: SIFT contrast threshold. Lower finds more features on plain walls, at the
#: cost of more spurious ones that RANSAC then rejects.
SIFT_CONTRAST_THRESHOLD = 0.012
SIFT_EDGE_THRESHOLD = 12.0
SIFT_SIGMA = 1.6
#: Cap on descriptors per frame; beyond this the added features are almost all
#: on texture-less surfaces and only slow the ratio test down.
MAX_FEATURES = 3_000
#: Above this count the strongest responses are kept, mirroring OpenCV's own
#: behaviour without needing its internal ordering.

#: Descriptor families. The kind travels with the descriptor set because it
#: decides the matching distance (Hamming for binary, L2 for float), and mixing
#: the two in one comparison would be meaningless.
DESCRIPTOR_ORB = "orb"
DESCRIPTOR_SIFT = "sift"

#: ORB parameters. 1 200 features at 1.2× scale with 8 levels is the standard
#: indoor setting: enough for a wall with a picture on it, cheap enough that
#: 96 designated pairs finish in a couple of seconds. The FAST threshold is
#: lowered from OpenCV's default 20 to 12 because an unfurnished room is
#: genuinely low-contrast; RANSAC still has to agree before an edge is used.
ORB_FEATURES = 1_200
ORB_SCALE_FACTOR = 1.2
ORB_LEVELS = 8
ORB_EDGE_THRESHOLD = 19
ORB_FAST_THRESHOLD = 12
ORB_PATCH_SIZE = 31
ORB_WTA_K = 2
#: Cap on ORB descriptors, matching ``MAX_FEATURES``'s role.
ORB_MAX_FEATURES = 1_500

#: Bumped when either detector's parameters or the cache layout change, so a
#: stale descriptor set can never be served to a new pipeline. v4: keys may be
#: derived from the content checksum instead of the file path.
FEATURE_CACHE_VERSION = "orb-sift-v4"

_CACHE_ROOT = (
    Path(__file__).resolve().parents[4] / "var" / "alignment_cache"
)
_CACHE_ENABLED = os.environ.get("SITEWISE_ALIGNMENT_CACHE", "1") != "0"
#: Bound on the number of stored descriptor sets. One npz is roughly
#: 0.5–3 MB, so the default keeps the directory well under a gigabyte while
#: comfortably holding a whole 44-frame session (88 entries with SIFT) plus
#: the neighbouring sessions' working sets.
CACHE_MAX_ENTRIES_DEFAULT = 512
_lock = threading.Lock()

#: Single-flight state: cache key → event set when that key's extraction
#: finishes. Waiting threads read the stored result instead of duplicating it.
_in_flight: dict[str, threading.Event] = {}
_in_flight_guard = threading.Lock()

#: §13 counters — process-lifetime, snapshot-diffed per job report.
_metrics_guard = threading.Lock()
_metrics: dict[str, int] = {
    "hits": 0,
    "misses": 0,
    "extractions": 0,
    "coalesced": 0,
    "evicted": 0,
}


def _bump(name: str, amount: int = 1) -> None:
    with _metrics_guard:
        _metrics[name] = _metrics.get(name, 0) + amount


def cache_metrics_snapshot() -> dict[str, int]:
    """Descriptor-cache counters since process start (§13).

    ``hits`` — cache reads served; ``misses`` — reads that required
    extraction; ``extractions`` — decodes+detects actually run by this
    process; ``coalesced`` — extractions avoided by single-flight (a waiter
    that got its result from another thread's store); ``evicted`` — entries
    removed by the bounded-cache policy.
    """
    with _metrics_guard:
        return dict(_metrics)


@dataclass(frozen=True, slots=True)
class FeatureSet:
    """Keypoints and descriptors for one photograph.

    ``points`` is ``(N, 2)`` in **matching-resolution pixels**, i.e. the same
    coordinate system ``descriptors`` was extracted in and the same one the
    reprojection error is quoted in. ``scale`` converts those pixels back to
    the saved image, which is what the camera intrinsics are expressed in.

    ``kind`` is :data:`DESCRIPTOR_ORB` or :data:`DESCRIPTOR_SIFT`. It is part of
    the value, not a caller convention: the matching distance follows from it
    (Hamming for ORB's 32-byte binary rows, L2 for SIFT's 128-float rows) and a
    pair whose two sets disagree is refused rather than silently mismatched.
    """

    points: np.ndarray
    descriptors: np.ndarray
    width: int
    height: int
    scale: float
    source_width: int
    source_height: int
    kind: str = DESCRIPTOR_SIFT

    @property
    def count(self) -> int:
        return int(self.points.shape[0])

    @property
    def is_orb(self) -> bool:
        return self.kind == DESCRIPTOR_ORB

    @property
    def is_usable(self) -> bool:
        return self.count >= 8

    def to_saved_pixels(self, points: np.ndarray | None = None) -> np.ndarray:
        """Map matching-resolution pixels back to the saved image."""
        source = self.points if points is None else points
        return source / self.scale


def _cache_path(key: str) -> Path:
    return _CACHE_ROOT / key[:2] / f"{key}.npz"


def _file_key(
    path: Path, stat: os.stat_result, kind: str, content_sha256: str | None = None
) -> str:
    # Content identity: a caller-supplied checksum makes the entry shareable
    # across processes and across per-job scratch paths; without one the
    # historical path/size/mtime identity still applies.
    if content_sha256:
        identity = {"sha256": content_sha256.strip().lower(), "size": stat.st_size}
    else:
        identity = {
            "path": str(path.resolve()),
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
        }
    payload = json.dumps(
        {
            "v": FEATURE_CACHE_VERSION,
            **identity,
            "long_side": MATCHING_LONG_SIDE_PX,
            "kind": kind,
            # Only the parameters of the detector actually used, so an ORB
            # entry is not invalidated by a SIFT tuning change and vice versa.
            "contrast": SIFT_CONTRAST_THRESHOLD if kind == DESCRIPTOR_SIFT else None,
            "edge": SIFT_EDGE_THRESHOLD if kind == DESCRIPTOR_SIFT else None,
            "sigma": SIFT_SIGMA if kind == DESCRIPTOR_SIFT else None,
            "orb": (
                {
                    "n": ORB_FEATURES,
                    "scale": ORB_SCALE_FACTOR,
                    "levels": ORB_LEVELS,
                    "edge": ORB_EDGE_THRESHOLD,
                    "fast": ORB_FAST_THRESHOLD,
                    "patch": ORB_PATCH_SIZE,
                    "wta": ORB_WTA_K,
                }
                if kind == DESCRIPTOR_ORB
                else None
            ),
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_cache(key: str) -> FeatureSet | None:
    if not _CACHE_ENABLED:
        return None
    target = _cache_path(key)
    try:
        with np.load(target, allow_pickle=False) as data:
            return FeatureSet(
                points=data["points"],
                descriptors=data["descriptors"],
                width=int(data["width"]),
                height=int(data["height"]),
                scale=float(data["scale"]),
                source_width=int(data["source_width"]),
                source_height=int(data["source_height"]),
                kind=str(data["kind"]) if "kind" in data else DESCRIPTOR_SIFT,
            )
    except (OSError, KeyError, ValueError):
        return None


def _store_cache(key: str, features: FeatureSet) -> None:
    if not _CACHE_ENABLED:
        return
    target = _cache_path(key)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp.npz")
        np.savez_compressed(
            tmp,
            points=features.points,
            descriptors=features.descriptors,
            width=np.int32(features.width),
            height=np.int32(features.height),
            scale=np.float64(features.scale),
            source_width=np.int32(features.source_width),
            source_height=np.int32(features.source_height),
            kind=np.array(features.kind),
        )
        os.replace(tmp, target)
    except OSError:
        logger.debug("Descriptor cache write failed for %s", target, exc_info=True)


def _cache_max_entries() -> int:
    raw = os.environ.get("SITEWISE_ALIGNMENT_CACHE_MAX_ENTRIES", "").strip()
    if not raw:
        return CACHE_MAX_ENTRIES_DEFAULT
    try:
        return int(raw)
    except ValueError:
        return CACHE_MAX_ENTRIES_DEFAULT


def _evict_if_needed() -> int:
    """Keep the cache directory bounded: oldest-mtime entries first.

    Called from the store path under the module lock. The cap counts stored
    entries; ``SITEWISE_ALIGNMENT_CACHE_MAX_ENTRIES=0`` disables eviction.
    """
    cap = _cache_max_entries()
    if cap <= 0:
        return 0
    try:
        entries = [entry for entry in _CACHE_ROOT.rglob("*.npz") if entry.is_file()]
    except OSError:
        return 0
    excess = len(entries) - cap
    if excess <= 0:
        return 0
    try:
        entries.sort(key=lambda entry: entry.stat().st_mtime_ns)
    except OSError:
        return 0
    removed = 0
    for victim in entries[:excess]:
        try:
            victim.unlink()
            removed += 1
        except OSError:
            continue
    if removed:
        logger.debug(
            "Descriptor cache evicted %d oldest entries (cap %d)", removed, cap
        )
    _bump("evicted", removed)
    return removed


def _begin_extraction(key: str) -> tuple[threading.Event, bool]:
    """Claim the exclusive right to extract [key].

    Returns ``(event, is_owner)``: the owner runs the extraction and must set
    the event when done; every other claimant waits on the same event and then
    reads the owner's stored result.
    """
    with _in_flight_guard:
        existing = _in_flight.get(key)
        if existing is not None:
            return existing, False
        event = threading.Event()
        _in_flight[key] = event
        return event, True


def _end_extraction(key: str) -> None:
    with _in_flight_guard:
        event = _in_flight.pop(key, None)
    if event is not None:
        event.set()


def clear_feature_cache() -> int:
    """Delete every cached descriptor set. Returns the number removed."""
    removed = 0
    if not _CACHE_ROOT.exists():
        return removed
    for entry in _CACHE_ROOT.rglob("*.npz"):
        try:
            entry.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def _decode(path: Path) -> tuple[np.ndarray, float, tuple[int, int]] | None:
    """Decode at the matching resolution; return ``(grey, scale, source_size)``."""
    if cv2 is None:
        return None
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        return None
    source_h, source_w = image.shape[:2]
    long_side = max(source_w, source_h)
    scale = 1.0 if long_side <= MATCHING_LONG_SIDE_PX else MATCHING_LONG_SIDE_PX / long_side
    if scale < 1.0:
        target_w = max(1, int(round(source_w * scale)))
        target_h = max(1, int(round(source_h * scale)))
        image = cv2.resize(image, (target_w, target_h), interpolation=cv2.INTER_AREA)
        # Report the scale actually achieved so pixel maths stays exact.
        scale = target_w / source_w
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return grey, scale, (source_w, source_h)


def _empty(kind: str, width: int, height: int, scale: float, source_w: int, source_h: int) -> FeatureSet:
    """A usable-but-empty set: zero features, correct geometry.

    Recorded rather than dropped so a texture-less frame is reported as "no
    stable features here" instead of being confused with an undecodable file.
    """
    rows = 32 if kind == DESCRIPTOR_ORB else 128
    dtype = np.uint8 if kind == DESCRIPTOR_ORB else np.float32
    return FeatureSet(
        points=np.zeros((0, 2), dtype=np.float32),
        descriptors=np.zeros((0, rows), dtype=dtype),
        width=width,
        height=height,
        scale=scale,
        source_width=source_w,
        source_height=source_h,
        kind=kind,
    )


def _detect_orb(grey: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    detector = cv2.ORB_create(
        nfeatures=ORB_FEATURES,
        scaleFactor=ORB_SCALE_FACTOR,
        nlevels=ORB_LEVELS,
        edgeThreshold=ORB_EDGE_THRESHOLD,
        firstLevel=0,
        WTA_K=ORB_WTA_K,
        patchSize=ORB_PATCH_SIZE,
        fastThreshold=ORB_FAST_THRESHOLD,
    )
    keypoints, descriptors = detector.detectAndCompute(grey, None)
    if keypoints is None or descriptors is None or len(keypoints) == 0:
        return np.zeros((0, 2), dtype=np.float32), np.zeros((0, 32), dtype=np.uint8)
    points = np.array([kp.pt for kp in keypoints], dtype=np.float32)
    # Keep the binary rows as uint8: a float conversion would make the Hamming
    # distance meaningless and inflate the cache tenfold.
    descriptors = np.asarray(descriptors, dtype=np.uint8)
    if descriptors.shape[0] > ORB_MAX_FEATURES:
        order = np.argsort([-kp.response for kp in keypoints])[:ORB_MAX_FEATURES]
        points = points[order]
        descriptors = descriptors[order]
    return points, descriptors


def _detect_sift(grey: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    detector = cv2.SIFT_create(
        nfeatures=MAX_FEATURES,
        contrastThreshold=SIFT_CONTRAST_THRESHOLD,
        edgeThreshold=SIFT_EDGE_THRESHOLD,
        sigma=SIFT_SIGMA,
    )
    keypoints, descriptors = detector.detectAndCompute(grey, None)
    if keypoints is None or descriptors is None or len(keypoints) == 0:
        return np.zeros((0, 2), dtype=np.float32), np.zeros((0, 128), dtype=np.float32)
    points = np.array([kp.pt for kp in keypoints], dtype=np.float32)
    descriptors = np.asarray(descriptors, dtype=np.float32)
    if descriptors.shape[0] > MAX_FEATURES:
        order = np.argsort([-kp.response for kp in keypoints])[:MAX_FEATURES]
        points = points[order]
        descriptors = descriptors[order]
    return points, descriptors


def extract_features(
    path: str | Path,
    *,
    kind: str = DESCRIPTOR_SIFT,
    content_sha256: str | None = None,
) -> FeatureSet | None:
    """Features for [path], served from cache when the content is unchanged.

    [kind] selects the detector: :data:`DESCRIPTOR_ORB` (the primary path) or
    :data:`DESCRIPTOR_SIFT` (the fallback). Both are cached independently.
    [content_sha256], when given, keys the cache by content so the same
    photograph shares one descriptor set no matter which scratch path it was
    staged under this run.

    Returns ``None`` when the file cannot be decoded — the caller records that
    as an unusable frame rather than inventing features for it.
    """
    if cv2 is None:
        raise RuntimeError(
            "OpenCV is required for image matching; install opencv-python-headless."
        )
    file_path = Path(path)
    try:
        stat = file_path.stat()
    except OSError:
        return None
    key = _file_key(file_path, stat, kind, content_sha256)
    with _lock:
        cached = _load_cache(key)
    if cached is not None:
        _bump("hits")
        return cached
    _bump("misses")

    while True:
        event, is_owner = _begin_extraction(key)
        if is_owner:
            break
        # Single-flight (§4): another thread is extracting this exact key —
        # wait for it and read its stored result instead of duplicating the
        # decode + detect work.
        event.wait()
        with _lock:
            cached = _load_cache(key)
        if cached is not None:
            _bump("coalesced")
            return cached
        # The owner produced nothing cacheable (undecodable file); loop to
        # extract ourselves, preserving the "None means undecodable" contract.

    try:
        decoded = _decode(file_path)
        if decoded is None:
            return None
        grey, scale, (source_w, source_h) = decoded
        height, width = grey.shape[:2]

        if kind == DESCRIPTOR_ORB:
            points, descriptors = _detect_orb(grey)
        else:
            points, descriptors = _detect_sift(grey)

        if points.shape[0] == 0:
            features = _empty(kind, width, height, scale, source_w, source_h)
        else:
            features = FeatureSet(
                points=points,
                descriptors=descriptors,
                width=width,
                height=height,
                scale=scale,
                source_width=source_w,
                source_height=source_h,
                kind=kind,
            )
    finally:
        _end_extraction(key)

    with _lock:
        _store_cache(key, features)
        _evict_if_needed()
    _bump("extractions")
    return features


def extract_orb_features(
    path: str | Path, content_sha256: str | None = None
) -> FeatureSet | None:
    """ORB features — the primary detector. See :func:`extract_features`."""
    return extract_features(path, kind=DESCRIPTOR_ORB, content_sha256=content_sha256)


def extract_sift_features(
    path: str | Path, content_sha256: str | None = None
) -> FeatureSet | None:
    """SIFT features — used only where ORB could not verify a required pair."""
    return extract_features(path, kind=DESCRIPTOR_SIFT, content_sha256=content_sha256)


def footprint_overlap_fraction(
    first: FeatureSet,
    second: FeatureSet,
    *,
    angular_gap_deg: float,
    first_half_fov_deg: float,
    second_half_fov_deg: float,
) -> float:
    """Rough shared-area fraction between two frames, for pair ordering only.

    The exact figure comes from :mod:`coverage`; this cheap estimate exists so
    candidate pairs can be processed most-promising-first without projecting
    either footprint.
    """
    if first_half_fov_deg <= 0 or second_half_fov_deg <= 0:
        return 0.0
    smaller = min(first_half_fov_deg, second_half_fov_deg)
    if angular_gap_deg >= first_half_fov_deg + second_half_fov_deg:
        return 0.0
    # Linear ramp: full overlap at zero gap, none at the sum of half-FOVs.
    return max(0.0, 1.0 - angular_gap_deg / (first_half_fov_deg + second_half_fov_deg)) * (
        smaller / max(first_half_fov_deg, second_half_fov_deg)
    )


def descriptor_distance_floor() -> float:
    """Smallest plausible Lowe distance, used only to reject degenerate rows."""
    return 1e-6 if math.isfinite(1e-6) else 0.0


__all__ = [
    "CACHE_MAX_ENTRIES_DEFAULT",
    "DESCRIPTOR_ORB",
    "DESCRIPTOR_SIFT",
    "FEATURE_CACHE_VERSION",
    "FeatureSet",
    "MAX_FEATURES",
    "MATCHING_LONG_SIDE_PX",
    "ORB_FEATURES",
    "ORB_MAX_FEATURES",
    "SIFT_CONTRAST_THRESHOLD",
    "cache_metrics_snapshot",
    "clear_feature_cache",
    "descriptor_distance_floor",
    "extract_features",
    "extract_orb_features",
    "extract_sift_features",
    "footprint_overlap_fraction",
]
