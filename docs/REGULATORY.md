# Regulatory map

How each Part B provision on the approved-form audit report is covered by the automated tests.
Generated from `smsf_auditor/compliance/`; regenerate when rules change.

**Automated coverage is not assurance.** "No exception identified" means a test found nothing on the evidence
it had. The approved auditor still performs and documents the procedures GS 009 calls for, and forms the opinion.

## Part B provisions

| Provision | Subject | Automated tests | What the tests check |
|---|---|---|---|
| SISA s17A | Definition of an SMSF | B-S17A | At most six members; every member is a trustee/director and every trustee/director is a member. |
| SISA s35AE | Keeping and retaining accounting records | B-S35B | A statement of financial position and operating statement exist for the year. |
| SISA s35B | Preparing, signing and retaining financial statements | B-S35B | A statement of financial position and operating statement exist for the year. |
| SISA s35C(2) | Giving the auditor documents within 14 days | B-S35C | Key documents the auditor needs have been provided (engagement letter, representation letter). |
| SISA s62 | Sole purpose test | B-S62 | No payment of personal expenses, and no use of fund assets by members or related parties. |
| SISA s65 | Prohibition on lending or financial assistance to members and relatives | B-S65 | Payments to members/relatives that are not benefits, and loans receivable from related parties. |
| SISA s66 | Prohibition on acquiring assets from related parties | B-S66 | Assets acquired from related parties must fall within an exception (listed securities or business real property at market value, or in-house assets within the 5% limit). |
| SISA s67 | Prohibition on borrowing | B-S67 | No borrowings other than a compliant LRBA; no overdrawn bank balances. |
| SISA s67A | Limited recourse borrowing arrangements | B-S67 | No borrowings other than a compliant LRBA; no overdrawn bank balances. |
| SISA s67B | Limited recourse borrowing arrangements - replacement assets | **Not tested** - auditor procedures | - |
| SISA s82-85 | In-house asset rules | B-IHA | Market value of in-house assets at year end does not exceed 5% of total assets. |
| SISA s103 | Keeping minutes and records of trustee decisions | B-S103 | Minutes or resolutions are held for the year (for example, adopting accounts, investment decisions, pensions). |
| SISA s104 | Keeping records of changes of trustees | **Not tested** - auditor procedures | - |
| SISA s104A | Trustee declarations | B-S104A | Each trustee appointed after 30 June 2007 signed the ATO trustee declaration within 21 days. |
| SISA s105 | Keeping copies of member reports | **Not tested** - auditor procedures | - |
| SISA s109 | Arm's length investments | B-S109 | Related-party leases and dealings on terms no more favourable than arm's length. |
| SISA s126K | Disqualified persons acting as trustee | B-S126K | No trustee or director is recorded as a disqualified person. |
| SISR reg 1.06(9A) | Minimum pension payment standards | B-R1.06 | Each account-based pension paid at least the minimum for the member's age. |
| SISR reg 4.09 | Investment strategy | B-R4.09 | A strategy exists, was reviewed during the year, covers the reg 4.09(2) matters, and addresses concentration. |
| SISR reg 4.09A | Separation of fund assets | B-R4.09A | Bank accounts and assets are held in the name of the trustee(s) for the fund. |
| SISR reg 5.03 | Allocation of investment returns | **Not tested** - auditor procedures | - |
| SISR reg 5.08 | Preservation of benefits | B-R6.17 | Benefits are paid only to members who have satisfied a condition of release. |
| SISR reg 6.17 | Payment standards (conditions of release) | B-R6.17 | Benefits are paid only to members who have satisfied a condition of release. |
| SISR reg 7.04 | Acceptance of contributions | B-R7.04 | No non-mandated contributions after the age-75 cut-off; member contributions only with a TFN; no single year's NCC above the fund-capped limit. |
| SISR reg 8.02B | Valuing assets at market value | B-R8.02B | Each asset's reported value is supported by evidence of market value at year end. |
| SISR reg 13.12 | Assignment of a member's interest | **Not tested** - auditor procedures | - |
| SISR reg 13.13 | Charges over a member's benefits | B-R13.14 | No fund asset is subject to a charge, other than as permitted for an LRBA. |
| SISR reg 13.14 | Charges over fund assets | B-R13.14 | No fund asset is subject to a charge, other than as permitted for an LRBA. |
| SISR reg 13.18AA | Collectables and personal use assets | B-R13.18AA | Collectables are not stored at a related party's residence or used by related parties, and are insured in the fund's name. |

## Part A and analytics

Part A tests (`FIN-*`) cover bank statement arithmetic and running balances, statement period coverage, cash and
investment reconciliations, statement of financial position and operating statement integrity, member roll-forwards,
and contributions, benefits and rent against bank. Differences are graded against performance materiality (ASA 320).

Analytics (`AN-*`, ASA 520): robust z-score outliers, duplicate payments, round-sum transfers, year-end cut-off,
related-party receipts, expenses without invoices, expected-document checklist, expense ratio.

## Thresholds (verify against current ATO publications)

| FY | Concessional cap | NCC cap | General TBC | NCC nil at TSB of |
|---|---|---|---|---|
| 2024-25 | $30,000 | $120,000 | $1,900,000 | $1,900,000 |
| 2025-26 | $30,000 | $120,000 | $2,000,000 | $2,000,000 |

Minimum pension factors (SISR Sch 7): under 65: 4%, 65+: 5%, 75+: 6%, 80+: 7%, 85+: 9%, 90+: 11%, 95+: 14%. Rounded to the nearest $10; pro-rated in the commencement year; nil if commenced on or after 1 June.

In-house asset limit: 5% of total market value. A related-party lease that is not business real property, and related-party loans and unlisted investments, are treated as in-house even if not flagged (the finding says so).

ACR screening (a screening aid; the auditor decides): `minimum_value` = 2000, `total_value_threshold` = 30000, `pct_of_total_assets_threshold` = 0.05, `new_fund_years` = 2, plus loans or financial assistance to members (s65) and previously reported unrectified contraventions.
