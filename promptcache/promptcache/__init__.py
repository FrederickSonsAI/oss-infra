"""promptcache — content-addressed prompt/response cache.

Re-exports the public facade and types so application code can simply do:

    from promptcache import PromptCache, Record, CacheStats, make_key
"""

from .api import PromptCache
from .keys import make_key
from .models import CacheStats, Record

__all__ = ["PromptCache", "Record", "CacheStats", "make_key"]
