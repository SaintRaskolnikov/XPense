from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import CompanyCostCenter, Project


@receiver(post_save, sender=Project)
def create_project_cost_center(sender, instance, created, raw=False, **kwargs):
    if not created or raw or not instance.company_profile_id:
        return
    name = str(instance.name).strip()
    base = name
    number = 0
    while CompanyCostCenter.objects.filter(profile_id=instance.company_profile_id, name=name).exists():
        number += 1
        suffix = f" ({instance.pk})" if number == 1 else f" ({instance.pk}-{number})"
        name = f"{base[:180 - len(suffix)]}{suffix}"
    CompanyCostCenter.objects.create(profile_id=instance.company_profile_id, project=instance, name=name)
