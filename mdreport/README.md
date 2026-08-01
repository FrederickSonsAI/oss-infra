# fs-mdreport

A small stdlib-only fluent builder for Markdown reports: headings, bullet
lists, key/value pairs, fenced code blocks, and GitHub-Flavored Markdown
(GFM) tables — with correct escaping.

## Install

```
pip install fs-mdreport
```

The distribution is named `fs-mdreport`; it imports as `mdreport`:

```python
from mdreport import MdReport
```

## Usage

```python
from mdreport import MdReport

report = (
    MdReport()
    .heading("Deploy Report")
    .paragraph("Nightly build summary.")
    .bullet_list(["3 services restarted", "0 failures"])
    .table(
        headers=["Service", "Status"],
        rows=[["api", "ok"], ["worker", "ok"]],
    )
    .key_values({"Duration": "42s", "Environment": "staging"})
    .code_block("systemctl status api.service", language="bash")
)

print(report.render())
```

Output:

````
# Deploy Report

Nightly build summary.

- 3 services restarted
- 0 failures

| Service | Status |
| --- | --- |
| api | ok |
| worker | ok |

- **Duration**: 42s
- **Environment**: staging

```bash
systemctl status api.service
```
````

Every block method returns `self`, so calls chain; `render()` is the
terminal call and joins blocks with a single blank line.

## Why this over hand-rolled string building

Markdown-significant characters (backslash, asterisk, underscore, backtick,
square brackets, `#`, and `|`) are escaped in both plain text and table
cells before rendering — and the escaping order is correct: backslash is
escaped first, so the backslashes added for the other characters don't
themselves get re-escaped. That ordering bug is an easy one to introduce by
hand and easy to miss in review.

## Scope

This is a thin, single-purpose layer over string formatting, not a Markdown
parser or a general templating system. It covers the block types shown
above (headings, paragraphs, bullet lists, key/value lists, code blocks,
GFM tables) and nothing more — no nested lists, links, images, or other GFM
extensions.

## Requirements

Python 3.9+. Standard library only — no third-party dependencies.

## Tests

17 tests in `tests/test_facade.py`. No dependencies beyond the standard
library; runs standalone or under pytest:

```
python3 tests/test_facade.py
```

## License

MIT — see [LICENSE](LICENSE).
