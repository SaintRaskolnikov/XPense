from django.core.exceptions import ValidationError
from django.core import signing
from django.db import transaction
from django.utils.timezone import now
from rest_framework import serializers, status
from rest_framework.response import Response

from .company_services import close_settled_invoice_services, profile_for_request, sync_fiscal
from .performance import APIView
from tracker.models import CompanyFinancialRecord
from tracker.views import company_access_context, reverse_company_financial_record_execution


class ReconcileInput(serializers.Serializer):
    duplicate_id = serializers.IntegerField(min_value=1)
    confirm = serializers.BooleanField(default=False)
    same_payment = serializers.BooleanField(default=False)
    preview_token = serializers.CharField(required=False, allow_blank=True)


def describe(record):
    return {
        "id": record.pk,
        "description": str(record.description),
        "counterparty": str(record.counterparty.name) if record.counterparty_id else "",
        "counterpartyTaxId": str(record.counterparty_tax_id or ""),
        "project": str(record.project.name) if record.project_id else "",
        "issueDate": record.issue_date.isoformat(),
        "dueDate": record.due_date.isoformat() if record.due_date else None,
        "paymentDate": record.payment_date.isoformat() if record.payment_date else None,
        "paymentStatus": record.payment_status,
        "account": str(record.bank_account.label) if record.bank_account_id else "",
        "base": str(record.amount_without_vat),
        "vat": str(record.vat_amount),
        "withholding": str(record.withholding_amount),
        "total": str(record.total_amount),
        "documentId": record.document_id,
        "invoiceNumber": str(record.invoice_number or ""),
        "serviceKind": record.service_kind,
        "previouslySettled": str(record.previously_settled_amount) if record.previously_settled_amount is not None else None,
        "payments": [{"date": entry["date"], "amount": entry["amount"]} for entry in record.settlement_history],
        "serviceInvoiceCount": record.service_invoices.count(),
        "serviceReceiptCount": record.service_receipts.filter(voided_at__isnull=True).count(),
        "notes": str(record.notes or ""),
    }


def validate_pair(primary, duplicate):
    if primary.pk == duplicate.pk or primary.merged_into_id or duplicate.merged_into_id or duplicate.merged_records.exists():
        raise ValidationError("Selecione dois movimentos distintos que ainda não tenham sido unificados.")
    if any(record.record_type != "income" or record.settlement_parent_id or record.is_scheduled for record in (primary, duplicate)):
        raise ValidationError("Só é possível unificar movimentos de receita não agendados e que não sejam parcelas.")
    if any(record.payment_status == "cancelled" for record in (primary, duplicate)):
        raise ValidationError("Um movimento anulado não pode ser unificado.")
    if duplicate.calculation_source not in {"", "qr_invoice", "service_receipt"}:
        raise ValidationError("Este movimento tem uma origem automática que precisa de revisão antes da unificação.")
    if any(getattr(primary, field) != getattr(duplicate, field) for field in (
        "amount_without_vat", "vat_amount", "withholding_amount", "total_amount", "issue_date",
    )):
        raise ValidationError("As datas e os valores fiscais dos movimentos não coincidem. Reveja-os antes de unificar.")
    for field in ("counterparty_id", "document_id", "project_id", "invoice_number", "counterparty_tax_id"):
        first, second = getattr(primary, field), getattr(duplicate, field)
        if first and second and first != second:
            raise ValidationError("Os movimentos têm entidades, documentos ou dados de faturação diferentes. Reveja-os antes de unificar.")
    if duplicate.settlement_history or duplicate.settlement_movements.exists() or duplicate.payment_status == "partial":
        raise ValidationError("O movimento duplicado tem parcelas; reveja-as antes de unificar.")
    if duplicate.balance_amount and not duplicate.balance_account_id:
        raise ValidationError("O efeito bancário do movimento duplicado não tem conta associada. Reveja-o antes de unificar.")
    if duplicate.balance_amount and (
        duplicate.balance_account_id != duplicate.bank_account_id or duplicate.balance_amount != duplicate.total_amount
    ):
        raise ValidationError("O efeito bancário do movimento duplicado não corresponde ao seu valor e conta. Reveja-o antes de unificar.")
    if duplicate.payment_status != "paid" and (duplicate.balance_amount or duplicate.executed_at):
        raise ValidationError("O movimento pendente tem um efeito bancário registado. Reveja-o antes de unificar.")
    if duplicate.bank_reconciled_at or duplicate.bank_statement_lines.filter(status="matched").exists() or duplicate.bank_statement_allocations.exists():
        raise ValidationError("O movimento duplicado está reconciliado com o banco; retire a reconciliação antes de continuar.")
    if (duplicate.service_receipts.filter(voided_at__isnull=True).exists()
            or duplicate.reimbursements.exists() or duplicate.project_taxes.exists()
            or duplicate.project_tax_sources.exists() or duplicate.mileage_calculations.exists()
            or duplicate.payroll_net_sources.exists() or duplicate.payroll_social_security_sources.exists()
            or duplicate.payroll_withholding_sources.exists()
            or duplicate.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction", "qr_withholding"}):
        raise ValidationError("O movimento duplicado tem outras associações que precisam de revisão antes da unificação.")
    if duplicate.service_invoices.exists() and (primary.service_invoices.exists() or primary.service_receipts.filter(voided_at__isnull=True).exists()):
        raise ValidationError("Ambos os movimentos têm associações de serviços. Reveja-as antes de unificar.")
    document_id = primary.document_id or duplicate.document_id
    if duplicate.service_invoices.exclude(document__isnull=True).exclude(document_id=document_id).exists():
        raise ValidationError("O documento da fatura não corresponde ao movimento principal.")
    if duplicate.payment_status == "paid":
        if (primary.payment_status != "paid" or primary.settlement_history
                or not primary.payment_date or primary.payment_date != duplicate.payment_date
                or not primary.bank_account_id or primary.bank_account_id != duplicate.bank_account_id):
            raise ValidationError("Para pagamentos duplicados, escolha como principal o movimento pago com a mesma data e conta, sem parcelas.")
class CompanyRecordReconcileView(APIView):
    def post(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ReconcileInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            with transaction.atomic():
                profile.__class__.objects.select_for_update().get(pk=profile.pk)
                records = {record.pk: record for record in profile.financial_records.select_for_update().filter(
                    pk__in=[pk, data["duplicate_id"]],
                ).order_by("pk")}
                if pk not in records or data["duplicate_id"] not in records:
                    return Response({"detail": "Movimento não encontrado nesta empresa."}, status=404)
                primary, duplicate = records[pk], records[data["duplicate_id"]]
                validate_pair(primary, duplicate)
                if duplicate.document_id and not primary.document_id and not company_access_context(request.user, profile)["can_manage_documents"]:
                    return Response({"detail": "É necessária permissão para associar o documento."}, status=403)
                preview = {
                    "primary": describe(primary), "duplicate": describe(duplicate),
                    "duplicatePaid": duplicate.payment_status == "paid",
                    "balanceToReverse": str(duplicate.balance_amount if duplicate.balance_managed else duplicate.total_amount if duplicate.executed_at and duplicate.calculation_source == "service_receipt" else 0),
                }
                signature = {
                    "user": request.user.pk, "primary": primary.pk, "duplicate": duplicate.pk,
                    "primaryUpdated": primary.updated_at.isoformat(), "duplicateUpdated": duplicate.updated_at.isoformat(),
                    "primaryInvoices": list(primary.service_invoices.order_by("pk").values_list("pk", flat=True)),
                    "duplicateInvoices": list(duplicate.service_invoices.order_by("pk").values_list("pk", flat=True)),
                }
                if not data["confirm"]:
                    preview["previewToken"] = signing.dumps(signature, salt="record-duplicate-preview")
                    return Response(preview)
                try:
                    reviewed = signing.loads(data.get("preview_token", ""), salt="record-duplicate-preview", max_age=1800)
                except signing.BadSignature:
                    raise ValidationError("A revisão expirou ou é inválida. Reveja novamente os movimentos.")
                if reviewed != signature:
                    raise ValidationError("Os movimentos foram alterados desde a revisão. Reveja-os novamente.")
                if duplicate.payment_status == "paid" and not data["same_payment"]:
                    raise ValidationError("Confirme que os dois movimentos representam o mesmo pagamento.")
                if duplicate.payment_status == "paid":
                    reversal_account_id = duplicate.balance_account_id or duplicate.bank_account_id
                    reversed_amount = reverse_company_financial_record_execution(duplicate)
                    duplicate.merged_reversed_balance_amount = -reversed_amount
                    duplicate.merged_reversed_balance_account_id = reversal_account_id if reversed_amount else None
                for field in ("counterparty_id", "document_id", "project_id", "invoice_number", "series", "counterparty_tax_id", "due_date", "payment_method"):
                    if not getattr(primary, field) and getattr(duplicate, field):
                        setattr(primary, field, getattr(duplicate, field))
                primary.save(update_fields=["counterparty", "document", "project", "invoice_number", "series", "counterparty_tax_id", "due_date", "payment_method", "updated_at"])
                duplicate.service_invoices.update(record=primary)
                duplicate.merged_original_payment_status = duplicate.payment_status
                duplicate.payment_status = "cancelled"
                duplicate.merged_into = primary
                duplicate.merged_at = now()
                duplicate.merged_by = request.user
                duplicate.balance_account = None
                duplicate.balance_amount = 0
                duplicate.save(update_fields=[
                    "merged_original_payment_status", "payment_status", "merged_into", "merged_at",
                    "merged_by", "merged_reversed_balance_amount", "merged_reversed_balance_account",
                    "balance_account", "balance_amount", "updated_at",
                ])
                for invoice in primary.service_invoices.all():
                    if primary.payment_status == "paid":
                        close_settled_invoice_services(profile, invoice)
                sync_fiscal(profile, duplicate)
                sync_fiscal(profile, primary)
                if duplicate.payment_date and (duplicate.payment_date.year, duplicate.payment_date.month) != (duplicate.issue_date.year, duplicate.issue_date.month):
                    from .views import sync_company_fiscal_obligations
                    from tracker.views import get_company_fiscal_settings
                    sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), duplicate.payment_date.year, duplicate.payment_date.month)
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Movimentos unificados.", "primaryId": primary.pk, "duplicateId": duplicate.pk})
