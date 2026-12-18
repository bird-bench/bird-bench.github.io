"""Small markup fixtures independent of the current entrants and their scores."""

import unittest

from check_leaderboard import BOARDS, Tables, check, check_table


def row(*cells, reference=False):
    tag = '<tr class="table-success">' if reference else "<tr>"
    return tag + "".join(f"<td>{text}</td>" for text in cells) + "</tr>"


def entry(name, score, *, size="4B", sc="", dev=""):
    date = '<span class="badge badge-secondary">Dec 8, 2026</span>'
    return row(date, name, "", size, sc, dev, score).replace("<td>", '<td class="counter-cell">', 1)


def mini(rank, a, b, c, overall):
    date = '<time class="badge badge-secondary" datetime="2026-12-08">Dec 8, 2026</time>'
    return row(rank + date, "Model", a, b, c, overall).replace(
        "<td>", '<td class="mini-dev-rank">', 1
    )


def issues(name, body):
    headings = next(h for h, board in BOARDS.items() if board[0] == name)
    parser = Tables()
    parser.feed("<table><tbody>" + body + "</tbody></table>")
    parser.close()
    errors = []
    check_table(name, headings, parser.tables[0].children, errors)
    return "\n".join(f"{line} {message}" for line, message in errors)


HUMAN = row("", "Human Performance", "", "", "", "", "<b>92.96</b>", reference=True)
UPPER = row("", "Empirical Upper Bound", "99.60", "93.80", "97.00", "96.80", reference=True)
WINNER = entry("Winner", "<b>82.20</b>")
MINI_FIRST = mini(
    '<span aria-hidden="true">🏆</span>1', "94.20", "90.00", "93.60", "<strong>92.60</strong>"
)


class LeaderboardTests(unittest.TestCase):
    def test_reference_ties_dev_badges_and_notes(self):
        badge = '<span class="new-dev-badge">New Dev</span><br>'
        note = "68.58<br><small>Dev24, not held out</small>"
        body = HUMAN + WINNER + entry("Tie", badge + "82.20", dev=badge + "70.00")
        body += entry("Next", "69.98", dev=note)
        self.assertEqual(issues("Overall EX", body), "")

    def test_wrong_bold_including_inline_style(self):
        for markup in (
            "<b>69.98</b>",
            "<strong>69.98</strong>",
            '<span style="font-weight: 700">69.98</span>',
        ):
            with self.subTest(markup=markup):
                result = issues("Overall EX", HUMAN + WINNER + "\n" + entry("Other", markup))
                self.assertIn("2 Overall EX: Remove bold", result)
        self.assertIn("Bold the first", issues("Overall EX", HUMAN + entry("Winner", "82.20")))

    def test_inversion_after_new_entry(self):
        def ves(name, score):
            date = '<span class="badge badge-secondary">Dec 8, 2026</span>'
            return row(date, name, "", "4B", "", score).replace(
                "<td>", '<td class="counter-cell">', 1
            )

        body = row("", "Human Performance", "", "", "", "83.26", reference=True)
        body += ves("Winner", "<b>84.10</b>") + ves("Earlier", "74.20") + ves("Later", "74.68")
        self.assertIn("74.68 must come before 74.20", issues("R-VES", body))

    def test_single_model_fields(self):
        bad = entry("Other", "69.98", dev="55.8", size="14 B", sc="✔️")
        report = issues("Single-Model", HUMAN + WINNER + bad)
        for text in ("two decimal", "14B", "Self Consistency"):
            self.assertIn(text, report)

    def test_date_counter_and_shape(self):
        for fragment, reason in (
            (WINNER.replace("Dec 8", "Jun 31"), "date badge"),
            (WINNER.replace("counter-cell", ""), "counter-cell"),
            (WINNER.replace("<td>4B</td>", ""), "Expected 7 cells"),
            (WINNER.replace("82.20", "101.00"), "Check Test"),
        ):
            self.assertIn(reason, issues("Overall EX", HUMAN + fragment))

    def test_mini_rank_overall_and_incomplete_results(self):
        partial = mini("—", "90.60", "—", "—", "—")
        second = mini("🥈2", "93.80", "89.00", "92.00", "91.60")
        start = UPPER + MINI_FIRST
        self.assertEqual(issues("Mini-Dev", start + second + partial), "")
        self.assertIn("before incomplete", issues("Mini-Dev", start + partial + second))
        self.assertIn("🥈2", issues("Mini-Dev", start + second.replace("🥈2", "3")))
        self.assertIn("mean", issues("Mini-Dev", start + second.replace("91.60", "91.50")))
        self.assertIn(
            "all three",
            issues("Mini-Dev", start + partial.replace("—</td></tr>", "62.00</td></tr>")),
        )

    def test_missing_boards_cannot_pass(self):
        self.assertEqual(len(check("<html></html>")[1]), 5)


if __name__ == "__main__":
    unittest.main()
