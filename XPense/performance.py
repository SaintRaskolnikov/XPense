import hashlib
import json
import logging
import time
import uuid
from contextlib import ExitStack

import sqlparse
from django.conf import settings
from django.db import connections
from sqlparse import tokens


logger = logging.getLogger("xpense.performance")


def valid_id(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def sql_shape(sql):
    parts = []
    for token_type, value in sqlparse.lexer.tokenize(sql):
        if token_type in tokens.Keyword or token_type in tokens.DML or token_type in tokens.DDL:
            parts.append(value.upper())
        elif token_type in tokens.Punctuation or token_type in tokens.Operator:
            parts.append(value)
        elif token_type not in tokens.Whitespace and token_type not in tokens.Comment:
            parts.append("?")
    return " ".join(parts)[:2000]


class PerformanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.PERFORMANCE_LOGGING:
            return self.get_response(request)

        request_id = str(uuid.uuid4())
        navigation_id = valid_id(request.headers.get("X-Performance-Id"))
        fetch_id = valid_id(request.headers.get("X-Performance-Fetch-Id"))
        started = time.perf_counter()
        query_count = 0
        sql_ms = 0.0
        status = 500

        def execute_wrapper(execute, sql, params, many, context):
            nonlocal query_count, sql_ms
            query_started = time.perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                duration = (time.perf_counter() - query_started) * 1000
                query_count += 1
                sql_ms += duration
                if duration >= settings.PERFORMANCE_SLOW_SQL_MS:
                    logger.info(json.dumps({
                        "event": "slow_sql",
                        "request_id": request_id,
                        "navigation_id": navigation_id,
                        "fetch_id": fetch_id,
                        "database": context["connection"].alias,
                        "duration_ms": round(duration, 2),
                        "many": many,
                        "fingerprint": hashlib.sha256(sql.encode("utf-8")).hexdigest(),
                        "shape": sql_shape(sql),
                    }))

        try:
            with ExitStack() as stack:
                for alias in connections:
                    stack.enter_context(connections[alias].execute_wrapper(execute_wrapper))
                response = self.get_response(request)
                status = response.status_code
                response["X-Performance-Id"] = navigation_id or request_id
                return response
        finally:
            match = getattr(request, "resolver_match", None)
            view_ms = getattr(request, "_performance_view_ms", None)
            logger.info(json.dumps({
                "event": "django_request",
                "request_id": request_id,
                "navigation_id": navigation_id,
                "fetch_id": fetch_id,
                "route": match.view_name if match else None,
                "method": request.method,
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                "view_ms": round(view_ms, 2) if view_ms is not None else None,
                "sql_count": query_count,
                "sql_ms": round(sql_ms, 2),
            }))
