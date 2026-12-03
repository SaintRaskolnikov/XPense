from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils.timezone import localdate
from rest_framework import serializers, status
from rest_framework.response import Response

from .performance import APIView
from .company_services import invoice_settled, profile_for_request, sync_fiscal
from tracker.company_qr import as_money
from tracker.forms import CompanyFinancialRecordForm
from tracker.models import (
    CompanyServiceAllocation,
    CompanyServiceInvoice,
    CompanyServiceInvoiceItem,
    CompanyServiceProcedure,
    CompanyServiceReceipt,
)
from tracker.views import company_access_context, execute_company_financial_record


ZERO = Decimal("0.00")


class InvoiceItemInput(serializers.Serializer):
    procedure = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), allow_null=True)


class InvoiceInput(serializers.Serializer):
    request_key = serializers.UUIDField()
    counterparty = serializers.IntegerField(min_value=1)
    issue_date = serializers.DateField()
    due_date = serializers.DateField(required=False, allow_null=True)
    reference = serializers.CharField(max_length=180, allow_blank=True, required=False, default="")
    vat_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, default=ZERO)
    withholding_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, default=ZERO)
    billing_mode = serializers.ChoiceField(choices=("itemized", "total"), default="itemized")
    base_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True)
    document_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    items = InvoiceItemInput(many=True, allow_empty=False, max_length=500)

    def validate(self, data):
        if data.get("due_date") and data["due_date"] < data["issue_date"]:
            raise serializers.ValidationError({"due_date": "A data limite não pode ser anterior à data da fatura."})
        ids = [item["procedure"] for item in data["items"]]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Cada procedimento só pode aparecer uma vez.")
        if data["billing_mode"] == "total":
            if data.get("base_amount") is None or any(item["amount"] is not None for item in data["items"]):
                raise serializers.ValidationError("Indique apenas o valor total para este modo de faturação.")
            base = data["base_amount"]
        else:
            if data.get("base_amount") is not None or any(item["amount"] is None for item in data["items"]):
                raise serializers.ValidationError("Indique o valor de cada procedimento ou escolha o valor total.")
            base = sum((item["amount"] for item in data["items"]), ZERO)
        total = base
        total += data["vat_amount"]
        if total > Decimal("9999999999.99") or data["withholding_amount"] >= total:
            raise serializers.ValidationError("O total deve ser positivo e superior à retenção.")
        return data


class InvoicePaymentInput(serializers.Serializer):
    record_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    bank_account = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    payment_date = serializers.DateField(required=False, allow_null=True)
    service_kind = serializers.CharField(max_length=24, required=False, allow_blank=False)
    partial_payment = serializers.BooleanField(required=False, default=False)
    settlement_amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)

    def validate(self, data):
        if not data.get("record_id"):
            if not data.get("bank_account") or not data.get("payment_date"):
                raise serializers.ValidationError("Indique a data e a conta do recebimento.")
            if data["payment_date"] > localdate():
                raise serializers.ValidationError("A data do recebimento não pode ser futura.")
        return data


def link_invoice_record(profile, invoice):
    """Link the invoice to the income record created from the same document (the invoice's pending receipt)."""
    if invoice.record_id or not invoice.document_id:
        return
    base = invoice.base_amount if invoice.base_amount is not None else invoice.items.aggregate(total=Sum("amount"))["total"] or ZERO
    net = base + invoice.vat_amount - invoice.withholding_amount
    record = profile.financial_records.select_for_update().filter(
        document_id=invoice.document_id, record_type="income", total_amount=net,
        settlement_parent__isnull=True, service_invoices__isnull=True,
    ).filter(Q(counterparty__isnull=True) | Q(counterparty_id=invoice.counterparty_id)).exclude(
        payment_status="cancelled",
    ).order_by("pk").first()
    if record is not None:
        invoice.record = record
        invoice.save(update_fields=["record"])


def invoice_received(invoice, net):
    record = invoice.record if invoice.record_id else None
    if record is None:
        return ZERO, net
    if record.payment_status == "paid":
        return net, ZERO
    if record.payment_status == "partial":
        remaining = record.total_amount - (record.previously_settled_amount or ZERO) - sum(
            (Decimal(entry["amount"]) for entry in record.settlement_history), ZERO,
        )
        return net - remaining, remaining
    return ZERO, net


def invoice_payload(invoice):
    items = list(invoice.items.all())
    base = invoice.base_amount if invoice.base_amount is not None else sum((item.amount or ZERO for item in items), ZERO)
    total = base + invoice.vat_amount
    received, remaining = invoice_received(invoice, total - invoice.withholding_amount)
    record = invoice.record if invoice.record_id else None
    return {
        "id": invoice.pk, "counterpartyId": invoice.counterparty_id,
        "counterparty": str(invoice.counterparty.name), "issueDate": invoice.issue_date.isoformat(),
        "dueDate": invoice.due_date.isoformat() if invoice.due_date else None,
        "reference": str(invoice.reference), "base": str(base), "billingMode": "total" if invoice.base_amount is not None else "itemized", "vat": str(invoice.vat_amount), "total": str(total),
        "withholding": str(invoice.withholding_amount), "net": str(total - invoice.withholding_amount),
        "recordId": invoice.record_id,
        "paymentStatus": "paid" if invoice_settled(invoice) else "partial" if record and record.payment_status == "partial" else "unpaid",
        "received": str(received), "remaining": str(remaining),
        "paymentDate": (record.payment_date or record.issue_date).isoformat() if record and record.payment_status in {"paid", "partial"} else None,
        "bankAccountId": record.bank_account_id if record and record.payment_status in {"paid", "partial"} else None,
        "bankAccountLabel": record.bank_account.label if record and record.bank_account and record.payment_status in {"paid", "partial"} else None,
        "documentId": invoice.document_id,
        "items": [{
            "procedureId": item.procedure_id, "serviceId": item.procedure.service_id,
            "date": item.procedure.service.service_date.isoformat(),
            "patientReference": str(item.procedure.patient_reference or ""),
            "description": str(item.procedure.description), "amount": str(item.amount) if item.amount is not None else None,
        } for item in items],
    }


class CompanyServiceInvoicesView(APIView):
    def post(self, request):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = InvoiceInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("document_id") and not company_access_context(request.user, profile)["can_manage_documents"]:
            return Response({"detail": "É necessária permissão para gerir documentos."}, status=403)
        with transaction.atomic():
            # Serializes retries and overlapping selections, including selections spanning services.
            profile.__class__.objects.select_for_update().get(pk=profile.pk)
            previous = profile.service_invoices.filter(request_key=data["request_key"]).select_related("counterparty", "record", "document").first()
            if previous:
                matches = (
                    previous.counterparty_id == data["counterparty"]
                    and previous.issue_date == data["issue_date"]
                    and previous.due_date == data.get("due_date")
                    and previous.reference == data["reference"]
                    and previous.vat_amount == data["vat_amount"]
                    and previous.withholding_amount == data["withholding_amount"]
                    and previous.base_amount == (data["base_amount"] if data["billing_mode"] == "total" else None)
                    and {item.procedure_id: item.amount for item in previous.items.all()}
                    == {item["procedure"]: item["amount"] for item in data["items"]}
                    and (previous.document_id or None) == (data.get("document_id") or None)
                )
                if matches:
                    return Response(invoice_payload(previous))
                return Response({"detail": "Esta chave de fatura já foi utilizada."}, status=409)
            counterparty = profile.counterparties.filter(pk=data["counterparty"]).first()
            if counterparty is None:
                return Response({"detail": "Selecione uma entidade desta empresa."}, status=400)
            ids = [item["procedure"] for item in data["items"]]
            procedures = {p.pk: p for p in CompanyServiceProcedure.objects.filter(
                pk__in=ids, service__profile=profile,
            ).select_related("service")}
            if len(procedures) != len(ids):
                return Response({"detail": "Procedimento inválido para esta empresa."}, status=400)
            services = list(profile.services.select_for_update().filter(
                pk__in={p.service_id for p in procedures.values()},
            ).prefetch_related("procedures").order_by("pk"))
            services_by_id = {service.pk: service for service in services}
            allocated_by_procedure = {
                row["procedure_id"]: row["total"]
                for row in CompanyServiceAllocation.objects.filter(
                    procedure_id__in=ids, receipt__voided_at__isnull=True,
                ).values("procedure_id").annotate(total=Sum("amount"))
            }
            invoice_totals = {
                row["procedure_id"]: row["total"]
                for row in CompanyServiceInvoiceItem.objects.filter(
                    procedure_id__in=ids,
                ).values("procedure_id").annotate(total=Sum("amount"))
            }
            invoiced_procedures = set(CompanyServiceInvoiceItem.objects.filter(
                procedure_id__in=ids,
            ).values_list("procedure_id", flat=True).distinct())
            total_reserved_procedures = set(CompanyServiceInvoiceItem.objects.filter(
                procedure_id__in=ids, invoice__base_amount__isnull=False,
            ).values_list("procedure_id", flat=True).distinct())
            totals = {}
            for item in data["items"]:
                procedure = procedures[item["procedure"]]
                service = services_by_id[procedure.service_id]
                if service.counterparty_id != counterparty.pk or service.closed:
                    return Response({"detail": "Todos os procedimentos devem pertencer à entidade selecionada e estar pendentes."}, status=400)
                previous = allocated_by_procedure.get(procedure.pk, ZERO)
                billed = invoice_totals.get(procedure.pk, ZERO)
                if data["billing_mode"] == "itemized" and procedure.pk in total_reserved_procedures:
                    return Response({"detail": "Este procedimento já está associado a uma fatura de valor total."}, status=400)
                if data["billing_mode"] == "total":
                    if procedure.pk in invoiced_procedures:
                        return Response({"detail": "Um procedimento já selecionado numa fatura de valor total não pode ser faturado novamente."}, status=400)
                    item_amount = None
                elif procedure.expected_amount is None:
                    if billed:
                        return Response({"detail": "Este procedimento sem valor previsto já está faturado."}, status=400)
                    item_amount = item["amount"]
                elif previous + billed + item["amount"] > procedure.expected_amount:
                    return Response({"detail": "O valor faturado excede o valor pendente do procedimento."}, status=400)
                else:
                    item_amount = item["amount"]
                totals[procedure.service_id] = totals.get(procedure.service_id, ZERO) + (item_amount or ZERO)
            service_ids = [service.pk for service in services]
            receipts_by_service = {
                row["service_id"]: row["total"]
                for row in CompanyServiceReceipt.objects.filter(
                    service_id__in=service_ids, voided_at__isnull=True,
                ).values("service_id").annotate(total=Sum("amount"))
            }
            invoices_by_service = {
                row["procedure__service_id"]: row["total"]
                for row in CompanyServiceInvoiceItem.objects.filter(
                    procedure__service_id__in=service_ids,
                ).values("procedure__service_id").annotate(total=Sum("amount"))
            }
            for service in services:
                service_procedures = list(service.procedures.all())
                if all(p.expected_amount is not None for p in service_procedures):
                    expected = sum((p.expected_amount for p in service_procedures), ZERO)
                    received = receipts_by_service.get(service.pk, ZERO)
                    billed = invoices_by_service.get(service.pk, ZERO)
                    if data["billing_mode"] != "total" and received + billed + totals[service.pk] > expected:
                        return Response({"detail": "A fatura excede o valor pendente do serviço."}, status=400)
            if data["billing_mode"] == "total":
                known_remaining = ZERO
                all_selected_known = True
                for item in data["items"]:
                    procedure = procedures[item["procedure"]]
                    if procedure.expected_amount is not None:
                        allocated = allocated_by_procedure.get(procedure.pk, ZERO)
                        billed = invoice_totals.get(procedure.pk, ZERO)
                        known_remaining += max(procedure.expected_amount - allocated - billed, ZERO)
                    else:
                        all_selected_known = False
                if all_selected_known and data["base_amount"] > known_remaining:
                    return Response({"detail": "O total da fatura excede o valor pendente conhecido dos procedimentos selecionados."}, status=400)
            document = None
            if data.get("document_id"):
                document = profile.documents.filter(pk=data["document_id"]).first()
                if document is None:
                    return Response({"detail": "Documento não disponível nesta empresa."}, status=400)
            invoice = CompanyServiceInvoice.objects.create(
                profile=profile, counterparty=counterparty, request_key=data["request_key"],
                issue_date=data["issue_date"], due_date=data.get("due_date"), reference=data["reference"],
                base_amount=data["base_amount"] if data["billing_mode"] == "total" else None,
                vat_amount=data["vat_amount"], withholding_amount=data["withholding_amount"], document=document,
            )
            CompanyServiceInvoiceItem.objects.bulk_create([
                CompanyServiceInvoiceItem(invoice=invoice, procedure_id=item["procedure"], amount=None if data["billing_mode"] == "total" else item["amount"])
                for item in data["items"]
            ])
            link_invoice_record(profile, invoice)
        return Response(invoice_payload(invoice), status=status.HTTP_201_CREATED)


class CompanyServiceInvoiceDetailView(APIView):
    def patch(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        if not company_access_context(request.user, profile)["can_manage_documents"]:
            return Response({"detail": "É necessária permissão para gerir documentos."}, status=403)
        document_id = request.data.get("document_id")
        document = profile.documents.filter(pk=document_id).first() if str(document_id or "").isdigit() else None
        if document_id and document is None:
            return Response({"detail": "Documento não disponível nesta empresa."}, status=400)
        with transaction.atomic():
            invoice = profile.service_invoices.select_for_update().filter(pk=pk).select_related("record", "counterparty").first()
            if invoice is None:
                return Response({"detail": "Fatura não encontrada."}, status=404)
            record = invoice.record if invoice.record_id else None
            if record and record.payment_status in {"paid", "partial"} and invoice.document_id != (document.pk if document else None):
                return Response({"detail": "O documento não pode ser alterado depois de haver recebimentos."}, status=409)
            invoice.document = document
            invoice.save(update_fields=["document"])
            if record and record.payment_status not in {"paid", "partial"} and record.document_id != invoice.document_id:
                invoice.record = None
                invoice.save(update_fields=["record"])
            link_invoice_record(profile, invoice)
            if invoice.record_id and invoice.record.document_id is None and document is not None:
                invoice.record.document = document
                invoice.record.save(update_fields=["document", "updated_at"])
        return Response(invoice_payload(invoice))

    def delete(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        if request.data.get("confirm") is not True:
            return Response({"detail": "Confirme a remoção da fatura."}, status=400)
        with transaction.atomic():
            profile.__class__.objects.select_for_update().get(pk=profile.pk)
            invoice = profile.service_invoices.select_for_update().filter(pk=pk).first()
            if invoice is None:
                return Response({"detail": "Fatura não encontrada."}, status=404)
            if invoice.record_id and invoice.record.payment_status in {"paid", "partial"}:
                return Response({"detail": "A fatura já tem um recebimento associado."}, status=409)
            invoice.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyServiceInvoicePaymentView(APIView):
    def post(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = InvoicePaymentInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            profile.__class__.objects.select_for_update().get(pk=profile.pk)
            invoice = profile.service_invoices.select_for_update().filter(pk=pk).select_related("counterparty").first()
            if invoice is None:
                return Response({"detail": "Fatura não encontrada."}, status=404)
            if invoice_settled(invoice):
                return Response({"detail": "Esta fatura já foi totalmente recebida."}, status=409)
            service_ids = invoice.items.values_list("procedure__service_id", flat=True).distinct()
            services = list(profile.services.select_for_update().filter(pk__in=service_ids).order_by("pk"))
            base = invoice.base_amount if invoice.base_amount is not None else invoice.items.aggregate(total=Sum("amount"))["total"] or ZERO
            total = base + invoice.vat_amount
            if data.get("record_id"):
                if invoice.record_id:
                    return Response({"detail": "Esta fatura já tem um movimento associado."}, status=409)
                record = profile.financial_records.select_for_update().filter(pk=data["record_id"]).first()
                if not record or record.settlement_parent_id or record.record_type != "income" or record.payment_status != "paid" or record.is_scheduled or not record.payment_date or record.payment_date > localdate():
                    return Response({"detail": "Selecione um movimento de receita pago desta empresa com data de recebimento."}, status=400)
                create_record = False
            elif invoice.record_id:
                record = profile.financial_records.select_for_update().get(pk=invoice.record_id)
                create_record = False
            else:
                if not data.get("service_kind"):
                    return Response({"detail": "Indique a natureza do serviço."}, status=400)
                create_record = True
                options = CompanyFinancialRecordForm(profile=profile)

                def matching_rate(field, value):
                    return next((rate for rate, _label in options.fields[field].choices
                                 if rate and as_money(base * Decimal(rate) / Decimal("100")) == value), None)

                vat_rate = matching_rate("vat_rate", invoice.vat_amount)
                withholding_rate = matching_rate("withholding_rate", invoice.withholding_amount)
                if vat_rate is None or withholding_rate is None:
                    return Response({"detail": "Os valores fiscais não correspondem às taxas configuradas. Associe um movimento existente ou atualize as taxas."}, status=400)
                form = CompanyFinancialRecordForm(profile=profile, data={
                    "record_type": "income", "description": f"Serviços prestados - {invoice.counterparty.name}"[:220],
                    "counterparty": invoice.counterparty_id, "issue_date": invoice.issue_date,
                    "due_date": invoice.due_date or "",
                    "payment_date": data["payment_date"], "amount_without_vat": base,
                    "vat_rate": vat_rate, "withholding_rate": withholding_rate,
                    "category": "Serviços prestados", "service_kind": data["service_kind"],
                    "bank_account": data["bank_account"], "payment_status": "unpaid",
                    "accounting_status": "to_review", "recurrence": "none",
                    "document": invoice.document_id if company_access_context(request.user, profile)["can_manage_documents"] else "",
                })
                if not form.is_valid():
                    return Response({"detail": "Verifique a conta e a natureza do serviço.", "errors": form.errors}, status=400)
                record = form.save(commit=False)
                if (record.vat_amount != invoice.vat_amount or record.withholding_amount != invoice.withholding_amount
                        or Decimal(record.fiscal_breakdown["vatAmount"]) != invoice.vat_amount
                        or Decimal(record.fiscal_breakdown["withholdingAmount"]) != invoice.withholding_amount):
                    return Response({"detail": "As regras fiscais selecionadas não correspondem à fatura. Reveja a natureza do serviço."}, status=400)
                record.profile = profile
                record.created_by = request.user
                record.calculation_source = "service_receipt"
            if (record.counterparty_id and record.counterparty_id != invoice.counterparty_id
                    or record.total_amount != total - invoice.withholding_amount
                    or record.amount_without_vat != base
                    or record.vat_amount != invoice.vat_amount
                    or record.withholding_amount != invoice.withholding_amount
                    or (data.get("record_id") and (
                        record.service_receipts.filter(voided_at__isnull=True).exists()
                        or record.service_invoices.exists()))):
                return Response({"detail": "A entidade, o total bruto, a retenção ou o valor líquido não correspondem à fatura, ou o movimento já está associado."}, status=400)
            if create_record:
                record.save()
            if not data.get("record_id"):
                from .views import settle_company_record
                try:
                    settle_company_record(profile, record, request.user, {
                        "payment_date": data["payment_date"], "bank_account": data["bank_account"],
                        "partial_payment": data["partial_payment"], "settlement_amount": data.get("settlement_amount"),
                    })
                except ValidationError as error:
                    transaction.set_rollback(True)
                    return Response({"detail": " ".join(error.messages)}, status=400)
                record.refresh_from_db()
                sync_fiscal(profile, record)
            invoice.record = record
            invoice.save(update_fields=["record"])
            for service in services if invoice_settled(invoice) else []:
                procedures = list(service.procedures.all())
                complete = True
                for procedure in procedures:
                    allocated = procedure.allocations.filter(receipt__voided_at__isnull=True).aggregate(total=Sum("amount"))["total"] or ZERO
                    paid_items = procedure.invoice_items.filter(invoice__record__payment_status="paid")
                    paid = paid_items.aggregate(total=Sum("amount"))["total"] or ZERO
                    if procedure.invoice_items.exclude(invoice__record__payment_status="paid").exists():
                        complete = False
                    elif paid_items.filter(amount__isnull=True).exists():
                        complete = complete and True
                    elif procedure.expected_amount is None:
                        complete = complete and paid_items.exists()
                    else:
                        complete = complete and allocated + paid >= procedure.expected_amount
                if complete:
                    service.closed = True
                    service.save(update_fields=["closed"])
        return Response(invoice_payload(invoice))

    def delete(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        if request.data.get("confirm") is not True:
            return Response({"detail": "Confirme a remoção da associação."}, status=400)
        with transaction.atomic():
            profile.__class__.objects.select_for_update().get(pk=profile.pk)
            invoice = profile.service_invoices.select_for_update().filter(pk=pk).first()
            if invoice is None:
                return Response({"detail": "Fatura não encontrada."}, status=404)
            if not invoice.record_id:
                return Response({"detail": "A fatura não tem recebimento associado."}, status=400)
            invoice.record = None
            invoice.save(update_fields=["record"])
            profile.services.filter(procedures__invoice_items__invoice=invoice).update(closed=False)
        return Response(invoice_payload(invoice))
