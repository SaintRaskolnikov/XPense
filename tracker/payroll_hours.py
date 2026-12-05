"""Auditable half-hour time and overtime calculations.

The legal defaults follow the Portuguese Labour Code, but remain editable because
collective agreements, contracts and work schedules can change the result.
"""

from collections import defaultdict
from datetime import time, timedelta
from decimal import Decimal

from django.utils import timezone

from .models import CompanyTimeEntry, CompanyTimeEntrySettlement

ZERO = Decimal("0.00")
HALF_HOUR = 30

DEFAULT_RULES = {
    "monthly_regular_hours": "173.33",
    "annual_threshold_hours": "100",
    "first_hour_premium": "0.25",
    "subsequent_hour_premium": "0.375",
    "high_first_hour_premium": "0.50",
    "high_subsequent_hour_premium": "0.75",
    "rest_day_premium": "0.50",
    "high_rest_day_premium": "1.00",
    "night_premium": "0.25",
    "inconvenient_premium": "0.00",
    "saturday_premium": "0.00",
    "sunday_premium": "0.50",
    "night_start": "22:00",
    "night_end": "07:00",
    "inconvenient_start": "20:00",
    "inconvenient_end": "07:00",
    "weekly_rest_day": "sunday",
    "premium_combination": "highest_only",
    "holiday_dates": [],
    "legal_reference": "Codigo do Trabalho: artigos 223, 228, 266 e 268; confirmar IRCT/contrato aplicavel.",
}


def overtime_rules(settings_obj=None):
    values = dict(DEFAULT_RULES)
    values.update(getattr(settings_obj, "overtime_rules", None) or {})
    return values


def rule_decimal(rules, key, fallback="0"):
    try:
        return Decimal(str(rules.get(key, fallback)).replace(",", "."))
    except (ArithmeticError, TypeError, ValueError):
        return Decimal(fallback)


def rule_clock(rules, key, fallback):
    raw = str(rules.get(key) or fallback)
    try:
        hour, minute = raw.split(":", 1)
        return time(int(hour), int(minute))
    except (TypeError, ValueError):
        return time.fromisoformat(fallback)


def hourly_rate(employee):
    override = employee.hourly_rate_override
    if override is not None and override > ZERO:
        return Decimal(override).quantize(Decimal("0.0001"))
    if employee.pay_basis == "hourly":
        return Decimal(employee.default_gross_salary or ZERO).quantize(Decimal("0.0001"))
    hours = Decimal(employee.contractual_monthly_hours or ZERO)
    if hours <= ZERO:
        return ZERO
    return (Decimal(employee.default_gross_salary or ZERO) / hours).quantize(Decimal("0.0001"))


def hourly_monthly_gross(employee):
    weekly_hours = Decimal(employee.contractual_weekly_hours or ZERO)
    annual_months = Decimal("12")
    annual_weeks = Decimal("52")
    monthly_hours = weekly_hours * annual_weeks / annual_months
    return (monthly_hours * hourly_rate(employee)).quantize(Decimal("0.01"))


def hourly_days_gross(employee, worked_days):
    return (
        hourly_monthly_gross(employee)
        * Decimal(worked_days)
        / Decimal("30")
    ).quantize(Decimal("0.01"))


def entry_duration_minutes(entry):
    seconds = (entry.ended_at - entry.started_at).total_seconds()
    minutes = int(seconds // 60)
    if seconds <= 0 or minutes % HALF_HOUR:
        raise ValueError("Cada intervalo deve ter duração positiva em blocos de 30 minutos.")
    return minutes


def _month_start(value):
    return value.replace(day=1)


def _next_month(value):
    if value.month == 12:
        return value.replace(year=value.year + 1, month=1, day=1)
    return value.replace(month=value.month + 1, day=1)


def _local(value):
    return timezone.localtime(value) if timezone.is_aware(value) else value


def _slice_starts(start, end):
    cursor = start
    while cursor < end:
        next_cursor = min(cursor + timedelta(minutes=HALF_HOUR), end)
        yield cursor, next_cursor
        cursor = next_cursor


def _midpoint(start, end):
    return start + (end - start) / 2


def _clock_in_window(value, start, end):
    if start <= end:
        return start <= value < end
    return value >= start or value < end


def _holiday_dates(rules):
    return {str(item) for item in rules.get("holiday_dates", []) if item}


def _premium_for_slice(start, end, daily_overtime, annual_overtime, rules):
    midpoint = _midpoint(start, end)
    local_midpoint = _local(midpoint)
    work_date = local_midpoint.date()
    weekday = work_date.weekday()
    holiday = work_date.isoformat() in _holiday_dates(rules)
    night = _clock_in_window(
        local_midpoint.time(),
        rule_clock(rules, "night_start", "22:00"),
        rule_clock(rules, "night_end", "07:00"),
    )
    inconvenient = _clock_in_window(
        local_midpoint.time(),
        rule_clock(rules, "inconvenient_start", "20:00"),
        rule_clock(rules, "inconvenient_end", "07:00"),
    )
    threshold = int(rule_decimal(rules, "annual_threshold_hours", "100") * 60)
    high = annual_overtime >= threshold
    base_premium = (
        rule_decimal(rules, "high_subsequent_hour_premium" if daily_overtime >= 60 else "high_first_hour_premium")
        if high
        else rule_decimal(rules, "subsequent_hour_premium" if daily_overtime >= 60 else "first_hour_premium")
    )
    base_category = "overtime_following" if daily_overtime >= 60 else "overtime_first"
    rest_premium = rule_decimal(rules, "high_rest_day_premium" if high else "rest_day_premium")
    candidates = [(base_premium, base_category, 1)]
    if holiday:
        candidates.append((rest_premium, "holiday", 5))
    elif weekday == 6:
        candidates.append((max(rest_premium, rule_decimal(rules, "sunday_premium")), "sunday", 4))
    elif weekday == 5:
        saturday = rule_decimal(rules, "saturday_premium")
        if saturday > ZERO:
            candidates.append((saturday, "saturday", 3))
    if night:
        candidates.append((rule_decimal(rules, "night_premium"), "night", 2))
    if inconvenient:
        candidates.append((rule_decimal(rules, "inconvenient_premium"), "inconvenient", 2))
    premium, category, _priority = max(candidates, key=lambda item: (item[0], item[2]))
    return category, premium


def period_breakdowns(profile, employee, period_start, rules=None):
    rules = rules or DEFAULT_RULES
    next_month = _next_month(period_start)
    entries = list(
        CompanyTimeEntry.objects.filter(
            profile=profile,
            employee=employee,
            status="approved",
            started_at__date__lt=next_month,
        ).order_by("started_at", "pk")
    )
    monthly_regular = int(Decimal(employee.contractual_monthly_hours or rule_decimal(rules, "monthly_regular_hours", "173.33")) * 60)
    regular_remaining = {}
    annual_overtime = defaultdict(int)
    daily_overtime = defaultdict(int)
    result = {}
    for entry in entries:
        rows = []
        entry_date = _local(entry.started_at).date()
        month_key = entry_date.replace(day=1)
        regular_remaining.setdefault(month_key, monthly_regular)
        for start, end in _slice_starts(entry.started_at, entry.ended_at):
            if regular_remaining[month_key] >= HALF_HOUR:
                regular_remaining[month_key] -= HALF_HOUR
                continue
            local_start = _local(start)
            year = local_start.year
            category, premium = _premium_for_slice(start, end, daily_overtime[local_start.date()], annual_overtime[year], rules)
            rate = hourly_rate(employee)
            amount = (rate * Decimal(HALF_HOUR) / Decimal(60) * (Decimal(1) + premium)).quantize(Decimal("0.01"))
            rows.append({
                "category": category,
                "minutes": HALF_HOUR,
                "hourlyRate": f"{rate:.4f}",
                "premiumRate": f"{premium:.4f}",
                "amount": f"{amount:.2f}",
                "startedAt": start.isoformat(),
                "endedAt": end.isoformat(),
            })
            daily_overtime[local_start.date()] += HALF_HOUR
            annual_overtime[year] += HALF_HOUR
        result[entry.pk] = rows
    return result


def paid_minutes(entry):
    return sum(item.minutes for item in entry.settlements.all())


def preview_entry(entry, breakdown_rows):
    total_overtime = sum(int(row["minutes"]) for row in breakdown_rows)
    already_paid = min(paid_minutes(entry), total_overtime)
    unpaid_rows = breakdown_rows[already_paid // HALF_HOUR:]
    unpaid_amount = sum((Decimal(row["amount"]) for row in unpaid_rows), ZERO).quantize(Decimal("0.01"))
    return {
        "id": entry.pk,
        "employeeId": entry.employee_id,
        "workEntity": str(entry.work_entity or ""),
        "startedAt": entry.started_at.isoformat(),
        "endedAt": entry.ended_at.isoformat(),
        "status": entry.status,
        "durationMinutes": entry_duration_minutes(entry),
        "overtimeMinutes": total_overtime,
        "paidMinutes": already_paid,
        "unpaidMinutes": max(0, total_overtime - already_paid),
        "unpaidAmount": f"{unpaid_amount:.2f}",
        "breakdown": breakdown_rows,
        "notes": str(entry.notes or ""),
    }


def quote_overtime(profile, employee, period_start, policy="all_hours", cap_minutes=None, rules=None):
    if policy == "base_only":
        return 0, ZERO
    rules = rules or DEFAULT_RULES
    breakdowns = period_breakdowns(profile, employee, period_start, rules)
    remaining_cap = None if policy == "all_hours" else max(0, int(cap_minutes or 0) // HALF_HOUR * HALF_HOUR)
    total_minutes = 0
    total_amount = ZERO
    entries = CompanyTimeEntry.objects.filter(pk__in=breakdowns).prefetch_related("settlements").order_by("started_at", "pk")
    for entry in entries:
        rows = breakdowns.get(entry.pk, [])
        paid = paid_minutes(entry)
        for row in rows[paid // HALF_HOUR:]:
            if remaining_cap is not None and remaining_cap < HALF_HOUR:
                return total_minutes, total_amount.quantize(Decimal("0.01"))
            total_minutes += HALF_HOUR
            total_amount += Decimal(row["amount"])
            if remaining_cap is not None:
                remaining_cap -= HALF_HOUR
    return total_minutes, total_amount.quantize(Decimal("0.01"))


def allocate_overtime(profile, employee, period_start, calculation, created_by, policy, cap_minutes=None, rules=None):
    rules = rules or DEFAULT_RULES
    if policy == "base_only":
        return 0, ZERO, []
    breakdowns = period_breakdowns(profile, employee, period_start, rules)
    remaining_cap = None if policy == "all_hours" else max(0, int(cap_minutes or 0) // HALF_HOUR * HALF_HOUR)
    total_minutes = 0
    total_amount = ZERO
    settlements = []
    entries = CompanyTimeEntry.objects.select_for_update().filter(pk__in=breakdowns).prefetch_related("settlements").order_by("started_at", "pk")
    for entry in entries:
        rows = breakdowns.get(entry.pk, [])
        paid = paid_minutes(entry)
        available_rows = rows[paid // HALF_HOUR:]
        selected = []
        for row in available_rows:
            if remaining_cap is not None and remaining_cap < HALF_HOUR:
                break
            selected.append(row)
            total_minutes += HALF_HOUR
            total_amount += Decimal(row["amount"])
            if remaining_cap is not None:
                remaining_cap -= HALF_HOUR
        if selected:
            settlement = CompanyTimeEntrySettlement.objects.create(
                time_entry=entry,
                payroll_calculation=calculation,
                minutes=len(selected) * HALF_HOUR,
                amount=sum((Decimal(row["amount"]) for row in selected), ZERO).quantize(Decimal("0.01")),
                breakdown=selected,
                created_by=created_by,
            )
            settlements.append(settlement)
        if remaining_cap == 0:
            break
    total_amount = total_amount.quantize(Decimal("0.01"))
    calculation.overtime_minutes_paid = total_minutes
    calculation.overtime_amount = total_amount
    calculation.save(update_fields=["overtime_minutes_paid", "overtime_amount"])
    return total_minutes, total_amount, settlements
