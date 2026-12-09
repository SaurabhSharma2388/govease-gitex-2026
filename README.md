# GovEase: typing centres fill the forms. GovEase makes sure they're never rejected.

**GITEX 2026 Dubai · AWS Agentic AI Hackathon · Track: GovEase (smart government services)**

## Impact statement
**Beneficiary:** a small-business owner in Dubai who needs to renew a business license and change their address.
**Today:** about 3 visits to a typing centre, 2 of them wasted: a missing tenancy contract, or a name spelled
"Mohammed" on the Emirates ID and "Mohamed" on the trade license, found only at the counter.
**With GovEase:** every document is checked before anyone leaves home. **3 visits become 1, and 2 rejections become 0.**
Both applications are filed in the right order, with tracking IDs.

## What the agent does
One request, for example *"Renew my business license and change my address, here are my documents"*,
makes the agent plan and call about 8 tools on its own:

1. **Plans** the linked services and their order, and suggests ones you forgot (a new address usually means a license update).
2. **Extracts** the fields from each document with Amazon Textract, and asks you to confirm any field it read with under 90% confidence.
3. **Cross-checks the documents**: name spelling across Arabic/English transliteration, ID numbers that differ, documents that are expired or expire within 30 days.
4. **Checks the requirements** for every service and gives the exact missing list. It **refuses to submit** while anything is missing.
5. **Confirms** with the citizen ("Shall I submit?"), then **submits** in dependency order and returns tracking IDs.
6. **Follows up**: on your next visit it remembers your applications (AgentCore Memory) and reports their status.
7. Replies in **Arabic or English**, with a right-to-left UI.

## Screenshots
**Sahel (سهل)**, the bilingual web UI: impact counters, the 7-step agent flow, and Arabic/English prompts.

![Sahel home: impact counters and the 7-step agent flow](docs/screenshots/sahel-home.jpg)

![Sahel chat: welcome message, example prompts in English and Arabic](docs/screenshots/sahel-chat.jpg)

**Live answer from the deployed agent** (requirements, fee and timeline from the service data):

![Sahel answering: documents, fee and timeline for a business license renewal](docs/screenshots/sahel-answer.jpg)

## Built with
**Amazon Bedrock** (Claude Sonnet) · **Strands Agents SDK** · **Amazon Bedrock AgentCore** (Runtime, Memory, Gateway, Identity) ·
AWS Lambda · Amazon Textract · Amazon Translate · Amazon DynamoDB · Amazon S3 · Bedrock Knowledge Base · Amazon Cognito ·
Amazon SNS · CloudWatch GenAI Observability · built with **Kiro**.

Architecture diagram: [docs/architecture.pdf](docs/architecture.pdf) (one page, for submission) · details in [docs/architecture.md](docs/architecture.md). Regenerate with `dot -Tpdf docs/architecture.dot -o docs/architecture.pdf`.

## Repository layout
```
agent/
  app/GovEaseAgent/main.py           Strands agent on AgentCore Runtime (system prompt = the workflow)
  app/GovEaseAgent/pyproject.toml
  lambda_functions/govease/handler.py 8 tools behind the AgentCore Gateway
  tool_specs/govease.json             tool schemas for the Gateway
scripts/
  deploy.sh     one-shot deploy into the workshop account (safe to re-run)
  redeploy.sh   push code changes
  test.sh       demo scenarios against the deployed agent
ui/app.py       Streamlit UI, English/Arabic RTL, document upload
tests/          offline unit tests for the tools (no AWS needed)
docs/           architecture, demo script
```

## Run it
Prerequisites: the workshop AWS account (us-west-2) with credentials in `~/.aws`, plus the AgentCore CLI and `uv`
from the workshop's *Getting Started*. Use Git Bash, WSL, macOS or Linux.

```bash
aws sts get-caller-identity          # check credentials
bash scripts/deploy.sh               # creates AgentCoreProject/ and deploys everything
bash scripts/test.sh                 # missing documents, cross-check, Arabic, follow-up

pip install -r ui/requirements.txt
streamlit run ui/app.py              # web UI on http://localhost:8501
```
To change the model: `BEDROCK_MODEL_ID=<model id> bash scripts/deploy.sh`.
If teammates share an account: `AGENTCORE_PROJECT=GovEaseTeam2 bash scripts/deploy.sh`.

Offline tests: `python tests/test_handler.py`

## Honest limits
- The government submission, status and appointment APIs are the workshop's **mocks**. No real government system is called.
- Name matching is rule-based (token overlap after removing "Al", "bin" and similar). It flags differences for a person to review; it doesn't decide identity.
- The requirement check matches document types by keywords, so an unusual file name can be missed. The agent then asks the citizen.

## What we would build next
- **A staff queue for typing centres:** cases arrive pre-checked and pre-filled, and staff approve and submit in bulk.
- **WhatsApp intake:** send photos of your documents and get the missing-documents list back in seconds.
- **Expiry reminders:** 30 days before a license, ID or tenancy contract expires (EventBridge Scheduler + SNS).
- **Learning from rejections:** feed real rejection reasons into the Knowledge Base so the checks keep improving.
- **Official integration** through government APIs, with UAE PASS consent and UAE data residency.

## Security
No AWS keys or secrets are in this repository. The deployed agent uses its IAM role, and the Gateway token comes
from AgentCore Identity. Uploaded documents stay in a private, encrypted bucket. Extracted personal data is never
logged, and only the last 4 digits of an ID number are shown.
