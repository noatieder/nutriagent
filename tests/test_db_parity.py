"""
DB parity test — guarantees the runtime food DB (chatbot.js FOOD_DATABASE)
stays in sync with the canonical source (datasets/food_db.py).

The runtime carries the 110 non-outlier foods; food_db.py carries all 116
(including the 6 DBSCAN outliers, dbscan == -1). Parity rule:
  runtime ids  ==  { food_db ids where dbscan == 0 }
  and every shared item agrees on cluster + the 6 macros.

Run: python3 tests/test_db_parity.py   (exit 1 on mismatch)
"""

import os
import sys
import json
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "datasets"))

from food_db import FOOD_DATABASE as PY_DB  # canonical

MACROS = ["calories", "protein", "fat", "carbs", "fiber", "sugar"]

failed = 0


def check(cond, desc):
    global failed
    print(("  ✅ PASS: " if cond else "  ❌ FAIL: ") + desc)
    if not cond:
        failed += 1


# 1. Dump the runtime DB from chatbot.js via Node.
out = subprocess.run(
    ["node", "-e",
     "const _l=console.log;console.log=()=>{};"
     "const db=require('./chatbot.js').FOOD_DATABASE;"
     "console.log=_l;process.stdout.write(JSON.stringify(db));"],
    cwd=ROOT, capture_output=True, text=True,
)
if out.returncode != 0:
    print("❌ could not load chatbot.js via node:\n", out.stderr[-500:])
    sys.exit(1)
js_db = json.loads(out.stdout)

print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("🧪 DB parity: chatbot.js  ↔  datasets/food_db.py")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

py_by_id = {f["id"]: f for f in PY_DB}
js_by_id = {f["id"]: f for f in js_db}

py_inlier_ids = {f["id"] for f in PY_DB if f.get("dbscan", 0) == 0}
js_ids = set(js_by_id)

check(len(PY_DB) == 116, f"food_db.py has 116 items (got {len(PY_DB)})")
check(len(js_db) == 110, f"chatbot.js has 110 runtime items (got {len(js_db)})")
check(js_ids == py_inlier_ids,
      f"runtime ids == food_db inliers (missing: {py_inlier_ids - js_ids or '∅'}, extra: {js_ids - py_inlier_ids or '∅'})")

mismatches = []
for fid in sorted(js_ids & py_inlier_ids):
    pj, jj = py_by_id[fid], js_by_id[fid]
    if pj["cluster"] != jj["cluster"]:
        mismatches.append(f"{fid}: cluster {pj['cluster']}≠{jj['cluster']}")
    per = jj.get("per100g", {})
    for m in MACROS:
        if abs(float(pj[m]) - float(per.get(m, 0))) > 1e-6:
            mismatches.append(f"{fid}.{m}: {pj[m]}≠{per.get(m)}")

check(not mismatches, f"all shared items agree on cluster+macros ({len(mismatches)} mismatches)")
if mismatches:
    for m in mismatches[:15]:
        print("     •", m)

print("\n╔══════════════════════════════════════╗")
print(f"║  PARITY: {'OK' if failed == 0 else str(failed) + ' mismatch(es)'}")
print("╚══════════════════════════════════════╝")
sys.exit(1 if failed else 0)
