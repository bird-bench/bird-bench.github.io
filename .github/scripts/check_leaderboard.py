"""Check the published leaderboard markup without executing or modifying the site."""

import argparse
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from leaderboard_format import check_assets, check_format, read_base

# Three different tables share id="ex-table". Use column headings to distinguish them.
EX = ("", "Model", "Code", "Size", "Oracle Knowledge")
BOARDS = {
    EX + ("Dev (%)", "Test (%)"): ("Overall EX", "ex-table"),
    EX + ("Test",): ("R-VES", "ves-table"),
    EX[:-1] + ("Self Consistency", "Dev (%)", "Test (%)"): ("Single-Model", "ex-table"),
    ("Rank", "Model", "SQLite", "MySQL", "PostgreSQL", "Overall"): (
        "Mini-Dev",
        "mini-dev-current-table",
    ),
    EX + ("SQLite", "MySQL", "PostgreSQL"): ("Legacy Mini-Dev", "ex-table"),
}
MEDALS = ("🏆", "🥈", "🥉")
MISSING = {"", "-", "--", "—"}


@dataclass
class Element:
    line: int
    attrs: dict
    children: list = field(default_factory=list)
    bold: bool = False
    date: str = ""
    iso: str = ""
    tags: list = field(default_factory=list)
    dev_label: str = ""

    @property
    def classes(self):
        return (self.attrs.get("class") or "").split()

    @property
    def text(self):
        return " ".join("".join(self.children).split())


def emphasized(attrs):
    return "font-weight-bold" in (attrs.get("class") or "").split() or bool(
        re.search(r"font-weight\s*:\s*(?:bold|[6-9]00)", attrs.get("style") or "", re.I)
    )


class Tables(HTMLParser):
    """Read only table rows and cells, retaining their source lines for PR annotations."""

    def __init__(self):
        super().__init__()
        self.tables = []
        self.table = self.row = self.cell = self.skip = None
        self.reading_date = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        line = self.getpos()[0]
        if tag == "table":
            self.table = Element(line, attrs)
            self.tables.append(self.table)
            self.row = self.cell = self.skip = None
        if self.table is None:
            return
        # The page includes implied <tr> starts and optional closing tags.
        if tag == "tr" or (tag in ("td", "th") and self.row is None):
            self.row = Element(line, attrs if tag == "tr" else {})
            self.table.children.append(self.row)
            self.cell = self.skip = None
        if tag == "tr":
            self.row.bold = emphasized(attrs)
        if tag in ("td", "th"):
            self.cell = Element(line, attrs)
            self.row.children.append(self.cell)
            self.skip = None
        cell = self.cell
        # Capture nested styling before skipping date and Dev badge text.
        owner = self.table if self.row is None else self.row if cell is None else cell
        owner.tags.append((line, tag, attrs))
        if cell is None or self.skip:
            return
        classes = (attrs.get("class") or "").split()
        if "badge" in classes and "badge-secondary" in classes:
            self.skip = tag
            self.reading_date = True
            cell.iso = attrs.get("datetime") or ""
        elif tag == "small" or "new-dev-badge" in classes:
            self.skip = tag
            self.reading_date = False
        elif tag in ("b", "strong") or emphasized(attrs):
            cell.bold = True

    def handle_data(self, data):
        if self.cell is not None:
            if not self.skip:
                self.cell.children.append(data)
            elif self.reading_date:
                self.cell.date += data
            elif self.skip == "span":
                self.cell.dev_label += data

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        if tag in ("td", "th", "tr", "table"):
            self.cell = self.skip = None
        if tag in ("tr", "table"):
            self.row = None
        if tag == "table":
            self.table = None


def valid_date(cell):
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            date = datetime.strptime(cell.date.strip(), fmt).date()
        except ValueError:
            continue
        return not cell.iso or cell.iso == date.isoformat()
    return False


def check_table(name, headings, rows, errors):
    def report(node, message):
        errors.append((node.line, f"{name}: {message}"))

    mini = name == "Mini-Dev"
    legacy = name == "Legacy Mini-Dev"
    previous = None
    partial = False
    rank = 0
    for position, row in enumerate(rows):
        cells = row.children
        if not cells:  # Historical empty rows, including the spacer in the archive.
            if not legacy and position < 4:
                report(row, "An empty row here shifts the trophy icons.")
            continue
        if len(cells) != len(headings):
            report(row, f"Expected {len(headings)} cells, found {len(cells)}.")
            continue
        # This archive has no Overall metric and follows its original publication order.
        if legacy:
            continue
        first, model = cells[:2]
        reference = position == 0
        if reference != ("table-success" in row.classes):
            report(row, "Only the first row should be the unranked reference row.")
        if reference:
            expected = "Empirical Upper Bound" if mini else "Human Performance"
            if not model.text.startswith(expected) or "counter-cell" in first.classes:
                report(row, f"Keep {expected} first and outside the rank counter.")
        else:
            if row.bold:
                report(row, "Remove bold formatting from the entire entry.")
            if not model.text:
                report(model, "Missing model name.")
            if not valid_date(first) or (mini and not first.iso):
                report(first, "Check the submission date badge and its datetime value.")
            if not mini and ("counter-cell" not in first.classes or first.text):
                report(first, "Use counter-cell and a date badge, without a manual rank or medal.")
            if not mini and re.search(r"\d\s+[BM]\b", cells[3].text):
                report(cells[3], "Remove spaces before size units, e.g. 14B.")
            if name == "Single-Model" and cells[4].text not in {"", "Few", "Many", "Scale"}:
                report(cells[4], "Self Consistency must be empty, Few, Many or Scale.")

        scores = cells[2 if mini else 5 :]
        values = []
        for column, cell in zip(headings[-len(scores) :], scores):
            if cell.text in MISSING:
                values.append(None)
            elif not re.fullmatch(r"[0-9]{1,3}\.[0-9]{2}", cell.text) or (
                name != "R-VES" and Decimal(cell.text) > 100
            ):
                report(cell, f"Check {column}. Use two decimal places, e.g. 75.00.")
                values.append(None)
            else:
                values.append(Decimal(cell.text))
        if reference:
            continue
        value = values[-1]
        if mini:
            complete = None not in values[:3]
            if all(v is None for v in values[:3]):
                report(row, "Supply at least one Mini-Dev dialect score.")
            if complete != (value is not None):
                report(
                    scores[-1], "Supply Overall exactly when all three database scores are present."
                )
            if complete and value is not None and value != round(sum(values[:3]) / 3, 2):
                report(scores[-1], "Overall must equal the mean of SQLite, MySQL and PostgreSQL.")
            if value is None:
                partial = True
            elif partial:
                report(row, "Place ranked rows before incomplete results.")
            medal = MEDALS[rank] if rank < 3 else ""
            expected = medal + str(rank + 1) if value is not None else "—"
            if "mini-dev-rank" not in first.classes or first.text.replace(" ", "") != expected:
                report(first, f"Expected mini-dev-rank with {expected}.")
        elif value is None and scores[-1].text in MISSING:
            report(scores[-1], "Missing Test score.")

        if value is not None:
            rank += 1
            if previous and value > previous[0]:
                report(scores[-1], f"{value} must come before {previous[0]} on line {previous[1]}.")
            previous = value, scores[-1].line
        for cell in cells:
            winner = value is not None and rank == 1 and cell is scores[-1]
            if winner and not cell.bold:
                report(cell, "Bold the first ranked entry's primary score.")
            elif not winner and cell.bold:
                report(
                    cell,
                    "Remove bold here. Only the first ranked entry's primary score should be bold.",
                )
    return rank


def parse(html):
    parser = Tables()
    parser.feed(html)
    parser.close()
    return parser.tables


def check(html, base_html=""):
    tables = parse(html)
    errors = check_format(tables, parse(base_html), BOARDS)
    counts = {}
    for table in tables:
        if not table.children:
            continue
        header, *rows = table.children
        headings = tuple(c.text for c in header.children)
        if headings not in BOARDS:
            continue
        name, expected_id = BOARDS[headings]
        if name in counts:
            errors.append((table.line, f"Duplicate {name} leaderboard."))
        if table.attrs.get("id") != expected_id:
            errors.append((table.line, f"{name}: expected id={expected_id} for the site styles."))
        counts[name] = check_table(name, headings, rows, errors)
        if not any(row.children for row in rows) or (
            not counts[name] and name != "Legacy Mini-Dev"
        ):
            errors.append((table.line, f"{name}: no ranked entries found."))
    for name, _ in BOARDS.values():
        if name not in counts:
            errors.append((1, f"Missing {name} table. Check the column headings."))
    return counts, errors


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base", default="HEAD", help="Git revision to compare formatting against")
    base = cli.parse_args().base
    html = Path("index.html").read_text(encoding="utf-8")
    original = read_base(base, "index.html")
    counts, errors = check(html, original)
    errors.extend(check_assets(base, original, html))
    for line, message in errors:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error file=index.html,line={line}::{message}")
        else:
            print(f"index.html:{line}: {message}")
    print(
        f"Checked {len(counts)} boards, {sum(counts.values())} ranked entries, {len(errors)} errors."
    )
    raise SystemExit(bool(errors))
