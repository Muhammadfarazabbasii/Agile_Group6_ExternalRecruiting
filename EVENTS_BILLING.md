# US-12 Timesheets, invoices and budget - interface for Group 7 and Group 5 (version 0.14.0-draft)

Base URL and keys: only by private message. Header `X-API-Key`. All amounts are net, in the currency of the order. No expert name is sent in any event.

## Group 7 sends to us

Same key as for offers (role `OFFER_INTAKE`). `orderId` comes from our `OfferAwarded` event (alternatively `requestId`).

`POST /api/timesheets`
```json
{ "id": "ts-001", "orderId": "<orderId>", "supplierId": "<supplierId>", "expertId": "<expertId>",
  "periodStart": "2027-03-01", "periodEnd": "2027-03-31", "days": 20, "travelDays": 4, "note": "March" }
```
`POST /api/invoices`
```json
{ "id": "inv-001", "orderId": "<orderId>", "invoiceNumber": "RE-2027-03", "invoiceDate": "2027-04-05",
  "periodStart": "2027-03-01", "periodEnd": "2027-03-31", "amount": 1900.00, "travelAmount": 160.00, "currency": "EUR", "days": 20 }
```
- `amount` is the total net amount including the travel part. Same `id` again: 200, nothing changes.
- Periods must lie inside the order and may not overlap a timesheet that is not rejected. A rejected timesheet is not changed: send a corrected one with a new `id`.
- We compare the invoice with approved days x daily rate of the order + approved travel days x travel surcharge (at most the cap). Without a period all approved days count.

## Events (webhook `GROUP7_EVENT_URL` / `GROUP5_EVENT_URL`, header `Idempotency-Key`, or polling `GET /api/events?event_type=...&after_id=...`)

| Event | To | Content |
|---|---|---|
| `TimesheetApproved` | Group 7, Group 5 | `timesheetId`, `externalTimesheetId`, `orderId`, `orderNumber`, `supplierId`, `expertId`, `periodStart`, `periodEnd`, `days`, `travelDays`, `approvedAmount`, `currency`, `comment`, `approvedAt` |
| `TimesheetRejected` | Group 7 | same IDs and period, `comment` (mandatory), `rejectedAt` |
| `InvoiceChecked` | Group 5 | `invoiceId`, `externalInvoiceId`, `orderId`, `supplierId`, `roleId`, `departmentId`, `currency`, `invoicedAmount`, `expectedAmount`, `difference`, `approvedDays`, `status` (`MATCH` / `DIFFERENCE`), `reasonCodes` |
| `OrderBudgetWarning` | Group 5 | `orderId`, `level` (`WARNING_80` / `EXCEEDED`), `budget`, `approvedAmount`, `usePercent`, `currency`, `supplierId`, `roleId`, `departmentId` |

Plus the envelope `eventId`, `eventType`, `occurredAt`, `version`, `requestId`. Each event is sent once; retries carry the same `Idempotency-Key`.

## Group 5 reads

`GET /api/orders/{orderId}/billing` with the `READER` key: order, budget use, timesheets, invoices with check. `GET /api/orders` lists the orders.
