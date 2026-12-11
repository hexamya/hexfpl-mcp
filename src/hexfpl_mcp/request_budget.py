"""Cooperative upstream budget and aggregate, payload-free diagnostics."""
from contextvars import ContextVar
from time import monotonic

_state = ContextVar("hexfpl_request_budget", default=None)


def begin(seconds=35):
    return _state.set({"deadline": monotonic()+seconds, "upstream": 0,
                       "cache_hits": 0, "upstream_errors": 0})


def finish(token):
    _state.reset(token)


def stats():
    state = _state.get()
    return {k: state[k] if state is not None else 0
            for k in ("upstream", "cache_hits", "upstream_errors")}


def count(key):
    state = _state.get()
    if state is not None:
        state[key] += 1


def remaining(cap):
    state = _state.get()
    value = min(cap, state["deadline"]-monotonic()) if state is not None else cap
    if value <= 0:
        raise RuntimeError("Upstream request budget exhausted; evidence may be incomplete.")
    return value
