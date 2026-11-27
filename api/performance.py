import time

from django.conf import settings
from rest_framework.views import APIView as DRFAPIView


class APIView(DRFAPIView):
    def dispatch(self, request, *args, **kwargs):
        if not settings.PERFORMANCE_LOGGING:
            return super().dispatch(request, *args, **kwargs)

        started = time.perf_counter()
        try:
            return super().dispatch(request, *args, **kwargs)
        finally:
            request._performance_view_ms = (time.perf_counter() - started) * 1000
