#!/usr/bin/env bash
# One-shot deploy of GovEase into the workshop AWS account.
# Follows the workshop "Build the Agent > Do it yourself" steps, using the code in ./agent.
# Safe to re-run. Run from the repo root in Git Bash / WSL / macOS / Linux (not PowerShell, not CloudShell).
# Needs: AWS CLI with workshop credentials, AgentCore CLI and uv (installed in "Getting Started").
export MSYS_NO_PATHCONV=1  # Git Bash: keep /app/workshop/... parameter names as-is
set -euo pipefail

export AWS_REGION=us-west-2 AWS_DEFAULT_REGION=us-west-2
REGION=us-west-2
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT="${AGENTCORE_PROJECT:-AgentCoreProject}"
PY="$(command -v python3 || command -v python)"
ssm_get() { aws ssm get-parameter --name "$1" --query Parameter.Value --output text | tr -d '\r'; }

echo "== 0. Checking credentials"
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text | tr -d '\r')"
echo "   account $ACCOUNT_ID"
LAMBDA_ROLE_ARN="$(ssm_get /app/workshop/lambda/execution-role-arn)"
POLICY_ARN="$(ssm_get /app/workshop/agent/runtime-policy-arn)"
BEDROCK_MODEL_ID="${BEDROCK_MODEL_ID:-us.anthropic.claude-sonnet-5-5}"

echo "== 1. AgentCore project ($PROJECT) with the permissions boundary"
cd "$ROOT"
if [ ! -d "$PROJECT" ]; then
  agentcore create --name "$PROJECT" --skip-git
fi
cd "$PROJECT"
"$PY" - <<'PY'
import json
path = "agentcore/cdk/cdk.json"
d = json.load(open(path, encoding="utf-8"))
d.setdefault("context", {})["@aws-cdk/core:permissionsBoundary"] = {"name": "workshop-permissions-boundary"}
json.dump(d, open(path, "w", encoding="utf-8"), indent=2)
PY

echo "== 2. Tool Lambda workshop-govease-tools"
mkdir -p lambda_functions/govease tool_specs
cp "$ROOT/agent/lambda_functions/govease/handler.py" lambda_functions/govease/handler.py
cp "$ROOT/agent/tool_specs/govease.json" tool_specs/govease.json
"$PY" - lambda_functions/govease govease-tools.zip <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(src):
        for f in files:
            if f.endswith(".pyc"):
                continue
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, src))
PY
if aws lambda get-function --function-name workshop-govease-tools >/dev/null 2>&1; then
  aws lambda update-function-code --function-name workshop-govease-tools --zip-file "fileb://govease-tools.zip" >/dev/null
  aws lambda wait function-updated-v2 --function-name workshop-govease-tools
else
  aws lambda create-function --function-name workshop-govease-tools \
    --runtime python3.12 --handler handler.handler --role "$LAMBDA_ROLE_ARN" \
    --timeout 60 --zip-file "fileb://govease-tools.zip" >/dev/null
  aws lambda wait function-active-v2 --function-name workshop-govease-tools
fi
LAMBDA_ARN="$(aws lambda get-function --function-name workshop-govease-tools --query Configuration.FunctionArn --output text | tr -d '\r')"
echo "   $LAMBDA_ARN"

echo "== 3. Cognito machine-to-machine client for the Gateway"
COGNITO_POOL="workshop-gateway-auth"
POOL_ID="$(aws cognito-idp list-user-pools --max-results 60 --query "UserPools[?Name=='$COGNITO_POOL'].Id | [0]" --output text | tr -d '\r')"
if [ -z "$POOL_ID" ] || [ "$POOL_ID" = "None" ]; then
  POOL_ID="$(aws cognito-idp create-user-pool --pool-name "$COGNITO_POOL" --user-pool-tags workshop-team=gateway --query UserPool.Id --output text | tr -d '\r')"
fi
DOMAIN="workshop-gw-${ACCOUNT_ID}"
DOMAIN_POOL="$(aws cognito-idp describe-user-pool-domain --domain "$DOMAIN" --query DomainDescription.UserPoolId --output text 2>/dev/null | tr -d '\r' || true)"
if [ "$DOMAIN_POOL" != "$POOL_ID" ]; then
  aws cognito-idp create-user-pool-domain --domain "$DOMAIN" --user-pool-id "$POOL_ID" >/dev/null
fi
if ! aws cognito-idp describe-resource-server --user-pool-id "$POOL_ID" --identifier "workshop-gateway" >/dev/null 2>&1; then
  aws cognito-idp create-resource-server --user-pool-id "$POOL_ID" --identifier "workshop-gateway" \
    --name "workshop-gateway" --scopes ScopeName=invoke,ScopeDescription="invoke gateway" >/dev/null
fi
SCOPE="workshop-gateway/invoke"
CLIENT_ID="$(aws cognito-idp list-user-pool-clients --user-pool-id "$POOL_ID" --max-results 60 --query "UserPoolClients[?ClientName=='workshop-gateway-m2m'].ClientId | [0]" --output text | tr -d '\r')"
if [ -z "$CLIENT_ID" ] || [ "$CLIENT_ID" = "None" ]; then
  CLIENT_ID="$(aws cognito-idp create-user-pool-client --user-pool-id "$POOL_ID" --client-name "workshop-gateway-m2m" \
    --generate-secret --allowed-o-auth-flows client_credentials --allowed-o-auth-scopes "$SCOPE" \
    --allowed-o-auth-flows-user-pool-client --supported-identity-providers COGNITO \
    --query UserPoolClient.ClientId --output text | tr -d '\r')"
fi
DISCOVERY_URL="https://cognito-idp.${REGION}.amazonaws.com/${POOL_ID}/.well-known/openid-configuration"

has() { grep -q "\"$1\"" agentcore/agentcore.json; }

echo "== 4. Agent runtime GovEaseAgent (Bedrock model: $BEDROCK_MODEL_ID)"
if ! has GovEaseAgent; then
  agentcore add runtime --name GovEaseAgent --language python --protocol HTTP \
    --environment-variables "{\"BEDROCK_MODEL_ID\":\"$BEDROCK_MODEL_ID\",\"GATEWAY_SCOPE\":\"$SCOPE\"}"
fi
mkdir -p app/GovEaseAgent
cp "$ROOT/agent/app/GovEaseAgent/main.py" app/GovEaseAgent/main.py
cp "$ROOT/agent/app/GovEaseAgent/pyproject.toml" app/GovEaseAgent/pyproject.toml

echo "== 5. Memory govease_memory"
if ! has govease_memory; then
  agentcore add memory --name govease_memory --strategies USER_PREFERENCE --event-expiry-duration 7
fi

echo "== 6. Gateway workshop-gateway + govease target"
if ! has workshop-gateway-oauth; then
  CLIENT_SECRET="$(aws cognito-idp describe-user-pool-client --user-pool-id "$POOL_ID" --client-id "$CLIENT_ID" --query UserPoolClient.ClientSecret --output text | tr -d '\r')"
  printf '%s' "$CLIENT_SECRET" | agentcore add credentials oauth --name workshop-gateway-oauth \
    --client-id "$CLIENT_ID" --discovery-url "$DISCOVERY_URL" --scopes "$SCOPE" --client-secret -
  unset CLIENT_SECRET
fi
if ! has workshop-gateway; then
  agentcore add gateway --name workshop-gateway --protocol-type MCP --authorizer-type CUSTOM_JWT \
    --authorizer-configuration "{\"customJwtAuthorizer\":{\"discoveryUrl\":\"$DISCOVERY_URL\",\"allowedClients\":[\"$CLIENT_ID\"]}}"
fi
if ! grep -q 'workshop-govease-tools' agentcore/agentcore.json; then
  agentcore add gateway-target --gateway workshop-gateway --target-configuration \
    "{\"name\":\"govease\",\"targetType\":\"lambdaFunctionArn\",\"lambdaFunctionArn\":{\"lambdaArn\":\"$LAMBDA_ARN\",\"toolSchemaFile\":\"tool_specs/govease.json\"}}"
fi

echo "== 7. Attach the workshop runtime policy and deploy"
"$PY" - "$POLICY_ARN" <<'PY'
import json, sys
path = "agentcore/agentcore.json"
config = json.load(open(path))
for runtime in config.get("runtimes", []):
    policies = runtime.setdefault("additionalPolicies", [])
    if sys.argv[1] not in policies:
        policies.append(sys.argv[1])
json.dump(config, open(path, "w"), indent=2)
PY
agentcore deploy --skip-bootstrap
agentcore status

echo
echo "Deployed. Next:"
echo "  bash scripts/test.sh          # run the demo scenarios"
echo "  streamlit run ui/app.py       # bilingual web UI (see README)"
