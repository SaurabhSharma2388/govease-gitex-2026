# GovEase architecture

```mermaid
flowchart LR
    U["Citizen / typing-centre staff"] --> UI["Streamlit UI<br/>English + Arabic RTL<br/>(runs locally)"]
    UI -- upload --> S3[("S3 documents bucket<br/>private, encrypted")]
    UI -- invoke --> RT

    subgraph AgentCore["Amazon Bedrock AgentCore"]
        RT["Runtime: GovEaseAgent<br/>Strands Agents SDK"]
        MEM["Memory<br/>govease_memory"]
        GW["Gateway (MCP)<br/>workshop-gateway"]
        ID["Identity<br/>OAuth M2M token"]
    end

    RT <--> LLM["Amazon Bedrock<br/>Claude Sonnet"]
    RT <--> MEM
    RT -- token --> ID
    ID -. Cognito client .-> COG["Amazon Cognito"]
    RT -- tools --> GW --> L["Lambda: workshop-govease-tools"]

    L --> TX["Amazon Textract<br/>extract_document"]
    L --> TR["Amazon Translate<br/>translate_text"]
    L --> DDB[("DynamoDB<br/>services, citizens, applications")]
    L --> KB["Bedrock Knowledge Base<br/>requirements and fees"]
    L --> S3
    RT -. traces .-> CW["CloudWatch<br/>GenAI Observability"]
    L -. status .-> SNS["SNS status topic"]
```

## Tools behind the Gateway

| Tool | What it does | AWS service |
|---|---|---|
| `extract_document` | Reads fields from an ID / license / lease, with per-field confidence | Textract (FORMS) |
| `cross_check_documents` | **New.** Name spelling across documents, ID mismatch, expired or expiring documents | Textract + rules |
| `check_requirements` | **New.** Required vs provided documents, exact missing list, fee, timeline | DynamoDB |
| `lookup_service` | Required documents, fee, timeline for a service | DynamoDB |
| `submit_application` | Final action, only after checks and citizen confirmation | DynamoDB |
| `check_status` | Status of an application | DynamoDB |
| `book_appointment` | Books an appointment | mock |
| `translate_text` | Arabic / English | Amazon Translate |

## Agent loop (one request)

```
PLAN (linked services + dependency order)
 -> extract_document x N     -> ask to confirm low-confidence fields
 -> cross_check_documents    -> blockers stop, warnings acknowledged
 -> check_requirements x N   -> missing list stops submission
 -> confirm with citizen     -> "Shall I submit?"
 -> submit_application x N   (in dependency order)
 -> tracking ids + impact line;  memory -> check_status on the next visit
```

Security: no keys in code (runtime IAM role + AgentCore Identity), documents stay in a private bucket,
extracted personal fields are never logged, only the last 4 digits of an ID are shown,
and document text is treated as data, never as instructions.
