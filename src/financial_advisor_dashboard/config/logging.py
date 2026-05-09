"""structlog configuration. JSON-formatted logs with request-id correlation.

Why structlog over stdlib ``logging``:

- **Structured key/value events.** Calls look like
  ``log.info("query_executed", advisor_id=42, duration_ms=18)`` instead of
  ``logger.info("query for advisor=%s took %sms", 42, 18)``. The fields stay
  as discrete keys in the output, so downstream tools (Datadog, CloudWatch,
  ``jq``) can filter and aggregate without regex-parsing message strings.

- **JSON output by default.** ``JSONRenderer`` emits one JSON object per line,
  which is what log aggregators expect. Stdlib ``logging`` formats to a single
  string and you have to bolt on a JSON formatter yourself.

- **Context propagation via contextvars.** ``merge_contextvars`` automatically
  injects anything bound with ``structlog.contextvars.bind_contextvars`` into
  every subsequent log call on the same async task. We use this in
  ``api/app.py`` to bind ``request_id`` once in middleware and have it appear
  on every log line for that request — including logs emitted from deeply
  nested code that has no idea a request is in flight. Stdlib ``logging`` has
  no native equivalent; you'd thread the id through manually or wire up
  ``logging.Filter`` + thread-locals (which break under asyncio).

- **No string interpolation cost when filtered.** The ``filtering_bound_logger``
  short-circuits before building the event dict if the level is below threshold.

structlog still routes through stdlib ``logging`` handlers when configured to,
so it composes with libraries that use the standard logger — it's a richer
front end, not a replacement for the whole ecosystem.
"""

import logging

import structlog

from financial_advisor_dashboard.config.settings import settings

_LEVEL_MAP = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def configure_logging() -> None:
    """Configure structlog. Call once at app startup.

    The ``wrapper_class`` argument sets the class that ``structlog.get_logger()``
    returns. ``make_filtering_bound_logger(min_level)`` builds a logger that
    short-circuits any call below ``min_level`` *before* running the processor
    chain — so ``log.debug(...)`` at INFO level is a true no-op (no dict
    allocation, no JSON rendering). The default ``BoundLogger`` has no such
    filter and runs every processor regardless of level.

    ``_LEVEL_MAP.get(settings.log_level.upper(), logging.INFO)`` translates the
    configured string (``"DEBUG"``, ``"INFO"``, ...) into the stdlib integer
    constant the filtering logger expects, falling back to ``INFO`` if the
    setting is unrecognized.
    """
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            _LEVEL_MAP.get(settings.log_level.upper(), logging.INFO)
        ),
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
