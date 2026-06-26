# NutriAgent — Action Items

רשימת משימות, מתועדפת. נגזר מ-[architecture_review.md](architecture_review.md). כל פריט: מה, איפה, קריטריון קבלה, מאמץ.

Status: ☐ todo · ◐ in progress · ☑ done

> ✅ **עודכן (2026-06-26):** כל פריטי P0–P2 + KG-1 יושמו וה-QA עובר (35/35 בדיקות JS + parity).
> תיקון תחולה: המערכת ל**בוגרים 16+**, לכן ACC-1 = שמירה על BMI/BMR מבוגר + שער גיל ≥16
> (ולא טבלאות פדיאטריות). הרצת בדיקות: `bash tests/run_all.sh`. נותר פתוח: **DATA-1**.

---

## P0 — biggest win, do first

### ☑ AI-1 · Local swap-repair before LLM retry (M3)
- **What:** when a meal fails compliance, fix that one item with `findSwapCandidates()` (0 tokens) instead of re-calling the LLM.
- **Where:** `groqclient.js` `generateMealPlan()` compliance branch (~L536-545); reuse `chatbot.js` `findSwapCandidates`.
- **Accept:** a vegan/gluten violation in 1 slot is repaired with no extra API call; LLM retry only if local repair impossible. Worst-case generations drop 4×→~1×.
- **Effort:** M.

### ☑ QA-1 · Make tests actually run (H2)
- **What:** fix `node tests/test_nutriagent.js` (currently `ReferenceError` at L47, TDZ self-reference; `window` globals null in Node).
- **Where:** add `module.exports` guard in `chatbot.js`; rewrite test bootstrap to `require()` instead of `window.NutriAgent`; remove `const x = typeof x ...` lines.
- **Accept:** `node tests/test_nutriagent.js` runs all 6 TCs, exits non-zero on failure. Wire into `build.sh`.
- **Effort:** M.

---

## P1 — accuracy / reliability

### ☑ ACC-1 · Adult BMI/BMR for 16+ audience (scope-corrected)
- **Done:** audience is **adults 16+**, so adult WHO BMI + Mifflin-St Jeor are *correct* (H1 inverted). Added `MIN_AGE`/`MAX_AGE` constants, wired the age-gate (`chatbot.js` `_handleAge`), and removed the pediatric assumptions from the **tests** and **datasets** (`05_bmi_adult_reference.csv`, `06_test_cases.csv` now adult 16+).
- **Accept met:** tests assert adult categories + Mifflin calorie targets; no `BMI_THRESHOLDS_BY_AGE` anywhere.

### ☑ REL-1 · DB-driven compliance, drop substring lists (M1)
- **What:** validate allergens/restrictions from each food's `allergens`/`restrictions` flags, not `text.includes(keyword)`. Tokenize with word boundaries.
- **Where:** `chatbot.js` `validateMealPlanCompliance` (L2079), keyword lists (L2060-2072); `postProcessMealPlan` (`groqclient.js:383`).
- **Accept:** `'פילה'`/`'דג '`/`'ביצ'` false-match cases gone; allergen never slips; no needless retry from false positive.
- **Effort:** M.

### ☑ REL-2 · DB parity guarantee (M2)
- **Done:** instead of risky codegen surgery on the 730-line runtime DB, added `tests/test_db_parity.py` — asserts `chatbot.js` FOOD_DATABASE (110 inliers) == `food_db.py` non-outlier items on id+cluster+6 macros. Wired into `tests/run_all.sh` → `build.sh`, so any drift fails the build.
- **Accept met:** parity test green; divergence now caught automatically (low-risk, test-enforced single logical source).

---

## P2 — tokens / polish

### ☑ TOK-1 · Cap follow-up chat (L1)
- **What:** add `max_tokens` (~400) to non-JSON path; trim history to last 3 turns (or summarize).
- **Where:** `groqclient.js` `sendGroqRequest` body (L306), `sendFollowupMessage` history (L572).
- **Accept:** follow-up cost flat regardless of conversation length.
- **Effort:** S.

### ☑ DOC-1 · Align docs to Groq/Llama (L2)
- **What:** `docs/model_comparison.md` + `docs/pseudocode.md` say Gemini; runtime is Groq/Llama-3.3. Fix or annotate. Remove dead `BMI_THRESHOLDS_BY_AGE` ref in `03_generate_analysis.py` (or implement via ACC-1).
- **Accept:** docs match real provider; no dangling refs.
- **Effort:** S.

### ☑ ACC-2 · Harden `detectContradiction` (L3)
- **What:** drop magic `>= 4` threshold (L1264); trigger on "no remaining protein source" via normalized tokens.
- **Accept:** rejecting 3 of 4 plant proteins still detected when no protein remains.
- **Effort:** S.

### ☑ CLN-1 · Cleanup (N1)
- **What:** remove/fix `APIKeyManager.isSet()` always-`true` (`groqclient.js:128`); add a note that the API key lives in `sessionStorage` (XSS-readable, demo-acceptable).
- **Effort:** S.

---

## P3 — optional / future

### ☑ KG-1 · Relationship index (instead of full knowledge graph)
- **What:** at load, precompute `food→top-3 same-cluster swaps` + `restriction/allergen→allowed foods` sets; for follow-up chat, inject only retrieved relevant food rows (RAG-lite grounding).
- **Why not a graph DB:** 116 foods / shallow relations — full KG is low ROI. Revisit only if catalog grows 10× or multi-hop queries appear.
- **Accept:** swap lookup O(1); follow-up answers grounded in real DB rows (less hallucination).
- **Effort:** M.

### ☐ DATA-1 · CI for data pipeline
- **What:** smoke-run `01_download_raw.py`(skippable w/o keys) → `02_clean_pipeline.py` → `03_generate_analysis.py` on a tiny sample; assert funnel + 116 curated count.
- **Effort:** M.
