"""GovEase tool Lambda: the six kit tools plus three differentiators.

Differentiators (typing-centre angle: "never get rejected"):
  - check_requirements: compares provided documents with the service's required list
  - cross_check_documents: finds name / ID mismatches and expiring documents across files
  - extract_document now returns per-field confidence and a low_confidence list

Security: extracted fields are personal data. Nothing here logs field values.
"""
import re
from datetime import date, datetime, timedelta

import boto3

REGION = "us-west-2"
ddb = boto3.resource("dynamodb", region_name=REGION)
ssm = boto3.client("ssm", region_name=REGION)
textract = boto3.client("textract", region_name=REGION)
translate = boto3.client("translate", region_name=REGION)

LOW_CONFIDENCE = 90.0   # percent; below this the agent must ask the citizen to confirm
EXPIRY_WARN_DAYS = 30


def _p(n):
    return ssm.get_parameter(Name=n)["Parameter"]["Value"]


SERVICES = _p("/app/workshop/govease/services-table")
APPS = _p("/app/workshop/govease/applications-table")
DOCS_BUCKET = _p("/app/workshop/govease/documents-bucket")


def handler(event, context):
    # The Gateway passes "<target>___<tool>" in the client context; strip the target prefix.
    raw = context.client_context.custom["bedrockAgentCoreToolName"]
    tool = raw.split("___")[-1] if "___" in raw else raw.split("__")[-1]
    return TOOLS[tool](**event)


# ---------------------------------------------------------------- Textract helpers
def _text(block, blocks):
    words = []
    for rel in block.get("Relationships", []):
        if rel["Type"] == "CHILD":
            words += [blocks[c]["Text"] for c in rel["Ids"] if blocks[c]["BlockType"] == "WORD"]
    return " ".join(words)


def _value_block(key_block, blocks):
    for rel in key_block.get("Relationships", []):
        if rel["Type"] == "VALUE":
            return blocks[rel["Ids"][0]]
    return None


def _extract(document_key):
    """Returns {field: {"value": str, "confidence": float}}."""
    r = textract.analyze_document(
        Document={"S3Object": {"Bucket": DOCS_BUCKET, "Name": document_key}},
        FeatureTypes=["FORMS"],
    )
    blocks = {b["Id"]: b for b in r.get("Blocks", [])}
    fields = {}
    for b in r.get("Blocks", []):
        if b["BlockType"] == "KEY_VALUE_SET" and "KEY" in b.get("EntityTypes", []):
            key = _text(b, blocks).strip().rstrip(":")
            if not key:
                continue
            vb = _value_block(b, blocks)
            value = _text(vb, blocks) if vb else ""
            conf = min(b.get("Confidence", 0.0), (vb or {}).get("Confidence", 100.0))
            fields[key] = {"value": value, "confidence": round(float(conf), 1)}
    return fields


# ---------------------------------------------------------------- kit tools
def extract_document(document_key):
    detailed = _extract(document_key)
    return {
        "document_key": document_key,
        "document_type": _doc_type(document_key),
        "fields": {k: v["value"] for k, v in detailed.items()},
        "confidence": {k: v["confidence"] for k, v in detailed.items()},
        "low_confidence_fields": [k for k, v in detailed.items() if v["confidence"] < LOW_CONFIDENCE],
    }


def _services():
    return ddb.Table(SERVICES).scan().get("Items", [])


def lookup_service(service_type):
    q = str(service_type).strip().lower()
    rows = _services()
    for r in rows:
        name = r.get("name", "").lower()
        if q == r["service_id"].lower() or (q and (q in name or name in q)):
            return r
    return {"error": "not found",
            "available_services": [{"service_id": r["service_id"], "name": r.get("name")} for r in rows]}


def submit_application(service_type, form_data, citizen_id):
    svc = lookup_service(service_type)
    sid = svc.get("service_id", service_type)
    aid = f"APP-{citizen_id}-{sid}"
    ddb.Table(APPS).put_item(Item={"application_id": aid, "citizen_id": citizen_id,
                                   "service_id": sid, "status": "SUBMITTED"})
    return {"application_id": aid, "service_id": sid, "timeline_days": svc.get("timeline_days")}


def check_status(application_id):
    return ddb.Table(APPS).get_item(Key={"application_id": application_id}).get("Item", {"error": "not found"})


def book_appointment(service_type, preferred_date):
    return {"confirmed": True, "service_type": service_type, "date": preferred_date}


def translate_text(text, target_language):
    r = translate.translate_text(Text=text, SourceLanguageCode="auto", TargetLanguageCode=target_language)
    return {"translated_text": r["TranslatedText"], "source_language": r["SourceLanguageCode"],
            "target_language": r["TargetLanguageCode"]}


# ---------------------------------------------------------------- differentiator 1
# Map words found in a document key or a requirement to a canonical document type.
DOC_TYPES = {
    "emirates_id": ["emirates id", "emirates-id", "national id", "national-id", "id card", "identity", "eid"],
    "passport": ["passport"],
    "trade_license": ["trade license", "trade licence", "business license", "business licence",
                      "business-license", "trade-license", "license", "licence"],
    "tenancy_contract": ["tenancy", "lease", "ejari", "rental contract", "rent contract"],
    "utility_bill": ["utility", "dewa", "electricity", "water bill", "bill"],
    "moa": ["memorandum", "moa", "articles of association"],
    "vehicle_registration": ["vehicle", "mulkiya", "registration card"],
    "photo": ["photo", "photograph"],
    "insurance": ["insurance"],
}


def _doc_type(text):
    t = str(text).lower().replace("_", " ")
    # longest synonym first so "trade license" wins over "license"
    best, best_len = "other", 0
    for dtype, words in DOC_TYPES.items():
        for w in words:
            if w in t and len(w) > best_len:
                best, best_len = dtype, len(w)
    return best


def _required_docs(svc):
    for key in ("required_documents", "requirements", "documents", "required_docs"):
        val = svc.get(key)
        if val:
            if isinstance(val, str):
                return [v.strip() for v in re.split(r"[,;\n]", val) if v.strip()]
            return [str(v.get("name", v)) if isinstance(v, dict) else str(v) for v in val]
    return []


def check_requirements(service_type, provided_documents):
    """provided_documents: list of S3 keys or plain names, e.g. ["samples/national-id.pdf", "lease"]."""
    svc = lookup_service(service_type)
    if "error" in svc:
        return svc
    required = _required_docs(svc)
    provided_types = {_doc_type(d) for d in provided_documents or []}
    missing, satisfied = [], []
    for req in required:
        (satisfied if _doc_type(req) in provided_types else missing).append(req)
    return {
        "service_id": svc.get("service_id"),
        "service_name": svc.get("name"),
        "ready": not missing,
        "required": required,
        "satisfied": satisfied,
        "missing": missing,
        "fee": svc.get("fee"),
        "timeline_days": svc.get("timeline_days"),
    }


# ---------------------------------------------------------------- differentiator 2
DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"]


def _parse_date(s):
    s = str(s).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _norm_name(s):
    s = re.sub(r"[^a-z\s]", " ", str(s).lower())
    tokens = [t for t in s.split() if t not in {"al", "el", "bin", "bint", "ibn", "mr", "mrs", "ms"}]
    return set(tokens)


def _pick(fields, *needles, exclude=()):
    for k, v in fields.items():
        kl = k.lower()
        if any(n in kl for n in needles) and not any(e in kl for e in exclude) and v:
            return v
    return None


def cross_check_documents(document_keys, today=None):
    today = _parse_date(today) if today else date.today()
    issues, per_doc = [], {}
    for key in document_keys:
        fields = extract_document(key)["fields"]
        per_doc[key] = {
            "name": _pick(fields, "name", exclude=("company", "trade", "business", "landlord", "father", "mother")),
            "id_number": _pick(fields, "id number", "id no", "emirates id", "identity", "national id"),
            "expiry": _pick(fields, "expiry", "expiration", "valid until", "valid to", "end date"),
        }

    # name consistency (pairwise against the first document that has a name)
    named = [(k, v["name"]) for k, v in per_doc.items() if v["name"]]
    if len(named) > 1:
        base_key, base = named[0]
        for k, n in named[1:]:
            a, b = _norm_name(base), _norm_name(n)
            if a == b:
                continue
            overlap = len(a & b) / max(1, min(len(a), len(b)))
            issues.append({
                "type": "name_mismatch",
                "severity": "warning" if overlap >= 0.5 else "blocker",
                "documents": [base_key, k],
                "detail": "Name spelling differs between documents" if overlap >= 0.5
                          else "Names do not match between documents",
            })

    # ID number consistency
    ids = [(k, re.sub(r"\D", "", v["id_number"])) for k, v in per_doc.items() if v["id_number"]]
    ids = [(k, i) for k, i in ids if i]
    if len({i for _, i in ids}) > 1:
        issues.append({"type": "id_mismatch", "severity": "blocker",
                       "documents": [k for k, _ in ids], "detail": "ID numbers differ between documents"})

    # expiry
    for k, v in per_doc.items():
        if not v["expiry"]:
            continue
        d = _parse_date(v["expiry"])
        if not d:
            continue
        days = (d - today).days
        if days < 0:
            # An expired trade license is the reason for a renewal, so it is a warning, not a blocker.
            renewable = _doc_type(k) == "trade_license"
            issues.append({"type": "expired", "severity": "warning" if renewable else "blocker",
                           "documents": [k], "expiry_date": d.isoformat(),
                           "detail": f"Document expired {abs(days)} days ago"
                                     + (" - include the license renewal first" if renewable else "")})
        elif days <= EXPIRY_WARN_DAYS:
            issues.append({"type": "expiring_soon", "severity": "warning", "documents": [k],
                           "detail": f"Document expires in {days} days", "expiry_date": d.isoformat()})

    return {
        "documents_checked": list(per_doc.keys()),
        "issues": issues,
        "ok_to_submit": not any(i["severity"] == "blocker" for i in issues),
    }


TOOLS = {
    "extract_document": extract_document,
    "lookup_service": lookup_service,
    "submit_application": submit_application,
    "check_status": check_status,
    "book_appointment": book_appointment,
    "translate_text": translate_text,
    "check_requirements": check_requirements,
    "cross_check_documents": cross_check_documents,
}
