"""Prometheus metrics for the API, scraped by the monitoring stack.

``/metrics`` lives outside ``/api`` on purpose: nginx only proxies ``/api/``
(and returns 404 for ``/metrics``), so it is reachable from the Docker network
only. Labels use the route template (``/api/v1/sessions/{sessionId}``), never
the raw path, so ids do not blow up the series count.

Exported series (all from prometheus-fastapi-instrumentator):
  http_requests_total{handler, method, status}
  http_request_duration_seconds{handler, method}   per-route histogram
  http_request_duration_highr_seconds              fine-grained, all routes
  http_requests_inprogress{handler, method}

Counters live in this process: fine for the single ``fastapi run`` worker in
backend/Dockerfile. With ``--workers`` > 1 each worker would answer with its
own numbers; set ``PROMETHEUS_MULTIPROC_DIR`` first.

Streaming responses (SSE) count until the response starts, not until the stream
ends, so a long chat stream does not look like a slow request.
"""

import re

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator, metrics

from app.core.api_paths import api_v1

METRICS_PATH = "/metrics"

# Seconds; the top buckets cover AI-backed routes that wait on the model.
LATENCY_BUCKETS = (0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)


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
    instrumentator.add(
        metrics.default(
            should_exclude_streaming_duration=True,
            latency_lowr_buckets=LATENCY_BUCKETS,
        )
    )
    instrumentator.instrument(app).expose(
        app, endpoint=METRICS_PATH, include_in_schema=False
    )
