"""Compatibility shim.

The canonical base types live in `zerocost_gateway.base`. Tests (and the
README's "Adding a Provider" example) import them from
`zerocost_gateway.providers.base`, so this module re-exports them to honor
that contract.
"""

from __future__ import annotations

from zerocost_gateway.base import ChatResult, Provider, ProviderError, messages_hash

__all__ = ["ChatResult", "Provider", "ProviderError", "messages_hash"]
