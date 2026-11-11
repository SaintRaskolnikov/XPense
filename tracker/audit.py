import json
from contextvars import ContextVar

from django.core.serializers.json import DjangoJSONEncoder
from django.contrib.auth import get_user_model
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from .models import CompanyDocument, CompanyFinancialRecord, CompanyProfile, CompanyRecordAudit


current_actor = ContextVar("company_record_actor", default=None)


class CompanyAuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        token = current_actor.set(user if user.is_authenticated else None)
        try:
            return self.get_response(request)
        finally:
            current_actor.reset(token)


def record_snapshot(record):
    values = {field.attname: getattr(record, field.attname) for field in record._meta.concrete_fields}
    values["payer_name"] = str(record.payer_employee.name) if record.payer_employee_id else ""
    values["bank_name"] = str(record.bank_account.label) if record.bank_account_id else ""
    values["document_title"] = str(record.document.title) if record.document_id else ""
    values["document_file"] = record.document.file.name if record.document_id and record.document.file else ""
    values["document_status"] = record.document.status if record.document_id else ""
    return json.dumps(
        values,
        cls=DjangoJSONEncoder,
        ensure_ascii=False,
    )


@receiver(post_save, sender=CompanyFinancialRecord)
def audit_record_save(sender, instance, created, raw, using, **kwargs):
    if raw:
        return
    persisted = sender.objects.using(using).get(pk=instance.pk)
    actor = current_actor.get()
    CompanyRecordAudit.objects.using(using).create(
        profile_id=persisted.profile_id,
        record_id=persisted.pk,
        actor=actor,
        actor_label=actor.get_username() if actor else "",
        action="created" if created else "updated",
        snapshot=record_snapshot(persisted),
    )


@receiver(pre_delete, sender=CompanyFinancialRecord)
def audit_record_delete(sender, instance, using, origin=None, **kwargs):
    origin_model = getattr(origin, "model", type(origin))
    if origin_model in {CompanyProfile, get_user_model()}:
        return
    actor = current_actor.get()
    CompanyRecordAudit.objects.using(using).create(
        profile_id=instance.profile_id,
        record_id=instance.pk,
        actor=actor,
        actor_label=actor.get_username() if actor else "",
        action="deleted",
        snapshot=record_snapshot(instance),
    )


@receiver(post_save, sender=CompanyDocument)
def audit_linked_document_save(sender, instance, created, raw, using, **kwargs):
    if raw or created:
        return
    actor = current_actor.get()
    for record in instance.financial_records.using(using).select_related("payer_employee", "bank_account", "document"):
        CompanyRecordAudit.objects.using(using).create(
            profile_id=record.profile_id, record_id=record.pk, actor=actor,
            actor_label=actor.get_username() if actor else "", action="document",
            snapshot=record_snapshot(record),
        )
