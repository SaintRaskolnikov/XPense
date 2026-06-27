from django import forms
from decimal import Decimal
from .models import (
    CompanyBankAccount,
    CompanyCounterparty,
    CompanyDocument,
    CompanyEmployee,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyMileageExpense,
    CompanyPayrollCalculation,
    CompanyProfile,
    CompanyTaxObligation,
    CompanyVehicle,
    Contribution,
    Goals,
    Subscription,
    Transaction,
)
from django import forms
from .models import Goals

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


class CompanyBaseForm(forms.ModelForm):
    def apply_design_classes(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "xp-check-input")
            elif isinstance(widget, forms.Textarea):
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} xp-textarea".strip()
            elif isinstance(widget, forms.Select):
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} xp-select".strip()
            else:
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} xp-input".strip()


class CompanyProfileForm(CompanyBaseForm):
    class Meta:
        model = CompanyProfile
        fields = [
            "display_name",
            "nipc",
            "headquarters",
            "cae",
            "legal_form",
            "incorporation_date",
            "ibans",
            "irc_regime",
            "vat_periodicity",
            "vat_exempt",
            "vat_exemption_reason",
            "medical_activity",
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
            "ibans": forms.Textarea(attrs={"rows": 3}),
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
    class Meta:
        model = CompanyDocument
        fields = [
            "title",
            "file",
            "document_type",
            "category",
            "counterparty",
            "issue_date",
            "period_month",
            "invoice_number",
            "extracted_supplier_nif",
            "extracted_total",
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
        super().__init__(*args, **kwargs)
        self.fields["counterparty"].queryset = CompanyCounterparty.objects.filter(profile=profile)
        self.apply_design_classes()


class CompanyFinancialRecordForm(CompanyBaseForm):
    class Meta:
        model = CompanyFinancialRecord
        fields = [
            "record_type",
            "description",
            "counterparty",
            "issue_date",
            "due_date",
            "payment_date",
            "amount_without_vat",
            "vat_amount",
            "withholding_amount",
            "total_amount",
            "category",
            "cost_center",
            "service_kind",
            "is_medical_act",
            "vat_treatment",
            "invoice_number",
            "series",
            "payment_method",
            "bank_account",
            "document",
            "payment_status",
            "accounting_status",
            "is_scheduled",
            "scheduled_for",
            "notes",
        ]
        widgets = {
            "issue_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "payment_date": forms.DateInput(attrs={"type": "date"}),
            "scheduled_for": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        super().__init__(*args, **kwargs)
        self.fields["counterparty"].queryset = CompanyCounterparty.objects.filter(profile=profile)
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(profile=profile)
        self.fields["document"].queryset = CompanyDocument.objects.filter(profile=profile)
        self.apply_design_classes()

    def clean(self):
        cleaned_data = super().clean()
        is_medical_act = cleaned_data.get("is_medical_act")
        vat_treatment = cleaned_data.get("vat_treatment")
        if is_medical_act and vat_treatment not in {"exempt_medical", "exempt"}:
            self.add_error(
                "vat_treatment",
                "Medical acts should be marked with a medical VAT exemption or reviewed before saving.",
            )
        return cleaned_data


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
            "associated_document",
            "alert_days_before",
            "notes",
        ]
        widgets = {
            "period_start": forms.DateInput(attrs={"type": "date"}),
            "period_end": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        profile = kwargs.pop("profile")
        super().__init__(*args, **kwargs)
        self.fields["associated_document"].queryset = CompanyDocument.objects.filter(profile=profile)
        self.apply_design_classes()


class CompanyFiscalSettingsForm(CompanyBaseForm):
    class Meta:
        model = CompanyFiscalSettings
        fields = [
            "mileage_rate_per_km",
            "employee_social_security_rate",
            "employer_social_security_rate",
            "manager_employee_social_security_rate",
            "manager_employer_social_security_rate",
            "default_irs_withholding_rate",
            "other_payment_withholding_rate",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


class CompanyEmployeeForm(CompanyBaseForm):
    class Meta:
        model = CompanyEmployee
        fields = [
            "name",
            "nif",
            "niss",
            "role",
            "contract_type",
            "default_gross_salary",
            "is_active",
            "notes",
        ]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_design_classes()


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
            "bank_account",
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
        self.fields["bank_account"].queryset = CompanyBankAccount.objects.filter(profile=profile)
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
        return cleaned_data
