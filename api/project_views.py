import json
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.utils.timezone import now
from rest_framework import permissions, status
from rest_framework.response import Response
from .performance import APIView

from tracker.forms import CompanyDocumentForm, CompanyFinancialRecordForm
from tracker.company_balance import save_manual_expense
from tracker.models import (
    CompanyDocument,
    CompanyFinancialRecord,
    CompanyMembership,
    Project,
    ProjectMember,
    ProjectMembershipInvitation,
    ProjectTax,
    Transaction,
)
from tracker.views import company_access_context, get_company_fiscal_settings, get_user_company_profile

from .views import (
    category_choice_payload,
    company_bank_account_payload,
    company_document_payload,
    company_profile_payload,
    company_record_payload,
    form_error_payload,
    money,
    simple_user_payload,
    sync_company_fiscal_obligations,
    translations_for_language,
)


class ProjectAccessError(Exception):
    pass


def decimal_value(raw, default=Decimal("0.00")):
    if raw in (None, ""):
        return default
    try:
        value = Decimal(str(raw).replace(",", ".")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ProjectAccessError("Indique um valor monetário válido.")
    if value < 0:
        raise ProjectAccessError("Os valores não podem ser negativos.")
    return value


def rate_value(raw, default=Decimal("0.0000")):
    if raw in (None, ""):
        return default
    try:
        value = Decimal(str(raw).replace(",", ".")).quantize(Decimal("0.0001"))
    except (InvalidOperation, ValueError):
        raise ProjectAccessError("Indique uma percentagem válida.")
    if value < 0 or value > 100:
        raise ProjectAccessError("A percentagem deve estar entre 0 e 100.")
    return value


def project_tax_calculation(base_amount, tax_type, rate):
    tax_amount = (base_amount * rate / Decimal("100.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total_amount = base_amount - tax_amount if tax_type == "withholding" else base_amount + tax_amount
    return tax_amount, total_amount


def inferred_rate(base_amount, amount):
    if not base_amount:
        return Decimal("0.0000")
    return (amount * Decimal("100.00") / base_amount).quantize(Decimal("0.0001"))


def sync_company_record_project_taxes(record, created_by):
    """Keep a company's project tax lines in sync with its calculated record totals."""
    if not record.project_id:
        return
    base_amount = record.amount_without_vat
    for tax_type, amount in (("vat", record.vat_amount), ("withholding", record.withholding_amount)):
        tax = record.project_tax_sources.filter(tax_type=tax_type, status="charged").first()
        if amount <= 0:
            if tax:
                tax.delete()
            continue
        tax_label = dict(ProjectTax.TAX_TYPE_CHOICES)[tax_type]
        values = {
            "description": f"{tax_label} - {record.description}"[:220],
            "entity": "Autoridade Tributária",
            "base_amount": base_amount,
            "rate": inferred_rate(base_amount, amount),
            "amount": amount,
            "due_date": record.due_date,
            "created_by": created_by,
        }
        if tax:
            for key, value in values.items():
                setattr(tax, key, value)
            tax.save(update_fields=[*values, "updated_at"])
        else:
            ProjectTax.objects.create(
                project=record.project,
                tax_type=tax_type,
                source_company_record=record,
                **values,
            )


def project_date(raw):
    if raw in (None, ""):
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        raise ProjectAccessError("Indique uma data válida.")


def request_list(data, key):
    if hasattr(data, "getlist"):
        values = data.getlist(key)
    else:
        values = data.get(key, [])
    if not isinstance(values, list):
        values = [values]
    if len(values) == 1 and isinstance(values[0], str):
        try:
            parsed = json.loads(values[0])
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, list):
            values = parsed
    return [str(value) for value in values if str(value).strip()]


def project_scope(project):
    return "company" if project.company_profile_id else "personal"


def accessible_company_projects(profile, user):
    access = company_access_context(user, profile)
    if access.get("is_owner") or access.get("can_manage_members"):
        return profile.projects.all()
    return profile.projects.filter(memberships__user=user, memberships__user__company_memberships__is_active=True).distinct()


def company_project_access(request, project_id, write=False, members=False):
    profile = get_user_company_profile(request)
    if profile is None:
        raise ProjectAccessError("Crie primeiro o perfil da empresa.")
    project = accessible_company_projects(profile, request.user).filter(pk=project_id).first()
    if project is None:
        raise ProjectAccessError("Projeto não encontrado.")
    access = company_access_context(request.user, profile)
    membership = project.memberships.filter(user=request.user).first()
    is_admin = bool(access.get("is_owner") or access.get("can_manage_members"))
    if members and not is_admin:
        raise ProjectAccessError("Apenas administradores podem gerir os membros do projeto.")
    if write and not is_admin and not (membership and membership.role == "editor"):
        raise ProjectAccessError("Não tem permissão para alterar este projeto.")
    return profile, project, access, membership, is_admin


def personal_project_access(request, project_id, write=False, members=False):
    project = (
        Project.objects
        .filter(pk=project_id, company_profile__isnull=True)
        .filter(Q(user=request.user) | Q(memberships__user=request.user))
        .distinct()
        .first()
    )
    if project is None:
        raise ProjectAccessError("Projeto não encontrado.")
    is_owner = project.user_id == request.user.id
    membership = project.memberships.filter(user=request.user).first()
    if members and not is_owner:
        raise ProjectAccessError("Apenas o proprietário pode gerir os membros do projeto.")
    if write and not is_owner and not (membership and membership.role == "editor"):
        raise ProjectAccessError("Não tem permissão para alterar este projeto.")
    return project, is_owner, membership


def personal_project(request, project_id, write=False, members=False):
    return personal_project_access(request, project_id, write=write, members=members)[0]


def tax_payload(tax):
    source_movement_id = tax.source_transaction_id or tax.source_company_record_id
    return {
        "id": tax.pk,
        "taxType": tax.tax_type,
        "taxTypeLabel": tax.get_tax_type_display(),
        "description": str(tax.description or ""),
        "entity": str(tax.entity or ""),
        "baseAmount": money(tax.base_amount),
        "rate": str(tax.rate),
        "amount": money(tax.amount),
        "status": tax.status,
        "statusLabel": tax.get_status_display(),
        "dueDate": tax.due_date.isoformat() if tax.due_date else None,
        "paidDate": tax.paid_date.isoformat() if tax.paid_date else None,
        "movementId": tax.transaction_id or tax.company_record_id or source_movement_id,
        "sourceMovementId": source_movement_id,
    }


def personal_transaction_payload(transaction):
    signed = transaction.amount if transaction.transaction_type == "add" else -transaction.amount
    calculated_taxes = [tax for tax in transaction.project_tax_sources.all() if tax.base_amount > 0]
    calculated_tax = calculated_taxes[0] if calculated_taxes else None
    tax_amount = sum((tax.amount for tax in calculated_taxes), Decimal("0.00"))
    return {
        "id": transaction.transaction_hash,
        "description": str(transaction.description or ""),
        "category": transaction.category,
        "amount": money(transaction.amount),
        "baseAmount": money(calculated_tax.base_amount if calculated_tax else transaction.amount),
        "totalAmount": money(transaction.amount),
        "taxType": calculated_tax.tax_type if calculated_tax else "none",
        "taxTypeLabel": calculated_tax.get_tax_type_display() if calculated_tax else "",
        "taxRate": str(calculated_tax.rate) if calculated_tax else "0.0000",
        "taxAmount": money(tax_amount),
        "signedAmount": money(signed),
        "transactionType": transaction.transaction_type,
        "date": transaction.date.isoformat(),
        "url": f"/tracker/edit-transaction/{transaction.transaction_hash}/",
    }


def project_summary(project):
    if project.user_id:
        transactions = project.transactions.all()
        income = transactions.filter(transaction_type="add").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        spent = transactions.filter(transaction_type="expense").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    else:
        records = project.financial_records.filter(settlement_parent__isnull=True)
        income = records.filter(record_type="income").aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
        spent = records.filter(record_type__in=["expense", "payroll", "tax"]).aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    taxes = project.taxes.exclude(status="cancelled")
    charged = taxes.filter(status="charged").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    paid = taxes.filter(status="paid").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    if project.company_profile_id:
        record_tax_totals = project.financial_records.filter(
            settlement_parent__isnull=True,
            project_tax_sources__isnull=True,
            project_taxes__isnull=True,
        ).exclude(record_type="transfer").aggregate(
            vat=Sum("vat_amount"),
            withholding=Sum("withholding_amount"),
            paid_tax=Sum("total_amount", filter=Q(record_type="tax", payment_status="paid")),
        )
        charged += (record_tax_totals["vat"] or Decimal("0.00")) + (record_tax_totals["withholding"] or Decimal("0.00"))
        paid += record_tax_totals["paid_tax"] or Decimal("0.00")
    return {
        "budget": money(project.budget),
        "income": money(income),
        "spent": money(spent),
        "remaining": money(project.budget - spent),
        "taxesCharged": money(charged),
        "taxesPaid": money(paid),
    }


def project_payload(project, request, include_details=True):
    scope = project_scope(project)
    summary = project_summary(project)
    payload = {
        "id": project.pk,
        "scope": scope,
        "name": str(project.name or ""),
        "description": str(project.description or ""),
        "budget": money(project.budget),
        "sourceAccount": str(project.source_account or "") if scope == "personal" else (
            str(project.company_bank_account.label or "") if project.company_bank_account else ""
        ),
        "sourceAccountId": project.company_bank_account_id,
        "showInMainMovements": project.show_in_main_movements,
        "status": project.status,
        "statusLabel": project.get_status_display(),
        "startDate": project.start_date.isoformat() if project.start_date else None,
        "endDate": project.end_date.isoformat() if project.end_date else None,
        "summary": summary,
        "canEdit": scope == "personal",
    }
    if scope == "company":
        access = company_access_context(request.user, project.company_profile)
        membership = project.memberships.filter(user=request.user).first()
        is_admin = bool(access.get("is_owner") or access.get("can_manage_members"))
        payload["canEdit"] = is_admin or bool(membership and membership.role == "editor")
        payload["canManageMembers"] = is_admin
        payload["members"] = [
            {
                "id": member.user_id,
                "username": member.user.username,
                "email": member.user.email or "",
                "role": member.role,
            }
            for member in project.memberships.select_related("user").all()
        ]
        payload["availableMembers"] = [
            simple_user_payload(membership.user)
            for membership in project.company_profile.memberships.select_related("user").filter(is_active=True).order_by("user__username")
        ]
        payload["bankAccounts"] = [company_bank_account_payload(account) for account in project.company_profile.bank_accounts.all()]
    else:
        membership = project.memberships.filter(user=request.user).first()
        is_owner = project.user_id == request.user.id
        payload["owner"] = simple_user_payload(project.user)
        payload["canEdit"] = is_owner or bool(membership and membership.role == "editor")
        payload["canManageMembers"] = is_owner
        payload["members"] = [
            {
                "id": member.user_id,
                "username": member.user.username,
                "email": member.user.email or "",
                "role": member.role,
            }
            for member in project.memberships.select_related("user").all()
        ]
        if is_owner:
            pending_invitations = project.membership_invitations.filter(
                status=ProjectMembershipInvitation.STATUS_PENDING,
            ).select_related("invited_user", "invited_by")[:100]
            payload["pendingInvitations"] = [project_invitation_payload(invitation) for invitation in pending_invitations]
    if include_details:
        if scope == "personal":
            payload["transactions"] = [
                personal_transaction_payload(item)
                for item in project.transactions.prefetch_related("project_tax_sources").all()[:100]
            ]
        else:
            payload["records"] = [company_record_payload(item) for item in project.financial_records.select_related("counterparty", "bank_account", "document").all()[:100]]
            payload["documents"] = [company_document_payload(item) for item in project.company_documents.select_related("counterparty").all()[:100]]
        payload["taxes"] = [tax_payload(tax) for tax in project.taxes.all()[:100]]
    return payload


def project_invitation_payload(invitation):
    return {
        "id": invitation.pk,
        "projectId": invitation.project_id,
        "projectName": str(invitation.project.name or ""),
        "invitedUsername": invitation.invited_user.username,
        "invitedIdentifier": str(invitation.invited_identifier or ""),
        "invitedByUsername": invitation.invited_by.username if invitation.invited_by else "",
        "role": invitation.role,
        "roleLabel": invitation.get_role_display(),
        "status": invitation.status,
        "createdAt": invitation.created_at.isoformat() if invitation.created_at else None,
        "respondedAt": invitation.responded_at.isoformat() if invitation.responded_at else None,
    }


def project_error(error):
    return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)


def project_fields(data, project=None, company_profile=None):
    values = {
        "name": str(data.get("name") or (project.name if project else "")).strip(),
        "description": str(data.get("description") or (project.description if project else "")),
        "budget": decimal_value(data.get("budget"), project.budget if project else Decimal("0.00")),
        "show_in_main_movements": str(data.get("show_in_main_movements", project.show_in_main_movements if project else True)).lower() in {"1", "true", "yes", "on"},
        "status": str(data.get("status") or (project.status if project else "active")),
        "start_date": project_date(data.get("start_date", project.start_date if project else None)),
        "end_date": project_date(data.get("end_date", project.end_date if project else None)),
    }
    if not values["name"]:
        raise ProjectAccessError("Indique o nome do projeto.")
    if values["status"] not in dict(Project.STATUS_CHOICES):
        raise ProjectAccessError("Estado de projeto inválido.")
    if values["start_date"] and values["end_date"] and values["end_date"] < values["start_date"]:
        raise ProjectAccessError("A data final não pode ser anterior à data inicial.")
    if company_profile is None:
        values["source_account"] = str(data.get("source_account") or (project.source_account if project else "")).strip()
    else:
        account_id = str(data.get("company_bank_account") or data.get("source_account_id") or (project.company_bank_account_id if project else ""))
        if account_id and not account_id.isdigit():
            raise ProjectAccessError("Conta bancária inválida.")
        account = company_profile.bank_accounts.filter(pk=account_id).first() if account_id else None
        if account_id and account is None:
            raise ProjectAccessError("A conta bancária não pertence à empresa.")
        values["company_bank_account"] = account
    return values


def set_project_members(project, request, data):
    raw_ids = request_list(data, "members")
    ids = {int(value) for value in raw_ids if value.isdigit()}
    active = {
        membership.user_id: membership
        for membership in project.company_profile.memberships.filter(is_active=True)
    }
    if not ids.issubset(active):
        raise ProjectAccessError("Só pode incluir utilizadores ativos da empresa.")
    role = str(data.get("member_role") or "editor")
    if role not in dict(ProjectMember.ROLE_CHOICES):
        raise ProjectAccessError("Perfil de projeto inválido.")
    ProjectMember.objects.filter(project=project).exclude(user_id__in=ids).delete()
    for user_id in ids:
        ProjectMember.objects.update_or_create(
            project=project,
            user_id=user_id,
            defaults={"role": role, "added_by": request.user},
        )


def settle_project_tax(project, tax, request):
    if tax.status == "paid" and (tax.transaction_id or tax.company_record_id):
        return
    paid_on = tax.paid_date or now().date()
    if project.user_id:
        movement = Transaction.objects.create(
            user=project.user,
            description=f"Imposto do projeto: {tax.description}",
            amount=tax.amount,
            category="tax",
            transaction_type="expense",
            project=project,
        )
        tax.transaction = movement
    else:
        movement = CompanyFinancialRecord.objects.create(
            profile=project.company_profile,
            created_by=request.user,
            project=project,
            record_type="tax",
            description=f"Imposto do projeto: {tax.description}",
            issue_date=paid_on,
            due_date=tax.due_date,
            payment_date=paid_on,
            amount_without_vat=tax.amount,
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=tax.amount,
            category="Impostos de projeto",
            cost_center=project.cost_center.name,
            payment_status="paid",
            accounting_status="to_review",
            bank_account=project.company_bank_account,
            fiscal_breakdown={},
        )
        tax.company_record = movement
    tax.status = "paid"
    tax.paid_date = paid_on
    tax.save(update_fields=["status", "paid_date", "transaction", "company_record", "updated_at"])


class PersonalProjectListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        projects = (
            Project.objects
            .filter(company_profile__isnull=True)
            .filter(Q(user=request.user) | Q(memberships__user=request.user))
            .distinct()
        )
        return Response({"scope": "personal", "projects": [project_payload(project, request, False) for project in projects]})

    def post(self, request):
        try:
            values = project_fields(request.data)
            project = Project(user=request.user, **values)
            project.full_clean()
            project.save()
        except (ProjectAccessError, ValueError) as error:
            return project_error(error)
        return Response({"project": project_payload(project, request)}, status=status.HTTP_201_CREATED)


class PersonalProjectDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        try:
            project = personal_project(request, pk)
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"project": project_payload(project, request)})

    def patch(self, request, pk):
        try:
            project = personal_project(request, pk, write=True)
            values = project_fields(request.data, project=project)
            for key, value in values.items():
                setattr(project, key, value)
            project.full_clean()
            project.save()
        except (ProjectAccessError, ValueError) as error:
            return project_error(error)
        return Response({"project": project_payload(project, request)})

    def delete(self, request, pk):
        try:
            project = personal_project(request, pk, write=True, members=True)
        except ProjectAccessError as error:
            return project_error(error)
        project.status = "archived"
        project.save(update_fields=["status", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class PersonalProjectTransactionsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            project = personal_project(request, pk, write=True)
            base_amount = decimal_value(request.data.get("amount"))
            description = str(request.data.get("description") or "").strip()
            if not description:
                raise ProjectAccessError("Indique uma descrição para o movimento.")
            transaction_type = str(request.data.get("transaction_type") or "expense")
            if transaction_type not in {"expense", "add"}:
                raise ProjectAccessError("Tipo de movimento inválido.")
            tax_type = str(request.data.get("tax_type") or "none")
            valid_tax_types = {value for value, _label in ProjectTax.TAX_TYPE_CHOICES}
            if tax_type != "none" and tax_type not in valid_tax_types:
                raise ProjectAccessError("Tipo de imposto inválido.")
            tax_rate = rate_value(request.data.get("tax_rate")) if tax_type != "none" else Decimal("0.0000")
            tax_amount, total_amount = project_tax_calculation(base_amount, tax_type, tax_rate)
            with db_transaction.atomic():
                movement = Transaction.objects.create(
                    user=request.user,
                    project=project,
                    description=description,
                    amount=total_amount,
                    category=str(request.data.get("category") or "project")[:50],
                    transaction_type=transaction_type,
                )
                if tax_type != "none" and tax_amount > 0:
                    tax_label = dict(ProjectTax.TAX_TYPE_CHOICES)[tax_type]
                    ProjectTax.objects.create(
                        project=project,
                        tax_type=tax_type,
                        description=(str(request.data.get("tax_description") or "").strip() or f"{tax_label} - {description}")[:220],
                        entity=str(request.data.get("tax_entity") or "").strip(),
                        base_amount=base_amount,
                        rate=tax_rate,
                        amount=tax_amount,
                        due_date=project_date(request.data.get("tax_due_date")),
                        source_transaction=movement,
                        created_by=request.user,
                    )
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"transaction": personal_transaction_payload(movement), "project": project_payload(project, request)}, status=status.HTTP_201_CREATED)


class PersonalProjectInvitationView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            project = personal_project(request, pk, members=True)
            identifier = str(request.data.get("user_identifier") or "").strip()
            if not identifier:
                raise ProjectAccessError("Indique o email ou nome de utilizador do convidado.")
            role = str(request.data.get("role") or "viewer").strip().lower()
            if role not in dict(ProjectMember.ROLE_CHOICES):
                raise ProjectAccessError("Permissão de projeto inválida.")
            invited_user = get_user_model().objects.filter(username__iexact=identifier).first()
            if invited_user is None and "@" in identifier:
                # Email is encrypted at rest, so compare decrypted values without exposing a user list.
                for candidate in get_user_model().objects.only("id", "email"):
                    if str(candidate.email or "").casefold() == identifier.casefold():
                        invited_user = candidate
                        break
            if invited_user is None:
                raise ProjectAccessError("Não foi encontrado um utilizador com esse email ou nome de utilizador.")
            if invited_user.pk == request.user.pk:
                raise ProjectAccessError("O proprietário já tem acesso ao projeto.")
            if project.memberships.filter(user=invited_user).exists():
                raise ProjectAccessError("Este utilizador já pertence ao projeto.")
            if project.membership_invitations.filter(
                invited_user=invited_user,
                status=ProjectMembershipInvitation.STATUS_PENDING,
            ).exists():
                raise ProjectAccessError("Já existe um convite pendente para este utilizador.")
            invitation = ProjectMembershipInvitation.objects.create(
                project=project,
                invited_user=invited_user,
                invited_identifier=identifier,
                role=role,
                invited_by=request.user,
            )
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"invitation": project_invitation_payload(invitation)}, status=status.HTTP_201_CREATED)


class ProjectInvitationRespondView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, invitation_id):
        invitation = ProjectMembershipInvitation.objects.select_related(
            "project", "project__user", "invited_user", "invited_by",
        ).filter(pk=invitation_id, invited_user=request.user).first()
        if invitation is None:
            return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
        action = str(request.data.get("action") or "").strip().lower()
        try:
            if action == "accept":
                invitation.accept(request.user)
            elif action == "decline":
                invitation.decline(request.user)
            else:
                return Response({"detail": "Escolha aceitar ou recusar."}, status=status.HTTP_400_BAD_REQUEST)
        except ValidationError as error:
            return Response({"detail": " ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "invitation": project_invitation_payload(invitation),
            "project": project_payload(invitation.project, request, include_details=False) if invitation.status == ProjectMembershipInvitation.STATUS_ACCEPTED else None,
        })


class ProjectTaxesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _project(self, request, pk, company=False, write=False):
        if company:
            return company_project_access(request, pk, write=write)[1]
        return personal_project(request, pk, write=write)

    def get(self, request, pk, company=False):
        try:
            project = self._project(request, pk, company=company)
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"taxes": [tax_payload(tax) for tax in project.taxes.all()]})

    def post(self, request, pk, company=False):
        try:
            project = self._project(request, pk, company=company, write=True)
            if company and not company_access_context(request.user, project.company_profile)["can_manage_records"]:
                raise ProjectAccessError("Não tem permissão para gerir movimentos da empresa.")
            amount = decimal_value(request.data.get("amount"))
            description = str(request.data.get("description") or "").strip()
            if not description:
                raise ProjectAccessError("Indique uma descrição para o imposto.")
            status_value = str(request.data.get("status") or "charged")
            if status_value not in dict(ProjectTax.STATUS_CHOICES):
                raise ProjectAccessError("Estado do imposto inválido.")
            tax_type = str(request.data.get("tax_type") or "other")
            if tax_type not in dict(ProjectTax.TAX_TYPE_CHOICES):
                raise ProjectAccessError("Tipo de imposto inválido.")
            tax = ProjectTax.objects.create(
                project=project,
                tax_type=tax_type,
                description=description,
                entity=str(request.data.get("entity") or "").strip(),
                base_amount=decimal_value(request.data.get("base_amount")),
                rate=rate_value(request.data.get("rate")),
                amount=amount,
                status="charged",
                due_date=project_date(request.data.get("due_date")),
                created_by=request.user,
            )
            if status_value == "paid":
                with db_transaction.atomic():
                    settle_project_tax(project, tax, request)
        except (ProjectAccessError, ValueError) as error:
            return project_error(error)
        return Response({"tax": tax_payload(tax)}, status=status.HTTP_201_CREATED)


class ProjectTaxPaymentView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk, tax_id, company=False):
        try:
            project = company_project_access(request, pk, write=True)[1] if company else personal_project(request, pk, write=True)
            if company and not company_access_context(request.user, project.company_profile)["can_manage_records"]:
                raise ProjectAccessError("Não tem permissão para gerir movimentos da empresa.")
            tax = project.taxes.filter(pk=tax_id).first()
            if tax is None:
                raise ProjectAccessError("Imposto não encontrado.")
            with db_transaction.atomic():
                settle_project_tax(project, tax, request)
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"tax": tax_payload(tax), "project": project_payload(project, request)})


class CompanyProjectListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({"detail": "Crie primeiro o perfil da empresa."}, status=status.HTTP_404_NOT_FOUND)
        projects = accessible_company_projects(profile, request.user).select_related("company_bank_account")
        return Response({
            "scope": "company",
            "profile": company_profile_payload(profile, request),
            "projects": [project_payload(project, request, False) for project in projects],
        })

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Não tem permissão para criar projetos."}, status=status.HTTP_403_FORBIDDEN)
        try:
            with db_transaction.atomic():
                values = project_fields(request.data, company_profile=profile)
                project = Project(company_profile=profile, **values)
                project.full_clean()
                project.save()
                set_project_members(project, request, request.data)
        except (ProjectAccessError, ValueError) as error:
            return project_error(error)
        return Response({"project": project_payload(project, request)}, status=status.HTTP_201_CREATED)


class CompanyProjectDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        try:
            project = company_project_access(request, pk)[1]
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"project": project_payload(project, request)})

    def patch(self, request, pk):
        try:
            profile, project, _access, _membership, is_admin = company_project_access(request, pk, write=True)
            with db_transaction.atomic():
                values = project_fields(request.data, project=project, company_profile=profile)
                for key, value in values.items():
                    setattr(project, key, value)
                project.full_clean()
                project.save()
                if "members" in request.data and not is_admin:
                    raise ProjectAccessError("Apenas administradores podem alterar membros.")
                if "members" in request.data:
                    set_project_members(project, request, request.data)
        except (ProjectAccessError, ValueError) as error:
            return project_error(error)
        return Response({"project": project_payload(project, request)})

    def delete(self, request, pk):
        try:
            project = company_project_access(request, pk, write=True)[1]
        except ProjectAccessError as error:
            return project_error(error)
        project.status = "archived"
        project.save(update_fields=["status", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyProjectRecordsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        try:
            project = company_project_access(request, pk)[1]
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"records": [company_record_payload(record) for record in project.financial_records.select_related("counterparty", "bank_account", "document").all()]})

    def post(self, request, pk):
        try:
            profile, project, access, _membership, _is_admin = company_project_access(request, pk, write=True)
            if not access["can_manage_records"]:
                raise ProjectAccessError("Não tem permissão para gerir movimentos da empresa.")
            data = request.data.copy()
            data["project"] = str(project.pk)
            form = CompanyFinancialRecordForm(data, profile=profile)
            if not form.is_valid():
                return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
            record = form.save(commit=False)
            record.profile = profile
            record.created_by = request.user
            record.project = project
            save_manual_expense(record, creating=True)
            form.save_m2m()
            sync_company_record_project_taxes(record, request.user)
            settings_obj = get_company_fiscal_settings(profile)
            sync_company_fiscal_obligations(profile, settings_obj, record.issue_date.year, record.issue_date.month)
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"record": company_record_payload(record)}, status=status.HTTP_201_CREATED)


class CompanyProjectDocumentsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        try:
            project = company_project_access(request, pk)[1]
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"documents": [company_document_payload(document) for document in project.company_documents.select_related("counterparty").all()]})

    def post(self, request, pk):
        try:
            profile, project, access, _membership, _is_admin = company_project_access(request, pk, write=True)
            if not access["can_manage_documents"]:
                raise ProjectAccessError("Não tem permissão para gerir documentos da empresa.")
            document_id = str(request.data.get("document_id") or "")
            if document_id.isdigit():
                document = profile.documents.filter(pk=document_id).first()
                if document is None:
                    raise ProjectAccessError("Documento não encontrado.")
                document.project = project
                document.save(update_fields=["project"])
            else:
                data = request.data.copy()
                data["project"] = str(project.pk)
                form = CompanyDocumentForm(data, request.FILES, profile=profile)
                if not form.is_valid():
                    return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
                document = form.save(commit=False)
                document.profile = profile
                document.uploaded_by = request.user
                document.project = project
                document.save()
                form.save_m2m()
        except ProjectAccessError as error:
            return project_error(error)
        return Response({"document": company_document_payload(document)}, status=status.HTTP_201_CREATED)


class PersonalProjectsTransactionsOptionsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({
            "categoryChoices": category_choice_payload(getattr(request.user, "language", "en")),
            "transactionTypeChoices": [
                {"code": "expense", "label": translations.get("project_expense", "Despesa")},
                {"code": "add", "label": translations.get("project_income", "Entrada")},
            ],
        })
