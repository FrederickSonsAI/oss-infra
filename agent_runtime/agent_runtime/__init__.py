"""agent_runtime — a composite mini agent-runtime built on five sibling packages.

This package does not reimplement its dependencies; it imports and uses the
independently published ``amem``, ``costledger``, ``promptcache``, ``retrykit``
and ``jsonlstore`` packages, installed as ordinary pip dependencies (see
``pyproject.toml``).

Public surface::

    from agent_runtime import Runtime, RuntimeConfig, TurnResult
    from agent_runtime import Rate, CapExceeded, RetryError
"""

from __future__ import annotations

from costledger import Rate  # re-exported for convenient rate-table building

from agent_runtime.runtime import (
    CapExceeded,
    RetryError,
    Runtime,
    RuntimeConfig,
    TurnResult,
)

__all__ = [
    "Runtime",
    "RuntimeConfig",
    "TurnResult",
    "Rate",
    "CapExceeded",
    "RetryError",
]
