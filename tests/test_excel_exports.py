"""Excel exports (step 8, D5): the workbooks carry the same results as the API, and are logged."""
from __future__ import annotations

import io

import pytest
from openpyxl import Workbook, load_workbook

from smsf_auditor.config import get_settings


def _wb(client, audit_id, kind):
    r = client.get(f"/audits/{audit_id}/exports/{kind}.xlsx")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    return load_workbook(io.BytesIO(r.content))


def _rows(ws, header_first: str):
    """Rows of the first table on a sheet whose header starts with ``header_first``."""
    rows = list(ws.iter_rows(values_only=True))
    start = next(i for i, r in enumerate(rows) if r and r[0] == header_first)
    out = []
    for r in rows[start + 1:]:
        if not any(v is not None for v in r):
            break
        out.append(dict(zip(rows[start], r)))
    return out


def test_working_papers_workbook(client, demo):
    wp = client.get(f"/audits/{demo['audit_id']}/working-papers").json()
    wb = _wb(client, demo["audit_id"], "working-papers")
    assert wb.sheetnames == ["Index", *[p["ref"] for p in wp["papers"]]]
    assert [r["Ref"] for r in _rows(wb["Index"], "Ref")] == [p["ref"] for p in wp["papers"]]
    for p in wp["papers"]:
        results = _rows(wb[p["ref"]], "Test / item")
        assert [r["Test / item"] for r in results] == [x.get("title") for x in p["results"]]
    assert "SYNTHETIC DATA" in str(wb["Index"]["A4"].value)


def test_findings_register_matches_the_api(client, demo):
    api = client.get(f"/audits/{demo['audit_id']}/findings", params={"include_inactive": True}).json()
    wb = _wb(client, demo["audit_id"], "findings-register")
    rows = _rows(wb["Findings"], "No.")
    assert sorted(r["No."] for r in rows) == sorted(f["id"] for f in api)
    by_id = {f["id"]: f for f in api}
    for r in rows:
        f = by_id[r["No."]]
        assert (r["Rule"], r["Severity"], r["Status"], r["Description"]) == (
            f["rule_id"], f["severity"], f["status"], f["description"])
        assert r["Amount"] == pytest.approx(f["amount"]) if f["amount"] is not None else r["Amount"] is None
        assert r["Citations"] == ("\n".join(c["reference"] for c in f["citations"]) or None)
    summary = client.get(f"/audits/{demo['audit_id']}/summary").json()
    acr = {r["Measure"]: r["Value"] for r in _rows(wb["ACR screening"], "Measure")}
    assert acr["Total value"] == pytest.approx(summary["acr_screening"]["total_value"])


def test_financial_schedules_match_the_records(client, demo):
    aid = demo["audit_id"]
    wb = _wb(client, aid, "financial-schedules")
    assert {"Bank lead", "Transactions", "Investments", "Members", "Reported figures"} <= set(wb.sheetnames)
    txns = client.get(f"/audits/{aid}/transactions").json()
    rows = _rows(wb["Transactions"], "Date")
    assert len(rows) == len(txns)
    assert sum(r["Amount"] for r in rows) == pytest.approx(sum(t["amount"] for t in txns))
    lead = _rows(wb["Bank lead"], "Account")
    assert lead and all(r["Difference"] == pytest.approx(0, abs=0.01) for r in lead)  # synthetic statements agree
    assert sum(r["Transactions"] for r in lead) == len(txns)
    assets = client.get(f"/audits/{aid}/assets").json()
    inv = _rows(wb["Investments"], "Asset")
    assert sum(r["Reported value"] for r in inv) == pytest.approx(sum(a["reported_value"] for a in assets))
    assert len(_rows(wb["Members"], "Member")) == len(client.get(f"/audits/{aid}/members").json())


def test_exports_are_logged_and_unknown_kinds_refused(client, demo):
    assert client.get(f"/audits/{demo['audit_id']}/exports/everything.xlsx").status_code == 404
    log = client.get(f"/audits/{demo['audit_id']}/log").json()
    kinds = {e["detail"].get("kind") for e in log if e["action"] == "export.generated"}
    assert {"working-papers", "findings-register", "financial-schedules"} <= kinds


def test_firm_template_is_used_when_present(client, demo, tmp_path, monkeypatch):
    tpl = Workbook()
    tpl.active.title = "Cover"
    tpl.active["A1"] = "Firm cover sheet"
    tpl.save(tmp_path / "findings-register.xlsx")
    monkeypatch.setattr(get_settings(), "excel_template_dir", tmp_path)
    wb = _wb(client, demo["audit_id"], "findings-register")
    assert wb.sheetnames[0] == "Cover" and wb["Cover"]["A1"].value == "Firm cover sheet"
    assert "Findings" in wb.sheetnames
