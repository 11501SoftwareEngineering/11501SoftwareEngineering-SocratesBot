"""Prometheus metrics for the API, scraped by the monitoring stack.

``/metrics`` lives outside ``/api`` on purpose: nginx only proxies ``/api/``
(and returns 404 for ``/metrics``), so it is reachable from the Docker network
only. Labels use the route template (``/api/v1/sessions/{sessionId}``), never
the raw path, so ids do not blow up the series count.

Exported series (the instrumentator's default set):
  http_requests_total{handler, method, status}
  http_request_size_bytes{handler}, http_response_size_bytes{handler}
  http_request_duration_seconds{handler, method}   per-route histogram
  http_request_duration_highr_seconds              fine-grained, all routes
  http_requests_inprogress{handler, method}

Each ``http_request_duration_seconds`` observation made inside a trace carries
the exemplar ``trace_id``, so Grafana links a latency spike to the trace in
Tempo. Only OpenMetrics carries exemplars: ``/metrics`` answers in OpenMetrics
when the ``Accept`` header asks for it (Prometheus does), else in the classic
text format.

Also on the default registry (app/core/presence.py):
  online_users   users seen on an authenticated request in the last 5 minutes;
                 read from Redis, so every worker reports the same value
                 (use max() in Grafana)

From ``record_stream_failure``:
  stream_failures_total{handler, method, status}
                 SSE replies that failed after the response started. Their HTTP
                 status is already 200, so http_requests_total counts them as
                 200; ``status`` here is the one in the ``error`` event.

Counters live in this process: fine for the single ``fastapi run`` worker in
backend/Dockerfile. With ``--workers`` > 1 each worker would answer with its
own numbers, and prometheus_client's multiprocess mode drops exemplars.

Streaming responses (SSE) count until the response starts, not until the stream
ends, so a long chat stream does not look like a slow request.
"""

import re

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.trace import StatusCode
from prometheus_client import REGISTRY, Counter, Histogram
from prometheus_client.exposition import choose_encoder
from prometheus_fastapi_instrumentator import Instrumentator, metrics

from app.core.api_paths import api_v1

METRICS_PATH = "/metrics"

# Seconds; the top buckets cover AI-backed routes that wait on the model.
LATENCY_BUCKETS = (0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)
# metrics.default()'s buckets for the unlabelled histogram.
HIGHR_BUCKETS = (
    *(0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75),
    *(1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 7.5, 10, 30, 60),
)

# metrics.default() builds this histogram with no way to pass an exemplar.
LATENCY = Histogram(
    "http_request_duration_seconds",
    "Latency with only few buckets by handler. "
    "Made to be only used if aggregation by handler is important. ",
    labelnames=("method", "handler"),
    buckets=LATENCY_BUCKETS,
)


STREAM_FAILURES = Counter(
    "stream_failures_total",
    "Streamed responses that failed after the 200 status was sent, "
    "by the status reported in the stream.",
    labelnames=("handler", "method", "status"),
)


def record_stream_failure(handler: str, method: str, status: int) -> None:
    """Count a failure inside a stream; a 5xx also marks the request's span.

    Call it in the request's own context, so the current span is the request's.
    The span may have ended already if the client disconnected.
    """
    STREAM_FAILURES.labels(handler, method, str(status)).inc()
    span = trace.get_current_span()
    if status >= 500 and span.is_recording():
        span.set_status(StatusCode.ERROR)
        span.set_attribute("error.type", str(status))


def observe_latency(info: metrics.Info) -> None:
    span = trace.get_current_span().get_span_context()
    exemplar = (
        {"trace_id": trace.format_trace_id(span.trace_id)} if span.is_valid else None
    )
    LATENCY.labels(info.method, info.modified_handler).observe(
        info.modified_duration_without_streaming, exemplar
    )


def setup_metrics(app: FastAPI) -> None:
    instrumentator = Instrumentator(
        # Keep 401/429 apart: login failures and rate limiting are panels.
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        should_instrument_requests_inprogress=True,
        inprogress_labels=True,
        should_exclude_streaming_duration=True,
        # Regexes matched with search(): anchor them, "/" alone would match all.
        excluded_handlers=[
            f"^{re.escape(path)}$" for path in (METRICS_PATH, api_v1("health"), "/")
        ],
    )
    # The rest of metrics.default(), with its names, labels and help text.
    by_handler = {"should_include_method": False, "should_include_status": False}
    instrumentator.add(
        metrics.requests(),
        metrics.request_size(
            metric_doc="Content length of incoming requests by handler. "
            "Only value of header is respected. Otherwise ignored. "
            "No percentile calculated. ",
            **by_handler,
        ),
        metrics.response_size(
            metric_doc="Content length of outgoing responses by handler. "
            "Only value of header is respected. Otherwise ignored. "
            "No percentile calculated. ",
            **by_handler,
        ),
        metrics.latency(
            metric_name="http_request_duration_highr_seconds",
            metric_doc="Latency with many buckets but no API specific labels. "
            "Made for more accurate percentile calculations. ",
            should_include_handler=False,
            should_include_method=False,
            should_include_status=False,
            should_exclude_streaming_duration=True,
            buckets=HIGHR_BUCKETS,
        ),
        observe_latency,
    )
    instrumentator.instrument(app)

    @app.get(METRICS_PATH, include_in_schema=False)
    def serve_metrics(request: Request) -> Response:
        encoder, content_type = choose_encoder(request.headers.get("accept", ""))
        return Response(encoder(REGISTRY), media_type=content_type)
