from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce


ZERO = Decimal("0.00")
CENTS = Decimal("0.01")
RATE = Decimal("0.01")
HUNDRED = Decimal("100.00")
MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)


DEFAULT_TAX_ENTITIES = {
    "vat": "Autoridade Tributaria e Aduaneira",
    "withholding": "Autoridade Tributaria e Aduaneira",
    "irc": "Autoridade Tributaria e Aduaneira",
    "stamp_duty": "Autoridade Tributaria e Aduaneira",
    "social_security": "Seguranca Social",
    "employee": "Trabalhador",
    "supplier": "Fornecedor",
    "customer": "Cliente",
}

DEFAULT_DEADLINES = {
    "withholding_day_next_month": 20,
    "stamp_duty_day_next_month": 20,
    "social_security_day_next_month": 20,
    "vat_statement_day_second_month": 20,
    "vat_payment_day_second_month": 25,
    "invoice_communication_day_next_month": 5,
    "irc_payment_on_account_months": [7, 9, 12],
}

DEFAULT_STATE_SURCHARGE_BRACKETS = [
    {"from": "1500000.00", "to": "7500000.00", "rate": "3.00"},
    {"from": "7500000.00", "to": "35000000.00", "rate": "5.00"},
    {"from": "35000000.00", "to": None, "rate": "9.00"},
]

DEFAULT_AUTONOMOUS_RATES = {
    "undocumented_expenses": "50.00",
    "representation_expenses": "10.00",
    "private_vehicle_kilometres": "5.00",
    "daily_allowances_not_rebilled": "5.00",
    "vehicle_low_cost": "8.00",
    "vehicle_mid_cost": "25.00",
    "vehicle_high_cost": "32.00",
    "vehicle_plugin_hybrid_low_cost": "2.50",
    "vehicle_plugin_hybrid_mid_cost": "7.50",
    "vehicle_plugin_hybrid_high_cost": "15.00",
    "vehicle_gnv_low_cost": "2.50",
    "vehicle_gnv_mid_cost": "7.50",
    "vehicle_gnv_high_cost": "15.00",
    "vehicle_electric_above_limit": "10.00",
}

DEFAULT_STAMP_DUTY_RATES = {
    "commercial_lease_start_monthly_rent": "10.00",
}

DEFAULT_TRANSACTION_TAX_DEFAULTS = {
    "independent_service": {"withholding_rate": "23.00"},
    "rent": {"withholding_rate": "25.00"},
    "dividend_distribution": {"withholding_rate": "28.00"},
    "lease_start": {"stamp_duty_rate_key": "commercial_lease_start_monthly_rent"},
    "representation": {"autonomous_taxation_category": "representation_expenses"},
    "vehicle_expense": {"autonomous_taxation_category": "vehicle_low_cost"},
    "undocumented_expense": {"autonomous_taxation_category": "undocumented_expenses"},
}


def decimal_value(value, default=ZERO):
    if isinstance(value, Decimal):
        return value
    if value in (None, "", []):
        return default
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return default


def money_value(value):
    return decimal_value(value).quantize(CENTS, rounding=ROUND_HALF_UP)


def rate_value(value):
    return decimal_value(value).quantize(RATE, rounding=ROUND_HALF_UP)


def money_string(value):
    return f"{money_value(value):.2f}"


def rate_string(value):
    return f"{rate_value(value):.2f}"


def decimal_string(value, quantizer="0.01"):
    quant = Decimal(quantizer)
    return f"{decimal_value(value).quantize(quant, rounding=ROUND_HALF_UP):f}"


def percent_amount(base, percent):
    return money_value(decimal_value(base) * decimal_value(percent) / HUNDRED)


def settings_json(settings, field_name, default_value):
    value = getattr(settings, field_name, None) if settings else None
    if not value:
        return default_value.copy() if isinstance(default_value, dict) else list(default_value)
    return value


def fiscal_settings_snapshot(settings):
    entities = {**DEFAULT_TAX_ENTITIES, **settings_json(settings, "tax_payment_entities", {})}
    deadlines = {**DEFAULT_DEADLINES, **settings_json(settings, "tax_deadline_rules", {})}
    autonomous_rates = {**DEFAULT_AUTONOMOUS_RATES, **settings_json(settings, "autonomous_taxation_rates", {})}
    stamp_duty_rates = {**DEFAULT_STAMP_DUTY_RATES, **settings_json(settings, "stamp_duty_rates", {})}
    transaction_tax_defaults = {**DEFAULT_TRANSACTION_TAX_DEFAULTS, **settings_json(settings, "transaction_tax_defaults", {})}
    state_surcharge_brackets = settings_json(settings, "state_surcharge_brackets", DEFAULT_STATE_SURCHARGE_BRACKETS)

    return {
        "fiscalYear": getattr(settings, "fiscal_year", 2026) if settings else 2026,
        "vatRates": getattr(settings, "vat_rate_options", ["0.00", "6.00", "13.00", "23.00"]) if settings else ["0.00", "6.00", "13.00", "23.00"],
        "withholdingRates": getattr(settings, "withholding_rate_options", ["0.00", "11.50", "16.50", "23.00", "25.00", "28.00"]) if settings else ["0.00", "11.50", "16.50", "23.00", "25.00", "28.00"],
        "mileageRatePerKm": decimal_string(getattr(settings, "mileage_rate_per_km", Decimal("0.4000")) if settings else Decimal("0.4000"), "0.0001"),
        "mileageTaxExemptRatePerKm": decimal_string(getattr(settings, "mileage_tax_exempt_rate_per_km", Decimal("0.3600")) if settings else Decimal("0.3600"), "0.0001"),
        "employeeSocialSecurityRate": rate_string(getattr(settings, "employee_social_security_rate", Decimal("11.00")) if settings else Decimal("11.00")),
        "employerSocialSecurityRate": rate_string(getattr(settings, "employer_social_security_rate", Decimal("23.75")) if settings else Decimal("23.75")),
        "managerEmployeeSocialSecurityRate": rate_string(getattr(settings, "manager_employee_social_security_rate", Decimal("11.00")) if settings else Decimal("11.00")),
        "managerEmployerSocialSecurityRate": rate_string(getattr(settings, "manager_employer_social_security_rate", Decimal("23.75")) if settings else Decimal("23.75")),
        "defaultIrsWithholdingRate": rate_string(getattr(settings, "default_irs_withholding_rate", ZERO) if settings else ZERO),
        "otherPaymentWithholdingRate": rate_string(getattr(settings, "other_payment_withholding_rate", ZERO) if settings else ZERO),
        "ircStandardRate": rate_string(getattr(settings, "irc_standard_rate", Decimal("19.00")) if settings else Decimal("19.00")),
        "ircSmeReducedRate": rate_string(getattr(settings, "irc_sme_reduced_rate", Decimal("15.00")) if settings else Decimal("15.00")),
        "ircStartupReducedRate": rate_string(getattr(settings, "irc_startup_reduced_rate", Decimal("12.50")) if settings else Decimal("12.50")),
        "ircSmeThreshold": money_string(getattr(settings, "irc_sme_threshold", Decimal("50000.00")) if settings else Decimal("50000.00")),
        "municipalSurchargeRate": rate_string(getattr(settings, "municipal_surcharge_rate", ZERO) if settings else ZERO),
        "stateSurchargeBrackets": state_surcharge_brackets,
        "autonomousTaxationRates": autonomous_rates,
        "stampDutyRates": stamp_duty_rates,
        "transactionTaxDefaults": transaction_tax_defaults,
        "taxDeadlineRules": deadlines,
        "taxPaymentEntities": entities,
    }


def tax_component(key, label, base_amount, rate, amount, entity, responsible_party, notes="", direction="payable"):
    return {
        "key": key,
        "label": label,
        "baseAmount": money_string(base_amount),
        "rate": rate_string(rate),
        "amount": money_string(amount),
        "entity": entity,
        "responsibleParty": responsible_party,
        "notes": notes,
        "direction": direction,
    }


def calculate_transaction_breakdown(
    *,
    record_type,
    amount_without_vat,
    vat_rate=ZERO,
    withholding_rate=ZERO,
    withholding_amount=None,
    vat_treatment="standard",
    service_kind="other",
    settings=None,
):
    snapshot = fiscal_settings_snapshot(settings)
    entities = snapshot["taxPaymentEntities"]
    base = money_value(amount_without_vat)
    vat_percent = rate_value(vat_rate)
    withholding_percent = rate_value(withholding_rate)
    treatment = vat_treatment or "standard"
    record_type = record_type or "expense"
    service_defaults = snapshot["transactionTaxDefaults"].get(service_kind or "", {})
    if record_type == "expense" and withholding_percent <= ZERO and service_defaults.get("withholding_rate") not in (None, ""):
        withholding_percent = rate_value(service_defaults.get("withholding_rate"))
    components = []

    applies_vat = treatment not in {"exempt", "exempt_medical", "not_subject"} and vat_percent > ZERO
    reverse_charge = treatment == "reverse_charge"
    vat_amount = percent_amount(base, vat_percent) if applies_vat else ZERO
    cash_vat = ZERO if reverse_charge else vat_amount

    if applies_vat and record_type == "income":
        components.append(tax_component(
            "vat_output",
            "IVA liquidado",
            base,
            vat_percent,
            vat_amount,
            entities["vat"],
            "Empresa emitente",
            "Cobrado ao cliente e entregue a AT na declaracao periodica.",
            "payable",
        ))
    elif applies_vat and record_type == "expense" and reverse_charge:
        components.append(tax_component(
            "vat_reverse_charge_output",
            "IVA autoliquidado",
            base,
            vat_percent,
            vat_amount,
            entities["vat"],
            "Empresa adquirente",
            "A empresa liquida e, se tiver direito, deduz o mesmo IVA.",
            "payable",
        ))
        components.append(tax_component(
            "vat_reverse_charge_input",
            "IVA dedutivel por autoliquidacao",
            base,
            vat_percent,
            vat_amount,
            entities["vat"],
            "Empresa adquirente",
            "Credito fiscal condicionado ao direito a deducao.",
            "credit",
        ))
    elif applies_vat and record_type == "expense":
        components.append(tax_component(
            "vat_input",
            "IVA suportado dedutivel",
            base,
            vat_percent,
            vat_amount,
            entities["vat"],
            "Fornecedor liquida; empresa deduz se aplicavel",
            "O valor e pago ao fornecedor e recuperado via declaracao periodica quando dedutivel.",
            "credit",
        ))
    elif treatment in {"exempt", "exempt_medical", "not_subject"}:
        components.append(tax_component(
            "vat_not_due",
            "IVA nao liquidado",
            base,
            ZERO,
            ZERO,
            entities["vat"],
            "Nao aplicavel",
            "Registo marcado como isento ou nao sujeito.",
            "neutral",
        ))

    withholding_amount = (
        percent_amount(base, withholding_percent)
        if withholding_amount is None else money_value(withholding_amount)
    )
    if withholding_amount > ZERO:
        if record_type == "income":
            responsible_party = "Cliente pagador"
            notes = "O cliente retem e entrega a AT; a empresa recebe o valor liquido e usa a retencao como credito."
            direction = "credit"
        else:
            responsible_party = "Empresa pagadora"
            notes = "A empresa retem ao fornecedor/trabalhador e entrega a AT."
            direction = "payable"
        components.append(tax_component(
            "withholding",
            "Retencao na fonte",
            base,
            withholding_percent,
            withholding_amount,
            entities["withholding"],
            responsible_party,
            notes,
            direction,
        ))

    stamp_duty_key = service_defaults.get("stamp_duty_rate_key")
    if stamp_duty_key:
        stamp_duty_rate = decimal_value(snapshot["stampDutyRates"].get(stamp_duty_key, ZERO))
        stamp_duty_amount = percent_amount(base, stamp_duty_rate)
        if stamp_duty_amount > ZERO:
            components.append(tax_component(
                f"stamp_duty_{stamp_duty_key}",
                "Imposto do Selo",
                base,
                stamp_duty_rate,
                stamp_duty_amount,
                entities["stamp_duty"],
                "Entidade obrigada pela comunicacao/pagamento do contrato",
                "Valor estimado a partir da regra configurada para o inicio de arrendamento.",
                "payable",
            ))

    autonomous_category = service_defaults.get("autonomous_taxation_category")
    if autonomous_category:
        autonomous_rate = decimal_value(snapshot["autonomousTaxationRates"].get(autonomous_category, ZERO))
        autonomous_amount = percent_amount(base, autonomous_rate)
        if autonomous_amount > ZERO:
            components.append(tax_component(
                f"autonomous_taxation_{autonomous_category}",
                "Tributacao autonoma",
                base,
                autonomous_rate,
                autonomous_amount,
                entities["irc"],
                "Empresa",
                "Taxa aplicada pela regra configurada para esta natureza de encargo.",
                "payable",
            ))

    cash_total = money_value(base + cash_vat - withholding_amount)
    return {
        "kind": "transaction",
        "recordType": record_type,
        "serviceKind": service_kind or "",
        "vatTreatment": treatment,
        "amountWithoutVat": money_string(base),
        "vatRate": rate_string(vat_percent),
        "vatAmount": money_string(vat_amount),
        "withholdingRate": rate_string(withholding_percent),
        "withholdingAmount": money_string(withholding_amount),
        "cashAmount": money_string(cash_total),
        "components": components,
        "assumptions": snapshot,
    }


def calculate_payroll_breakdown(
    *,
    gross_amount,
    taxable_allowances=ZERO,
    non_taxable_allowances=ZERO,
    employee_social_security_rate=Decimal("11.00"),
    employer_social_security_rate=Decimal("23.75"),
    withholding_rate=ZERO,
    subject_to_social_security=True,
    settings=None,
):
    snapshot = fiscal_settings_snapshot(settings)
    entities = snapshot["taxPaymentEntities"]
    gross = money_value(gross_amount)
    taxable_extra = money_value(taxable_allowances)
    non_taxable_extra = money_value(non_taxable_allowances)
    taxable_base = money_value(gross + taxable_extra)
    employee_ss = percent_amount(taxable_base, employee_social_security_rate) if subject_to_social_security else ZERO
    employer_ss = percent_amount(taxable_base, employer_social_security_rate) if subject_to_social_security else ZERO
    withholding = percent_amount(taxable_base, withholding_rate)
    net_payment = money_value(gross + taxable_extra + non_taxable_extra - employee_ss - withholding)
    company_cost = money_value(gross + taxable_extra + non_taxable_extra + employer_ss)

    return {
        "kind": "payroll",
        "taxableBase": money_string(taxable_base),
        "employeeSocialSecurityAmount": money_string(employee_ss),
        "employerSocialSecurityAmount": money_string(employer_ss),
        "socialSecurityTotal": money_string(employee_ss + employer_ss),
        "withholdingAmount": money_string(withholding),
        "netPaymentAmount": money_string(net_payment),
        "totalCompanyCost": money_string(company_cost),
        "components": [
            tax_component(
                "employee_social_security",
                "TSU trabalhador",
                taxable_base,
                employee_social_security_rate,
                employee_ss,
                entities["social_security"],
                "Empresa retem ao trabalhador e entrega a Seguranca Social",
                "Quota do trabalhador descontada no recibo.",
                "payable",
            ),
            tax_component(
                "employer_social_security",
                "TSU entidade empregadora",
                taxable_base,
                employer_social_security_rate,
                employer_ss,
                entities["social_security"],
                "Empresa",
                "Contribuicao patronal suportada pela empresa.",
                "payable",
            ),
            tax_component(
                "payroll_withholding",
                "IRS retido",
                taxable_base,
                withholding_rate,
                withholding,
                entities["withholding"],
                "Empresa retem ao trabalhador e entrega a AT",
                "Taxa configuravel; as tabelas oficiais dependem da situacao familiar.",
                "payable",
            ),
        ],
        "assumptions": snapshot,
    }


def calculate_irc_breakdown(*, taxable_profit, settings=None, is_sme=False, is_startup=False):
    snapshot = fiscal_settings_snapshot(settings)
    entities = snapshot["taxPaymentEntities"]
    profit = money_value(taxable_profit)
    if profit <= ZERO:
        return {
            "kind": "irc",
            "taxableProfit": money_string(profit),
            "totalAmount": money_string(ZERO),
            "components": [],
            "assumptions": snapshot,
        }

    standard_rate = decimal_value(snapshot["ircStandardRate"])
    sme_rate = decimal_value(snapshot["ircSmeReducedRate"])
    startup_rate = decimal_value(snapshot["ircStartupReducedRate"])
    sme_threshold = decimal_value(snapshot["ircSmeThreshold"])
    municipal_rate = decimal_value(snapshot["municipalSurchargeRate"])

    reduced_base = min(profit, sme_threshold) if (is_sme or is_startup) else ZERO
    standard_base = profit - reduced_base
    components = []
    if reduced_base > ZERO:
        reduced_rate = startup_rate if is_startup else sme_rate
        reduced_label = "Startup elegível" if is_startup else "IRC PME / Small Mid Cap"
        components.append(tax_component(
            "irc_startup" if is_startup else "irc_sme",
            reduced_label,
            reduced_base,
            reduced_rate,
            percent_amount(reduced_base, reduced_rate),
            entities["irc"],
            "Empresa",
            "Taxa reduzida aplicada à matéria coletável dentro do limite configurado; confirmar elegibilidade legal.",
        ))
    if standard_base > ZERO:
        components.append(tax_component(
            "irc_standard",
            "IRC taxa geral",
            standard_base,
            standard_rate,
            percent_amount(standard_base, standard_rate),
            entities["irc"],
            "Empresa",
            "Aplicado ao excedente da materia coletavel.",
        ))
    if municipal_rate > ZERO:
        components.append(tax_component(
            "municipal_surcharge",
            "Derrama municipal",
            profit,
            municipal_rate,
            percent_amount(profit, municipal_rate),
            entities["irc"],
            "Empresa",
            "Taxa configuravel por municipio, ate ao limite legal aplicavel.",
        ))

    for index, bracket in enumerate(snapshot["stateSurchargeBrackets"] or []):
        start = decimal_value(bracket.get("from"))
        end = decimal_value(bracket.get("to")) if bracket.get("to") not in (None, "") else None
        rate = decimal_value(bracket.get("rate"))
        if profit <= start or rate <= ZERO:
            continue
        bracket_base = (min(profit, end) if end is not None else profit) - start
        if bracket_base <= ZERO:
            continue
        components.append(tax_component(
            f"state_surcharge_{index}",
            "Derrama estadual",
            bracket_base,
            rate,
            percent_amount(bracket_base, rate),
            entities["irc"],
            "Empresa",
            "Escalao configuravel sobre lucro tributavel.",
        ))

    total = sum((decimal_value(component["amount"]) for component in components), ZERO)
    return {
        "kind": "irc",
        "taxableProfit": money_string(profit),
        "totalAmount": money_string(total),
        "components": components,
        "assumptions": snapshot,
    }


def calculate_autonomous_tax_breakdown(*, base_amount, category, settings=None, explicit_rate=None):
    snapshot = fiscal_settings_snapshot(settings)
    entities = snapshot["taxPaymentEntities"]
    rates = snapshot["autonomousTaxationRates"]
    rate = decimal_value(explicit_rate if explicit_rate not in (None, "") else rates.get(category, ZERO))
    base = money_value(base_amount)
    amount = percent_amount(base, rate)
    return {
        "kind": "autonomous_taxation",
        "category": category,
        "baseAmount": money_string(base),
        "rate": rate_string(rate),
        "totalAmount": money_string(amount),
        "components": [
            tax_component(
                "autonomous_taxation",
                "Tributacao autonoma",
                base,
                rate,
                amount,
                entities["irc"],
                "Empresa",
                "Taxa configuravel consoante a natureza do encargo.",
            )
        ],
        "assumptions": snapshot,
    }


def coalesced_money_sum(queryset, field_name, **kwargs):
    return queryset.aggregate(
        total=Coalesce(Sum(field_name, **kwargs), Value(ZERO), output_field=MONEY_FIELD)
    )["total"] or ZERO


def coalesced_money_expression(field_name, **kwargs):
    return Coalesce(Sum(field_name, **kwargs), Value(ZERO), output_field=MONEY_FIELD)


def summarize_payable_components(records):
    totals = {}
    for record in records:
        breakdown = record.fiscal_breakdown or {}
        for component in breakdown.get("components", []):
            key = str(component.get("key") or "")
            direction = component.get("direction")
            if direction != "payable":
                continue
            if not (key.startswith("stamp_duty") or key.startswith("autonomous_taxation")):
                continue
            if key not in totals:
                totals[key] = {
                    "key": key,
                    "label": component.get("label") or key.replace("_", " ").title(),
                    "amount": ZERO,
                    "entity": component.get("entity") or "",
                    "responsibleParty": component.get("responsibleParty") or "",
                    "notes": component.get("notes") or "",
                }
            totals[key]["amount"] += decimal_value(component.get("amount"))
    return totals


def month_bounds(year, month):
    last_day = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def company_tax_period_summary(profile, settings=None, year=None, month=None):
    today = date.today()
    year = int(year or today.year)
    month = int(month or today.month)
    period_start, period_end = month_bounds(year, month)
    snapshot = fiscal_settings_snapshot(settings)
    entities = snapshot["taxPaymentEntities"]

    period_records = profile.financial_records.filter(issue_date__gte=period_start, issue_date__lte=period_end, settlement_parent__isnull=True)
    fiscal_component_totals = summarize_payable_components(period_records)
    annual_records = profile.financial_records.filter(issue_date__year=year, settlement_parent__isnull=True)

    period_totals = period_records.aggregate(
        vat_output=coalesced_money_expression("vat_amount", filter=Q(record_type="income")),
        vat_input=coalesced_money_expression("vat_amount", filter=Q(record_type__in=["expense", "payroll", "tax"])),
        withholding_payable=coalesced_money_expression(
            "withholding_amount",
            filter=Q(record_type__in=["expense", "payroll", "tax"]) & ~Q(calculation_source="qr_invoice"),
        ),
        withholding_credit=coalesced_money_expression("withholding_amount", filter=Q(record_type="income")),
    )
    vat_output = money_value(period_totals["vat_output"])
    vat_input = money_value(period_totals["vat_input"])
    vat_net = money_value(vat_output - vat_input)
    qr_withholding = profile.financial_records.filter(
        calculation_source="qr_invoice", record_type="expense", payment_status="paid",
    ).filter(
        Q(payment_date__range=[period_start, period_end])
        | Q(payment_date__isnull=True, issue_date__range=[period_start, period_end])
    ).aggregate(total=coalesced_money_expression("withholding_amount"))["total"]
    withholding_payable = money_value(period_totals["withholding_payable"] + qr_withholding)
    withholding_credit = money_value(period_totals["withholding_credit"])

    payroll_tax_records = profile.financial_records.filter(
        record_type="tax",
        calculation_source__in=["payroll_social_security", "payroll_withholding"],
    ).exclude(payment_status="cancelled").filter(
        Q(due_date__range=[period_start, period_end])
        | Q(due_date__isnull=True, issue_date__range=[period_start, period_end])
    )
    payroll_tax_totals = payroll_tax_records.aggregate(
        social_security=coalesced_money_expression(
            "total_amount",
            filter=Q(calculation_source="payroll_social_security"),
        ),
        withholding=coalesced_money_expression(
            "total_amount",
            filter=Q(calculation_source="payroll_withholding"),
        ),
    )
    payroll_social_security = money_value(payroll_tax_totals["social_security"])
    payroll_withholding = money_value(payroll_tax_totals["withholding"])

    mileage_rows = profile.mileage_expenses.filter(trip_date__gte=period_start, trip_date__lte=period_end)
    mileage_amount = money_value(coalesced_money_sum(mileage_rows, "total_amount"))
    autonomous_private_km = calculate_autonomous_tax_breakdown(
        base_amount=mileage_amount,
        category="private_vehicle_kilometres",
        settings=settings,
    )

    annual_totals = annual_records.aggregate(
        income=coalesced_money_expression("amount_without_vat", filter=Q(record_type="income")),
        costs=coalesced_money_expression("amount_without_vat", filter=Q(record_type__in=["expense", "payroll"])),
    )
    annual_income = money_value(annual_totals["income"])
    annual_costs = money_value(annual_totals["costs"])
    taxable_profit_estimate = money_value(annual_income - annual_costs)
    irc_estimate = calculate_irc_breakdown(taxable_profit=taxable_profit_estimate, settings=settings)

    obligations = [
        {
            "key": "vat",
            "label": "IVA do periodo",
            "amount": money_string(vat_net if vat_net > ZERO else ZERO),
            "creditAmount": money_string(abs(vat_net) if vat_net < ZERO else ZERO),
            "entity": entities["vat"],
            "responsibleParty": "Empresa sujeito passivo",
            "notes": "IVA liquidado menos IVA dedutivel registado no periodo.",
        },
        {
            "key": "withholding",
            "label": "Retencoes na fonte",
            "amount": money_string(withholding_payable + payroll_withholding),
            "creditAmount": money_string(withholding_credit),
            "entity": entities["withholding"],
            "responsibleParty": "Empresa quando paga rendimentos sujeitos a retencao",
            "notes": "Inclui retencoes em despesas e folha salarial registadas.",
        },
        {
            "key": "social_security",
            "label": "Seguranca Social",
            "amount": money_string(payroll_social_security),
            "creditAmount": money_string(ZERO),
            "entity": entities["social_security"],
            "responsibleParty": "Empresa empregadora",
            "notes": "Total dos movimentos de Seguranca Social com vencimento no periodo.",
        },
        {
            "key": "autonomous_taxation_private_vehicle_kilometres",
            "label": "Tributacao autonoma - quilometros",
            "amount": autonomous_private_km["totalAmount"],
            "creditAmount": money_string(ZERO),
            "entity": entities["irc"],
            "responsibleParty": "Empresa",
            "notes": "Estimativa sobre reembolsos de km nao faturados a clientes.",
        },
        {
            "key": "irc_estimate",
            "label": "IRC estimado anual",
            "amount": irc_estimate["totalAmount"],
            "creditAmount": money_string(ZERO),
            "entity": entities["irc"],
            "responsibleParty": "Empresa",
            "notes": "Estimativa simples com base nos registos anuais sem ajustamentos fiscais.",
        },
    ]

    for key, component in fiscal_component_totals.items():
        obligations.append({
            "key": key,
            "label": component["label"],
            "amount": money_string(component["amount"]),
            "creditAmount": money_string(ZERO),
            "entity": component["entity"],
            "responsibleParty": component["responsibleParty"],
            "notes": component["notes"],
        })

    return {
        "period": {
            "year": year,
            "month": month,
            "start": period_start.isoformat(),
            "end": period_end.isoformat(),
        },
        "summary": {
            "vatOutput": money_string(vat_output),
            "vatInput": money_string(vat_input),
            "vatNetPayable": money_string(vat_net if vat_net > ZERO else ZERO),
            "vatCredit": money_string(abs(vat_net) if vat_net < ZERO else ZERO),
            "withholdingPayable": money_string(withholding_payable + payroll_withholding),
            "withholdingCredit": money_string(withholding_credit),
            "socialSecurityPayable": money_string(payroll_social_security),
            "autonomousTaxationPrivateKm": autonomous_private_km["totalAmount"],
            "annualTaxableProfitEstimate": money_string(taxable_profit_estimate),
            "annualIrcEstimate": irc_estimate["totalAmount"],
        },
        "obligations": obligations,
        "ircEstimate": irc_estimate,
        "assumptions": snapshot,
    }
