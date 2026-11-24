from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.deletion import ProtectedError, RestrictedError
from django.utils.timezone import localdate, now
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from tracker.models import (
    CompanyBankAccount,
    CompanyFinancialRecord,
    CompanyService,
    CompanyServiceAllocation,
    CompanyServiceProcedure,
    CompanyServiceReceipt,
)
from tracker.views import execute_company_financial_record, get_company_fiscal_settings, get_user_company_profile

ZERO = Decimal("0.00")
MAX_AMOUNT = Decimal("9999999999.99")


class ProcedureInput(serializers.Serializer):
    id = serializers.IntegerField(required=False, min_value=1)
    description = serializers.CharField(max_length=220, trim_whitespace=True)
    expected_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, allow_null=True)


class ServiceInput(serializers.Serializer):
    counterparty = serializers.IntegerField(min_value=1)
    service_date = serializers.DateField()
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


def pending_service_summary(profile):
    services = profile.services.filter(closed=False).prefetch_related(
        "procedures",
        Prefetch("receipts", queryset=CompanyServiceReceipt.objects.filter(voided_at__isnull=True), to_attr="pending_receipts"),
    )
    count = unknown = 0
    outstanding = ZERO
    for service in services:
        count += 1
        procedures = list(service.procedures.all())
        if any(procedure.expected_amount is None for procedure in procedures):
            unknown += 1
        else:
            outstanding += sum((procedure.expected_amount for procedure in procedures), ZERO) - sum(
                (receipt.amount for receipt in service.pending_receipts), ZERO,
            )
    return {"count": count, "unknownCount": unknown, "knownOutstanding": str(outstanding)}


def service_payload(service):
    procedures = list(service.procedures.all())
    receipts = getattr(service, "active_receipt_rows", None)
    if receipts is None:
        receipts = list(receipt_queryset().filter(service=service))
    expected = sum((p.expected_amount for p in procedures if p.expected_amount is not None), ZERO)
    known = all(p.expected_amount is not None for p in procedures)
    received = sum((r.amount for r in receipts), ZERO)
    return {
        "id": service.pk,
        "counterpartyId": service.counterparty_id,
        "counterparty": str(service.counterparty.name),
        "date": service.service_date.isoformat(),
        "closed": service.closed,
        "expected": str(expected) if known else None,
        "received": str(received),
        "outstanding": str(expected - received) if known else None,
        "procedures": [{
            "id": p.pk,
            "description": str(p.description),
            "expected": str(p.expected_amount) if p.expected_amount is not None else None,
            "allocated": str(sum((a.amount for a in p.allocations.all() if a.receipt.voided_at is None), ZERO)),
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
    return profile.services.select_for_update().filter(pk=pk).select_related("counterparty").first()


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
        allocated = existing.aggregate(total=Sum("amount"))["total"] or ZERO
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
    if known and received + amount > expected:
        raise ValidationError("O recebimento excede o valor pendente.")
    if close and known and received + amount != expected:
        raise ValidationError("Ainda existe um valor pendente.")
    return known and received + amount == expected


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
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        services = profile.services.select_related("counterparty").prefetch_related(
            Prefetch("procedures", queryset=CompanyServiceProcedure.objects.prefetch_related("allocations__receipt")),
            Prefetch("receipts", queryset=receipt_queryset(), to_attr="active_receipt_rows"),
        )
        records = (
            profile.financial_records.filter(record_type="income", payment_status="paid", is_scheduled=False, total_amount__gt=ZERO)
            .select_related("counterparty", "bank_account")
            .annotate(linked_total=Sum("service_receipts__amount", filter=Q(service_receipts__voided_at__isnull=True)))
        )
        available = []
        for record in records:
            linked = record.linked_total or ZERO
            if record.total_amount > linked:
                available.append({
                    "id": record.pk, "description": str(record.description),
                    "counterpartyId": record.counterparty_id,
                    "date": (record.payment_date or record.issue_date).isoformat(),
                    "total": str(record.total_amount), "available": str(record.total_amount - linked),
                })
        return Response({
            "services": [service_payload(service) for service in services],
            "counterparties": [{"id": c.pk, "name": str(c.name)} for c in profile.counterparties.all()],
            "accounts": [{"id": a.pk, "label": str(a.label)} for a in profile.bank_accounts.all()],
            "availableRecords": available,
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
        if any("id" in p for p in data["procedures"]):
            return Response({"detail": "Os procedimentos de um novo serviço não podem ter identificador."}, status=400)
        with transaction.atomic():
            service = CompanyService.objects.create(
                profile=profile, counterparty=counterparty, service_date=data["service_date"], created_by=request.user,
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
            if active_receipts(service).exists() and service.counterparty_id != counterparty.pk:
                return Response({"detail": "Retire os recebimentos antes de alterar a entidade."}, status=400)
            existing = {p.pk: p for p in service.procedures.all()}
            ids = [p["id"] for p in data["procedures"] if "id" in p]
            if len(ids) != len(set(ids)) or not set(ids).issubset(existing):
                return Response({"detail": "Procedimento inválido para este serviço."}, status=400)
            removed = set(existing) - set(ids)
            if CompanyServiceAllocation.objects.filter(procedure_id__in=removed, receipt__voided_at__isnull=True).exists():
                return Response({"detail": "Retire as associações antes de remover um procedimento."}, status=400)
            expected = ZERO
            known = True
            for item in data["procedures"]:
                amount = item["expected_amount"]
                if amount is None:
                    known = False
                else:
                    expected += amount
                if "id" in item:
                    allocated = existing[item["id"]].allocations.filter(receipt__voided_at__isnull=True).aggregate(total=Sum("amount"))["total"] or ZERO
                    if amount is not None and amount < allocated:
                        return Response({"detail": "O valor de um procedimento não pode ser inferior aos recebimentos associados."}, status=400)
            received = active_receipts(service).aggregate(total=Sum("amount"))["total"] or ZERO
            if known and expected < received:
                return Response({"detail": "O total dos procedimentos não pode ser inferior ao já recebido."}, status=400)
            if service.closed and known and expected != received:
                return Response({"detail": "Reabra o serviço antes de alterar o total liquidado."}, status=400)
            service.counterparty = counterparty
            service.service_date = data["service_date"]
            if known and expected == received:
                service.closed = True
            service.save(update_fields=["counterparty", "service_date", "closed"])
            CompanyServiceProcedure.objects.filter(pk__in=removed, service=service).delete()
            for item in data["procedures"]:
                if "id" in item:
                    procedure = existing[item["id"]]
                    procedure.description = item["description"]
                    procedure.expected_amount = item["expected_amount"]
                    procedure.save(update_fields=["description", "expected_amount"])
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
                    if not record or record.record_type != "income" or record.payment_status != "paid" or record.is_scheduled:
                        raise ValidationError("Selecione um movimento de receita pago desta empresa.")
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
