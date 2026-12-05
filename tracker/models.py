from django.db import models, router, transaction
from user.models import Team
from django.conf import settings
from datetime import date, timedelta
from decimal import Decimal
from django.db import models
from django.utils.timezone import now
from functools import lru_cache
import json
import os
import re
import uuid
from encrypted_model_fields.fields import EncryptedCharField, EncryptedTextField
from django.core.exceptions import ValidationError
from XPense.storage import PrivateVercelBlobStorage



class Transaction(models.Model):
    @staticmethod
    @lru_cache(maxsize=32)
    def load_choices(file_name, language):
        choices_file = os.path.join(settings.BASE_DIR,'locale', str(language), 'choices', file_name)
        if not os.path.exists(choices_file):
            return []
        try:
            with open(choices_file, 'r') as f:
                choices_list = json.load(f)
            return [(item['code'], item['description']) for item in choices_list]
        except (json.JSONDecodeError, KeyError):
            return []

    CATEGORY_CHOICES = load_choices.__func__('category.json', 'en') 

    TRANSACTION_TYPES = [
        ('expense', 'Expense'),
        ('add', 'Add to balance')
        
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    description = EncryptedCharField(max_length=255)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES)
    date = models.DateTimeField(auto_now_add=True)
    transaction_hash = models.CharField(max_length=32, unique=True, editable=False)
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, blank=True, null=True)
    transaction_type = models.CharField(max_length=7, choices=TRANSACTION_TYPES, default='expense')
    project = models.ForeignKey(
        "Project",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="transactions",
    )

    def save(self, *args, **kwargs):
        if not self.transaction_hash:
            self.transaction_hash = str(uuid.uuid4().hex)

        super().save(*args, **kwargs)


    def __str__(self):
        return f'{self.description} - {self.amount}'

    class Meta:
        ordering = ['-date']
        indexes = [
            models.Index(fields=['user']),
            models.Index(fields=['team']),
            models.Index(fields=['transaction_hash']),
        ]

class Contribution(models.Model):
    transaction = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name='contributions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='contributions')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    excluded = models.BooleanField(default=False)
    paid = models.BooleanField(default=False)

    def exclude(self):
        self.excluded = True
        self.save()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name='tracker_contribution_amount_non_negative',
            ),
            models.UniqueConstraint(
                fields=['transaction'],
                condition=models.Q(paid=True),
                name='tracker_single_paid_marker_per_transaction',
            ),
        ]

class ActiveSubscriptionManager(models.Manager):
    """Custom manager to filter active subscriptions."""
    def get_queryset(self):
        return super().get_queryset().filter(is_active=True)

class Subscription(models.Model):
    """Model for managing user subscriptions."""

    @staticmethod
    @lru_cache(maxsize=32)
    def load_choices(file_name, language):
        choices_file = os.path.join(settings.BASE_DIR,'locale', str(language), 'choices', file_name)
        if not os.path.exists(choices_file):
            return []
        try:
            with open(choices_file, 'r') as f:
                choices_list = json.load(f)
            return [(item['code'], item['description']) for item in choices_list]
        except (json.JSONDecodeError, KeyError):
            return []

    CATEGORY_CHOICES = load_choices.__func__('category.json', 'en') 

    PERIODICITY_CHOICES = [
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
        ('monthly', 'Monthly'),
        ('annually', 'Annually'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='subscriptions'
    )
    name = EncryptedCharField(max_length=255)
    description = EncryptedTextField(blank=True, null=True)
    category = models.CharField(max_length=255, choices=CATEGORY_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    periodicity = models.CharField(max_length=10, choices=PERIODICITY_CHOICES)
    start_date = models.DateField(default=now)
    is_active = models.BooleanField(default=True)
    renewed_at = models.DateTimeField(blank=True, null=True)

    objects = models.Manager()  # Default manager
    active = ActiveSubscriptionManager()  # Custom manager for active subscriptions

    class Meta:
        verbose_name = "Subscription"
        verbose_name_plural = "Subscriptions"
        ordering = ['-start_date']

    def __str__(self):
        return f"{self.name} ({self.periodicity}) - {self.user.username}"


    def get_next_transaction_date(self):
        """Calculate the next transaction date based on periodicity."""
        if self.is_active:
            if self.renewed_at:
                if self.periodicity == 'daily':
                    return self.renewed_at + timedelta(days=1)
                elif self.periodicity == 'weekly':
                    return self.renewed_at + timedelta(weeks=1)
                elif self.periodicity == 'monthly':
                    next_month = self.renewed_at.replace(day=28) + timedelta(days=4)
                    return next_month.replace(day=1)
                elif self.periodicity == 'annually':
                    # Move to January 1st of the next year
                    return self.renewed_at.replace(year=self.start_date.year + 1)
                return None  # Default if periodicity is invalid or missing
            else:
                if self.periodicity == 'daily':
                    return self.start_date + timedelta(days=1)
                elif self.periodicity == 'weekly':
                    return self.start_date + timedelta(weeks=1)
                elif self.periodicity == 'monthly':
                    if self.start_date.day == 1:
                        return self.start_date
                    next_month = self.start_date.replace(day=28) + timedelta(days=4)
                    return next_month.replace(day=1)
                elif self.periodicity == 'annually':
        # If already January 1st, return the same date
                    if self.start_date.month == 1 and self.start_date.day == 1:
                        return self.start_date
                    # Otherwise, move to January 1st of the next year
                    return self.start_date.replace(year=self.start_date.year + 1, month=1, day=1)

                return None  # Default if periodicity is invalid or missing
        else:
            return None
        
    def renew(self):
        """Renew the subscription for the next period."""
        if self.is_active:
            self.renewed_at = self.get_next_transaction_date()
            self.save()

        else: 
            return None

    def cancel(self):
        """Cancel the subscription."""
        self.is_active = False
        self.save()

    def save(self, *args, **kwargs):

        super().save(*args, **kwargs)
    

class Goals(models.Model):
    @staticmethod
    @lru_cache(maxsize=32)
    def load_choices(file_name, language):
        choices_file = os.path.join(settings.BASE_DIR,'locale', str(language), 'choices', file_name)
        if not os.path.exists(choices_file):
            return []
        try:
            with open(choices_file, 'r') as f:
                choices_list = json.load(f)
            return [(item['code'], item['description']) for item in choices_list]
        except (json.JSONDecodeError, KeyError):
            return []

    CATEGORY_CHOICES = load_choices.__func__('category.json', 'en') 

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = EncryptedCharField(max_length=255)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES)
    description = EncryptedTextField(blank=True, null=True)
    target_amount = models.DecimalField(max_digits=10, decimal_places=2)
    current_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    target_date = models.DateField()
    is_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Goal"
        verbose_name_plural = "Goals"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} - {self.user.username}"
    
    def get_progress(self):
        """Calculate the progress percentage of the goal."""
        #if self.current_amount >= self.target_amount:
            #return 100
        return round((self.current_amount / self.target_amount) * 100, 2)
    
    def save(self, *args, **kwargs):
        # Ensure category is not empty before proceeding
        if not self.category:
            raise ValidationError("Category cannot be empty.")

        # Ensure only one active goal per category for each user
    # Check if we are creating a new goal, not updating an existing one
        if not self.pk:  # Only validate for active goals if this is a new goal
            # Ensure only one active goal per category for each user
            if not self.is_completed:
                existing_goals = Goals.objects.filter(user=self.user, category=self.category, is_completed=False)
                if existing_goals.exists():
                    raise ValidationError(f"You already have an active goal in the '{self.category}' category.")

        # Automatically mark the goal as completed if the current_amount reaches or exceeds the target_amount
        if self.current_amount >= self.target_amount:
            self.is_completed = True

        super().save(*args, **kwargs)


class PersonalInvestment(models.Model):
    """A personal investment plan whose value and assumptions are user-managed."""

    INVESTMENT_TYPE_CHOICES = [
        ("savings_certificate", "Certificado de aforro"),
        ("savings_account", "Conta poupança"),
        ("term_deposit", "Depósito a prazo"),
        ("capitalisation_insurance", "Seguro de capitalização"),
        ("ppr", "PPR"),
        ("pension_fund", "Fundo de pensões"),
        ("etf", "ETF"),
        ("stock", "Ações"),
        ("bond", "Obrigações"),
        ("investment_fund", "Fundo de investimento"),
        ("crypto", "Criptoativos"),
        ("real_estate", "Imobiliário"),
        ("other", "Outro"),
    ]
    RATE_MODE_CHOICES = [
        ("fixed", "Taxa fixa"),
        ("variable", "Taxa variável"),
        ("step", "Taxa escalonada"),
    ]
    COMPOUNDING_FREQUENCY_CHOICES = [
        ("none", "Sem capitalização"),
        ("monthly", "Mensal"),
        ("quarterly", "Trimestral"),
        ("annually", "Anual"),
        ("at_maturity", "No vencimento"),
    ]
    STATUS_CHOICES = [
        ("active", "Ativo"),
        ("matured", "Vencido"),
        ("closed", "Encerrado"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="personal_investments",
    )
    name = EncryptedCharField(max_length=180)
    investment_type = models.CharField(max_length=32, choices=INVESTMENT_TYPE_CHOICES)
    entity = EncryptedCharField(max_length=180)
    account_reference = EncryptedCharField(max_length=120, blank=True)
    initial_amount = models.DecimalField(max_digits=14, decimal_places=2)
    current_value = models.DecimalField(max_digits=14, decimal_places=2)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    annual_interest_rate = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    rate_mode = models.CharField(max_length=12, choices=RATE_MODE_CHOICES, default="fixed")
    rate_schedule = models.JSONField(default=list, blank=True)
    rate_variation_note = EncryptedTextField(blank=True)
    interest_compounds = models.BooleanField(default=True)
    compounding_frequency = models.CharField(
        max_length=16,
        choices=COMPOUNDING_FREQUENCY_CHOICES,
        default="annually",
    )
    annual_fee_rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    estimated_tax_rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="active")
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["user", "investment_type"]),
        ]

    def clean(self):
        if (self.initial_amount is not None and self.initial_amount < 0) or (self.current_value is not None and self.current_value < 0):
            raise ValidationError("Investment amounts cannot be negative.")
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError("Investment end date cannot be before its start date.")
        if self.annual_interest_rate is not None and (self.annual_interest_rate < Decimal("-100.0000") or self.annual_interest_rate > Decimal("1000.0000")):
            raise ValidationError("Annual interest rate must be between -100% and 1000%.")
        for field_name in ("annual_fee_rate", "estimated_tax_rate"):
            value = getattr(self, field_name)
            if value is not None and (value < 0 or value > 100):
                raise ValidationError({field_name: "Percentage must be between 0 and 100."})
        if self.interest_compounds and self.compounding_frequency == "none":
            raise ValidationError({"compounding_frequency": "Choose a compounding frequency."})
        if not self.interest_compounds:
            self.compounding_frequency = "none"

    def __str__(self):
        return f"{self.name} - {self.user.username}"


class PersonalInvestmentContribution(models.Model):
    investment = models.ForeignKey(PersonalInvestment, on_delete=models.CASCADE, related_name="contributions")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    contribution_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-contribution_date", "-id"]
        indexes = [models.Index(fields=["investment", "contribution_date"], name="tracker_per_invest_63cebb_idx")]

    def clean(self):
        if self.amount is not None and self.amount <= 0:
            raise ValidationError("A reinforcement amount must be positive.")


class TeamSettlement(models.Model):
    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending confirmation"),
        (STATUS_CONFIRMED, "Confirmed"),
    ]

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='settlements')
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='team_settlements_made',
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='team_settlements_received',
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    note = EncryptedCharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_CONFIRMED)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='team_settlements_confirmed',
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['team']),
            models.Index(fields=['from_user']),
            models.Index(fields=['to_user']),
            models.Index(fields=['status']),
            models.Index(fields=['to_user', 'status']),
        ]

    def clean(self):
        if self.from_user_id == self.to_user_id:
            raise ValidationError("Settlement sender and receiver cannot be the same user.")
        if self.amount <= 0:
            raise ValidationError("Settlement amount must be greater than zero.")
        if self.status == self.STATUS_CONFIRMED and not self.confirmed_at:
            raise ValidationError("Confirmed settlements must include a confirmation timestamp.")

    def __str__(self):
        return f"{self.from_user} -> {self.to_user} ({self.amount})"


class TeamExpenseAlert(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='expense_alerts')
    transaction = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name='team_alerts')
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='team_expense_alerts',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='team_expense_alerts_created',
    )
    message = EncryptedCharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['recipient', 'is_read']),
            models.Index(fields=['team']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"Alert for {self.recipient} on {self.team}"


class CompanyProfile(models.Model):
    LEGAL_FORM_CHOICES = [
        ("unipessoal_por_quotas", "Sociedade unipessoal por quotas"),
        ("sociedade_por_quotas", "Sociedade por quotas"),
        ("outra", "Outra"),
    ]
    VAT_PERIODICITY_CHOICES = [
        ("monthly", "Mensal"),
        ("quarterly", "Trimestral"),
        ("exempt", "Isento / sem entrega periódica"),
    ]
    MONTHLY_DOCUMENT_STATUS_CHOICES = [
        ("not_started", "Não iniciado"),
        ("collecting", "A recolher"),
        ("sent", "Enviado ao contabilista"),
        ("closed", "Fechado / contabilizado"),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_profiles",
    )
    display_name = EncryptedCharField(max_length=160)
    nipc = EncryptedCharField(max_length=16, blank=True)
    headquarters = EncryptedTextField(blank=True)
    cae = models.CharField(max_length=32, blank=True)
    legal_form = models.CharField(
        max_length=32,
        choices=LEGAL_FORM_CHOICES,
        default="sociedade_por_quotas",
    )
    incorporation_date = models.DateField(null=True, blank=True)
    ibans = EncryptedTextField(blank=True)
    irc_regime = models.CharField(max_length=120, default="Regime geral")
    vat_periodicity = models.CharField(
        max_length=16,
        choices=VAT_PERIODICITY_CHOICES,
        default="quarterly",
    )
    vat_exempt = models.BooleanField(default=False)
    vat_exemption_reason = EncryptedTextField(blank=True)
    medical_activity = models.BooleanField(default=False)
    accountant_name = EncryptedCharField(max_length=160, blank=True)
    accountant_contact = EncryptedCharField(max_length=180, blank=True)
    accountant_nif = EncryptedCharField(max_length=16, blank=True)
    monthly_document_status = models.CharField(
        max_length=16,
        choices=MONTHLY_DOCUMENT_STATUS_CHOICES,
        default="not_started",
    )
    partners_management = EncryptedTextField(blank=True)
    certificates = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner"]),
            models.Index(fields=["vat_periodicity"]),
            models.Index(fields=["monthly_document_status"]),
        ]

    def __str__(self):
        return str(self.display_name)


def default_company_vat_rate_options():
    return ["0.00", "6.00", "13.00", "23.00"]


def default_company_withholding_rate_options():
    return ["0.00", "11.50", "16.50", "23.00", "25.00", "28.00"]


def default_company_service_kind_options():
    return [
        {"code": code, "label": label}
        for code, label in COMPANY_SERVICE_KIND_CHOICES
    ]


def default_company_state_surcharge_brackets():
    return [
        {"from": "1500000.00", "to": "7500000.00", "rate": "3.00"},
        {"from": "7500000.00", "to": "35000000.00", "rate": "5.00"},
        {"from": "35000000.00", "to": None, "rate": "9.00"},
    ]


def default_company_autonomous_taxation_rates():
    return {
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


def default_company_stamp_duty_rates():
    return {
        "commercial_lease_start_monthly_rent": "10.00",
    }


def default_company_transaction_tax_defaults():
    return {
        "independent_service": {"withholding_rate": "23.00"},
        "rent": {"withholding_rate": "25.00"},
        "dividend_distribution": {"withholding_rate": "28.00"},
        "lease_start": {"stamp_duty_rate_key": "commercial_lease_start_monthly_rent"},
        "representation": {"autonomous_taxation_category": "representation_expenses"},
        "vehicle_expense": {"autonomous_taxation_category": "vehicle_low_cost"},
        "undocumented_expense": {"autonomous_taxation_category": "undocumented_expenses"},
    }


def default_company_tax_deadline_rules():
    return {
        "withholding_day_next_month": 20,
        "stamp_duty_day_next_month": 20,
        "social_security_day_next_month": 20,
        "vat_statement_day_second_month": 20,
        "vat_payment_day_second_month": 25,
        "invoice_communication_day_next_month": 5,
        "irc_payment_on_account_months": [7, 9, 12],
    }


def default_company_tax_payment_entities():
    return {
        "vat": "Autoridade Tributaria e Aduaneira",
        "withholding": "Autoridade Tributaria e Aduaneira",
        "irc": "Autoridade Tributaria e Aduaneira",
        "stamp_duty": "Autoridade Tributaria e Aduaneira",
        "social_security": "Seguranca Social",
        "employee": "Trabalhador",
        "supplier": "Fornecedor",
        "customer": "Cliente",
    }


def default_company_overtime_rules():
    """Editable defaults; collective agreements and contracts may override them."""
    return {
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


class CompanyFiscalSettings(models.Model):
    profile = models.OneToOneField(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="fiscal_settings",
    )
    fiscal_year = models.PositiveSmallIntegerField(default=2026)
    mileage_rate_per_km = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0.4000"))
    mileage_tax_exempt_rate_per_km = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0.3600"))
    employee_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("11.00"))
    employer_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("23.75"))
    manager_employee_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("11.00"))
    manager_employer_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("23.75"))
    default_irs_withholding_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    other_payment_withholding_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    irc_standard_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("19.00"))
    irc_sme_reduced_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("15.00"))
    irc_startup_reduced_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("12.50"))
    irc_sme_threshold = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("50000.00"))
    municipal_surcharge_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    vat_rate_options = models.JSONField(default=default_company_vat_rate_options)
    withholding_rate_options = models.JSONField(default=default_company_withholding_rate_options)
    service_kind_options = models.JSONField(default=default_company_service_kind_options)
    state_surcharge_brackets = models.JSONField(default=default_company_state_surcharge_brackets)
    autonomous_taxation_rates = models.JSONField(default=default_company_autonomous_taxation_rates)
    stamp_duty_rates = models.JSONField(default=default_company_stamp_duty_rates)
    transaction_tax_defaults = models.JSONField(default=default_company_transaction_tax_defaults)
    tax_deadline_rules = models.JSONField(default=default_company_tax_deadline_rules)
    tax_payment_entities = models.JSONField(default=default_company_tax_payment_entities)
    overtime_rules = models.JSONField(default=default_company_overtime_rules)
    notes = EncryptedTextField(
        blank=True,
        default="Valores editaveis para Portugal Continental. Confirmar enquadramento aplicavel com contabilista certificado.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Company fiscal settings"

    def __str__(self):
        return f"Fiscal settings for {self.profile}"


class CompanyBankAccount(models.Model):
    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="bank_accounts",
    )
    label = EncryptedCharField(max_length=120)
    bank_name = EncryptedCharField(max_length=120, blank=True)
    iban = EncryptedCharField(max_length=64, blank=True)
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    current_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_default = models.BooleanField(default=False)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["is_default"]),
        ]

    def __str__(self):
        return str(self.label)


class Project(models.Model):
    STATUS_CHOICES = [
        ("active", "Ativo"),
        ("paused", "Em pausa"),
        ("completed", "Concluído"),
        ("archived", "Arquivado"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="personal_projects",
    )
    company_profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="projects",
    )
    name = EncryptedCharField(max_length=180)
    description = EncryptedTextField(blank=True)
    budget = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    source_account = EncryptedCharField(max_length=180, blank=True)
    company_bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects",
    )
    show_in_main_movements = models.BooleanField(default=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["company_profile", "status"]),
            models.Index(fields=["show_in_main_movements"]),
        ]

    def clean(self):
        if bool(self.user_id) == bool(self.company_profile_id):
            raise ValidationError("A project must belong to either a personal profile or a company.")
        if self.user_id and self.company_bank_account_id:
            raise ValidationError("Personal projects cannot use a company bank account.")
        if self.company_profile_id and self.source_account:
            raise ValidationError("Company projects cannot use a personal account label.")
        if self.company_bank_account_id and self.company_bank_account.profile_id != self.company_profile_id:
            raise ValidationError("The bank account must belong to the project company.")
        if self.budget < 0:
            raise ValidationError("Project budget cannot be negative.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("Project end date cannot be before its start date.")

    def __str__(self):
        return str(self.name)


class CompanyEmployee(models.Model):
    ROLE_CHOICES = [
        ("employee", "Trabalhador"),
        ("manager", "Gerente/MOE"),
        ("contractor", "Prestador de serviços"),
        ("other", "Outro"),
    ]
    PAY_BASIS_CHOICES = [
        ("monthly", "Salário mensal"),
        ("hourly", "Pagamento à hora"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="employees",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="company_employee_records",
        null=True,
        blank=True,
    )
    name = EncryptedCharField(max_length=180)
    nif = EncryptedCharField(max_length=16, blank=True)
    niss = EncryptedCharField(max_length=16, blank=True)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default="employee")
    contract_type = models.CharField(max_length=120, blank=True)
    pay_basis = models.CharField(max_length=12, choices=PAY_BASIS_CHOICES, default="monthly")
    default_gross_salary = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    contractual_monthly_hours = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("173.33"))
    contractual_daily_hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("8.00"))
    contractual_weekly_hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("40.00"))
    hourly_rate_override = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    subject_to_social_security = models.BooleanField(default=True)
    employee_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    employer_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["user"]),
            models.Index(fields=["role"]),
            models.Index(fields=["is_active"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "user"],
                condition=models.Q(user__isnull=False),
                name="tracker_company_employee_unique_user",
            ),
        ]

    def __str__(self):
        return str(self.name)


class CompanyTimeEntry(models.Model):
    STATUS_CHOICES = [
        ("draft", "Rascunho"),
        ("submitted", "Submetida"),
        ("approved", "Aprovada"),
        ("rejected", "Rejeitada"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="time_entries",
    )
    employee = models.ForeignKey(
        CompanyEmployee,
        on_delete=models.PROTECT,
        related_name="time_entries",
    )
    work_entity = EncryptedCharField(max_length=180, blank=True)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="approved")
    notes = EncryptedTextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_time_entries_created",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_time_entries_approved",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-started_at", "-created_at"]
        indexes = [
            models.Index(fields=["profile", "started_at"]),
            models.Index(fields=["employee", "started_at"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.employee} · {self.started_at:%Y-%m-%d %H:%M}"


class CompanyMembership(models.Model):
    ROLE_ADMINISTRATOR = "administrator"
    ROLE_EMPLOYEE = "employee"
    ROLE_ACCOUNTANT = "accountant"
    ROLE_VIEWER = "viewer"
    ROLE_CHOICES = [
        (ROLE_ADMINISTRATOR, "Manager"),
        (ROLE_EMPLOYEE, "Employee"),
        (ROLE_ACCOUNTANT, "Accountant"),
        (ROLE_VIEWER, "Viewer"),
    ]

    PERMISSION_FIELDS = [
        "can_manage_members",
        "can_manage_profile",
        "can_manage_records",
        "can_manage_documents",
        "can_manage_payroll",
        "can_view_reports",
    ]
    ROLE_PERMISSION_DEFAULTS = {
        ROLE_ADMINISTRATOR: {
            "can_manage_members": True,
            "can_manage_profile": True,
            "can_manage_records": True,
            "can_manage_documents": True,
            "can_manage_payroll": True,
            "can_view_reports": True,
        },
        ROLE_EMPLOYEE: {
            "can_manage_members": False,
            "can_manage_profile": False,
            "can_manage_records": True,
            "can_manage_documents": True,
            "can_manage_payroll": False,
            "can_view_reports": False,
        },
        ROLE_ACCOUNTANT: {
            "can_manage_members": False,
            "can_manage_profile": False,
            "can_manage_records": True,
            "can_manage_documents": True,
            "can_manage_payroll": False,
            "can_view_reports": True,
        },
        ROLE_VIEWER: {
            "can_manage_members": False,
            "can_manage_profile": False,
            "can_manage_records": False,
            "can_manage_documents": False,
            "can_manage_payroll": False,
            "can_view_reports": True,
        },
    }

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_memberships",
    )
    employee = models.ForeignKey(
        CompanyEmployee,
        on_delete=models.SET_NULL,
        related_name="access_memberships",
        null=True,
        blank=True,
    )
    access_role = models.CharField(max_length=24, choices=ROLE_CHOICES, default=ROLE_EMPLOYEE)
    can_manage_members = models.BooleanField(default=False)
    can_manage_profile = models.BooleanField(default=False)
    can_manage_records = models.BooleanField(default=True)
    can_manage_documents = models.BooleanField(default=True)
    can_manage_payroll = models.BooleanField(default=False)
    can_view_reports = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    notes = EncryptedTextField(blank=True)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="company_members_added",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "access_role", "user__username"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["user"]),
            models.Index(fields=["access_role"]),
            models.Index(fields=["is_active"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "user"],
                name="tracker_company_membership_unique_user",
            ),
        ]

    @classmethod
    def permission_defaults_for_role(cls, role):
        return cls.ROLE_PERMISSION_DEFAULTS.get(role, cls.ROLE_PERMISSION_DEFAULTS[cls.ROLE_EMPLOYEE]).copy()

    def apply_role_defaults(self):
        for field_name, value in self.permission_defaults_for_role(self.access_role).items():
            setattr(self, field_name, value)

    def has_permission(self, permission):
        if not self.is_active:
            return False
        if permission in (None, "can_view_company"):
            return True
        return bool(getattr(self, permission, False))

    def __str__(self):
        return f"{self.user} - {self.profile}"


class ProjectMember(models.Model):
    ROLE_CHOICES = [
        ("viewer", "Visualizador"),
        ("editor", "Editor"),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_memberships")
    role = models.CharField(max_length=12, choices=ROLE_CHOICES, default="viewer")
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_members_added",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["project", "user"], name="tracker_project_member_unique_user"),
        ]
        ordering = ["user__username"]

    def clean(self):
        if self.project.company_profile_id and not CompanyMembership.objects.filter(
            profile_id=self.project.company_profile_id,
            user_id=self.user_id,
            is_active=True,
        ).exists():
            raise ValidationError("Project members must be active company members.")
        if self.project.user_id and self.user_id == self.project.user_id:
            raise ValidationError("The project owner does not need a member record.")


class ProjectMembershipInvitation(models.Model):
    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_DECLINED = "declined"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_DECLINED, "Declined"),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="membership_invitations",
    )
    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_membership_invitations",
    )
    invited_identifier = EncryptedCharField(max_length=254)
    role = models.CharField(max_length=12, choices=ProjectMember.ROLE_CHOICES, default="viewer")
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_membership_invitations_sent",
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["project"]),
            models.Index(fields=["invited_user"]),
            models.Index(fields=["status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "invited_user"],
                condition=models.Q(status="pending"),
                name="tracker_project_unique_pending_invite",
            ),
        ]

    def clean(self):
        if not self.project.user_id or self.project.company_profile_id:
            raise ValidationError("Only personal projects can have personal invitations.")
        if self.invited_user_id == self.project.user_id:
            raise ValidationError("The project owner cannot be invited.")

    def accept(self, user):
        if self.invited_user_id != user.id:
            raise ValidationError("Only the invited user can respond to this invitation.")
        if self.status != self.STATUS_PENDING:
            return self.project.memberships.filter(user=self.invited_user).first()
        membership, _created = ProjectMember.objects.update_or_create(
            project=self.project,
            user=self.invited_user,
            defaults={"role": self.role, "added_by": self.invited_by},
        )
        self.status = self.STATUS_ACCEPTED
        self.responded_at = now()
        self.save(update_fields=["status", "responded_at"])
        return membership

    def decline(self, user):
        if self.invited_user_id != user.id:
            raise ValidationError("Only the invited user can respond to this invitation.")
        if self.status == self.STATUS_PENDING:
            self.status = self.STATUS_DECLINED
            self.responded_at = now()
            self.save(update_fields=["status", "responded_at"])


class CompanyMembershipInvitation(models.Model):
    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_DECLINED = "declined"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_DECLINED, "Declined"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="membership_invitations",
    )
    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_membership_invitations",
    )
    invited_identifier = EncryptedCharField(max_length=254)
    employee = models.ForeignKey(
        CompanyEmployee,
        on_delete=models.SET_NULL,
        related_name="access_invitations",
        null=True,
        blank=True,
    )
    access_role = models.CharField(max_length=24, choices=CompanyMembership.ROLE_CHOICES, default=CompanyMembership.ROLE_EMPLOYEE)
    can_manage_members = models.BooleanField(default=False)
    can_manage_profile = models.BooleanField(default=False)
    can_manage_records = models.BooleanField(default=True)
    can_manage_documents = models.BooleanField(default=True)
    can_manage_payroll = models.BooleanField(default=False)
    can_view_reports = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    create_employee_record = models.BooleanField(default=True)
    notes = EncryptedTextField(blank=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="company_membership_invitations_sent",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["invited_user"]),
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "invited_user"],
                condition=models.Q(status="pending"),
                name="tracker_company_membership_unique_pending_invite",
            ),
        ]

    def apply_role_defaults(self):
        for field_name, value in CompanyMembership.permission_defaults_for_role(self.access_role).items():
            setattr(self, field_name, value)

    def accept(self, user):
        if self.invited_user_id != user.id:
            raise ValidationError("Only the invited user can respond to this invitation.")
        if self.status != self.STATUS_PENDING:
            return self.profile.memberships.filter(user=self.invited_user).first()

        membership, _created = CompanyMembership.objects.update_or_create(
            profile=self.profile,
            user=self.invited_user,
            defaults={
                "employee": self.employee,
                "access_role": self.access_role,
                "can_manage_members": self.can_manage_members,
                "can_manage_profile": self.can_manage_profile,
                "can_manage_records": self.can_manage_records,
                "can_manage_documents": self.can_manage_documents,
                "can_manage_payroll": self.can_manage_payroll,
                "can_view_reports": self.can_view_reports,
                "is_active": self.is_active,
                "notes": self.notes,
                "added_by": self.invited_by,
            },
        )
        self.ensure_employee_link(membership)
        self.status = self.STATUS_ACCEPTED
        self.responded_at = now()
        self.save(update_fields=["status", "responded_at"])
        return membership

    def decline(self, user):
        if self.invited_user_id != user.id:
            raise ValidationError("Only the invited user can respond to this invitation.")
        if self.status == self.STATUS_PENDING:
            self.status = self.STATUS_DECLINED
            self.responded_at = now()
            self.save(update_fields=["status", "responded_at"])

    def ensure_employee_link(self, membership):
        if self.employee:
            if self.employee.user_id != membership.user_id:
                self.employee.user = membership.user
                self.employee.save(update_fields=["user"])
            return self.employee

        if not self.create_employee_record:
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

    def __str__(self):
        return f"{self.profile} invitation for {self.invited_user}"


class CompanyVehicle(models.Model):
    OWNERSHIP_CHOICES = [
        ("employee_private", "Viatura própria do funcionário"),
        ("company", "Viatura da empresa"),
        ("rental", "Viatura de aluguer"),
        ("other", "Outra"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="vehicles",
    )
    label = EncryptedCharField(max_length=160)
    plate = EncryptedCharField(max_length=24, blank=True)
    ownership = models.CharField(max_length=24, choices=OWNERSHIP_CHOICES, default="employee_private")
    default_rate_per_km = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["ownership"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return str(self.label)


class CompanyInfrastructure(models.Model):
    KIND_CHOICES = [
        ("office", "Escritório / consultório"),
        ("warehouse", "Armazém"),
        ("clinic", "Clínica"),
        ("parking", "Garagem / estacionamento"),
        ("equipment", "Equipamento"),
        ("software", "Software / SaaS"),
        ("other", "Outra"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="infrastructures",
    )
    label = EncryptedCharField(max_length=180)
    kind = models.CharField(max_length=24, choices=KIND_CHOICES, default="office")
    location = EncryptedCharField(max_length=220, blank=True)
    reference = EncryptedCharField(max_length=120, blank=True)
    monthly_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "label"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["kind"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return str(self.label)


class CompanyCounterparty(models.Model):
    KIND_CHOICES = [
        ("customer", "Cliente"),
        ("supplier", "Fornecedor"),
        ("both", "Cliente e fornecedor"),
        ("accountant", "Contabilista"),
        ("public_entity", "Entidade pública"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="counterparties",
    )
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    name = EncryptedCharField(max_length=180)
    nif = EncryptedCharField(max_length=16, blank=True)
    address = EncryptedTextField(blank=True)
    contact = EncryptedCharField(max_length=180, blank=True)
    email = EncryptedCharField(max_length=180, blank=True)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Company counterparties"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["kind"]),
        ]

    def __str__(self):
        return str(self.name)


company_document_storage = PrivateVercelBlobStorage(prefix="company_documents")


COMPANY_RECURRENCE_CHOICES = [
    ("none", "Não recorrente"),
    ("weekly", "Semanal"),
    ("monthly", "Mensal"),
    ("bimonthly", "Bimestral"),
    ("quarterly", "Trimestral"),
    ("semiannual", "Semestral"),
    ("yearly", "Anual"),
]


COMPANY_VAT_TREATMENT_CHOICES = [
    ("exempt_medical", "Isento - ato médico"),
    ("exempt", "Isento"),
    ("standard", "Taxa normal"),
    ("reduced", "Taxa reduzida"),
    ("not_subject", "Não sujeito"),
    ("reverse_charge", "Autoliquidação"),
]


COMPANY_SERVICE_KIND_CHOICES = [
    ("medical_act", "Ato médico"),
    ("consultation", "Consulta"),
    ("teleconsultation", "Teleconsulta"),
    ("clinical_contract", "Contrato com clínica"),
    ("training", "Formação"),
    ("independent_service", "Serviço independente / recibo verde"),
    ("rent", "Renda"),
    ("lease_start", "Início de arrendamento"),
    ("dividend_distribution", "Dividendos / lucros distribuídos"),
    ("representation", "Despesas de representação"),
    ("vehicle_expense", "Encargos com viatura"),
    ("undocumented_expense", "Despesa não documentada"),
    ("operational", "Operacional"),
    ("other", "Outro"),
]


def configured_company_service_kind_choices(options=None):
    """Return validated service choices while preserving the legal defaults as a fallback."""
    raw_options = options
    if raw_options in (None, "", []):
        raw_options = default_company_service_kind_options()
    if isinstance(raw_options, dict):
        raw_options = [
            {"code": code, "label": label}
            for code, label in raw_options.items()
        ]

    choices = []
    seen_codes = set()
    for option in raw_options if isinstance(raw_options, list) else []:
        if not isinstance(option, dict):
            continue
        code = str(option.get("code") or "").strip().lower()
        label = str(option.get("label") or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", code) or not label or code in seen_codes:
            continue
        choices.append((code, label[:80]))
        seen_codes.add(code)

    return choices or list(COMPANY_SERVICE_KIND_CHOICES)


class CompanySavedView(models.Model):
    TARGET_CHOICES = [
        ("expense_analysis", "Análise de despesas"),
        ("records", "Movimentos"),
    ]
    DATE_RANGE_CHOICES = [
        ("custom", "Personalizado"),
        ("current_month", "Mês atual"),
        ("last_30_days", "Últimos 30 dias"),
        ("current_quarter", "Trimestre atual"),
        ("current_year", "Ano atual"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="saved_views",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_saved_views",
    )
    name = models.CharField(max_length=120)
    target = models.CharField(max_length=32, choices=TARGET_CHOICES, default="expense_analysis")
    query_params = models.JSONField(default=dict, blank=True)
    date_range_mode = models.CharField(max_length=24, choices=DATE_RANGE_CHOICES, default="custom")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_default", "name"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "target", "name"], name="tracker_company_saved_view_unique_name"),
        ]
        indexes = [
            models.Index(fields=["profile", "target"]),
            models.Index(fields=["is_default"]),
        ]

    def __str__(self):
        return str(self.name)


class CompanyCostCenter(models.Model):
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="cost_centers")
    name = models.CharField(max_length=180)
    project = models.OneToOneField(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="cost_center")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "name"], name="tracker_company_cost_center_unique_name"),
        ]

    def __str__(self):
        return self.name


class CompanyExpenseCategoryRule(models.Model):
    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="expense_category_rules",
    )
    name = models.CharField(max_length=80)
    reference_code = models.CharField(max_length=32, blank=True)
    default_description = EncryptedCharField(max_length=220, blank=True)
    default_category = models.CharField(max_length=80, blank=True)
    default_counterparty = models.ForeignKey(CompanyCounterparty, on_delete=models.SET_NULL, null=True, blank=True, related_name="expense_category_rules")
    default_vat_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    default_withholding_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    default_payment_method = models.CharField(max_length=80, blank=True)
    default_service_kind = models.CharField(
        max_length=24,
        choices=COMPANY_SERVICE_KIND_CHOICES,
        default="operational",
    )
    default_cost_center = models.CharField(max_length=180, blank=True)
    default_project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="expense_category_rules")
    default_vat_treatment = models.CharField(
        max_length=24,
        choices=COMPANY_VAT_TREATMENT_CHOICES,
        default="standard",
    )
    requires_document = models.BooleanField(default=False)
    default_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "name"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "name"], name="tracker_company_expense_rule_unique_name"),
        ]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return self.name


class CompanyDocumentTag(models.Model):
    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="document_tags",
    )
    name = models.CharField(max_length=64)
    color = models.CharField(max_length=16, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "name"], name="tracker_company_document_tag_unique_name"),
        ]
        indexes = [
            models.Index(fields=["profile"]),
        ]

    def __str__(self):
        return self.name


class CompanyDocument(models.Model):
    WORKSPACE_CHOICES = [
        ("inbox", "Inbox"),
        ("accounting", "Contabilidade"),
        ("tax", "Fiscal"),
        ("hr", "RH"),
        ("banking", "Bancos"),
        ("archive", "Arquivo"),
    ]
    DOCUMENT_TYPE_CHOICES = [
        ("issued_invoice", "Fatura emitida"),
        ("received_invoice", "Fatura recebida"),
        ("receipt", "Recibo"),
        ("bank_statement", "Extrato bancário"),
        ("payroll", "Recibo/processamento salarial"),
        ("tax_proof", "Comprovativo fiscal"),
        ("registry", "Certidão/registo"),
        ("contract", "Contrato"),
        ("other", "Outro"),
    ]
    STATUS_CHOICES = [
        ("to_review", "Por rever"),
        ("validated", "Validado"),
        ("needs_fix", "Com pendências"),
    ]
    ACCOUNTING_STATUS_CHOICES = [
        ("to_review", "Por rever"),
        ("sent", "Enviado ao contabilista"),
        ("accepted", "Aceite"),
        ("rejected", "Recusado"),
        ("booked", "Contabilizado"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_documents_uploaded",
    )
    title = EncryptedCharField(max_length=180)
    file = models.FileField(
        upload_to="company_documents/%Y/%m/",
        storage=company_document_storage,
        null=True,
        blank=True,
    )
    source_url = models.URLField(max_length=2048, blank=True)
    document_type = models.CharField(max_length=24, choices=DOCUMENT_TYPE_CHOICES)
    category = models.CharField(max_length=80, blank=True)
    counterparty = models.ForeignKey(
        CompanyCounterparty,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
    )
    project = models.ForeignKey(
        "Project",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_documents",
    )
    issue_date = models.DateField(null=True, blank=True)
    period_month = models.DateField(null=True, blank=True)
    invoice_number = EncryptedCharField(max_length=80, blank=True)
    extracted_supplier_nif = EncryptedCharField(max_length=16, blank=True)
    extracted_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, default=None)
    extracted_base_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    extracted_vat_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    extracted_withholding_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    workspace = models.CharField(max_length=16, choices=WORKSPACE_CHOICES, default="inbox")
    tags = models.ManyToManyField(
        CompanyDocumentTag,
        blank=True,
        related_name="documents",
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="to_review")
    accounting_status = models.CharField(
        max_length=16,
        choices=ACCOUNTING_STATUS_CHOICES,
        default="to_review",
    )
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issue_date", "-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["document_type"]),
            models.Index(fields=["status"]),
            models.Index(fields=["accounting_status"]),
            models.Index(fields=["issue_date"]),
            models.Index(fields=["workspace"]),
        ]

    def __str__(self):
        return str(self.title)


class CompanyFinancialRecord(models.Model):
    RECORD_TYPE_CHOICES = [
        ("income", "Receita / recebimento"),
        ("expense", "Despesa / pagamento"),
        ("payroll", "Salário / remuneração"),
        ("tax", "Imposto / contribuição"),
        ("transfer", "Transferência"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("draft", "Rascunho"),
        ("issued", "Emitido"),
        ("sent", "Enviado"),
        ("unpaid", "Por pagar"),
        ("partial", "Parcialmente pago"),
        ("paid", "Pago"),
        ("overdue", "Vencido"),
        ("cancelled", "Anulado"),
    ]
    ACCOUNTING_STATUS_CHOICES = [
        ("to_review", "Por rever"),
        ("validated", "Validado"),
        ("sent", "Enviado ao contabilista"),
        ("booked", "Contabilizado"),
    ]
    VAT_TREATMENT_CHOICES = COMPANY_VAT_TREATMENT_CHOICES
    SERVICE_KIND_CHOICES = COMPANY_SERVICE_KIND_CHOICES

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="financial_records",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_financial_records_created",
    )
    record_type = models.CharField(max_length=16, choices=RECORD_TYPE_CHOICES)
    description = EncryptedCharField(max_length=220)
    counterparty = models.ForeignKey(
        CompanyCounterparty,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="financial_records",
    )
    counterparty_tax_id = EncryptedCharField(max_length=32, blank=True)
    issue_date = models.DateField(default=now)
    due_date = models.DateField(null=True, blank=True)
    payment_date = models.DateField(null=True, blank=True)
    amount_without_vat = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    withholding_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    category_rule = models.ForeignKey(
        CompanyExpenseCategoryRule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="financial_records",
    )
    category = models.CharField(max_length=80)
    cost_center = models.CharField(max_length=180, blank=True)
    service_kind = models.CharField(
        max_length=24,
        choices=SERVICE_KIND_CHOICES,
        default="other",
    )
    is_medical_act = models.BooleanField(default=False)
    vat_treatment = models.CharField(
        max_length=24,
        choices=VAT_TREATMENT_CHOICES,
        default="standard",
    )
    invoice_number = EncryptedCharField(max_length=80, blank=True)
    series = EncryptedCharField(max_length=40, blank=True)
    payment_method = models.CharField(max_length=80, blank=True)
    bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="financial_records",
    )
    balance_managed = models.BooleanField(default=False)
    balance_account = models.ForeignKey(
        CompanyBankAccount, on_delete=models.RESTRICT, null=True, blank=True,
        related_name="balance_managed_records",
    )
    balance_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    settlement_history = models.JSONField(default=list, blank=True)
    previously_settled_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    settlement_remaining = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    settlement_parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="settlement_movements",
    )
    settlement_index = models.PositiveIntegerField(null=True, blank=True)
    merged_into = models.ForeignKey(
        "self", on_delete=models.RESTRICT, null=True, blank=True, related_name="merged_records",
    )
    merged_original_payment_status = models.CharField(max_length=16, blank=True)
    merged_reversed_balance_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    merged_reversed_balance_account = models.ForeignKey(
        CompanyBankAccount, on_delete=models.RESTRICT, null=True, blank=True, related_name="merged_record_reversals",
    )
    merged_at = models.DateTimeField(null=True, blank=True)
    merged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="company_records_merged")
    payer_employee = models.ForeignKey(
        CompanyEmployee,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="out_of_pocket_expenses",
    )
    project = models.ForeignKey(
        "Project",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="financial_records",
    )
    document = models.ForeignKey(
        CompanyDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="financial_records",
    )
    payment_status = models.CharField(
        max_length=16,
        choices=PAYMENT_STATUS_CHOICES,
        default="unpaid",
    )
    accounting_status = models.CharField(
        max_length=16,
        choices=ACCOUNTING_STATUS_CHOICES,
        default="to_review",
    )
    notes = EncryptedTextField(blank=True)
    is_scheduled = models.BooleanField(default=False)
    scheduled_for = models.DateField(null=True, blank=True)
    recurrence = models.CharField(max_length=16, choices=COMPANY_RECURRENCE_CHOICES, default="none")
    recurrence_until = models.DateField(null=True, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    bank_reconciled_at = models.DateTimeField(null=True, blank=True)
    calculation_source = models.CharField(max_length=32, blank=True)
    calculation_source_id = models.PositiveIntegerField(null=True, blank=True)
    fiscal_breakdown = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issue_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["settlement_parent", "settlement_index"],
                condition=models.Q(settlement_parent__isnull=False),
                name="tracker_unique_settlement_movement",
            ),
        ]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["record_type"]),
            models.Index(fields=["payment_status"]),
            models.Index(fields=["accounting_status"]),
            models.Index(fields=["issue_date"]),
            models.Index(fields=["due_date"]),
            models.Index(fields=["is_scheduled", "payment_status"]),
            models.Index(fields=["bank_reconciled_at"]),
        ]

    def clean(self):
        if self.total_amount < 0:
            raise ValidationError("Total amount cannot be negative.")
        if self.amount_without_vat < 0 or self.vat_amount < 0 or self.withholding_amount < 0:
            raise ValidationError("Amounts cannot be negative.")
        if self.payer_employee_id:
            if self.profile_id and self.payer_employee.profile_id != self.profile_id:
                raise ValidationError("The employee must belong to this company.")
            if self.record_type != "expense" or self.payment_status != "paid":
                raise ValidationError("An employee-paid record must be a paid expense.")
            if self.bank_account_id or self.is_scheduled or self.recurrence != "none":
                raise ValidationError("An employee-paid expense cannot use a company account or be scheduled.")

    def __str__(self):
        return str(self.description)


class CompanyService(models.Model):
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="services")
    counterparty = models.ForeignKey(CompanyCounterparty, on_delete=models.RESTRICT, related_name="services")
    employee = models.ForeignKey("CompanyEmployee", on_delete=models.SET_NULL, null=True, blank=True, related_name="services")
    service_date = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-service_date", "-id"]


class CompanyServiceProcedure(models.Model):
    service = models.ForeignKey(CompanyService, on_delete=models.CASCADE, related_name="procedures")
    description = EncryptedCharField(max_length=220)
    patient_reference = EncryptedCharField(max_length=120, blank=True)
    expected_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)


class CompanyServiceInvoice(models.Model):
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="service_invoices")
    counterparty = models.ForeignKey(CompanyCounterparty, on_delete=models.RESTRICT, related_name="service_invoices")
    document = models.ForeignKey(CompanyDocument, on_delete=models.RESTRICT, null=True, blank=True, related_name="service_invoices")
    record = models.ForeignKey(CompanyFinancialRecord, on_delete=models.RESTRICT, null=True, blank=True, related_name="service_invoices")
    request_key = models.UUIDField()
    issue_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    reference = EncryptedCharField(max_length=180, blank=True)
    base_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    withholding_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "request_key"], name="company_service_invoice_request_unique"),
        ]


class CompanyServiceInvoiceItem(models.Model):
    invoice = models.ForeignKey(CompanyServiceInvoice, on_delete=models.CASCADE, related_name="items")
    procedure = models.ForeignKey(CompanyServiceProcedure, on_delete=models.RESTRICT, related_name="invoice_items")
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invoice", "procedure"], name="company_service_invoice_procedure_unique"),
            models.CheckConstraint(condition=models.Q(amount__isnull=True) | models.Q(amount__gt=0), name="company_service_invoice_item_positive"),
        ]


class CompanyServiceReceipt(models.Model):
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="service_receipts")
    service = models.ForeignKey(CompanyService, on_delete=models.RESTRICT, related_name="receipts")
    record = models.ForeignKey(CompanyFinancialRecord, on_delete=models.RESTRICT, related_name="service_receipts", null=True, blank=True)
    bank_account = models.ForeignKey(CompanyBankAccount, on_delete=models.RESTRICT, related_name="service_receipts", null=True, blank=True)
    request_key = models.UUIDField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_record = models.BooleanField(default=False)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    record_id_snapshot = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["service", "request_key"], name="company_service_receipt_request_unique"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="company_service_receipt_positive"),
        ]


class CompanyServiceAllocation(models.Model):
    receipt = models.ForeignKey(CompanyServiceReceipt, on_delete=models.CASCADE, related_name="allocations")
    procedure = models.ForeignKey(CompanyServiceProcedure, on_delete=models.RESTRICT, related_name="allocations")
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["receipt", "procedure"], name="company_service_allocation_unique"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="company_service_allocation_positive"),
        ]


class CompanyExpenseReimbursement(models.Model):
    request_key = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="expense_reimbursements")
    expense = models.ForeignKey(
        CompanyFinancialRecord, on_delete=models.RESTRICT, related_name="reimbursements",
    )
    payment_record = models.OneToOneField(
        CompanyFinancialRecord, on_delete=models.RESTRICT, related_name="employee_reimbursement",
    )
    bank_account = models.ForeignKey(
        CompanyBankAccount, on_delete=models.RESTRICT, related_name="expense_reimbursements",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="company_expense_reimbursements",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField()
    reference = EncryptedCharField(max_length=180, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="company_reimbursement_positive"),
        ]


class CompanyReimbursementCorrection(models.Model):
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="reimbursement_corrections")
    reimbursement = models.OneToOneField(
        CompanyExpenseReimbursement, on_delete=models.RESTRICT, related_name="correction",
    )
    payment_record = models.OneToOneField(
        CompanyFinancialRecord, on_delete=models.RESTRICT, related_name="reimbursement_correction",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
    )
    reason = EncryptedCharField(max_length=180)
    created_at = models.DateTimeField(auto_now_add=True)


class CompanyRecordAudit(models.Model):
    profile = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="record_audit")
    record_id = models.PositiveBigIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    actor_label = EncryptedCharField(max_length=150, blank=True)
    action = models.CharField(max_length=12)
    snapshot = EncryptedTextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["profile", "record_id"])]


class ProjectTax(models.Model):
    TAX_TYPE_CHOICES = [
        ("vat", "IVA"),
        ("withholding", "Retenção na fonte"),
        ("social_security", "Segurança Social"),
        ("other", "Outro imposto"),
    ]
    STATUS_CHOICES = [
        ("charged", "Cobrado / apurado"),
        ("paid", "Pago"),
        ("cancelled", "Anulado"),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="taxes")
    tax_type = models.CharField(max_length=20, choices=TAX_TYPE_CHOICES, default="other")
    description = EncryptedCharField(max_length=220)
    entity = EncryptedCharField(max_length=160, blank=True)
    base_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    rate = models.DecimalField(max_digits=7, decimal_places=4, default=Decimal("0.0000"))
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="charged")
    due_date = models.DateField(null=True, blank=True)
    paid_date = models.DateField(null=True, blank=True)
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_taxes",
    )
    source_transaction = models.ForeignKey(
        Transaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_tax_sources",
    )
    company_record = models.ForeignKey(
        "CompanyFinancialRecord",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_taxes",
    )
    source_company_record = models.ForeignKey(
        "CompanyFinancialRecord",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_tax_sources",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_taxes_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["project", "status"]),
            models.Index(fields=["project", "tax_type"]),
        ]

    def clean(self):
        if self.amount < 0:
            raise ValidationError("Tax amount cannot be negative.")
        if self.base_amount < 0 or self.rate < 0 or self.rate > 100:
            raise ValidationError("Tax base and rate must be valid non-negative values.")
        if self.status == "paid" and not self.paid_date:
            self.paid_date = now().date()
        if self.transaction_id and self.transaction.project_id != self.project_id:
            raise ValidationError("The transaction must belong to the same project.")
        if self.source_transaction_id and self.source_transaction.project_id != self.project_id:
            raise ValidationError("The source transaction must belong to the same project.")
        if self.company_record_id and self.company_record.project_id != self.project_id:
            raise ValidationError("The company record must belong to the same project.")
        if self.source_company_record_id and self.source_company_record.project_id != self.project_id:
            raise ValidationError("The source company record must belong to the same project.")


class CompanyBankStatementLine(models.Model):
    STATUS_CHOICES = [
        ("unmatched", "Por reconciliar"),
        ("matched", "Reconciliado"),
        ("ignored", "Ignorado"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="bank_statement_lines",
    )
    bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="statement_lines",
    )
    transaction_date = models.DateField()
    label = EncryptedCharField(max_length=220)
    reference = EncryptedCharField(max_length=120, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="unmatched")
    matched_record = models.ForeignKey(
        CompanyFinancialRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bank_statement_lines",
    )
    matched_settlement_index = models.PositiveIntegerField(null=True, blank=True)
    matched_at = models.DateTimeField(null=True, blank=True)
    import_fingerprint = models.CharField(max_length=64)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-transaction_date", "-imported_at"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "import_fingerprint"], name="tracker_company_statement_line_unique_import"),
            models.UniqueConstraint(
                fields=["matched_record", "matched_settlement_index"],
                condition=models.Q(matched_settlement_index__isnull=False),
                name="tracker_unique_matched_installment",
            ),
        ]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["status"]),
            models.Index(fields=["transaction_date"]),
            models.Index(fields=["matched_record"]),
        ]

    def __str__(self):
        return f"{self.transaction_date} {self.amount}"


class CompanyBankStatementAllocation(models.Model):
    line = models.ForeignKey(
        CompanyBankStatementLine,
        on_delete=models.CASCADE,
        related_name="allocations",
    )
    record = models.ForeignKey(
        CompanyFinancialRecord,
        on_delete=models.CASCADE,
        related_name="bank_statement_allocations",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["line", "record"],
                name="tracker_company_statement_allocation_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="tracker_company_statement_allocation_positive",
            ),
        ]


class PersonalBankStatementLine(models.Model):
    STATUS_CHOICES = [
        ("unmatched", "Por reconciliar"),
        ("matched", "Criado"),
        ("ignored", "Ignorado"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bank_statement_lines",
    )
    transaction_date = models.DateField()
    label = EncryptedCharField(max_length=220)
    reference = EncryptedCharField(max_length=120, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="unmatched")
    import_fingerprint = models.CharField(max_length=64)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-transaction_date", "-imported_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "import_fingerprint"],
                name="tracker_personal_statement_line_unique_import",
            ),
        ]


class PersonalBankStatementAllocation(models.Model):
    line = models.ForeignKey(
        PersonalBankStatementLine,
        on_delete=models.CASCADE,
        related_name="allocations",
    )
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.CASCADE,
        related_name="bank_statement_allocations",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["line", "transaction"],
                name="tracker_personal_statement_allocation_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="tracker_personal_statement_allocation_positive",
            ),
        ]


class CompanyMileageExpense(models.Model):
    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="mileage_expenses",
    )
    employee = models.ForeignKey(
        CompanyEmployee,
        on_delete=models.PROTECT,
        related_name="mileage_expenses",
    )
    vehicle = models.ForeignKey(
        CompanyVehicle,
        on_delete=models.PROTECT,
        related_name="mileage_expenses",
    )
    trip_date = models.DateField(default=now)
    origin = EncryptedCharField(max_length=160, blank=True)
    destination = EncryptedCharField(max_length=160, blank=True)
    purpose = EncryptedCharField(max_length=220)
    kilometers = models.DecimalField(max_digits=10, decimal_places=2)
    rate_per_km = models.DecimalField(max_digits=8, decimal_places=4)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mileage_expenses",
    )
    financial_record = models.ForeignKey(
        CompanyFinancialRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mileage_calculations",
    )
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-trip_date", "-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["employee"]),
            models.Index(fields=["vehicle"]),
            models.Index(fields=["trip_date"]),
        ]

    def __str__(self):
        return f"{self.employee} - {self.kilometers} km"


class CompanyPayrollCalculation(models.Model):
    PAYMENT_KIND_CHOICES = [
        ("salary", "Salário"),
        ("management", "Remuneração de gerência"),
        ("bonus", "Prémio / remuneração variável"),
        ("service", "Outro pagamento/remuneração"),
    ]
    OVERTIME_POLICY_CHOICES = [
        ("base_only", "Apenas valor base"),
        ("all_hours", "Todas as horas suplementares"),
        ("capped", "Horas suplementares até ao limite"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="payroll_calculations",
    )
    employee = models.ForeignKey(
        CompanyEmployee,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payroll_calculations",
    )
    payment_kind = models.CharField(max_length=16, choices=PAYMENT_KIND_CHOICES, default="salary")
    period_month = models.DateField()
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2)
    taxable_allowances = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    non_taxable_allowances = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    overtime_policy = models.CharField(max_length=16, choices=OVERTIME_POLICY_CHOICES, default="base_only")
    overtime_cap_minutes = models.PositiveIntegerField(null=True, blank=True)
    overtime_minutes_paid = models.PositiveIntegerField(default=0)
    overtime_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    employee_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    employer_social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    withholding_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    subject_to_social_security = models.BooleanField(default=True)
    employee_social_security_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    employer_social_security_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    withholding_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_payment_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_company_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    due_date = models.DateField(null=True, blank=True)
    bank_account = models.ForeignKey(
        CompanyBankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payroll_calculations",
    )
    net_payment_record = models.ForeignKey(
        CompanyFinancialRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payroll_net_sources",
    )
    social_security_record = models.ForeignKey(
        CompanyFinancialRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payroll_social_security_sources",
    )
    withholding_record = models.ForeignKey(
        CompanyFinancialRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payroll_withholding_sources",
    )
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_month", "-created_at"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["payment_kind"]),
            models.Index(fields=["period_month"]),
        ]

    def __str__(self):
        return f"{self.get_payment_kind_display()} {self.period_month:%m/%Y}"


class CompanyTimeEntrySettlement(models.Model):
    time_entry = models.ForeignKey(
        CompanyTimeEntry,
        on_delete=models.PROTECT,
        related_name="settlements",
    )
    payroll_calculation = models.ForeignKey(
        CompanyPayrollCalculation,
        on_delete=models.PROTECT,
        related_name="time_entry_settlements",
    )
    minutes = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    breakdown = models.JSONField(default=list)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_time_settlements_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["time_entry"]),
            models.Index(fields=["payroll_calculation"]),
        ]

    def __str__(self):
        return f"{self.time_entry} · {self.minutes} min"


class CompanyTaxObligation(models.Model):
    TYPE_CHOICES = [
        ("vat", "IVA"),
        ("irc", "IRC"),
        ("withholding", "Retenções na fonte"),
        ("ies", "IES"),
        ("dmr", "DMR"),
        ("social_security", "Segurança Social"),
        ("invoice_communication", "Comunicação de faturas"),
        ("rcbe", "RCBE"),
        ("stamp_duty", "Imposto do Selo"),
        ("imi_iuc", "IMI/IUC"),
        ("other", "Outra"),
    ]
    RESPONSIBLE_CHOICES = [
        ("owner", "Eu"),
        ("accountant", "Contabilista"),
        ("shared", "Partilhado"),
    ]
    STATUS_CHOICES = [
        ("pending", "Pendente"),
        ("preparing", "Em preparação"),
        ("submitted", "Submetido"),
        ("paid", "Pago"),
        ("late", "Atrasado"),
        ("not_applicable", "Não aplicável"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="tax_obligations",
    )
    obligation_type = models.CharField(max_length=28, choices=TYPE_CHOICES)
    title = EncryptedCharField(max_length=180)
    calculation_key = models.CharField(max_length=120, blank=True, db_index=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    due_date = models.DateField()
    responsible = models.CharField(max_length=16, choices=RESPONSIBLE_CHOICES, default="accountant")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    estimated_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    final_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_entity = models.CharField(max_length=120, blank=True)
    responsible_party = models.CharField(max_length=160, blank=True)
    calculation_basis = EncryptedTextField(blank=True)
    legal_reference = EncryptedCharField(max_length=220, blank=True)
    associated_document = models.ForeignKey(
        CompanyDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tax_obligations",
    )
    alert_days_before = models.PositiveSmallIntegerField(default=7)
    recurrence = models.CharField(max_length=16, choices=COMPANY_RECURRENCE_CHOICES, default="none")
    recurrence_until = models.DateField(null=True, blank=True)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "status"]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["obligation_type"]),
            models.Index(fields=["status"]),
            models.Index(fields=["due_date"]),
        ]

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if self.pk and (update_fields is None or "due_date" in update_fields):
            db = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            with transaction.atomic(using=db):
                previous = type(self).objects.using(db).select_for_update().filter(pk=self.pk).values_list("due_date", flat=True).first()
                super().save(*args, **kwargs)
                if previous is not None and previous != self.due_date:
                    self.alert_dismissals.using(db).all().delete()
            return
        super().save(*args, **kwargs)

    @property
    def is_overdue(self):
        return self.status in {"pending", "preparing"} and self.due_date < now().date()

    def __str__(self):
        return str(self.title)


class CompanyObligationAlertDismissal(models.Model):
    obligation = models.ForeignKey(CompanyTaxObligation, on_delete=models.CASCADE, related_name="alert_dismissals")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dismissed_obligation_alerts")
    due_date = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["obligation", "user"], name="tracker_obligation_alert_dismissal_unique"),
        ]


class CompanyActivity(models.Model):
    ACTIVITY_TYPE_CHOICES = [
        ("todo", "Tarefa"),
        ("review", "Rever"),
        ("upload_document", "Anexar documento"),
        ("pay", "Pagar"),
        ("reconcile", "Reconciliar"),
    ]
    TARGET_TYPE_CHOICES = [
        ("record", "Movimento"),
        ("document", "Documento"),
        ("obligation", "Obrigação fiscal"),
        ("statement_line", "Linha bancária"),
    ]
    STATUS_CHOICES = [
        ("open", "Aberta"),
        ("done", "Concluída"),
        ("cancelled", "Cancelada"),
    ]

    profile = models.ForeignKey(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="activities",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_activities",
    )
    activity_type = models.CharField(max_length=24, choices=ACTIVITY_TYPE_CHOICES, default="todo")
    target_type = models.CharField(max_length=24, choices=TARGET_TYPE_CHOICES)
    target_id = models.PositiveIntegerField()
    summary = EncryptedCharField(max_length=220)
    due_date = models.DateField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="open")
    dedupe_key = models.CharField(max_length=120)
    notes = EncryptedTextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "due_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "dedupe_key"], name="tracker_company_activity_unique_dedupe"),
        ]
        indexes = [
            models.Index(fields=["profile"]),
            models.Index(fields=["status"]),
            models.Index(fields=["due_date"]),
            models.Index(fields=["target_type", "target_id"]),
        ]

    def __str__(self):
        return str(self.summary)
