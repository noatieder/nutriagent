# NutriAgent — Architecture & QA Review

ביקורת טכנית על הסוכן: ארכיטקטורה, יעילות טוקנים, מהימנות, דיוק. כולל הרצת QA והמלצות מתועדפות.

Review date: 2026-06-26 · Scope: `chatbot.js`, `groqclient.js`, `chatbot-ui.js`, `tests/`, `docs/`, data pipeline.

---

## 1. Architecture at a glance

```
index.html ─ loads ─▶ chatbot.js (FSM + DB + calc + swap engine, no LLM)
                       groqclient.js (LLM I/O, prompts, retry, compliance loop)
                       chatbot-ui.js (rendering, events)
                       nutrilogger.js (dev logging → logserver.py)

Flow:  FSM collects 8 fields → BMI/BMR/calorie math (local) →
       generateMealPlan() → Groq LLM (JSON) → postProcess match to DB →
       local compliance validate → [retry ≤3] → render → follow-up chat
```

**What's good (keep):**
- LLM does *only* meal-text generation. BMI/calorie/swap math is deterministic and local — correct separation, and it keeps the 116-item DB **out of the prompt** (big token saving). ✅
- Cost-aware model routing: 8B when no constraints, 70B on constraints/retry ([groqclient.js:473-481](../groqclient.js#L473)). ✅
- JSON enforced via `response_format` + schema in prompt + post-parse repair ([groqclient.js:360-373](../groqclient.js#L360)). ✅
- Swap engine prevents cross-cluster substitution architecturally ([chatbot.js:1165-1186](../chatbot.js#L1165)). ✅

---

## 2. Findings (prioritized)

### 🔴 H1 — Pediatric users scored with ADULT BMI/BMR (accuracy, medical)
Target users are children/teens (datasets = CDC ages 4–18; test cases age 8–16), but runtime uses **adult** cutoffs 18.5/25/30 ([chatbot.js:64](../chatbot.js#L64)) and **adult** Mifflin-St Jeor BMR ([chatbot.js:95](../chatbot.js#L95)). For a 10-year-old, BMI category must come from age+sex **percentiles** (CDC), not fixed adult thresholds — current logic can mislabel a healthy child as "normal/overweight" wrongly, which then skews the calorie target (`BMI_CALORIE_SCALE`). Mifflin-St Jeor is validated for ≥18y; pediatric REE needs Schofield/WHO.
**Fix:** implement `BMI_THRESHOLDS_BY_AGE` (the datasets already generate `05_bmi_growth_charts_*` — wire those in) + age-appropriate REE. The tests *already expect* `BMI_THRESHOLDS_BY_AGE` ([test_nutriagent.js:43](../tests/test_nutriagent.js#L43)) — it was never built.

### 🔴 H2 — Test suite is broken / non-running (QA)
`node tests/test_nutriagent.js` → `ReferenceError: Cannot access 'detectContradiction' before initialization` ([test_nutriagent.js:47](../tests/test_nutriagent.js#L47), TDZ self-reference). Tests also pull globals from `window`, so in Node everything is `null` and nothing actually asserts. **There is effectively no automated QA.**
**Fix:** make `chatbot.js` exports Node-importable (`module.exports` guard) and rewrite the test bootstrap to `require()` them; remove the self-referential `typeof` consts.

### 🟠 M1 — Compliance & food-matching are Hebrew substring heuristics (reliability)
`validateMealPlanCompliance` ([chatbot.js:2079](../chatbot.js#L2079)) and `postProcessMealPlan` ([groqclient.js:383](../groqclient.js#L383)) match by `text.includes(keyword)`. Fragile cases: `'פילה'` (fillet) is in `FISH_KEYWORDS` but appears in non-fish dishes; `'דג '` relies on a trailing space; `'ביצ'` prefix over-matches. False negatives let an allergen slip; false positives trigger needless retries (token cost).
**Fix:** match on tokenized words with boundaries, not raw substring; drive keywords from the DB's `allergens`/`restrictions` flags (single source) instead of parallel hand-lists.

### 🟠 M2 — Food DB duplicated → drift risk (reliability)
The 116-item DB exists twice: `datasets/food_db.py` (now canonical for data) **and** `chatbot.js` `FOOD_DATABASE` ([chatbot.js:161](../chatbot.js#L161), nested `per100g`). Two hand-maintained copies will diverge.
**Fix:** generate the JS DB from `food_db.py` (emit `food_db.generated.js`) at build time (`build.sh`), so there's one source of truth.

### 🟠 M3 — Retries fully regenerate instead of locally repairing (TOKENS)
On a compliance/structure failure the pipeline resends the **entire** system+user prompt up to 3 more times ([groqclient.js:465-545](../groqclient.js#L465)) — worst case 4 full generations per plan, the dominant token cost. But the app **already has a deterministic swap engine** that can fix a violating meal with **zero** tokens.
**Fix:** when a single meal violates a constraint, call `findSwapCandidates()` to replace just that item locally; only fall back to an LLM retry if local repair fails. Expected: most retries eliminated → large token + latency reduction, and *higher* compliance (deterministic).

### 🟡 L1 — Follow-up chat has no `max_tokens` cap + growing history (TOKENS)
`sendFollowupMessage` sends last 6 turns verbatim ([groqclient.js:572](../groqclient.js#L572)) and the non-JSON branch sets **no** `max_tokens` ([groqclient.js:306](../groqclient.js#L306) only caps JSON). Cost grows unbounded with conversation length.
**Fix:** cap follow-up at ~400 tokens; keep last 3 turns or summarize older ones.

### 🟡 L2 — Stale docs claim a different model (trust)
`docs/model_comparison.md` and `docs/pseudocode.md` describe **Gemini Flash/Pro**, but the system runs **Groq/Llama-3.3**. A reviewer reading the docs will be misled. `03_generate_analysis.py` also references a `BMI_THRESHOLDS_BY_AGE` that doesn't exist.
**Fix:** update docs to Groq/Llama (or add a note), align the BMI claim with H1.

### 🟡 L3 — `detectContradiction` threshold brittle (accuracy)
TC-05 only triggers when ≥4 plant-protein sources are disliked ([chatbot.js:1264](../chatbot.js#L1264)); reject 3 and the contradiction passes silently into generation.
**Fix:** lower/justify the threshold and match on normalized tokens; cover the "no remaining protein source" condition rather than a magic count.

### 🟢 N1 — Minor
- `APIKeyManager.isSet()` always returns `true` ([groqclient.js:128](../groqclient.js#L128)) — dead/misleading; real check is `isSetForProvider`.
- API key in `sessionStorage` is XSS-readable — acceptable for a course demo, but note it.

---

## 3. Token efficiency — summary

| Path | Now | Optimization |
|------|-----|--------------|
| Meal generation | ~600–800 in + ≤700 out, ×(1–4 retries) | **M3**: local swap-repair kills most retries |
| Food DB in prompt | not sent (client-side) ✅ | already optimal |
| Model routing | 8B/70B by constraint ✅ | already good |
| Follow-up chat | uncapped out + 6-turn history | **L1**: cap 400 + trim to 3 turns |

Biggest win is **M3** (deterministic repair over LLM retry) — cuts the worst-case 4× generation to ~1×, improving cost, latency, *and* reliability simultaneously.

---

## 4. Knowledge graph — is it worth it?

**Short answer: not a full KG now. Low ROI at this scale.**

The data is 116 foods × 4 clusters × allergen/restriction flags. Relationships are shallow (food→cluster, food→allergen, food↔food via cosine) and already served well by an array + cosine + cluster filter. A graph DB adds infrastructure and tokens for little gain.

**When a KG *would* pay off:** scaling to thousands of foods, multi-hop queries ("vegan, high-iron, <300kcal dinner that isn't legumes"), or grounding the **follow-up chat** to cut hallucination.

**Better intermediate step (recommended):** a lightweight, in-memory **relationship index built at load** —
- precomputed `food → top-3 same-cluster swaps` (turns the swap engine O(1));
- `restriction/allergen → allowed foods` sets (replaces the substring lists in M1);
- for the follow-up chat, retrieve the relevant food rows and inject only those as grounding (RAG-lite) — this reduces hallucination far more than a KG would, at near-zero token cost.

This gets ~80% of a KG's benefit with none of the overhead. Revisit a real graph only if the catalog grows 10×.

---

## 5. Recommended order of work

1. **M3** — local swap-repair before LLM retry (tokens + reliability + accuracy, biggest win).
2. **H2** — make tests runnable in Node; add to `build.sh`/CI so QA is real.
3. **H1** — pediatric BMI/BMR (wire in `05_bmi_growth_charts`), satisfies the existing test expectation.
4. **M1 / M2** — DB-driven compliance + single DB source (kills a whole class of drift/heuristic bugs).
5. **L1 / L2 / L3 / N1** — token cap, doc alignment, contradiction threshold, cleanup.
