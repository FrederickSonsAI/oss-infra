"""rwa_cap_table - stdlib-only RWA tokenized cap-table toolkit.

Decision-support only. See :data:`DISCLAIMER` below.

This package re-exports its public surface so the documented import works::

    from rwa_cap_table import CapTable

Scope / non-advice note (read before relying on any output)
-----------------------------------------------------------
This toolkit is an informational, estimate-only modelling aid. It is **not**
legal, tax, accounting, securities, lending, or investment advice, and it does
**not** validate securities-law compliance. It models a flat, single-period
token balance table only: it does NOT account for option pools, warrants,
convertible notes / SAFEs, vesting schedules, par value, or true
fully-diluted share counts. Its ``fully_diluted_pct`` means strictly
*issued tokens / authorized supply* - NOT the customary fully-diluted-equity
denominator. HHI is reported on a (0, 1] fractional scale, not the antitrust
0-10000 scale. Consult a qualified securities attorney, CPA, and/or financial
professional before making any real-money or compliance decision.
"""

from .captable import DISCLAIMER, CapTable
from .models import (
    CapTableReport,
    ClassBreakdown,
    Holder,
    OwnershipRow,
)

__all__ = [
    "CapTable",
    "Holder",
    "OwnershipRow",
    "ClassBreakdown",
    "CapTableReport",
    "DISCLAIMER",
]
