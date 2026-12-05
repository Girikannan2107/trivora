#!/usr/bin/env bash
# Assemble the folder that is uploaded as the Databricks App, then (optionally) deploy it.
#
#   scripts/build_databricks_app.sh                 # build only → build/echo-databricks/
#   scripts/build_databricks_app.sh deploy echo     # build, sync and deploy app "echo"
#
# Deploying needs the Databricks CLI (v0.229+) signed in to your workspace: `databricks auth login`.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/build/echo-databricks"
WITH_UI="${ECHO_BUNDLE_UI:-true}"   # also serve the web app from Databricks (handy for testing)

rm -rf "$OUT" && mkdir -p "$OUT/backend" "$OUT/data" "$OUT/eval"
cp -r "$ROOT/backend/app" "$OUT/backend/app"
cp "$ROOT/backend/run_app.py" "$OUT/backend/"
cp -r "$ROOT/data/sample" "$OUT/data/sample"
cp "$ROOT"/eval/*.json "$OUT/eval/"
cp "$ROOT/backend/requirements.txt" "$OUT/requirements.txt"
cp "$ROOT/deploy/databricks/app.yaml" "$OUT/app.yaml"
find "$OUT" -name "__pycache__" -type d -prune -exec rm -rf {} +
if [ "$WITH_UI" = "true" ]; then
  (cd "$ROOT/frontend" && npm ci --silent && npm run build --silent)
  mkdir -p "$OUT/frontend" && cp -r "$ROOT/frontend/dist" "$OUT/frontend/dist"
fi
echo "Built $OUT"

if [ "${1:-}" = "deploy" ]; then
  APP="${2:-echo}"
  ME="$(databricks current-user me --output json | python3 -c 'import sys,json;print(json.load(sys.stdin)["userName"])')"
  DEST="/Workspace/Users/$ME/apps/$APP"
  databricks sync --full "$OUT" "$DEST"
  databricks apps deploy "$APP" --source-code-path "$DEST"
  databricks apps get "$APP" --output json | python3 -c 'import sys,json;print("App URL:", json.load(sys.stdin).get("url"))'
fi
