"""
NutriAgent — Stage 0: Download REAL raw sources
================================================
Pulls genuine raw nutrition data from two real sources and writes them
untouched (only column-standardized) so the cleaning pipeline (stage 1)
operates on authentic data — the professor sees raw → clean end to end.

Sources:
  1. Kaggle  — "Global Food & Nutrition Database 2026" (ahsanneural)
               comprehensive_foods_usda.csv = 40,000 real USDA-derived rows
               + allergen / dietary-restriction auxiliary tables.
  2. USDA FDC API — live pull from FoodData Central (SR Legacy + Foundation).
               https://fdc.nal.usda.gov/api-guide

Outputs (datasets/00_raw/):
  00_raw_kaggle_usda.csv        — 40k comprehensive USDA rows (standardized cols)
  00_raw_kaggle_allergens.csv   — allergen flags (auxiliary, copied as-is)
  00_raw_kaggle_restrictions.csv— dietary restriction flags (auxiliary)
  00_raw_usda_api.csv           — live records pulled from USDA FDC API
  00_raw_combined.csv           — Kaggle + API merged into one raw nutrient table

Credentials (env only — never commit):
  export USDA_API_KEY=...        (https://fdc.nal.usda.gov/api-key-signup)
  export KAGGLE_API_TOKEN=KGAT_...(kaggle.com -> Settings -> Create API Token)

Run: python3 01_download_raw.py [--api-pages N]
Deps: pip install pandas kagglehub
"""

import os
import sys
import ssl
import json
import time
import shutil
import urllib.parse
import urllib.request

import pandas as pd

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # fall back to system default (curl-style certs)
    _SSL_CTX = ssl.create_default_context()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "00_raw")
os.makedirs(RAW_DIR, exist_ok=True)

# Common raw nutrient schema both sources are mapped into (values per 100g).
RAW_COLS = [
    "source", "source_id", "food_name", "food_category", "data_type",
    "calories", "protein_g", "fat_g", "carbs_g", "fiber_g", "sugar_g", "sodium_mg",
    "serving_size", "serving_unit", "health_score",
]

# USDA FDC nutrient.number -> our column (per 100g)
USDA_NUTRIENT_MAP = {
    "208": "calories",  "957": "calories",  "958": "calories",  # energy kcal variants
    "203": "protein_g",
    "204": "fat_g",
    "205": "carbs_g",
    "291": "fiber_g",
    "269": "sugar_g",   "2000": "sugar_g",                       # total sugars variants
    "307": "sodium_mg",
}


# ──────────────────────────────────────────────────────────────────
# 1. KAGGLE
# ──────────────────────────────────────────────────────────────────
def download_kaggle():
    """Download the Kaggle dataset via kagglehub, return extracted dir path."""
    if not os.environ.get("KAGGLE_API_TOKEN"):
        print("  ⚠️  KAGGLE_API_TOKEN not set — skipping Kaggle download.")
        return None
    try:
        import kagglehub
    except ImportError:
        print("  ⚠️  kagglehub not installed (pip install kagglehub) — skipping Kaggle.")
        return None

    print("  ↓ Kaggle: ahsanneural/global-food-and-nutrition-database-2026 ...")
    path = kagglehub.dataset_download("ahsanneural/global-food-and-nutrition-database-2026")
    print(f"    cached at: {path}")
    return path


def process_kaggle(src_dir):
    """Standardize the comprehensive USDA file; copy auxiliary tables as-is."""
    comp = pd.read_csv(os.path.join(src_dir, "comprehensive_foods_usda.csv"))

    df = pd.DataFrame({
        "source": "kaggle_usda_2026",
        "source_id": comp["fdc_id"],
        "food_name": comp["food_name"],
        "food_category": comp["food_category"],
        "data_type": comp["data_type"],
        "calories": comp["calories"],
        "protein_g": comp["protein_g"],
        "fat_g": comp["fat_g"],
        "carbs_g": comp["carbs_g"],
        "fiber_g": comp["fiber_g"],
        "sugar_g": comp["sugar_g"],
        "sodium_mg": comp["sodium_mg"],
        "serving_size": comp["serving_size"],
        "serving_unit": comp["serving_unit"],
        "health_score": comp["health_score"],
    })[RAW_COLS]
    df.to_csv(os.path.join(RAW_DIR, "00_raw_kaggle_usda.csv"), index=False, encoding="utf-8-sig")
    print(f"    ✓ 00_raw_kaggle_usda.csv — {len(df):,} rows")

    # Auxiliary allergen / restriction tables — kept raw for the cleaning step.
    for src_name, out_name in [
        ("foods_allergens.csv", "00_raw_kaggle_allergens.csv"),
        ("foods_dietary_restrictions.csv", "00_raw_kaggle_restrictions.csv"),
        ("foods_health_scores_allergens.csv", "00_raw_kaggle_scores_allergens.csv"),
    ]:
        sp = os.path.join(src_dir, src_name)
        if os.path.exists(sp):
            shutil.copyfile(sp, os.path.join(RAW_DIR, out_name))
            n = sum(1 for _ in open(sp, encoding="utf-8", errors="ignore")) - 1
            print(f"    ✓ {out_name} — {n:,} rows (auxiliary)")
    return df


# ──────────────────────────────────────────────────────────────────
# 2. USDA FDC API (live)
# ──────────────────────────────────────────────────────────────────
def _fdc_search(api_key, page, page_size=200, data_types=("SR Legacy", "Foundation")):
    params = {
        "api_key": api_key,
        "pageSize": page_size,
        "pageNumber": page,
        "dataType": ",".join(data_types),
    }
    url = "https://api.nal.usda.gov/fdc/v1/foods/search?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "NutriAgent/1.0"})
    with urllib.request.urlopen(req, timeout=40, context=_SSL_CTX) as r:
        return json.loads(r.read().decode("utf-8"))


def download_usda_api(pages=10):
    """Live pull from USDA FoodData Central. Returns standardized DataFrame."""
    api_key = os.environ.get("USDA_API_KEY")
    if not api_key:
        print("  ⚠️  USDA_API_KEY not set — skipping live API pull.")
        return pd.DataFrame(columns=RAW_COLS)

    print(f"  ↓ USDA FDC API: SR Legacy + Foundation, {pages} pages x 200 ...")
    rows = []
    for page in range(1, pages + 1):
        try:
            data = _fdc_search(api_key, page)
        except Exception as e:
            print(f"    ⚠️  page {page} failed ({type(e).__name__}) — stopping API pull.")
            break
        foods = data.get("foods", [])
        if not foods:
            break
        for fd in foods:
            rec = {c: None for c in RAW_COLS}
            rec["source"] = "usda_fdc_api"
            rec["source_id"] = fd.get("fdcId")
            rec["food_name"] = fd.get("description")
            rec["food_category"] = fd.get("foodCategory")
            rec["data_type"] = fd.get("dataType")
            for n in fd.get("foodNutrients", []):
                num = str(n.get("nutrientNumber") or n.get("number") or "")
                col = USDA_NUTRIENT_MAP.get(num)
                if col and rec.get(col) is None:
                    rec[col] = n.get("value")
            rows.append(rec)
        print(f"    page {page}/{pages} — {len(foods)} foods (total {len(rows):,})")
        time.sleep(0.4)  # be polite to the API

    df = pd.DataFrame(rows, columns=RAW_COLS)
    df.to_csv(os.path.join(RAW_DIR, "00_raw_usda_api.csv"), index=False, encoding="utf-8-sig")
    print(f"    ✓ 00_raw_usda_api.csv — {len(df):,} rows")
    return df


# ──────────────────────────────────────────────────────────────────
def main():
    pages = 10
    if "--api-pages" in sys.argv:
        pages = int(sys.argv[sys.argv.index("--api-pages") + 1])

    print("🚀 Stage 0 — Download REAL raw sources")
    print("=" * 55)

    frames = []

    src_dir = download_kaggle()
    if src_dir:
        frames.append(process_kaggle(src_dir))

    api_df = download_usda_api(pages=pages)
    if len(api_df):
        frames.append(api_df)

    if not frames:
        print("\n❌ No sources downloaded. Set USDA_API_KEY and/or KAGGLE_API_TOKEN.")
        sys.exit(1)

    combined = pd.concat(frames, ignore_index=True)[RAW_COLS]
    combined.to_csv(os.path.join(RAW_DIR, "00_raw_combined.csv"), index=False, encoding="utf-8-sig")

    print("=" * 55)
    print(f"✅ Raw downloaded → {RAW_DIR}/")
    print(f"   00_raw_combined.csv — {len(combined):,} total raw rows")
    print("\nNext: python3 02_clean_pipeline.py")


if __name__ == "__main__":
    main()
