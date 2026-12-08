# Knowledge base

These files seed the retrieval (RAG) index. Each `## ` section becomes one retrievable
passage, with `reference:`, `source:` and `tags:` lines under the heading.

**They are plain-English summaries written for retrieval, not the law.** They help the
system point a finding at the right provision. Before relying on any of them, the
auditor must read the authoritative text:

* Legislation: <https://www.legislation.gov.au> (SISA 1993, SISR 1994, ITAA 1997)
* ATO guidance for SMSF auditors: <https://www.ato.gov.au>
* Auditing and assurance standards, GS 009: <https://www.auasb.gov.au>
* APES 110: <https://apesb.org.au>

To load authoritative text, upload it through `POST /knowledge/documents` (PDF or
Markdown). Uploaded passages are indexed alongside these summaries and cited the same way.
