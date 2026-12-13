"""Streamlit front end for the SMSF Audit Assistant.

Run: streamlit run ui/app.py   (with the API running on API_URL, default http://localhost:8000)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api  # noqa: E402
from theme import (CSS, OUTCOME, RISK_BG, SERIES_BLUE, SEVERITY, STATUS, chip, kpi, mini,  # noqa: E402
                   outcome_chip, row_item, severity_chip)

st.set_page_config(page_title="SMSF Audit Assistant", page_icon="🛡️", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)

PAGES = ["Dashboard", "Engagements", "Documents", "Financial Audit", "Compliance (Part B)", "Anomalies",
         "Findings Review", "Working Papers & Reports", "Knowledge Base", "Audit Trail"]
NOT_AN_OPINION = ("Automated results support the approved SMSF auditor's work. They are not an audit opinion and "
                  "do not conclude whether the fund complied.")


def money(v) -> str:
    return "-" if v is None else f"${v:,.2f}"


def header(title: str, sub: str):
    st.markdown(f'<h1 class="page">{title}</h1><div class="page-sub">{sub}</div>', unsafe_allow_html=True)


def show_error(exc: Exception):
    if isinstance(exc, api.APIError):
        d = exc.detail
        if isinstance(d, dict) and d.get("problems"):
            st.error(d.get("message", "Request failed"))
            for p in d["problems"]:
                st.markdown(f"- {p}")
        else:
            st.error(f"{d}")
    else:
        st.error(f"Cannot reach the API at {api.API_URL}: {exc}")


@st.cache_data(ttl=5, show_spinner=False)
def cached(path: str, _v: int = 0):
    return api.get(path)


def bump():
    st.session_state["v"] = st.session_state.get("v", 0) + 1
    cached.clear()


def fetch(path: str):
    return cached(path, st.session_state.get("v", 0))


# --------------------------------------------------------------------------- sidebar

with st.sidebar:
    st.markdown('<div class="brand">SMSF<span>.</span>AUDIT</div>'
                '<div class="brand-sub">AI-assisted audit support for approved SMSF auditors</div>',
                unsafe_allow_html=True)
    page = st.radio("Navigation", PAGES, label_visibility="collapsed")
    st.divider()
    st.text_input("Signed in as", key="user", value=st.session_state.get("user", "auditor"),
                  help="Recorded against every action in the audit trail. Replace with real authentication "
                       "before using client data.")
    try:
        health = api.get("/health")
        llm = health["llm_provider"]
        st.markdown(f'<div style="display:flex;justify-content:space-between;color:#9c9c9c;font-size:.85rem">'
                    f'<span>API</span><span style="color:#efefef">Online<span class="status-dot"></span></span></div>'
                    f'<div style="color:#9c9c9c;font-size:.8rem;margin-top:6px">LLM: {llm} · OCR: '
                    f'{"on" if health["ocr_available"] else "off"} · RAG: {health["rag_backend"]} '
                    f'({health["knowledge_passages"]} passages)</div>', unsafe_allow_html=True)
    except Exception as exc:  # noqa: BLE001
        health = None
        st.error(f"API offline ({api.API_URL})")


if health is None:
    header("SMSF Audit Assistant", "The backend API is not reachable.")
    st.code("uvicorn smsf_auditor.api.main:app --reload", language="bash")
    st.stop()

# --------------------------------------------------------------------------- engagement selector

audits = fetch("/audits")
funds = {f["id"]: f for f in fetch("/funds")}
labels = {a["id"]: f"{funds[a['fund_id']]['name']} · FY{a['financial_year']}" for a in audits if a["fund_id"] in funds}

top = st.columns([3, 1.2, 1.2])
with top[0]:
    if labels:
        ids = list(labels)
        current = st.session_state.get("audit_id")
        idx = ids.index(current) if current in ids else 0
        audit_id = st.selectbox("Engagement", ids, index=idx, format_func=lambda i: labels[i],
                                label_visibility="collapsed")
        st.session_state["audit_id"] = audit_id
    else:
        audit_id = None
        st.info("No engagements yet. Load the synthetic demo or create one under Engagements.")
with top[1]:
    if st.button("Load synthetic demo", use_container_width=True,
                 help="Creates a fictional fund, renders its documents as PDFs, ingests them and runs every test."):
        with st.spinner("Generating documents, extracting and testing..."):
            try:
                res = api.post("/demo/seed")
                st.session_state["audit_id"] = res["audit_id"]
                bump()
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                show_error(exc)
with top[2]:
    if audit_id and st.button("Run all tests", type="primary", use_container_width=True):
        with st.spinner("Running financial, compliance and anomaly tests..."):
            try:
                api.post(f"/audits/{audit_id}/run")
                bump()
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                show_error(exc)


def need_audit():
    if not audit_id:
        st.stop()


# --------------------------------------------------------------------------- pages


def page_dashboard():
    need_audit()
    s = fetch(f"/audits/{audit_id}/summary")
    audit = fetch(f"/audits/{audit_id}")
    updated = (dt.datetime.fromisoformat(s["last_run_at"]).astimezone().strftime("%d %b %Y %I:%M %p")
               if s["last_run_at"] else "not yet run")
    c1, c2 = st.columns([3, 1])
    with c1:
        header("Compliance & Risk Dashboard", f"{s['fund']} · {s['period']} · status: {s['status'].replace('_', ' ')}")
    with c2:
        st.markdown(f'<div class="card" style="padding:12px 18px;text-align:center">Tests last run<br>'
                    f'<b>{updated}</b></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="notice">⚠ {NOT_AN_OPINION}</div>', unsafe_allow_html=True)

    risk, fnd, chk, docs, fin = s["risk"], s["findings"], s["checks"], s["documents"], s["financials"]
    part_b_exc = sum(r["exceptions"] for r in s["provision_matrix"])
    k = st.columns(4)
    k[0].markdown(kpi("Automated risk indicator", f"{risk['score']}", f"{risk['label']} · prioritisation aid",
                      "✱", "", hero_bg=RISK_BG[risk["label"]]), unsafe_allow_html=True)
    k[1].markdown(kpi("Findings awaiting review", str(fnd["awaiting_review"]), f"of {fnd['active']} active findings",
                      "!", STATUS["serious"], value_color=STATUS["serious"]), unsafe_allow_html=True)
    k[2].markdown(kpi("Part B exceptions", str(part_b_exc), "across SIS provisions tested", "§", SERIES_BLUE,
                      value_color="#7fb5f5"), unsafe_allow_html=True)
    k[3].markdown(kpi("Evidence coverage", f"{docs['evidence_coverage']:.0%}",
                      f"{docs['total']} documents · {len(docs['missing_types'])} type(s) missing", "✓", STATUS["good"],
                      value_color=STATUS["good"]), unsafe_allow_html=True)
    st.write("")
    m = st.columns(3)
    m[0].markdown(mini("Performance materiality", money(fin["performance_materiality"]), "◎"), unsafe_allow_html=True)
    m[1].markdown(mini("Insufficient-evidence items", str(fnd["insufficient_evidence"]), "?"), unsafe_allow_html=True)
    m[2].markdown(mini("Automated tests run", str(chk["total"]), "✓"), unsafe_allow_html=True)
    st.write("")

    left, right = st.columns([1.9, 1.1])
    with left:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Test outcomes by module</div>'
                        '<div class="panel-sub">Count of automated test results</div>', unsafe_allow_html=True)
            mods = ["financial", "compliance", "anomaly"]
            names = {"financial": "Financial (Part A)", "compliance": "Compliance (Part B)", "anomaly": "Analytics"}
            fig = go.Figure()
            for outcome in ["exception", "insufficient_evidence", "no_exception", "not_applicable"]:
                label, color, _ = OUTCOME[outcome]
                vals = [chk["by_module"].get(md, {}).get(outcome, 0) for md in mods]
                fig.add_bar(y=[names[md] for md in mods], x=vals, name=label, orientation="h",
                            marker=dict(color=color, line=dict(color="#161618", width=2)),
                            hovertemplate=f"%{{y}}<br>{label}: %{{x}}<extra></extra>")
            fig.update_layout(barmode="stack", height=230, margin=dict(l=0, r=10, t=10, b=0),
                              paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                              font=dict(color="#d9d9d9"), bargap=0.45,
                              legend=dict(orientation="h", y=-0.25, x=0, font=dict(size=11), traceorder="normal"),
                              xaxis=dict(gridcolor="#26262a", zeroline=False, dtick=5),
                              yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
            if s["asset_mix"]:
                st.markdown('<div class="panel-title" style="font-size:1rem">Asset mix at year end</div>',
                            unsafe_allow_html=True)
                mix = sorted(s["asset_mix"].items(), key=lambda kv: kv[1])
                total = sum(v for _, v in mix) or 1
                fig2 = go.Figure(go.Bar(
                    y=[k_.replace("_", " ").title() for k_, _ in mix], x=[v for _, v in mix], orientation="h",
                    marker=dict(color=SERIES_BLUE, line=dict(color="#161618", width=2)),
                    text=[f"{v / total:.0%}" for _, v in mix], textposition="outside",
                    textfont=dict(color="#d9d9d9"), hovertemplate="%{y}: $%{x:,.0f}<extra></extra>"))
                fig2.update_layout(height=40 + 34 * len(mix), margin=dict(l=0, r=40, t=4, b=0),
                                   paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                   font=dict(color="#d9d9d9"), bargap=0.4,
                                   xaxis=dict(gridcolor="#26262a", tickprefix="$", tickformat=",.0s"))
                st.plotly_chart(fig2, use_container_width=True, config={"displayModeBar": False})
    with right:
        with st.container(border=True):
            st.markdown(f'<div style="display:flex;justify-content:space-between;align-items:start">'
                        f'<div><div class="panel-title">Active findings</div><div class="panel-sub">By severity</div>'
                        f'</div><span class="pill-total">{fnd["active"]} total</span></div>', unsafe_allow_html=True)
            html = "".join(row_item(SEVERITY[sev][0], str(fnd["by_severity"].get(sev, 0)), SEVERITY[sev][1],
                                    SEVERITY[sev][2]) for sev in ["high", "medium", "low"])
            st.markdown(html, unsafe_allow_html=True)
        with st.container(border=True):
            acr = s["acr_screening"]
            flag = acr["suggest_auditor_consider_acr"]
            st.markdown('<div class="panel-title">Contravention report screening</div>'
                        '<div class="panel-sub">ACR-style criteria · screening aid only</div>', unsafe_allow_html=True)
            st.markdown(
                row_item("Potential contraventions", str(acr["candidate_count"]), STATUS["critical"], "§")
                + row_item("Total value", money(acr["total_value"]), STATUS["serious"], "$")
                + row_item("Share of total assets", f"{acr['pct_of_total_assets']:.1%}", STATUS["warning"], "%"),
                unsafe_allow_html=True)
            st.markdown(chip("Criteria met: auditor to consider an ACR", STATUS["critical"], "!") if flag
                        else chip("No screening criteria met", STATUS["good"], "✓"), unsafe_allow_html=True)
            for c in acr["fund_level_criteria"]:
                st.caption(f"• {c}")

    st.markdown('<h3 style="margin-top:1.2rem">Part B provisions - automated results</h3>', unsafe_allow_html=True)
    rows = s["provision_matrix"]
    half = (len(rows) + 1) // 2
    cols = st.columns(2)
    for col, chunk in zip(cols, [rows[:half], rows[half:]]):
        html = "".join(f'<div class="row-item"><div class="name"><b>{r["provision"]}</b> '
                       f'<span style="color:#9c9c9c">{r["title"]}</span></div>{outcome_chip(r["automated_result"])}</div>'
                       for r in chunk)
        col.markdown(f'<div class="card" style="padding:8px 18px">{html}</div>', unsafe_allow_html=True)

    st.markdown('<h3 style="margin-top:1.2rem">Financial position</h3>', unsafe_allow_html=True)
    b = st.columns(3)
    b[0].markdown(kpi("Total assets", money(fin["total_assets"]), "per financial statements", "Σ", SERIES_BLUE),
                  unsafe_allow_html=True)
    b[1].markdown(kpi("Net assets", money(fin["net_assets"]),
                      "figures confirmed by auditor" if fin["confirmed"] else "extracted - awaiting confirmation",
                      "=", STATUS["good"] if fin["confirmed"] else STATUS["warning"]), unsafe_allow_html=True)
    b[2].markdown(kpi("Transactions analysed", f"{s['transactions']:,}", "from bank statements", "⇄", SERIES_BLUE),
                  unsafe_allow_html=True)
    if audit["signed_off_at"]:
        st.success(f"Signed off by {audit['signed_off_by']} - Part A: {audit['part_a_opinion']}, "
                   f"Part B: {audit['part_b_opinion']}")


def page_engagements():
    header("Engagements", "Fund profiles, audit engagements, auditor details and independence")
    tab1, tab2, tab3 = st.tabs(["Current engagement", "New fund", "New audit"])
    with tab1:
        if not audit_id:
            st.info("Select or create an engagement.")
        else:
            a = fetch(f"/audits/{audit_id}")
            f = funds[a["fund_id"]]
            c1, c2 = st.columns(2)
            with c1:
                st.subheader(f["name"])
                st.markdown(f"**Data classification:** {chip(f['data_classification'], STATUS['warning'] if f['data_classification'] == 'client' else SERIES_BLUE)}",
                            unsafe_allow_html=True)
                st.caption("Text from 'client' funds is only ever read by a local model (Ollama on this "
                           "machine or the private network), never a cloud AI.")
                st.write(f"ABN {f['abn'] or '-'} · Trustee type: {f['trustee_type']} "
                         f"{('(' + f['corporate_trustee_name'] + ')') if f['corporate_trustee_name'] else ''} · "
                         f"Established {f['establishment_date'] or '-'}")
                st.markdown("**Members**")
                st.dataframe(pd.DataFrame(f["members"]).drop(columns=["id"], errors="ignore"), hide_index=True,
                             use_container_width=True)
                st.markdown("**Trustees / directors**")
                st.dataframe(pd.DataFrame(f["trustees"]), hide_index=True, use_container_width=True)
                st.markdown("**Related parties** (used for related-party matching): " +
                            (", ".join(f["related_parties"]) or "none recorded"))
            with c2:
                st.subheader(f"Audit FY{a['financial_year']}")
                with st.form("audit_details"):
                    name = st.text_input("Approved SMSF auditor", a["auditor_name"] or "")
                    san = st.text_input("SMSF Auditor Number (SAN)", a["auditor_san"] or "")
                    ind = st.checkbox("I confirm I am independent of this fund and its trustees (APES 110), and that "
                                      "neither I nor my firm prepared its financial statements",
                                      a["independence_confirmed"])
                    notes = st.text_area("Independence notes / threats and safeguards", a["independence_notes"] or "")
                    el = st.checkbox("Signed engagement letter received", a["engagement_letter_received"])
                    rl = st.checkbox("Trustee representation letter received", a["representation_letter_received"])
                    pr = st.checkbox("Prior-year contravention reported and not yet rectified",
                                     a["prior_year_unrectified_contraventions"])
                    mat = st.number_input("Performance materiality (% of net assets)", 0.1, 10.0,
                                          a["materiality_pct"] * 100, 0.1)
                    if st.form_submit_button("Save engagement details", type="primary"):
                        try:
                            api.patch(f"/audits/{audit_id}", {
                                "auditor_name": name or None, "auditor_san": san or None,
                                "independence_confirmed": ind, "independence_notes": notes or None,
                                "engagement_letter_received": el, "representation_letter_received": rl,
                                "prior_year_unrectified_contraventions": pr, "materiality_pct": mat / 100})
                            bump()
                            st.success("Saved.")
                        except Exception as exc:  # noqa: BLE001
                            show_error(exc)
    with tab2:
        with st.form("new_fund"):
            st.markdown("Start with **synthetic** data. Real client records need authentication, access controls "
                        "and a privacy assessment first.")
            name = st.text_input("Fund name")
            c1, c2, c3 = st.columns(3)
            abn = c1.text_input("ABN")
            ttype = c2.selectbox("Trustee type", ["corporate", "individual"])
            corp = c3.text_input("Corporate trustee name")
            est = c1.date_input("Establishment date", value=dt.date(2015, 7, 1), min_value=dt.date(1980, 1, 1))
            cls = c2.selectbox("Data classification", ["client"], help="Only the synthetic data generator makes synthetic funds")
            members = st.data_editor(pd.DataFrame([{"name": "", "date_of_birth": None, "tfn_provided": True,
                                                    "condition_of_release_met": None, "is_trustee": True}]),
                                     num_rows="dynamic", use_container_width=True,
                                     column_config={"date_of_birth": st.column_config.DateColumn("date_of_birth")})
            related = st.text_area("Related parties (one per line): relatives, related companies and trusts")
            if st.form_submit_button("Create fund", type="primary") and name:
                mem = [{k: (v.isoformat() if isinstance(v, (dt.date, pd.Timestamp)) else (None if pd.isna(v) else v))
                        for k, v in r.items()} for r in members.to_dict("records") if r.get("name")]
                body = {"name": name, "abn": abn or None, "trustee_type": ttype, "corporate_trustee_name": corp or None,
                        "establishment_date": est.isoformat(), "data_classification": cls,
                        "trustees": [{"name": m["name"], "is_member": True} for m in mem if m.get("is_trustee")],
                        "related_parties": [x.strip() for x in related.splitlines() if x.strip()], "members": mem}
                try:
                    fund = api.post("/funds", json=body)
                    bump()
                    st.success(f"Created fund #{fund['id']}. Now create an audit for it.")
                except Exception as exc:  # noqa: BLE001
                    show_error(exc)
    with tab3:
        if not funds:
            st.info("Create a fund first.")
        else:
            with st.form("new_audit"):
                fid = st.selectbox("Fund", list(funds), format_func=lambda i: funds[i]["name"])
                fy = st.number_input("Financial year (year ending 30 June)", 2015, 2100, 2026)
                if st.form_submit_button("Create audit", type="primary"):
                    try:
                        a = api.post("/audits", json={"fund_id": fid, "financial_year": int(fy)})
                        st.session_state["audit_id"] = a["id"]
                        bump()
                        st.rerun()
                    except Exception as exc:  # noqa: BLE001
                        show_error(exc)


def page_documents():
    need_audit()
    header("Document Intelligence", "Upload, extract, classify and parse audit evidence")
    types = fetch("/reference/doc-types")
    with st.container(border=True):
        files = st.file_uploader("Upload bank statements, financial statements, investment statements, valuations, "
                                 "minutes, invoices... (PDF, scanned images, CSV)",
                                 type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "csv", "txt"],
                                 accept_multiple_files=True)
        force = st.selectbox("Document type", ["Auto-detect"] + list(types), format_func=lambda t: types.get(t, t))
        if files and st.button("Process documents", type="primary"):
            for f in files:
                try:
                    data = {"doc_type": force} if force != "Auto-detect" else None
                    d = api.post(f"/audits/{audit_id}/documents", files={"file": (f.name, f.getvalue(), f.type)},
                                 data=data)
                    st.success(f"{f.name}: {types.get(d['doc_type'], d['doc_type'])} "
                               f"({d['classification_method']}, parse: {d['parse_method']})")
                except Exception as exc:  # noqa: BLE001
                    show_error(exc)
            bump()
            st.info("Re-run the tests to include the new evidence.")
    docs = fetch(f"/audits/{audit_id}/documents")
    if not docs:
        return
    df = pd.DataFrame(docs)[["id", "filename", "doc_type", "classification_method", "page_count",
                             "extraction_method", "parse_method", "uploaded_at"]]
    df["doc_type"] = df["doc_type"].map(lambda t: types.get(t, t))
    st.dataframe(df, hide_index=True, use_container_width=True)
    llm_docs = [d for d in docs if d["parse_method"] == "llm"]
    if llm_docs:
        st.warning(f"{len(llm_docs)} document(s) were read by the LLM. Check their figures against the source.")
    sel = st.selectbox("Inspect document", [d["id"] for d in docs],
                       format_func=lambda i: next(d["filename"] for d in docs if d["id"] == i))
    d = api.get(f"/documents/{sel}")
    c1, c2 = st.columns([1, 1])
    with c1:
        st.markdown(f"**{d['filename']}** · {types.get(d['doc_type'])} · {d['page_count']} page(s) · "
                    f"sha256 `{d['sha256'][:16]}…`")
        for m in d["parse_messages"]:
            st.caption(f"• {m}")
        new_type = st.selectbox("Correct the classification", list(types), index=list(types).index(d["doc_type"]),
                                format_func=lambda t: types[t], key=f"rc{sel}")
        b1, b2, b3 = st.columns(3)
        if b1.button("Re-process", disabled=new_type == d["doc_type"]):
            try:
                api.post(f"/documents/{sel}/reclassify", json={"doc_type": new_type})
                bump()
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                show_error(exc)
        b2.download_button("Original", api.get(f"/documents/{sel}/file"), file_name=d["filename"])
        if b3.button("Delete"):
            api.delete(f"/documents/{sel}")
            bump()
            st.rerun()
        st.markdown("**Extracted data**")
        st.json(d["extracted"], expanded=False)
    with c2:
        pg = st.number_input("Page", 1, max(1, len(d["pages"])), 1) if d["pages"] else 1
        st.text_area("Extracted text", d["pages"][pg - 1] if d["pages"] else "", height=420)


def checks_table(checks: list[dict]):
    order = {"exception": 0, "insufficient_evidence": 1, "no_exception": 2, "not_applicable": 3}
    for c in sorted(checks, key=lambda c: order.get(c["outcome"], 9)):
        with st.expander(f"{OUTCOME[c['outcome']][2]}  {c['title']}  ·  {c['rule_id']}",
                         expanded=c["outcome"] == "exception"):
            st.markdown(f"{outcome_chip(c['outcome'])} &nbsp; <span style='color:#9c9c9c'>{c['provisions'] or ''}"
                        f"</span>", unsafe_allow_html=True)
            st.write(c["summary"])
            if c["evidence"]:
                st.markdown("**Evidence**")
                for e in c["evidence"]:
                    loc = f"{e.get('filename') or 'record'}" + (f" p.{e['page']}" if e.get("page") else "")
                    val = f" · {e['value']:,.2f}" if isinstance(e.get("value"), (int, float)) else (
                        f" · {e['value']}" if e.get("value") else "")
                    st.caption(f"📄 {loc}: {e.get('description')}{val}")
            if c["details"]:
                with st.popover("Calculation details"):
                    st.json(c["details"])


def page_financial():
    need_audit()
    header("Financial Audit (Part A)", "Reconciliations, statement integrity and member roll-forwards")
    a = fetch(f"/audits/{audit_id}")
    tabs = st.tabs(["Test results", "Financial statement figures", "Transactions", "Members"])
    with tabs[0]:
        checks_table(api.get(f"/audits/{audit_id}/checks", module="financial"))
    with tabs[1]:
        st.markdown("Figures extracted from the financial statements. Correct any extraction errors, then confirm. "
                    "Sign-off requires confirmed figures.")
        figs = a["reported_financials"]
        if not figs:
            st.info("Upload the financial statements.")
        else:
            df = pd.DataFrame([{"key": k, "label": v.get("label", k), "current": v.get("current"),
                                "prior": v.get("prior"), "page": v.get("page")} for k, v in figs.items()])
            edited = st.data_editor(df, hide_index=True, use_container_width=True, disabled=["key", "label", "prior", "page"],
                                    column_config={"current": st.column_config.NumberColumn(format="%.2f")})
            st.markdown(chip("Confirmed by auditor", STATUS["good"], "✓") if a["financials_confirmed"]
                        else chip("Awaiting confirmation", STATUS["warning"], "!"), unsafe_allow_html=True)
            if st.button("Save corrections and confirm figures", type="primary"):
                changed = {r["key"]: r["current"] for r, o in zip(edited.to_dict("records"), df.to_dict("records"))
                           if r["current"] != o["current"]}
                try:
                    api.put(f"/audits/{audit_id}/financials", {"figures": changed, "confirm": True})
                    bump()
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    show_error(exc)
    with tabs[2]:
        tx = api.get(f"/audits/{audit_id}/transactions")
        if tx:
            df = pd.DataFrame(tx)
            st.caption("Categories drive the tests. Correct a category, then re-run the tests.")
            cats = sorted(set(df["category"]) | {"contribution", "pension_payment", "lump_sum_benefit", "dividend",
                                                  "interest", "rent", "distribution", "tax", "audit_fee",
                                                  "accounting_fee", "insurance", "investment_purchase",
                                                  "investment_sale", "property_expense", "personal_expense", "loan",
                                                  "transfer", "rollover", "uncategorised", "refund_or_reversal"})
            edited = st.data_editor(df[["id", "txn_date", "description", "amount", "balance", "category", "page"]],
                                    hide_index=True, use_container_width=True, height=420,
                                    disabled=["id", "txn_date", "description", "amount", "balance", "page"],
                                    column_config={"category": st.column_config.SelectboxColumn(options=cats),
                                                   "amount": st.column_config.NumberColumn(format="%.2f"),
                                                   "balance": st.column_config.NumberColumn(format="%.2f")})
            if st.button("Save category changes"):
                for r, o in zip(edited.to_dict("records"), df.to_dict("records")):
                    if r["category"] != o["category"]:
                        api.patch(f"/transactions/{r['id']}", {"category": r["category"]})
                bump()
                st.success("Saved. Re-run the tests.")
            summary = df.groupby("category")["amount"].agg(["count", "sum"]).sort_values("sum")
            st.dataframe(summary.style.format({"sum": "{:,.2f}"}), use_container_width=True)
        else:
            st.info("No bank transactions extracted yet.")
    with tabs[3]:
        rows = api.get(f"/audits/{audit_id}/members")
        for r in rows:
            m, b = r["member"], r["balance"]
            st.markdown(f"**{m['name']}** · DOB {m['date_of_birth'] or '-'} · TFN "
                        f"{'provided' if m['tfn_provided'] else 'not provided'} · condition of release: "
                        f"{ {True: 'met', False: 'not met', None: 'not evidenced'}[m['condition_of_release_met']] }")
            if b:
                keys = ["phase", "opening_balance", "concessional_contributions", "non_concessional_contributions",
                        "investment_earnings", "lump_sum_benefits", "pension_payments", "taxes_and_expenses",
                        "closing_balance", "pension_balance_1_july"]
                st.dataframe(pd.DataFrame([{k: b[k] for k in keys}]), hide_index=True, use_container_width=True)


def page_compliance():
    need_audit()
    header("Compliance Engine (Part B)", "Deterministic tests against SISA and SISR")
    st.markdown(f'<div class="notice">⚠ {NOT_AN_OPINION} "No exception identified" means only that the automated '
                f'test found none on the evidence available.</div>', unsafe_allow_html=True)
    tabs = st.tabs(["Test results", "Asset facts", "Rule catalogue"])
    with tabs[0]:
        checks_table(api.get(f"/audits/{audit_id}/checks", module="compliance"))
    with tabs[1]:
        st.caption("Facts the compliance tests rely on, from the investment schedule and valuations. Verify them "
                   "against title searches, leases and registry records, correct them here, then re-run the tests.")
        assets = api.get(f"/audits/{audit_id}/assets")
        if assets:
            cols = ["id", "name", "asset_class", "reported_value", "prior_year_value", "valuation_value",
                    "valuation_date", "valuation_source", "registered_owner", "related_party", "in_house_asset",
                    "acquired_from_related_party", "leased_to_related_party", "business_real_property",
                    "annual_rent", "market_rent", "storage_location", "insured_in_fund_name",
                    "used_by_related_party", "encumbered", "lrba"]
            df = pd.DataFrame(assets)[cols]
            editable = ["related_party", "in_house_asset", "acquired_from_related_party", "leased_to_related_party",
                        "business_real_property", "insured_in_fund_name", "used_by_related_party", "encumbered",
                        "lrba", "market_rent", "annual_rent", "storage_location", "registered_owner"]
            edited = st.data_editor(df, hide_index=True, use_container_width=True,
                                    disabled=[c for c in cols if c not in editable])
            if st.button("Save verified asset facts", type="primary"):
                for r, o in zip(edited.to_dict("records"), df.to_dict("records")):
                    diff = {k: (None if pd.isna(r[k]) else r[k]) for k in editable
                            if not (pd.isna(r[k]) and pd.isna(o[k])) and r[k] != o[k]}
                    if diff:
                        api.patch(f"/assets/{r['id']}", diff)
                bump()
                st.success("Saved. Re-run the tests.")
        else:
            st.info("Upload an investment schedule.")
    with tabs[2]:
        st.dataframe(pd.DataFrame(fetch("/reference/rules")), hide_index=True, use_container_width=True)


def page_anomalies():
    need_audit()
    header("Anomaly Detection", "Unusual transactions, missing evidence and discrepancies")
    checks = api.get(f"/audits/{audit_id}/checks", module="anomaly")
    tx = api.get(f"/audits/{audit_id}/transactions")
    if tx:
        df = pd.DataFrame(tx)
        flagged = {e["description"] for c in checks for e in c["evidence"]}
        df["flagged"] = (df["txn_date"].astype(str) + " " + df["description"]).isin(flagged)
        with st.container(border=True):
            st.markdown('<div class="panel-title">Transactions over the year</div>'
                        '<div class="panel-sub">Payments and receipts; items selected by the anomaly tests are '
                        'ringed</div>', unsafe_allow_html=True)
            fig = go.Figure()
            for is_flag, name, color, size in [(False, "Not flagged", "#6b6b70", 8), (True, "Flagged for follow-up",
                                                                                     STATUS["critical"], 12)]:
                d = df[df["flagged"] == is_flag]
                fig.add_scatter(x=d["txn_date"], y=d["amount"], mode="markers", name=name,
                                marker=dict(color=color, size=size, line=dict(color="#161618", width=2)),
                                customdata=d[["description", "category"]],
                                hovertemplate="%{x}<br>%{customdata[0]}<br>%{customdata[1]}: $%{y:,.2f}<extra></extra>")
            fig.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), paper_bgcolor="rgba(0,0,0,0)",
                              plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#d9d9d9"),
                              legend=dict(orientation="h", y=-0.2),
                              xaxis=dict(gridcolor="#26262a"), yaxis=dict(gridcolor="#26262a", tickformat="$,.0f",
                                                                          zerolinecolor="#3a3a40"))
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    checks_table(checks)


def page_findings():
    need_audit()
    header("Findings Review", "Evidence-linked findings for the approved auditor's judgement")
    findings = api.get(f"/audits/{audit_id}/findings")
    c1, c2, c3 = st.columns(3)
    sev = c1.multiselect("Severity", ["high", "medium", "low"], default=["high", "medium", "low"])
    stat = c2.multiselect("Status", ["open", "confirmed", "dismissed", "rectified"], default=["open", "confirmed"])
    part = c3.multiselect("Area", ["A", "B", "analytics"], default=["A", "B", "analytics"],
                          format_func={"A": "Part A financial", "B": "Part B compliance", "analytics": "Analytics"}.get)
    shown = [f for f in findings if f["severity"] in sev and f["status"] in stat and f["part"] in part]
    st.caption(f"{len(shown)} of {len(findings)} active findings")
    for f in shown:
        title = f"{SEVERITY[f['severity']][2]} #{f['id']} {f['title']}" + (f" · {money(f['amount'])}" if f["amount"] else "")
        with st.expander(title, expanded=False):
            st.markdown(f"{severity_chip(f['severity'])} {chip(f['status'], SERIES_BLUE)} "
                        f"{chip('Insufficient evidence' if f['kind'] == 'insufficient_evidence' else 'Exception', '#9c9c9c')} "
                        f"&nbsp;<span style='color:#9c9c9c'>{f['provisions'] or ''}</span>", unsafe_allow_html=True)
            st.markdown(f"**What the test found.** {f['description']}")
            if f["suggested_procedures"]:
                st.markdown(f"**Suggested procedures.** {f['suggested_procedures']}")
            if f["ai_explanation"]:
                src = "AI-generated" if f["ai_provider"] not in (None, "template") else "Template"
                st.markdown(f"<div class='ai-box'><b>{src} explanation</b> ({f['ai_provider']}) - verify before "
                            f"relying on it.<br>{f['ai_explanation']}</div>", unsafe_allow_html=True)
            label = "Explain with AI" if f["ai_provider"] in (None, "template") else "Regenerate AI explanation"
            if st.button(label, key=f"explain{f['id']}"):
                with st.spinner("Asking the local model..."):
                    api.post(f"/findings/{f['id']}/explain")
                st.rerun()
            cc1, cc2 = st.columns(2)
            with cc1:
                st.markdown("**Evidence**")
                for e in f["evidence"] or []:
                    loc = f"{e.get('filename') or 'record'}" + (f" p.{e['page']}" if e.get("page") else "")
                    st.caption(f"📄 {loc}: {e.get('description')}")
                if not f["evidence"]:
                    st.caption("No document evidence - this is an evidence gap.")
            with cc2:
                st.markdown("**Sources**")
                for c in f["citations"] or []:
                    st.markdown(f"<div class='cite'><b>[{c['reference']}]</b> {c['title']}<br>"
                                f"<span style='color:#9c9c9c'>{c['source']}</span></div>", unsafe_allow_html=True)
                    with st.popover("Read passage"):
                        st.write(c["text"])
                        st.caption("Retrieval summary - verify against the authoritative source.")
            acr = f.get("acr_screening") or {}
            if acr.get("criteria_met"):
                st.markdown(chip("ACR screening criteria met", STATUS["critical"], "!"), unsafe_allow_html=True)
                for c in acr["criteria_met"]:
                    st.caption(f"• {c}")
            with st.form(f"review{f['id']}"):
                r1, r2 = st.columns([1, 1])
                status = r1.selectbox("Auditor review", ["open", "confirmed", "dismissed", "rectified"],
                                      index=["open", "confirmed", "dismissed", "rectified"].index(f["status"]))
                severity = r2.selectbox("Severity", ["high", "medium", "low"],
                                        index=["high", "medium", "low"].index(f["severity"]))
                notes = st.text_area("Auditor notes (work performed, conclusion, rectification)", f["auditor_notes"] or "")
                if f["reviewed_by"]:
                    st.caption(f"Last reviewed by {f['reviewed_by']} at {f['reviewed_at']}")
                if st.form_submit_button("Save review", type="primary"):
                    try:
                        api.patch(f"/findings/{f['id']}", {"status": status, "auditor_notes": notes or None,
                                                           "severity": severity})
                        bump()
                        st.rerun()
                    except Exception as exc:  # noqa: BLE001
                        show_error(exc)


def page_reports():
    need_audit()
    header("Working Papers & Reports", "Evidence-linked documentation and draft reports for auditor review")
    st.markdown('<div class="notice">⚠ Reports are drafts watermarked "DRAFT - NOT AN AUDIT OPINION" until the approved '
                'auditor records their own opinions below. The final report must be issued in the ATO approved form.'
                '</div>', unsafe_allow_html=True)
    reports = [("audit-report", "Draft audit report (Part A & B)"), ("acr", "Draft contravention report (ACR)"),
               ("management-letter", "Draft management letter"), ("working-papers", "Working paper pack")]
    cols = st.columns(4)
    for col, (kind, label) in zip(cols, reports):
        with col:
            with st.container(border=True):
                st.markdown(f"**{label}**")
                if st.button("Generate", key=f"gen{kind}", use_container_width=True):
                    try:
                        st.session_state[f"pdf_{kind}"] = api.get(f"/audits/{audit_id}/reports/{kind}.pdf")
                    except Exception as exc:  # noqa: BLE001
                        show_error(exc)
                if st.session_state.get(f"pdf_{kind}"):
                    st.download_button("Download PDF", st.session_state[f"pdf_{kind}"], file_name=f"{kind}.pdf",
                                       mime="application/pdf", key=f"dl{kind}", use_container_width=True)
    wp = api.get(f"/audits/{audit_id}/working-papers")
    st.subheader("Working papers")
    st.caption(f"Prepared by {wp['prepared_by']} on {wp['prepared_at']}")
    for p in wp["papers"]:
        with st.expander(f"{p['ref']}  {p['title']}"):
            st.markdown(f"**Objective.** {p['objective']}")
            st.markdown("**Procedures (automated).** " + "; ".join(p["procedures"]))
            if p["results"]:
                st.dataframe(pd.DataFrame(p["results"]).drop(columns=["evidence"], errors="ignore"), hide_index=True,
                             use_container_width=True)

    st.subheader("Auditor sign-off")
    a = fetch(f"/audits/{audit_id}")
    if a["signed_off_at"]:
        st.success(f"Signed off by {a['signed_off_by']} (SAN {a['auditor_san']}) on {a['signed_off_at']}. "
                   f"Part A: {a['part_a_opinion']} · Part B: {a['part_b_opinion']}. The engagement is locked.")
        return
    st.caption("The system checks readiness (independence, tests current, high findings reviewed, figures confirmed). "
               "It does not suggest or choose the opinion.")
    with st.form("signoff"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Approved SMSF auditor name", a["auditor_name"] or "")
        san = c2.text_input("SAN (9 digits)", a["auditor_san"] or "")
        ops = ["-", "unmodified", "qualified", "adverse", "disclaimer"]
        pa = c1.selectbox("Part A opinion (your judgement)", ops)
        pb = c2.selectbox("Part B opinion (your judgement)", ops)
        basis = st.text_area("Basis for opinion")
        decl = st.checkbox("I am the ASIC-registered approved SMSF auditor for this engagement and these opinions are "
                           "my own professional judgement.")
        if st.form_submit_button("Record sign-off", type="primary"):
            if "-" in (pa, pb):
                st.error("Select both opinions.")
            else:
                try:
                    api.post(f"/audits/{audit_id}/sign-off", json={
                        "auditor_name": name, "auditor_san": san, "part_a_opinion": pa, "part_b_opinion": pb,
                        "opinion_basis": basis, "declaration": decl})
                    bump()
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    show_error(exc)


def page_knowledge():
    header("Knowledge Base (RAG)", "Legislation, ATO guidance and auditing standards used to support findings")
    st.markdown('<div class="notice">The seeded passages are plain-English retrieval summaries, not the law. Upload '
                'authoritative text (legislation compilations, ATO guidance, GS 009) to cite it directly.</div>',
                unsafe_allow_html=True)
    q = st.text_input("Search", "related party acquisition business real property")
    if q:
        for r in api.get("/knowledge/search", q=q, k=6):
            st.markdown(f"<div class='cite'><b>[{r['reference']}]</b> {r['title']} "
                        f"<span style='color:#9c9c9c'>· score {r['score']} · {r['origin']}</span><br>{r['text']}<br>"
                        f"<span style='color:#9c9c9c;font-size:.8rem'>{r['source']}</span></div>",
                        unsafe_allow_html=True)
    up = st.file_uploader("Add a source document (PDF, Markdown or text)", type=["pdf", "md", "txt"])
    if up and st.button("Index document"):
        try:
            res = api.post("/knowledge/documents", files={"file": (up.name, up.getvalue(), up.type)})
            st.success(f"Indexed {res['passages_added']} passage(s).")
        except Exception as exc:  # noqa: BLE001
            show_error(exc)


def page_trail():
    need_audit()
    header("Audit Trail", "Every upload, test run, review and report, with who did it and when")
    log = api.get(f"/audits/{audit_id}/log")
    if log:
        df = pd.DataFrame(log)
        df["detail"] = df["detail"].map(lambda d: json.dumps(d, default=str)[:300])
        st.dataframe(df[["created_at", "actor", "action", "detail"]], hide_index=True, use_container_width=True,
                     height=560)


{
    "Dashboard": page_dashboard, "Engagements": page_engagements, "Documents": page_documents,
    "Financial Audit": page_financial, "Compliance (Part B)": page_compliance, "Anomalies": page_anomalies,
    "Findings Review": page_findings, "Working Papers & Reports": page_reports, "Knowledge Base": page_knowledge,
    "Audit Trail": page_trail,
}[page]()
