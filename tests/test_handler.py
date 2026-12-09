"""Offline tests for the GovEase tools: fake AWS clients, no account needed.

    python -m pytest tests -q      (or)      python tests/test_handler.py
"""
import importlib
import os
import sys
import types
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent", "lambda_functions", "govease"))


def _blocks(pairs):
    out = []
    for i, (k, v, c) in enumerate(pairs):
        out += [
            {"Id": f"k{i}", "BlockType": "KEY_VALUE_SET", "EntityTypes": ["KEY"], "Confidence": c,
             "Relationships": [{"Type": "CHILD", "Ids": [f"kw{i}"]}, {"Type": "VALUE", "Ids": [f"v{i}"]}]},
            {"Id": f"v{i}", "BlockType": "KEY_VALUE_SET", "EntityTypes": ["VALUE"], "Confidence": c,
             "Relationships": [{"Type": "CHILD", "Ids": [f"vw{i}"]}]},
            {"Id": f"kw{i}", "BlockType": "WORD", "Text": k},
            {"Id": f"vw{i}", "BlockType": "WORD", "Text": v},
        ]
    return out


DOCS = {
    "samples/national-id.pdf": _blocks([("Name:", "Mohammed Al Rashid", 99), ("ID Number", "784-1990-1234567-1", 80),
                                        ("Expiry Date", "20/12/2026", 98)]),
    "samples/business-license.pdf": _blocks([("Owner Name", "Mohamed Rashid", 97), ("Expiry Date", "01/12/2026", 99)]),
    "samples/passport.pdf": _blocks([("Name", "John Smith", 99), ("Expiry Date", "01/01/2026", 99)]),
}
SERVICE = {"service_id": "SVC-LICENSE-RENEW", "name": "Business license renewal", "fee": 500, "timeline_days": 3,
           "required_documents": ["Emirates ID", "Current trade license", "Tenancy contract (Ejari)"]}


class _SSM:
    def get_parameter(self, Name):
        return {"Parameter": {"Value": Name.split("/")[-1]}}


class _TX:
    def analyze_document(self, Document, FeatureTypes):
        return {"Blocks": DOCS[Document["S3Object"]["Name"]]}


class _Table:
    def scan(self):
        return {"Items": [SERVICE]}


class _DDB:
    def Table(self, name):
        return _Table()


def load():
    fake = types.ModuleType("boto3")
    fake.client = lambda name, **k: {"ssm": _SSM(), "textract": _TX(), "translate": object()}[name]
    fake.resource = lambda *a, **k: _DDB()
    with mock.patch.dict(sys.modules, {"boto3": fake}):
        sys.modules.pop("handler", None)
        return importlib.import_module("handler")


h = load()


def test_extract_flags_low_confidence():
    r = h.extract_document("samples/national-id.pdf")
    assert r["document_type"] == "emirates_id"
    assert r["fields"]["Name"] == "Mohammed Al Rashid"
    assert r["low_confidence_fields"] == ["ID Number"]


def test_requirements_lists_missing():
    r = h.check_requirements("license renewal", ["samples/national-id.pdf", "samples/business-license.pdf"])
    assert r["ready"] is False
    assert r["missing"] == ["Tenancy contract (Ejari)"]


def test_requirements_ready_when_all_present():
    r = h.check_requirements("SVC-LICENSE-RENEW", ["samples/national-id.pdf", "trade-license.pdf", "ejari.pdf"])
    assert r["ready"] is True


def test_cross_check_spelling_and_expiry():
    r = h.cross_check_documents(["samples/national-id.pdf", "samples/business-license.pdf"], today="09/12/2026")
    types_ = {i["type"]: i for i in r["issues"]}
    assert types_["name_mismatch"]["severity"] == "warning"       # Mohammed vs Mohamed
    assert types_["expiring_soon"]["severity"] == "warning"       # ID expires in 11 days
    assert types_["expired"]["severity"] == "warning"             # expired license = reason to renew
    assert r["ok_to_submit"] is True


def test_cross_check_blocks_wrong_person_and_expired_passport():
    r = h.cross_check_documents(["samples/national-id.pdf", "samples/passport.pdf"], today="09/12/2026")
    sev = {i["type"]: i["severity"] for i in r["issues"]}
    assert sev["name_mismatch"] == "blocker"
    assert sev["expired"] == "blocker"
    assert r["ok_to_submit"] is False


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
