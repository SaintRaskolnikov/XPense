from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils.timezone import localdate
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from tracker.models import (
    CompanyFinancialRecord,
    CompanyService,
    CompanyServiceAllocation,
    CompanyServiceProcedure,
    CompanyServiceReceipt,
)
from tracker.views import execute_company_financial_record, get_company_fiscal_settings, get_user_company_profile

ZERO = Decimal("0.00")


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
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    payment_date = serializers.DateField()
    bank_account = serializers.IntegerField(min_value=1)
    allocations = AllocationInput(many=True, required=False, max_length=100)
    close = serializers.BooleanField(default=False)

    def validate_payment_date(self, value):
        if value > localdate():
            raise serializers.ValidationError("A data do recebimento não pode ser futura.")
        return value


class ReallocationInput(serializers.Serializer):
    allocations = AllocationInput(many=True, allow_empty=True, max_length=100)


def service_payload(service):
    procedures = list(service.procedures.prefetch_related("allocations"))
    receipts = list(service.receipts.select_related("record", "record__bank_account").prefetch_related("allocations"))
    expected = sum((p.expected_amount for p in procedures if p.expected_amount is not None), ZERO)
    known = all(p.expected_amount is not None for p in procedures)
    received = sum((r.record.total_amount for r in receipts), ZERO)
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
            "allocated": str(sum((a.amount for a in p.allocations.all()), ZERO)),
        } for p in procedures],
        "receipts": [{
            "id": r.pk,
            "amount": str(r.record.total_amount),
            "date": r.record.payment_date.isoformat(),
            "account": str(r.record.bank_account.label) if r.record.bank_account_id else "",
            "recordId": r.record_id,
            "allocations": [{"procedure": a.procedure_id, "amount": str(a.amount)} for a in r.allocations.all()],
        } for r in receipts],
    }


def profile_for_request(request):
    return get_user_company_profile(request, "can_manage_records")


class CompanyServicesView(APIView):
    def get(self, request):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        services = profile.services.select_related("counterparty").prefetch_related(
            "procedures__allocations", "receipts__record__bank_account", "receipts__allocations",
        )
        return Response({
            "services": [service_payload(service) for service in services],
            "counterparties": [{"id": c.pk, "name": str(c.name)} for c in profile.counterparties.all()],
            "accounts": [{"id": a.pk, "label": str(a.label)} for a in profile.bank_accounts.all()],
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
            CompanyServiceProcedure.objects.bulk_create([
                CompanyServiceProcedure(service=service, **p) for p in data["procedures"]
            ])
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
            service = profile.services.select_for_update().filter(pk=pk).first()
            if service is None:
                return Response({"detail": "Serviço não encontrado."}, status=404)
            counterparty = profile.counterparties.filter(pk=data["counterparty"]).first()
            if counterparty is None:
                return Response({"detail": "Selecione uma entidade desta empresa."}, status=400)
            if service.receipts.exists() and (service.counterparty_id != counterparty.pk or service.service_date != data["service_date"]):
                return Response({"detail": "Não pode alterar a entidade ou data após um recebimento."}, status=400)
            existing = {p.pk: p for p in service.procedures.all()}
            ids = [p["id"] for p in data["procedures"] if "id" in p]
            if len(ids) != len(set(ids)) or set(ids) != set(existing):
                return Response({"detail": "Os procedimentos existentes devem ser mantidos."}, status=400)
            expected = ZERO
            known = True
            for item in data["procedures"]:
                amount = item["expected_amount"]
                if amount is None:
                    known = False
                else:
                    expected += amount
                if "id" in item:
                    allocated = existing[item["id"]].allocations.aggregate(total=Sum("amount"))["total"] or ZERO
                    if amount is not None and amount < allocated:
                        return Response({"detail": "O valor de um procedimento não pode ser inferior aos recebimentos associados."}, status=400)
            received = service.receipts.aggregate(total=Sum("record__total_amount"))["total"] or ZERO
            if known and expected < received:
                return Response({"detail": "O total dos procedimentos não pode ser inferior ao já recebido."}, status=400)
            if service.closed and known and expected != received:
                return Response({"detail": "O total de um serviço liquidado deve ser igual ao valor recebido."}, status=400)
            service.counterparty = counterparty
            service.service_date = data["service_date"]
            service.save(update_fields=["counterparty", "service_date"])
            for item in data["procedures"]:
                if "id" in item:
                    procedure = existing[item["id"]]
                    procedure.description = item["description"]
                    procedure.expected_amount = item["expected_amount"]
                    procedure.save(update_fields=["description", "expected_amount"])
                else:
                    CompanyServiceProcedure.objects.create(service=service, **item)
            if known and expected == received:
                service.closed = True
                service.save(update_fields=["closed"])
        return Response(service_payload(service))


class CompanyServiceReceiptView(APIView):
    def post(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ReceiptInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        allocations = data.get("allocations", [])
        ids = [item["procedure"] for item in allocations]
        if len(set(ids)) != len(ids):
            return Response({"detail": "Cada procedimento só pode aparecer uma vez."}, status=400)
        if allocations and sum((item["amount"] for item in allocations), ZERO) != data["amount"]:
            return Response({"detail": "A soma dos valores associados deve ser igual ao recebimento."}, status=400)
        with transaction.atomic():
            service = profile.services.select_for_update().filter(pk=pk).select_related("counterparty").first()
            if service is None:
                return Response({"detail": "Serviço não encontrado."}, status=404)
            existing_receipt = service.receipts.filter(request_key=data["request_key"]).select_related("record").first()
            if existing_receipt:
                prior = {a.procedure_id: a.amount for a in existing_receipt.allocations.all()}
                supplied = {a["procedure"]: a["amount"] for a in allocations}
                if (existing_receipt.service_id != service.pk or existing_receipt.record.total_amount != data["amount"]
                        or existing_receipt.record.payment_date != data["payment_date"]
                        or existing_receipt.record.bank_account_id != data["bank_account"] or prior != supplied):
                    return Response({"detail": "A chave deste recebimento já foi utilizada."}, status=409)
                return Response({"recordId": existing_receipt.record_id, "service": service_payload(service)})
            if service.closed:
                return Response({"detail": "Este serviço já está liquidado."}, status=400)
            account = profile.bank_accounts.filter(pk=data["bank_account"]).first()
            if account is None:
                return Response({"detail": "Selecione uma conta desta empresa."}, status=400)
            procedures = {p.pk: p for p in service.procedures.all()}
            if not set(ids).issubset(procedures):
                return Response({"detail": "Procedimento inválido para este serviço."}, status=400)
            for item in allocations:
                procedure = procedures[item["procedure"]]
                allocated = procedure.allocations.aggregate(total=Sum("amount"))["total"] or ZERO
                if procedure.expected_amount is not None and allocated + item["amount"] > procedure.expected_amount:
                    return Response({"detail": "O valor associado excede o valor do procedimento."}, status=400)
            known = all(p.expected_amount is not None for p in procedures.values())
            expected = sum((p.expected_amount for p in procedures.values() if p.expected_amount is not None), ZERO)
            received = service.receipts.aggregate(total=Sum("record__total_amount"))["total"] or ZERO
            if known and received + data["amount"] > expected:
                return Response({"detail": "O recebimento excede o valor pendente."}, status=400)
            if data["close"] and known and received + data["amount"] != expected:
                return Response({"detail": "Ainda existe um valor pendente."}, status=400)
            record = CompanyFinancialRecord.objects.create(
                profile=profile, created_by=request.user, record_type="income",
                description=f"Serviços prestados - {service.counterparty.name}"[:220],
                counterparty=service.counterparty, issue_date=data["payment_date"],
                amount_without_vat=data["amount"], total_amount=data["amount"], category="Serviços prestados",
                vat_treatment="not_subject", payment_status="unpaid", bank_account=account,
                calculation_source="service_receipt", calculation_source_id=service.pk,
            )
            execute_company_financial_record(record, payment_date=data["payment_date"])
            receipt = CompanyServiceReceipt.objects.create(
                profile=profile, service=service, record=record, bank_account=account, request_key=data["request_key"],
            )
            CompanyServiceAllocation.objects.bulk_create([
                CompanyServiceAllocation(receipt=receipt, procedure_id=a["procedure"], amount=a["amount"])
                for a in allocations
            ])
            if data["close"] or (known and received + data["amount"] == expected):
                service.closed = True
                service.save(update_fields=["closed"])
            from .views import sync_company_fiscal_obligations

            sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), record.issue_date.year, record.issue_date.month)
        return Response({"recordId": record.pk, "service": service_payload(service)}, status=status.HTTP_201_CREATED)


class CompanyServiceReceiptAllocationView(APIView):
    def patch(self, request, pk, receipt_id):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        serializer = ReallocationInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        allocations = serializer.validated_data["allocations"]
        ids = [item["procedure"] for item in allocations]
        if len(set(ids)) != len(ids):
            return Response({"detail": "Cada procedimento só pode aparecer uma vez."}, status=400)
        with transaction.atomic():
            service = profile.services.select_for_update().filter(pk=pk).first()
            if service is None:
                return Response({"detail": "Serviço não encontrado."}, status=404)
            receipt = service.receipts.select_related("record").filter(pk=receipt_id).first()
            if receipt is None:
                return Response({"detail": "Recebimento não encontrado."}, status=404)
            if allocations and sum((item["amount"] for item in allocations), ZERO) != receipt.record.total_amount:
                return Response({"detail": "A soma dos valores associados deve ser igual ao recebimento."}, status=400)
            procedures = {p.pk: p for p in service.procedures.all()}
            if not set(ids).issubset(procedures):
                return Response({"detail": "Procedimento inválido para este serviço."}, status=400)
            for item in allocations:
                procedure = procedures[item["procedure"]]
                other = procedure.allocations.exclude(receipt=receipt).aggregate(total=Sum("amount"))["total"] or ZERO
                if procedure.expected_amount is not None and other + item["amount"] > procedure.expected_amount:
                    return Response({"detail": "O valor associado excede o valor do procedimento."}, status=400)
            receipt.allocations.all().delete()
            CompanyServiceAllocation.objects.bulk_create([
                CompanyServiceAllocation(receipt=receipt, procedure_id=a["procedure"], amount=a["amount"])
                for a in allocations
            ])
        return Response(service_payload(service))


class CompanyServiceReopenView(APIView):
    def post(self, request, pk):
        profile = profile_for_request(request)
        if profile is None:
            return Response({"detail": "Sem acesso aos movimentos da empresa."}, status=404)
        with transaction.atomic():
            service = profile.services.select_for_update().filter(pk=pk).first()
            if service is None:
                return Response({"detail": "Serviço não encontrado."}, status=404)
            service.closed = False
            service.save(update_fields=["closed"])
        return Response(service_payload(service))
