"""US-08: is an offer within the price limits of the contract version that was pinned when the request was sent?

One pure function, no database, so every rule can be tested alone:
  - daily rate at most the maximum daily rate of (version, role, level). Equal is allowed.
  - travel surcharge at most the cap of the version. Equal is allowed.
  - no limit found (no rate for the role and level, no cap although there is a surcharge) -> NON_COMPLIANT, because the offer
    cannot be checked. An offer that cannot be checked must not be awarded.
  - another currency than the contract -> NON_COMPLIANT (we do not convert).
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

COMPLIANT = "COMPLIANT"
NON_COMPLIANT = "NON_COMPLIANT"

RATE_ABOVE_MAXIMUM = "RATE_ABOVE_MAXIMUM"
RATE_MISSING = "RATE_MISSING"
CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
TRAVEL_ABOVE_CAP = "TRAVEL_ABOVE_CAP"
CAP_MISSING = "CAP_MISSING"


@dataclass
class Check:
    compliance: str
    reasons: list[tuple[str, str]] = field(default_factory=list)  # (code, text)

    @property
    def reason(self) -> str:
        return "; ".join(text for _, text in self.reasons)

    @property
    def codes(self) -> str:
        return ",".join(code for code, _ in self.reasons)


def money(value: float | int | str | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def check_offer(*, daily_rate, currency: str, travel_surcharge, max_daily_rate, rate_currency: str | None,
                travel_cap, version_number: int) -> Check:
    reasons: list[tuple[str, str]] = []
    where = f"contract version {version_number}"
    if max_daily_rate is None:
        reasons.append((RATE_MISSING, f"No maximum daily rate for this role and level in {where}, the offer cannot be checked"))
    else:
        if rate_currency and currency.upper() != rate_currency.upper():
            reasons.append((CURRENCY_MISMATCH, f"Offer currency {currency.upper()} differs from the contract currency {rate_currency}"))
        elif money(daily_rate) > money(max_daily_rate):
            reasons.append((RATE_ABOVE_MAXIMUM, f"Daily rate {money(daily_rate)} {currency.upper()} is above the maximum {money(max_daily_rate)} in {where}"))
    if travel_surcharge is not None and money(travel_surcharge) > 0:
        if travel_cap is None:
            reasons.append((CAP_MISSING, f"No travel surcharge cap in {where}, the surcharge cannot be checked"))
        elif money(travel_surcharge) > money(travel_cap):
            reasons.append((TRAVEL_ABOVE_CAP, f"Travel surcharge {money(travel_surcharge)} is above the cap {money(travel_cap)} in {where}"))
    return Check(NON_COMPLIANT if reasons else COMPLIANT, reasons)
