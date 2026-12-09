#!/usr/bin/env bash
# Test the GovEase demo scenarios against the deployed agent. Run from the repo root.
export MSYS_NO_PATHCONV=1  # Git Bash: keep /app/workshop/... parameter names as-is
set -uo pipefail
export AWS_REGION=us-west-2 AWS_DEFAULT_REGION=us-west-2
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/${AGENTCORE_PROJECT:-AgentCoreProject}"

# See which sample documents exist, so you can use the right keys below.
BUCKET="$(aws ssm get-parameter --name /app/workshop/govease/documents-bucket --query Parameter.Value --output text | tr -d '\r')"
echo "== Sample documents in s3://$BUCKET/samples/"
aws s3 ls "s3://$BUCKET/samples/" --no-cli-pager

echo; echo "== 1. Missing-document check (should NOT submit, should list what is missing)"
agentcore invoke --runtime GovEaseAgent --payload '{
  "prompt": "I need to renew my business license and change my address. Here is my ID.",
  "document_key": "samples/national-id.pdf", "actor_id": "CIT-01"}'

echo; echo "== 2. Cross-document check (ID + business license)"
agentcore invoke --runtime GovEaseAgent --payload '{
  "prompt": "Check my documents before I go to the typing centre.",
  "document_keys": ["samples/national-id.pdf", "samples/business-license.pdf"], "actor_id": "CIT-01"}'

echo; echo "== 3. Arabic"
agentcore invoke --runtime GovEaseAgent --payload '{
  "prompt": "أريد تجديد رخصتي التجارية. ما هي المستندات المطلوبة وكم الرسوم؟", "actor_id": "CIT-01"}'

echo; echo "== 4. Returning citizen follow-up (memory + check_status)"
agentcore invoke --runtime GovEaseAgent --payload '{
  "prompt": "Hi, I am back. Any news on my applications?", "actor_id": "CIT-01"}'

echo; echo "== Traces (open one to show the tool-call order to judges)"
agentcore traces runtime list --name GovEaseAgent --since 30m
