#!/usr/bin/env bash
# After changing code in ./agent: copy it into the AgentCore project, update the Lambda, redeploy.
export MSYS_NO_PATHCONV=1  # Git Bash: keep /app/workshop/... parameter names as-is
set -euo pipefail
export AWS_REGION=us-west-2 AWS_DEFAULT_REGION=us-west-2
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT="${AGENTCORE_PROJECT:-AgentCoreProject}"
PY="$(command -v python3 || command -v python)"
cd "$ROOT/$PROJECT"

cp "$ROOT/agent/lambda_functions/govease/handler.py" lambda_functions/govease/handler.py
cp "$ROOT/agent/tool_specs/govease.json" tool_specs/govease.json
cp "$ROOT/agent/app/GovEaseAgent/main.py" app/GovEaseAgent/main.py
cp "$ROOT/agent/app/GovEaseAgent/pyproject.toml" app/GovEaseAgent/pyproject.toml

"$PY" - lambda_functions/govease govease-tools.zip <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(src):
        for f in files:
            if not f.endswith(".pyc"):
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, src))
PY
aws lambda update-function-code --function-name workshop-govease-tools --zip-file "fileb://govease-tools.zip" >/dev/null
aws lambda wait function-updated-v2 --function-name workshop-govease-tools
agentcore deploy --skip-bootstrap
echo "Redeployed. Run: bash scripts/test.sh"
