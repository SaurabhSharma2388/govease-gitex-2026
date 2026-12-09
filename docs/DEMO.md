# GovEase: "Typing centres fill the forms. GovEase makes sure they're never rejected."

## Impact claim (Customer Impact, 30%)
**Beneficiary:** a small-business owner in Dubai renewing a business license and changing address.
**Today:** about 3 visits to a typing centre, 2 of them wasted (missing document, name spelled differently on two documents).
**With GovEase:** 1 complete submission, 0 wasted trips, both applications filed in the correct order.

## What makes this agentic (Technical depth, 25%)
One request starts about 8 tool calls, chosen by the agent:
plan linked services -> extract_document (x2) -> cross_check_documents -> check_requirements (x2)
-> confirm with the citizen -> submit_application (x2, in dependency order) -> tracking ids.

## Differentiators (Innovation, 20%)
1. **Pre-submission requirement check**: lists the exact missing documents before any trip.
2. **Cross-document check**: name spelling (Arabic/English transliteration), ID number mismatch, expiry within 30 days.
3. **Low-confidence fields**: fields under 90% Textract confidence are confirmed with the citizen, never guessed.
4. **Suggests linked services**: a new address triggers a license-update suggestion.
5. **Follow-up from memory**: a returning citizen gets a status report without asking.

## Regional relevance (10%)
Arabic in and out (Amazon Translate), RTL Streamlit UI, only the last 4 digits of ID numbers shown,
documents in a private encrypted S3 bucket, nothing personal written to logs.

## 3-minute script
| Time | On screen | Say |
|---|---|---|
| 0:00-0:20 | Title slide | "Every expat here has made a wasted trip to a typing centre. 3 visits, 2 for nothing." |
| 0:20-0:50 | Upload ID only, ask for license renewal + address change | Agent orders the 2 services and says **what is missing**. "It stopped me before the wasted trip." |
| 0:50-1:30 | Upload the license too | Cross-check flags a name spelling difference / expiry. Agent asks to confirm a low-confidence field. |
| 1:30-2:00 | Type "yes, submit" | Two tracking IDs, in dependency order. Impact line appears. |
| 2:00-2:20 | Switch to Arabic | Same flow answered in Arabic, RTL UI. |
| 2:20-2:40 | CloudWatch trace | "One request, 8 tool calls, chosen by the agent." |
| 2:40-3:00 | Architecture + claim | "3 visits become 1. Next: WhatsApp intake and a staff queue for typing centres." Be honest: gov APIs are mocked. |

## What we would build next (extra credit)
- A staff review queue for typing centres (approve and submit in bulk).
- WhatsApp intake for documents.
- Expiry reminders 30 days before a license or ID expires (EventBridge Scheduler + SNS).
- Real integration through official government APIs, with consent.
