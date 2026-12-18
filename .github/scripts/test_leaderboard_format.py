"""Check regressions against a small, independent PR base."""

import unittest

from check_leaderboard import BOARDS, parse
from leaderboard_format import badge_script, check_format, inline_css, protected_css
from test_leaderboard import HUMAN, entry


def board(rows, name="Overall EX"):
    headings = next(h for h, board in BOARDS.items() if board[0] == name)
    head = "".join(f"<th>{col}</th>" for col in headings)
    return parse(f"<table><tr>{head}</tr>{HUMAN}{rows}</table>")


BASE = entry("Existing", "78.00").replace("Dec 8,", "Dec 08,")


class FormattingTests(unittest.TestCase):
    def problems(self, html, base=BASE, name="Overall EX"):
        return [
            message for _, message in check_format(board(html, name), board(base, name), BOARDS)
        ]

    def test_model_and_badge_overrides(self):
        for candidate in (
            BASE.replace(">Existing", ' style="font-family: Courier">Existing'),
            BASE.replace('badge-secondary"', 'badge-secondary" style="font-size:32px"'),
            BASE.replace('badge-secondary"', 'badge-secondary badge-danger"'),
            BASE.replace("Existing", '<span class="font-italic">Existing</span>'),
            BASE.replace("Existing", '<span class="new-sub-badge">New Sub</span>Existing'),
        ):
            with self.subTest(candidate=candidate):
                self.assertTrue(self.problems(candidate))

    def test_visible_and_hidden_dev_labels(self):
        dev = '<span class="new-dev-badge" data-tooltip="Dev split">New Dev</span><br>'
        hidden = '<span class="new-dev-badge" style="visibility:hidden">New Dev</span><br>'
        valid = entry("New", hidden + "75.00", dev=dev + "71.00").replace("Dec 8,", "Dec 08,")
        self.assertFalse(self.problems(valid))
        for bad in (
            valid.replace(hidden, ""),
            valid.replace("hidden", "visible"),
            valid.replace("data-tooltip", 'style="color:red" data-tooltip'),
        ):
            self.assertTrue(self.problems(bad))

    def test_date_exceptions_are_not_transferable(self):
        old = entry("Old", "77.00")
        self.assertFalse(self.problems(BASE + old, old))
        self.assertTrue(self.problems(old + old, old))
        self.assertTrue(self.problems(old.replace("Old", "New"), old))
        self.assertTrue(self.problems(old.replace("Dec 8", "December 08"), old))
        self.assertFalse(self.problems(old.replace("Dec 8", "Dec 08"), old))
        bad = BASE.replace("Dec 08", "Jun 31").replace("</tr>", "<td>-</td></tr>")
        self.assertTrue(self.problems(bad, name="Legacy Mini-Dev"))

    def test_single_model_label_style(self):
        plain = BASE.replace("<td></td><td></td>", "<td>Many</td><td></td>")
        good = plain.replace("<td>Many", '<td style="font-size: 0.95em; font-style: italic;">Many')
        self.assertFalse(self.problems(good, name="Single-Model"))
        self.assertTrue(self.problems(plain, name="Single-Model"))
        self.assertFalse(self.problems(plain, plain, "Single-Model"))

    def test_shared_rules_and_generated_badge(self):
        css = ".new-sub-badge { font-size: 7px; }"
        self.assertNotEqual(protected_css(css), protected_css(css.replace("7px", "12px")))
        self.assertEqual(protected_css(css), protected_css(css + ".news { color:red; }"))
        self.assertTrue(inline_css("<style>#ex-table td { font: 20px Arial }</style>"))
        self.assertTrue(badge_script("<script>badge.className = 'new-sub-badge'</script>"))
        self.assertFalse(badge_script("<script>unrelated()</script>"))
