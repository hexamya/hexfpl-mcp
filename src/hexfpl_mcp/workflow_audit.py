"""Opt-in metadata-only diagnostics; never log raw prompts, IDs or arguments."""
import logging
import os
import time
from contextlib import contextmanager

log = logging.getLogger("hexfpl.workflow")


@contextmanager
def audit(tool):
    enabled = os.getenv("HEXFPL_WORKFLOW_LOGGING") == "1"
    start = time.monotonic()
    state = {"status": "ok"}
    try:
        yield state
    except Exception:
        state["status"] = "error"
        raise
    finally:
        if enabled:
            # Status strings here are fixed by the workflow code, not user data.
            log.warning("hexfpl_workflow tool=%s status=%s duration_ms=%d",
                        tool, state["status"], round((time.monotonic()-start)*1000))
