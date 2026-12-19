# 01 · Context & Mission: Build Brévane 2.0

*Zero prior context required. Read this in 3 minutes to understand Kaoly, Brévane Froid & Cuisine, and the real human problem you are solving.*

---

## 1. Who Is Kaoly?

**[Kaoly](https://kaoly.fr)** builds the AI engineer that traditional SMBs never hired.

Most mid-sized businesses (50–500 employees) run on decades of real-world craftsmanship glued together by half-connected ERPs, shared inbox chaos, paper forms, spreadsheets, and tribal knowledge trapped inside employees' heads. They cannot afford a 10-person engineering team, and generic SaaS tools fail because non-technical staff never adopt them.

Kaoly transforms these companies through a three-layer loop:

```text
  01. Free AI Audit & Employee Interviews
         │  (ingest messy tools + interview real staff to surface operational reality)
         ▼
  02. Living Company Brain
         │  (unify conflicting systems, contracts, rules & institutional knowledge)
         ▼
  03. Autonomous Operations & Agents
            (execute broken workflows end-to-end for real non-technical staff)
```

This hackathon hands you a complete, realistic 150-person French SMB sandbox so you can push **any layer — or all three layers** of this vision forward.

---

## 2. Meet Brévane Froid & Cuisine (in 30 Seconds)

**Brévane Froid & Cuisine SAS** is a fictional (100% synthetic) 150-person French commercial refrigeration and professional kitchen repair company.

Every day, Brévane installs, maintains, and fixes walk-in freezers, cold rooms, ovens, dishwashers, and cooling units for thousands of restaurants, cafés, bakeries, hotels, and canteens across **Île-de-France (Paris region)** and **Lyon**.

### How Brévane Got Into Crisis

```text
1994            Founded in Gennevilliers (Paris region) as a family refrigeration business.
  │
2023 (April)    Acquires Rhône Froid Service in Vénissieux (Lyon) to expand nationally.
  │             THE CATCH: The two IT stacks, customer databases, and workflows are NEVER merged.
  │
2024–2026       Revenue grows steadily to ~€14.2M/year — yet profit collapses (−€410k net loss in 2025,
  │             widening further in 2026) as cash gets trapped and operational chaos compounds.
  │
14 Oct 2026     Bank refuses to renew the €800k overdraft. Brévane enters a French court-supervised
  │             safeguard procedure (procédure de sauvegarde).
  │             HARD CONSTRAINTS: NO hiring, NO firing, no capex > €10k without court approval.
  │             A credible recovery plan is due before 30 June 2027.
  ▼
19 Dec 2026     YOU STEP IN. Don't patch Brévane 1.0 — build Brévane 2.0.
```

### A Typical Day at Brévane

1. **A bakery's walk-in freezer fails.** A restaurant or hotel calls Aircall, emails a shared inbox (`sav@` or `sav-lyon@`), or messages on WhatsApp.
2. **62 field technicians hit the road in vans.** Dispatchers assign urgent (`P1`) and standard (`P2`/`P3`) repairs across Paris and Lyon — often without knowing what parts are actually sitting in each van or whether the client has an active maintenance contract.
3. **Two completely separate worlds.** Paris technicians use a mobile field app rolled out in June 2025 (and Sellsy CRM + Sage 100 accounting). Lyon technicians still write paper job sheets that office staff re-type into Excel days or weeks later (and run on EBP accounting with 3-letter technician initials).
4. **Work gets done, value leaks out.** Between unmerged databases, missing references, slow quotes, repeat trips, untracked parts, missed warranties, expiring contracts, and slow customer collections, Brévane works flat-out while losing money.

---

## 3. The Two Worlds Side by Side

| Dimension | Gennevilliers (Paris / IDF — HQ) | Vénissieux (Lyon — Acquired 2023) |
|---|---|---|
| **CRM / Customers** | Sellsy (`clients_idf_sellsy.csv`, IDs `CLI-xxxxx`) | EBP (`clients_lyon_ebp.csv`, IDs `411LYxxxx`, `;` delimited) |
| **Invoicing / Finance** | Sage 100 (`factures_idf_sage.csv`, `FA...`) | EBP (`factures_lyon_ebp.csv`, `LY-F...`, French decimals/dates) |
| **Field Service Reports** | Mobile app since June 2025 (paper re-keyed before) | Paper job sheets re-keyed into Excel (`LYyy-...`) |
| **Technician Identifiers** | Employee ID (`matricule`: `E111`, etc.) | 3-letter initials (`SLE`, `RMA`, etc.) |
| **Installed Machines** | Equipment IDs (`EQ-xxxxxx`) | Mix of IDs and free-text descriptions (e.g. *"kitchen cold cabinet"*) |
| **Shared Inbox / Comms** | `sav@`, `devis@`, `compta@`, `achats@`, `contrats@`, `direction@` + Teams | `sav-lyon@` + WhatsApp + `#dispatch-lyon` on Teams |

---

## 4. The Human-First North Star

Before you design a UI, an agent, or a data pipeline, hold one person in your head:

> **Picture a French technician who doesn't speak English and barely uses a computer, driving a van through Paris or Lyon traffic to fix commercial fridges.**
>
> **How do you build Version 2 of this company specifically for them — so they can actually use it effortlessly on Monday morning without hiring new staff or forcing them into a 12-tab enterprise dashboard?**

The same test applies to every real role inside Brévane:
- **The overwhelmed dispatcher** juggling emergencies across phone calls, emails, and Teams.
- **The Lyon office assistant** buried under paper job sheets.
- **The CEO under court protection** who needs ground truth, not guesswork, and cannot hire or fire her way out.
- **The bakery owner** whose freezer just died at 7:00 AM on a Saturday.

If your solution only works for a Silicon Valley engineer sitting at a 32-inch monitor, rethink the interface.

---

## 5. Why Synthetic Data & Why a True Treasure Hunt

- **100% Synthetic, Zero Privacy Risk:** Brévane is modeled closely on real Kaoly SMB engagements so 80–100 builders get two full years of realistic operational chaos (~48 MB, 48 files) with zero real customer data. All names, companies, SIRET numbers, phone numbers, and emails are invented — **never attempt to contact anyone listed in the dataset**.
- **Raw Data Stays in French:** All challenge documentation, schemas, and guides are in English, while the raw company exports stay in authentic French. Handling multilingual messy data, French date/number quirks, and real field slang is intentionally part of the challenge.
- **True Treasure Hunt (No Spoilers, No Pre-Cooked Checklist):** Unlike traditional case competitions that hand you a list of exact bugs to patch, we are **not** handing you a preset checklist of problems. Dig into the files, cross-check what employees claim in their interviews against what the raw systems actually show, and decide what will create the biggest leap for Brévane 2.0.

---

**Next:** [02 · What You Can Build →](./02-what-you-can-build.md)
