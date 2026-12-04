from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Sum
from django.db.models.deletion import ProtectedError, RestrictedError
from django.utils.timezone import localdate, now
from rest_framework import serializers, status
from rest_framework.response import Response
from .performance import APIView

from tracker.models import (
    CompanyBankAccount,
    CompanyFinancialRecord,
    CompanyService,
    CompanyServiceAllocation,
    CompanyServiceProcedure,
    CompanyServiceReceipt,
    CompanyServiceInvoiceItem,
    CompanyServiceInvoice,
)
from tracker.views import company_access_context, execute_company_financial_record, get_company_fiscal_settings, get_user_company_profile
from tracker.forms import CompanyFinancialRecordForm

ZERO = Decimal("0.00")
MAX_AMOUNT = Decimal("9999999999.99")


class ProcedureInput(serializers.Serializer):
    id = serializers.IntegerField(required=False, min_value=1)
    description = serializers.CharField(max_length=220, trim_whitespace=True)
    patient_reference = serializers.CharField(max_length=120, allow_blank=True, required=False)
    expected_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, allow_null=True)


class ServiceInput(serializers.Serializer):
    counterparty = serializers.IntegerField(min_value=1)
    service_date = serializers.DateField()
    employee = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    procedures = ProcedureInput(many=True, allow_empty=False, max_length=100)


class AllocationInput(serializers.Serializer):
    procedure = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))


class ReceiptInput(serializers.Serializer):
    request_key = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True)
    record_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    payment_date = serializers.DateField(required=False, allow_null=True)
    bank_account = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    allocations = AllocationInput(many=True, required=False, max_length=100)
    close = serializers.BooleanField(default=False)

    def validate(self, data):
        allocations = data.get("allocations", [])
        amount = data.get("amount")
        if allocations:
            total = sum((item["amount"] for item in allocations), ZERO)
            if total > MAX_AMOUNT:
                raise serializers.ValidationError("O total excede o valor máximo permitido.")
            if amount is not None and amount != total:
                raise serializers.ValidationError("A soma dos procedimentos deve ser igual ao recebimento.")
            data["amount"] = total
        elif amount is None:
            raise serializers.ValidationError("Indique o total ou os valores dos procedimentos.")
        if not data.get("record_id"):
            if not data.get("bank_account") or not data.get("payment_date"):
                raise serializers.ValidationError("Indique a conta e a data do recebimento.")
            if data["payment_date"] > localdate():
                raise serializers.ValidationError("A data do recebimento não pode ser futura.")
        return data


class ReallocationInput(serializers.Serializer):
    allocations = AllocationInput(many=True, allow_empty=True, max_length=100)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False)


def active_receipts(service):
    return service.receipts.filter(voided_at__isnull=True)


def receipt_queryset():
    return CompanyServiceReceipt.objects.filter(voided_at__isnull=True).select_related(
        "record", "record__bank_account",
    ).prefetch_related("allocations").annotate(
        linked_count=Count("record__service_receipts", filter=Q(record__service_receipts__voided_at__isnull=True)),
    )


def invoice_settled(invoice):
    return invoice.record_id is not None and invoice.record.payment_status == "paid"


def invoice_progress(invoice, rows):
    record = invoice.record if invoice.record_id else None
    base = invoice.base_amount if invoice.base_amount is not None else sum((row.amount for row in rows), ZERO)
    if not record or record.payment_status not in {"paid", "partial"}:
        return ZERO, ZERO, {}, []
    payments = []
    if record.settlement_history:
        if record.previously_settled_amount:
            payments.append((None, record.previously_settled_amount))
        payments.extend((entry["date"], Decimal(entry["amount"])) for entry in record.settlement_history)
    elif record.payment_status == "paid":
        payments.append((record.payment_date.isoformat() if record.payment_date else None, record.total_amount))
    elif record.previously_settled_amount:
        payments.append((None, record.previously_settled_amount))
    received = sum((amount for _, amount in payments), ZERO)
    paid_base = (base * received / record.total_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if invoice.base_amount is not None:
        return received, paid_base, {}, []

    def split(amount, capacities):
        total = sum(capacities.values(), ZERO)
        if not total:
            return {key: ZERO for key in capacities}
        cumulative = prior = ZERO
        result = {}
        for key, capacity in capacities.items():
            cumulative += capacity
            current = (amount * cumulative / total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            result[key] = current - prior
            prior = current
        return result

    rows = sorted(rows, key=lambda item: item.pk)
    base_remaining = {row.pk: row.amount for row in rows}
    net_remaining = split(record.total_amount, base_remaining)
    allocations = {row.pk: (ZERO, ZERO) for row in rows}
    payment_allocations = []
    cumulative = previous_base = ZERO
    for payment_date, amount in payments:
        cumulative += amount
        current_base = (base * cumulative / record.total_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        base_split = split(current_base - previous_base, base_remaining)
        net_split = split(amount, net_remaining)
        for row in rows:
            base_remaining[row.pk] -= base_split[row.pk]
            net_remaining[row.pk] -= net_split[row.pk]
            old_base, old_net = allocations[row.pk]
            allocations[row.pk] = (old_base + base_split[row.pk], old_net + net_split[row.pk])
        payment_allocations.append((payment_date, net_split))
        previous_base = current_base
    return received, paid_base, allocations, payment_allocations


def close_settled_invoice_services(profile, invoice, services=None):
    if services is None:
        service_ids = invoice.items.values_list("procedure__service_id", flat=True).distinct()
        services = profile.services.select_for_update().filter(pk__in=service_ids).order_by("pk")
    for service in services:
        complete = True
        procedures = list(service.procedures.all())
        total_invoices = {}
        for procedure in procedures:
            allocated = procedure.allocations.filter(receipt__voided_at__isnull=True).aggregate(total=Sum("amount"))["total"] or ZERO
            paid_items = procedure.invoice_items.filter(invoice__record__payment_status="paid")
            paid = paid_items.aggregate(total=Sum("amount"))["total"] or ZERO
            if procedure.invoice_items.exclude(invoice__record__payment_status="paid").exists():
                complete = False
            elif paid_items.filter(amount__isnull=True).exists():
                for item in paid_items.filter(amount__isnull=True).select_related("invoice"):
                    total_invoices[item.invoice_id] = item.invoice
            elif procedure.expected_amount is None:
                complete = complete and paid_items.exists()
            else:
                complete = complete and allocated + paid >= procedure.expected_amount
        if total_invoices:
            if any(inv.items.exclude(procedure__service=service).exists() for inv in total_invoices.values()):
                complete = False
            elif all(procedure.expected_amount is not None for procedure in procedures):
                expected = sum((procedure.expected_amount for procedure in procedures), ZERO)
                receipts = active_receipts(service).aggregate(total=Sum("amount"))["total"] or ZERO
                paid_items = CompanyServiceInvoiceItem.objects.filter(
                    procedure__service=service, invoice__record__payment_status="paid",
                ).aggregate(total=Sum("amount"))["total"] or ZERO
                complete = complete and receipts + paid_items + sum((inv.base_amount for inv in total_invoices.values()), ZERO) >= expected
            elif any(procedure.expected_amount is not None for procedure in procedures):
                complete = False
        if complete and not service.closed:
            service.closed = True
            service.save(update_fields=["closed"])


def pending_service_summary(profile):
    services = profile.services.filter(closed=False).prefetch_related(
        "procedures",
        Prefetch("receipts", queryset=CompanyServiceReceipt.objects.filter(voided_at__isnull=True), to_attr="pending_receipts"),
    )
    count = unknown = 0
    outstanding = ZERO
    invoiced_paid = {}
    ambiguous_services = set()
    invoices = profile.service_invoices.filter(
        record__payment_status__in=["paid", "partial"],
    ).select_related("record").prefetch_related("items__procedure")
    for invoice in invoices:
        rows = list(invoice.items.all())
        if invoice.record.payment_status == "partial" and not invoice.record.settlement_history and invoice.record.previously_settled_amount is None:
            ambiguous_services.update(item.procedure.service_id for item in rows)
            continue
        _, paid_base, allocations, _ = invoice_progress(invoice, rows)
        service_ids = {item.procedure.service_id for item in rows}
        if invoice.base_amount is None:
            for item in rows:
                service_id = item.procedure.service_id
                invoiced_paid[service_id] = invoiced_paid.get(service_id, ZERO) + allocations[item.pk][0]
        elif len(service_ids) == 1:
            service_id = next(iter(service_ids))
            invoiced_paid[service_id] = invoiced_paid.get(service_id, ZERO) + paid_base
        else:
            ambiguous_services.update(service_ids)
    for service in services:
        count += 1
        procedures = list(service.procedures.all())
        if service.pk in ambiguous_services or any(procedure.expected_amount is None for procedure in procedures):
            unknown += 1
        else:
            outstanding += sum((procedure.expected_amount for procedure in procedures), ZERO) - sum(
                (receipt.amount for receipt in service.pending_receipts), ZERO,
            ) - (invoiced_paid.get(service.pk) or ZERO)
    return {"count": count, "unknownCount": unknown, "knownOutstanding": str(outstanding)}


def unpaid_service_invoice_payloads(profile):
    from .service_invoices import invoice_payload

    invoices = profile.service_invoices.exclude(record__payment_status="paid").select_related(
        "counterparty", "record",
    ).prefetch_related("items__procedure__service").order_by("due_date", "issue_date", "pk")
    return [invoice_payload(invoice) for invoice in invoices]


def records_duplicating_service_invoices(records, invoice_payloads):
    """Ids of pending income records already shown as an unpaid service invoice (same record or document)."""
    record_ids = {payload["recordId"] for payload in invoice_payloads if payload["recordId"]}
    document_ids = {payload["documentId"] for payload in invoice_payloads if payload["documentId"]}
    return {
        record.pk for record in records
        if record.record_type == "income" and (record.pk in record_ids or record.document_id in document_ids)
    }


def pending_service_actions(profile, invoice_payloads=None):
    services = profile.services.filter(closed=False).select_related("counterparty").prefetch_related(
        Prefetch(
            "procedures",
            queryset=CompanyServiceProcedure.objects.prefetch_related(
                Prefetch(
                    "allocations",
                    queryset=CompanyServiceAllocation.objects.filter(receipt__voided_at__isnull=True),
                ),
                Prefetch("invoice_items", queryset=CompanyServiceInvoiceItem.objects.select_related("invoice__record").prefetch_related("invoice__items")),
            ),
        ),
        Prefetch("receipts", queryset=CompanyServiceReceipt.objects.filter(voided_at__isnull=True).prefetch_related("allocations")),
    )
    unbilled = []
    for service_index, service in enumerate(services):
        remaining = ZERO
        unknown = False
        for procedure in service.procedures.all():
            invoice_items = list(procedure.invoice_items.all())
            if any(item.amount is None and len(item.invoice.items.all()) != 1 for item in invoice_items):
                continue
            allocated = sum((item.amount for item in procedure.allocations.all()), ZERO)
            billed = sum((item.amount if item.amount is not None else item.invoice.base_amount for item in invoice_items), ZERO)
            if procedure.expected_amount is None:
                if not invoice_items:
                    unknown = True
            else:
                remaining += max(procedure.expected_amount - allocated - billed, ZERO)
        unallocated_receipts = sum(
            (receipt.amount - sum((item.amount for item in receipt.allocations.all()), ZERO)
             for receipt in service.receipts.all()),
            ZERO,
        )
        remaining = max(remaining - unallocated_receipts, ZERO)
        if remaining > ZERO or unknown:
            unbilled.append({
                "id": service.pk,
                "counterparty": str(service.counterparty.name),
                "date": service.service_date.isoformat(),
                "page": service_index // 5 + 1,
                "knownAmount": str(remaining),
                "unknown": unknown,
            })

    if invoice_payloads is None:
        invoice_payloads = unpaid_service_invoice_payloads(profile)
    pending_invoices = [{
        "id": payload["id"],
        "counterpartyId": payload["counterpartyId"],
        "counterparty": payload["counterparty"],
        "reference": payload["reference"],
        "issueDate": payload["issueDate"],
        "net": payload["net"],
        "paymentStatus": payload["paymentStatus"],
        "remaining": payload["remaining"],
        "needsRemainingBeforePayment": payload["needsRemainingBeforePayment"],
        "recordId": payload["recordId"],
        "needsServiceKind": not payload["recordId"],
    } for payload in invoice_payloads]
    return {"unbilled": unbilled, "invoices": pending_invoices}


def service_payload(service):
    procedures = list(service.procedures.all())
    receipts = getattr(service, "active_receipt_rows", None)
    if receipts is None:
        receipts = list(receipt_queryset().filter(service=service))
    expected = sum((p.expected_amount for p in procedures if p.expected_amount is not None), ZERO)
    known = all(p.expected_amount is not None for p in procedures)
    invoice_items = getattr(service, "service_invoice_items", None)
    if invoice_items is None:
        invoice_items = list(CompanyServiceInvoiceItem.objects.filter(procedure__service=service).select_related(
            "invoice", "invoice__record",
        ).prefetch_related("invoice__items__procedure"))
    received = sum((r.amount for r in receipts), ZERO)
    invoice_receipts = []
    aggregate_paid_base = ZERO
    has_ambiguous_total = False
    paid_by_item = {}
    for invoice in {item.invoice for item in invoice_items if item.invoice.record_id and item.invoice.record.payment_status in {"paid", "partial"}}:
        rows = sorted(invoice.items.all(), key=lambda row: row.pk)
        if invoice.record.payment_status == "partial" and not invoice.record.settlement_history and invoice.record.previously_settled_amount is None:
            has_ambiguous_total = True
            continue
        invoice_received, paid_base, allocations_by_item, payments = invoice_progress(invoice, rows)
        if any(row.amount is None for row in rows):
            if all(row.procedure.service_id == service.pk for row in rows):
                received += invoice_received
                aggregate_paid_base += paid_base
                if len(rows) == 1:
                    paid_by_item[rows[0].pk] = paid_base
            else:
                has_ambiguous_total = True
            continue
        for row in rows:
            if row.procedure.service_id == service.pk:
                paid, net = allocations_by_item[row.pk]
                paid_by_item[row.pk] = paid
                received += net
        for payment_date, net_split in payments:
            invoice_receipts.append({
                "paymentDate": payment_date,
                "allocations": [{"procedure": row.procedure_id, "amount": str(net_split[row.pk])}
                                for row in rows if row.procedure.service_id == service.pk],
            })
    paid_gross = (
        sum((r.amount for r in receipts), ZERO)
        + sum((paid_by_item.get(item.pk, ZERO) for item in invoice_items if item.amount is not None), ZERO)
        + aggregate_paid_base
    )
    return {
        "id": service.pk,
        "counterpartyId": service.counterparty_id,
        "counterparty": str(service.counterparty.name),
        "employeeId": service.employee_id,
        "employee": str(service.employee.name) if service.employee_id else "",
        "date": service.service_date.isoformat(),
        "closed": service.closed,
        "expected": str(expected) if known else None,
        "received": str(received) if not has_ambiguous_total else None,
        "outstanding": str(expected - paid_gross) if known and not has_ambiguous_total else None,
        "invoiceReceipts": invoice_receipts,
        "procedures": [{
            "id": p.pk,
            "description": str(p.description),
            "patientReference": str(p.patient_reference or ""),
            "expected": str(p.expected_amount) if p.expected_amount is not None else None,
            "allocated": str(sum((
                a.amount for a in (p.active_allocations if hasattr(p, "active_allocations") else p.allocations.filter(receipt__voided_at__isnull=True))
            ), ZERO) + sum((paid_by_item.get(item.pk, ZERO) for item in invoice_items if item.procedure_id == p.pk), ZERO)),
            "invoicedPending": str(sum((
                (item.amount if item.amount is not None else item.invoice.base_amount if len(item.invoice.items.all()) == 1 else ZERO)
                - paid_by_item.get(item.pk, ZERO)
                for item in invoice_items if item.procedure_id == p.pk
            ), ZERO)),
            "invoiceReserved": any(item.procedure_id == p.pk for item in invoice_items),
            "invoiceTotalReserved": any(item.procedure_id == p.pk and item.invoice.base_amount is not None for item in invoice_items),
        } for p in procedures],
        "receipts": [{
            "id": r.pk,
            "amount": str(r.amount),
            "date": (r.record.payment_date or r.record.issue_date).isoformat(),
            "paymentDate": r.record.payment_date.isoformat() if r.record.payment_date else None,
            "account": str(r.record.bank_account.label) if r.record.bank_account_id else "",
            "recordId": r.record_id,
            "createdRecord": r.created_record,
            "shared": r.linked_count > 1,
            "allocations": [{"procedure": a.procedure_id, "amount": str(a.amount)} for a in r.allocations.all()],
        } for r in receipts],
    }


def profile_for_request(request):
    return get_user_company_profile(request, "can_manage_records")


def service_for_update(profile, pk):
    return profile.services.select_for_update(of=("self",)).filter(pk=pk).select_related("counterparty", "employee").first()


def validate_allocations(service, allocations, amount, exclude_receipt=None):
    ids = [item["procedure"] for item in allocations]
    if len(set(ids)) != len(ids):
        raise ValidationError("Cada procedimento só pode aparecer uma vez.")
    if allocations and sum((item["amount"] for item in allocations), ZERO) != amount:
        raise ValidationError("A soma dos valores associados deve ser igual ao recebimento.")
    procedures = {p.pk: p for p in service.procedures.all()}
    if not set(ids).issubset(procedures):
        raise ValidationError("Procedimento inválido para este serviço.")
    for item in allocations:
        procedure = procedures[item["procedure"]]
        existing = procedure.allocations.filter(receipt__voided_at__isnull=True)
        if exclude_receipt is not None:
            existing = existing.exclude(receipt=exclude_receipt)
        allocated = (existing.aggregate(total=Sum("amount"))["total"] or ZERO) + (
            procedure.invoice_items.aggregate(total=Sum("amount"))["total"] or ZERO
        )
        for invoice_item in procedure.invoice_items.filter(amount__isnull=True).select_related("invoice"):
            if invoice_item.invoice.items.count() != 1:
                raise ValidationError("Não é possível distribuir este recebimento por procedimentos com uma fatura de valor total não discriminado.")
            allocated += invoice_item.invoice.base_amount
        if procedure.expected_amount is not None and allocated + item["amount"] > procedure.expected_amount:
            raise ValidationError("O valor associado excede o valor do procedimento.")


def validate_service_total(service, amount, close=False, exclude_receipt=None):
    procedures = list(service.procedures.all())
    known = all(p.expected_amount is not None for p in procedures)
    expected = sum((p.expected_amount for p in procedures if p.expected_amount is not None), ZERO)
    receipts = active_receipts(service)
    if exclude_receipt is not None:
        receipts = receipts.exclude(pk=exclude_receipt.pk)
    received = receipts.aggregate(total=Sum("amount"))["total"] or ZERO
    invoice_items = CompanyServiceInvoiceItem.objects.filter(procedure__service=service)
    invoiced = invoice_items.aggregate(total=Sum("amount"))["total"] or ZERO
    total_invoices = CompanyServiceInvoice.objects.filter(
        items__procedure__service=service, base_amount__isnull=False,
    ).distinct().prefetch_related("items__procedure")
    for invoice in total_invoices:
        if any(item.procedure.service_id != service.pk for item in invoice.items.all()):
            raise ValidationError("O valor faturado é partilhado por vários serviços. Registe o recebimento pela fatura.")
        invoiced += invoice.base_amount
    if known and received + invoiced + amount > expected:
        raise ValidationError("O recebimento excede o valor pendente.")
    unpaid_invoice_items = invoice_items.exclude(invoice__record__payment_status="paid")
    if close and (unpaid_invoice_items.exists() or (known and received + invoiced + amount != expected)):
        raise ValidationError("Ainda existe um valor pendente.")
    return known and received + invoiced + amount == expected and not unpaid_invoice_items.exists()


def sync_fiscal(profile, record):
    from .views import sync_company_fiscal_obligations

    sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), record.issue_date.year, record.issue_date.month)


def void_receipt(profile, receipt, user):
    record = CompanyFinancialRecord.objects.select_for_update().get(pk=receipt.record_id, profile=profile)
    shared = record.service_receipts.filter(voided_at__isnull=True).exclude(pk=receipt.pk).exists()
    remove_record = receipt.created_record and not shared
    if remove_record and (record.project_taxes.exists() or record.project_tax_sources.exists()):
        raise ValidationError("O movimento tem impostos de projeto associados. Reveja-os antes de remover o recebimento.")
    receipt.record_id_snapshot = record.pk
    receipt.voided_at = now()
    receipt.voided_by = user
    receipt.record = None
    receipt.bank_account = None
    receipt.save(update_fields=["record_id_snapshot", "voided_at", "voided_by", "record", "bank_account"])
    receipt.allocations.all().delete()
    if remove_record:
        for line in record.bank_statement_lines.select_for_update().filter(status="matched"):
            line.status = "unmatched"
            line.matched_record = None
            line.matched_at = None
            line.save(update_fields=["status", "matched_record", "matched_at"])
        account = CompanyBankAccount.objects.select_for_update().get(pk=record.bank_account_id, profile=profile)
        account.current_balance -= record.total_amount
        account.save(update_fields=["current_balance"])
        record.delete()
        sync_fiscal(profile, record)


class CompanyServicesView(APIView):
    def get(self, request):
        from .service_invoices import invoice_payload

        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        access = company_access_context(request.user, profile)
        services = profile.services.select_related("counterparty", "employee").prefetch_related(
            Prefetch(
                "procedures",
                queryset=CompanyServiceProcedure.objects.prefetch_related(
                    Prefetch(
                        "allocations",
                        queryset=CompanyServiceAllocation.objects.filter(receipt__voided_at__isnull=True).select_related("receipt"),
                        to_attr="active_allocations",
                    ),
                    Prefetch(
                        "invoice_items",
                        queryset=CompanyServiceInvoiceItem.objects.select_related("invoice", "invoice__record").prefetch_related("invoice__items__procedure"),
                        to_attr="prefetched_invoice_items",
                    ),
                ),
            ),
            Prefetch("receipts", queryset=receipt_queryset(), to_attr="active_receipt_rows"),
        )
        records = (
            profile.financial_records.filter(record_type="income", payment_status="paid", is_scheduled=False, total_amount__gt=ZERO, settlement_parent__isnull=True)
            .select_related("counterparty", "bank_account")
            .annotate(linked_total=Sum("service_receipts__amount", filter=Q(service_receipts__voided_at__isnull=True)))
            .annotate(has_service_invoice=Exists(CompanyServiceInvoice.objects.filter(record_id=OuterRef("pk"))))
        )
        available = []
        for record in records:
            linked = record.linked_total or ZERO
            if record.total_amount > linked and not record.has_service_invoice:
                available.append({
                    "id": record.pk, "description": str(record.description),
                    "counterpartyId": record.counterparty_id,
                    "date": (record.payment_date or record.issue_date).isoformat(),
                    "paymentDate": record.payment_date.isoformat() if record.payment_date else None,
                    "total": str(record.total_amount), "available": str(record.total_amount - linked),
                })
        service_rows = []
        for service in services:
            service.service_invoice_items = [
                item for procedure in service.procedures.all() for item in procedure.prefetched_invoice_items
            ]
            service_rows.append(service_payload(service))
        fiscal_form = CompanyFinancialRecordForm(profile=profile)
        return Response({
            "services": service_rows,
            "employees": [{"id": employee.pk, "name": str(employee.name)} for employee in profile.employees.all()],
            "counterparties": [{"id": c.pk, "name": str(c.name)} for c in profile.counterparties.all()],
            "accounts": [{"id": a.pk, "label": str(a.label)} for a in profile.bank_accounts.all()],
            "availableRecords": available,
            "invoices": [invoice_payload(invoice) for invoice in profile.service_invoices.select_related("record", "counterparty", "document").prefetch_related("items__procedure__service").order_by("-issue_date", "-pk")],
            "documents": [{
                "id": document.pk, "title": str(document.title),
                "issueDate": document.issue_date.isoformat() if document.issue_date else None,
                "invoiceNumber": str(document.invoice_number or ""),
                "extractedTotal": str(document.extracted_total) if document.extracted_total is not None else None,
                "extractedBase": str(document.extracted_base_amount) if document.extracted_base_amount is not None else None,
                "extractedVat": str(document.extracted_vat_amount) if document.extracted_vat_amount is not None else None,
                "extractedWithholding": str(document.extracted_withholding_amount) if document.extracted_withholding_amount is not None else None,
            } for document in profile.documents.only("id", "title", "issue_date", "invoice_number", "extracted_total", "extracted_base_amount", "extracted_vat_amount", "extracted_withholding_amount")] if access["can_manage_documents"] else [],
            "canManageDocuments": access["can_manage_documents"],
            "fiscalOptions": {
                "vatRates": [{"code": value, "label": str(label)} for value, label in fiscal_form.fields["vat_rate"].choices],
                "withholdingRates": [{"code": value, "label": str(label)} for value, label in fiscal_form.fields["withholding_rate"].choices],
                "defaultVatRate": fiscal_form.initial["vat_rate"],
                "serviceKinds": [{"code": value, "label": str(label)} for value, label in fiscal_form.fields["service_kind"].choices],
            },
        })

    def post(self, request):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ServiceInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        counterparty = profile.counterparties.filter(pk=data["counterparty"]).first()
        if not counterparty:
            return Response({"detail": "Selecione uma entidade desta empresa."}, status=400)
        employee = profile.employees.filter(pk=data.get("employee")).first() if data.get("employee") else None
        if data.get("employee") and employee is None:
            return Response({"detail": "Selecione um funcionário desta empresa."}, status=400)
        if profile.employees.exists() and employee is None:
            return Response({"detail": "Indique o funcionário que prestou o serviço."}, status=400)
        if any("id" in p for p in data["procedures"]):
            return Response({"detail": "Os procedimentos de um novo serviço não podem ter identificador."}, status=400)
        with transaction.atomic():
            service = CompanyService.objects.create(
                profile=profile, counterparty=counterparty, employee=employee, service_date=data["service_date"], created_by=request.user,
                closed=all(p["expected_amount"] is not None for p in data["procedures"])
                and sum((p["expected_amount"] for p in data["procedures"]), ZERO) == ZERO,
            )
            CompanyServiceProcedure.objects.bulk_create([CompanyServiceProcedure(service=service, **p) for p in data["procedures"]])
        return Response(service_payload(service), status=status.HTTP_201_CREATED)


class CompanyServiceDetailView(APIView):
    def patch(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ServiceInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            service = service_for_update(profile, pk)
            if service is None:
                return Response({"detail": "Serviço não encontrado."}, status=404)
            counterparty = profile.counterparties.filter(pk=data["counterparty"]).first()
            if counterparty is None:
                return Response({"detail": "Selecione uma entidade desta empresa."}, status=400)
            employee_id = data.get("employee", service.employee_id)
            employee = profile.employees.filter(pk=employee_id).first() if employee_id else None
            if employee_id and employee is None:
                return Response({"detail": "Selecione um funcionário desta empresa."}, status=400)
            if profile.employees.exists() and employee is None:
                return Response({"detail": "Indique o funcionário que prestou o serviço."}, status=400)
            if (active_receipts(service).exists() or CompanyServiceInvoiceItem.objects.filter(procedure__service=service).exists()) and service.counterparty_id != counterparty.pk:
                return Response({"detail": "Retire os recebimentos antes de alterar a entidade."}, status=400)
            if service.service_date != data["service_date"] and CompanyServiceInvoiceItem.objects.filter(procedure__service=service).exists():
                return Response({"detail": "A data não pode ser alterada enquanto existirem faturas associadas."}, status=400)
            existing = {p.pk: p for p in service.procedures.all()}
            ids = [p["id"] for p in data["procedures"] if "id" in p]
            if len(ids) != len(set(ids)) or not set(ids).issubset(existing):
                return Response({"detail": "Procedimento inválido para este serviço."}, status=400)
            removed = set(existing) - set(ids)
            if CompanyServiceAllocation.objects.filter(procedure_id__in=removed, receipt__voided_at__isnull=True).exists():
                return Response({"detail": "Retire as associações antes de remover um procedimento."}, status=400)
            if CompanyServiceInvoiceItem.objects.filter(procedure_id__in=removed).exists():
                return Response({"detail": "Retire as faturas antes de remover um procedimento."}, status=400)
            expected = ZERO
            known = True
            for item in data["procedures"]:
                amount = item["expected_amount"]
                if amount is None:
                    known = False
                else:
                    expected += amount
                if "id" in item:
                    old = existing[item["id"]]
                    if old.invoice_items.exists() and (item["description"] != old.description or item.get("patient_reference", old.patient_reference) != old.patient_reference):
                        return Response({"detail": "A referência ou o procedimento não podem ser alterados enquanto existirem faturas associadas."}, status=400)
                    allocated = (existing[item["id"]].allocations.filter(receipt__voided_at__isnull=True).aggregate(total=Sum("amount"))["total"] or ZERO) + (existing[item["id"]].invoice_items.aggregate(total=Sum("amount"))["total"] or ZERO)
                    if amount is not None and amount < allocated:
                        return Response({"detail": "O valor de um procedimento não pode ser inferior aos recebimentos associados."}, status=400)
            received = (active_receipts(service).aggregate(total=Sum("amount"))["total"] or ZERO) + (CompanyServiceInvoiceItem.objects.filter(procedure__service=service).aggregate(total=Sum("amount"))["total"] or ZERO)
            if known and expected < received:
                return Response({"detail": "O total dos procedimentos não pode ser inferior ao já recebido."}, status=400)
            if service.closed and known and expected != received:
                return Response({"detail": "Reabra o serviço antes de alterar o total liquidado."}, status=400)
            service.counterparty = counterparty
            service.employee = employee
            service.service_date = data["service_date"]
            if known and expected == received and not CompanyServiceInvoiceItem.objects.filter(procedure__service=service).exclude(invoice__record__payment_status="paid").exists():
                service.closed = True
            service.save(update_fields=["counterparty", "employee", "service_date", "closed"])
            CompanyServiceProcedure.objects.filter(pk__in=removed, service=service).delete()
            for item in data["procedures"]:
                if "id" in item:
                    procedure = existing[item["id"]]
                    procedure.description = item["description"]
                    procedure.patient_reference = item.get("patient_reference", procedure.patient_reference)
                    procedure.expected_amount = item["expected_amount"]
                    procedure.save(update_fields=["description", "patient_reference", "expected_amount"])
                else:
                    CompanyServiceProcedure.objects.create(service=service, **item)
        return Response(service_payload(service))

    def delete(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        if request.data.get("confirm") is not True:
            return Response({"detail": "Confirme a eliminação e os respetivos efeitos."}, status=400)
        try:
            with transaction.atomic():
                service = service_for_update(profile, pk)
                if service is None:
                    return Response({"detail": "Serviço não encontrado."}, status=404)
                if CompanyServiceInvoiceItem.objects.filter(procedure__service=service).exists():
                    return Response({"detail": "Retire as faturas associadas antes de eliminar este serviço."}, status=409)
                for receipt in active_receipts(service).order_by("record_id", "created_record"):
                    void_receipt(profile, receipt, request.user)
                service.receipts.all().delete()
                service.delete()
        except (ProtectedError, RestrictedError):
            return Response({"detail": "Um movimento tem outros registos associados e não pode ser eliminado. Reveja as suas ligações."}, status=409)
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=409)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyServiceReceiptView(APIView):
    def post(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ReceiptInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        allocations = data.get("allocations", [])
        try:
            with transaction.atomic():
                service = service_for_update(profile, pk)
                if service is None:
                    return Response({"detail": "Serviço não encontrado."}, status=404)
                previous = service.receipts.filter(request_key=data["request_key"]).select_related("record").first()
                if previous:
                    if previous.voided_at or previous.amount != data["amount"] or (
                        data.get("record_id") and previous.record_id != data["record_id"]
                    ) or (
                        not data.get("record_id") and (
                            not previous.created_record or previous.record.payment_date != data["payment_date"]
                            or previous.record.bank_account_id != data["bank_account"]
                        )
                    ) or {a.procedure_id: a.amount for a in previous.allocations.all()} != {
                        a["procedure"]: a["amount"] for a in allocations
                    }:
                        return Response({"detail": "A chave deste recebimento já foi utilizada."}, status=409)
                    return Response({"recordId": previous.record_id, "service": service_payload(service)})
                if service.closed:
                    return Response({"detail": "Este serviço já está liquidado."}, status=400)
                validate_allocations(service, allocations, data["amount"])
                settled = validate_service_total(service, data["amount"], data["close"])
                if data.get("record_id"):
                    record = profile.financial_records.select_for_update().filter(pk=data["record_id"]).first()
                    if not record or record.settlement_parent_id or record.record_type != "income" or record.payment_status != "paid" or record.is_scheduled:
                        raise ValidationError("Selecione um movimento de receita pago desta empresa.")
                    if record.service_invoices.exists():
                        raise ValidationError("Este movimento já está associado a uma fatura de serviços.")
                    if record.counterparty_id and record.counterparty_id != service.counterparty_id:
                        raise ValidationError("A entidade do movimento não corresponde à do serviço.")
                    linked = record.service_receipts.filter(voided_at__isnull=True).aggregate(total=Sum("amount"))["total"] or ZERO
                    if linked + data["amount"] > record.total_amount:
                        raise ValidationError("O valor associado excede o saldo disponível do movimento.")
                    created_record = False
                else:
                    account = profile.bank_accounts.filter(pk=data["bank_account"]).first()
                    if account is None:
                        raise ValidationError("Selecione uma conta desta empresa.")
                    record = CompanyFinancialRecord.objects.create(
                        profile=profile, created_by=request.user, record_type="income",
                        description=f"Serviços prestados - {service.counterparty.name}"[:220],
                        counterparty=service.counterparty, issue_date=data["payment_date"],
                        amount_without_vat=data["amount"], total_amount=data["amount"], category="Serviços prestados",
                        vat_treatment="not_subject", payment_status="unpaid", bank_account=account,
                        calculation_source="service_receipt", calculation_source_id=service.pk,
                    )
                    execute_company_financial_record(record, payment_date=data["payment_date"])
                    record.bank_reconciled_at = None
                    record.save(update_fields=["bank_reconciled_at", "updated_at"])
                    created_record = True
                receipt = CompanyServiceReceipt.objects.create(
                    profile=profile, service=service, record=record, bank_account=record.bank_account,
                    request_key=data["request_key"], amount=data["amount"], created_record=created_record,
                    record_id_snapshot=record.pk,
                )
                CompanyServiceAllocation.objects.bulk_create([
                    CompanyServiceAllocation(receipt=receipt, procedure_id=a["procedure"], amount=a["amount"])
                    for a in allocations
                ])
                if data["close"] or settled:
                    service.closed = True
                    service.save(update_fields=["closed"])
                if created_record:
                    sync_fiscal(profile, record)
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=400)
        return Response({"recordId": record.pk, "service": service_payload(service)}, status=status.HTTP_201_CREATED)


class CompanyServiceReceiptAllocationView(APIView):
    def patch(self, request, pk, receipt_id):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ReallocationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        allocations = data["allocations"]
        try:
            with transaction.atomic():
                service = service_for_update(profile, pk)
                if service is None:
                    return Response({"detail": "Serviço não encontrado."}, status=404)
                receipt = active_receipts(service).filter(pk=receipt_id).first()
                if receipt is None:
                    return Response({"detail": "Recebimento não encontrado."}, status=404)
                record = profile.financial_records.select_for_update().get(pk=receipt.record_id)
                previous_amount = receipt.amount
                amount = data.get("amount", receipt.amount)
                other = record.service_receipts.filter(voided_at__isnull=True).exclude(pk=receipt.pk).aggregate(total=Sum("amount"))["total"] or ZERO
                if other + amount > record.total_amount:
                    raise ValidationError("O valor associado excede o saldo disponível do movimento.")
                validate_allocations(service, allocations, amount, exclude_receipt=receipt)
                settled = validate_service_total(service, amount, exclude_receipt=receipt)
                receipt.amount = amount
                receipt.save(update_fields=["amount"])
                receipt.allocations.all().delete()
                CompanyServiceAllocation.objects.bulk_create([
                    CompanyServiceAllocation(receipt=receipt, procedure_id=a["procedure"], amount=a["amount"])
                    for a in allocations
                ])
                if amount != previous_amount or settled:
                    service.closed = settled
                    service.save(update_fields=["closed"])
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=400)
        return Response(service_payload(service))

    def delete(self, request, pk, receipt_id):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        if request.data.get("confirm") is not True:
            return Response({"detail": "Confirme a remoção e os respetivos efeitos."}, status=400)
        try:
            with transaction.atomic():
                service = service_for_update(profile, pk)
                if service is None:
                    return Response({"detail": "Serviço não encontrado."}, status=404)
                receipt = active_receipts(service).filter(pk=receipt_id).first()
                if receipt is None:
                    return Response({"detail": "Recebimento não encontrado."}, status=404)
                void_receipt(profile, receipt, request.user)
                service.closed = False
                service.save(update_fields=["closed"])
        except (ProtectedError, RestrictedError):
            return Response({"detail": "O movimento tem outros registos associados e não pode ser eliminado."}, status=409)
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=409)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyServiceReopenView(APIView):
    def post(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        with transaction.atomic():
            service = service_for_update(profile, pk)
            if service is None:
                return Response({"detail": "Serviço não encontrado."}, status=404)
            service.closed = False
            service.save(update_fields=["closed"])
        return Response(service_payload(service))
