from .models import COMPANY_SERVICE_KIND_CHOICES, COMPANY_VAT_TREATMENT_CHOICES


def rule_choice_label(field_name, value, label, translations):
    defaults = dict(COMPANY_SERVICE_KIND_CHOICES if field_name == "default_service_kind" else COMPANY_VAT_TREATMENT_CHOICES)
    if str(label) == defaults.get(str(value)):
        return translations.get(f"company_rule_choice_{value}", label)
    return label
