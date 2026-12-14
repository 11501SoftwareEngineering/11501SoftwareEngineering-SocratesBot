import json
import logging
import re
from collections.abc import Mapping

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
from opentelemetry.sdk.logs import (
    LoggerProvider,
    ReadWriteLogRecord,
    SynchronousMultiLogRecordProcessor,
)
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import (
    Event,
    ReadableSpan,
    SynchronousMultiSpanProcessor,
    TracerProvider,
)
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON, ParentBased
from opentelemetry.trace import Status, StatusCode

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
_TRACEBACK = "Traceback (most recent call last):"
_CHAINED = frozenset(
    {
        "The above exception was the direct cause of the following exception:",
        "During handling of the above exception, another exception occurred:",
    }
)
_FRAME = re.compile(r'  File "[^"]*", line \d+, in \S+')
_EXCEPTION_TYPE = re.compile(r"[\w.<>]+")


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


def frames_only(stacktrace: str) -> str:
    """The traceback with each exception's type but not its message.

    Messages can hold user data: pydantic's ``input_value``, a database error's DETAIL.
    Lines of any other shape are dropped.
    """
    out: list[str] = []
    state = "start"
    code_follows = False
    for line in stacktrace.splitlines():
        if line in _CHAINED:
            out += ["", line, ""]
            state = "start"
        elif state == "message" or not line.strip():
            continue
        elif state == "start" and line == _TRACEBACK:
            out.append(line)
            state = "frames"
        elif state == "frames" and line.startswith(" "):
            if _FRAME.fullmatch(line):
                out.append(line)
                code_follows = True
            elif code_follows and line.startswith("    "):
                out.append(line)
                code_follows = False
        else:
            name = line.split(":", 1)[0]
            if _EXCEPTION_TYPE.fullmatch(name):
                out.append(name)
            state = "message"
    return "\n".join(out)


def _without_message(attributes: Mapping) -> dict:
    kept = {k: v for k, v in attributes.items() if k != "exception.message"}
    if stacktrace := kept.get("exception.stacktrace"):
        kept["exception.stacktrace"] = frames_only(stacktrace)
    return kept


class _SpansWithoutExceptionMessages(SynchronousMultiSpanProcessor):
    def on_end(self, span: ReadableSpan) -> None:
        exceptions = [event for event in span.events if event.name == "exception"]
        if exceptions or span.status.description:
            error = span.status.status_code is StatusCode.ERROR
            span = ReadableSpan(
                name=span.name,
                context=span.context,
                parent=span.parent,
                resource=span.resource,
                attributes=span.attributes,
                events=[
                    Event(e.name, _without_message(e.attributes), e.timestamp)
                    if e.name == "exception"
                    else e
                    for e in span.events
                ],
                links=span.links,
                kind=span.kind,
                status=Status(
                    span.status.status_code,
                    exceptions[-1].attributes.get("exception.type")
                    if error and exceptions
                    else None,
                ),
                start_time=span.start_time,
                end_time=span.end_time,
                instrumentation_scope=span.instrumentation_scope,
            )
        super().on_end(span)


class _LogsWithoutExceptionMessages(SynchronousMultiLogRecordProcessor):
    def on_emit(self, log_record: ReadWriteLogRecord) -> None:
        record = log_record.log_record
        if record.attributes and "exception.type" in record.attributes:
            record.attributes = _without_message(record.attributes)
        super().on_emit(log_record)


def setup_telemetry(app: FastAPI) -> None:
    resource = Resource.create(
        {"service.name": SERVICE_NAME, "deployment.environment.name": settings.APP_ENV}
    )
    tracer_provider = TracerProvider(
        resource=resource,
        sampler=ParentBased(ALWAYS_ON),
        active_span_processor=_SpansWithoutExceptionMessages(),
    )
    logger_provider = LoggerProvider(
        resource=resource,
        multi_log_record_processor=_LogsWithoutExceptionMessages(),
    )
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
