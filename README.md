# Group 6: External Recruiting

Done so far (Sprint 1 and 2):
- US-01 Maintain Role Catalogue (role categories, roles, seniority levels)
- US-02 Manage Suppliers and Framework Contracts, including taking over suppliers and contracts from Group 7 (Expert Supplier)
- US-03 Negotiate Contract Versions (one version per negotiation round, price limits per role and level, one ACTIVE version, comparison)
- US-04 Maximum daily rates per version, role and level (rate grid, single-rate CRUD, lookup, locking)
- US-05 Travel surcharge cap per contract version (own endpoint and box on the version page)
- US-06 Create External Expert Request (request form with the maximum daily rate, saved as DRAFT, intake for Groups 1 and 3)
- US-07 Approve and Send Request to Suppliers (Sourcing Manager approves or rejects, chooses suppliers, contract version is pinned, Group 7 gets the request)
- US-12 Approve Timesheets and Check Invoices (timesheet and invoice intake from Group 7, approve/reject with comment, invoice check against approved days x rate + travel within the cap, budget use with warning at 80 %, events TimesheetApproved, TimesheetRejected, InvoiceChecked, OrderBudgetWarning, see EVENTS_BILLING.md)
- US-11 Hand Over Selected Expert (events ExternalExpertSelected after the order, ExternalExpertChanged for extensions, ExternalExpertCancelled, idempotency key, extend/cancel by the Contract Manager, EVENT_READER keys, see EVENTS_HANDOVER.md)
- US-10 Award, Reject and Order (Contract Manager awards the selected offer, rejects the others, order with budget and pinned contract version, events OfferAwarded and OfferRejected, dashboard of the Contract Manager)
- US-09 Compare Offers and Select Expert (side-by-side comparison, filters and sorting, select with mandatory reason, only COMPLIANT, status SELECTED, event ExternalExpertSelected)
- US-08 Check Offers Against Price Limits (offers from Group 7 are checked against the pinned contract version: maximum daily rate and travel surcharge cap; NON_COMPLIANT with reason, not awardable; late offers rejected)

- Backend: Python, FastAPI, SQLAlchemy, SQLite (file `backend/group6.db`, created automatically)
- Frontend: React + Vite
- API: `openapi.json` and `API.md` (live at http://localhost:8000/docs while the backend runs)
- Interface draft for the next stories: `openapi-draft-us06-us07.yaml`

## What you need first

- Python 3.12 or newer (tested on 3.13, packages also have Windows builds for 3.15)
- Node.js LTS (nodejs.org)

Check in a terminal: `python --version` and `node --version`.

## 1. Start the backend (terminal 1)

```
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Use `python -m uvicorn` (not just `uvicorn`). On Windows the plain `uvicorn` command is often not found.

When you see `Uvicorn running on http://127.0.0.1:8000`, open http://localhost:8000/docs.
Leave this terminal open. New tables (for example the supplier tables and the version tables) are created automatically at start.

Optional: use a virtual environment so packages stay inside the project
(`python -m venv .venv`, then `.venv\Scripts\activate.bat` on Windows or `source .venv/bin/activate` on Mac/Linux, then the pip command again).
It is not required.

## 2. Start the frontend (terminal 2)

Open a second terminal:

```
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. There are two tabs: "Role catalogue" (US-01) and "Suppliers and contracts" (US-02, with the versions and the rate grid of US-03 and US-04).
Use the "Logged in as" dropdown to switch between Sourcing Manager (can edit) and Hiring Manager (read only).

## 3. Run the tests (optional)

```
cd backend
python -m pytest
```

Expected: `456 passed` (US-01 to US-06 as before, the request flow and the login for US-07, the keys of the other groups, 23 for US-08, 16 for US-09, 17 for US-10, 21 for US-11, 26 for US-12, and a few for the cloud settings). The tests use a fake Group 7, no real connection is needed.

## Try US-02 by hand

1. Open the "Suppliers and contracts" tab as Sourcing Manager.
2. Add a supplier, for example `TechCorp`. It shows "No framework contract", so it cannot receive requests.
3. Click Open, add a contract with status Active and dates that include today. The supplier now shows "Yes".
4. Add another supplier with a contract that ended in the past. It shows EXPIRED without anyone changing it.
5. Check the audit trail at the bottom: every step is listed with user and time.
6. Switch to Hiring Manager: you can read everything, but there are no buttons to change data.

### Take over suppliers from Group 7

Group 7 gave us their API contract (`docs/group7/openapi.yaml`). Their IDs are text like `sup-01` and `fc-2027`, and we use them unchanged.
1. Group 7's API must be running. Default address `http://localhost:8080/api/v1`. For another address set the variable before starting the backend: Windows `set GROUP7_BASE_URL=http://host:port/api/v1`, Mac/Linux `export GROUP7_BASE_URL=...`. On Render, set `GROUP7_BASE_URL` in the service's environment variables.
2. In the Suppliers tab click "Take over suppliers from Group 7". You see their suppliers and framework contracts and how we would register each one.
3. Tick suppliers, click "Take over". Existing suppliers and contracts are never changed, so you can repeat it safely.
4. If Group 7 is not running you see the message "Group 7 API is not reachable" (HTTP 502). Nothing is changed.

## Try US-04 by hand

1. Sourcing Manager, Suppliers tab: open a supplier, click "Versions" on a framework contract, then "Show rates" on a version.
2. The rates are a grid: one row per role, one column per level. "Not allowed" means no rate, so that role and level cannot be used for this supplier.
3. On a DRAFT or IN_NEGOTIATION version click "Edit rates". Type a rate into a cell. Leave a cell empty to make that combination not allowed. Press Enter or "Save rates" to save.
4. Enter 0 or a negative number: the form shows which cell is wrong and does not save.
5. Click "Discard changes" with unsaved edits: you are asked first.
6. On an ACTIVE or SUPERSEDED version there is no "Edit rates" button. The banner says the rates are read only.
7. Hiring Manager: the same grid, read only.

## Try US-06 by hand

1. Create some test data first (Sourcing Manager): a role category and a role in the "Role catalogue" tab. For the rate display also a supplier with an ACTIVE framework contract and an ACTIVE version that has a rate for this role and level (Suppliers tab, Versions, Show rates, Activate).
2. Switch the user (top right) to **Hiring Manager**. Open the **Requests** tab.
3. Choose role category, role and seniority level. The box "Maximum daily rate" appears: the rate of the active contract version for each supplier that can receive requests, and the lowest and highest.
4. Enter start date, end date, volume (person-days) and the response deadline. Optional: team, required skills, on site.
5. Type an end date before the start date, or a deadline after the start date, or a volume of 0: the form lists what is wrong and saves nothing.
6. Click "Save request as draft". The request appears in the list with status DRAFT.
7. Sourcing Manager: the form is replaced by a note, the list is read only.
8. Intake for Group 1 and 3 (see `API.md`, section "Requests"): call `POST /api/requests` with `source` `GROUP3_CAPACITY_GAP` or `GROUP1_VACANCY` and a `sourceReference`. Send the same call twice: the second answer is the same request with status 200.

## Try US-05 by hand

1. Sourcing Manager, Suppliers tab: open a supplier, "Versions" on a framework contract, "Show rates" on a version.
2. Below the rate grid is the box "Travel surcharge cap". It shows the cap in EUR, or "No cap set".
3. On a DRAFT or IN_NEGOTIATION version click "Set travel cap" (or "Edit travel cap"), type an amount and click "Save cap". Leave the field empty and save to remove the cap.
4. Type -5 or 12.345: the box shows the problem and does not save.
5. On an ACTIVE or SUPERSEDED version there is no button. The box says the version is read only.
6. Hiring Manager: the same box, read only.

## Try US-03 by hand

1. Sourcing Manager, Suppliers tab: open a supplier, click "Versions" on a framework contract.
2. Tick "Copy rates and travel cap of version N" and click "Create version". The new version is a copy of the previous one, as a starting point.
3. Click "Rates" on the new version, then "Edit rates". Change a rate, add a role and level, save. Duplicate role and level pairs are refused.
4. Click "Start negotiation", then "Activate". The previously active version becomes SUPERSEDED. Confirm the message.
5. Under "Compare versions" pick two versions: rates that were added, removed or changed are shown with the difference.
6. Switch to Hiring Manager: you can open the rates and compare, but there are no buttons to change anything.
7. The audit trail lists each change, for example "version 3 superseded" and "UPDATE: rates saved".

## Trying the API in the browser (Swagger page)

Open http://localhost:8000/docs. For endpoints that change data, click "Try it out" and type
`SOURCING_MANAGER` into the `x-user-role` field. The default is `HIRING_MANAGER` (read only), which gives 403.

## Putting it in the cloud

See `DEPLOY.md` (Azure and Render, step by step, settings `DATABASE_URL`, `ALLOWED_ORIGINS`, `GROUP7_BASE_URL`, `VITE_API_BASE_URL`).

## Common problems

| Problem | Fix |
|---|---|
| `'uvicorn' is not recognized` | Use `python -m uvicorn app.main:app --reload` |
| `Failed building wheel for pyyaml` | Use the current `requirements.txt` (plain `uvicorn`, without `[standard]`) |
| `Microsoft Visual C++ 14.0 or greater is required` | A package has no ready-made build for your Python version. Install Python 3.12 and repeat |
| Frontend shows "Cannot reach the backend" | Terminal 1 is not running, or not on port 8000 |
| Port 8000 already in use | Close the other program, or start with `--port 8001` and change the port in `frontend/vite.config.js` |
| On a version only the travel surcharge cap can be edited, not the rates | There are no active roles yet, so the rate grid has no rows. Add roles in the "Role catalogue" tab |
| Want a clean database | Stop the backend and delete `backend/group6.db` |
| A table has a new column after `git pull` | Tables are not migrated yet. Stop the backend, delete `backend/group6.db`, start again. (US-03 only adds new tables, so existing data can stay. US-04 adds no column, but the currency column no longer has a default, so rates saved without a currency are refused) |

## How the pieces fit

```
Browser (React)  --/api calls-->  FastAPI (Python)  --SQL-->  SQLite file
```

Where things live (a new story adds files, it does not create new folders):

```
backend/app/
  main.py                 one line per router
  models.py               database tables
  audit.py                audit trail helper (all stories)
  auth.py                 role check (development stand-in)
  contract_rules.py       contract status and "can receive requests" rule (US-02, reused by US-07)
  version_rules.py        version status moves and "can be edited" rule (US-03), no database, unit tested
  routers/catalogue.py    US-01 endpoints
  routers/suppliers.py    US-02 endpoints
  routers/group7.py       US-02 preview and take-over from Group 7
  routers/request_flow.py US-07 approve, reject, supplier check, send, edit of a DRAFT, events list
  events.py               events (outbox table + optional webhook)
  routers/versions.py     US-03 endpoints: versions, bulk rates, status, comparison
  routers/rates.py        US-04 endpoints: single rate create, read, change, delete and the max-rate lookup
  routers/requests.py     US-06 endpoints: create (also the intake for Groups 1 and 3), list, read, rate overview
  schemas_requests.py     shapes for requests (camelCase names, as in the interface draft)
  group7_client.py        reads Group 7's REST API and maps their statuses to ours
  schemas_group7.py       shapes for the Group 7 endpoints
  schemas_versions.py     shapes for versions, rates (currency mandatory) and comparison
backend/tests/            one test file per story (test_group7.py: take-over with a fake Group 7;
                          test_versions.py: status rules, one ACTIVE version, blocked edits, roles)
docs/group5/              Real sample answers of our API for Group 5 (made by backend/make_sample_responses.py)
docs/group7/              Group 7's API contract (openapi.yaml, openapi.json) and their examples
frontend/src/
  App.jsx                 header, user switch, tabs (one line per page)
  api.js                  all backend calls
  pages/Catalogue.jsx     US-01 screen
  pages/Suppliers.jsx     US-02 screen (supplier detail shows the versions of each contract)
  components/ContractVersions.jsx   US-03/US-04 panel: versions, rate grid, activation, comparison
```

## US-01: acceptance criteria

| Acceptance criterion | Where |
|---|---|
| Create, edit, deactivate categories and roles | `routers/catalogue.py`, `pages/Catalogue.jsx` |
| Seniority levels fixed: JUNIOR, SENIOR, EXPERT | `seed.py`, `GET /api/seniority-levels` |
| Deactivated roles cannot be used in new requests | `GET /api/roles?active=true` and `GET /api/catalogue` return active entries only |
| Audit trail (who, when, what) | table `audit_log`, `GET /api/audit-log` |
| Only Sourcing Manager can change | `auth.py` (development stand-in, not real login) |
| Catalogue available for other groups | `GET /api/catalogue`. We are the only owner of the catalogue; other groups take the role IDs from here (agreed with Group 7) |

## US-02: acceptance criteria

| Acceptance criterion | Where |
|---|---|
| Create and edit a supplier (name, supplier ID, active flag) | `routers/suppliers.py`. The supplier ID is text (`sup-01` style, letters, digits, `. _ : -`, up to 64 characters). It is created by us (a UUID) or taken over from Group 7 unchanged, and it cannot be changed later. The name can be changed. The active flag is switched with deactivate and activate |
| Framework contract with reference, valid from, valid to, status | table `framework_contract`, `/api/framework-contracts`. Optional title. The reference is Group 7's contract ID (for example `fc-2027`) |
| Linked with Group 7 (shared supplier ID) | `routers/group7.py`, `group7_client.py`, screen "Take over suppliers from Group 7" |
| Suppliers without an active framework contract cannot be selected | `contract_rules.py`, field `selectable` and filter `?selectable=true` on `GET /api/suppliers`. US-07 will use the same rule |
| Expired contracts are shown as expired automatically | Status is calculated from the dates on every read (`contract_rules.py`), no job needed |
| Every change is stored in an audit trail | `audit.py`, `GET /api/audit-log?entity=supplier&entity=framework_contract` |
| Only Sourcing Manager can change (checklist: test role permissions) | `auth.py`, tests in `tests/test_suppliers.py` |

## US-03: acceptance criteria

| Acceptance criterion | Where |
|---|---|
| A framework contract can have many contract versions (version number, date, status) | table `contract_version` (`models.py`), `GET` and `POST /api/framework-contracts/{id}/versions`, screen "Versions of ..." |
| Allowed statuses: DRAFT, IN_NEGOTIATION, ACTIVE, SUPERSEDED | `version_rules.py`, column `contract_version.status` |
| Only one version per framework contract can be ACTIVE at a time | `version_rules.py` and the partial unique index `uq_one_active_version_per_contract` (`models.py`). Test: `test_database_refuses_a_second_active_version` |
| Activating a new version sets the previous ACTIVE version to SUPERSEDED | `POST /api/contract-versions/{id}/status`, function `change_status` in `routers/versions.py`. Test: `test_activating_a_new_version_supersedes_the_previous_active_one` |
| Older versions stay readable but cannot be changed | All versions are readable. `PUT /api/contract-versions/{id}/rates` returns 409 for ACTIVE and SUPERSEDED. Tests: `test_active_and_superseded_versions_cannot_be_edited` |
| A new version can copy the rates of the previous version as a starting point | `copy_previous` in `POST /api/framework-contracts/{id}/versions`, function `copy_terms` |

Checklist of the story, and where it is done:
1. Database model for contract version: `models.py` (`ContractVersion`, `ContractRate`)
2. Create version endpoint with copy option: `routers/versions.py`, `create_version`
3. Status transitions and "only one ACTIVE" rule: `version_rules.py`, `change_status`
4. Block edits on ACTIVE and SUPERSEDED versions: `save_rates` in `routers/versions.py`
5. Version list and compare screen: `components/ContractVersions.jsx`, `GET .../versions/compare`
6. Unit tests for status transitions: `tests/test_versions.py`, the first tests (`test_transition_table` and others)
7. Test role permissions: `test_only_sourcing_manager_can_change_versions`, `test_everyone_can_read_versions_and_comparison`

## US-04: acceptance criteria (maximum daily rate per version, role and level)

Internal story, no other group links to it. Group 5 may use the rates for their KPIs (through the API and the audit feed).

| Acceptance criterion | Where |
|---|---|
| Exactly one maximum daily rate per version + role + level | Unique constraint `contract_version_id, role_id, seniority_code` on `contract_rate` (`models.py`). The API answers 409 for a second one. Tests: `test_one_rate_per_role_and_level_in_a_version`, `test_database_refuses_a_second_rate_for_the_same_role_and_level` |
| Rate and currency are mandatory, rate must be greater than zero | `RateIn` in `schemas_versions.py` (currency has no default in `models.py` either). Tests: `test_every_field_is_mandatory`, `test_rate_must_be_above_zero_and_not_absurd`, `test_only_the_agreed_currency_is_accepted` |
| Rates of an ACTIVE or SUPERSEDED version cannot be changed | `refuse_if_locked` in `routers/rates.py` (add, change, delete) and `save_rates` in `routers/versions.py` (bulk). Tests: `test_rates_of_a_locked_version_cannot_be_added_changed_or_deleted`, reads still allowed in `test_rates_of_a_locked_version_stay_readable` |
| A missing rate means this role and level is not allowed for the supplier | Lookup `GET /api/contract-versions/{id}/max-rate` answers 404 "Not allowed". The grid shows "Not allowed" for empty cells. Test: `test_lookup_for_a_missing_combination_says_not_allowed` |
| The rate table is a grid (roles x levels) on the version page | `RateGridTable` in `components/ContractVersions.jsx`. Checked in headless Chrome (`browser_check_us04.py`, 15 checks) |

Checklist of the story, and where it is done:
1. Database model with unique constraint: `models.py` (`ContractRate`)
2. CRUD endpoints for rates: `routers/rates.py` (create, read, change, delete), bulk replace in `routers/versions.py`
3. Validation (mandatory fields, rate > 0, locked versions): `schemas_versions.py`, `refuse_if_locked`
4. Rate grid screen: `components/ContractVersions.jsx`, `VersionRates` and `RateGridTable`
5. Lookup "max rate for version + role + level": `GET /api/contract-versions/{id}/max-rate`
6. Unit tests for uniqueness and locking: `tests/test_rates.py`
7. Role permissions: `test_only_the_sourcing_manager_can_change_rates`, `test_everyone_can_read_rates_and_the_lookup`

Decisions for the team to confirm (US-04):
- Only `EUR` is accepted. More currencies: add the code to `Currency` in `schemas_versions.py`.
- "Not allowed" is a 404 on the lookup, not an empty result with status 200. Group 5 and the other groups should use this.
- The rate is a **maximum** (cap) per role and level, not an average. Group 5 asked for averages as a starting point; this must be agreed with them.
- The grid saves all rates at once (the bulk endpoint), so a half-saved grid cannot happen. The single-rate endpoints exist for other groups and tests.
- A deactivated role cannot keep a rate in a new save. The grid asks the user to clear its cells first.

## US-05: acceptance criteria (travel surcharge cap per version)

Internal story, no other group links to it.

| Acceptance criterion | Where |
|---|---|
| Exactly one travel surcharge cap exists per contract version | One column `travel_surcharge_cap` on `contract_version` (`models.py`), so a second cap cannot exist. Setting it again replaces it. Tests: `test_setting_the_cap_again_replaces_it_there_is_only_one`, `test_each_version_has_its_own_cap` |
| The cap applies to all roles and seniority levels | The cap belongs to the version, not to a rate (`ContractRate` has no cap). Test: `test_cap_belongs_to_the_version_not_to_a_role_and_rates_are_untouched` |
| The cap is shown together with the daily rates on the version page | `TravelCapBox` under the rate grid in `components/ContractVersions.jsx`, and the "Travel cap" column of the version list |
| The cap of an ACTIVE or SUPERSEDED version cannot be changed | `save_travel_cap` in `routers/versions.py` (409), the box has no button. Test: `test_cap_of_an_active_or_superseded_version_cannot_be_changed` |
| The unit of the cap is agreed and documented | Amount in EUR (see decision below), in `schemas_versions.py` (`TRAVEL_CAP_UNIT`), the OpenAPI description, `API.md` and the box on the screen. **The team still has to confirm it** |

Checklist of the story, and where it is done:
1. Database model (one cap per version): `models.py`, `ContractVersion.travel_surcharge_cap`
2. Create/update endpoint with validation: `PUT /api/contract-versions/{id}/travel-cap`, `TravelCapIn` in `schemas_versions.py`
3. Show the cap on the version page: `TravelCapBox` in `components/ContractVersions.jsx`
4. Block edits on locked versions: `rules.is_editable` in `save_travel_cap`
5. Decide the unit: **proposal in the decisions below, to be confirmed by the team**
6. Unit tests: `tests/test_travel_cap.py` (25 tests)
7. Role permissions: `test_only_the_sourcing_manager_can_change_the_cap`, `test_everyone_can_read_the_cap`

Decisions for the team to confirm (US-05):
- **Unit: an amount in EUR**, not a percentage. The cap is a maximum in euros for travel costs per version. If the team prefers percent: change the label in the box, `TRAVEL_CAP_MAX` to 100 and the texts in `schemas_versions.py`, the tests and `API.md`.
- The story names the "Contract Manager". As for US-03 and US-04, the Sourcing Manager changes the cap in our development login, because the Contract Manager role has no edit rights anywhere yet. Changing this is one line (`require_sourcing_manager`).
- The cap is optional (a version can have none). The rate grid no longer contains the cap field: the cap has its own box and its own Save button. Saving the rates leaves the cap as it is.

## US-06: acceptance criteria (create external expert request)

Linked groups: Group 1 (unfilled vacancy, in), Group 3 (capacity gap, in), Group 5 (KPI event, out).

| Acceptance criterion | Where |
|---|---|
| The Hiring Manager selects role category, role and seniority level from the catalogue | Three dropdowns in `pages/Requests.jsx`, filled from `GET /api/catalogue` (active entries only). The backend refuses an unknown or deactivated role with 404. Tests: `test_unknown_role_gives_404`, `test_deactivated_role_gives_404`, `test_level_must_be_one_of_the_catalogue` |
| Mandatory: role, level, start date, end date, volume, response deadline | `RequestCreate` in `schemas_requests.py` and the form check in `Requests.jsx`. Tests: `test_mandatory_fields` (one case per field), `test_empty_values_are_refused` |
| End date after start date, deadline before start date | `RequestCreate.rules`. Same day is refused in both cases. Tests: `test_end_date_must_be_after_start_date`, `test_deadline_must_be_before_start_date`, `test_rule_errors_say_what_is_wrong` |
| After selecting role and level, the maximum daily rate of the active version is shown | `GET /api/rate-overview` and `RateBox` in `Requests.jsx`. Tests: the `test_overview_*` group (active version only, lowest and highest, not allowed, suppliers that cannot receive requests are left out) |
| The request is saved with status DRAFT | `create_request` in `routers/requests.py`. Test: `test_request_is_saved_with_status_draft` |
| Requests can also be created from a capacity gap (Group 3) or vacancy (Group 1) via API | The same `POST /api/requests` with `source` and `sourceReference`. Repeated calls return the first request (200). Tests: `test_group3_capacity_gap_is_created_with_its_reference`, `test_group1_vacancy_is_created_with_its_reference`, `test_same_source_and_reference_returns_the_existing_request`, `test_two_calls_at_the_same_time_create_only_one_request` |

Checklist of the story, and where it is done:
1. Database model for the request: `ExternalRequest` in `models.py` (table `external_request`, unique source + reference)
2. `POST /api/requests` with validation: `routers/requests.py`, `schemas_requests.py`
3. Request form with role, level and date fields: `pages/Requests.jsx`
4. Show the maximum daily rate after role and level are chosen: `GET /api/rate-overview`, `RateBox`
5. Save with status DRAFT: `create_request`
6. Intake endpoint for Group 1 and Group 3: the same `POST /api/requests`, see `API.md`
7. Role permissions: `test_only_a_hiring_manager_can_create_requests`, `test_everyone_can_read_requests`

Decisions for the team to confirm (US-06):
- **Which rate is shown?** A request is not linked to a supplier yet (the Sourcing Manager picks suppliers in US-07). So the form shows the rate of the ACTIVE version of every supplier that can receive requests, with the lowest and the highest. If the team wants one single number, say which (for example the highest, because it is the limit that holds for all suppliers).
- **Who creates requests:** only the Hiring Manager (the story). Groups 1 and 3 call with the header `X-User-Role: HIRING_MANAGER` until the authentication between our services is agreed. The Sourcing Manager can read, and approves in US-07.
- **Field names are camelCase** for requests (as in the interface draft sent to Groups 1, 3 and 7). The older endpoints stay snake_case. The request endpoints accept snake_case names too, the answers are camelCase.
- **Volume is in person-days** (as proposed to Group 3). The optional `fte` is only informative.
- **Past dates are accepted.** The story only asks for the order of the dates (deadline before start, start before end), not that they are in the future. If the team wants this, it is one more check in `RequestCreate.rules`.
- **Group 5 (KPI event):** every created request is written to the audit trail (entity `request`, action `CREATE`), so Group 5 sees it through the change feed. A separate event (`RequestStatusChanged`) is part of US-07. The feed is open for the Sourcing Manager only, so Group 5 still needs a read account.
- **Group 1 and 3 answers are still open.** The fields follow our draft (0.3.0-draft, now 0.4.0-draft in `openapi-draft-us06-us07.yaml`). If they ask for other names, only `schemas_requests.py` and the tests change.

## Decisions we made on our own (please confirm in the team)

US-02:
- A supplier can have several contracts over time, but two active ones must not overlap.
- Both the first and the last valid day count as valid.
- A terminated contract cannot be changed or activated again.
- The supplier ID is the one of Group 7 (`sup-01`). Suppliers we create ourselves get a UUID.
- One Group 7 framework contract (`fc-2027`) has many suppliers. We keep one contract row per supplier, with the same reference. The reference must be unique per supplier, not globally.
- Status mapping at take-over (Group 7 contract status + participation status -> ours): withdrawn -> TERMINATED; invited or rates_submitted -> DRAFT; active participation in a draft or rate_collection contract -> DRAFT; active in an active contract -> ACTIVE; active in an ended contract -> ACTIVE if the end date has passed (then shown as EXPIRED), otherwise TERMINATED. Unknown values -> DRAFT, so they never make a supplier selectable. Group 7 has confirmed this mapping.
- A Group 7 supplier with status inactive is taken over as deactivated. A supplier with the same name but another ID is skipped and reported.

US-03:
- Transitions: DRAFT may go to IN_NEGOTIATION or straight to ACTIVE. IN_NEGOTIATION may go to ACTIVE only (no way back to DRAFT). A person can never set SUPERSEDED. ACTIVE only changes to SUPERSEDED, automatically.
- A terminated framework contract gets no new versions and no version can be activated.
- Copy takes the rates and the travel cap of the latest version. Rates of deactivated roles are left out and reported in the audit trail.
- Rates are maximum daily rates in EUR, one per role and seniority level. The travel surcharge cap is optional and per version.
- `version_date` defaults to today and can be set when the version is created.
- Open question, not implemented: should a supplier only be selectable for US-07 when its framework contract has an ACTIVE version? The acceptance criteria do not say. The rule from US-02 is unchanged for now.

## Group 7 (Expert Supplier): agreed points

Group 7 confirmed these points in their reply:
- Status mapping: as above (confirmed exactly).
- Contracts: one row per supplier with the same contract reference is fine. Their offers carry both `contractId` and `supplierId`, so we match on that pair.
- Participations: always included in the list and in `GET /framework-contracts/{id}`. We read the list only (`group7_client.py`), so there is no extra detail call per contract.
- Naming: camelCase for everything we send to Group 7. When Group 7 calls our API, they use our snake_case as it is. We have not sent anything to Group 7 yet, so no outgoing payload needs changing.
- Role IDs: one owner, our catalogue. Group 7 takes the UUIDs from `GET /api/catalogue`. We send them our `openapi.json`.
- Base URL: configurable with `GROUP7_BASE_URL`, needed because the address changes when we deploy on render.com.

Still open: `/sourcing-requests` and the `RequestSent` event. Group 7 is waiting for our draft.


## Skills per role, login (added after US-06)

- **Skills:** every role has a list of skills (start catalogue: 5 per role, 22 roles in 5 categories, see `backend/app/seed_catalogue.py`). `GET /api/catalogue` returns them with the roles, `PUT /api/roles/{id}/skills` replaces the list (Sourcing Manager). In the request form the skills are a drop-down with check boxes and **at least one must be chosen** when the role has a list. The API refuses skills that are not on the list (422, with the allowed ones). Roles without a list keep free text.
- **Login:** `AUTH_MODE=login` turns on user name and password (`POST /api/auth/login`, token valid 12 hours). Users come from `APP_USERS` (Sourcing Manager edits, Hiring Manager creates requests, guest user VIEWER only reads); without a login the full-screen login page "GHAR" is shown and the API answers 401. Groups 1 and 3 can create requests with `X-API-Key` if `API_KEYS` (one key per group, `group1:key;group3:key`) or the single `INTAKE_API_KEY` is set. The web app is served under `/app/`; the main address of the backend opens the API page `/docs` (the link for the other groups). Without `AUTH_MODE` the role switch for local work stays. Details in `DEPLOY.md`.
- 310 tests (login, tokens, guest user, API key, skills, start catalogue).


## US-07: approve and send a request to suppliers

| Acceptance criterion | Where it is done |
|---|---|
| Sourcing Manager approves or rejects a DRAFT request | `POST /api/requests/{id}/approve` and `/reject` (`request_flow.py`); screen: tab Requests, button Review |
| Only suppliers with an ACTIVE contract version and a rate for role and level can be chosen | `check_supplier` in `request_flow.py` (uses `contract_rules.py` from US-02); `GET /api/requests/{id}/suppliers`; the screen disables the others and shows the reason |
| The request stores the contract version at the time of sending | table `request_dispatch` (version id, version number, rate per supplier), shown in the answer as `dispatches` and on the screen under "Sent to" |
| Status flow DRAFT, APPROVED, SENT | `change_status` in `request_flow.py`, shown as 3 steps on the screen |
| Request Sent event and API call to Group 7 | `POST <GROUP7_BASE_URL>/sourcing-requests` once per supplier (`group7_client.py`) and event `RequestSent` (`events.py`) |
| Sent requests cannot be edited | `PATCH /api/requests/{id}` answers 409 for every status except DRAFT; there is no other way to change a request |
| KPI event for Group 5 | event `RequestSentKpi` (`GET /api/events` or webhook `GROUP5_EVENT_URL`) |
| Role permissions tested | `tests/test_request_flow.py` (28 tests): Hiring Manager, guest and Contract Manager get 403 |

Decisions the team must confirm (made by the AI assistant as a proposal):
- If Group 7 refuses one of the calls, **nothing** is stored and the request stays APPROVED (all or nothing). A second try sends the request again, so Group 7 should ignore a request id it already has.
- Extra fields sent to Group 7 beside their `SourcingRequest`: `supplierId`, `contractVersionId`, `responseDeadline`, `volumePersonDays`, `maxDailyRate`, `currency`. To be confirmed with Group 7.
- Events are stored in our database and can be polled with `GET /api/events`. Webhook or broker is still open with Group 1 and Group 5 (see the interface draft, 0.6.0-draft).
- The Hiring Manager may edit a DRAFT (`PATCH`), there is no screen for it yet.
- 341 tests in total.


## Arcanova design, dashboards and guests (10.12.2026)
- Texts, name and social media links are in `frontend/src/config.js`. The logo is drawn in code (`frontend/src/Logo.jsx`, tab icon `frontend/public/arcanova-mark.svg`).
- The tabs are Dashboard, Role Catalogue, Suppliers & Contracts and Expert Requests. The Dashboard shows other content for the Sourcing Manager (what waits for approval or sending), the Hiring Manager (own requests) and the guest (numbers only), and for everybody the workflow and the approval hierarchy.
- Guests (the other groups) do not see Suppliers & Contracts. The backend refuses these calls for them (`require_staff` in `auth.py`), the screen only hides the tab. Tests: `test_guest_user_can_read_but_not_change`, `test_guest_sees_the_request_but_not_suppliers_and_rates`.
- Steps to run, put on GitHub and on Azure: `RUN_AND_DEPLOY_STEPS.md`.
