"""Evidence over weeks, discovery, sceptic reviews, discovered concepts, and the three gates."""

import csv
import gzip
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("NICHE_LAB_EXTRAS", "0")

from niche_lab import chat_review, concepts as concepts_mod, discovery, gates, snapshots  # noqa: E402
from niche_lab.rank import FIELDS  # noqa: E402

NOW = datetime.now(timezone.utc)
CID = concepts_mod.concepts()[0]["id"]


def iso(days_ago):
    return (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def video(vid, channel, views, published_days_ago):
    return {"id": vid, "snippet": {"title": f"t {vid}", "channelId": channel, "channelTitle": channel,
                                   "publishedAt": iso(published_days_ago)}, "statistics": {"viewCount": str(views)}}


def scout_report(as_of_days_ago, views_scale=1.0):
    channels = {
        "UCyoung": {"snippet": {"publishedAt": iso(200)}, "statistics": {"subscriberCount": "50000"}},
        "UCsmall": {"snippet": {"publishedAt": iso(3000)}, "statistics": {"subscriberCount": "4000"}},
        "UCbig": {"snippet": {"publishedAt": iso(3000)}, "statistics": {"subscriberCount": "900000"}},
        "UCtiny": {"snippet": {"publishedAt": iso(3000)}, "statistics": {"subscriberCount": "300"}},
    }
    vids = [video("aaaaaaaaaaa", "UCyoung", int(30000 * views_scale), 20),
            video("bbbbbbbbbbb", "UCsmall", int(25000 * views_scale), 40),
            video("ccccccccccc", "UCbig", 500000, 10),
            video("ddddddddddd", "UCtiny", 900, 5),
            video("eeeeeeeeeee", "UCsmall", 99000, 200)]  # too old for the 90-day window
    return {"as_of": iso(as_of_days_ago), "concepts": [{"concept": {"id": CID}, "youtube": [
        {"status": "ok", "as_of": iso(as_of_days_ago), "videos": vids, "channels": channels}]}]}


def write_snapshots(ephemeral, ages=(9, 5, 1)):
    for i, age in enumerate(ages):
        folder = Path(ephemeral, "snapshots", (NOW - timedelta(days=age)).strftime("%Y-%m-%dT%H%M%S"))
        folder.mkdir(parents=True)
        (folder / "scout.json").write_text(json.dumps(scout_report(age, 1 + i * 0.5)), encoding="utf-8")


class SnapshotTests(unittest.TestCase):
    def test_observations_accumulate_and_breakouts_need_newcomer_and_views(self):
        with tempfile.TemporaryDirectory() as d:
            write_snapshots(d)
            seen = snapshots.observations(d)
            cov = snapshots.coverage(d)
        a = seen["aaaaaaaaaaa"]
        self.assertEqual(len(a["views_over_time"]), 3)
        self.assertEqual(a["views"], 60000)
        self.assertEqual(a["views_gained"]["views"], 30000)
        hits = snapshots.newcomer_breakouts(seen, CID)
        self.assertEqual({h["video"] for h in hits}, {"aaaaaaaaaaa", "bbbbbbbbbbb"})
        self.assertIn("young channel", next(h for h in hits if h["video"] == "aaaaaaaaaaa")["why"])
        self.assertEqual(cov["snapshots"], 3)
        self.assertEqual(cov["channels_seen"], 4)

    def test_prune_removes_old_api_data_and_scrubs_old_analyses(self):
        with tempfile.TemporaryDirectory() as d:
            write_snapshots(d, ages=(45, 2))
            (Path(d) / "analysis").mkdir()
            old = {"video": "aaaaaaaaaaa", "analyzed_at": (NOW - timedelta(days=40)).isoformat(),
                   "context": {"concept_id": CID, "title": "x", "views": 5, "small_channel": True},
                   "measurements": {"scene_cuts": 3}, "transcript": {"route": "captions: x", "opening": "words"}}
            (Path(d) / "analysis" / "aaaaaaaaaaa.json").write_text(json.dumps(old), encoding="utf-8")
            r = snapshots.prune(d)
            kept = json.loads((Path(d) / "analysis" / "aaaaaaaaaaa.json").read_text(encoding="utf-8"))
            left = sorted(p.name for p in (Path(d) / "snapshots").iterdir())
        self.assertEqual(len(r["removed"]), 1)
        self.assertEqual(len(left), 1)
        self.assertEqual(kept["context"], {"concept_id": CID, "small_channel": True})
        self.assertEqual(kept["measurements"], {"scene_cuts": 3})
        self.assertNotIn("opening", kept["transcript"])


class DiscoveryTests(unittest.TestCase):
    def test_comment_requests_clickstream_and_probe(self):
        with tempfile.TemporaryDirectory() as d:
            write_snapshots(d)
            Path(d, "comments-aaaaaaaaaaa.json").write_text(json.dumps({"video": "aaaaaaaaaaa", "comments": [
                {"textOriginal": "Can you make a video about traffic waves next?", "likeCount": 40},
                {"textOriginal": "great video", "likeCount": 900}]}), encoding="utf-8")
            reqs = discovery.comment_requests(d)
            self.assertEqual(len(reqs), 1)
            self.assertEqual(reqs[0]["concepts"], [CID])

            tsv = "Game_theory\tNash_equilibrium\tlink\t900\nGame_theory\tMain_Page\tlink\t50\nOther\tX\tlink\t5\n" \
                  "Game_theory\tPrisoner's_dilemma\tlink\t700\nGame_theory\tY\texternal\t999\n"
            blob = gzip.compress(tsv.encode())

            class Resp(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

            got = discovery.clickstream(["Game_theory"], "2026-11", opener=lambda req, timeout=0: Resp(blob))
            self.assertEqual(got["Game_theory"], [("Nash_equilibrium", 900), ("Prisoner's_dilemma", 700)])

            class Client:
                def search(self, q, days, pages, order):
                    return {"as_of": iso(0), "videos": [video("fffffffffff", "UCnew", 80000, 15)],
                            "channels": {"UCnew": {"snippet": {"publishedAt": iso(100)}, "statistics": {"subscriberCount": "2000"}}}}
            data = {"probes": []}
            topics = discovery.topics_to_probe(data, {"neighbours": {"x": [["Nash_equilibrium", 900]]}}, 3)
            self.assertEqual(topics, ["Nash equilibrium"])
            p = discovery.probe(Client(), topics[0])
            self.assertEqual(len(p["newcomer_breakouts"]), 1)


class ReviewRoleTests(unittest.TestCase):
    def test_sceptic_prompt_and_lower_score_wins(self):
        with tempfile.TemporaryDirectory() as d:
            packet = Path(d, "review-packet.json")
            packet.write_text(json.dumps({"rules": ["r"], "scale": "0-5", "subjects": [], "hypotheses": [
                {"id": "concept-x", "subject": "s", "format": "f", "advantage": "a", "pilot": "p", "links": {}}]}),
                encoding="utf-8")
            self.assertIn("SCEPTIC", chat_review.prompt("concept-x", packet, "sceptic"))
            log = Path(d, "log.jsonl")
            dims = {f: {"score": 4, "reasoning": "r", "sources": ["https://e.org"]} for f in FIELDS}
            chat_review.save("concept-x", dims, "ok", packet_path=packet, role="advocate", log_path=log)
            dims["quality_gap"]["score"] = 1
            chat_review.save("concept-x", dims, "doubts", packet_path=packet, role="sceptic", log_path=log)
            merged = chat_review.merge(d)
            row = next(csv.DictReader(merged.open(encoding="utf-8")))
            with self.assertRaises(ValueError):
                chat_review.save("concept-x", dims, "x", packet_path=packet, role="judge", log_path=log)
            roles = [e["role"] for e in chat_review.history(log)]
        self.assertEqual(row["quality_gap"], "1")
        self.assertEqual(row["ai_advantage"], "4")
        self.assertIn("[sceptic]", row["evidence"])
        self.assertEqual(roles, ["advocate", "sceptic"])


class ConceptTests(unittest.TestCase):
    def test_promoted_concepts_join_and_are_validated(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "extra.json")
            c = {f: f"{f} text" for f in concepts_mod.FIELDS} | {"id": "Traffic Waves!"}
            added = concepts_mod.add_concept(c, path, origin="comment requests")
            self.assertEqual(added["id"], "traffic-waves")
            with self.assertRaises(ValueError):
                concepts_mod.add_concept(c, path)  # duplicate
            with self.assertRaises(ValueError):
                concepts_mod.add_concept({"id": "x"}, path)  # missing fields
            os.environ["NICHE_LAB_EXTRAS"] = "1"
            try:
                extra = concepts_mod.extra_concepts(path)
            finally:
                os.environ["NICHE_LAB_EXTRAS"] = "0"
        self.assertEqual([e["id"] for e in extra], ["traffic-waves"])
        self.assertEqual(extra[0]["origin"], "comment requests")


class GateTests(unittest.TestCase):
    def build(self, d, sceptic=True, pilots=True, label=True):
        eph, out, st = Path(d, "eph"), Path(d, "out"), Path(d, "state")
        write_snapshots(eph)
        (eph / "analysis").mkdir(parents=True)
        for i in range(4):
            a = {"video": f"vid{i:08d}", "analyzed_at": (NOW - timedelta(days=2)).isoformat(),
                 "context": {"concept_id": CID, "small_channel": i == 0}, "ai_notes": {"notes": {"quality": 2}}}
            (eph / "analysis" / f"v{i}.json").write_text(json.dumps(a), encoding="utf-8")
        out.mkdir()
        hid = "concept-" + CID
        for role in ("advocate", "sceptic") if sceptic else ("advocate",):
            with chat_review.csv_path(out, role).open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["id", *FIELDS, "evidence"])
                w.writeheader()
                w.writerow({"id": hid, **{k: "4" for k in FIELDS}, "evidence": f"[{role}] fixture"})
            st.mkdir(exist_ok=True)
            with Path(st, "log.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": hid, "role": role, "saved_at": NOW.isoformat(timespec="seconds")}) + "\n")
        if pilots:
            pub = (NOW - timedelta(days=40)).strftime("%Y-%m-%d")
            for i in range(5):
                gates.record_prediction(hid, f"pilot {i}", 500, 5, 40, folder=st / "pilots")
            rows = []
            for i in range(5):
                vid = f"pilot{i:06d}"[:11]
                gates.add_pilot(vid, hid, pub, st / "pilots")
                rows.append(f"{vid},{600 + i},5.5,41")
            # predictions were just recorded (today), so backdate them to before publishing
            pred = st / "pilots" / "predictions.jsonl"
            lines = [json.loads(x) | {"made_at": (NOW - timedelta(days=41)).isoformat()} for x in pred.read_text().splitlines()]
            pred.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
            (st / "pilots" / "analytics").mkdir()
            (st / "pilots" / "analytics" / "t.csv").write_text(
                "Content,Views,Impressions click-through rate (%),Average percentage viewed (%)\n" + "\n".join(rows) + "\n",
                encoding="utf-8")
        if label:
            gates.label_breakouts(hid, ["aaaaaaaaaaa", "bbbbbbbbbbb"], path=st / "labels.json")
        return gates.evaluate(eph, out, gates.load_goal(st / "goal.json"), st / "pilots", st / "log.jsonl",
                              labels_path=st / "labels.json")

    def niche(self, result):
        return next(r for r in result["niches"] if r["concept"] == CID)

    def test_all_three_stages_pass_with_full_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.niche(self.build(d))
            md = gates.write(self.build(Path(d, "again")), Path(d, "again", "out"), Path(d, "hist.jsonl"))
            trend = gates.trend(r["id"], Path(d, "hist.jsonl"))
        self.assertEqual(r["stage_passed"], 3, json.dumps(r, indent=1)[:2000])
        self.assertIn("High likelihood", r["verdict"])
        self.assertTrue(md.name.endswith(".md"))
        self.assertEqual(trend[0]["stage_passed"], 3)

    def test_missing_sceptic_stops_at_stage_one(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.niche(self.build(d, sceptic=False))
        self.assertEqual(r["stage_passed"], 0)
        self.assertIn("sceptic", r["next"])

    def test_unchecked_breakouts_do_not_count(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.niche(self.build(d, label=False))
        self.assertEqual(r["stage_passed"], 0)
        self.assertIn("2 breakouts not yet checked", r["next"])

    def test_no_pilots_stops_at_stage_two(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.niche(self.build(d, pilots=False))
        self.assertEqual(r["stage_passed"], 2)
        self.assertIn("pilots", r["next"])

    def test_goal_validation(self):
        with tempfile.TemporaryDirectory() as d:
            g = gates.save_goal({"breakout_views": 5000, "stage1_min_scores": {"policy_safety": 4}}, Path(d, "g.json"))
            self.assertEqual(g["breakout_views"], 5000)
            self.assertEqual(g["stage1_min_scores"]["policy_safety"], 4)
            self.assertEqual(g["stage1_min_scores"]["entry_ease"], 3)
            for bad in ({"nope": 1}, {"stage1_min_scores": {"made_up": 3}}, {"stage2_min_scores": {"quality_gap": 9}}):
                with self.assertRaises(ValueError):
                    gates.save_goal(bad, Path(d, "g.json"))


if __name__ == "__main__":
    unittest.main()
