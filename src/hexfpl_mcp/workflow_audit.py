"""Opt-in metadata-only diagnostics; never log raw prompts, IDs or arguments."""
import logging
import os
import time
from .request_budget import begin, finish, stats
from contextlib import contextmanager

log = logging.getLogger("hexfpl.workflow")


@contextmanager
def audit(tool):
    enabled = os.getenv("HEXFPL_WORKFLOW_LOGGING") == "1"
    start = time.monotonic()
    state = {"status": "ok"}
    token = begin()
    try:
        yield state
    except Exception:
        state["status"] = "error"
        raise
    finally:
        try:
            if enabled:
                metrics = stats()
                log.warning("hexfpl_workflow tool=%s status=%s duration_ms=%d upstream=%d cache_hits=%d upstream_errors=%d",
                            tool, state["status"], round((time.monotonic()-start)*1000),
                            metrics["upstream"], metrics["cache_hits"], metrics["upstream_errors"])
        finally:
            finish(token)
