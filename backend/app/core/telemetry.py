import json
import logging
import re

from fastapi import FastAPI
from opentelemetry import propagate, trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.logs import get_logger_provider, set_logger_provider
from opentelemetry.propagators.textmap import TextMapPropagator
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON, ParentBased

from app.core.api_paths import api_v1
from app.core.config import settings
from app.core.database import engine
from app.core.metrics import METRICS_PATH

SERVICE_NAME = "squicrates-backend"
LOG_RECORD_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
_UNTRACED_PATHS = (METRICS_PATH, api_v1("health"), "/")
# The SDK's own warnings (an export failing while the collector is down) would
# be exported, fail and log again. SQL echo logs bound values.
_NOT_EXPORTED_LOGGERS = ("opentelemetry", "sqlalchemy")
# Bounds one export, retries included. Shutdown waits out the export in flight
# and a final one, per signal in turn: a down or hung collector costs ~4x this.
_EXPORT_TIMEOUT_S = 1.0


class _NoPropagation(TextMapPropagator):
    """An empty CompositePropagator extracts ``None``, which the ASGI middleware
    cannot attach.
    """

    def extract(self, carrier, context=None, getter=None) -> Context:
        return context if context is not None else Context()

    def inject(self, carrier, context=None, setter=None) -> None:
        pass

    @property
    def fields(self) -> set[str]:
        return set()


def current_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    return trace.format_trace_id(context.trace_id) if context.is_valid else None


class _ConsoleFormatter(logging.Formatter):
    def formatMessage(self, record: logging.LogRecord) -> str:
        line = super().formatMessage(record)
        extra = {k: v for k, v in vars(record).items() if k not in LOG_RECORD_FIELDS}
        if extra:
            line += " " + json.dumps(
                extra, ensure_ascii=False, default=str, separators=(",", ":")
            )
        if trace_id := current_trace_id():
            line += f" trace_id={trace_id}"
        return line


def setup_telemetry(app: FastAPI) -> None:
    resource = Resource.create(
        {"service.name": SERVICE_NAME, "deployment.environment.name": settings.APP_ENV}
    )
    tracer_provider = TracerProvider(resource=resource, sampler=ParentBased(ALWAYS_ON))
    logger_provider = LoggerProvider(resource=resource)
    if endpoint := settings.OTEL_EXPORTER_OTLP_ENDPOINT.rstrip("/"):
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(
                    endpoint=f"{endpoint}/v1/traces", timeout=_EXPORT_TIMEOUT_S
                )
            )
        )
        logger_provider.add_log_record_processor(
            BatchLogRecordProcessor(
                OTLPLogExporter(
                    endpoint=f"{endpoint}/v1/logs", timeout=_EXPORT_TIMEOUT_S
                )
            )
        )
    trace.set_tracer_provider(tracer_provider)
    set_logger_provider(logger_provider)
    propagate.set_global_textmap(_NoPropagation())

    console = logging.StreamHandler()
    console.setFormatter(_ConsoleFormatter("%(levelname)s:     %(name)s - %(message)s"))
    exported = LoggingHandler(logger_provider=logger_provider)
    exported.addFilter(lambda record: not record.name.startswith(_NOT_EXPORTED_LOGGERS))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(console)
    root.addHandler(exported)

    FastAPIInstrumentor.instrument_app(
        app,
        excluded_urls=",".join(
            rf"^https?://[^/]+{re.escape(path)}$" for path in _UNTRACED_PATHS
        ),
        # One span per request, not one per SSE chunk.
        exclude_spans=["send", "receive"],
    )
    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)
    RedisInstrumentor().instrument()
    HTTPXClientInstrumentor().instrument()


def shutdown_telemetry() -> None:
    trace.get_tracer_provider().shutdown()
    get_logger_provider().shutdown()
