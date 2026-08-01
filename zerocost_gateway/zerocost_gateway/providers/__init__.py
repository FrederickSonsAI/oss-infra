"""Provider registry for zerocost-gateway.

Defines the name->class PROVIDER_REGISTRY that the server uses to instantiate
providers, and re-exports the base types (ChatResult, ProviderError, Provider)
so server.py can import them from `zerocost_gateway.providers` as documented.
"""

from __future__ import annotations

from zerocost_gateway.base import ChatResult, Provider, ProviderError
from zerocost_gateway.providers.nous import NousProvider

# name -> Provider class. Keyed by the provider's `name` attribute.
PROVIDER_REGISTRY: dict[str, type] = {
    NousProvider.name: NousProvider,
}

__all__ = [
    "PROVIDER_REGISTRY",
    "ChatResult",
    "Provider",
    "ProviderError",
    "NousProvider",
]
