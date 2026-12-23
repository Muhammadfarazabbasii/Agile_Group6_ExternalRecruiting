# Group 6 External Recruiting API (v0.2.0, Sprint 2)

Machine-readable spec: `openapi.json` (OpenAPI 3.1, 45 operations). Base URL locally: `http://localhost:8000`. In the cloud (Azure) the address is different; it is configuration, not code.
Live Swagger page while the backend runs: `http://localhost:8000/docs`.
All bodies are JSON. Our Sprint 1 endpoints (catalogue, suppliers, contracts, versions, rates) use snake_case (agreed with Group 7, who use our names as they are). The **request endpoints (US-06) use camelCase**, as in the interface draft sent to Groups 1, 3 and 7. They accept snake_case on input too. Everything we send to Group 7 is camelCase. IDs are text. Suppliers and framework contract references may be Group 7 IDs such as `sup-01`, everything else is a UUID. Dates are `YYYY-MM-DD`. Seniority levels are codes: `JUNIOR`, `SENIOR`, `EXPERT`.

Implemented so far: US-01 role catalogue, US-02 suppliers and framework contracts (including take-over from Group 7), US-03 contract versions with rates and comparison, US-04 maximum daily rates, US-05 travel surcharge cap, US-06 create external expert request (with intake for Groups 1 and 3).
Approve, reject, send (US-07) and the events are still a draft, see `openapi-draft-us06-us07.yaml`.

## Who may call what

**Guests (role VIEWER)** get `403 Not available for guests` for suppliers, framework contracts, versions, rates, the rate overview, the take-over from Group 7, the supplier check of a request and `GET /api/events`. They can read the role catalogue and the requests (without `dispatches`, so without suppliers and rates).

Reading is open to everyone. Changing catalogue, suppliers, contracts, versions and rates needs the header `X-User-Role: SOURCING_MANAGER`. **Creating requests needs `X-User-Role: HIRING_MANAGER`**; approving, rejecting and sending needs `SOURCING_MANAGER` (also for the calls of Groups 1 and 3). `X-User-Name: <name>` goes into the audit trail.
The role headers work only in a local development run (`AUTH_MODE=dev`). In the cloud test environment other groups use **one API key per group** in the header `X-API-Key` (see the section 'Group 3' below, it is the same for Group 1). Wrong or missing key gives `401`, a wrong role `403`.

## For other groups (read only)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/catalogue` | Active role categories with their active roles (`id`, `name`) plus the seniority levels. Use these IDs as `roleId` and `seniorityLevel`. |
| GET | `/api/seniority-levels` | `[{code, label}]` in order JUNIOR, SENIOR, EXPERT |
| GET | `/api/suppliers?selectable=true` | Suppliers that can receive requests today (see rule below), each with its `id` = supplierId |
| GET | `/health` | `{"status": "ok"}` |

Example `GET /api/catalogue`:

```json
{
  "categories": [
    { "id": "d37aab43-bb8c-4791-b386-f36d0478cea1", "name": "Development",
      "roles": [ { "id": "7c1e...", "name": "Java Developer" } ] }
  ],
  "seniority_levels": [
    { "code": "JUNIOR", "label": "Junior" },
    { "code": "SENIOR", "label": "Senior" },
    { "code": "EXPERT", "label": "Expert" }
  ]
}
```

## Requests (US-06)

A request asks for one external expert: role, level, period, volume and the day by which suppliers must answer. It is saved with status `DRAFT`. Approving and sending it to suppliers is US-07 (next section).

| Method | Path | Notes |
|---|---|---|
| POST | `/api/requests` | Creates a request (Hiring Manager, Group 1, Group 3). `201` with the new request. If the same `source` + `sourceReference` was sent before, `200` with the **existing** request and nothing new is created. `404` if the role does not exist or is deactivated. `422` for a missing or wrong field. `403` for other roles |
| GET | `/api/requests?status=DRAFT&source=GROUP3_CAPACITY_GAP&sourceReference=gap-123-1` | All requests, newest first. The three filters are optional. With `sourceReference` a group finds its request by its own ID |
| GET | `/api/requests/{requestId}` | One request with its current status. Groups 1 and 3 can poll this. `404` if unknown |
| GET | `/api/rate-overview?role_id=...&seniority=SENIOR` | The maximum daily rate of the ACTIVE contract version for this role and level, per supplier that can receive requests, with `lowest` and `highest`. Suppliers without a rate for it are listed in `not_allowed` with the reason. Used by the request form |

Fields of `POST /api/requests` (camelCase):

| Field | Mandatory | Rule |
|---|---|---|
| `source` | no (default `MANUAL`) | `MANUAL`, `GROUP1_VACANCY` or `GROUP3_CAPACITY_GAP` |
| `teamId` (or `team`) | no | Team of the requester, up to 100 characters. Group 3 sends its `teamId`. The answer contains it as `teamId` and as `team` |
| `sourceReference` | yes, unless `MANUAL` | Vacancy ID (Group 1) or capacity-gap ID (Group 3), up to 100 characters. Source + reference is accepted only once |
| `roleId` | yes | A `roleId` from `GET /api/catalogue` (active role) |
| `seniorityLevel` | yes | `JUNIOR`, `SENIOR` or `EXPERT` |
| `startDate`, `endDate` | yes | `YYYY-MM-DD`. `endDate` must be after `startDate` (the same day is refused) |
| `volumePersonDays` | yes | Above 0, up to 100000. Total working days needed |
| `responseDeadline` | yes | `YYYY-MM-DD`, must be before `startDate` (the same day is refused) |
| `fte` | no | Above 0, up to 1. Only informative |
| `team`, `hiringManager` | no | Up to 100 characters |
| `requiredSkills` | no | List of texts (up to 30, each up to 50 characters). Duplicates are removed |
| `departmentId` | no | Up to 64 characters (common ID with Groups 5 and 7, for example `dep-it-04`) |
| `onsite` | no (default `false`) | Work on site |

Example for Group 3 (capacity gap):

```
POST /api/requests
X-User-Role: HIRING_MANAGER
X-User-Name: group3-intake
Content-Type: application/json

{
  "source": "GROUP3_CAPACITY_GAP",
  "sourceReference": "gap-2027-0042",
  "roleId": "7c1e5b0a-3f4d-4c52-9e0a-1d2b3c4d5e6f",
  "seniorityLevel": "SENIOR",
  "startDate": "2027-03-01",
  "endDate": "2027-08-31",
  "volumePersonDays": 120,
  "team": "Payments",
  "responseDeadline": "2027-02-10"
}
```

Answer (`201`; the same call again gives `200` and the same `requestId`):

```json
{
  "requestId": "0d6f1c52-8c47-4a3e-9f0b-2f3a8e5b7c11",
  "status": "DRAFT",
  "source": "GROUP3_CAPACITY_GAP",
  "sourceReference": "gap-2027-0042",
  "roleId": "7c1e5b0a-3f4d-4c52-9e0a-1d2b3c4d5e6f",
  "roleName": "Backend Developer",
  "categoryName": "Development",
  "seniorityLevel": "SENIOR",
  "startDate": "2027-03-01",
  "endDate": "2027-08-31",
  "volumePersonDays": 120.0,
  "responseDeadline": "2027-02-10",
  "fte": null,
  "team": "Payments",
  "hiringManager": null,
  "requiredSkills": [],
  "departmentId": null,
  "onsite": false,
  "contractId": null,
  "rejectionReason": null,
  "createdBy": "group3-intake",
  "createdAt": "2026-12-03T09:14:03Z",
  "updatedAt": "2026-12-03T09:14:03Z"
}
```

Status values: `DRAFT` (created), `APPROVED`, `REJECTED`, `SENT`, `ORDERED`, `CANCELLED`. Only `DRAFT` is set in US-06, the others follow in US-07 and later. Mapping for Group 1: DRAFT and APPROVED = RECEIVED, SENT = SOURCING, ORDERED = FILLED.
Every created request is written to the audit trail (entity `request`, action `CREATE`). A repeated intake call writes nothing.
Error format as everywhere: `{"detail": "..."}`. For `422` the detail is a list with one entry per wrong field.

## Approve and send (US-07)

Status flow: `DRAFT` -> `APPROVED` -> `SENT`, or `DRAFT` -> `REJECTED`. Approve, reject and send are for the **Sourcing Manager** only (`403` for others). A request that is not `DRAFT` cannot be approved or rejected, a request that is not `APPROVED` cannot be sent (`409`). Once it is `APPROVED`, `REJECTED` or `SENT`, it cannot be edited any more.

| Method | Path | Notes |
|---|---|---|
| POST | `/api/requests/{id}/approve` | DRAFT -> APPROVED. Stores who approved and when (`approvedBy`, `approvedAt`) |
| POST | `/api/requests/{id}/reject` | Body `{"reason": "..."}` (required). DRAFT -> REJECTED, reason in `rejectionReason` |
| GET | `/api/requests/{id}/suppliers` | Every supplier with `selectable` true/false. If true: `contractReference`, `contractVersionId`, `contractVersionNumber`, `maxDailyRate`, `currency`. If false: `reason` (for example "Framework contract has expired", "No ACTIVE contract version", "No maximum daily rate for this role and level"). Suitable ones first |
| POST | `/api/requests/{id}/send` | Body `{"supplierIds": ["sup-01", ...]}`. All must be suitable, else `422` (names every supplier and the reason) and nothing is sent. The contract version and rate of each supplier are stored (`dispatches` in the answer). Then Group 7 gets `POST /sourcing-requests` once per supplier. If Group 7 refuses or cannot be reached: `502`, nothing stored, the request stays APPROVED |
| PATCH | `/api/requests/{id}` | Hiring Manager changes a DRAFT (startDate, endDate, volumePersonDays, responseDeadline, team, hiringManager, departmentId, onsite). `409` when it is not DRAFT any more |
| GET | `/api/events?after_id=0&event_type=RequestSent` | The events we published, oldest first. Store the last `id` you processed and pass it as `after_id` |

A supplier is suitable when it is active, has a framework contract valid today (US-02), the contract has an ACTIVE version (US-03) and this version has a maximum daily rate for the role and level of the request (US-04).

Events (JSON, each has `eventId`, `eventType`, `occurredAt`, `version`, `requestId`; `version` counts up per request and event type):
- `RequestStatusChanged` (to Group 1 or 3, whoever sent it): `source`, `sourceReference`, `status`, `previousStatus`, `reason` when rejected. Sent for APPROVED, REJECTED and SENT.
- `RequestSent` (to Group 7): role, level, dates, `suppliers` with contract, contract version and rate.
- `RequestSentKpi` (to Group 5): role, level, department, `supplierCount`, `createdAt`, `sentAt`, `secondsFromCreationToSending`.

Every step is in the audit trail (entity `request`, actions APPROVE, REJECT, SEND, UPDATE).

## Role catalogue (US-01)

Changes need the Sourcing Manager.

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/role-categories?active=true` | | `active` filter optional |
| POST | `/api/role-categories` | `{"name": "Development"}` | 201, 409 if name exists |
| PATCH | `/api/role-categories/{id}` | `{"name": "Software"}` | rename |
| POST | `/api/role-categories/{id}/deactivate` | | also deactivates its roles |
| POST | `/api/role-categories/{id}/activate` | | roles stay inactive |
| GET | `/api/roles?active=true&category_id=...` | | filters optional |
| POST | `/api/roles` | `{"category_id": "...", "name": "Java Developer"}` | 409 if duplicate or category inactive |
| PATCH | `/api/roles/{id}` | `{"name": "Backend Developer"}` | rename |
| POST | `/api/roles/{id}/deactivate` | | cannot be used in new requests |
| POST | `/api/roles/{id}/activate` | | 409 if category inactive |

## Suppliers and framework contracts (US-02)

Changes need the Sourcing Manager.

### Supplier ID (to agree with Group 7)

The `id` of a supplier is the shared `supplierId`. It is text like `sup-01` (agreed form with Group 7: letters, digits, `. _ : -`, 1 to 64 characters, starting with a letter or digit).
- Default: Group 6 creates a UUID when the supplier is registered.
- If Group 7 already has an ID for this supplier, send it as `supplier_id` in `POST /api/suppliers`, or use the take-over below. We keep it unchanged.
- The ID cannot be changed afterwards.

### Rule: who can receive requests

A supplier is `selectable` only if both are true:
1. the supplier is active, and
2. it has a framework contract whose calculated status is `ACTIVE` today.

`not_selectable_reason` tells why not: `Supplier is deactivated`, `Framework contract has not started yet`, `Framework contract has expired`, `Framework contract is still a draft`, `Framework contract was terminated` or `No framework contract`.
US-07 (send request) uses the same rule.

### Contract status

A person sets `DRAFT`, `ACTIVE` or `TERMINATED`. The status you read is calculated from the dates every time, so no job is needed:

| Status | Meaning |
|---|---|
| `DRAFT` | Not signed off yet |
| `ACTIVE` | Set to active and today is between valid_from and valid_to (both days included) |
| `SCHEDULED` | Set to active, but valid_from is in the future |
| `EXPIRED` | Set to active, but valid_to has passed |
| `TERMINATED` | Ended by the Sourcing Manager, cannot be changed or activated again |

A supplier can have several contracts over time (for example renewals), but two `ACTIVE` contracts of the same supplier must not overlap in time (409).

### Endpoints

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/suppliers?active=&selectable=` | | Filters optional. Each supplier includes its contracts |
| POST | `/api/suppliers` | `{"name": "TechCorp", "supplier_id": "sup-01, optional"}` | 201. 409 if name or ID exists |
| GET | `/api/suppliers/{id}` | | 404 if unknown |
| PATCH | `/api/suppliers/{id}` | `{"name": "TechCorp GmbH"}` | rename |
| POST | `/api/suppliers/{id}/deactivate` | | cannot receive requests anymore |
| POST | `/api/suppliers/{id}/activate` | | |
| GET | `/api/framework-contracts?supplier_id=` | | |
| POST | `/api/framework-contracts` | `{"supplier_id": "...", "reference": "fc-2027", "title": "IT Expert Services 2027 (optional)", "valid_from": "2026-01-01", "valid_to": "2026-12-31", "status": "DRAFT"}` | `status` is `DRAFT` (default) or `ACTIVE`. 409 if this supplier already has this reference (the same reference is allowed for different suppliers) or the contract overlaps an active one. 422 if valid_to is before valid_from |
| GET | `/api/framework-contracts/{id}` | | |
| PATCH | `/api/framework-contracts/{id}` | `{"reference": "...", "title": "...", "valid_from": "...", "valid_to": "..."}` | All fields optional. An empty `title` removes it. 409 if terminated |
| POST | `/api/framework-contracts/{id}/activate` | | DRAFT to ACTIVE. 409 on overlap or if terminated |
| POST | `/api/framework-contracts/{id}/terminate` | | Cannot be undone |

### Take over from Group 7 (Sourcing Manager only)

We call Group 7's API (`GET /suppliers`, `GET /framework-contracts`, address in `GROUP7_BASE_URL`, default `http://localhost:8080/api/v1`). Their contract is in `docs/group7/openapi.yaml`.

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/group7/suppliers` | | Their suppliers with the framework contracts they take part in, already mapped to our statuses. `already_registered` shows if we have the supplier. 502 if Group 7 cannot be reached |
| POST | `/api/group7/import-suppliers` | `{"supplier_ids": ["sup-01", "sup-02"]}` | Per supplier `created`, `existing`, `skipped` or `not_found`, and per contract `imported` or `skipped` with the reason. Existing data is never changed. Repeating is safe |

Mapping: Group 7 supplier `id` = our supplier `id`. Group 7 contract `id` = our contract `reference`. `startDate`/`endDate` = `valid_from`/`valid_to`. `title` = `title`. Status from contract status and participation status, see README ("Decisions we made on our own"). Every take-over is written to the audit trail with action `IMPORT`.

Group 7 always includes the participations in `GET /framework-contracts`, so we read only that list. A contract is matched by the pair (contract ID, supplier ID), as Group 7 offers carry both. Their offers are not used yet (US-07).

Example `GET /api/suppliers?selectable=true`:

```json
[
  {
    "id": "db02ed83-fedf-4855-bf0c-9f420ff84b80",
    "name": "TechCorp",
    "active": true,
    "selectable": true,
    "not_selectable_reason": null,
    "current_contract": {
      "id": "14081584-42fe-450f-9189-1cbae83fe6f6",
      "supplier_id": "db02ed83-fedf-4855-bf0c-9f420ff84b80",
      "reference": "FWA-2026-001",
      "valid_from": "2026-01-01",
      "valid_to": "2026-12-31",
      "status": "ACTIVE"
    },
    "contracts": [ "... same contract objects ..." ]
  }
]
```

## Contract versions and negotiation (US-03)

A framework contract can have many versions, one per negotiation round. A version carries the price limits of that round: the maximum daily rate per role and seniority level (EUR) and an optional travel surcharge cap. Changes need the Sourcing Manager. Reading is open to everyone.

### Version status

| Status | Meaning | Who sets it |
|---|---|---|
| `DRAFT` | Being prepared | Created as draft (default) |
| `IN_NEGOTIATION` | Being negotiated | Person, from `DRAFT` |
| `ACTIVE` | The agreed price limits | Person, from `DRAFT` or `IN_NEGOTIATION` |
| `SUPERSEDED` | Replaced by a newer active version | Automatic only, when a newer version is activated |

Only one version per framework contract can be `ACTIVE`. The database enforces this as well. Activating a version sets the previous `ACTIVE` one to `SUPERSEDED`. `ACTIVE` and `SUPERSEDED` versions are read only: their rates and cap cannot be changed (409). `SUPERSEDED` is final.

### Endpoints

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/framework-contracts/{id}/versions` | | All versions, oldest first, each with its rates |
| POST | `/api/framework-contracts/{id}/versions` | `{"status": "DRAFT", "version_date": "2026-11-26", "copy_previous": true}` | 201. `version_date` defaults to today. `copy_previous: true` copies the rates and travel cap of the latest version; rates of deactivated roles are left out. 409 if there is no version to copy from or the contract is terminated |
| GET | `/api/contract-versions/{id}` | | One version with its rates. `editable` tells whether it can still be changed |
| PUT | `/api/contract-versions/{id}/rates` | `{"travel_surcharge_cap": 60, "rates": [{"role_id": "...", "seniority": "SENIOR", "max_daily_rate": 850, "currency": "EUR"}]}` | Replaces all rates (used by the rate grid). `travel_surcharge_cap`: if the field is left out the cap stays as it is, `null` removes it. 422 for a role that does not exist or is deactivated, a role and level given twice, a rate not above 0, or a missing currency. 409 if the version is `ACTIVE` or `SUPERSEDED` |
| PUT | `/api/contract-versions/{id}/travel-cap` | `{"travel_surcharge_cap": 250.5}` or `{"travel_surcharge_cap": null}` | US-05. Sets, changes or removes the cap of one version without touching its rates. The field is mandatory, `null` removes the cap. 422 for a negative value, more than 100000, more than two decimals or a missing field. 409 if the version is `ACTIVE` or `SUPERSEDED`. 403 for everybody except the Sourcing Manager. No audit entry if the value does not change |
| POST | `/api/contract-versions/{id}/status` | `{"status": "IN_NEGOTIATION"}` or `{"status": "ACTIVE"}` | 409 if the move is not allowed (for example from `ACTIVE` back to `IN_NEGOTIATION`, or from `SUPERSEDED`). Activation supersedes the previous active version |
| GET | `/api/framework-contracts/{id}/versions/compare?from_version=1&to_version=2` | | Rate by rate comparison by version number. Each row: `change` (`added`, `removed`, `changed`, `unchanged`), `from_rate`, `to_rate`, `delta` (to minus from). Also the travel cap of both versions |

Example version (`GET /api/contract-versions/{id}`):

```json
{
  "id": "3f0c...",
  "framework_contract_id": "14081584-42fe-450f-9189-1cbae83fe6f6",
  "version_number": 2,
  "version_date": "2026-11-26",
  "status": "ACTIVE",
  "travel_surcharge_cap": 60.0,
  "editable": false,
  "rates": [
    { "role_id": "7c1e...", "role_name": "Backend Developer", "seniority": "SENIOR", "max_daily_rate": 850.0, "currency": "EUR" }
  ]
}
```

Every change (create, copy, rates saved, status change, activation and supersede) is written to the audit trail with entity `contract_version`.

### Travel surcharge cap (US-05)

- One cap per contract version (a single field of the version, so there can never be two). It applies to all roles and seniority levels and is returned as `travel_surcharge_cap` with every version, next to the rates.
- **Unit: an amount in EUR, not a percentage** (proposal, the team must confirm). Allowed values: 0 to 100000 with at most two decimals. `null` means no cap. 0 is a real cap (no travel surcharge allowed).
- Only while the version is `DRAFT` or `IN_NEGOTIATION`. The cap of an `ACTIVE` or `SUPERSEDED` version is read only.
- A new version with `copy_previous: true` takes over the cap of the latest version.
- Every change is in the audit trail, for example `version 1: travel cap none -> 250.5 EUR`.

## Maximum daily rates per role and level (US-04)

Each contract version has exactly one maximum daily rate per role and seniority level. Role, level, rate and currency are all mandatory, and the rate must be above zero. A role and level without a rate is **not allowed** for the supplier. Rates of an `ACTIVE` or `SUPERSEDED` version cannot be changed (409). Reading is open to everyone. Changes need the Sourcing Manager.

Currency: only `EUR` is accepted for now (`Currency` in `schemas_versions.py`). Adding another currency is a team decision.

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/contract-versions/{id}/rates` | | All rates of a version, sorted by role name and level |
| GET | `/api/contract-versions/{id}/max-rate?role_id=...&seniority=SENIOR` | | The maximum rate for one version, role and level. **404 "Not allowed"** if there is no rate for this combination |
| POST | `/api/contract-versions/{id}/rates` | `{"role_id": "...", "seniority": "SENIOR", "max_daily_rate": 900, "currency": "EUR"}` | 201. 409 if the combination already has a rate (use PATCH), or the version is locked. 422 for an unknown or deactivated role, a missing field, a rate not above 0, or another currency |
| GET | `/api/contract-rates/{rate_id}` | | One rate |
| PATCH | `/api/contract-rates/{rate_id}` | `{"max_daily_rate": 950}` and/or `{"currency": "EUR"}` | At least one field. 409 if the version is locked. 422 for an invalid value |
| DELETE | `/api/contract-rates/{rate_id}` | | 204. Afterwards the role and level are not allowed in this version. 409 if the version is locked |

Every add, change and removal is written to the audit trail with entity `contract_version` and actions `RATE_ADD`, `RATE_CHANGE` and `RATE_DELETE`.

Example rate (`GET /api/contract-rates/{rate_id}`):

```json
{ "role_id": "7c1e...", "role_name": "Backend Developer", "seniority": "SENIOR", "max_daily_rate": 900.0, "currency": "EUR" }
```

## Audit trail (all stories)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/audit-log?limit=50&entity=supplier&entity=framework_contract&entity=contract_version` | Sourcing Manager only, newest first. `entity` is optional and can be repeated. Values so far: `role_category`, `role`, `supplier`, `framework_contract`, `contract_version`. Action `IMPORT` = taken over from Group 7 |
| GET | `/api/audit-log?after_id=<id>&limit=100` | Change feed (see below). Sourcing Manager only, oldest first |

Every change (create, rename, deactivate, activate, terminate, date change, rates saved, status change, supersede) is stored with user, time, entity, action and detail.

### Change feed (for polling)

Every audit entry has an `id` that is unique and grows with every change. To get changes without webhooks, a client:

1. Reads the full data once with the list endpoints (snapshot).
2. Keeps the last `id` it has processed, starting at `0`.
3. Calls `GET /api/audit-log?after_id=<last id>&limit=100`. The response holds only newer entries, oldest first. Empty list = nothing new.
4. For each entry, re-reads the changed object with its GET endpoint (`entity` and `entity_id` say which one) and stores the new `id` as the cursor.

Example entry (`entity` `contract_version`, `entity_id` = version ID):

```json
{
  "id": 42,
  "created_at": "2026-11-26T09:14:03Z",
  "actor": "Abbasi",
  "entity": "contract_version",
  "entity_id": "b7c1d2e3-0000-4000-8000-000000000001",
  "action": "STATUS",
  "detail": "IN_NEGOTIATION -> ACTIVE"
}
```

Notes:
- The feed does not push: webhooks and automatic retries are not implemented yet. A client must poll.
- `detail` is text for people to read. Use `entity`, `entity_id` and `action` in code, not `detail`.
- The feed is for Sourcing Manager accounts only (development stand-in, see README). Group 5 needs a read account before it can use it.

## Error format

```json
{ "detail": "A role category with this name already exists" }
```

Codes: `403` wrong role, `404` unknown ID, `409` conflict (duplicate, overlap, inactive parent, terminated), `422` invalid input (for example empty name or wrong date order).

## Still to be agreed with other groups

Event schemas and expert IDs, volume unit, cloud URL (see messages to Groups 1, 2, 3, 4, 5, 7).
Agreed with Group 7: naming (camelCase for what we send, snake_case for our API as it is), role IDs from `GET /api/catalogue` (we are the only owner of the catalogue), and the status mapping for the take-over.
Open with Group 7: `/sourcing-requests` and the `RequestSent` event. Group 7 is waiting for our draft.

## Group 3 (capacity gap) - agreed contract, version 0.7.0-draft

- Group 3 sends `POST /api/requests` with `source` = `GROUP3_CAPACITY_GAP`, `sourceReference` (their capacity-gap ID), `teamId`, `startDate`, `endDate`, `fte`, `volumePersonDays`, `responseDeadline`, and `roleId` + `seniorityLevel` chosen by the Team Lead from `GET /api/catalogue` (we are the only owner of roles, Group 3 keeps no copy).
- One request is one position, `fte` is at most 1. A gap of 1.5 FTE is sent as two requests (1.0 and 0.5) with different `sourceReference` (`gap-123-1`, `gap-123-2`). This is our proposal, the team confirms it.
- Status: Group 3 polls `GET /api/requests?source=GROUP3_CAPACITY_GAP&sourceReference=...` or `GET /api/requests/{requestId}`. The event `RequestStatusChanged` also carries `teamId`, `startDate`, `endDate`, `fte` (webhook address `GROUP3_EVENT_URL`, or `GET /api/events`).
- Planned external capacity (`ExternalExpertSelected`, called ExternalExpertPlanned before, one shared event with `sourceReference`, `teamId`, `startDate`, `endDate`, `fte`) needs the expert selection (US-11). **Not implemented yet.**
- Authentication: one API key per group in the header `X-API-Key`. We set them in the environment variable `API_KEYS` (`group1:key1;group3:key3`), the audit trail then shows `group1` or `group3`. Keys are given out in a private message, never in a channel.

## Group 1 (vacancies) - answers in version 0.8.0-draft

- **Authentication now:** header `X-API-Key` with the key of Group 1 (handed over in a private message). It is the only mechanism for other groups. `X-User-Role` is for local development only.
- **Create:** `POST /api/requests` with `source` = `GROUP1_VACANCY` and `sourceReference` = your vacancy UUID (unchanged). Same source + reference again: `200` with the existing request. **Proposal (not implemented):** same pair with a different content gets `409` with `existingRequestId`.
- **Find / poll:** `GET /api/requests?source=GROUP1_VACANCY&sourceReference=<vacancy UUID>` or `GET /api/requests/{requestId}`.
- **Several positions:** one request is one position. One position: `sourceReference` = vacancy UUID. Several: `<vacancy UUID>#1`, `<vacancy UUID>#2` ... Proposal, our team confirms.
- **Resubmission (proposal, not implemented):** `POST /api/requests/{requestId}/resubmit` brings a REJECTED or CANCELLED request back to DRAFT with the same `requestId` and `sourceReference`. So the vacancy UUID is preserved and no second request is needed.
- **`hiringManager`:** free text up to 100 characters, a name for display. Not checked, not resolved.
- **Events:** `RequestStatusChanged` always carries `eventId`, `eventType`, `occurredAt`, `version`, `requestId`, `source`, `sourceReference`, `status`, `previousStatus` (and `teamId`, `startDate`, `endDate`, `fte`). In the interface draft `version` and `sourceReference` are marked required.
- **Cancel (proposal, not implemented):** `POST /api/requests/{requestId}/cancel`.

## Group 5 (analytics) - read-only access, version 0.9.0-draft

- **Base URL:** the address of our Azure test environment. It is given in a private message, together with the key. The main address opens the API page (`/docs`).
- **Authentication:** header `X-API-Key: <key of Group 5>`. The key has the role `READER`: it reads the role catalogue, seniority levels, suppliers, framework contracts, contract versions, contract rates, requests, events and the **audit trail**. It cannot create or change anything (`403`). Wrong or missing key: `401`. Keys of other groups cannot read the audit trail.
- **Setup on our side:** Azure setting `API_KEYS` = `group1:<key>;group3:<key>;group5:<key>:READER` (the third part is the role; without it the key is a Hiring Manager key that may create requests).
- **Endpoints for the connector:** `GET /api/catalogue` (also `GET /api/seniority-levels`), `GET /api/suppliers`, `GET /api/framework-contracts`, `GET /api/framework-contracts/{id}/versions`, `GET /api/contract-versions/{id}`, `GET /api/contract-versions/{id}/rates`. Real example answers (fictional data): `docs/group5/SAMPLE_RESPONSES.md` and `docs/group5/sample-responses.json`. They are generated from the code with `python make_sample_responses.py` in the `backend` folder.
- **Audit trail:** `GET /api/audit-log?after_id=<last id>&limit=500` (oldest first, store the highest `id`), optional `entity=contract_version&entity=supplier`. Entries: `id`, `created_at`, `actor`, `entity`, `entity_id`, `action`, `detail`.
- **Field names:** the Sprint 1 and 2 endpoints above use `snake_case`, the request endpoints and the events use `camelCase`.
- **ExternalExpertSelected (sent since US-11, when the order is created):** the one shared event for a selected expert (it replaces the name `ExternalExpertPlanned`). Fields and rules: see US-11 below and `EVENTS_HANDOVER.md`.

## US-08 Offers and price check - version 0.10.0-draft (implemented)

Offers of the suppliers come from Group 7 and are checked automatically.

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/api/offers` | key of Group 7 (role `OFFER_INTAKE`) or Sourcing Manager | Store an offer and check it. `201` new, `200` the same offer ID again (nothing changes) |
| GET | `/api/offers?requestId=...&compliance=NON_COMPLIANT` | staff and read-only keys, not guests | Offers with the result of the check, newest first |

**Input (camelCase):** `id` (offer ID of Group 7), `requestId` (our request ID), `supplierId`, `expertId`, `dailyRate` and `travelSurcharge` (a number plus `currency`, or `{amount, currency}` as in the Group 7 contract), `status` (only `submitted`), `submittedAt`.

**Rules of the check** (against the contract version that was pinned when the request was sent, not a newer one):
- daily rate at most the maximum daily rate for role and level. Equal is allowed. Otherwise `RATE_ABOVE_MAXIMUM`.
- travel surcharge at most the cap of the version. Equal is allowed. Otherwise `TRAVEL_ABOVE_CAP`.
- no maximum for role and level: `RATE_MISSING`. Surcharge but no cap: `CAP_MISSING`. Another currency than the contract: `CURRENCY_MISMATCH`. These cannot be checked, so they are NON_COMPLIANT as well.
- `compliance` is `COMPLIANT` or `NON_COMPLIANT`. `reason` says why in words, `reasonCodes` lists the codes. `awardable` is false for NON_COMPLIANT: such an offer cannot be awarded (the award itself is a later story).
- after the response deadline of the request (end of that day, Frankfurt time): `422` code `AFTER_RESPONSE_DEADLINE`, nothing is stored, the audit trail notes it.

**Errors:** `{"detail": {"code": "...", "message": "..."}}` with `REQUEST_NOT_FOUND` 404, `REQUEST_NOT_SENT` 409, `DUPLICATE_OFFER_ID` 409, `SUPPLIER_NOT_ADDRESSED` 422, `AFTER_RESPONSE_DEADLINE` 422, `OFFER_NOT_SUBMITTED` 422.

**Answer:** `offerId`, `externalOfferId`, `requestId`, `supplierId`, `supplierName`, `expertId`, `dailyRate`, `currency`, `travelSurcharge`, `compliance`, `reason`, `reasonCodes`, `awardable`, `contractVersionNumber`, `maxDailyRate`, `travelSurchargeCap`, `submittedAt`, `receivedAt`, `receivedBy`.

**Event for Group 5:** `OfferChecked` with offer, request, supplier, role, level, department, compliance, reason codes, rates and caps (no names). Read it with `GET /api/events?event_type=OfferChecked` or as a webhook (`GROUP5_EVENT_URL`).

**Keys:** Azure setting `API_KEYS` gets one more entry for Group 7: `group7:<long key>:OFFER_INTAKE`. This key can only send offers. It cannot read suppliers, rates, offers or the audit trail.

## US-09 Compare offers and select an expert - version 0.11.0-draft (implemented)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/api/offers?requestId=...` + filters + sorting | staff and read-only keys, not guests | Offers side by side data |
| POST | `/api/offers/{offerId}/select` body `{"reason": "..."}` | Hiring Manager (a person who logged in; never an API key) | Select a COMPLIANT offer |

**Filters:** `compliance`, `status` (SUBMITTED or SELECTED), `maxRate` (daily rate up to), `availability` (available, proposed, assigned), `availableBy` (date: expert is available on or before it). **Sorting:** `sortBy` = `dailyRate`, `availableFrom`, `distanceToMaxRate`, `receivedAt` (default, newest first), `order` = `asc` or `desc`. Offers without a value for the sort field come last.

**Added to the offer answer:** `status` (SUBMITTED or SELECTED), `selectable`, `roleName`, `seniorityLevel`, `expert` (`pseudonymId`, `displayName`, `roleId`, `seniority`, `skills`, `availability`, `availableFrom`), `distanceToMaxRate` (maximum minus offered rate), `distanceToMaxRatePercent`, `distanceToTravelCap` (cap minus surcharge), `selection` (`selectedBy`, `selectedAt`, `reason`). The read-only key does not get `displayName`.

**Expert profile from Group 7:** the optional object `expert` inside `POST /api/offers`. All fields are optional. Without it the comparison shows "not sent".

**Rules:** only COMPLIANT (`409 OFFER_NOT_COMPLIANT`), reason mandatory with at least 10 characters (`422 REASON_REQUIRED`), one selected offer per request (`409 ALREADY_SELECTED`). Selecting the same offer again returns `200` and changes nothing. Stored in the new tables `offer_selection` and `offer_expert`, written to the audit trail (action `SELECT`).

**Event:** no event at the selection any more. The hand-over starts when the order is created (US-10/US-11, see below).

## US-10 Award, reject and order - version 0.12.0-draft (implemented)

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/api/requests/{id}/award` body `{"note": "..."}` (optional) | Contract Manager (a person who logged in; never an API key) | Award the selected offer, reject all other offers, create the order |
| GET | `/api/requests/{id}/award-preview` | staff | What the award will do (confirmation screen), or the existing order |
| GET | `/api/orders`, `/api/orders/{orderId}` | staff and read-only keys | Orders (filter `requestId`, `status`) |
| GET | `/api/orders/overview` | staff | Dashboard data of the Contract Manager |

**Rules:** the request needs a selected offer (`409 NO_SELECTED_OFFER`). A request can be awarded once (`409 ALREADY_AWARDED`, the database also enforces it). Order status is `ORDERED`. Offer status becomes `AWARDED` (the selected one) or `REJECTED` (all others, also NON_COMPLIANT ones). After the award `POST /api/offers` answers `409 REQUEST_ALREADY_ORDERED`.

**Order:** `orderId`, `orderNumber`, `status`, `requestId`, `offerId`, `externalOfferId`, `supplierId`, `supplierName`, `expert` (`expertId`, `pseudonymId`, `displayName`), `roleId`, `roleName`, `seniorityLevel`, `dailyRate`, `currency`, `travelSurcharge`, `startDate`, `endDate`, `volumePersonDays`, `budget`, `budgetBasis`, `contractReference`, `contractVersionNumber`, `departmentId`, `note`, `createdBy`, `createdAt`. **Budget** = agreed daily rate x requested person-days, rounded to cents. The travel surcharge is shown but not included in the budget. Group 7 confirmed that `travelSurcharge` (offer) and `travelSurchargeCap` (contract version) are both per working day and in the currency of the daily rate, so they are compared directly. Adding it to the budget is a team decision. Rate, period, budget and the contract version are copied into the order and do not change later. The read-only key gets no `displayName`.

**Events** (stored, read with `GET /api/events?event_type=...&after_id=...`, optional webhooks):
- `OfferAwarded` to Group 7 and Group 5: `orderId`, `orderNumber`, `orderStatus`, `offerId`, `externalOfferId`, `requestId`, `supplierId`, `expertId`, `expertPseudonymId`, `roleId`, `seniorityLevel`, `departmentId`, `dailyRate`, `currency`, `travelSurcharge`, `startDate`, `endDate`, `volumePersonDays`, `budget`, `contractId`, `contractVersionNumber`, `awardedAt`. This is the agreed rate that Group 5 asked for.
- `OfferRejected` to Group 7, one per other offer: `offerId`, `externalOfferId`, `requestId`, `supplierId`, `expertId`, `reasonCode` (`ANOTHER_OFFER_AWARDED`), `reason`, `awardedOfferId`, `awardedExternalOfferId`, `rejectedAt`.
- Webhook settings: `GROUP7_EVENT_URL`, `GROUP5_EVENT_URL`. Not set = stored only.

**Open with Group 7:** events (their webhook) or our call to their `POST /offers/{offerId}/decision`? Until they decide, we only publish the events.

**Unit of the travel surcharge (agreed with Group 7, 20.12.2026):** `travelSurcharge` of an offer and the `travelSurchargeCap` of the contract version are both **per working day** and in the same currency as the daily rate. The price check compares them directly.

## US-11 Hand over the selected expert - version 0.13.0-draft (implemented)

Full spec for Groups 2, 3, 4, 5: `EVENTS_HANDOVER.md`.

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/api/orders/{orderId}/extend` `{"newEndDate": "...", "additionalPersonDays": 20, "reason": "..."}` | Contract Manager (a person) | Extend the order, event `ExternalExpertChanged` |
| POST | `/api/orders/{orderId}/cancel` `{"reason": "...", "lastDay": "..."}` | Contract Manager (a person) | Cancel (no `lastDay`) or end early, event `ExternalExpertCancelled`, status `CANCELLED` |
| GET | `/api/orders/{orderId}/handover` | staff | The hand-over events of the order and their delivery |
| GET | `/api/events?after_id=&event_type=&limit=` | staff, `READER` keys, `EVENT_READER` keys | Poll the events (an `EVENT_READER` key sees only the events sent to its group) |
| POST | `/api/events/{id}/redeliver` | Sourcing or Contract Manager (a person) | Send an event again to the receivers whose webhook call failed |

**Events** (to Groups 2, 3, 4 and 5): `ExternalExpertSelected` (once, when the order is created), `ExternalExpertChanged` (each extension), `ExternalExpertCancelled` (once). Content: `orderId`, `expertId`, `roleId`, `roleName`, `seniorityLevel`, `startDate`, `endDate`, `team`, `teamId`, `idempotencyKey` and the envelope (`eventId`, `eventType`, `occurredAt`, `version`, `requestId`). No rate, no name, no supplier, no budget.

**No duplicates:** `idempotencyKey` = `orderId:KIND:counter` (also the webhook header `Idempotency-Key`). SELECTED and CANCELLED exist once per order (unique key in the table `order_handover`), CHANGED counts up. Extending to the same end date again, cancelling again, awarding again: answered, nothing is sent twice. A retry has the same `eventId` and key.

**Rules:** extension needs a later end date (`409 INVALID_END_DATE`), a cancelled order cannot be extended (`409 ORDER_CANCELLED`), cancelling needs a reason of at least 10 characters (`422 REASON_REQUIRED`), `lastDay` between start and end date (`422 INVALID_LAST_DAY`). An extension with `additionalPersonDays` calculates the budget again. A cancelled order is not counted in the budget total, and its request cannot be awarded again.

**Keys:** `EVENT_READER` is a new role for the keys of Groups 2, 3 and 4 (`API_KEYS=group2:<key>:EVENT_READER;...`). The key name must be the group name (`group2`), because the events are filtered by it. The key can read nothing but its own events.


## US-12 Approve timesheets and check invoices - version 0.14.0-draft (implemented)

Full spec for Group 7 and Group 5: `EVENTS_BILLING.md`.

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/api/timesheets` | Group 7 key (`OFFER_INTAKE`) or Sourcing Manager | Timesheet of an order (`id`, `orderId` or `requestId`, `periodStart`, `periodEnd`, `days`, `travelDays`). Same `id` again: 200, nothing changes |
| GET | `/api/timesheets?orderId=&status=` | staff | List |
| POST | `/api/timesheets/{id}/approve` `{"comment": "..."}` | Contract Manager (a person) | Approve, event `TimesheetApproved` to Group 7 and Group 5 |
| POST | `/api/timesheets/{id}/reject` `{"comment": "..."}` | Contract Manager (a person) | Reject, comment of at least 10 characters (`422 COMMENT_REQUIRED`), event `TimesheetRejected` to Group 7 |
| POST | `/api/invoices` | Group 7 key or Sourcing Manager | Invoice (`id`, `orderId`, `invoiceNumber`, `invoiceDate`, `amount` = total net, `travelAmount`, `currency`, `days`, optional period). Answer has the `check` |
| GET | `/api/invoices?orderId=` | staff | Invoices with the current check |
| GET | `/api/orders/{id}/billing` | staff, `READER` keys | Order, budget use, timesheets, invoices |

**Invoice check:** expected = approved days x daily rate of the order + approved travel days x travel surcharge (at most the cap of the offer). With a period only the timesheets inside it count. Result `MATCH` or `DIFFERENCE` (difference of more than 0.01) with reason codes `AMOUNT_ABOVE_EXPECTED`, `AMOUNT_BELOW_EXPECTED`, `TRAVEL_ABOVE_ALLOWED`, `DAYS_MISMATCH`, `CURRENCY_MISMATCH`, `NO_APPROVED_TIMESHEETS`. The check is calculated again on every read, so a later approval changes it. The event `InvoiceChecked` is sent once at intake.

**Budget use:** approved days x order rate against the order budget (travel not included). Warning `WARNING_80` from 80 %, `EXCEEDED` above 100 %. Invoiced amount without the travel part counts too (worst value wins). Event `OrderBudgetWarning` to Group 5 once per level.

**Rules:** the period must lie inside the order (`422 PERIOD_OUTSIDE_ORDER`), may not overlap a timesheet that is not rejected (`409 PERIOD_OVERLAP`), travel days at most days. A rejected timesheet is not changed: Group 7 sends a corrected one with a new ID.
