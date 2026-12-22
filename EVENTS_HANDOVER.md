# Event spec: hand over the selected expert (US-11)

Version 0.13.0-draft. For Group 2 (Onboarding), Group 3 (Capacity), Group 4 (Learning) and Group 5. Sender: Group 6 (External Recruiting).
All names are camelCase. Dates are `YYYY-MM-DD`. Times are UTC (ISO 8601).

## When is an event sent?

| Event | When | How often |
|---|---|---|
| `ExternalExpertSelected` | The order is created (the Contract Manager awarded the offer) | Once per order |
| `ExternalExpertChanged` | The order is extended (new end date) | Once per extension (1, 2, 3 ...) |
| `ExternalExpertCancelled` | The order is cancelled, or ended early | Once per order |

The selection by the Hiring Manager alone sends nothing. The hand-over starts when the order exists.

## What is in an event?

Only the expert ID, role, level, start date, end date and team. **No rate, no name, no supplier, no budget, no other personal data.**

```json
{
  "eventId": "6c1e0a52-8a1f-4a5e-9b8e-2f0c4d7b9e11",
  "eventType": "ExternalExpertSelected",
  "occurredAt": "2026-12-22T09:41:03+00:00",
  "version": 1,
  "requestId": "0519ad53-fcc1-469e-96a9-114dca729edb",
  "orderId": "3f5b8e0a-6f0a-4b34-9c3a-1d6d3b2e9a77",
  "expertId": "exp-017",
  "roleId": "7aebaabc-ab55-4907-932d-655d0cfd6a32",
  "roleName": "Backend Developer",
  "seniorityLevel": "SENIOR",
  "startDate": "2027-02-20",
  "endDate": "2027-08-19",
  "team": "team-42",
  "teamId": "team-42",
  "idempotencyKey": "3f5b8e0a-6f0a-4b34-9c3a-1d6d3b2e9a77:SELECTED:1"
}
```

* `expertId`: the ID that Group 7 gave the expert (not a name). Use it to look the person up at Group 7, if you are allowed to.
* `team` and `teamId` have the same value (`teamId` is the name Group 3 uses). It can be `null` if the request had no team.
* `roleId` is from our role catalogue (same UUIDs as in `role-catalogue.json`).

`ExternalExpertChanged` has the same fields, `endDate` is the **new** end date, plus:
`"changeType": "EXTENSION"`, `"previousEndDate": "2027-08-19"`, and `idempotencyKey` ends with `:CHANGED:<n>`.

`ExternalExpertCancelled` has the same fields plus `"cancelledAt": "2026-12-22T10:02:11+00:00"` and `"lastDay": null`.
`lastDay` is `null` when the whole order is cancelled. For an early end, `lastDay` is the last working day and `endDate` has the same value.

## No duplicates (idempotency)

* Every event has an `idempotencyKey` = `<orderId>:<SELECTED|CHANGED|CANCELLED>:<counter>`.
* A webhook call carries the same value in the HTTP header `Idempotency-Key`.
* A retry (after a failed call) has the **same** `eventId` and the same key. Store the keys you processed and ignore a key you already have. Answer `2xx` also for a repeated key.
* On our side the database allows `SELECTED` and `CANCELLED` once per order, so the same expert is never sent twice for the same order. `CHANGED` counts up (1, 2, 3).

## How do you receive the events?

1. **Webhook (push).** We `POST` the JSON to your HTTPS address (we set `GROUP2_EVENT_URL`, `GROUP3_EVENT_URL`, `GROUP4_EVENT_URL`, `GROUP5_EVENT_URL`). Send us the address by private message. A `2xx` answer means delivered. One try with a timeout of 3 seconds. If it fails we note it and the Sourcing or Contract Manager can send the event again (same payload and same key).
2. **Polling.** `GET /api/events?after_id=<last id>&limit=100` with the header `X-API-Key` (a key with the role `EVENT_READER` that only reads the events sent to your group, optionally `&event_type=ExternalExpertSelected`). Oldest first. Store the highest `id` you processed. This works without any public address on your side.

Without a webhook address an event is only stored, so nothing is lost.

## What comes back (open)

Group 4 (Learning) sends the completion status back to us. This is **not built yet**. Please tell us how you want to do it: a webhook from you to us, or do we poll your API? Proposal for the message: `orderId`, `expertId`, `status` (`NOT_STARTED`, `IN_PROGRESS`, `COMPLETED`), `completedAt`.
