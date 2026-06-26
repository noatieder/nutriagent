"""
NutriAgent — Stage 1: Cleaning pipeline (REAL raw → clean → curated 116)
=======================================================================
Operates on the genuine raw data produced by 01_download_raw.py and walks
it through every preprocessing step, writing a CSV snapshot after each stage
so the professor can trace raw → clean end to end.

Funnel:
  S0 raw (41.6k)
  S1 standardize names
  S2 drop rows missing core macros (calories/protein/fat/carbs)
  S3 impute fiber/sugar nulls -> 0 (USDA: unmeasured = 0)
  S4 validity filter (physical per-100g bounds, no negatives)
  S5 deduplicate by normalized food name (keep most complete row)
  S6 DBSCAN outlier flagging on standardized nutrients
  S7 MinMax normalization (0-1) on 6 features
  S8 curated 116 selection + provenance link back to raw USDA source

Outputs (datasets/01_clean/):
  01_s2_core_complete.csv     02_s4_valid.csv        03_s5_deduped.csv
  04_s6_outliers_flagged.csv  05_s7_normalized.csv   06_curated_116.csv
  07_curated_provenance.csv   08_pipeline_summary.csv

Run: python3 02_clean_pipeline.py   (after 01_download_raw.py)
Deps: pip install pandas scikit-learn
"""

import os
import re
from difflib import SequenceMatcher

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import MinMaxScaler, StandardScaler

from food_db import FOOD_DATABASE, CLUSTER_NAMES  # canonical curated DB

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "00_raw")
CLEAN_DIR = os.path.join(BASE_DIR, "01_clean")
os.makedirs(CLEAN_DIR, exist_ok=True)

FEATURES = ["calories", "protein_g", "fat_g", "carbs_g", "fiber_g", "sugar_g"]
CORE = ["calories", "protein_g", "fat_g", "carbs_g"]  # must be present

# Physical plausibility bounds per 100g (anything outside = data error).
BOUNDS = {
    "calories": (0, 900), "protein_g": (0, 100), "fat_g": (0, 100),
    "carbs_g": (0, 100), "fiber_g": (0, 100), "sugar_g": (0, 100),
}

_summary = []


def _norm_name(s):
    """Normalize a food name for matching/dedup."""
    s = str(s).lower().strip()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _log(stage, df_in, df_out, action):
    removed = len(df_in) - len(df_out)
    _summary.append({
        "stage": stage, "rows_in": len(df_in), "rows_out": len(df_out),
        "removed": removed, "action": action,
    })
    print(f"  {stage:<6} {len(df_in):>7,} -> {len(df_out):>7,}  (-{removed:,})  {action}")


def _write(df, name):
    df.to_csv(os.path.join(CLEAN_DIR, name), index=False, encoding="utf-8-sig")


# ──────────────────────────────────────────────────────────────────
def run():
    print("🧹 Stage 1 — Cleaning pipeline (real raw → clean → curated)")
    print("=" * 62)

    raw = pd.read_csv(os.path.join(RAW_DIR, "00_raw_combined.csv"))
    print(f"  S0     {len(raw):>7,}            raw input (00_raw_combined.csv)")
    _summary.append({"stage": "S0", "rows_in": len(raw), "rows_out": len(raw),
                     "removed": 0, "action": "Raw combined (Kaggle USDA 40k + USDA FDC API live)"})
    df = raw.copy()

    # S1 — standardize names
    before = df.copy()
    df["food_name"] = df["food_name"].astype(str).str.strip()
    df["name_norm"] = df["food_name"].map(_norm_name)
    df = df[df["name_norm"].str.len() > 1]
    _log("S1", before, df, "Standardize/trim names, drop blank names")

    # S2 — drop rows missing any core macro
    before = df.copy()
    df = df.dropna(subset=CORE)
    _write(df, "01_s2_core_complete.csv")
    _log("S2", before, df, "Drop rows missing core macros (cal/protein/fat/carbs)")

    # S3 — impute optional nutrients (fiber/sugar) -> 0
    before = df.copy()
    for c in ["fiber_g", "sugar_g"]:
        df[c] = df[c].fillna(0)
    _log("S3", before, df, "Impute null fiber/sugar -> 0 (USDA unmeasured)")

    # S4 — validity bounds (drop physically impossible values)
    before = df.copy()
    mask = pd.Series(True, index=df.index)
    for c, (lo, hi) in BOUNDS.items():
        mask &= df[c].between(lo, hi)
    df = df[mask]
    _write(df, "02_s4_valid.csv")
    _log("S4", before, df, "Validity filter: per-100g physical bounds, no negatives")

    # S5 — dedup by normalized name (keep most complete = fewest synthetic zeros)
    before = df.copy()
    df["_completeness"] = (df[FEATURES] > 0).sum(axis=1)
    df = (df.sort_values("_completeness", ascending=False)
            .drop_duplicates(subset="name_norm", keep="first")
            .drop(columns="_completeness")
            .sort_values("food_name")
            .reset_index(drop=True))
    _write(df, "03_s5_deduped.csv")
    _log("S5", before, df, "Deduplicate by normalized name (keep most complete)")

    # S6 — DBSCAN outlier flagging on standardized features
    before = df.copy()
    X = StandardScaler().fit_transform(df[FEATURES].values)
    labels = DBSCAN(eps=1.5, min_samples=8).fit_predict(X)
    df["dbscan_label"] = labels
    df["is_outlier"] = labels == -1
    _write(df, "04_s6_outliers_flagged.csv")
    n_out = int(df["is_outlier"].sum())
    _log("S6", before, df, f"DBSCAN flag outliers (eps=1.5, min_samples=8): {n_out} flagged")

    # S7 — MinMax normalization on clean inliers
    clean = df[~df["is_outlier"]].copy()
    norm = MinMaxScaler().fit_transform(clean[FEATURES].values)
    for i, c in enumerate(FEATURES):
        clean[f"{c}_norm"] = norm[:, i].round(4)
    _write(clean, "05_s7_normalized.csv")
    _log("S7", df, clean, "MinMax normalize 6 features on inliers (0-1)")

    # S8 — curated 116 + provenance back to the cleaned raw USDA records
    curated = pd.DataFrame(FOOD_DATABASE)
    curated["cluster_name"] = curated["cluster"].map(CLUSTER_NAMES)
    _write(curated, "06_curated_116.csv")

    provenance = _link_provenance(curated, clean)
    _write(provenance, "07_curated_provenance.csv")
    matched = int((provenance["match_score"] >= 0.6).sum())
    _summary.append({"stage": "S8", "rows_in": len(clean), "rows_out": len(curated),
                     "removed": len(clean) - len(curated),
                     "action": f"Curated 116 final selection; {matched}/{len(curated)} linked to a cleaned USDA source (score>=0.6)"})
    print(f"  S8     {len(clean):>7,} -> {len(curated):>7,}            "
          f"Curated 116 ({matched} provenance-linked to raw USDA)")

    # Pipeline summary funnel
    summ = pd.DataFrame(_summary)
    _write(summ, "08_pipeline_summary.csv")

    print("=" * 62)
    print(f"✅ Clean pipeline complete → {CLEAN_DIR}/")
    print(f"   Funnel: {len(raw):,} raw  →  {len(clean):,} clean inliers  →  {len(curated)} curated")


def _link_provenance(curated, clean):
    """Best-match each curated item to a cleaned generic USDA record by name.

    Restricted to SR Legacy / Foundation (generic whole foods); Branded
    products are excluded so curated items map to real reference foods, not
    look-alike packaged goods (e.g. 'watermelon' not 'WATERMELON candy bar').
    """
    generic = clean[clean["data_type"].isin(["SR Legacy", "Foundation"])]
    clean_names = generic[["source", "source_id", "food_name", "name_norm"] + FEATURES].copy()
    clean_lookup = list(zip(clean_names["name_norm"], clean_names.index))

    # Per-feature scale for nutrient-distance normalization (curated col names).
    cur_map = {"calories": "calories", "protein_g": "protein", "fat_g": "fat",
               "carbs_g": "carbs", "fiber_g": "fiber", "sugar_g": "sugar"}
    scale = {f: max(float(curated[cur_map[f]].max()), 1.0) for f in FEATURES}

    rows = []
    for _, item in curated.iterrows():
        target = _norm_name(item["name_en"])
        t_tokens = set(target.split())
        best_idx, best_score = None, 0.0
        for nm, idx in clean_lookup:
            # token overlap gate keeps the O(n) scan cheap and relevant
            if not t_tokens & set(nm.split()):
                continue
            name_score = SequenceMatcher(None, target, nm).ratio()
            # nutrient agreement: 1 - mean normalized per-feature gap
            cand = clean_names.loc[idx]
            gaps = [min(abs(float(cand[f]) - float(item[cur_map[f]])) / scale[f], 1.0)
                    for f in FEATURES]
            nutri_score = 1.0 - (sum(gaps) / len(gaps))
            score = 0.6 * name_score + 0.4 * nutri_score
            if score > best_score:
                best_score, best_idx = score, idx

        rec = {
            "curated_id": item["id"],
            "curated_name_en": item["name_en"],
            "curated_name_he": item["name_he"],
            "curated_calories": item["calories"],
            "match_score": round(best_score, 3),
        }
        if best_idx is not None and best_score >= 0.6:
            src = clean_names.loc[best_idx]
            rec.update({
                "matched_source": src["source"],
                "matched_source_id": src["source_id"],
                "matched_raw_name": src["food_name"],
                "raw_calories": src["calories"],
            })
        else:
            rec.update({"matched_source": "", "matched_source_id": "",
                        "matched_raw_name": "(no confident match — chef-authored)",
                        "raw_calories": ""})
        rows.append(rec)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    run()
