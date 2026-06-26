# NutriAgent — Data Pipeline (raw → user interface)

תיעוד מלא של מסלול הדאטא: ממקורות גולמיים אמיתיים, דרך ניקוי וניתוח, ועד למסד הנתונים שמשמש את הצ'אטבוט בממשק.

This folder holds the **complete, reproducible** journey of the nutrition data — from real raw sources to the curated database the chatbot serves at runtime. Every stage writes a CSV so the transformation is auditable end to end.

---

## 0. The big picture

```
 REAL RAW SOURCES                CLEANING (8 steps)            ANALYSIS              RUNTIME / UI
┌──────────────────┐          ┌────────────────────┐      ┌──────────────┐      ┌──────────────┐
│ Kaggle USDA 40k  │  ─────▶  │ standardize        │      │ K-Means K=4  │      │ chatbot.js   │
│ USDA FDC API 1.6k│          │ drop missing core  │ ───▶ │ similarity   │ ───▶ │ meal planner │ ─▶ index.html
│ (live, real key) │          │ validity bounds    │      │ BMI charts   │      │ food swaps   │      (browser)
└──────────────────┘          │ dedup → DBSCAN     │      └──────────────┘      └──────────────┘
   00_raw/                     │ MinMax normalize   │       02_analysis/          food_db.py
                               └────────────────────┘
                                  01_clean/
```

**Funnel (real numbers):**

| Step | Rows in | Rows out | Removed | What |
|------|--------:|---------:|--------:|------|
| S0 raw combined            | — | 41,600 | — | Kaggle USDA 40k + USDA FDC API live 1.6k |
| S1 standardize names       | 41,600 | 41,598 | 2 | trim, drop blank names |
| S2 drop missing core macros| 41,598 | 40,588 | 1,010 | require calories/protein/fat/carbs |
| S3 impute fiber/sugar → 0  | 40,588 | 40,588 | 0 | USDA: unmeasured = 0 |
| S4 validity bounds         | 40,588 | 39,056 | 1,532 | per-100g physical limits, no negatives |
| S5 deduplicate by name     | 39,056 | 28,565 | 10,491 | keep most-complete row |
| S6 DBSCAN outlier flag      | 28,565 | 28,565 | 0 | 68 flagged (`eps=1.5, min_samples=8`) |
| S7 MinMax normalize        | 28,565 | 28,497 | 68 | drop outliers, scale 6 features 0–1 |
| S8 curated selection       | 28,497 | **116** | — | final chatbot DB; **108/116** linked to a real USDA source |

---

## 1. Folder layout

```
datasets/
├── README.md                  ← this file
├── food_db.py                 ← CANONICAL curated 116-item DB (single source of truth)
│
├── 01_download_raw.py         ← Stage 0: download REAL raw  →  00_raw/
├── 02_clean_pipeline.py       ← Stage 1: clean & curate     →  01_clean/
├── 03_generate_analysis.py    ← Stage 2: clustering/similarity → 02_analysis/
│
├── 00_raw/                    (git-ignored — large, regenerable)
│   ├── 00_raw_kaggle_usda.csv          40,000 real USDA rows (Kaggle)
│   ├── 00_raw_kaggle_allergens.csv     allergen flags (auxiliary)
│   ├── 00_raw_kaggle_restrictions.csv  dietary restriction flags
│   ├── 00_raw_kaggle_scores_allergens.csv  Nutri/NOVA + allergens
│   ├── 00_raw_usda_api.csv             1,600 live USDA FDC API records
│   └── 00_raw_combined.csv             41,600 merged raw rows
│
├── 01_clean/                  (big intermediates git-ignored; proof artifacts kept)
│   ├── 01_s2_core_complete.csv   02_s4_valid.csv   03_s5_deduped.csv
│   ├── 04_s6_outliers_flagged.csv   05_s7_normalized.csv      [ignored]
│   ├── 06_curated_116.csv          ← final curated DB         [kept]
│   ├── 07_curated_provenance.csv   ← each curated item ↔ real USDA source [kept]
│   └── 08_pipeline_summary.csv     ← the funnel table above   [kept]
│
└── 02_analysis/               submission / analysis datasets (tracked)
    ├── 01_food_database_full_{raw,normalized,pipeline}.csv
    ├── 02_food_database_chatbot.csv      the 116 DB as a flat table
    ├── 03_kmeans_{centroids,statistics,members}.csv
    ├── 04_similarity_{all_comparisons,top_swaps,methodology}.csv
    ├── 05_bmi_adult_reference.csv         WHO adult BMI categories + calorie scaling (16+)
    └── 06_test_cases.csv
```

---

## 2. Sources (real, authenticated)

| Source | What | Records | Auth |
|--------|------|--------:|------|
| **Kaggle** — `ahsanneural/global-food-and-nutrition-database-2026` | USDA-derived food nutrients + allergen/restriction tables | 40,000 | `KAGGLE_API_TOKEN` (KGAT_…) |
| **USDA FoodData Central API** — SR Legacy + Foundation | live generic whole-food nutrients per 100g | 1,600 (8×200) | `USDA_API_KEY` |

> **Credentials are read from environment variables only — never hard-coded, never committed.**
> Get keys: Kaggle → Settings → *Create API Token*; USDA → <https://fdc.nal.usda.gov/api-key-signup>.

---

## 3. Reproduce the whole pipeline

```bash
cd datasets
pip install pandas scikit-learn kagglehub certifi

export USDA_API_KEY=your_key
export KAGGLE_API_TOKEN=KGAT_your_token

python3 01_download_raw.py --api-pages 8   # → 00_raw/   (real raw, ~42k rows)
python3 02_clean_pipeline.py               # → 01_clean/ (raw→clean→curated 116)
python3 03_generate_analysis.py            # → 02_analysis/ (clustering/similarity/bmi)
```

Each script is idempotent and prints its own stage log.

---

## 4. Stage detail

### Stage 0 — `01_download_raw.py`
Pulls both sources, maps them to one schema (`source, source_id, food_name, food_category, data_type, calories, protein_g, fat_g, carbs_g, fiber_g, sugar_g, sodium_mg, serving_size, serving_unit, health_score`), all per 100 g. USDA API nutrients are matched by FDC `nutrientNumber` (208/957 energy, 203 protein, 204 fat, 205 carbs, 291 fiber, 269/2000 sugar, 307 sodium). SSL uses `certifi` (macOS system-Python lacks CA certs).

### Stage 1 — `02_clean_pipeline.py`
The 8-step funnel above. Key decisions:
- **S5 dedup** keeps the row with the most non-zero nutrients (most informative).
- **S6 DBSCAN** runs on `StandardScaler`-ed features; label `-1` = outlier (junk/extreme rows).
- **S8 provenance** links each curated item to the closest *generic* USDA record (SR Legacy/Foundation only — Branded products excluded so "watermelon" maps to the fruit, not a candy bar). Match score = `0.6·name_similarity + 0.4·macro_agreement`; ≥0.6 counts as linked (108/116). The rest are intentionally chef-authored (e.g. composite Israeli dishes, supplement outliers).

### Stage 2 — `03_generate_analysis.py`
From `food_db.py` builds the academic datasets: K-Means centroids/stats/members (4 clusters), Cosine-vs-Jaccard similarity comparison + top food swaps, the **WHO adult BMI reference** + calorie scaling (NutriAgent targets users **16+**), and validation test cases (adult 16+ profiles, expectations computed with the runtime's Mifflin-St Jeor math).

---

## 5. From data to the user interface

```
food_db.py  ──(mirrored in)──▶  chatbot.js  ──▶  chatbot-ui.js  ──▶  index.html
 116 items                       FOOD_DATABASE     render meals       browser UI
                                 + K-Means clusters  + swap suggestions
                                 + cosine similarity  (per cluster)
```

- **`food_db.py`** is the canonical list. The runtime copy lives in **`chatbot.js`** (`FOOD_DATABASE`); keep them in sync.
- At runtime the chatbot builds a meal plan from BMI/calorie targets, then offers **food swaps** using cosine similarity *within the same K-Means cluster* — the exact method validated in `02_analysis/04_similarity_*`.
- The cluster names (`נפח/ירקות`, `חלבון רזה`, `שומנים בריאים`, `פחמימות מורכבות`) and BMI thresholds drive the UI grouping and calorie math.

---

## 6. Notes
- `00_raw/` and the large `01_clean/` intermediates are **git-ignored** (regenerable). Committed proof: `06/07/08` + all of `02_analysis/`.
- Need a deeper/larger live pull? raise `--api-pages` (USDA default limit ~1,000 req/hr).
