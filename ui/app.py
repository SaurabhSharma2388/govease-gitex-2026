"""GovEase web UI: bilingual (English / Arabic, right-to-left), runs locally.

    pip install -r ui/requirements.txt
    streamlit run ui/app.py

Uses your local AWS credentials (~/.aws) to upload documents to the private workshop
documents bucket and to call the deployed GovEaseAgent on Amazon Bedrock AgentCore Runtime.
Set GOVEASE_RUNTIME_ARN if the app cannot find the runtime by name.
"""
import json
import os
import re
import uuid

import boto3
import streamlit as st

REGION = os.environ.get("AWS_REGION", "us-west-2")

T = {
    "en": {
        "title": "GovEase",
        "tag": "Typing centres fill the forms. GovEase makes sure they're never rejected.",
        "citizen": "Citizen ID", "upload": "Upload documents (Emirates ID, trade license, tenancy contract, ...)",
        "uploaded": "Documents attached", "ask": "What do you need? e.g. Renew my business license and change my address",
        "thinking": "GovEase is checking your documents and requirements...", "lang": "Language",
        "samples": "Or use the kit's sample documents", "new": "New conversation",
        "err": "Could not reach the agent",
    },
    "ar": {
        "title": "جوف إيز",
        "tag": "مراكز الطباعة تملأ النماذج. جوف إيز يتأكد أنها لا تُرفض أبداً.",
        "citizen": "رقم المواطن", "upload": "ارفع المستندات (الهوية الإماراتية، الرخصة التجارية، عقد الإيجار، ...)",
        "uploaded": "المستندات المرفقة", "ask": "ماذا تحتاج؟ مثلاً: تجديد رخصتي التجارية وتغيير عنواني",
        "thinking": "جوف إيز يراجع مستنداتك والمتطلبات...", "lang": "اللغة",
        "samples": "أو استخدم المستندات النموذجية", "new": "محادثة جديدة",
        "err": "تعذر الوصول إلى الوكيل",
    },
}


@st.cache_resource
def aws():
    return {
        "ssm": boto3.client("ssm", region_name=REGION),
        "s3": boto3.client("s3", region_name=REGION),
        "rt": boto3.client("bedrock-agentcore", region_name=REGION),
    }


@st.cache_data(ttl=3600)
def docs_bucket():
    return aws()["ssm"].get_parameter(Name="/app/workshop/govease/documents-bucket")["Parameter"]["Value"]


@st.cache_data(ttl=3600)
def runtime_arn():
    if os.environ.get("GOVEASE_RUNTIME_ARN"):
        return os.environ["GOVEASE_RUNTIME_ARN"]
    ctl = boto3.client("bedrock-agentcore-control", region_name=REGION)
    token = None
    while True:
        resp = ctl.list_agent_runtimes(**({"nextToken": token} if token else {}))
        for r in resp.get("agentRuntimes", []):
            if "GovEaseAgent" in r.get("agentRuntimeName", ""):
                return r["agentRuntimeArn"]
        token = resp.get("nextToken")
        if not token:
            raise RuntimeError("GovEaseAgent runtime not found; set GOVEASE_RUNTIME_ARN")


@st.cache_data(ttl=3600)
def sample_keys():
    try:
        resp = aws()["s3"].list_objects_v2(Bucket=docs_bucket(), Prefix="samples/")
        return [o["Key"] for o in resp.get("Contents", []) if not o["Key"].endswith("/")]
    except Exception:
        return []


def invoke(prompt, actor_id, keys, session_id):
    payload = {"prompt": prompt, "actor_id": actor_id}
    if keys:
        payload["document_keys"] = keys
    resp = aws()["rt"].invoke_agent_runtime(
        agentRuntimeArn=runtime_arn(),
        runtimeSessionId=session_id,
        payload=json.dumps(payload).encode("utf-8"),
    )
    body = resp["response"].read().decode("utf-8")
    if "text/event-stream" in resp.get("contentType", ""):
        body = "".join(l[5:].strip() for l in body.splitlines() if l.startswith("data:"))
    try:
        out = json.loads(body)
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        return body


# ------------------------------------------------------------------ page
st.set_page_config(page_title="GovEase", page_icon="🏛️", layout="centered")
lang = st.sidebar.radio("Language / اللغة", ["en", "ar"], format_func=lambda x: "English" if x == "en" else "العربية")
t = T[lang]
if lang == "ar":
    st.markdown("<style>.stApp, .stChatMessage, .stMarkdown, textarea, input {direction: rtl; text-align: right;}</style>",
                unsafe_allow_html=True)

if "session_id" not in st.session_state:
    st.session_state.session_id = f"govease-{uuid.uuid4()}"   # >= 33 chars, required by AgentCore
    st.session_state.messages = []
    st.session_state.doc_keys = []

st.title(t["title"])
st.caption(t["tag"])

actor_id = st.sidebar.text_input(t["citizen"], value="CIT-01")
if st.sidebar.button(t["new"]):
    for k in ("session_id", "messages", "doc_keys"):
        st.session_state.pop(k, None)
    st.rerun()

files = st.sidebar.file_uploader(t["upload"], type=["pdf", "png", "jpg", "jpeg"], accept_multiple_files=True)
for f in files or []:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", f.name)
    key = f"uploads/{re.sub(r'[^A-Za-z0-9-]', '', actor_id)}/{safe}"
    if key not in st.session_state.doc_keys:
        aws()["s3"].put_object(Bucket=docs_bucket(), Key=key, Body=f.getvalue())  # bucket default encryption applies
        st.session_state.doc_keys.append(key)

picked = st.sidebar.multiselect(t["samples"], sample_keys())
keys = list(dict.fromkeys(st.session_state.doc_keys + picked))
if keys:
    st.sidebar.write(f"**{t['uploaded']}**")
    for k in keys:
        st.sidebar.write("📄 " + k.split("/")[-1])

for m in st.session_state.messages:
    st.chat_message(m["role"]).markdown(m["content"])

if prompt := st.chat_input(t["ask"]):
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.chat_message("user").markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner(t["thinking"]):
            try:
                answer = invoke(prompt, actor_id, keys, st.session_state.session_id)
            except Exception as e:  # show the error class only, never payload contents
                answer = f"⚠️ {t['err']}: {type(e).__name__}: {e}"
        st.markdown(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})
