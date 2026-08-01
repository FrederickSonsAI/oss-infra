"""mdreport: a small stdlib-only fluent Markdown report builder.

This package's public surface is the :class:`MdReport` facade, re-exported
here from :mod:`mdreport.report` so callers can simply write::

    from mdreport import MdReport
"""

from mdreport.report import MdReport

__all__ = ["MdReport"]
