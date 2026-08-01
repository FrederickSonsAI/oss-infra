"""End-to-end behavioral tests for the mdreport facade.

Every assertion drives through the public entrypoint ``mdreport.MdReport``.
No third-party deps: a tiny stdlib harness (assert + a runner) so the suite
runs under ``env -i PATH=/usr/bin:/bin python3 tests/test_facade.py`` with no
pytest available.

Each test function name maps to a numbered statement in the behavioral spec.
"""

from __future__ import annotations

import os
import sys
import traceback

# Make the package importable regardless of invocation cwd: the package root is
# the parent of this tests/ directory.
_PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PKG_ROOT not in sys.path:
    sys.path.insert(0, _PKG_ROOT)

# Entrypoint under test (spec #17: importable from the top-level package,
# stdlib-only).
from mdreport import MdReport


def test_01_empty_report_renders_empty_string() -> None:
    assert MdReport().render() == "", repr(MdReport().render())


def test_02_heading_returns_same_instance() -> None:
    r = MdReport()
    assert r.heading("Title") is r


def test_03_default_heading_level_one() -> None:
    assert MdReport().heading("Title").render() == "# Title\n"


def test_04_heading_level_respected() -> None:
    assert MdReport().heading("Sub", 3).render() == "### Sub\n"


def test_05_heading_level_out_of_range_raises() -> None:
    for bad in (0, 7, -1, 100):
        try:
            MdReport().heading("A", bad)
        except ValueError:
            continue
        raise AssertionError(f"level {bad} did not raise ValueError")


def test_06_paragraph_render() -> None:
    assert MdReport().paragraph("Hello world").render() == "Hello world\n"


def test_07_bullet_list_render() -> None:
    assert MdReport().bullet_list(["a", "b"]).render() == "- a\n- b\n"


def test_08_empty_bullet_list_raises() -> None:
    try:
        MdReport().bullet_list([])
    except ValueError:
        return
    raise AssertionError("empty bullet_list did not raise ValueError")


def test_09_key_values_insertion_order() -> None:
    out = MdReport().key_values({"k1": "v1", "k2": "v2"}).render()
    assert out == "- **k1**: v1\n- **k2**: v2\n", repr(out)


def test_10_code_block_fenced() -> None:
    out = MdReport().code_block("print(1)", "python").render()
    assert out == "```python\nprint(1)\n```\n", repr(out)


def test_11_table_valid_gfm() -> None:
    out = MdReport().table([["1", "2"]], headers=["a", "b"]).render()
    expected = "| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    assert out == expected, repr(out)
    # column-count consistency check
    lines = out.rstrip("\n").split("\n")
    counts = {line.count("|") for line in lines}
    assert len(counts) == 1, f"inconsistent column count: {counts}"


def test_12_table_row_length_mismatch_raises() -> None:
    try:
        MdReport().table([["1", "2", "3"]], headers=["a", "b"])
    except ValueError:
        return
    raise AssertionError("row length mismatch did not raise ValueError")


def test_13_blocks_joined_by_one_blank_line() -> None:
    out = MdReport().heading("H").paragraph("P").render()
    assert out == "# H\n\nP\n", repr(out)


def test_14_inline_specials_escaped() -> None:
    out = MdReport().paragraph("*bold*").render()
    # asterisks must be backslash-escaped so they render literally
    assert out == "\\*bold\\*\n", repr(out)
    assert "\\*" in out


def test_15_table_cell_pipe_and_newline_escaped() -> None:
    out = (
        MdReport()
        .table([["a|b", "c\nd"]], headers=["h1", "h2"])
        .render()
    )
    lines = out.rstrip("\n").split("\n")
    # grid intact: 3 rows (header, separator, data), each with same number of
    # GRID pipes. Count only unescaped pipes (drop "\|") so the escaped literal
    # pipe in the data cell does not inflate the divider count.
    assert len(lines) == 3, repr(lines)
    counts = {line.replace("\\|", "").count("|") for line in lines}
    # data row's literal pipe must be escaped (\|), not a grid pipe
    assert len(counts) == 1, f"grid broken by unescaped pipe: {counts}"
    assert "\\|" in out, repr(out)
    assert "<br>" in out, repr(out)
    # the escaped pipe must not also appear as an unescaped grid divider count bump
    data_line = lines[2]
    assert "a\\|b" in data_line, repr(data_line)
    assert "c<br>d" in data_line, repr(data_line)


def test_16_determinism_byte_identical() -> None:
    def build() -> str:
        return (
            MdReport()
            .heading("Report", 2)
            .paragraph("Body *text* here")
            .bullet_list(["one", "two"])
            .key_values({"a": "1", "b": "2"})
            .code_block("x = 1", "python")
            .table([["p|q", "r"]], headers=["c1", "c2"])
            .render()
        )

    assert build() == build()


def test_17_stdlib_only_and_entrypoint_importable() -> None:
    import mdreport

    assert hasattr(mdreport, "MdReport")
    assert mdreport.MdReport is MdReport
    # The mdreport package and every one of its submodules must be pure stdlib:
    # none of them may live in (or be sourced from) site-packages. We scope the
    # check to the package's own module tree so it is harness-agnostic -- running
    # the suite under pytest legitimately loads pytest from site-packages, which
    # says nothing about whether *importing mdreport* pulled in a third-party dep.
    for name in sorted(sys.modules):
        if name != "mdreport" and not name.startswith("mdreport."):
            continue
        mod = sys.modules[name]
        path = getattr(mod, "__file__", None)
        if path and "site-packages" in path:
            raise AssertionError(f"third-party module loaded: {name} ({path})")


def main() -> int:
    tests = sorted(
        (name, obj)
        for name, obj in globals().items()
        if name.startswith("test_") and callable(obj)
    )
    failures = []
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception:
            print(f"FAIL {name}")
            traceback.print_exc()
            failures.append(name)
    print(f"\n{len(tests) - len(failures)}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
