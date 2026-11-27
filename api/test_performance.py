import json
import uuid

from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from XPense.performance import PerformanceMiddleware, sql_shape
from user.models import CustomUser


class SqlShapeTests(SimpleTestCase):
    def test_sql_shape_does_not_expose_identifiers_literals_or_comments(self):
        shape = sql_shape('SELECT "private_column" FROM "private_table" WHERE name = \'secret\' AND id = 42 /* sensitive */')
        for value in ("private_column", "private_table", "secret", "42", "sensitive"):
            self.assertNotIn(value, shape)
        self.assertIn("SELECT", shape)
        self.assertIn("WHERE", shape)


class PerformanceMiddlewareTests(TestCase):
    @override_settings(PERFORMANCE_LOGGING=True, PERFORMANCE_SLOW_SQL_MS=0)
    def test_logs_queries_and_correlates_request_without_values(self):
        navigation_id = str(uuid.uuid4())
        fetch_id = str(uuid.uuid4())
        request = RequestFactory().get(
            "/api/v1/health/?secret=hidden",
            HTTP_X_PERFORMANCE_ID=navigation_id,
            HTTP_X_PERFORMANCE_FETCH_ID=fetch_id,
        )

        def view(_request):
            with connection.cursor() as cursor:
                cursor.execute("SELECT %s", ["private parameter"])
                cursor.fetchone()
                cursor.execute("SELECT 'private literal'")
                cursor.fetchone()
            return HttpResponse("ok")

        with self.assertLogs("xpense.performance", level="INFO") as logs:
            response = PerformanceMiddleware(view)(request)

        events = [json.loads(record.getMessage()) for record in logs.records]
        summary = next(event for event in events if event["event"] == "django_request")
        queries = [event for event in events if event["event"] == "slow_sql"]
        self.assertEqual(response["X-Performance-Id"], navigation_id)
        self.assertEqual(summary["navigation_id"], navigation_id)
        self.assertEqual(summary["fetch_id"], fetch_id)
        self.assertEqual(summary["sql_count"], 2)
        self.assertGreaterEqual(summary["sql_ms"], 0)
        self.assertEqual(len(queries), 2)
        self.assertTrue(all(query["request_id"] == summary["request_id"] for query in queries))
        self.assertNotIn("private", str(events))
        self.assertNotIn("hidden", str(events))

    @override_settings(PERFORMANCE_LOGGING=True, PERFORMANCE_SLOW_SQL_MS=100000)
    def test_invalid_ids_are_not_logged_or_reflected(self):
        request = RequestFactory().get("/", HTTP_X_PERFORMANCE_ID="private information")
        with self.assertLogs("xpense.performance", level="INFO") as logs:
            response = PerformanceMiddleware(lambda request: HttpResponse())(request)
        event = json.loads(logs.records[0].getMessage())
        self.assertIsNone(event["navigation_id"])
        self.assertEqual(response["X-Performance-Id"], event["request_id"])
        self.assertNotIn("private information", logs.output[0])

    @override_settings(PERFORMANCE_LOGGING=True, PERFORMANCE_SLOW_SQL_MS=100000)
    def test_api_dispatch_and_response_rendering_are_measured_separately(self):
        user = CustomUser.objects.create_user(username="performance-test", password="test-pass")
        self.client.force_login(user)
        with self.assertLogs("xpense.performance", level="INFO") as logs:
            response = self.client.get(reverse("api:bootstrap"))
        event = next(json.loads(record.getMessage()) for record in logs.records if '"django_request"' in record.getMessage())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(event["route"], "api:bootstrap")
        self.assertIsNotNone(event["view_ms"])
        self.assertGreaterEqual(event["duration_ms"], event["view_ms"])
        self.assertGreater(event["sql_count"], 0)

    @override_settings(PERFORMANCE_LOGGING=False)
    def test_disabled_does_not_add_header_or_log(self):
        response = PerformanceMiddleware(lambda request: HttpResponse())(RequestFactory().get("/"))
        self.assertNotIn("X-Performance-Id", response)
