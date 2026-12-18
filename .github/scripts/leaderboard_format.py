"""Flag newly introduced presentation problems without rewriting historical entries."""

import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path


def read_base(revision, path):
    return subprocess.check_output(
        ["git", "show", "--no-textconv", "--end-of-options", f"{revision}:{path}"],
        encoding="utf-8",
    )


def declarations(style):
    return sorted(filter(None, re.sub(r"\s+", "", style or "").lower().split(";")))


SC_STYLE = declarations("font-size: 0.95em; font-style: italic;")
DATE_CLASSES = {"badge", "badge-secondary"}


def standard_date(text):
    try:
        return datetime.strptime(text, "%b %d, %Y").strftime("%b %d, %Y") == text
    except ValueError:
        return False


def inspect_tags(tags, *, date_tag=None, dev=None, sc=False):
    for line, tag, attrs in tags:
        classes = set((attrs.get("class") or "").split())
        style = declarations(attrs.get("style"))
        hidden = dev == "hidden" and classes == {"new-dev-badge"}
        if style and not (
            (sc and tag == "td" and style == SC_STYLE)
            or (hidden and style == ["visibility:hidden"])
        ):
            yield (
                line,
                "Remove the custom inline style and use the site's existing formatting.",
                tuple(style),
            )
        if tag in {"font", "big", "i", "em", "style", "h1", "h2", "h3", "h4", "h5", "h6"} or any(
            c.startswith(("font-", "fs-", "fw-"))
            or c in {"small", "text-monospace", "lead"}
            or re.fullmatch(r"h[1-6]", c)
            for c in classes
        ):
            yield line, "Use the original leaderboard typeface and font size.", tag
        if "new-sub-badge" in classes:
            yield (
                line,
                "Remove the manual New Sub badge. The site generates it from the date.",
                None,
            )
            continue
        if "new-dev-badge" in classes:
            if (
                tag != "span"
                or classes != {"new-dev-badge"}
                or dev is None
                or (dev == "hidden" and style != ["visibility:hidden"])
                or (dev == "visible" and not attrs.get("data-tooltip"))
            ):
                yield (
                    line,
                    "Use the standard New Dev badge in Dev and its hidden placeholder in Test.",
                    None,
                )
        elif any("badge" in c for c in classes) and (tag != date_tag or classes != DATE_CLASSES):
            yield line, "Keep the original badge badge-secondary date label.", None


def findings(tables, boards):
    for table in tables:
        if not table.children:
            continue
        header, *rows = table.children
        headings = tuple(c.text for c in header.children)
        if headings not in boards:
            continue
        name, _ = boards[headings]
        for line, message, detail in inspect_tags(table.tags):
            yield (name, "", message, detail), line
        for row in [header, *rows]:
            cells = row.children
            if len(cells) != len(headings):
                continue  # The structural checker reports this.
            model = cells[1].text
            entry = row is not header and "table-success" not in row.classes
            mini = name == "Mini-Dev"
            dev_board = name in ("Overall EX", "Single-Model")
            for line, message, detail in inspect_tags(row.tags):
                yield (name, model, message, detail), line
            for i, cell in enumerate(cells):
                sc = entry and name == "Single-Model" and i == 4
                dev = (
                    {-2: "visible", -1: "hidden"}.get(i - len(cells))
                    if entry and dev_board
                    else None
                )
                date_tag = ("time" if mini else "span") if entry and i == 0 else None
                for line, message, detail in inspect_tags(
                    cell.tags, date_tag=date_tag, dev=dev, sc=sc
                ):
                    yield (name, model, message, (i, detail)), line
                if date_tag and not standard_date(cell.date):
                    yield (
                        (name, model, "Use a valid date formatted like Dec 08, 2026.", cell.date),
                        cell.line,
                    )
                if sc and cell.text and declarations(cell.attrs.get("style")) != SC_STYLE:
                    yield (
                        (
                            name,
                            model,
                            "Use font-size: 0.95em; font-style: italic; for Self Consistency.",
                            cell.text,
                        ),
                        cell.line,
                    )
            if entry and dev_board:
                labels = [c.dev_label.strip() for c in cells[-2:]]
                has_badge = any(
                    "new-dev-badge" in (a.get("class") or "").split()
                    for c in cells[-2:]
                    for _, _, a in c.tags
                )
                if has_badge and labels != ["New Dev", "New Dev"]:
                    yield (
                        (
                            name,
                            model,
                            "Keep the New Dev label and its hidden Test placeholder paired.",
                            tuple(labels),
                        ),
                        cells[-2].line,
                    )


def check_format(tables, base_tables, boards):
    # A model can occur more than once. Consume each existing exception at most once.
    known = Counter(key for key, _ in findings(base_tables, boards))
    errors = []
    for key, line in findings(tables, boards):
        if known[key]:
            known[key] -= 1
        else:
            errors.append((line, f"{key[0]}: {key[2]}"))
    return errors


PROTECTED_SELECTOR = re.compile(
    r"badge|counter-cell|leaderboard|mini-dev|affiliation|paperlink|(?:ex|ves)-table|"
    r"\.table\b|(?:^|[\s,>])(?:body|html|#main|td|th)(?=$|[\s,.:>#])",
    re.I,
)


def protected_css(css):
    """Ignore unrelated CSS rules, e.g. changes to news cards."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [
        (selector.strip(), body.strip())
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if PROTECTED_SELECTOR.search(selector)
    ]


def badge_script(text):
    return [
        s
        for s in re.findall(r"<script\b[^>]*>.*?</script>", text, re.S | re.I)
        if "new-sub-badge" in s
    ]


def inline_css(text):
    return protected_css("\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", text, re.S | re.I)))


def check_assets(base, original, html):
    errors = []
    for path in ("style/bird.css", "style/minidev-leaderboard.css"):
        before = read_base(base, path)
        after = Path(path).read_text(encoding="utf-8") if Path(path).is_file() else ""
        if path not in html or protected_css(before) != protected_css(after):
            line = html[: max(html.find(path), 0)].count("\n") + 1
            errors.append(
                (line, f"Keep leaderboard typography, badges and trophies unchanged in {path}.")
            )
    if inline_css(original) != inline_css(html):
        errors.append((1, "Keep leaderboard styles out of new inline stylesheets."))
    if badge_script(original) != badge_script(html):
        line = html[: max(html.rfind("<script"), 0)].count("\n") + 1
        errors.append((line, "Keep the automatic New Sub badge script unchanged."))
    return errors
