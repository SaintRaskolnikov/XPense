from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views

app_name = "api"

urlpatterns = [
    path("health/", views.health, name="health"),
    path("csrf/", views.csrf_token, name="csrf"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    path("bootstrap/", views.BootstrapView.as_view(), name="bootstrap"),
    path("translations/", views.TranslationsView.as_view(), name="translations"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/register/", views.RegisterView.as_view(), name="register"),
    path("auth/me/", views.CurrentUserView.as_view(), name="current_user"),
    path("personal/dashboard/", views.PersonalDashboardView.as_view(), name="personal_dashboard"),
]
