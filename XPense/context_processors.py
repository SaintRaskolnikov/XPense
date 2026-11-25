# XPense/context_processors.py
from user.models import CustomUser
import json
from functools import lru_cache

from django.conf import settings
from django.db import connection
from django.db.utils import OperationalError, ProgrammingError


def model_columns_exist(model, required_columns):
    try:
        table_name = model._meta.db_table
        if table_name not in connection.introspection.table_names():
            return False
        with connection.cursor() as cursor:
            table_description = connection.introspection.get_table_description(cursor, table_name)
        available_columns = {column.name for column in table_description}
        return all(column in available_columns for column in required_columns)
    except Exception:
        return False

def user_info(request):
    is_company_area = request.path.startswith('/tracker/company')
    if request.user.is_authenticated:
        try:
            # Fetch the user profile and retrieve the profile picture URL
            profile = CustomUser.objects.get(id=request.user.id)
            profile_picture = profile.profile_picture_url if profile.profile_picture_url else None  # Ensure it gets the Cloudinary URL
        except CustomUser.DoesNotExist:
            profile_picture = None  # Handle case where user profile doesn't exist

        unread_expense_alerts = 0
        pending_settlement_confirmations = 0
        try:
            from tracker.models import TeamExpenseAlert, TeamSettlement

            if model_columns_exist(TeamExpenseAlert, {"recipient_id", "is_read"}):
                unread_expense_alerts = TeamExpenseAlert.objects.filter(
                    recipient=request.user,
                    is_read=False,
                ).count()

            if model_columns_exist(TeamSettlement, {"to_user_id", "status"}):
                pending_settlement_confirmations = TeamSettlement.objects.filter(
                    to_user=request.user,
                    status=TeamSettlement.STATUS_PENDING,
                ).count()
        except (ProgrammingError, OperationalError):
            unread_expense_alerts = 0
            pending_settlement_confirmations = 0

        team_notifications_unread_count = unread_expense_alerts + pending_settlement_confirmations
        return {
            'username': request.user.username,
            'email': request.user.email,
            'profile_picture': profile_picture,
            'team_notifications_unread_count': team_notifications_unread_count,
            'is_company_area': is_company_area,
        }
    return {'is_company_area': is_company_area}


@lru_cache(maxsize=8)
def _load_translation_file(language):
    try:
        with open(settings.BASE_DIR / 'locale' / language / 'translation.json', 'r', encoding='utf-8') as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def load_translations(language):
    language = language if language in {'en', 'pt', 'de', 'fr'} else 'en'
    translations = dict(_load_translation_file('en'))
    if language != 'en':
        translations.update(_load_translation_file(language))
    return translations

def translation_context_processor(request):
    try:
        translations = load_translations(request.user.language)
    except:
        translations = load_translations('en')

    return {'t': translations}
