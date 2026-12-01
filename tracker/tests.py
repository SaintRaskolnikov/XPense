from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
import os
import tempfile
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.db.utils import ProgrammingError
from django.urls import reverse
from django.utils.timezone import now
from openpyxl import load_workbook

from tracker.models import (
    CompanyBankAccount,
    CompanyBankStatementLine,
    CompanyActivity,
    CompanyCounterparty,
    CompanyCostCenter,
    CompanyDocument,
    CompanyDocumentTag,
    CompanyEmployee,
    CompanyExpenseCategoryRule,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyMileageExpense,
    CompanyMembership,
    CompanyMembershipInvitation,
    CompanyPayrollCalculation,
    CompanyProfile,
    CompanySavedView,
    CompanyTaxObligation,
    CompanyVehicle,
    Contribution,
    Goals,
    PersonalInvestment,
    Subscription,
    TeamExpenseAlert,
    TeamSettlement,
    Transaction,
)
from tracker.company_qr import parse_portuguese_fiscal_qr
from tracker.investments import investment_projection
from tracker.views import build_member_relations_for_user, build_team_debt_snapshot
from XPense.storage import PrivateVercelBlobStorage
from user.models import CustomUser, Team


class PrivateVercelBlobStorageTests(TestCase):
    @patch.dict(os.environ, {
        "BLOB_READ_WRITE_TOKEN": "test-token",
        "VERCEL_BLOB_READ_WRITE_TOKEN": "",
    })
    def test_save_uses_private_blob_access(self):
        storage = PrivateVercelBlobStorage(prefix="company_documents")

        with patch("vercel.blob.put") as blob_put:
            blob_put.return_value = SimpleNamespace(pathname="company_documents/test.pdf")

            saved_name = storage._save("test.pdf", ContentFile(b"private file"))

        self.assertEqual(saved_name, "company_documents/test.pdf")
        _, body = blob_put.call_args.args
        self.assertEqual(body, b"private file")
        self.assertEqual(blob_put.call_args.kwargs["access"], "private")
        self.assertEqual(blob_put.call_args.kwargs["token"], "test-token")

    @patch.dict(os.environ, {
        "BLOB_READ_WRITE_TOKEN": "test-token",
        "VERCEL_BLOB_READ_WRITE_TOKEN": "",
    })
    def test_open_reads_private_blob(self):
        storage = PrivateVercelBlobStorage(prefix="company_documents")

        with patch("vercel.blob.get") as blob_get:
            blob_get.return_value = SimpleNamespace(content=b"private file")

            opened = storage.open("test.pdf", "rb")

        self.assertEqual(opened.read(), b"private file")
        self.assertEqual(blob_get.call_args.kwargs["access"], "private")
        self.assertEqual(blob_get.call_args.kwargs["token"], "test-token")


class TrackerAccessControlTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="StrongPass123!",
        )
        self.other = CustomUser.objects.create_user(
            username="other",
            email="other@example.com",
            password="StrongPass123!",
        )
        self.team = Team.objects.create(
            name="Owners",
            description="Owner team",
            creator=self.owner,
        )
        self.team.users.add(self.owner)

    def test_user_cannot_delete_another_users_transaction(self):
        transaction = Transaction.objects.create(
            user=self.owner,
            description="Private expense",
            amount=Decimal("12.50"),
            category="food",
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("tracker:delete_transaction", args=[transaction.transaction_hash])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Transaction.objects.filter(pk=transaction.pk).exists())

    def test_user_cannot_delete_another_users_goal(self):
        goal = Goals.objects.create(
            user=self.owner,
            name="Private goal",
            category="food",
            target_amount=Decimal("100.00"),
            current_amount=Decimal("10.00"),
            target_date=date(2030, 1, 1),
        )

        self.client.force_login(self.other)
        response = self.client.post(reverse("tracker:delete_goal", args=[goal.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Goals.objects.filter(pk=goal.pk).exists())

    def test_user_cannot_delete_another_users_subscription(self):
        subscription = Subscription.objects.create(
            user=self.owner,
            name="Private subscription",
            category="utilities",
            amount=Decimal("9.99"),
            periodicity="monthly",
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("tracker:delete_subscription", args=[subscription.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Subscription.objects.filter(pk=subscription.pk).exists())

    def test_user_cannot_access_another_users_investment(self):
        investment = PersonalInvestment.objects.create(
            user=self.owner,
            name="Private plan",
            investment_type="term_deposit",
            entity="Private bank",
            initial_amount=Decimal("100.00"),
            current_value=Decimal("100.00"),
            start_date=date(2026, 1, 1),
        )

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("tracker:edit_investment", args=[investment.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("tracker:delete_investment", args=[investment.pk])).status_code, 404)
        self.assertTrue(PersonalInvestment.objects.filter(pk=investment.pk).exists())

    def test_investment_projection_applies_compounding_fees_and_tax(self):
        investment = PersonalInvestment(
            user=self.owner,
            name="Projection",
            investment_type="term_deposit",
            entity="Bank",
            initial_amount=Decimal("1000.00"),
            current_value=Decimal("1000.00"),
            start_date=date(2026, 1, 1),
            end_date=date(2027, 1, 1),
            annual_interest_rate=Decimal("10.0000"),
            annual_fee_rate=Decimal("1.0000"),
            estimated_tax_rate=Decimal("28.0000"),
            interest_compounds=True,
            compounding_frequency="annually",
        )

        projection = investment_projection(investment, as_of=date(2026, 1, 1))

        self.assertEqual(projection["grossInterest"], "100.00")
        self.assertEqual(projection["estimatedFees"], "10.00")
        self.assertEqual(projection["estimatedTax"], "25.20")
        self.assertEqual(projection["netInterest"], "64.80")
        self.assertEqual(projection["projectedValue"], "1064.80")

    def test_user_cannot_exclude_another_users_contribution(self):
        transaction = Transaction.objects.create(
            user=self.owner,
            description="Team expense",
            amount=Decimal("40.00"),
            category="food",
            team=self.team,
        )
        contribution = Contribution.objects.create(
            transaction=transaction,
            user=self.owner,
            amount=Decimal("40.00"),
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("tracker:exclude_contribution", args=[contribution.pk])
        )

        self.assertEqual(response.status_code, 404)
        contribution.refresh_from_db()
        self.assertFalse(contribution.excluded)

    def test_user_cannot_list_members_for_team_they_do_not_belong_to(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("tracker:get_team_members", args=[self.team.pk]))

        self.assertEqual(response.status_code, 404)

    def test_delete_transaction_falls_back_when_alert_table_missing(self):
        transaction = Transaction.objects.create(
            user=self.owner,
            description="Shared expense",
            amount=Decimal("18.00"),
            category="food",
            team=self.team,
        )
        Contribution.objects.create(
            transaction=transaction,
            user=self.owner,
            amount=Decimal("18.00"),
            paid=True,
        )

        self.client.force_login(self.owner)
        with patch(
            "tracker.views.Transaction.delete",
            side_effect=ProgrammingError('relation "tracker_teamexpensealert" does not exist'),
        ), patch("tracker.views.model_table_exists", return_value=False):
            response = self.client.post(
                reverse("tracker:delete_transaction", args=[transaction.transaction_hash])
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Transaction.objects.filter(pk=transaction.pk).exists())
        self.assertEqual(Contribution.objects.filter(transaction_id=transaction.id).count(), 0)


class TrackerTemplateRenderTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="uiuser",
            email="uiuser@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.team = Team.objects.create(
            name="UI Team",
            description="Render team",
            creator=self.user,
        )
        self.team.users.add(self.user)
        self.transaction = Transaction.objects.create(
            user=self.user,
            description="Coffee",
            amount=Decimal("3.50"),
            category="food",
        )
        self.team_transaction = Transaction.objects.create(
            user=self.user,
            description="Dinner",
            amount=Decimal("24.00"),
            category="food",
            team=self.team,
        )
        self.subscription = Subscription.objects.create(
            user=self.user,
            name="Music",
            category="entertainment",
            amount=Decimal("9.99"),
            periodicity="monthly",
        )
        self.goal = Goals.objects.create(
            user=self.user,
            name="Save",
            category="savings",
            target_amount=Decimal("100.00"),
            current_amount=Decimal("10.00"),
            target_date=date(2030, 1, 1),
        )
        self.investment = PersonalInvestment.objects.create(
            user=self.user,
            name="Render plan",
            investment_type="term_deposit",
            entity="Render bank",
            initial_amount=Decimal("1000.00"),
            current_value=Decimal("1020.00"),
            start_date=date(2026, 1, 1),
            annual_interest_rate=Decimal("2.0000"),
        )
        Contribution.objects.create(
            transaction=self.team_transaction,
            user=self.user,
            amount=Decimal("24.00"),
        )
        self.company = CompanyProfile.objects.create(
            owner=self.user,
            display_name="Clinica XPTO",
            nipc="509999999",
            cae="86210",
            medical_activity=True,
            vat_exempt=True,
            vat_periodicity="exempt",
        )
        self.company_member_user = CustomUser.objects.create_user(
            username="companymember",
            email="companymember@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.bank_account = CompanyBankAccount.objects.create(
            profile=self.company,
            label="Conta principal",
            current_balance=Decimal("2500.00"),
            is_default=True,
        )
        self.customer = CompanyCounterparty.objects.create(
            profile=self.company,
            kind="customer",
            name="Cliente A",
            nif="123456789",
        )
        self.document = CompanyDocument.objects.create(
            profile=self.company,
            uploaded_by=self.user,
            title="Fatura fornecedor",
            document_type="received_invoice",
            issue_date=date(2026, 6, 1),
            extracted_total=Decimal("123.00"),
        )
        self.employee = CompanyEmployee.objects.create(
            profile=self.company,
            name="Dra Render",
            nif="123456789",
            niss="12345678901",
            role="manager",
            default_gross_salary=Decimal("1200.00"),
        )
        self.company_membership = CompanyMembership.objects.create(
            profile=self.company,
            user=self.company_member_user,
            employee=self.employee,
            access_role=CompanyMembership.ROLE_EMPLOYEE,
            can_manage_records=True,
            can_manage_documents=True,
            added_by=self.user,
        )
        self.vehicle = CompanyVehicle.objects.create(
            profile=self.company,
            label="Viatura render",
            plate="00-AA-00",
            ownership="employee_private",
        )
        self.record = CompanyFinancialRecord.objects.create(
            profile=self.company,
            created_by=self.user,
            record_type="income",
            description="Consulta",
            counterparty=self.customer,
            issue_date=date(2026, 6, 2),
            amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            category="Servicos medicos",
            is_medical_act=True,
            vat_treatment="exempt_medical",
            payment_status="unpaid",
            bank_account=self.bank_account,
        )
        self.obligation = CompanyTaxObligation.objects.create(
            profile=self.company,
            obligation_type="dmr",
            title="DMR Junho",
            due_date=date(2026, 7, 10),
            estimated_amount=Decimal("0.00"),
        )
        self.category_rule = CompanyExpenseCategoryRule.objects.create(
            profile=self.company,
            name="Seguros",
            default_service_kind="operational",
            default_cost_center="Administrativo",
        )
        self.client.force_login(self.user)

    def test_tracker_pages_render(self):
        urls = [
            reverse("tracker:dashboard"),
            reverse("tracker:add_transaction"),
            reverse("tracker:edit_transaction", args=[self.transaction.transaction_hash]),
            reverse("tracker:delete_transaction", args=[self.transaction.transaction_hash]),
            reverse("tracker:add_contribution", args=[self.team_transaction.transaction_hash]),
            reverse("tracker:goals_progress"),
            reverse("tracker:create_goal"),
            reverse("tracker:edit_goal", args=[self.goal.pk]),
            reverse("tracker:delete_goal", args=[self.goal.pk]),
            reverse("tracker:create_subscription"),
            reverse("tracker:edit_subscription", args=[self.subscription.pk]),
            reverse("tracker:delete_subscription", args=[self.subscription.pk]),
            reverse("tracker:user_subscriptions"),
            reverse("tracker:investments"),
            reverse("tracker:add_investment"),
            reverse("tracker:edit_investment", args=[self.investment.pk]),
            reverse("tracker:delete_investment", args=[self.investment.pk]),
            reverse("tracker:integrated_position"),
            reverse("tracker:team_details", args=[self.team.team_code]),
            reverse("tracker:notifications_center"),
            reverse("tracker:company_dashboard"),
            reverse("tracker:company_setup"),
            reverse("tracker:company_bank_accounts"),
            reverse("tracker:company_add_bank_account"),
            reverse("tracker:company_bank_account_detail", args=[self.bank_account.pk]),
            reverse("tracker:company_edit_bank_account", args=[self.bank_account.pk]),
            reverse("tracker:company_counterparties"),
            reverse("tracker:company_add_counterparty"),
            reverse("tracker:company_counterparty_detail", args=[self.customer.pk]),
            reverse("tracker:company_edit_counterparty", args=[self.customer.pk]),
            reverse("tracker:company_documents"),
            reverse("tracker:company_add_document"),
            reverse("tracker:company_document_detail", args=[self.document.pk]),
            reverse("tracker:company_edit_document", args=[self.document.pk]),
            reverse("tracker:company_records"),
            reverse("tracker:company_add_financial_record"),
            reverse("tracker:company_scan_receipt"),
            reverse("tracker:company_record_detail", args=[self.record.pk]),
            reverse("tracker:company_edit_financial_record", args=[self.record.pk]),
            reverse("tracker:company_expense_analysis"),
            reverse("tracker:company_expense_category_rules"),
            reverse("tracker:company_add_expense_category_rule"),
            reverse("tracker:company_edit_expense_category_rule", args=[self.category_rule.pk]),
            reverse("tracker:company_bank_reconciliation"),
            reverse("tracker:company_activities"),
            reverse("tracker:company_add_tax_obligation"),
            reverse("tracker:company_edit_tax_obligation", args=[self.obligation.pk]),
            reverse("tracker:company_fiscal_settings"),
            reverse("tracker:company_members"),
            reverse("tracker:company_add_member"),
            reverse("tracker:company_member_detail", args=[self.company_membership.pk]),
            reverse("tracker:company_edit_member", args=[self.company_membership.pk]),
            reverse("tracker:company_employees"),
            reverse("tracker:company_add_employee"),
            reverse("tracker:company_employee_detail", args=[self.employee.pk]),
            reverse("tracker:company_edit_employee", args=[self.employee.pk]),
            reverse("tracker:company_vehicles"),
            reverse("tracker:company_add_vehicle"),
            reverse("tracker:company_vehicle_detail", args=[self.vehicle.pk]),
            reverse("tracker:company_edit_vehicle", args=[self.vehicle.pk]),
            reverse("tracker:company_mileage_calculator"),
            reverse("tracker:company_payroll_calculator"),
            reverse("tracker:company_scheduled_transactions"),
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_selected_personal_export_accepts_query_dates(self):
        selected_transaction = Transaction.objects.create(
            user=self.user,
            description="Selected meal",
            amount=Decimal("14.00"),
            category="food",
            transaction_type="expense",
        )
        outside_transaction = Transaction.objects.create(
            user=self.user,
            description="Outside selected range",
            amount=Decimal("99.00"),
            category="food",
            transaction_type="expense",
        )
        Transaction.objects.filter(pk=selected_transaction.pk).update(
            date=now().replace(year=2026, month=7, day=10),
        )
        Transaction.objects.filter(pk=outside_transaction.pk).update(
            date=now().replace(year=2026, month=8, day=10),
        )

        response = self.client.get(
            reverse("tracker:export_transactions", args=["selected"]),
            data={"start": "2026-07-01", "end": "2026-07-31"},
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        rows = list(workbook.active.iter_rows(values_only=True))
        descriptions = [row[0] for row in rows[1:]]
        self.assertIn("Selected meal", descriptions)
        self.assertNotIn("Outside selected range", descriptions)


class CompanyProfileFlowTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="companyuser",
            email="company@example.com",
            password="StrongPass123!",
            language="pt",
        )
        self.other = CustomUser.objects.create_user(
            username="othercompany",
            email="othercompany@example.com",
            password="StrongPass123!",
            language="pt",
        )
        self.client.force_login(self.user)

    def create_company_fixture(self):
        profile = CompanyProfile.objects.create(
            owner=self.user,
            display_name="Medica Unipessoal Lda",
            nipc="509999999",
            cae="86210",
            legal_form="unipessoal_por_quotas",
            medical_activity=True,
            vat_exempt=True,
            vat_periodicity="exempt",
        )
        bank_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Banco",
            current_balance=Decimal("1000.00"),
        )
        customer = CompanyCounterparty.objects.create(
            profile=profile,
            kind="customer",
            name="Clinica Cliente",
        )
        document = CompanyDocument.objects.create(
            profile=profile,
            uploaded_by=self.user,
            title="Recibo",
            document_type="receipt",
            issue_date=date(2026, 6, 4),
            extracted_total=Decimal("100.00"),
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="income",
            description="Ato medico",
            counterparty=customer,
            issue_date=date(2026, 6, 4),
            amount_without_vat=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            category="Consultas",
            is_medical_act=True,
            vat_treatment="exempt_medical",
            payment_status="paid",
            bank_account=bank_account,
            document=document,
        )
        CompanyFiscalSettings.objects.create(
            profile=profile,
            mileage_rate_per_km=Decimal("0.3600"),
            employee_social_security_rate=Decimal("11.00"),
            employer_social_security_rate=Decimal("23.75"),
            default_irs_withholding_rate=Decimal("10.00"),
        )
        CompanyEmployee.objects.create(
            profile=profile,
            name="Dra Medica",
            nif="123456789",
            niss="12345678901",
            role="manager",
            default_gross_salary=Decimal("1000.00"),
        )
        CompanyVehicle.objects.create(
            profile=profile,
            label="Viatura propria",
            plate="00-AA-00",
            ownership="employee_private",
        )
        return profile

    def test_company_dashboard_redirects_to_user_profile_without_company(self):
        response = self.client.get(reverse("tracker:company_dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("user:edit_profile"), response["Location"])

    def test_company_setup_creates_profile(self):
        response = self.client.post(
            reverse("tracker:company_setup"),
            data={
                "display_name": "Empresa Medica Lda",
                "nipc": "509111222",
                "headquarters": "Lisboa",
                "cae": "86210",
                "legal_form": "sociedade_por_quotas",
                "incorporation_date": "2026-01-01",
                "ibans": "PT50000000000000000000000",
                "irc_regime": "Regime geral",
                "vat_periodicity": "quarterly",
                "vat_exempt": "on",
                "vat_exemption_reason": "Servicos medicos isentos",
                "medical_activity": "on",
                "accountant_name": "Contabilista",
                "accountant_contact": "contabilista@example.com",
                "accountant_nif": "123456789",
                "monthly_document_status": "collecting",
                "partners_management": "Socio gerente",
                "certificates": "Certidao permanente",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(CompanyProfile.objects.filter(owner=self.user).count(), 1)

    def test_user_profile_creates_an_additional_company(self):
        first = self.create_company_fixture()
        response = self.client.post(reverse("tracker:company_create"), {
            "display_name": "Second company",
            "legal_form": "sociedade_por_quotas",
            "irc_regime": "Regime geral",
            "vat_periodicity": "quarterly",
            "monthly_document_status": "not_started",
        })
        self.assertRedirects(response, reverse("tracker:company_dashboard"))
        second = CompanyProfile.objects.exclude(pk=first.pk).get(owner=self.user)
        self.assertEqual(second.display_name, "Second company")
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(self.client.session["active_company_id"], second.pk)
        first.refresh_from_db()
        self.assertEqual(first.display_name, "Medica Unipessoal Lda")

    def test_company_dashboard_renders_financial_context(self):
        self.create_company_fixture()

        response = self.client.get(reverse("tracker:company_dashboard"), data={"year": 2026, "month": 6})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Medica Unipessoal Lda")
        self.assertContains(response, "Cashflow previsto")
        self.assertContains(response, "Ato medico")
        self.assertNotContains(response, "xp-company-tabs")

    def test_company_profile_form_hides_deprecated_fields(self):
        self.create_company_fixture()

        response = self.client.get(reverse("tracker:company_setup"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "IBANs")
        self.assertNotContains(response, "Atividade médica")

    def test_company_member_invitation_must_be_accepted_before_access_is_created(self):
        profile = self.create_company_fixture()

        response = self.client.post(
            reverse("tracker:company_add_member"),
            data={
                "user_identifier": self.other.username,
                "access_role": CompanyMembership.ROLE_EMPLOYEE,
                "can_manage_records": "on",
                "can_manage_documents": "on",
                "is_active": "on",
                "create_employee_record": "on",
                "notes": "Equipa operacional",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CompanyMembership.objects.filter(profile=profile, user=self.other).exists())

        invitation = CompanyMembershipInvitation.objects.get(profile=profile, invited_user=self.other)
        self.assertEqual(invitation.status, CompanyMembershipInvitation.STATUS_PENDING)
        self.client.force_login(self.other)
        invitation.accept(self.other)

        membership = CompanyMembership.objects.get(profile=profile, user=self.other)
        self.assertEqual(membership.access_role, CompanyMembership.ROLE_EMPLOYEE)
        self.assertTrue(membership.can_manage_records)
        self.assertTrue(membership.can_manage_documents)
        self.assertIsNotNone(membership.employee)
        self.assertEqual(membership.employee.user, self.other)
        self.assertTrue(profile.employees.filter(user=self.other).exists())
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, CompanyMembershipInvitation.STATUS_ACCEPTED)

    def test_company_member_access_and_permissions_are_enforced(self):
        profile = self.create_company_fixture()
        membership = CompanyMembership.objects.create(
            profile=profile,
            user=self.other,
            access_role=CompanyMembership.ROLE_EMPLOYEE,
            can_manage_records=False,
            can_manage_documents=True,
            can_view_reports=False,
        )
        self.client.force_login(self.other)

        dashboard = self.client.get(reverse("tracker:company_dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, "Medica Unipessoal Lda")

        denied_record_form = self.client.get(reverse("tracker:company_add_financial_record"))
        self.assertEqual(denied_record_form.status_code, 302)
        self.assertIn(reverse("tracker:company_dashboard"), denied_record_form["Location"])

        denied_report = self.client.get(reverse("tracker:company_expense_analysis"))
        self.assertEqual(denied_report.status_code, 302)
        self.assertIn(reverse("tracker:company_dashboard"), denied_report["Location"])

        membership.can_manage_records = True
        membership.can_view_reports = True
        membership.save(update_fields=["can_manage_records", "can_view_reports"])

        allowed_record_form = self.client.get(reverse("tracker:company_add_financial_record"))
        self.assertEqual(allowed_record_form.status_code, 200)

        allowed_report = self.client.get(reverse("tracker:company_expense_analysis"))
        self.assertEqual(allowed_report.status_code, 200)

    def test_inactive_company_member_is_sent_to_setup(self):
        profile = self.create_company_fixture()
        CompanyMembership.objects.create(
            profile=profile,
            user=self.other,
            access_role=CompanyMembership.ROLE_EMPLOYEE,
            is_active=False,
        )
        self.client.force_login(self.other)

        response = self.client.get(reverse("tracker:company_dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("user:edit_profile"), response["Location"])

    def test_company_member_without_member_permission_cannot_manage_users(self):
        profile = self.create_company_fixture()
        CompanyMembership.objects.create(
            profile=profile,
            user=self.other,
            access_role=CompanyMembership.ROLE_EMPLOYEE,
            can_manage_records=True,
            can_manage_members=False,
        )
        self.client.force_login(self.other)

        response = self.client.post(
            reverse("tracker:company_add_member"),
            data={
                "user_identifier": self.user.username,
                "access_role": CompanyMembership.ROLE_VIEWER,
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(profile.memberships.filter(user=self.user).exists())

    def test_company_records_list_links_to_detail(self):
        profile = self.create_company_fixture()
        record = profile.financial_records.get(category="Consultas")

        response = self.client.get(reverse("tracker:company_records"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ato medico")
        self.assertContains(response, reverse("tracker:company_record_detail", args=[record.pk]))

    def test_company_records_can_be_filtered_by_expense_type_fields(self):
        profile = self.create_company_fixture()
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Seguro profissional",
            issue_date=date(2026, 6, 12),
            amount_without_vat=Decimal("240.00"),
            total_amount=Decimal("240.00"),
            category="Seguros",
            cost_center="Administrativo",
            service_kind="operational",
            payment_status="paid",
        )

        response = self.client.get(
            reverse("tracker:company_records"),
            data={
                "record_type": "expense",
                "category": "Seguros",
                "cost_center": "Administrativo",
                "service_kind": "operational",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Seguro profissional")
        self.assertNotContains(response, "Ato medico")

    def test_company_expense_analysis_filters_and_exclusions(self):
        profile = self.create_company_fixture()
        supplier = CompanyCounterparty.objects.create(
            profile=profile,
            kind="supplier",
            name="Seguradora",
        )
        selected_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Seguro profissional",
            counterparty=supplier,
            issue_date=date(2026, 6, 12),
            amount_without_vat=Decimal("240.00"),
            total_amount=Decimal("240.00"),
            category="Seguros",
            cost_center="Administrativo",
            service_kind="operational",
            payment_status="paid",
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Material clinico",
            issue_date=date(2026, 6, 13),
            amount_without_vat=Decimal("60.00"),
            total_amount=Decimal("60.00"),
            category="Material",
            service_kind="medical_act",
            payment_status="paid",
        )

        response = self.client.get(
            reverse("tracker:company_expense_analysis"),
            data={
                "start_date": "2026-06-01",
                "end_date": "2026-06-30",
                "record_type": "expense",
                "category": "Seguros",
                "counterparty": str(supplier.pk),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Análise de despesas")
        self.assertContains(response, "Seguro profissional")
        self.assertContains(response, "240.00 €")
        self.assertContains(response, "data-analysis-income-ratio>240.00%</strong>")
        self.assertContains(response, "de receitas no período:")
        self.assertNotContains(response, "Material clinico")

        excluded_response = self.client.get(
            reverse("tracker:company_expense_analysis"),
            data={
                "start_date": "2026-06-01",
                "end_date": "2026-06-30",
                "record_type": "expense",
                "category": "Seguros",
                "excluded_ids": str(selected_record.pk),
            },
        )

        self.assertEqual(excluded_response.status_code, 200)
        self.assertContains(excluded_response, "data-analysis-total>0.00 €</strong>")
        self.assertContains(excluded_response, "data-analysis-excluded>1</strong>")
        self.assertContains(excluded_response, "data-analysis-income-ratio>0.00%</strong>")

    def test_company_expense_analysis_filters_employee_linked_movements(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        mileage_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Km consulta externa",
            issue_date=date(2026, 6, 14),
            amount_without_vat=Decimal("36.00"),
            total_amount=Decimal("36.00"),
            category="Deslocações",
            service_kind="operational",
            payment_status="paid",
            calculation_source="mileage",
        )
        CompanyMileageExpense.objects.create(
            profile=profile,
            employee=employee,
            vehicle=vehicle,
            trip_date=date(2026, 6, 14),
            purpose="Consulta externa",
            kilometers=Decimal("100.00"),
            rate_per_km=Decimal("0.3600"),
            total_amount=Decimal("36.00"),
            financial_record=mileage_record,
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Seguro sem trabalhador",
            issue_date=date(2026, 6, 15),
            amount_without_vat=Decimal("80.00"),
            total_amount=Decimal("80.00"),
            category="Seguros",
            service_kind="operational",
            payment_status="paid",
        )

        response = self.client.get(
            reverse("tracker:company_expense_analysis"),
            data={
                "start_date": "2026-06-01",
                "end_date": "2026-06-30",
                "employee": str(employee.pk),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Km consulta externa")
        self.assertContains(response, "Dra Medica")
        self.assertNotContains(response, "Seguro sem trabalhador")

    def test_company_expense_analysis_saved_views_can_be_saved_loaded_and_deleted(self):
        profile = self.create_company_fixture()
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Seguro profissional",
            issue_date=date(2026, 6, 12),
            amount_without_vat=Decimal("240.00"),
            total_amount=Decimal("240.00"),
            category="Seguros",
            service_kind="operational",
            payment_status="paid",
        )
        url = reverse("tracker:company_expense_analysis")
        response = self.client.post(
            f"{url}?start_date=2026-06-01&end_date=2026-06-30&record_type=expense&category=Seguros",
            data={
                "saved_view_name": "Seguros Junho",
                "date_range_mode": "custom",
                "is_default": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        saved_view = CompanySavedView.objects.get(profile=profile)
        self.assertTrue(saved_view.is_default)
        self.assertEqual(saved_view.query_params["category"], ["Seguros"])

        loaded = self.client.get(url, data={"saved_view": saved_view.pk})
        self.assertEqual(loaded.status_code, 302)
        self.assertIn("category=Seguros", loaded["Location"])

        delete_response = self.client.post(reverse("tracker:company_delete_saved_view", args=[saved_view.pk]))
        self.assertEqual(delete_response.status_code, 302)
        self.assertFalse(CompanySavedView.objects.filter(pk=saved_view.pk).exists())

    def test_expense_category_rule_prefills_financial_record_defaults(self):
        profile = self.create_company_fixture()
        rule = CompanyExpenseCategoryRule.objects.create(
            profile=profile,
            name="Subscricoes",
            reference_code="SUB",
            default_service_kind="operational",
            default_cost_center="Software",
            default_vat_treatment="reverse_charge",
            default_amount=Decimal("25.00"),
        )

        response = self.client.post(
            reverse("tracker:company_add_financial_record"),
            data={
                "record_type": "expense",
                "description": "Ferramenta mensal",
                "counterparty": "",
                "issue_date": "2026-06-15",
                "due_date": "",
                "payment_date": "",
                "amount_without_vat": "",
                "vat_rate": "0.00",
                "withholding_rate": "0.00",
                "vat_amount": "",
                "withholding_amount": "",
                "total_amount": "",
                "category_rule": rule.pk,
                "category": "",
                "cost_center": "",
                "service_kind": "",
                "invoice_number": "",
                "series": "",
                "payment_method": "",
                "bank_account": "",
                "document": "",
                "payment_status": "paid",
                "accounting_status": "to_review",
                "notes": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        record = profile.financial_records.get(category="Subscricoes")
        self.assertEqual(record.category, "Subscricoes")
        self.assertEqual(record.cost_center, "Software")
        self.assertEqual(record.service_kind, "operational")
        self.assertEqual(record.total_amount, Decimal("25.00"))
        self.assertEqual(record.vat_treatment, "reverse_charge")

    def test_bank_reconciliation_imports_matches_unmatches_and_ignores_lines(self):
        profile = self.create_company_fixture()
        bank_account = profile.bank_accounts.first()
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Seguro profissional",
            issue_date=date(2026, 6, 12),
            amount_without_vat=Decimal("240.00"),
            total_amount=Decimal("240.00"),
            category="Seguros",
            bank_account=bank_account,
            payment_status="unpaid",
        )
        csv_upload = SimpleUploadedFile(
            "statement.csv",
            b"date,label,amount,reference\n2026-06-12,Seguro profissional,-240.00,FT-1\n",
            content_type="text/csv",
        )

        response = self.client.post(
            reverse("tracker:company_bank_reconciliation"),
            data={
                "action": "import",
                "bank_account": bank_account.pk,
                "statement_file": csv_upload,
            },
        )
        self.assertEqual(response.status_code, 302)
        line = CompanyBankStatementLine.objects.get(profile=profile)
        self.assertEqual(line.status, "unmatched")

        duplicate_upload = SimpleUploadedFile(
            "statement.csv",
            b"date,label,amount,reference\n2026-06-12,Seguro profissional,-240.00,FT-1\n",
            content_type="text/csv",
        )
        self.client.post(
            reverse("tracker:company_bank_reconciliation"),
            data={
                "action": "import",
                "bank_account": bank_account.pk,
                "statement_file": duplicate_upload,
            },
        )
        self.assertEqual(CompanyBankStatementLine.objects.filter(profile=profile).count(), 1)

        match_response = self.client.post(
            reverse("tracker:company_bank_reconciliation"),
            data={"action": "match", "line_id": line.pk, "record_id": record.pk},
        )
        self.assertEqual(match_response.status_code, 302)
        line.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(line.status, "matched")
        self.assertEqual(line.matched_record, record)
        self.assertIsNotNone(record.bank_reconciled_at)
        self.assertEqual(record.payment_status, "paid")

        unmatch_response = self.client.post(
            reverse("tracker:company_bank_reconciliation"),
            data={"action": "unmatch", "line_id": line.pk},
        )
        self.assertEqual(unmatch_response.status_code, 302)
        line.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(line.status, "unmatched")
        self.assertIsNone(record.bank_reconciled_at)

        ignore_response = self.client.post(
            reverse("tracker:company_bank_reconciliation"),
            data={"action": "ignore", "line_id": line.pk},
        )
        self.assertEqual(ignore_response.status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.status, "ignored")

    def test_company_activities_are_generated_and_can_be_completed_or_snoozed(self):
        profile = self.create_company_fixture()
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Despesa sem documento",
            issue_date=now().date() - timedelta(days=3),
            due_date=now().date() - timedelta(days=1),
            amount_without_vat=Decimal("80.00"),
            total_amount=Decimal("80.00"),
            category="Material",
            payment_status="unpaid",
        )

        response = self.client.get(reverse("tracker:company_activities"))

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(profile.activities.filter(status="open").count(), 1)
        activity = profile.activities.filter(status="open").first()

        done_response = self.client.post(
            reverse("tracker:company_activities"),
            data={"activity_id": activity.pk, "action": "done"},
        )
        self.assertEqual(done_response.status_code, 302)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "done")
        self.assertIsNotNone(activity.completed_at)

        snooze_activity = profile.activities.filter(status="open").first()
        old_due_date = snooze_activity.due_date
        snooze_response = self.client.post(
            reverse("tracker:company_activities"),
            data={"activity_id": snooze_activity.pk, "action": "snooze"},
        )
        self.assertEqual(snooze_response.status_code, 302)
        snooze_activity.refresh_from_db()
        self.assertNotEqual(snooze_activity.due_date, old_due_date)

    def test_document_workspace_tags_and_linking(self):
        profile = self.create_company_fixture()
        document = profile.documents.first()
        record = profile.financial_records.get(category="Consultas")
        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type="dmr",
            title="DMR Junho",
            due_date=date(2026, 7, 10),
        )
        record.document = None
        record.save(update_fields=["document"])

        create_tag_response = self.client.post(
            reverse("tracker:company_documents"),
            data={"create_tag": "1", "name": "IRS", "color": "#225fb2"},
        )
        self.assertEqual(create_tag_response.status_code, 302)
        tag = CompanyDocumentTag.objects.get(profile=profile, name="IRS")

        bulk_response = self.client.post(
            reverse("tracker:company_documents"),
            data={
                "item_ids": [document.pk],
                "bulk_workspace": "tax",
                "bulk_tag": tag.pk,
            },
        )
        self.assertEqual(bulk_response.status_code, 302)
        document.refresh_from_db()
        self.assertEqual(document.workspace, "tax")
        self.assertIn(tag, document.tags.all())

        filtered = self.client.get(
            reverse("tracker:company_documents"),
            data={"workspace": "tax", "tag": tag.pk},
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertContains(filtered, "IRS")

        link_response = self.client.post(
            reverse("tracker:company_link_document", args=[document.pk]),
            data={"record_id": record.pk, "obligation_id": obligation.pk},
        )
        self.assertEqual(link_response.status_code, 302)
        record.refresh_from_db()
        obligation.refresh_from_db()
        self.assertEqual(record.document, document)
        self.assertEqual(obligation.associated_document, document)

    def test_company_record_detail_renders(self):
        profile = self.create_company_fixture()
        record = profile.financial_records.get(category="Consultas")

        response = self.client.get(reverse("tracker:company_record_detail", args=[record.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ato medico")
        self.assertContains(response, "Detalhe do movimento")

    def test_company_record_can_be_edited(self):
        profile = self.create_company_fixture()
        CompanyCostCenter.objects.create(profile=profile, name="Clinica")
        record = profile.financial_records.get(category="Consultas")

        response = self.client.post(
            reverse("tracker:company_edit_financial_record", args=[record.pk]),
            data={
                "record_type": "income",
                "description": "Consulta revista",
                "counterparty": record.counterparty_id,
                "issue_date": "2026-06-04",
                "due_date": "2026-06-30",
                "payment_date": "2026-06-05",
                "amount_without_vat": "100.00",
                "vat_amount": "0.00",
                "withholding_amount": "0.00",
                "total_amount": "100.00",
                "category": "Consultas",
                "cost_center": "Clinica",
                "service_kind": "consultation",
                "is_medical_act": "on",
                "vat_treatment": "exempt_medical",
                "invoice_number": "FT 1",
                "series": "A",
                "payment_method": "Transferencia",
                "bank_account": record.bank_account_id,
                "document": record.document_id,
                "payment_status": "paid",
                "accounting_status": "validated",
                "scheduled_for": "",
                "notes": "Revisto",
            },
        )

        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.description, "Consulta revista")
        self.assertEqual(record.accounting_status, "validated")
        self.assertEqual(record.cost_center, "Clinica")

    def test_company_receipt_qr_parser_reads_fiscal_fields(self):
        parsed = parse_portuguese_fiscal_qr(
            "A:502544180*B:255904169*C:PT*D:FT*E:N*F:20260611*"
            "G:FT 101/115597875*H:JF5FZZJM-115597875*I1:PT*I7:35.86*"
            "I8:8.24*N:8.24*O:44.10*Q:Jvpk*R:2842*S:TB;PT50003508070004335840006;44.10"
        )

        self.assertEqual(parsed.issuer_nif, "502544180")
        self.assertEqual(parsed.buyer_nif, "255904169")
        self.assertEqual(parsed.invoice_number, "FT 101/115597875")
        self.assertEqual(parsed.issue_date, date(2026, 6, 11))
        self.assertEqual(parsed.amount_without_vat, Decimal("35.86"))
        self.assertEqual(parsed.vat_amount, Decimal("8.24"))
        self.assertEqual(parsed.total_amount, Decimal("44.10"))
        self.assertEqual(parsed.vat_rate, Decimal("22.98"))
        self.assertEqual(parsed.payment_method_code, "TB")

    def test_company_record_form_calculates_amounts_from_configured_rates(self):
        profile = self.create_company_fixture()
        settings = profile.fiscal_settings
        settings.vat_rate_options = ["0.00", "23.00"]
        settings.withholding_rate_options = ["0.00", "10.00"]
        settings.save(update_fields=["vat_rate_options", "withholding_rate_options"])

        response = self.client.post(
            reverse("tracker:company_add_financial_record"),
            data={
                "record_type": "expense",
                "description": "Software",
                "counterparty": "",
                "issue_date": "2026-06-10",
                "due_date": "",
                "payment_date": "2026-06-10",
                "amount_without_vat": "100.00",
                "vat_rate": "23.00",
                "withholding_rate": "10.00",
                "vat_amount": "",
                "withholding_amount": "",
                "total_amount": "",
                "category": "Software",
                "cost_center": "",
                "service_kind": "operational",
                "invoice_number": "FT 2",
                "series": "FT",
                "payment_method": "Cartao",
                "bank_account": "",
                "document": "",
                "payment_status": "paid",
                "accounting_status": "to_review",
                "notes": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        record = profile.financial_records.get(category="Software")
        self.assertEqual(record.vat_amount, Decimal("23.00"))
        self.assertEqual(record.withholding_amount, Decimal("10.00"))
        self.assertEqual(record.total_amount, Decimal("113.00"))
        self.assertFalse(record.is_scheduled)
        self.assertEqual(record.payment_status, "paid")

    def test_company_scan_receipt_creates_document_and_record(self):
        profile = self.create_company_fixture()
        field_storage = CompanyDocument._meta.get_field("file").storage
        field_storage._fallback_storage = None
        qr_payload = (
            "A:502544180*B:255904169*C:PT*D:FT*E:N*F:20260611*"
            "G:FT 101/115597875*H:JF5FZZJM-115597875*I1:PT*I7:35.86*"
            "I8:8.24*N:8.24*O:44.10*Q:Jvpk*R:2842*S:TB;PT50003508070004335840006;44.10"
        )

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(
                MEDIA_ROOT=media_root,
                BLOB_READ_WRITE_TOKEN="",
                VERCEL_BLOB_READ_WRITE_TOKEN="",
            ):
                with patch.dict(os.environ, {
                    "BLOB_READ_WRITE_TOKEN": "",
                    "VERCEL_BLOB_READ_WRITE_TOKEN": "",
                }):
                    response = self.client.post(
                        reverse("tracker:company_scan_receipt"),
                        data={
                            "qr_payload": qr_payload,
                            "receipt_photo": SimpleUploadedFile(
                                "recibo.jpg",
                                b"fake image",
                                content_type="image/jpeg",
                            ),
                        },
                    )

        self.assertEqual(response.status_code, 302)
        record = profile.financial_records.get(category="Fatura recebida")
        document = record.document
        self.assertIsNotNone(document)
        self.assertEqual(record.total_amount, Decimal("44.10"))
        self.assertEqual(record.amount_without_vat, Decimal("35.86"))
        self.assertEqual(record.vat_amount, Decimal("8.24"))
        self.assertEqual(record.payment_status, "paid")
        self.assertEqual(record.vat_treatment, "standard")
        self.assertIsNotNone(record.counterparty)
        self.assertEqual(record.counterparty.nif, "502544180")
        self.assertEqual(document.counterparty_id, record.counterparty_id)
        self.assertEqual(document.extracted_supplier_nif, "502544180")
        self.assertEqual(document.extracted_total, Decimal("44.10"))
        self.assertTrue(document.file.name)

    def test_company_scan_issued_invoice_creates_income(self):
        profile = self.create_company_fixture()
        profile.nipc = "123456789"
        profile.save(update_fields=["nipc"])
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100.00"))
        response = self.client.post(reverse("tracker:company_scan_receipt"), {
            "invoice_direction": "received",
            "qr_payload": "A:123456789*B:987654321*F:20260706*G:FT 1/1*I7:10.00*N:2.30*O:12.30",
            "source_url": "https://example.com/invoice.pdf",
            "payer": f"account:{account.pk}",
        })
        self.assertEqual(response.status_code, 302)
        record = profile.financial_records.get(record_type="income", calculation_source="qr_invoice")
        self.assertEqual(record.counterparty.nif, "987654321")
        self.assertEqual(record.counterparty.kind, "customer")
        self.assertEqual(record.document.document_type, "issued_invoice")
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("112.30"))

    def test_company_records_bulk_updates_statuses(self):
        profile = self.create_company_fixture()
        record = profile.financial_records.get(category="Consultas")

        response = self.client.post(
            reverse("tracker:company_records"),
            data={
                "record_ids": [record.pk],
                "bulk_payment_status": "sent",
                "bulk_accounting_status": "booked",
            },
        )

        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.payment_status, "sent")
        self.assertEqual(record.accounting_status, "booked")

    def test_user_cannot_view_another_company_record(self):
        profile = self.create_company_fixture()
        record = profile.financial_records.get(category="Consultas")
        CompanyProfile.objects.create(
            owner=self.other,
            display_name="Outra Empresa",
            vat_periodicity="quarterly",
        )
        self.client.force_login(self.other)

        response = self.client.get(reverse("tracker:company_record_detail", args=[record.pk]))

        self.assertEqual(response.status_code, 404)

    def test_company_management_bulk_updates_resources(self):
        profile = self.create_company_fixture()
        document = profile.documents.first()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        counterparty = profile.counterparties.first()
        primary_account = profile.bank_accounts.first()
        secondary_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Conta secundaria",
            current_balance=Decimal("50.00"),
        )

        response = self.client.post(
            reverse("tracker:company_documents"),
            data={
                "item_ids": [document.pk],
                "bulk_document_type": "received_invoice",
                "bulk_status": "validated",
                "bulk_accounting_status": "sent",
            },
        )
        self.assertEqual(response.status_code, 302)
        document.refresh_from_db()
        self.assertEqual(document.status, "validated")
        self.assertEqual(document.accounting_status, "sent")

        response = self.client.post(
            reverse("tracker:company_employees"),
            data={
                "item_ids": [employee.pk],
                "bulk_role": "contractor",
                "bulk_is_active": "false",
            },
        )
        self.assertEqual(response.status_code, 302)
        employee.refresh_from_db()
        self.assertEqual(employee.role, "contractor")
        self.assertFalse(employee.is_active)

        response = self.client.post(
            reverse("tracker:company_vehicles"),
            data={
                "item_ids": [vehicle.pk],
                "bulk_ownership": "company",
                "bulk_is_active": "false",
            },
        )
        self.assertEqual(response.status_code, 302)
        vehicle.refresh_from_db()
        self.assertEqual(vehicle.ownership, "company")
        self.assertFalse(vehicle.is_active)

        response = self.client.post(
            reverse("tracker:company_counterparties"),
            data={
                "item_ids": [counterparty.pk],
                "bulk_kind": "both",
            },
        )
        self.assertEqual(response.status_code, 302)
        counterparty.refresh_from_db()
        self.assertEqual(counterparty.kind, "both")

        response = self.client.post(
            reverse("tracker:company_bank_accounts"),
            data={
                "item_ids": [secondary_account.pk],
                "bulk_is_default": "default",
            },
        )
        self.assertEqual(response.status_code, 302)
        primary_account.refresh_from_db()
        secondary_account.refresh_from_db()
        self.assertFalse(primary_account.is_default)
        self.assertTrue(secondary_account.is_default)

    def test_company_management_items_can_be_edited(self):
        profile = self.create_company_fixture()
        document = profile.documents.first()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        bank_account = profile.bank_accounts.first()
        counterparty = profile.counterparties.first()

        response = self.client.post(
            reverse("tracker:company_edit_bank_account", args=[bank_account.pk]),
            data={
                "label": "Conta revista",
                "bank_name": "Banco Revisto",
                "iban": "PT50000000000000000000000",
                "opening_balance": "1000.00",
                "current_balance": "1250.00",
                "is_default": "on",
                "notes": "Conta operacional",
            },
        )
        self.assertEqual(response.status_code, 302)
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("1250.00"))

        response = self.client.post(
            reverse("tracker:company_edit_document", args=[document.pk]),
            data={
                "title": "Documento revisto",
                "document_type": "receipt",
                "category": "Honorarios",
                "counterparty": "",
                "issue_date": "2026-06-04",
                "period_month": "2026-06-01",
                "invoice_number": "REC 1",
                "extracted_supplier_nif": "123456789",
                "extracted_total": "150.00",
                "status": "validated",
                "accounting_status": "accepted",
                "notes": "Validado",
            },
        )
        self.assertEqual(response.status_code, 302)
        document.refresh_from_db()
        self.assertEqual(document.document_type, "receipt")
        self.assertEqual(document.accounting_status, "accepted")

        response = self.client.post(
            reverse("tracker:company_edit_counterparty", args=[counterparty.pk]),
            data={
                "kind": "both",
                "name": "Entidade revista",
                "nif": "123456789",
                "address": "Lisboa",
                "contact": "Telefone",
                "email": "entidade@example.com",
                "notes": "Cliente e fornecedor",
            },
        )
        self.assertEqual(response.status_code, 302)
        counterparty.refresh_from_db()
        self.assertEqual(counterparty.kind, "both")
        self.assertEqual(counterparty.email, "entidade@example.com")

        response = self.client.post(
            reverse("tracker:company_edit_employee", args=[employee.pk]),
            data={
                "name": "Dra Revista",
                "nif": "123456789",
                "niss": "12345678901",
                "role": "employee",
                "contract_type": "Sem termo",
                "default_gross_salary": "1100.00",
                "is_active": "on",
                "notes": "Equipa clinica",
            },
        )
        self.assertEqual(response.status_code, 302)
        employee.refresh_from_db()
        self.assertEqual(employee.role, "employee")
        self.assertEqual(employee.default_gross_salary, Decimal("1100.00"))

        response = self.client.post(
            reverse("tracker:company_edit_vehicle", args=[vehicle.pk]),
            data={
                "label": "Viatura revista",
                "plate": "11-BB-11",
                "ownership": "company",
                "default_rate_per_km": "0.4200",
                "is_active": "on",
                "notes": "Uso clinico",
            },
        )
        self.assertEqual(response.status_code, 302)
        vehicle.refresh_from_db()
        self.assertEqual(vehicle.ownership, "company")
        self.assertEqual(vehicle.default_rate_per_km, Decimal("0.4200"))

    def test_company_management_items_can_be_deleted(self):
        profile = self.create_company_fixture()
        document = CompanyDocument.objects.create(
            profile=profile,
            uploaded_by=self.user,
            title="Documento para apagar",
            document_type="other",
        )
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Funcionario apagar",
            role="employee",
        )
        vehicle = CompanyVehicle.objects.create(
            profile=profile,
            label="Viatura apagar",
        )
        account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Conta apagar",
        )
        counterparty = CompanyCounterparty.objects.create(
            profile=profile,
            kind="supplier",
            name="Fornecedor apagar",
        )

        delete_targets = [
            ("tracker:company_delete_document", document, CompanyDocument),
            ("tracker:company_delete_employee", employee, CompanyEmployee),
            ("tracker:company_delete_vehicle", vehicle, CompanyVehicle),
            ("tracker:company_delete_bank_account", account, CompanyBankAccount),
            ("tracker:company_delete_counterparty", counterparty, CompanyCounterparty),
        ]
        for url_name, instance, model in delete_targets:
            with self.subTest(url_name=url_name):
                response = self.client.post(reverse(url_name, args=[instance.pk]))
                self.assertEqual(response.status_code, 302)
                self.assertFalse(model.objects.filter(pk=instance.pk).exists())

    def test_company_bulk_delete_removes_selected_items(self):
        profile = self.create_company_fixture()
        document = CompanyDocument.objects.create(
            profile=profile,
            uploaded_by=self.user,
            title="Documento massa",
            document_type="other",
        )
        counterparty = CompanyCounterparty.objects.create(
            profile=profile,
            kind="supplier",
            name="Fornecedor massa",
        )

        response = self.client.post(
            reverse("tracker:company_documents"),
            data={"item_ids": [document.pk], "bulk_delete": "1"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CompanyDocument.objects.filter(pk=document.pk).exists())

        response = self.client.post(
            reverse("tracker:company_counterparties"),
            data={"item_ids": [counterparty.pk], "bulk_delete": "1"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CompanyCounterparty.objects.filter(pk=counterparty.pk).exists())

    def test_company_document_delete_removes_uploaded_file(self):
        profile = self.create_company_fixture()
        field_storage = CompanyDocument._meta.get_field("file").storage
        field_storage._fallback_storage = None

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(
                MEDIA_ROOT=media_root,
                BLOB_READ_WRITE_TOKEN="",
                VERCEL_BLOB_READ_WRITE_TOKEN="",
            ):
                with patch.dict(os.environ, {
                    "BLOB_READ_WRITE_TOKEN": "",
                    "VERCEL_BLOB_READ_WRITE_TOKEN": "",
                }):
                    document = CompanyDocument.objects.create(
                        profile=profile,
                        uploaded_by=self.user,
                        title="Documento ficheiro",
                        document_type="other",
                        file=SimpleUploadedFile("delete-me.pdf", b"delete", content_type="application/pdf"),
                    )
                    file_path = document.file.path
                    self.assertTrue(os.path.exists(file_path))

                    response = self.client.post(reverse("tracker:company_delete_document", args=[document.pk]))

                    self.assertEqual(response.status_code, 302)
                    self.assertFalse(CompanyDocument.objects.filter(pk=document.pk).exists())
                    self.assertFalse(os.path.exists(file_path))

    def test_company_record_delete_reverses_reconciled_bank_balance(self):
        profile = self.create_company_fixture()
        bank_account = profile.bank_accounts.first()
        bank_account.current_balance = Decimal("1100.00")
        bank_account.save(update_fields=["current_balance"])
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="income",
            description="Recebimento reconciliado",
            issue_date=date(2026, 6, 20),
            amount_without_vat=Decimal("100.00"),
            total_amount=Decimal("100.00"),
            category="Consultas",
            bank_account=bank_account,
            payment_status="paid",
            bank_reconciled_at=now(),
        )

        response = self.client.post(reverse("tracker:company_delete_financial_record", args=[record.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CompanyFinancialRecord.objects.filter(pk=record.pk).exists())
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("1000.00"))

    def test_protected_company_resources_are_deactivated(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        CompanyMileageExpense.objects.create(
            profile=profile,
            employee=employee,
            vehicle=vehicle,
            trip_date=date(2026, 6, 20),
            purpose="Consulta",
            kilometers=Decimal("10.00"),
            rate_per_km=Decimal("0.36"),
            total_amount=Decimal("3.60"),
        )

        response = self.client.post(reverse("tracker:company_delete_employee", args=[employee.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(CompanyEmployee.objects.filter(pk=employee.pk).exists())
        employee.refresh_from_db()
        self.assertFalse(employee.is_active)

        response = self.client.post(reverse("tracker:company_delete_vehicle", args=[vehicle.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(CompanyVehicle.objects.filter(pk=vehicle.pk).exists())
        vehicle.refresh_from_db()
        self.assertFalse(vehicle.is_active)
        self.assertTrue(CompanyMileageExpense.objects.filter(employee=employee, vehicle=vehicle).exists())

    def test_other_user_cannot_delete_company_resource(self):
        profile = self.create_company_fixture()
        record = profile.financial_records.get(category="Consultas")
        CompanyProfile.objects.create(
            owner=self.other,
            display_name="Outra Empresa",
            vat_periodicity="quarterly",
        )
        self.client.force_login(self.other)

        response = self.client.post(reverse("tracker:company_delete_financial_record", args=[record.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(CompanyFinancialRecord.objects.filter(pk=record.pk).exists())

    def test_monthly_obligation_seed_is_idempotent(self):
        profile = self.create_company_fixture()

        for _ in range(2):
            response = self.client.post(
                reverse("tracker:company_seed_obligations"),
                data={"year": 2026, "month": 6},
            )
            self.assertEqual(response.status_code, 302)

        self.assertGreaterEqual(profile.tax_obligations.count(), 4)
        unique_keys = {
            (row.obligation_type, row.period_start, row.period_end, row.due_date)
            for row in profile.tax_obligations.all()
        }
        self.assertEqual(len(unique_keys), profile.tax_obligations.count())

    def test_company_obligation_can_be_edited(self):
        profile = self.create_company_fixture()
        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type="dmr",
            title="DMR Junho",
            due_date=date(2026, 7, 10),
            estimated_amount=Decimal("0.00"),
        )

        response = self.client.post(
            reverse("tracker:company_edit_tax_obligation", args=[obligation.pk]),
            data={
                "obligation_type": "vat",
                "title": "IVA atualizado",
                "period_start": "2026-06-01",
                "period_end": "2026-06-30",
                "due_date": "2026-07-20",
                "responsible": "owner",
                "status": "preparing",
                "estimated_amount": "125.00",
                "final_amount": "130.00",
                "associated_document": "",
                "alert_days_before": "3",
                "notes": "Confirmado com contabilista",
            },
        )

        self.assertEqual(response.status_code, 302)
        obligation.refresh_from_db()
        self.assertEqual(obligation.obligation_type, "vat")
        self.assertEqual(obligation.title, "IVA atualizado")
        self.assertEqual(obligation.due_date, date(2026, 7, 20))
        self.assertEqual(obligation.status, "preparing")
        self.assertEqual(obligation.final_amount, Decimal("130.00"))

    def test_paid_recurring_obligation_creates_next_pending_obligation(self):
        profile = self.create_company_fixture()
        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type="vat",
            title="IVA mensal",
            period_start=date(2026, 6, 1),
            period_end=date(2026, 6, 30),
            due_date=date(2026, 7, 20),
            estimated_amount=Decimal("125.00"),
        )

        response = self.client.post(
            reverse("tracker:company_edit_tax_obligation", args=[obligation.pk]),
            data={
                "obligation_type": "vat",
                "title": "IVA mensal",
                "period_start": "2026-06-01",
                "period_end": "2026-06-30",
                "due_date": "2026-07-20",
                "responsible": "accountant",
                "status": "paid",
                "estimated_amount": "125.00",
                "final_amount": "125.00",
                "associated_document": "",
                "alert_days_before": "7",
                "recurrence": "monthly",
                "recurrence_until": "2026-09-30",
                "notes": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        next_obligation = profile.tax_obligations.exclude(pk=obligation.pk).get()
        self.assertEqual(next_obligation.status, "pending")
        self.assertEqual(next_obligation.due_date, date(2026, 8, 20))
        self.assertEqual(next_obligation.period_start, date(2026, 7, 1))
        self.assertEqual(next_obligation.period_end, date(2026, 7, 30))
        self.assertEqual(next_obligation.recurrence, "monthly")

    def test_company_obligation_can_be_deleted(self):
        profile = self.create_company_fixture()
        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type="dmr",
            title="DMR Junho",
            due_date=date(2026, 7, 10),
        )

        response = self.client.post(reverse("tracker:company_delete_tax_obligation", args=[obligation.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CompanyTaxObligation.objects.filter(pk=obligation.pk).exists())

        stale_response = self.client.post(reverse("tracker:company_delete_tax_obligation", args=[obligation.pk]))
        self.assertEqual(stale_response.status_code, 302)

    def test_company_obligation_on_second_profile_can_be_deleted(self):
        self.create_company_fixture()
        second_profile = CompanyProfile.objects.create(
            owner=self.user,
            display_name="Segunda Empresa",
            vat_periodicity="quarterly",
        )
        obligation = CompanyTaxObligation.objects.create(
            profile=second_profile,
            obligation_type="dmr",
            title="DMR Segunda",
            due_date=date(2026, 7, 10),
        )

        response = self.client.post(reverse("tracker:company_delete_tax_obligation", args=[obligation.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CompanyTaxObligation.objects.filter(pk=obligation.pk).exists())

    def test_user_cannot_delete_another_company_obligation(self):
        profile = self.create_company_fixture()
        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type="dmr",
            title="DMR Junho",
            due_date=date(2026, 7, 10),
        )
        CompanyProfile.objects.create(
            owner=self.other,
            display_name="Outra Empresa",
            vat_periodicity="quarterly",
        )
        self.client.force_login(self.other)

        response = self.client.post(reverse("tracker:company_delete_tax_obligation", args=[obligation.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(CompanyTaxObligation.objects.filter(pk=obligation.pk).exists())

    def test_monthly_export_returns_zip(self):
        self.create_company_fixture()

        response = self.client.get(reverse("tracker:company_export_monthly", args=[2026, 6]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        self.assertIn("contabilista_2026_06.zip", response["Content-Disposition"])
        self.assertIn(b"PK", response.content[:4])
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            self.assertIn("mapas_km/mapa_kms_2026_06_modelo.xlsx", archive.namelist())

    def test_monthly_export_includes_formatted_mileage_map(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        trips = [
            {
                "trip_date": date(2026, 6, 12),
                "origin": "Lisboa",
                "destination": "Sintra",
                "purpose": "Reunião",
                "kilometers": Decimal("10.50"),
                "rate_per_km": Decimal("0.3600"),
                "total_amount": Decimal("3.78"),
            },
            {
                "trip_date": date(2026, 6, 12),
                "origin": "Sintra",
                "destination": "Cascais",
                "purpose": "Visita",
                "kilometers": Decimal("4.50"),
                "rate_per_km": Decimal("0.4000"),
                "total_amount": Decimal("1.80"),
            },
            {
                "trip_date": date(2026, 7, 12),
                "origin": "Fora do mês",
                "destination": "Lisboa",
                "purpose": "Não incluir",
                "kilometers": Decimal("100.00"),
                "rate_per_km": Decimal("0.4000"),
                "total_amount": Decimal("40.00"),
            },
        ]
        for trip in trips:
            CompanyMileageExpense.objects.create(
                profile=profile,
                employee=employee,
                vehicle=vehicle,
                **trip,
            )
        other_employee = CompanyEmployee.objects.create(profile=profile, name="Ana Teste")
        other_vehicle = CompanyVehicle.objects.create(profile=profile, label="Carrinha")
        CompanyMileageExpense.objects.create(
            profile=profile,
            employee=other_employee,
            vehicle=other_vehicle,
            trip_date=date(2026, 6, 5),
            origin="Porto",
            destination="Braga",
            purpose="Entrega",
            kilometers=Decimal("20.00"),
            rate_per_km=Decimal("0.4000"),
            total_amount=Decimal("8.00"),
        )

        response = self.client.get(reverse("tracker:company_export_monthly", args=[2026, 6]))

        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            map_names = [
                name for name in archive.namelist()
                if name.startswith("mapas_km/")
            ]
            self.assertEqual(len(map_names), 2)
            map_name = next(name for name in map_names if f"_{employee.pk}_" in name)
            other_map_name = next(name for name in map_names if f"_{other_employee.pk}_" in name)
            map_workbook = load_workbook(BytesIO(archive.read(map_name)))
            other_map_workbook = load_workbook(BytesIO(archive.read(other_map_name)))
        worksheet = map_workbook["KMS"]
        other_worksheet = other_map_workbook["KMS"]
        self.assertEqual(worksheet["A4"].value, profile.display_name)
        self.assertEqual(worksheet["B5"].value or "", profile.headquarters or "")
        self.assertEqual(worksheet["C6"].value, profile.nipc)
        self.assertEqual(worksheet["E6"].value, "Junho")
        self.assertEqual(worksheet["F6"].value, 2026)
        self.assertEqual(worksheet["B45"].value, employee.name)
        self.assertEqual(worksheet["E45"].value, employee.nif)
        self.assertEqual(worksheet["E46"].value, f"{vehicle.label} - {vehicle.plate}")
        self.assertEqual(worksheet["B20"].value, "Lisboa | Sintra")
        self.assertEqual(worksheet["C20"].value, "Sintra | Cascais")
        self.assertEqual(worksheet["D20"].value, "Reunião | Visita")
        self.assertEqual(Decimal(str(worksheet["F20"].value)), Decimal("15.00"))
        self.assertEqual(Decimal(str(worksheet["D42"].value)), Decimal("0.372"))
        self.assertEqual(worksheet["F40"].value, "=SUM(F9:F39)")
        self.assertEqual(worksheet["F42"].value, "=F40*D42")
        self.assertEqual(other_worksheet["B45"].value, other_employee.name)
        self.assertEqual(other_worksheet["E46"].value, other_vehicle.label)
        self.assertEqual(other_worksheet["B13"].value, "Porto")

        template_path = os.path.join(
            os.path.dirname(__file__),
            "templates",
            "company_mileage_map_template.xlsx",
        )
        template_sheet = load_workbook(template_path)["KMS"]
        self.assertEqual(worksheet.merged_cells.ranges, template_sheet.merged_cells.ranges)
        for row in range(1, template_sheet.max_row + 1):
            for column in range(1, template_sheet.max_column + 1):
                self.assertEqual(
                    worksheet.cell(row, column)._style,
                    template_sheet.cell(row, column)._style,
                )
        self.assertEqual(worksheet.column_dimensions["B"].width, template_sheet.column_dimensions["B"].width)
        self.assertEqual(worksheet.print_area, template_sheet.print_area)
        self.assertEqual(worksheet.page_setup.orientation, template_sheet.page_setup.orientation)

    def test_monthly_mileage_excel_download_contains_all_maps(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        CompanyMileageExpense.objects.create(
            profile=profile,
            employee=employee,
            vehicle=vehicle,
            trip_date=date(2026, 6, 12),
            origin="Lisboa",
            destination="Sintra",
            purpose="Reunião",
            kilometers=Decimal("10.50"),
            rate_per_km=Decimal("0.3600"),
            total_amount=Decimal("3.78"),
        )
        other_employee = CompanyEmployee.objects.create(profile=profile, name="Ana Teste")
        other_vehicle = CompanyVehicle.objects.create(profile=profile, label="Carrinha")
        CompanyMileageExpense.objects.create(
            profile=profile,
            employee=other_employee,
            vehicle=other_vehicle,
            trip_date=date(2026, 6, 5),
            origin="Porto",
            destination="Braga",
            purpose="Entrega",
            kilometers=Decimal("20.00"),
            rate_per_km=Decimal("0.4000"),
            total_amount=Decimal("8.00"),
        )

        response = self.client.get(
            reverse("tracker:company_export_mileage_excel", args=[2026, 6])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn('mapa_kms_2026_06.xlsx', response["Content-Disposition"])
        workbook = load_workbook(BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["Mapa 1", "Mapa 2"])
        worksheet = next(
            sheet for sheet in workbook.worksheets
            if sheet["B45"].value == employee.name
        )
        second_worksheet = next(
            sheet for sheet in workbook.worksheets
            if sheet["B45"].value == other_employee.name
        )
        self.assertEqual(worksheet["B45"].value, employee.name)
        self.assertEqual(worksheet["B20"].value, "Lisboa")
        self.assertEqual(worksheet["E46"].value, f"{vehicle.label} - {vehicle.plate}")
        self.assertEqual(second_worksheet["B45"].value, other_employee.name)
        self.assertEqual(second_worksheet["B13"].value, "Porto")
        self.assertIsNone(second_worksheet["B20"].value)
        self.assertEqual(second_worksheet["E46"].value, other_vehicle.label)

        template_sheet = load_workbook(
            os.path.join(
                os.path.dirname(__file__),
                "templates",
                "company_mileage_map_template.xlsx",
            )
        )["KMS"]
        self.assertEqual(worksheet.merged_cells.ranges, template_sheet.merged_cells.ranges)
        self.assertEqual(second_worksheet.merged_cells.ranges, template_sheet.merged_cells.ranges)
        self.assertEqual(worksheet["F40"].value, "=SUM(F9:F39)")
        self.assertEqual(second_worksheet["F40"].value, "=SUM(F9:F39)")

    def test_company_export_includes_employee_payer_and_account(self):
        profile = self.create_company_fixture()
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        record = CompanyFinancialRecord.objects.create(
            profile=profile, created_by=self.user, record_type="expense", description="Employee tools",
            issue_date=date(2026, 6, 12), category="Tools", total_amount=Decimal("10.00"),
            payment_status="paid", payer_employee=employee,
        )
        response = self.client.get(reverse("tracker:company_export_monthly", args=[2026, 6]))
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            workbook = load_workbook(BytesIO(archive.read("resumo_empresa_2026_06.xlsx")))
        rows = list(workbook.worksheets[1].iter_rows(values_only=True))
        selected = next(row for row in rows[1:] if row[2] == "Employee tools")
        self.assertEqual(selected[13], record.pk)
        self.assertEqual(selected[14], "Ana")
        self.assertIsNone(selected[15])

    def test_company_document_upload_and_download_are_authenticated(self):
        self.create_company_fixture()
        field_storage = CompanyDocument._meta.get_field("file").storage
        field_storage._fallback_storage = None

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(
                MEDIA_ROOT=media_root,
                BLOB_READ_WRITE_TOKEN="",
                VERCEL_BLOB_READ_WRITE_TOKEN="",
            ):
                with patch.dict(os.environ, {
                    "BLOB_READ_WRITE_TOKEN": "",
                    "VERCEL_BLOB_READ_WRITE_TOKEN": "",
                }):
                    response = self.client.post(
                        reverse("tracker:company_add_document"),
                        data={
                            "title": "Fatura com ficheiro",
                            "file": SimpleUploadedFile(
                                "fatura.pdf",
                                b"conteudo privado",
                                content_type="application/pdf",
                            ),
                            "document_type": "received_invoice",
                            "category": "Material",
                            "issue_date": "2026-06-20",
                            "period_month": "2026-06-01",
                            "extracted_total": "12.30",
                            "status": "to_review",
                            "accounting_status": "to_review",
                        },
                    )

                    self.assertEqual(response.status_code, 302)
                    document = CompanyDocument.objects.order_by("-created_at").first()
                    self.assertTrue(document.file.name.startswith("company_documents/"))

                    detail = self.client.get(reverse("tracker:company_document_detail", args=[document.pk]))
                    self.assertContains(detail, reverse("tracker:company_document_download", args=[document.pk]))

                    download = self.client.get(reverse("tracker:company_document_download", args=[document.pk]))
                    self.assertEqual(download.status_code, 200)
                    self.assertEqual(download["Content-Type"], "application/pdf")
                    self.assertEqual(b"".join(download.streaming_content), b"conteudo privado")

                    self.client.force_login(self.other)
                    denied = self.client.get(reverse("tracker:company_document_download", args=[document.pk]))
                    self.assertEqual(denied.status_code, 404)

    def test_non_financial_documents_do_not_display_money_value(self):
        profile = self.create_company_fixture()
        document = CompanyDocument.objects.create(
            profile=profile,
            uploaded_by=self.user,
            title="Contrato sem valor visivel",
            document_type="contract",
            issue_date=date(2026, 6, 22),
            extracted_total=Decimal("987.65"),
        )

        list_response = self.client.get(reverse("tracker:company_documents"))
        detail_response = self.client.get(reverse("tracker:company_document_detail", args=[document.pk]))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(list_response, "Contrato sem valor visivel")
        self.assertContains(detail_response, "Contrato sem valor visivel")
        self.assertNotContains(list_response, "987.65")
        self.assertNotContains(detail_response, "987.65")

    def test_other_user_cannot_export_company_package(self):
        self.create_company_fixture()

        self.client.force_login(self.other)
        response = self.client.get(reverse("tracker:company_export_monthly", args=[2026, 6]))

        self.assertEqual(response.status_code, 404)

    def test_mileage_calculator_records_trip_without_creating_expense(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()

        response = self.client.post(
            reverse("tracker:company_mileage_calculator"),
            data={
                "employee": employee.id,
                "vehicle": vehicle.id,
                "trip_date": "2026-06-12",
                "origin": "Lisboa",
                "destination": "Porto",
                "purpose": "Consulta externa",
                "kilometers": "100",
                "rate_per_km": "0.36",
                "notes": "Teste",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("tracker:company_mileage_calculator"), response["Location"])
        mileage = CompanyMileageExpense.objects.get(profile=profile)
        self.assertEqual(mileage.total_amount, Decimal("36.00"))
        self.assertIsNone(mileage.financial_record)
        self.assertFalse(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source="mileage",
            ).exists()
        )

    def test_mileage_calculator_renders_history_context(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        vehicle = profile.vehicles.first()
        CompanyMileageExpense.objects.create(
            profile=profile,
            employee=employee,
            vehicle=vehicle,
            trip_date=now().date() - timedelta(days=5),
            origin="Lisboa",
            destination="Porto",
            purpose="Consulta externa",
            kilometers=Decimal("120.00"),
            rate_per_km=Decimal("0.3600"),
            total_amount=Decimal("43.20"),
        )

        response = self.client.get(reverse("tracker:company_mileage_calculator"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Últimos 30 dias")
        self.assertContains(response, "43.20 €")
        self.assertContains(response, "120.00 km")
        self.assertContains(response, "Viatura propria")
        self.assertContains(response, "Dra Medica")

    def test_payroll_calculator_creates_scheduled_records(self):
        profile = self.create_company_fixture()
        employee = profile.employees.first()
        bank_account = profile.bank_accounts.first()

        response = self.client.post(
            reverse("tracker:company_payroll_calculator"),
            data={
                "employee": employee.id,
                "payment_kind": "salary",
                "period_month": "2026-06-01",
                "gross_amount": "1000.00",
                "taxable_allowances": "0.00",
                "non_taxable_allowances": "0.00",
                "subject_to_social_security": "on",
                "employee_social_security_rate": "11.00",
                "employer_social_security_rate": "23.75",
                "withholding_rate": "10.00",
                "due_date": "2026-06-30",
                "bank_account": bank_account.id,
                "create_scheduled_records": "on",
                "notes": "Junho",
            },
        )

        self.assertEqual(response.status_code, 302)
        calculation = CompanyPayrollCalculation.objects.get(profile=profile, payment_kind="salary")
        self.assertEqual(calculation.employee_social_security_amount, Decimal("110.00"))
        self.assertEqual(calculation.employer_social_security_amount, Decimal("237.50"))
        self.assertEqual(calculation.withholding_amount, Decimal("100.00"))
        self.assertEqual(calculation.net_payment_amount, Decimal("790.00"))
        self.assertEqual(calculation.total_company_cost, Decimal("1237.50"))
        self.assertIsNotNone(calculation.net_payment_record)
        self.assertIsNotNone(calculation.social_security_record)
        self.assertIsNotNone(calculation.withholding_record)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(profile=profile, is_scheduled=True).count(),
            3,
        )

    def test_scheduled_transaction_execution_updates_bank_balance_once(self):
        profile = self.create_company_fixture()
        bank_account = profile.bank_accounts.first()
        bank_account.current_balance = Decimal("1000.00")
        bank_account.save(update_fields=["current_balance"])
        scheduled_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Pagamento previsto",
            issue_date=date(2026, 6, 20),
            due_date=date(2026, 6, 30),
            total_amount=Decimal("125.00"),
            amount_without_vat=Decimal("125.00"),
            category="Fornecedor",
            bank_account=bank_account,
            payment_status="unpaid",
            is_scheduled=True,
            scheduled_for=date(2026, 6, 30),
        )

        response = self.client.post(
            reverse("tracker:company_scheduled_transactions"),
            data={"record_ids": [scheduled_record.id]},
        )
        self.assertEqual(response.status_code, 302)
        bank_account.refresh_from_db()
        scheduled_record.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("875.00"))
        self.assertEqual(scheduled_record.payment_status, "paid")
        self.assertFalse(scheduled_record.is_scheduled)
        self.assertIsNotNone(scheduled_record.bank_reconciled_at)

        second_response = self.client.post(
            reverse("tracker:company_scheduled_transactions"),
            data={"record_ids": [scheduled_record.id]},
        )
        self.assertEqual(second_response.status_code, 302)
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("875.00"))

    def test_recurring_scheduled_transaction_creates_next_instance(self):
        profile = self.create_company_fixture()
        bank_account = profile.bank_accounts.first()
        scheduled_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Renda mensal",
            issue_date=date(2026, 6, 1),
            due_date=date(2026, 6, 30),
            total_amount=Decimal("750.00"),
            amount_without_vat=Decimal("750.00"),
            category="Renda",
            bank_account=bank_account,
            payment_status="unpaid",
            is_scheduled=True,
            scheduled_for=date(2026, 6, 30),
            recurrence="monthly",
            recurrence_until=date(2026, 8, 31),
        )

        response = self.client.post(
            reverse("tracker:company_scheduled_transactions"),
            data={"record_ids": [scheduled_record.id]},
        )

        self.assertEqual(response.status_code, 302)
        scheduled_record.refresh_from_db()
        next_record = profile.financial_records.get(
            calculation_source="recurring",
            calculation_source_id=scheduled_record.pk,
        )
        self.assertFalse(scheduled_record.is_scheduled)
        self.assertEqual(scheduled_record.payment_status, "paid")
        self.assertTrue(next_record.is_scheduled)
        self.assertEqual(next_record.payment_status, "unpaid")
        self.assertEqual(next_record.scheduled_for, date(2026, 7, 30))
        self.assertEqual(next_record.recurrence, "monthly")

    def test_scheduled_page_shows_obligations_and_excludes_mileage_records(self):
        profile = self.create_company_fixture()
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Km antigo",
            issue_date=date(2026, 6, 12),
            due_date=date(2026, 6, 12),
            total_amount=Decimal("36.00"),
            amount_without_vat=Decimal("36.00"),
            category="Deslocações",
            payment_status="unpaid",
            is_scheduled=True,
            scheduled_for=date(2026, 6, 12),
            calculation_source="mileage",
        )
        CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type="imi_iuc",
            title="IUC viatura",
            due_date=date(2026, 7, 31),
            estimated_amount=Decimal("85.00"),
            recurrence="yearly",
        )

        response = self.client.get(reverse("tracker:company_scheduled_transactions"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "IUC viatura")
        self.assertContains(response, "Anual")
        self.assertNotContains(response, "Km antigo")


class TeamSplitFlowTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username="payer",
            email="payer@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.member = CustomUser.objects.create_user(
            username="member",
            email="member@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.team = Team.objects.create(
            name="Family",
            description="Family split",
            creator=self.owner,
        )
        self.team.users.add(self.owner, self.member)
        self.transaction = Transaction.objects.create(
            user=self.owner,
            description="Dinner",
            amount=Decimal("100.00"),
            category="food",
            team=self.team,
            transaction_type="expense",
        )

    def test_invalid_split_total_is_rejected(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "exact",
                f"amount_{self.owner.id}": "40.00",
                f"amount_{self.member.id}": "40.00",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Contribution.objects.filter(transaction=self.transaction).count(), 0)

    def test_valid_split_creates_notifications_and_contributions(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                f"amount_{self.owner.id}": "50.00",
                f"amount_{self.member.id}": "50.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Contribution.objects.filter(transaction=self.transaction).count(), 2)
        self.assertEqual(
            self.member.team_expense_alerts.filter(transaction=self.transaction, is_read=False).count(),
            1,
        )

    def test_settlement_reduces_outstanding_balance(self):
        Contribution.objects.create(transaction=self.transaction, user=self.owner, amount=Decimal("50.00"))
        Contribution.objects.create(transaction=self.transaction, user=self.member, amount=Decimal("50.00"))

        self.client.force_login(self.member)
        response = self.client.post(
            reverse("tracker:record_team_settlement", args=[self.team.team_code]),
            data={
                "to_user": self.owner.id,
                "amount": "20.00",
                "note": "MB Way",
            },
        )
        self.assertEqual(response.status_code, 302)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.member, members, pair_debts)
        owner_relation = next(row for row in relations if row["member"].id == self.owner.id)
        self.assertEqual(owner_relation["you_owe"], Decimal("50.00"))

        settlement = TeamSettlement.objects.get(team=self.team, from_user=self.member, to_user=self.owner)
        self.assertEqual(settlement.status, TeamSettlement.STATUS_PENDING)

        self.client.force_login(self.owner)
        confirm_response = self.client.post(
            reverse(
                "tracker:confirm_team_settlement_receipt",
                args=[self.team.team_code, settlement.id],
            )
        )
        self.assertEqual(confirm_response.status_code, 302)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.member, members, pair_debts)
        owner_relation = next(row for row in relations if row["member"].id == self.owner.id)
        self.assertEqual(owner_relation["you_owe"], Decimal("30.00"))

    def test_notifications_center_lists_expense_and_pending_settlement(self):
        self.client.force_login(self.owner)
        self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "exact",
                "include_payer_in_split": "on",
                f"amount_{self.owner.id}": "50.00",
                f"amount_{self.member.id}": "50.00",
            },
        )
        self.client.force_login(self.member)
        self.client.post(
            reverse("tracker:record_team_settlement", args=[self.team.team_code]),
            data={
                "to_user": self.owner.id,
                "amount": "20.00",
                "note": "MB Way",
            },
        )

        self.client.force_login(self.owner)
        response = self.client.get(reverse("tracker:notifications_center"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notifications")
        self.assertContains(response, self.team.name)
        self.assertContains(response, "Mark received")

    def test_expense_can_be_logged_by_me_but_paid_by_other_member(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "payer_id": self.member.id,
                "include_payer_in_split": "on",
                f"amount_{self.owner.id}": "50.00",
                f"amount_{self.member.id}": "50.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        paid_flags = {
            row.user_id: row.paid
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(paid_flags.get(self.member.id), True)
        self.assertEqual(paid_flags.get(self.owner.id), False)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.owner, members, pair_debts)
        member_relation = next(row for row in relations if row["member"].id == self.member.id)
        self.assertEqual(member_relation["you_owe"], Decimal("50.00"))

    def test_excluding_payer_from_split_assigns_full_amount_to_others(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "exact",
                "payer_id": self.owner.id,
                f"amount_{self.owner.id}": "0.00",
                f"amount_{self.member.id}": "100.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        rows = {
            row.user_id: row
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(rows[self.owner.id].amount, Decimal("0.00"))
        self.assertEqual(rows[self.owner.id].paid, True)
        self.assertEqual(rows[self.member.id].amount, Decimal("100.00"))
        self.assertEqual(rows[self.member.id].paid, False)

    def test_percentage_mode_splits_amount_by_percentages(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "percentage",
                "payer_id": self.owner.id,
                "include_payer_in_split": "on",
                f"percentage_{self.owner.id}": "25",
                f"percentage_{self.member.id}": "75",
            },
        )

        self.assertEqual(response.status_code, 302)
        rows = {
            row.user_id: row
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(rows[self.owner.id].amount, Decimal("25.00"))
        self.assertEqual(rows[self.owner.id].paid, True)
        self.assertEqual(rows[self.member.id].amount, Decimal("75.00"))
        self.assertEqual(rows[self.member.id].paid, False)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.owner, members, pair_debts)
        member_relation = next(row for row in relations if row["member"].id == self.member.id)
        self.assertEqual(member_relation["owes_you"], Decimal("75.00"))

    def test_shares_mode_splits_amount_by_weights(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "shares",
                "payer_id": self.member.id,
                "include_payer_in_split": "on",
                f"share_{self.owner.id}": "1",
                f"share_{self.member.id}": "3",
            },
        )

        self.assertEqual(response.status_code, 302)
        rows = {
            row.user_id: row
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(rows[self.owner.id].amount, Decimal("25.00"))
        self.assertEqual(rows[self.owner.id].paid, False)
        self.assertEqual(rows[self.member.id].amount, Decimal("75.00"))
        self.assertEqual(rows[self.member.id].paid, True)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.owner, members, pair_debts)
        member_relation = next(row for row in relations if row["member"].id == self.member.id)
        self.assertEqual(member_relation["you_owe"], Decimal("25.00"))
