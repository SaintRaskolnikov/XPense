from drf_spectacular.utils import OpenApiExample


HEALTH_EXAMPLE = OpenApiExample(
    "Healthy service",
    value={
        "status": "ok",
        "service": "xpense-django",
        "authenticated": False,
    },
)
