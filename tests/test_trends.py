"""Google Trends downloads: parsing, direction, matching to niches, and where the result shows up."""

import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

os.environ.setdefault("NICHE_LAB_EXTRAS", "0")

from niche_lab import tasks, trends
from niche_lab.concepts import concepts
from tests.test_ideas import CID, HID, make_lab

END = date(2026, 12, 13)
DOWNLOADED = date(2026, 12, 22)


def weeks(n, value):
    """n weekly points ending at END; value(weeks before the end)."""
    return [(END - timedelta(weeks=n - 1 - i), value(n - 1 - i)) for i in range(n)]


def classic(columns, n=260, end=END):
    """The CSV as Trends writes it: category line, blank line, "term: (region)" headers."""
    head = "Category: All categories\n\nWeek," + ",".join(f"{t}: (Worldwide)" for t in columns) + "\n"
    return head + "".join(f"{end - timedelta(weeks=n - 1 - i)}," + ",".join(str(f(n - 1 - i)) for f in columns.values())
                          + "\n" for i in range(n))


def save(folder, name, text, day=DOWNLOADED):
    p = Path(folder, name)
    p.write_text(text, encoding="utf-8")
    stamp = datetime(day.year, day.month, day.day, 12).timestamp()
    os.utime(p, (stamp, stamp))
    return p


class ParseTests(unittest.TestCase):
    def test_classic_layout(self):
        cols = trends.parse(classic({"power grid": lambda w: 40, "linguistics": lambda w: "<1"}, 10))
        self.assertEqual([(c["term"], c["geo"], len(c["points"])) for c in cols],
                         [("power grid", "Worldwide", 10), ("linguistics", "Worldwide", 10)])
        self.assertEqual(cols[1]["points"][0][1], 0.5)

    def test_plain_header_months_and_partial_flag(self):
        cols = trends.parse('"Time","power grid","isPartial"\n"2026-01","10","False"\n"2026-02","20","True"\n')
        self.assertEqual([c["term"] for c in cols], ["power grid"])
        self.assertEqual(cols[0]["points"], [(date(2026, 1, 1), 10), (date(2026, 2, 1), 20)])

    def test_other_files_are_refused(self):
        for text in ("", "a,b\n1,2\n", "Region,power grid: (12/1/21 - 12/1/26)\nFrance,100\n", "2026-01-01,5\n"):
            with self.assertRaises(ValueError):
                trends.parse(text)


class DirectionTests(unittest.TestCase):
    def verdict(self, points, day=DOWNLOADED):
        return trends.direction(points, day)

    def test_rising_falling_flat_against_last_year(self):
        for recent, want in ((60, "rising"), (20, "falling"), (44, "flat")):
            d = self.verdict(weeks(260, lambda w: recent if w < 13 else 40))
            self.assertEqual((d["direction"], d["basis"]), (want, "same weeks a year earlier"))

    def test_a_yearly_season_is_not_a_rise(self):
        d = self.verdict(weeks(260, lambda w: 80 if w % 52 < 13 else 30))
        self.assertEqual((d["direction"], d["change"]), ("flat", 0.0))

    def test_unfinished_week_is_left_out(self):
        pts = weeks(260, lambda w: 40) + [(END + timedelta(weeks=1), 1)]
        self.assertEqual(self.verdict(pts)["recent"], 40)

    def test_short_or_tiny_series_give_no_verdict(self):
        self.assertEqual(self.verdict(weeks(6, lambda w: 50))["direction"], "too short")
        self.assertEqual(self.verdict(weeks(260, lambda w: 3 if w < 13 else 1))["direction"], "too little interest")
        self.assertIn("seasons not removed", self.verdict(weeks(40, lambda w: 50))["basis"])

    def test_rise_from_nothing_has_no_percentage(self):
        d = self.verdict(weeks(260, lambda w: 30 if w < 13 else 0))
        self.assertEqual((d["direction"], d["change"]), ("rising", None))


class LinkTests(unittest.TestCase):
    def test_every_curated_niche_has_its_own_term(self):
        with tempfile.TemporaryDirectory() as d:
            groups = trends.links(path=Path(d, "t.json"))
        self.assertEqual(sorted(i for g in groups for i in g["niches"]), sorted(c["id"] for c in concepts()))
        lookup = trends.niche_terms()
        for g in groups:
            self.assertNotIn("+", g["url"])  # Trends reads + as OR
            q = parse_qs(urlparse(g["url"]).query)
            self.assertEqual(q["gprop"], ["youtube"])
            self.assertEqual(q["q"][0].split(","), g["terms"])
            self.assertLessEqual(len(g["terms"]), 5)
            self.assertEqual([lookup[t] for t in g["terms"]], g["niches"])  # the download matches back
        with self.assertRaises(ValueError):
            trends.links(["nope"])


class ImportTests(unittest.TestCase):
    def test_import_matches_reports_and_never_goes_back_in_time(self):
        with tempfile.TemporaryDirectory() as d:
            store = Path(d, "state", "trends.json")
            new = save(d, "new.csv", classic({"Power Grid": lambda w: 60 if w < 13 else 40, "knitting": lambda w: 50}))
            old = save(d, "old.csv", classic({"power grid": lambda w: 10 if w < 13 else 40}), date(2026, 12, 20))
            bad = save(d, "bad.csv", "hello\n")
            r = trends.import_files([new, bad, Path(d, "gone.csv")], True, path=store)
            self.assertEqual([(s["concept"], s["direction"]) for s in r["stored"]], [("infrastructure-race", "rising")])
            self.assertEqual((r["unmatched"], len(r["errors"])), (["knitting"], 2))
            self.assertEqual(trends.import_files([old], True, path=store)["stored"], [])
            r = trends.import_files([new], True, {"Knitting": "food-lab"}, store)
            self.assertEqual({s["concept"] for s in r["stored"]}, {"infrastructure-race", "food-lab"})
            trends.import_files([new], False, path=store)  # web search is kept apart from YouTube
            rows = trends.for_concept(trends.load(store), "infrastructure-race")
            self.assertEqual([s["property"] for s in rows], ["youtube", "web"])
            self.assertIn("not YouTube", trends.sentence(rows[1]))
            left = [i for g in trends.links(path=store) for i in g["niches"]]
            self.assertNotIn("infrastructure-race", left)
            for wrong in (None, "yes"):
                with self.assertRaises(ValueError):
                    trends.import_files([new], wrong, path=store)
            with self.assertRaises(ValueError):
                trends.import_files([new], True, {"knitting": "nope"}, store)

    def test_only_recent_trends_files_are_picked_up(self):
        with tempfile.TemporaryDirectory() as d:
            save(d, "multiTimeline.csv", "x", date(2026, 12, 21))
            save(d, "multiTimeline (1).csv", "x", date(2026, 12, 22))
            save(d, "multiTimeline (2).csv", "x", date(2026, 11, 1))
            save(d, "bank.csv", "x", date(2026, 12, 22))
            found = trends.recent_downloads(d, now=datetime(2026, 12, 22, 20, tzinfo=timezone.utc))
        self.assertEqual([p.name for p in found], ["multiTimeline.csv", "multiTimeline (1).csv"])

    def test_dossier_and_review_show_the_trend(self):
        with tempfile.TemporaryDirectory() as d:
            lab = make_lab(d)
            f = save(d, "t.csv", classic({trends.TERMS[CID]: lambda w: 60 if w < 13 else 40}))
            trends.import_files([f], True, path=lab.trends)
            lab.rebuild()
            dossier = (lab.output / "ideas" / f"{CID}.md").read_text(encoding="utf-8")
            review = tasks.describe(lab, f"review:advocate:{HID}")[0]
            self.assertIn("**rising**, +50% against same weeks a year earlier", dossier)
            self.assertIn("search_interest_google_trends", review)
            self.assertIn("+50% against", review)


if __name__ == "__main__":
    unittest.main()
