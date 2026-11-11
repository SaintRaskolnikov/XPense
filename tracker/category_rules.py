def category_rule_defaults(rule):
    project_center = getattr(getattr(rule.default_project, "cost_center", None), "name", "") if rule.default_project_id else ""
    return {
        "description": str(rule.default_description or ""),
        "category": rule.default_category or rule.name,
        "counterparty": str(rule.default_counterparty_id or ""),
        "project": str(rule.default_project_id or ""),
        "cost_center": rule.default_cost_center or project_center,
        "service_kind": rule.default_service_kind,
        "amount_without_vat": str(rule.default_amount) if rule.default_amount is not None else "",
        "vat_rate": str(rule.default_vat_rate) if rule.default_vat_rate is not None else "",
        "withholding_rate": str(rule.default_withholding_rate) if rule.default_withholding_rate is not None else "",
        "payment_method": rule.default_payment_method,
    }
