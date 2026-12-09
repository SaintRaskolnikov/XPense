import json
import re

from django import forms
from django.contrib.auth import get_user_model
from decimal import Decimal
from .company_qr import as_money, infer_vat_rate, infer_vat_treatment
from .category_rules import category_rule_defaults
from .fiscal_portugal import calculate_transaction_breakdown, fiscal_settings_snapshot
from .models import (
    CompanyBankAccount,
    CompanyBankStatementLine,
    CompanyCounterparty,
    CompanyCostCenter,
    CompanyDocument,
    CompanyDocumentTag,
    CompanyEmployee,
    CompanyExpenseCategoryRule,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyInfrastructure,
    CompanyMileageExpense,
    CompanyMembership,
    CompanyMembershipInvitation,
    CompanyPayrollCalculation,
    CompanyProfile,
    CompanyTaxObligation,
    CompanyVehicle,
    configured_company_service_kind_choices,
    Contribution,
    Goals,
    PersonalInvestment,
    Project,
    Subscription,
    Transaction,
)
from django import forms
from .models import Goals

ZERO = Decimal("0.00")

class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ['description', 'amount', 'category', 'team', 'transaction_type']

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        
        # Dynamically load the CATEGORY_CHOICES into the form
        self.fields['category'].choices = Transaction.load_choices('category.json', user.language)

class ContributionForm(forms.ModelForm):
    class Meta:
        model = Contribution
        fields = ['user', 'amount', 'paid']

    def __init__(self, *args, **kwargs):
        # Capture the transaction from the form instance, if provided
        self.transaction = kwargs.pop('transaction', None)
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        paid = cleaned_data.get('paid')

        if paid and self.transaction:
            # Check if another contribution for this transaction is already marked as paid
            existing_paid = Contribution.objects.filter(
                transaction=self.transaction,
                paid=True
            ).exclude(pk=self.instance.pk)  # Exclude the current instance to allow editing

            if existing_paid.exists():
                raise forms.ValidationError(
                    "Only one contribution can be marked as paid per transaction."
                )

        return cleaned_data


class SubscriptionForm(forms.ModelForm):
    class Meta:
        model = Subscription
        fields = ['name', 'description', 'category', 'amount', 'periodicity', 'start_date', 'is_active']

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        
        # Dynamically load the CATEGORY_CHOICES into the form
        self.fields['category'].choices = Subscription.load_choices('category.json', user.language)

class GoalForm(forms.ModelForm):
    class Meta:
        model = Goals
        fields = ['name', 'category', 'description', 'target_amount', 'current_amount', 'target_date', 'is_completed']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-primary-500 focus:ring-primary-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:focus:border-primary-500 dark:focus:ring-primary-500',
                'placeholder': 'Enter goal name',
            }),
            'description': forms.Textarea(attrs={
                'class': 'block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-primary-500 focus:ring-primary-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:focus:border-primary-500 dark:focus:ring-primary-500',
                'rows': 3,
                'placeholder': 'Enter goal description',
            }),
            'target_amount': forms.NumberInput(attrs={
                'class': 'block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-primary-500 focus:ring-primary-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:focus:border-primary-500 dark:focus:ring-primary-500',
                'step': '0.01',
                'placeholder': 'Enter target amount',
            }),
            'current_amount': forms.NumberInput(attrs={
                'class': 'block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-primary-500 focus:ring-primary-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:focus:border-primary-500 dark:focus:ring-primary-500',
                'step': '0.01',
                'placeholder': 'Enter current amount',
            }),
            'target_date': forms.DateInput(attrs={
                'class': 'block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-primary-500 focus:ring-primary-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:focus:border-primary-500 dark:focus:ring-primary-500',
                'type': 'date',
            }),
            'is_completed': forms.CheckboxInput(attrs={
                'class': 'w-4 h-4 rounded border-gray-300 bg-gray-50 text-primary-600 focus:ring-primary-500 dark:border-gray-600 dark:bg-gray-700 dark:focus:ring-primary-600 dark:ring-offset-gray-800',
            }),
        }
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        
        # Dynamically load the CATEGORY_CHOICES into the form
        self.fields['category'].choices = Goals.load_choices('category.json', user.language)

    def clean_target_amount(self):
        target_amount = self.cleaned_data.get('target_amount')
        if target_amount <= 0:
            raise forms.ValidationError("Target amount must be greater than zero.")
        return target_amount

    def clean_current_amount(self):
        current_amount = self.cleaned_data.get('current_amount')
        if current_amount < 0:
            raise forms.ValidationError("Current amount cannot be negative.")
        return current_amount


class InvestmentRateScheduleField(forms.Field):
    """Validates editable future or historic annual-rate changes stored as JSON."""

    widget = forms.HiddenInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if isinstance(value, (list, tuple)):
            return json.dumps(value)
        return value

    def to_python(self, value):
        if value in (None, ""):
            return []
        if isinstance(value, list):
            raw_rows = value
        else:
            try:
                raw_rows = json.loads(str(value))
            except (TypeError, ValueError, json.JSONDecodeError):
                raise forms.ValidationError("Use valid rate changes.")
        if not isinstance(raw_rows, list):
            raise forms.ValidationError("Rate changes must be a list.")

        normalized = []
        seen_dates = set()
        for row in raw_rows:
            if not isinstance(row, dict):
                raise forms.ValidationError("Each rate change needs a date and annual rate.")
            raw_date = row.get("effectiveDate", row.get("effective_date"))
            raw_rate = row.get("annualRate", row.get("annual_rate"))
            try:
                effective_date = forms.DateField().clean(raw_date)
                annual_rate = Decimal(str(raw_rate).replace(",", "."))
            except (forms.ValidationError, ArithmeticError, ValueError):
                raise forms.ValidationError("Each rate change needs a valid date and annual rate.")
            if effective_date in seen_dates:
                raise forms.ValidationError("Only one rate change is allowed for each date.")
            if annual_rate < Decimal("-100") or annual_rate > Decimal("1000"):
                raise forms.ValidationError("Annual rates must be between -100% and 1000%.")
            seen_dates.add(effective_date)
            normalized.append({
                "effectiveDate": effective_date.isoformat(),
                "annualRate": f"{annual_rate.quantize(Decimal('0.0001')):f}",
            })
        return sorted(normalized, key=lambda row: row["effectiveDate"])


class PersonalInvestmentForm(forms.ModelForm):
    rate_schedule = InvestmentRateScheduleField()

    class Meta:
        model = PersonalInvestment
        fields = [
            "name",
            "investment_type",
            "entity",
            "account_reference",
            "initial_amount",
            "current_value",
            "start_date",
            "end_date",
            "annual_interest_rate",
            "rate_mode",
            "rate_schedule",
            "rate_variation_note",
            "interest_compounds",
            "compounding_frequency",
            "annual_fee_rate",
            "estimated_tax_rate",
            "status",
            "notes",
        ]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "annual_interest_rate": forms.NumberInput(attrs={"step": "0.0001"}),
            "annual_fee_rate": forms.NumberInput(attrs={"step": "0.0001", "min": "0"}),
            "estimated_tax_rate": forms.NumberInput(attrs={"step": "0.0001", "min": "0"}),
            "initial_amount": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "current_value": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.HiddenInput):
                continue
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "xp-check-input")
            elif isinstance(widget, forms.Textarea):
                widget.attrs.setdefault("class", "xp-textarea")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "xp-select")
            else:
                widget.attrs.setdefault("class", "xp-input")

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        rate_mode = cleaned_data.get("rate_mode")
        schedule = cleaned_data.get("rate_schedule") or []
        compounds = cleaned_data.get("interest_compounds")

        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "End date cannot be before the start date.")
        for row in schedule:
            effective_date = forms.DateField().clean(row["effectiveDate"])
            if start_date and effective_date < start_date:
                self.add_error("rate_schedule", "A rate change cannot be before the investment start date.")
            if end_date and effective_date > end_date:
                self.add_error("rate_schedule", "A rate change cannot be after the investment end date.")
        if rate_mode == "fixed" and schedule:
            self.add_error("rate_schedule", "A fixed-rate investment cannot have scheduled rate changes.")
        if not compounds:
            cleaned_data["compounding_frequency"] = "none"
        return cleaned_data


class CompanyBaseForm(forms.ModelForm):
    def apply_design_classes(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "xp-check-input")
            elif isinstance(widget, forms.Textarea):
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} xp-textarea xp-field--wide".strip()
            elif isinstance(widget, forms.Select):
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} xp-select".strip()
            else:
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} xp-input".strip()


def normalize_rate_option(value):
    try:
        return Decimal(str(value).replace(",", ".")).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def format_rate_option(value):
    return f"{normalize_rate_option(value):.2f}"


def decimal_rate_choices(values, fallback):
    normalized = []
    for value in values or fallback:
        rate = format_rate_option(value)
        if rate not in normalized:
            normalized.append(rate)
    if "0.00" not in normalized:
        normalized.insert(0, "0.00")
    return [(value, f"{normalize_rate_option(value):g}%") for value in normalized]


class DecimalListField(forms.Field):
    widget = forms.TextInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("help_text", "")
        super().__init__(*args, **kwargs)
        self.widget.attrs.setdefault("inputmode", "decimal")
        self.widget.attrs.setdefault("autocomplete", "off")

    def prepare_value(self, value):
        if isinstance(value, (list, tuple)):
            return ", ".join(format_rate_option(item) for item in value)
        return value

    def to_python(self, value):
        if value in (None, ""):
            return []
        if isinstance(value, (list, tuple)):
            raw_values = value
        else:
            raw_values = str(value).replace(";", ",").split(",")

        options = []
        for raw_value in raw_values:
            raw_value = str(raw_value).strip()
            if not raw_value:
                continue
            option = normalize_rate_option(raw_value)
            if option < Decimal("0.00") or option > Decimal("100.00"):
                raise forms.ValidationError("Percentages must be between 0 and 100.")
            formatted = f"{option:.2f}"
            if formatted not in options:
                options.append(formatted)
        return options


class ServiceKindOptionsField(forms.Field):
    """Editable JSON list of service codes and labels used by company records."""

    widget = forms.Textarea

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", True)
        kwargs.setdefault("help_text", "")
        super().__init__(*args, **kwargs)
        self.widget.attrs.setdefault("spellcheck", "false")

    def prepare_value(self, value):
        if isinstance(value, (list, tuple, dict)):
            return json.dumps(value, indent=2, ensure_ascii=False)
        return value

    def to_python(self, value):
        if isinstance(value, (list, tuple, dict)):
            parsed = value
        else:
            try:
                parsed = json.loads(str(value or ""))
            except (TypeError, ValueError, json.JSONDecodeError):
                raise forms.ValidationError(
                    "Use a JSON list with objects containing code and label."
                )

        if isinstance(parsed, dict):
            parsed = [{"code": code, "label": label} for code, label in parsed.items()]
        if not isinstance(parsed, list) or not parsed:
            raise forms.ValidationError("Add at least one service type.")

        normalized = []
        seen_codes = set()
        for option in parsed:
            if not isinstance(option, dict):
                raise forms.ValidationError("Each service type must have a code and label.")
            code = str(option.get("code") or "").strip().lower()
            label = str(option.get("label") or "").strip()
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", code):
                raise forms.ValidationError(
                    "Service codes must start with a letter and contain only lowercase letters, numbers, or underscores."
                )
            if not label or len(label) > 80:
                raise forms.ValidationError("Service labels must contain between 1 and 80 characters.")
            if code in seen_codes:
                raise forms.ValidationError("Service codes must be unique.")
            normalized.append({"code": code, "label": label})
            seen_codes.add(code)
        return normalized


def apply_rate_list_input_attrs(fields):
    rate_placeholders = {
        "vat_rate_options": "0.00, 6.00, 13.00, 23.00",
        "withholding_rate_options": "0.00, 11.50, 16.50, 25.00",
    }
    for name, placeholder in rate_placeholders.items():
        field = fields[name]
        field.widget.attrs.setdefault("placeholder", placeholder)
        existing = field.widget.attrs.get("class", "")
        field.widget.attrs["class"] = f"{existing} xp-rate-list-input".strip()


class CompanyProfileForm(CompanyBaseForm):
    class Meta:
        model = CompanyProfile
        fields = [
            "display_name",
            "nipc",
            "headquarters",
            "legal_form",
            "incorporation_date",
            "cae",
            "irc_regime",
            "vat_periodicity",
            "vat_exempt",
            "vat_exemption_reason",
            "accountant_name",
            "accountant_contact",
            "accountant_nif",
            "monthly_document_status",
            "partners_management",
            "certificates",
        ]
        widgets = {
            "incorporation_date": forms.DateInput(attrs={"type": "date"}),
            "headquarters": forms.Textarea(attrs={"rows": 3}),
            "vat_exemption_reason": forms.Textarea(attrs={"rows": 3}),
            "partners_management": forms.Textarea(attrs={"rows": 4}),
            "certificates": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyBankAccountForm(CompanyBaseForm):
    class Meta:
        model = CompanyBankAccount
        fields = [
            "label",
            "bank_name",
            "iban",
            "opening_balance",
            "current_balance",
            "is_default",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyCounterpartyForm(CompanyBaseForm):
    class Meta:
        model = CompanyCounterparty
        fields = ["kind", "name", "nif", "address", "contact", "email", "notes"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyDocumentForm(CompanyBaseForm):
    tags = forms.ModelMultipleChoiceField(queryset=CompanyDocumentTag.objects.none(), required=False)

    class Meta:
        model = CompanyDocument
        fields = [
            "title",
            "file",
            "source_url",
            "document_type",
            "category",
            "counterparty",
            "project",
            "issue_date",
            "period_month",
            "invoice_number",
            "extracted_supplier_nif",
            "extracted_total",
            "extracted_base_amount",
            "extracted_vat_amount",
            "extracted_withholding_amount",
            "workspace",
            "tags",
            "status",
            "accounting_status",
            "notes",
        ]
        widgets = {
            "issue_date": forms.DateInput(attrs={"type": "date"}),
            "period_month": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        self.profile = profile
        super().__init__(*args, **kwargs)
        self.fields["counterparty"].queryset = CompanyCounterparty.objects.filter(profile=profile)
        self.fields["project"].queryset = Project.objects.filter(company_profile=profile)
        self.fields["tags"].queryset = CompanyDocumentTag.objects.filter(profile=profile)
        self.fields["workspace"].required = False
        self.apply_design_classes()

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("file") and not cleaned_data.get("source_url"):
            message = "Anexe um ficheiro ou indique um link do documento."
            self.add_error("file", message)
            self.add_error("source_url", message)
        return cleaned_data

    def clean_workspace(self):
        return self.cleaned_data.get("workspace") or "inbox"


class CategoryRuleSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if hasattr(value, "instance"):
            option["attrs"]["data-defaults"] = json.dumps(category_rule_defaults(value.instance))
        return option


class CompanyFinancialRecordForm(CompanyBaseForm):
    vat_rate = forms.ChoiceField(required=False)
    withholding_rate = forms.ChoiceField(required=False)
    document_upload = forms.FileField(required=False)

    class Meta:
        model = CompanyFinancialRecord
        fields = [
            "record_type",
            "description",
            "counterparty",
            "counterparty_tax_id",
            "project",
            "issue_date",
            "due_date",
            "payment_date",
            "amount_without_vat",
            "vat_rate",
            "vat_amount",
            "withholding_rate",
            "withholding_amount",
            "total_amount",
            "category_rule",
            "category",
            "cost_center",
            "service_kind",
            "invoice_number",
            "series",
            "payment_method",
            "bank_account",
            "payer_employee",
            "document",
            "payment_status",
            "accounting_status",
            "is_scheduled",
            "scheduled_for",
            "recurrence",
            "recurrence_until",
            "notes",
        ]
        widgets = {
            "issue_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "payment_date": forms.DateInput(attrs={"type": "date"}),
            "scheduled_for": forms.DateInput(attrs={"type": "date"}),
            "recurrence_until": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        self.profile = profile
        super().__init__(*args, **kwargs)
        self.fields["counterparty"].queryset = CompanyCounterparty.objects.filter(profile=profile)
        self.fields["project"].queryset = Project.objects.filter(company_profile=profile)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(profile=profile)
        self.fields["payer_employee"].queryset = CompanyEmployee.objects.filter(profile=profile)
        self.fields["payer_employee"].label = "Paid personally by"
        self.fields["payer_employee"].help_text = "Choose an employee only when they paid from their own pocket. Leave the company account empty."
        self.fields["document"].queryset = CompanyDocument.objects.filter(profile=profile)
        self.fields["category_rule"].queryset = CompanyExpenseCategoryRule.objects.filter(profile=profile, is_active=True)
        self.fields["category_rule"].widget = CategoryRuleSelect(choices=self.fields["category_rule"].choices)
        self.fields["category_rule"].required = False
        self.fields["category"].required = False
        self.fields["description"].required = False
        self.fields["service_kind"].required = False
        self.fields["cost_center"] = forms.ChoiceField(
            required=False, choices=[("", "---------")] + [
                (center.name, center.name) for center in profile.cost_centers.all()
            ],
        )
        self.fields["amount_without_vat"].required = False
        self.fields["recurrence"].required = False
        fiscal_settings = CompanyFiscalSettings.objects.filter(profile=profile).first()
        vat_options = getattr(fiscal_settings, "vat_rate_options", None)
        withholding_options = getattr(fiscal_settings, "withholding_rate_options", None)
        self.fields["vat_rate"].choices = decimal_rate_choices(vat_options, ["0.00", "6.00", "13.00", "23.00"])
        self.fields["withholding_rate"].choices = decimal_rate_choices(withholding_options, ["0.00"])
        for field_name, rule_name in (("vat_rate", "default_vat_rate"), ("withholding_rate", "default_withholding_rate")):
            choices = list(self.fields[field_name].choices)
            for value in self.fields["category_rule"].queryset.exclude(**{f"{rule_name}__isnull": True}).values_list(rule_name, flat=True):
                formatted = format_rate_option(value)
                if formatted not in dict(choices):
                    choices.append((formatted, f"{value:g}%"))
            self.fields[field_name].choices = choices
        service_kind_choices = configured_company_service_kind_choices(
            getattr(fiscal_settings, "service_kind_options", None),
        )
        if self.instance and self.instance.service_kind and self.instance.service_kind not in dict(service_kind_choices):
            service_kind_choices.append((self.instance.service_kind, self.instance.service_kind))
        self.fields["service_kind"].choices = service_kind_choices
        for field_name in ("vat_amount", "withholding_amount", "total_amount"):
            self.fields[field_name].required = False
            self.fields[field_name].widget.attrs["readonly"] = "readonly"
            self.fields[field_name].widget.attrs["data-calculated-amount"] = "true"
        if not self.instance.pk:
            self.initial["payment_status"] = "paid"
            self.fields["payment_status"].initial = "paid"
            default_vat_rate = "0.00" if profile.vat_exempt else "23.00"
            if default_vat_rate not in dict(self.fields["vat_rate"].choices):
                default_vat_rate = self.fields["vat_rate"].choices[0][0]
            self.initial["vat_rate"] = default_vat_rate
            self.initial["withholding_rate"] = "0.00"
        else:
            current_vat_rate = format_rate_option(infer_vat_rate(
                self.instance.amount_without_vat,
                self.instance.vat_amount,
            ))
            current_withholding_rate = format_rate_option(infer_vat_rate(
                self.instance.amount_without_vat,
                self.instance.withholding_amount,
            ))
            if current_vat_rate not in dict(self.fields["vat_rate"].choices):
                self.fields["vat_rate"].choices = [*self.fields["vat_rate"].choices, (current_vat_rate, f"{Decimal(current_vat_rate):g}%")]
            if current_withholding_rate not in dict(self.fields["withholding_rate"].choices):
                self.fields["withholding_rate"].choices = [
                    *self.fields["withholding_rate"].choices,
                    (current_withholding_rate, f"{Decimal(current_withholding_rate):g}%"),
                ]
            self.initial.setdefault("vat_rate", current_vat_rate)
            self.initial.setdefault("withholding_rate", current_withholding_rate)
        if self.data.get("invoice_qr_imported") == "1":
            for field_name in ("vat_rate", "withholding_rate"):
                raw_rate = str(self.data.get(field_name, "")).strip()
                try:
                    imported_rate = Decimal(raw_rate)
                except Exception:
                    continue
                if imported_rate.is_finite() and Decimal("0") <= imported_rate <= Decimal("100"):
                    formatted_rate = format_rate_option(imported_rate)
                    if formatted_rate not in dict(self.fields[field_name].choices):
                        self.fields[field_name].choices = [
                            *self.fields[field_name].choices,
                            (formatted_rate, f"{imported_rate:g}%"),
                        ]
        self.apply_design_classes()

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("document") and cleaned_data.get("document_upload"):
            self.add_error("document_upload", "Choose an existing document or upload a new one, not both.")
        project = cleaned_data.get("project")
        if project and project.company_profile_id != self.profile.id:
            self.add_error("project", "The project is not part of this company.")
        record_type = cleaned_data.get("record_type") or getattr(self.instance, "record_type", "expense")
        amount_without_vat = cleaned_data.get("amount_without_vat") or Decimal("0.00")
        vat_rate = normalize_rate_option(cleaned_data.get("vat_rate") or self.initial.get("vat_rate") or "0.00")
        withholding_rate = normalize_rate_option(
            cleaned_data.get("withholding_rate") or self.initial.get("withholding_rate") or "0.00"
        )
        service_kind = cleaned_data.get("service_kind")
        if service_kind == "medical_act" and record_type in {"income", "expense"}:
            vat_rate = Decimal("0.00")
        vat_amount = as_money(amount_without_vat * vat_rate / Decimal("100.00"))
        withholding_amount = as_money(amount_without_vat * withholding_rate / Decimal("100.00"))
        cleaned_data["vat_amount"] = vat_amount
        cleaned_data["withholding_amount"] = withholding_amount
        cleaned_data["total_amount"] = as_money(amount_without_vat + vat_amount - withholding_amount)
        recurrence = cleaned_data.get("recurrence") or "none"
        cleaned_data["recurrence"] = recurrence
        rule = cleaned_data.get("category_rule")
        if record_type != "expense":
            # Category rules are expense shortcuts and must not leak into
            # receipts, payroll, taxes, or account transfers.
            cleaned_data["category_rule"] = None
            rule = None
        if rule:
            if not cleaned_data.get("description"):
                cleaned_data["description"] = str(rule.default_description or "")
            if not cleaned_data.get("counterparty") and not cleaned_data.get("counterparty_tax_id") and rule.default_counterparty_id:
                cleaned_data["counterparty"] = rule.default_counterparty
            if not cleaned_data.get("category"):
                cleaned_data["category"] = rule.default_category or rule.name
            if not cleaned_data.get("payment_method") and rule.default_payment_method:
                cleaned_data["payment_method"] = rule.default_payment_method
            if not cleaned_data.get("vat_rate") and rule.default_vat_rate is not None:
                vat_rate = rule.default_vat_rate
                cleaned_data["vat_rate"] = str(vat_rate)
            if not cleaned_data.get("withholding_rate") and rule.default_withholding_rate is not None:
                withholding_rate = rule.default_withholding_rate
                cleaned_data["withholding_rate"] = str(withholding_rate)
            if not project and rule.default_project_id:
                project = rule.default_project
                cleaned_data["project"] = project
            if not cleaned_data.get("cost_center") and rule.default_cost_center:
                cleaned_data["cost_center"] = rule.default_cost_center
            if not cleaned_data.get("service_kind"):
                cleaned_data["service_kind"] = rule.default_service_kind
            if cleaned_data.get("amount_without_vat") is None and rule.default_amount is not None:
                amount_without_vat = rule.default_amount
                cleaned_data["amount_without_vat"] = rule.default_amount
                vat_amount = as_money(amount_without_vat * vat_rate / Decimal("100.00"))
                withholding_amount = as_money(amount_without_vat * withholding_rate / Decimal("100.00"))
                cleaned_data["vat_amount"] = vat_amount
                cleaned_data["withholding_amount"] = withholding_amount
                cleaned_data["total_amount"] = as_money(amount_without_vat + vat_amount - withholding_amount)
        if project and not cleaned_data.get("cost_center"):
            center = CompanyCostCenter.objects.filter(project=project, profile=self.profile).first()
            if center:
                cleaned_data["cost_center"] = center.name
        fiscal_settings = CompanyFiscalSettings.objects.filter(profile=self.profile).first()
        service_kind = cleaned_data.get("service_kind")
        if service_kind == "medical_act" and record_type in {"income", "expense"}:
            vat_rate = Decimal("0.00")
        transaction_defaults = fiscal_settings_snapshot(fiscal_settings)["transactionTaxDefaults"]
        service_defaults = transaction_defaults.get(service_kind or "", {})
        # Configured withholding defaults describe taxes the company withholds
        # when paying suppliers/providers. They must not be applied to a
        # company's own customer receipt, where withholding is only recorded
        # when the customer actually withholds it.
        if record_type == "expense" and withholding_rate == Decimal("0.00") and not (rule and rule.default_withholding_rate is not None) and service_defaults.get("withholding_rate") not in (None, ""):
            withholding_rate = normalize_rate_option(service_defaults.get("withholding_rate"))
            cleaned_data["withholding_rate"] = withholding_rate
        if not cleaned_data.get("service_kind"):
            cleaned_data["service_kind"] = "other"

        if record_type in {"payroll", "tax", "transfer"}:
            # These are not VAT transactions. Payroll may retain IRS from the
            # worker, but it never has VAT; taxes and transfers have neither
            # VAT nor a second withholding calculation here.
            vat_rate = Decimal("0.00")
            cleaned_data["vat_rate"] = "0.00"
            cleaned_data["vat_amount"] = ZERO
        if record_type in {"tax", "transfer"}:
            withholding_rate = Decimal("0.00")
            cleaned_data["withholding_rate"] = "0.00"
            cleaned_data["withholding_amount"] = ZERO
        if record_type == "payroll" and not cleaned_data.get("category"):
            cleaned_data["category"] = "Remunerações"
        elif record_type == "tax" and not cleaned_data.get("category"):
            cleaned_data["category"] = "Impostos e contribuições"
        elif record_type == "transfer" and not cleaned_data.get("category"):
            cleaned_data["category"] = "Transferência entre contas"

        vat_amount = as_money(amount_without_vat * vat_rate / Decimal("100.00"))
        withholding_amount = as_money(amount_without_vat * withholding_rate / Decimal("100.00"))
        cleaned_data["vat_amount"] = vat_amount
        cleaned_data["withholding_amount"] = withholding_amount
        cleaned_data["total_amount"] = as_money(amount_without_vat + vat_amount - withholding_amount)
        if not cleaned_data.get("category"):
            self.add_error("category", "Category is required unless a rule supplies it.")
        if not cleaned_data.get("description"):
            self.add_error("description", "Enter a description or select a rule with a default description.")
        if recurrence != "none":
            cleaned_data["is_scheduled"] = True
        if cleaned_data.get("is_scheduled") and not cleaned_data.get("scheduled_for"):
            cleaned_data["scheduled_for"] = cleaned_data.get("due_date") or cleaned_data.get("issue_date")
        employee = cleaned_data.get("payer_employee")
        if employee:
            if record_type != "expense":
                self.add_error("payer_employee", "Only expenses can be paid personally by an employee.")
            if cleaned_data.get("bank_account"):
                self.add_error("bank_account", "An employee-paid expense cannot also use a company account.")
            if cleaned_data.get("is_scheduled") or recurrence != "none":
                self.add_error("payer_employee", "Employee-paid expenses cannot be scheduled or recurring.")
            if cleaned_data.get("payment_status") != "paid":
                self.add_error("payment_status", "Mark the supplier payment as paid when an employee paid personally.")
        if self.instance.pk:
            original = CompanyFinancialRecord.objects.get(pk=self.instance.pk)
            if original.merged_into_id:
                raise forms.ValidationError("Um movimento unificado é mantido para auditoria e não pode ser editado.")
            if original.settlement_parent_id:
                raise forms.ValidationError("As parcelas não podem ser editadas separadamente do movimento original.")
            if original.settlement_history:
                locked = ("record_type", "payer_employee", "bank_account", "payment_status", "total_amount")
                if any(
                    getattr(cleaned_data.get(name), "pk", cleaned_data.get(name))
                    != getattr(original, f"{name}_id" if name in {"payer_employee", "bank_account"} else name)
                    for name in locked if name in cleaned_data
                ):
                    raise forms.ValidationError("O montante, conta, pagador e estado não podem ser alterados após registar pagamentos parciais.")
            if original.calculation_source == "qr_withholding":
                raise forms.ValidationError("Pay this withholding from scheduled movements; edit its source movement to change the amount.")
            if (
                original.calculation_source == "qr_invoice"
                and record_type == original.record_type
                and amount_without_vat == original.amount_without_vat
                and vat_rate == infer_vat_rate(original.amount_without_vat, original.vat_amount)
                and withholding_rate == infer_vat_rate(original.amount_without_vat, original.withholding_amount)
            ):
                cleaned_data["vat_amount"] = original.vat_amount
                cleaned_data["withholding_amount"] = original.withholding_amount
                cleaned_data["total_amount"] = original.total_amount
            if original.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction"}:
                raise forms.ValidationError("Reimbursement payments cannot be edited.")
            if original.calculation_source == "service_receipt" or original.service_receipts.filter(voided_at__isnull=True).exists() or original.service_invoices.exists():
                locked = ("record_type", "counterparty", "bank_account", "issue_date", "payment_date", "total_amount", "is_scheduled", "recurrence")
                if original.service_invoices.exists():
                    locked += ("document",)
                if original.calculation_source != "service_receipt" or original.service_invoices.exists():
                    locked += ("payment_status",)
                if any(
                    getattr(cleaned_data.get(name), "pk", cleaned_data.get(name))
                    != getattr(original, f"{name}_id" if name in {"counterparty", "bank_account", "document"} else name)
                    for name in locked if name in cleaned_data
                ):
                    raise forms.ValidationError("The entity, account, date and total of a service receipt cannot be changed.")
                if (
                    original.calculation_source == "service_receipt"
                    and cleaned_data.get("payment_status") != original.payment_status
                    and original.bank_reconciled_at
                ):
                    raise forms.ValidationError("The status of a bank-reconciled service receipt cannot be changed.")
            if original.service_invoices.exists() and any(
                cleaned_data.get(name) != getattr(original, name)
                for name in ("amount_without_vat", "vat_amount", "withholding_amount", "issue_date", "service_kind") if name in cleaned_data
            ):
                raise forms.ValidationError("The amounts of a reconciled invoice cannot be changed.")
            if original.reimbursements.exists():
                locked = ("record_type", "payer_employee", "bank_account", "payment_status", "amount_without_vat", "vat_amount", "withholding_amount", "total_amount")
                if any(
                    (getattr(cleaned_data.get(name), "pk", cleaned_data.get(name)) != getattr(original, f"{name}_id" if name in {"payer_employee", "bank_account"} else name))
                    for name in locked if name in cleaned_data
                ):
                    raise forms.ValidationError("The payer, payment status and amounts cannot be changed after a reimbursement.")
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.vat_amount = self.cleaned_data["vat_amount"]
        instance.withholding_amount = self.cleaned_data["withholding_amount"]
        instance.total_amount = self.cleaned_data["total_amount"]
        instance.is_medical_act = instance.service_kind == "medical_act"
        if instance.record_type in {"payroll", "tax", "transfer"}:
            instance.is_medical_act = False
            instance.vat_treatment = "not_subject"
        else:
            instance.vat_treatment = infer_vat_treatment(
                normalize_rate_option(self.cleaned_data.get("vat_rate") or "0.00"),
                instance.service_kind,
            )
        if instance.category_rule_id:
            instance.vat_treatment = instance.category_rule.default_vat_treatment
        fiscal_settings = CompanyFiscalSettings.objects.filter(profile=self.profile).first()
        instance.fiscal_breakdown = calculate_transaction_breakdown(
            record_type=instance.record_type,
            amount_without_vat=instance.amount_without_vat,
            vat_rate=normalize_rate_option(self.cleaned_data.get("vat_rate") or "0.00"),
            withholding_rate=normalize_rate_option(self.cleaned_data.get("withholding_rate") or "0.00"),
            withholding_amount=instance.withholding_amount if instance.calculation_source == "qr_invoice" else None,
            vat_treatment=instance.vat_treatment,
            service_kind=instance.service_kind,
            settings=fiscal_settings,
        )
        if not instance.is_scheduled:
            instance.scheduled_for = None
            instance.recurrence = "none"
            instance.recurrence_until = None
        elif not instance.pk and instance.payment_status == "paid":
            instance.payment_status = "unpaid"
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class CompanyExpenseCategoryRuleForm(CompanyBaseForm):
    class Meta:
        model = CompanyExpenseCategoryRule
        fields = [
            "name",
            "reference_code",
            "default_description",
            "default_category",
            "default_counterparty",
            "default_service_kind",
            "default_project",
            "default_cost_center",
            "default_vat_treatment",
            "default_vat_rate",
            "default_withholding_rate",
            "default_payment_method",
            "requires_document",
            "default_amount",
            "is_active",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile", None)
        super().__init__(*args, **kwargs)
        if profile is not None:
            self.fields["default_project"].queryset = Project.objects.filter(company_profile=profile)
            self.fields["default_counterparty"].queryset = CompanyCounterparty.objects.filter(profile=profile)
            self.fields["default_cost_center"] = forms.ChoiceField(
                required=False, choices=[("", "---------")] + [
                    (center.name, center.name) for center in profile.cost_centers.all()
                ],
            )
            fiscal_settings = CompanyFiscalSettings.objects.filter(profile=profile).first()
            self.fields["default_service_kind"].choices = configured_company_service_kind_choices(
                getattr(fiscal_settings, "service_kind_options", None),
            )
            for name, options, fallback in (
                ("default_vat_rate", getattr(fiscal_settings, "vat_rate_options", None), ["0.00", "6.00", "13.00", "23.00"]),
                ("default_withholding_rate", getattr(fiscal_settings, "withholding_rate_options", None), ["0.00"]),
            ):
                choices = [("", "---------"), *decimal_rate_choices(options, fallback)]
                previous = getattr(self.instance, name, None)
                if previous is not None and format_rate_option(previous) not in dict(choices):
                    choices.append((format_rate_option(previous), f"{previous:g}%"))
                self.fields[name] = forms.TypedChoiceField(
                    required=False, choices=choices,
                    coerce=Decimal, empty_value=None,
                )
        self.apply_design_classes()


class CompanyCostCenterForm(CompanyBaseForm):
    class Meta:
        model = CompanyCostCenter
        fields = ["name"]

    def __init__(self, *args, **kwargs):
        self.profile = kwargs.pop("profile")
        super().__init__(*args, **kwargs)
        self.apply_design_classes()

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Enter a name.")
        if CompanyCostCenter.objects.filter(profile=self.profile, name=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A cost center with this name already exists.")
        if self.instance.pk and name != self.instance.name and (
            self.instance.project_id
            or self.profile.financial_records.filter(cost_center=self.instance.name).exists()
            or self.profile.expense_category_rules.filter(default_cost_center=self.instance.name).exists()
        ):
            raise forms.ValidationError("A cost center linked to a project, rule or record cannot be renamed.")
        return name


class CompanyBankStatementImportForm(forms.Form):
    bank_account = forms.ModelChoiceField(queryset=CompanyBankAccount.objects.none(), required=False)
    statement_file = forms.FileField()

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        super().__init__(*args, **kwargs)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(profile=profile)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.Select):
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} xp-select".strip()
            else:
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} xp-input".strip()


class CompanyDocumentTagForm(CompanyBaseForm):
    class Meta:
        model = CompanyDocumentTag
        fields = ["name", "color"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyTaxObligationForm(CompanyBaseForm):
    class Meta:
        model = CompanyTaxObligation
        fields = [
            "obligation_type",
            "title",
            "period_start",
            "period_end",
            "due_date",
            "responsible",
            "status",
            "estimated_amount",
            "final_amount",
            "payment_entity",
            "responsible_party",
            "calculation_basis",
            "legal_reference",
            "associated_document",
            "alert_days_before",
            "recurrence",
            "recurrence_until",
            "notes",
        ]
        widgets = {
            "period_start": forms.DateInput(attrs={"type": "date"}),
            "period_end": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "recurrence_until": forms.DateInput(attrs={"type": "date"}),
            "calculation_basis": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        super().__init__(*args, **kwargs)
        self.fields["associated_document"].queryset = CompanyDocument.objects.filter(profile=profile)
        self.fields["recurrence"].required = False
        self.apply_design_classes()

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data["recurrence"] = cleaned_data.get("recurrence") or "none"
        return cleaned_data


class CompanyFiscalSettingsForm(CompanyBaseForm):
    vat_rate_options = DecimalListField()
    withholding_rate_options = DecimalListField()
    service_kind_options = ServiceKindOptionsField()

    class Meta:
        model = CompanyFiscalSettings
        fields = [
            "fiscal_year",
            "mileage_rate_per_km",
            "mileage_tax_exempt_rate_per_km",
            "employee_social_security_rate",
            "employer_social_security_rate",
            "manager_employee_social_security_rate",
            "manager_employer_social_security_rate",
            "default_irs_withholding_rate",
            "other_payment_withholding_rate",
            "irc_standard_rate",
            "irc_sme_reduced_rate",
            "irc_startup_reduced_rate",
            "irc_sme_threshold",
            "municipal_surcharge_rate",
            "vat_rate_options",
            "withholding_rate_options",
            "service_kind_options",
            "state_surcharge_brackets",
            "autonomous_taxation_rates",
            "stamp_duty_rates",
            "transaction_tax_defaults",
            "tax_deadline_rules",
            "tax_payment_entities",
            "overtime_rules",
            "notes",
        ]
        widgets = {
            "state_surcharge_brackets": forms.Textarea(attrs={"rows": 6}),
            "autonomous_taxation_rates": forms.Textarea(attrs={"rows": 7}),
            "stamp_duty_rates": forms.Textarea(attrs={"rows": 3}),
            "transaction_tax_defaults": forms.Textarea(attrs={"rows": 8}),
            "tax_deadline_rules": forms.Textarea(attrs={"rows": 6}),
            "tax_payment_entities": forms.Textarea(attrs={"rows": 8}),
            "overtime_rules": forms.Textarea(attrs={"rows": 14}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in (
            "state_surcharge_brackets",
            "autonomous_taxation_rates",
            "stamp_duty_rates",
            "transaction_tax_defaults",
            "tax_deadline_rules",
            "tax_payment_entities",
            "overtime_rules",
            "service_kind_options",
        ):
            value = self.initial.get(field_name)
            if value and not self.is_bound and not isinstance(value, str):
                self.initial[field_name] = json.dumps(value, indent=2)
        apply_rate_list_input_attrs(self.fields)
        self.apply_design_classes()

    def clean_municipal_surcharge_rate(self):
        rate = self.cleaned_data["municipal_surcharge_rate"]
        if rate < 0 or rate > Decimal("1.50"):
            raise forms.ValidationError(
                "A derrama municipal tem de estar entre 0% e 1,5%, o limite legal."
            )
        return rate


class CompanyEmployeeForm(CompanyBaseForm):
    class Meta:
        model = CompanyEmployee
        fields = [
            "name",
            "nif",
            "niss",
            "role",
            "contract_type",
            "pay_basis",
            "default_gross_salary",
            "contractual_monthly_hours",
            "contractual_daily_hours",
            "contractual_weekly_hours",
            "hourly_rate_override",
            "subject_to_social_security",
            "employee_social_security_rate",
            "employer_social_security_rate",
            "is_active",
            "notes",
        ]
        widgets = {
            "contractual_monthly_hours": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "contractual_daily_hours": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "contractual_weekly_hours": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "hourly_rate_override": forms.NumberInput(attrs={"step": "0.0001", "min": "0"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pay_basis"].required = False
        self.fields["default_gross_salary"].required = False
        self.fields["contractual_monthly_hours"].required = False
        self.fields["contractual_daily_hours"].required = False
        self.fields["contractual_weekly_hours"].required = False
        self.fields["pay_basis"].initial = self.instance.pay_basis if self.instance and self.instance.pk else "monthly"
        self.fields["contractual_monthly_hours"].initial = self.instance.contractual_monthly_hours if self.instance and self.instance.pk else Decimal("173.33")
        self.fields["contractual_daily_hours"].initial = self.instance.contractual_daily_hours if self.instance and self.instance.pk else Decimal("8.00")
        self.fields["contractual_weekly_hours"].initial = self.instance.contractual_weekly_hours if self.instance and self.instance.pk else Decimal("40.00")
        self.apply_design_classes()

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data["pay_basis"] = cleaned_data.get("pay_basis") or "monthly"
        cleaned_data["contractual_daily_hours"] = cleaned_data.get("contractual_daily_hours") or Decimal("8.00")
        cleaned_data["contractual_weekly_hours"] = cleaned_data.get("contractual_weekly_hours") or Decimal("40.00")
        cleaned_data["contractual_monthly_hours"] = (
            (cleaned_data["contractual_weekly_hours"] * Decimal("52") / Decimal("12")).quantize(Decimal("0.01"))
        )
        if self.instance and self.instance.pk and not cleaned_data.get("default_gross_salary") and self.instance.pay_basis == "monthly":
            cleaned_data["default_gross_salary"] = self.instance.default_gross_salary
        if cleaned_data["pay_basis"] == "hourly" and not cleaned_data.get("hourly_rate_override"):
            self.add_error("hourly_rate_override", "Indique o preço por hora para pagamento à hora.")
        if cleaned_data.get("employee_social_security_rate") is not None and cleaned_data["employee_social_security_rate"] > 100:
            self.add_error("employee_social_security_rate", "A taxa de Segurança Social não pode ser superior a 100%.")
        if cleaned_data.get("employer_social_security_rate") is not None and cleaned_data["employer_social_security_rate"] > 100:
            self.add_error("employer_social_security_rate", "A taxa de Segurança Social não pode ser superior a 100%.")
        return cleaned_data


class CompanyMembershipForm(CompanyBaseForm):
    user_identifier = forms.CharField(
        max_length=254,
        help_text="Username or email of an existing XPense user.",
    )
    create_employee_record = forms.BooleanField(
        required=False,
        initial=True,
        help_text="Create or link a company employee record for this app user.",
    )

    class Meta:
        model = CompanyMembership
        fields = [
            "user_identifier",
            "access_role",
            "employee",
            "can_manage_members",
            "can_manage_profile",
            "can_manage_records",
            "can_manage_documents",
            "can_manage_payroll",
            "can_view_reports",
            "is_active",
            "notes",
            "create_employee_record",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        self.profile = kwargs.pop("profile")
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = CompanyEmployee.objects.filter(profile=self.profile)
        self.fields["employee"].required = False
        self.fields["employee"].empty_label = "No linked employee record"
        if self.instance and self.instance.pk:
            self.fields["user_identifier"].initial = self.instance.user.username
            self.fields["user_identifier"].disabled = True
            self.fields["create_employee_record"].initial = False
        else:
            self.initial.setdefault("access_role", CompanyMembership.ROLE_EMPLOYEE)
            for field_name, value in CompanyMembership.permission_defaults_for_role(CompanyMembership.ROLE_EMPLOYEE).items():
                self.initial.setdefault(field_name, value)
        self.apply_design_classes()

    def clean_user_identifier(self):
        if self.instance and self.instance.pk:
            return self.instance.user

        identifier = (self.cleaned_data.get("user_identifier") or "").strip()
        if not identifier:
            raise forms.ValidationError("Choose an existing XPense user.")

        UserModel = get_user_model()
        user = UserModel.objects.filter(username__iexact=identifier).first()
        if user is None and "@" in identifier:
            try:
                user = UserModel.objects.filter(email=identifier).first()
            except Exception:
                user = None
        if user is None:
            raise forms.ValidationError("No XPense user was found with that username or email.")
        if user.pk == self.profile.owner_id:
            raise forms.ValidationError("The company owner already has full access.")
        if self.profile.memberships.filter(user=user).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This user is already a member of the company.")
        return user

    def clean(self):
        cleaned_data = super().clean()
        employee = cleaned_data.get("employee")
        user = cleaned_data.get("user_identifier")
        if employee and employee.profile_id != self.profile.pk:
            self.add_error("employee", "Choose an employee from this company.")
        if employee and user and employee.user_id and employee.user_id != user.pk:
            self.add_error("employee", "That employee record is already linked to another app user.")
        return cleaned_data

    def save(self, commit=True):
        membership = super().save(commit=False)
        membership.profile = self.profile
        membership.user = self.cleaned_data["user_identifier"]
        if commit:
            membership.save()
            self.save_m2m()
            self.ensure_employee_link(membership)
        return membership

    def ensure_employee_link(self, membership):
        employee = self.cleaned_data.get("employee")
        if employee:
            if employee.user_id != membership.user_id:
                employee.user = membership.user
                employee.save(update_fields=["user"])
            return employee

        if not self.cleaned_data.get("create_employee_record"):
            return None

        name = membership.user.get_full_name() or membership.user.username
        employee_role = "manager" if membership.access_role == CompanyMembership.ROLE_ADMINISTRATOR else "employee"
        employee, _created = CompanyEmployee.objects.get_or_create(
            profile=self.profile,
            user=membership.user,
            defaults={
                "name": name,
                "role": employee_role,
                "is_active": membership.is_active,
            },
        )
        if membership.employee_id != employee.pk:
            membership.employee = employee
            membership.save(update_fields=["employee", "updated_at"])
        return employee


class CompanyMembershipInvitationForm(CompanyBaseForm):
    user_identifier = forms.CharField(
        max_length=254,
        help_text="Write the username or email. XPense never exposes a global user list here.",
    )
    create_employee_record = forms.BooleanField(
        required=False,
        initial=True,
        help_text="Create or link a company employee record after the user accepts.",
    )

    class Meta:
        model = CompanyMembershipInvitation
        fields = [
            "user_identifier",
            "access_role",
            "employee",
            "can_manage_members",
            "can_manage_profile",
            "can_manage_records",
            "can_manage_documents",
            "can_manage_payroll",
            "can_view_reports",
            "is_active",
            "notes",
            "create_employee_record",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        self.profile = kwargs.pop("profile")
        self.invited_by = kwargs.pop("invited_by", None)
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = CompanyEmployee.objects.filter(profile=self.profile)
        self.fields["employee"].required = False
        self.fields["employee"].empty_label = "No linked employee record"
        self.initial.setdefault("access_role", CompanyMembership.ROLE_EMPLOYEE)
        for field_name, value in CompanyMembership.permission_defaults_for_role(CompanyMembership.ROLE_EMPLOYEE).items():
            self.initial.setdefault(field_name, value)
        self.apply_design_classes()

    def clean_user_identifier(self):
        identifier = (self.cleaned_data.get("user_identifier") or "").strip()
        if not identifier:
            raise forms.ValidationError("Write the user's XPense username or email.")

        UserModel = get_user_model()
        user = UserModel.objects.filter(username__iexact=identifier).first()
        if user is None and "@" in identifier:
            try:
                user = UserModel.objects.filter(email=identifier).first()
            except Exception:
                user = None
        if user is None:
            raise forms.ValidationError("No XPense user was found with that username or email.")
        if user.pk == self.profile.owner_id:
            raise forms.ValidationError("The company owner already has full access.")
        if self.profile.memberships.filter(user=user).exists():
            raise forms.ValidationError("This user is already a member of the company.")
        if self.profile.membership_invitations.filter(
            invited_user=user,
            status=CompanyMembershipInvitation.STATUS_PENDING,
        ).exists():
            raise forms.ValidationError("This user already has a pending invitation.")
        self.invited_user = user
        self.invited_identifier = identifier
        return identifier

    def clean(self):
        cleaned_data = super().clean()
        employee = cleaned_data.get("employee")
        if employee and employee.profile_id != self.profile.pk:
            self.add_error("employee", "Choose an employee from this company.")
        if employee and getattr(self, "invited_user", None) and employee.user_id and employee.user_id != self.invited_user.pk:
            self.add_error("employee", "That employee record is already linked to another app user.")
        return cleaned_data

    def save(self, commit=True):
        invitation = super().save(commit=False)
        invitation.profile = self.profile
        invitation.invited_user = self.invited_user
        invitation.invited_identifier = self.invited_identifier
        invitation.invited_by = self.invited_by
        invitation.status = CompanyMembershipInvitation.STATUS_PENDING
        if commit:
            invitation.save()
            self.save_m2m()
        return invitation


class CompanyVehicleForm(CompanyBaseForm):
    class Meta:
        model = CompanyVehicle
        fields = [
            "label",
            "plate",
            "ownership",
            "default_rate_per_km",
            "is_active",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyInfrastructureForm(CompanyBaseForm):
    class Meta:
        model = CompanyInfrastructure
        fields = [
            "label",
            "kind",
            "location",
            "reference",
            "monthly_cost",
            "is_active",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyMileageExpenseForm(CompanyBaseForm):
    class Meta:
        model = CompanyMileageExpense
        fields = [
            "employee",
            "vehicle",
            "trip_date",
            "origin",
            "destination",
            "purpose",
            "kilometers",
            "rate_per_km",
            "notes",
        ]
        widgets = {
            "trip_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        fiscal_settings = kwargs.pop("fiscal_settings", None)
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = CompanyEmployee.objects.filter(profile=profile, is_active=True)
        self.fields["vehicle"].queryset = CompanyVehicle.objects.filter(profile=profile, is_active=True)
        if fiscal_settings and not self.initial.get("rate_per_km"):
            self.initial["rate_per_km"] = fiscal_settings.mileage_rate_per_km
        self.apply_design_classes()

    def clean(self):
        cleaned_data = super().clean()
        kilometers = cleaned_data.get("kilometers")
        rate = cleaned_data.get("rate_per_km")
        if kilometers is not None and kilometers <= 0:
            self.add_error("kilometers", "Kilometres must be greater than zero.")
        if rate is not None and rate < 0:
            self.add_error("rate_per_km", "Rate cannot be negative.")
        return cleaned_data


class CompanyPayrollCalculatorForm(forms.Form):
    employee = forms.ModelChoiceField(queryset=CompanyEmployee.objects.none(), required=False)
    payment_kind = forms.ChoiceField(choices=CompanyPayrollCalculation.PAYMENT_KIND_CHOICES)
    period_month = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    gross_amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))
    taxable_allowances = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    non_taxable_allowances = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    overtime_policy = forms.ChoiceField(choices=CompanyPayrollCalculation.OVERTIME_POLICY_CHOICES, required=False, initial="base_only", widget=forms.HiddenInput())
    overtime_cap_minutes = forms.IntegerField(min_value=0, required=False, widget=forms.HiddenInput())
    overtime_minutes_paid = forms.IntegerField(min_value=0, required=False, widget=forms.HiddenInput())
    overtime_amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False, widget=forms.HiddenInput())
    subject_to_social_security = forms.BooleanField(required=False, initial=True)
    employee_social_security_rate = forms.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.00"))
    employer_social_security_rate = forms.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.00"))
    withholding_rate = forms.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.00"))
    due_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), required=False)
    bank_account = forms.ModelChoiceField(queryset=CompanyBankAccount.objects.none(), required=False)
    create_scheduled_records = forms.BooleanField(required=False, initial=True)
    notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        fiscal_settings = kwargs.pop("fiscal_settings", None)
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = CompanyEmployee.objects.filter(profile=profile, is_active=True)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(profile=profile)
        if fiscal_settings and not self.is_bound:
            self.initial.setdefault("employee_social_security_rate", fiscal_settings.employee_social_security_rate)
            self.initial.setdefault("employer_social_security_rate", fiscal_settings.employer_social_security_rate)
            self.initial.setdefault("withholding_rate", fiscal_settings.default_irs_withholding_rate)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "xp-check-input")
            elif isinstance(widget, forms.Textarea):
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} xp-textarea".strip()
            elif isinstance(widget, forms.Select):
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} xp-select".strip()
            else:
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} xp-input".strip()

    def clean(self):
        cleaned_data = super().clean()
        for key in ("taxable_allowances", "non_taxable_allowances"):
            if cleaned_data.get(key) is None:
                cleaned_data[key] = Decimal("0.00")
        cleaned_data["overtime_policy"] = cleaned_data.get("overtime_policy") or "base_only"
        cleaned_data["overtime_amount"] = cleaned_data.get("overtime_amount") or Decimal("0.00")
        cleaned_data["overtime_minutes_paid"] = cleaned_data.get("overtime_minutes_paid") or 0
        return cleaned_data
