"""End-to-end: synthetic documents through extraction, tests, findings, review, reports and sign-off."""

EXPECTED = {
    "B-R8.02B": "Harbour Street",       # property valuation evidence gap / +23% movement
    "B-S65": "J CHEN",                   # loan to son
    "B-IHA": "6.90%",                    # in-house assets over 5%
    "B-S62": "6,430.00",                 # personal expenses
    "B-R1.06": "Shortfall 5,000.00",     # minimum pension
    "FIN-CASH-REC": "1,250.00",          # cash difference
    "B-R13.18AA": "residence",           # artwork at home, uninsured
    "AN-DUPLICATE": "3,300.00",          # duplicate accounting fee
    "B-R4.09": "2023-09-15",             # stale strategy, no insurance
    "B-S104A": "David Chen",             # missing trustee declaration
    "AN-CUTOFF": "30 June",              # year-end share purchase
}


def test_all_planted_issues_found(client, demo):
    findings = client.get(f"/audits/{demo['audit_id']}/findings").json()
    for rule_id, needle in EXPECTED.items():
        assert any(f["rule_id"] == rule_id and needle in f["description"] for f in findings), rule_id
    for f in findings:
        assert f["evidence"] or f["kind"] == "insufficient_evidence" or f["rule_id"] in {"B-R4.09", "B-S104A",
                                                                                          "B-R1.06", "B-R13.18AA"}
        assert f["citations"], f["rule_id"]


def test_no_false_positive_on_clean_items(client, demo):
    checks = client.get(f"/audits/{demo['audit_id']}/checks").json()
    clean = {"FIN-BANK-INTEGRITY", "FIN-INVEST-REC", "FIN-SOFP-NET", "FIN-OPERATING", "FIN-CONTRIB-REC",
             "FIN-BENEFIT-REC", "B-S66", "B-S67", "B-R7.04", "B-R4.09A"}
    for c in checks:
        if c["rule_id"] in clean:
            assert c["outcome"] == "no_exception", (c["rule_id"], c["summary"])


def test_outcomes_never_claim_compliance(client, demo):
    checks = client.get(f"/audits/{demo['audit_id']}/checks").json()
    assert {c["outcome"] for c in checks} <= {"exception", "no_exception", "insufficient_evidence", "not_applicable"}
    for c in checks:
        assert "is compliant" not in c["summary"].lower()


def test_acr_screening(client, demo):
    s = client.get(f"/audits/{demo['audit_id']}/summary").json()
    acr = s["acr_screening"]
    assert acr["suggest_auditor_consider_acr"] is True
    assert acr["total_value"] > 30_000
    rows = {r["provision"]: r["automated_result"] for r in s["provision_matrix"]}
    assert rows["SISA s65"] == "exception" and rows["SISA s105"] == "not_tested"


def test_review_survives_rerun(client, demo):
    aid = demo["audit_id"]
    f = client.get(f"/audits/{aid}/findings").json()[0]
    r = client.patch(f"/findings/{f['id']}", json={"status": "confirmed", "auditor_notes": "Vouched"},
                     headers={"X-User": "Test Auditor"})
    assert r.status_code == 200
    assert client.post(f"/audits/{aid}/run").json()["new_findings"] == 0
    again = next(x for x in client.get(f"/audits/{aid}/findings").json() if x["id"] == f["id"])
    assert again["status"] == "confirmed" and again["reviewed_by"] == "Test Auditor"
    actions = [e["action"] for e in client.get(f"/audits/{aid}/log").json()]
    assert "finding.reviewed" in actions and actions.count("audit.tests_run") >= 2


def test_duplicate_upload_rejected(client, demo):
    from smsf_auditor.synthetic import generator as g

    name, data = g.documents()[0]
    r = client.post(f"/audits/{demo['audit_id']}/documents", files={"file": (name, data, "application/pdf")})
    assert r.status_code == 409


def test_reports_render(client, demo):
    for kind in ("audit-report", "acr", "management-letter", "working-papers"):
        r = client.get(f"/audits/{demo['audit_id']}/reports/{kind}.pdf")
        assert r.status_code == 200 and r.content.startswith(b"%PDF"), kind


def test_sign_off_gated_then_locked(client, demo):
    aid = demo["audit_id"]
    body = {"auditor_name": "Test Auditor", "auditor_san": "100000001", "part_a_opinion": "qualified",
            "part_b_opinion": "qualified", "opinion_basis": "Basis recorded by the auditor.", "declaration": True}
    r = client.post(f"/audits/{aid}/sign-off", json=body)
    assert r.status_code == 422
    problems = " ".join(r.json()["detail"]["problems"])
    assert "Independence" in problems and "high-severity" in problems and "confirmed" in problems

    client.patch(f"/audits/{aid}", json={"independence_confirmed": True})
    client.put(f"/audits/{aid}/financials", json={"figures": {}, "confirm": True})
    for f in client.get(f"/audits/{aid}/findings").json():
        if f["severity"] == "high" and f["status"] == "open":
            client.patch(f"/findings/{f['id']}", json={"status": "confirmed"})
    r = client.post(f"/audits/{aid}/sign-off", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["part_a_opinion"] == "qualified"
    assert client.post(f"/audits/{aid}/run").status_code == 409  # locked after sign-off
