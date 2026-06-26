#!/usr/bin/env bash
# NutriAgent QA suite — runs all automated checks. Exit non-zero on any failure.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "▶ JS unit tests (chatbot.js logic)"
node "$ROOT/tests/test_nutriagent.js"

echo
echo "▶ DB parity (chatbot.js ↔ datasets/food_db.py)"
python3 "$ROOT/tests/test_db_parity.py"

echo
echo "✅ All QA checks passed"
