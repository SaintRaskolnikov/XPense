"""Calculations shared by the legacy and Next investment workspaces.

The figures are planning estimates, not a replacement for a product statement or
tax advice. All rates originate from the user's own investment record.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


ZERO = Decimal("0")
HUNDRED = Decimal("100")
MONEY = Decimal("0.01")
RATE = Decimal("0.0001")


def as_decimal(value, default=ZERO):
    try:
        return Decimal(str(value if value is not None else default))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def decimal_string(value, quantizer=MONEY):
    return f"{as_decimal(value).quantize(quantizer, rounding=ROUND_HALF_UP):f}"


def normalize_rate_schedule(value):
    """Return only valid, sorted rate changes stored as JSON-safe values."""
    if not isinstance(value, list):
        return []

    normalized = []
    seen_dates = set()
    for row in value:
        if not isinstance(row, dict):
            continue
        try:
            effective_date = date.fromisoformat(str(row.get("effectiveDate") or row.get("effective_date")))
            annual_rate = as_decimal(row.get("annualRate", row.get("annual_rate")))
        except (TypeError, ValueError):
            continue
        if effective_date in seen_dates or annual_rate < Decimal("-100") or annual_rate > Decimal("1000"):
            continue
        seen_dates.add(effective_date)
        normalized.append({
            "effectiveDate": effective_date.isoformat(),
            "annualRate": decimal_string(annual_rate, RATE),
        })
    return sorted(normalized, key=lambda row: row["effectiveDate"])


def _interest_for_segment(principal, annual_rate, days, compounds, frequency):
    if days <= 0 or not principal:
        return ZERO

    rate = annual_rate / HUNDRED
    if not compounds or frequency in {"none", "at_maturity"} or rate <= Decimal("-1"):
        return principal * rate * Decimal(days) / Decimal("365")

    periods_per_year = {"monthly": 12, "quarterly": 4, "annually": 1}.get(frequency, 1)
    completed_periods = int(Decimal(days * periods_per_year) / Decimal("365"))
    completed_days = Decimal(completed_periods * 365) / Decimal(periods_per_year)
    remaining_days = max(ZERO, Decimal(days) - completed_days)
    compounded_balance = principal * (ONE_PLUS(rate / Decimal(periods_per_year)) ** completed_periods)
    projected_balance = compounded_balance * (Decimal("1") + rate * remaining_days / Decimal("365"))
    return projected_balance - principal


def ONE_PLUS(value):
    return Decimal("1") + value


def _project_interest(starting_value, start_date, end_date, baseline_rate, schedule, compounds, frequency):
    current_rate = baseline_rate
    changes = []
    for row in schedule:
        effective_date = date.fromisoformat(row["effectiveDate"])
        rate = as_decimal(row["annualRate"])
        if effective_date <= start_date:
            current_rate = rate
        elif effective_date < end_date:
            changes.append((effective_date, rate))

    balance = starting_value
    interest_total = ZERO
    segment_start = start_date
    for segment_end, next_rate in changes + [(end_date, None)]:
        days = (segment_end - segment_start).days
        interest = _interest_for_segment(balance, current_rate, days, compounds, frequency)
        interest_total += interest
        if compounds:
            balance += interest
        segment_start = segment_end
        if next_rate is not None:
            current_rate = next_rate
    return interest_total


def investment_projection(investment, as_of=None):
    """Calculate one-year or maturity projection from the recorded current value."""
    as_of = as_of or date.today()
    projection_start = max(as_of, investment.start_date)
    default_end = projection_start + timedelta(days=365)
    if investment.end_date and investment.end_date < projection_start:
        projection_end = projection_start
    else:
        projection_end = investment.end_date or default_end
    current_value = as_decimal(investment.current_value)
    annual_rate = as_decimal(investment.annual_interest_rate)
    annual_fee_rate = as_decimal(investment.annual_fee_rate)
    tax_rate = as_decimal(investment.estimated_tax_rate)
    schedule = normalize_rate_schedule(investment.rate_schedule)
    after_fee_schedule = [
        {
            **row,
            "annualRate": decimal_string(as_decimal(row["annualRate"]) - annual_fee_rate, RATE),
        }
        for row in schedule
    ]
    compounds = bool(investment.interest_compounds)
    frequency = investment.compounding_frequency if compounds else "none"

    gross_interest = _project_interest(
        current_value,
        projection_start,
        projection_end,
        annual_rate,
        schedule,
        compounds,
        frequency,
    )
    after_fee_interest = _project_interest(
        current_value,
        projection_start,
        projection_end,
        annual_rate - annual_fee_rate,
        after_fee_schedule,
        compounds,
        frequency,
    )
    estimated_fees = gross_interest - after_fee_interest
    estimated_tax = max(ZERO, after_fee_interest) * tax_rate / HUNDRED
    net_interest = after_fee_interest - estimated_tax
    projected_value = current_value + net_interest if compounds else current_value
    next_rate_change = next(
        (row for row in schedule if date.fromisoformat(row["effectiveDate"]) > as_of),
        None,
    )
    actual_gain = current_value - as_decimal(investment.initial_amount)

    return {
        "asOfDate": as_of.isoformat(),
        "projectionDate": projection_end.isoformat(),
        "projectionDays": (projection_end - projection_start).days,
        "grossInterest": decimal_string(gross_interest),
        "estimatedFees": decimal_string(estimated_fees),
        "estimatedTax": decimal_string(estimated_tax),
        "netInterest": decimal_string(net_interest),
        "projectedValue": decimal_string(projected_value),
        "interestPaidOut": decimal_string(net_interest if not compounds else ZERO),
        "actualGain": decimal_string(actual_gain),
        "rateSchedule": schedule,
        "nextRateChange": next_rate_change,
        "isIndicative": True,
    }
