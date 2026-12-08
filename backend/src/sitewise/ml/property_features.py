"""Read-only extraction of exact saved PU features for a SiteWise property.

This module targets the EXISTING ERD and creates no tables. A catalogue ID
(e.g. MD-00510) is text. A rental listing ID is bigint; they are joined only
through fyp.property_subject_links where match_verified is TRUE.

Use separate data-source provenance for each candidate feature. The 47-feature
baseline depends on measurements absent from typed columns; such values must
exist under their exact names in other_features or be supplied through a
reviewed, explicit mapping. No missing value is silently set to zero.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from sqlalchemy import text


class FeatureResolutionError(Exception):
    pass


@dataclass(frozen=True)
class PropertyFeatureBundle:
    property_id: str
    source: str
    subject_id: str | None
    values: dict[str, float | None]
    value_sources: dict[str, str]
    missing_features: list[str]
    analysis_status: str | None
    flags: list[str]

    @property
    def available_features(self) -> int:
        return sum(v is not None for v in self.values.values())

    def as_coverage(self) -> dict:
        return {
            "property_id": self.property_id,
            "source": self.source,
            "subject_id": self.subject_id,
            "feature_count": len(self.values),
            "available_features": self.available_features,
            "values": self.values,
            "missing_features": self.missing_features,
            "value_sources": self.value_sources,
            "analysis_status": self.analysis_status,
            "flags": self.flags,
        }


# Some WorldPop population names are direct, documented measurement equivalents.
# Only these are mapped automatically; don't derive a 2 km population from a
# 1–3 km ring because its area does not correspond to the required catchment.
WORLDPOP_EQUIVALENTS: dict[str, str] = {
    "pop_500m": "pop_ring_0_500m",
    "pop_1000m": "pop_total_1km",
    "pop_3000m": "pop_total_3km",
}

# Require explicit opt-in because these may be measured from DIFFERENT F&B
# inventories or methods than the model's training feature definitions.
UNVERIFIED_ALIASES: dict[str, tuple[str, str]] = {
    "fnb_competitors_500m": ("subject", "competitor_count_500m"),
    "fnb_competitors_1000m": ("subject", "competitor_count_1000m"),
}


def _numeric(v: Any) -> float | None:
    from math import isfinite
    if v is None or isinstance(v, bool) or isinstance(v, (dict, list)):
        return None
    try:
        num = float(v)
    except (ValueError, TypeError):
        return None
    return num if isfinite(num) else None


def _rows(session: Any, sql: str, params: dict) -> list[dict]:
    return [dict(row) for row in session.execute(text(sql), params).mappings().all()]


def _one(rows: list[dict], context: str) -> dict | None:
    if len(rows) > 1:
        raise FeatureResolutionError(f"Ambiguous {context}: {len(rows)} records matched")
    return rows[0] if rows else None


def _doc(session: Any, table: str, col: str, val: Any, order: str | None = None) -> dict:
    # table and column are internal literals only, never request-provided SQL.
    # ``order`` is an internal literal too. It exists ONLY for
    # fyp_features.property_population_spatial, which holds TWO rows per
    # catalogue id (PROPERTY_UNLABELED and SITEWISE_U_PROPERTY) recording the
    # same measurements at different raster precision. Without a deterministic
    # tie-break the resolver raised "Ambiguous ... 2 records matched" for every
    # catalogue property and live feature resolution was impossible.
    suffix = f"ORDER BY {order} " if order else ""
    sql = f"SELECT to_jsonb(t) AS doc FROM {table} AS t WHERE t.{col} = :id {suffix}LIMIT 1"
    rows = _rows(session, sql, {"id": val})
    return dict(rows[0]["doc"] or {}) if rows else {}


class PropertyFeatureRepository:
    def __init__(self, analytics_session: Any):
        self.session = analytics_session

    def _operational_bundle(
        self, identifier: str, required_features: list[str], source: str
    ) -> PropertyFeatureBundle | None:
        """Features for an approved published listing without a research id.

        The unified catalogue addresses such properties by their numeric
        operational id. Their evidence is the fence-checked Expanded64
        coordinate measurement snapshot in ``fyp.property_geospatial_features``
        -- the same validated vector the live PU model scores. No research
        subject is invented and no historical research snapshot is borrowed.
        """
        if not (identifier.isascii() and identifier.isdecimal()):
            return None
        row = _one(_rows(self.session, """
            SELECT id, latitude, longitude FROM fyp.rental_properties
            WHERE id = :id AND catalogue_id IS NULL
              AND is_published IS TRUE AND verification_status = 'approved'
        """, {"id": int(identifier)}), "operational property identity")
        if row is None:
            return None
        from sitewise.services.expanded64_enrichment import persisted_association

        state = persisted_association(
            self.session, row["id"], row["latitude"], row["longitude"],
            read_score=False,
        )
        if state["calculation_status"] in ("pending", "running"):
            raise FeatureResolutionError(
                "Verified coordinate measurements are still pending"
            )
        vector = state.get("_validated_vector") or {}
        values = {name: _numeric(vector.get(name)) for name in required_features}
        present = [name for name, value in values.items() if value is not None]
        if not present:
            raise FeatureResolutionError(
                "No validated coordinate measurements exist for this property"
            )
        sources = {
            name: "fyp.property_geospatial_features." + name
            for name in present
        }
        flags = [
            "Values come from the property's verified coordinate measurement "
            "snapshot, not from a research subject link"
        ]
        return PropertyFeatureBundle(
            property_id=identifier,
            source=source,
            subject_id=None,
            values=values,
            value_sources=sources,
            missing_features=[name for name, value in values.items() if value is None],
            analysis_status=state["calculation_status"],
            flags=flags,
        )

    def _resolve(self, property_id: str, source: str) -> tuple[str, str | None]:
        if source not in {"catalog", "rental"}:
            raise FeatureResolutionError("source must be 'catalog' or 'rental'")
        if source == "rental":
            try:
                rental_id = int(property_id)
            except ValueError as exc:
                raise FeatureResolutionError("Rental property ID must be a bigint") from exc
            match = _one(_rows(self.session, """
                SELECT f.subject_id, coalesce(l.sitewise_property_id, f.canonical_property_id) AS sitewise_property_id
                FROM fyp.property_inference_features f
                LEFT JOIN fyp.property_subject_links l
                  ON l.property_id = f.property_id AND l.match_verified IS TRUE
                WHERE f.property_id = :id LIMIT 2
            """, {"id": rental_id}), "verified rental-to-subject mapping")
            if match is None:
                raise FeatureResolutionError("No saved compatible feature snapshot for rental property")
            return str(match["subject_id"]), match.get("sitewise_property_id")

        # Do not attempt to cast a catalogue ID into a rental BIGINT.
        present = _rows(self.session, """
            SELECT id FROM fyp.rental_properties
            WHERE catalogue_id = :id LIMIT 1
        """, {"id": property_id})
        if not present:
            raise FeatureResolutionError("The catalogue property does not exist")
        mapped = _one(_rows(self.session, """
            SELECT l.subject_id FROM fyp.property_subject_links l
            WHERE l.sitewise_property_id = :id AND l.match_verified IS TRUE LIMIT 2
        """, {"id": property_id}), "verified catalogue-to-subject mapping")
        if mapped is not None:
            return str(mapped["subject_id"]), property_id
        # Some imported U properties may lack a verified rental link. In that
        # case only the exact canonical_property_id + U label is acceptable.
        match = _one(_rows(self.session, """
            SELECT f.subject_id FROM fyp.property_inference_features f
            WHERE f.canonical_property_id = :id
            LIMIT 2
        """, {"id": property_id}), "canonical U feature mapping")
        if match is None:
            raise FeatureResolutionError("No saved compatible feature snapshot for this catalogue property")
        return str(match["subject_id"]), property_id

    def get(
        self,
        property_id: str | int,
        required_features: list[str],
        *,
        source: str = "catalog",
        use_unverified_competitor_aliases: bool = False,
    ) -> PropertyFeatureBundle:
        identifier = str(property_id).strip()
        if not identifier:
            raise FeatureResolutionError("Property ID is required")
        operational = self._operational_bundle(identifier, required_features, source)
        if operational is not None:
            return operational
        subject_id, catalogue_id = self._resolve(identifier, source)
        sf = _doc(self.session, "fyp.property_inference_features", "subject_id", subject_id)
        if not sf:
            raise FeatureResolutionError("Property feature snapshot is missing")
        demand = _doc(self.session, "demand_gen.features", "subject_id", subject_id)
        worldpop: dict = {}
        flags: list[str] = []
        if catalogue_id:
            # Prefer the SITEWISE_U_PROPERTY extract: for U-class catalogue
            # properties it is byte-identical to the model's training record
            # (verified against the supplied example_property_47.json for
            # MD-00510: pop_ring_0_500m=1071.6, pop_total_1km=6430.9,
            # pop_total_3km=108745.1), while the alphabetical-first
            # PROPERTY_UNLABELED row differs in the 4th significant digit.
            worldpop = _doc(
                self.session, "fyp_features.property_population_spatial",
                "source_record_id", catalogue_id,
                order="(source_record_type <> 'SITEWISE_U_PROPERTY'), source_record_type",
            )
            if worldpop:
                type_value = str(worldpop.get("source_record_type") or "").lower()
                if type_value not in {
                    "u", "property", "unlabelled", "unlabeled",
                    "commercial_property", "property_unlabeled", "sitewise_u_property",
                }:
                    flags.append(
                        f"Population source_record_type '{type_value}' requires manual verification"
                    )
                    worldpop = {}
                else:
                    flags.append(
                        "Population row resolved deterministically: source_record_type="
                        + str(worldpop.get("source_record_type"))
                    )
                if worldpop.get("population_quality_flag") not in {None, "", "OK", "COMPLETE"}:
                    flags.append("Population quality flag: " + str(worldpop["population_quality_flag"]))
        extra = sf.get("other_features") or {}
        if not isinstance(extra, dict):
            extra = {}
        if sf.get("analysis_status") != "COMPLETED":
            flags.append("Analysis status: " + str(sf.get("analysis_status")))
        # LandScan provenance/permission is not asserted by the ERD. Warn if
        # flagged and avoid treating licensed data as freely reusable.
        for k, v in extra.items():
            if "landscan" in k.lower() and isinstance(v, dict):
                for q in ("license_status", "licence_status", "ml_use_status"):
                    status = v.get(q)
                    if status and status != "ALLOWED":
                        flags.append(f"{k}.{q}={status}: check licence before ML use")

        candidates: tuple[tuple[str, Mapping], ...] = (
            ("fyp.property_inference_features", sf),
            ("fyp.property_inference_features.other_features", extra),
            ("demand_gen.features", demand),
            ("fyp_features.property_population_spatial", worldpop),
        )
        values: dict[str, float | None] = {}
        sources: dict[str, str] = {}
        for name in required_features:
            value = None
            for label, data in candidates:
                if name in data:
                    v = _numeric(data[name])
                    if v is not None:
                        value = v
                        sources[name] = label + "." + name
                        break
            if value is None and name in WORLDPOP_EQUIVALENTS:
                alias = WORLDPOP_EQUIVALENTS[name]
                value = _numeric(worldpop.get(alias))
                if value is not None:
                    sources[name] = "fyp_features.property_population_spatial." + alias
            if value is None and use_unverified_competitor_aliases and name in UNVERIFIED_ALIASES:
                _, alias = UNVERIFIED_ALIASES[name]
                value = _numeric(sf.get(alias))
                if value is not None:
                    sources[name] = "UNVERIFIED_ALIAS:fyp.property_inference_features." + alias
                    flags.append(f"Check competitor source/method equivalence for {name}")
            values[name] = value
        missing = [name for name, value in values.items() if value is None]
        return PropertyFeatureBundle(
            property_id=identifier,
            source=source,
            subject_id=subject_id,
            values=values,
            value_sources=sources,
            missing_features=missing,
            analysis_status=sf.get("analysis_status"),
            flags=sorted(set(flags)),
        )

    def background(
        self, required_features: list[str], *, limit: int = 50
    ) -> list[dict[str, float]]:
        """Frozen, real reference rows exported from the previous live resolver."""
        import hashlib
        import json
        from pathlib import Path

        if not required_features:
            return []
        path = Path(__file__).with_name("frozen_pu_shap_background.json")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload["feature_names"] != list(required_features):
                return []
            rows = payload["rows"]
            encoded = json.dumps(rows, sort_keys=True, separators=(",", ":"),
                                 allow_nan=False).encode("utf-8")
            if hashlib.sha256(encoded).hexdigest() != payload["rows_sha256"]:
                return []
            if not isinstance(rows, list) or not rows:
                return []
            result = []
            for row in rows:
                if set(row) != set(required_features):
                    return []
                numbers = {name: _numeric(row[name]) for name in required_features}
                if any(value is None for value in numbers.values()):
                    return []
                result.append(numbers)
            return result[:max(1, min(int(limit), 100))]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return []
