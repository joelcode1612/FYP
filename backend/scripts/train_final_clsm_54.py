#!/usr/bin/env python3
"""Train/export the final four 54-feature Category-Specific Location Suitability Models.

This script deliberately imports the ORIGINAL research implementation
(``ml_reference/four_category_pu_2026_12/train_four_pu.py``) and uses its
``read``, ``train`` and ``metrics`` functions unchanged. The only difference
from the archived experiment is the forced selection of the best-performing
54-feature configuration for every category, as required by the migration:

    Restaurant                 ExtraTrees_54
    Cafe / Coffee              Logistic_54
    Bakery / Dessert / Beverage HistGB_54
    Fast Food / Takeaway       HistGB_54

The experimental package is left intact; the final artefacts are written into
``ml_reference/four_category_pu_2026_12/models`` so the runtime loader keeps
one authoritative location. Run from the repository root with the backend
virtualenv:

    .venv/Scripts/python.exe scripts/train_final_clsm_54.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import joblib
import numpy as np
from sklearn.model_selection import GroupShuffleSplit, LeaveOneGroupOut

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ml_reference" / "four_category_pu_2026_12"
sys.path.insert(0, str(PKG))
import train_four_pu as research  # noqa: E402 - original implementation, unchanged

FORCED = {
    "Restaurant": "ExtraTrees_54",
    "Cafe / Coffee": "Logistic_54",
    "Bakery / Dessert / Beverage": "HistGB_54",
    "Fast Food / Takeaway": "HistGB_54",
}
SEVEN = (
    "office_residential_supply_ratio_500m",
    "poi_diversity_index_500m",
    "pedestrian_activity_proxy_500m",
    "median_household_income_state_rm",
    "mean_household_expenditure_state_rm",
    "state_gini_coefficient",
    "state_poverty_rate_pct",
)
ARTIFACT_NAMES = {
    "Restaurant": "SiteWise_Restaurant_PU_RESEARCH_ONLY.joblib",
    "Cafe / Coffee": "SiteWise_Cafe_Coffee_PU_RESEARCH_ONLY.joblib",
    "Bakery / Dessert / Beverage": "SiteWise_Bakery_Dessert_Beverage_PU_RESEARCH_ONLY.joblib",
    "Fast Food / Takeaway": "SiteWise_Fast_Food_Takeaway_PU_RESEARCH_ONLY.joblib",
}


def _subset(indices, pu, cat, category):
    """Original category selection: this category's P plus ALL U."""
    return indices[(pu[indices] == "U") | ((pu[indices] == "P") & (cat[indices] == category))]


def _evaluate(category, kind, nfeat, x, pu, cat, state, rows, splits, loso):
    """Reproduce the original geographic-grid and leave-one-state-out protocols."""
    results = []
    for protocol, folds in (
        ("geographic_grid", splits),
        ("leave_one_state_out", loso),
    ):
        for fi, (all_train, all_test) in enumerate(folds, 1):
            tr = _subset(all_train, pu, cat, category)
            te = _subset(all_test, pu, cat, category)
            y_train = (pu[tr] == "P").astype(int)
            y_test = (pu[te] == "P").astype(int)
            assert len(set(y_train)) == len(set(y_test)) == 2
            assert not (set(tr) & set(te))
            model = research.train(kind, x[tr, :nfeat], y_train)
            score = model.predict_proba(x[te, :nfeat])[:, 1]
            results.append(
                {
                    "category": category,
                    "config": f"{kind}_{nfeat}",
                    "model": kind,
                    "features": nfeat,
                    "protocol": protocol,
                    "fold": fi,
                    "train_p": int(sum(y_train)),
                    "train_u": int(sum(y_train == 0)),
                    "test_state": ";".join(sorted(set(state[te]))),
                    **research.metrics(y_test, score),
                }
            )
    return results


def main() -> None:
    csv_path = PKG / "SiteWise_FNB_Category_61_1796.csv"
    card = json.loads((PKG / "DATA_CARD.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    if digest != card["sha256"]:
        raise SystemExit(f"Dataset checksum mismatch: {digest} != {card['sha256']}")

    rows, names, x, pu, cat, state, groups = research.read(csv_path)
    if tuple(names[:54]) != tuple(card["feature_columns"][:54]):
        raise SystemExit("54-feature order disagrees with DATA_CARD.json")
    if tuple(names[54:]) != SEVEN:
        raise SystemExit("The seven undocumented features are not columns 55-61")

    splits = list(
        GroupShuffleSplit(n_splits=4, test_size=0.25, random_state=research.SEED).split(
            x, pu, groups
        )
    )
    loso = list(LeaveOneGroupOut().split(x, pu, state))

    all_results = []
    selections = []
    final_models = {}
    u_idx = np.flatnonzero(pu == "U")
    fixtures_all: dict[str, dict[str, float]] = {}
    for category in research.CATS:
        kind, nfeat = research.CONFIGS[FORCED[category]]
        if nfeat != 54:
            raise SystemExit(f"{FORCED[category]} is not a 54-feature configuration")
        results = _evaluate(category, kind, nfeat, x, pu, cat, state, rows, splits, loso)
        all_results.extend(results)
        grid = [r for r in results if r["protocol"] == "geographic_grid"]
        loso_rows = [r for r in results if r["protocol"] == "leave_one_state_out"]
        grid_auc = float(np.mean([r["proxy_auc"] for r in grid]))
        grid_ap = float(np.mean([r["proxy_average_precision"] for r in grid]))
        selections.append(
            {
                "category": category,
                "config": FORCED[category],
                "features": 54,
                "grid_proxy_auc": grid_auc,
                "grid_proxy_ap": grid_ap,
                "loso_proxy_auc": float(np.mean([r["proxy_auc"] for r in loso_rows])),
            }
        )

        ix = np.flatnonzero((pu == "U") | ((pu == "P") & (cat == category)))
        y = (pu[ix] == "P").astype(int)
        model = research.train(kind, x[ix, :nfeat], y)
        final_models[category] = model

        path = PKG / "models" / ARTIFACT_NAMES[category]
        if category == "Bakery / Dessert / Beverage" and path.is_file():
            archived = joblib.load(path)
            archived_model = archived["model"]
            if list(archived.get("feature_names") or []) == list(names[:54]):
                old = archived_model.predict_proba(x[:, :54])[:, 1]
                new = model.predict_proba(x[:, :54])[:, 1]
                max_diff = float(np.max(np.abs(old - new)))
                if max_diff <= 1e-10:
                    print("BAKERY_REUSED identical predictions; max diff", max_diff)
                    final_models[category] = archived_model
                    model = archived_model
                else:
                    print("BAKERY_RETRAINED; max diff", max_diff)
        payload = {
            "type": "SiteWise category-specific PU research (final 54-feature)",
            "classes": research.CATS,
            "selected": selections[-1:],
            "counts": {
                category: {"P": int(sum(y)), "U": int(sum(y == 0))}
            },
            "warning": research.artifact_warning if hasattr(research, "artifact_warning") else (
                "U is unlabelled, NOT a negative outcome. P-vs-U proxy scores do "
                "NOT predict commercial success. NOT APPROVED FOR PRODUCTION."
            ),
            "category": category,
            "model": model,
            "feature_names": list(names[:54]),
            "config": FORCED[category],
            "training_dataset_sha256": digest,
        }
        joblib.dump(payload, path, compress=3)
        category_fixtures: dict[str, float] = {}
        subject_ids = np.array([r["subject_id"] for r in rows])
        for sid in ("MD-00510",):
            hit = np.flatnonzero(subject_ids == sid)
            if len(hit):
                category_fixtures[sid] = float(
                    model.predict_proba(x[hit[0] : hit[0] + 1, :54])[:, 1][0]
                )
        fixtures_all[category] = category_fixtures
        print(
            "FINAL",
            category,
            FORCED[category],
            "grid_auc",
            round(grid_auc, 10),
            "loso_auc",
            round(float(np.mean([r["proxy_auc"] for r in loso_rows])), 10),
            "counts",
            payload["counts"],
            "fixtures",
            category_fixtures,
            flush=True,
        )

    combined = {
        "type": "SiteWise four category PU (final 54-feature)",
        "classes": research.CATS,
        "feature_lists": {c: list(names[:54]) for c in research.CATS},
        "models": final_models,
        "selected": selections,
        "counts": {
            c: {"P": 327 if c == "Restaurant" else (253 if c == "Cafe / Coffee" else (183 if c.startswith("Bakery") else 117)), "U": 916}
            for c in research.CATS
        },
        "warning": "U is unlabelled, NOT a negative outcome. P-vs-U proxy scores do NOT predict commercial success.",
    }
    joblib.dump(combined, PKG / "SiteWise_Four_Category_PU_FINAL_54.joblib", compress=3)

    out = {
        "dataset_sha256": digest,
        "seed": research.SEED,
        "feature_count": 54,
        "feature_order": list(names[:54]),
        "excluded_features": list(SEVEN),
        "selected": selections,
        "mean_grid_proxy_auc": float(np.mean([s["grid_proxy_auc"] for s in selections])),
        "grid_folds": [r for r in all_results if r["protocol"] == "geographic_grid"],
        "leave_one_state_out": [r for r in all_results if r["protocol"] == "leave_one_state_out"],
        "prediction_fixtures": fixtures_all,
        "note": (
            "Reproduced development evaluation (P-vs-U proxy ROC-AUC), not "
            "business-category accuracy or business-success probability."
        ),
    }
    (PKG / "FINAL_54_EVALUATION.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8"
    )
    print("WROTE", PKG / "FINAL_54_EVALUATION.json", flush=True)


if __name__ == "__main__":
    main()
