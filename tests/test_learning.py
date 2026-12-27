import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from safe_io import InvalidStore
from tests.support import IsolatedCase
import translator
import vocab
import vocab_stream


class Lexicon(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.isolate(vocab)
        self.isolate(vocab_stream)
        self.day = "2026-12-31"
        self.enterContext(patch("vocab.today_cst", lambda: self.day))
        self.seed = [
            {"term": f"test {dom} {level} {index}", "domain": dom, "level": level}
            for dom in ("semi", "eda", "thermal", "ai", "academic")
            for level in (1, 2, 3)
            for index in range(7)
        ]
        vocab.LEXICON_PATH.write_text(json.dumps(self.seed), encoding="utf-8")

    def test_parallel_writes_and_rollover(self):
        v = vocab.get_vocab_state()
        self.assertEqual(len(v["daily"]), 12)
        terms = [e["term"] for e in v["daily"]]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda t: vocab.toggle_mastered(t, True), terms))
        v = vocab.get_vocab_state()
        self.assertEqual(v["dailyCleared"], 12)
        self.assertEqual(v["masteredCount"], 12)
        self.day = "2027-01-01"
        v = vocab.get_vocab_state()
        self.assertEqual(v["date"], self.day)
        self.assertEqual(v["todayCleared"], 0)
        self.assertEqual(v["batchIndex"], 1)
        self.assertFalse(set(terms) & {e["term"] for e in v["daily"]})

    def test_tier_and_domain_exclusions_survive_exhaustion(self):
        v = vocab.update_config({"enabledDomains": ["semi"], "difficultyMode": "extreme"})
        self.assertEqual(len(v["daily"]), 7)
        self.assertEqual(v["profile"]["weights"]["3"], 100)
        for entry in v["daily"]:
            self.assertEqual((entry["domain"], entry["level"]), ("semi", 3))
            vocab.toggle_mastered(entry["term"], True)
        self.assertEqual(vocab.refill_cleared()["replacedCount"], 0)
        self.assertFalse(vocab.next_batch()["daily"])
        self.assertEqual(vocab.get_vocab_state()["masteredCount"], 7)

    def test_custom_weights_and_refill(self):
        v = vocab.update_config(
            {
                "enabledDomains": ["semi", "eda"],
                "difficultyMode": "custom",
                "customWeights": {"1": 0, "2": 100, "3": 0},
            }
        )
        vocab.toggle_mastered(v["daily"][0]["term"], True)
        result = vocab.refill_cleared()
        self.assertEqual(result["replacedCount"], 1)
        self.assertTrue(all(e["level"] == 2 and e["domain"] in ("semi", "eda") for e in result["daily"]))
        self.assertEqual(result["daily"][1:], v["daily"][1:])

    def test_harvest_settings_do_not_discard_active_set(self):
        v = vocab.get_vocab_state()
        vocab.toggle_mastered(v["daily"][0]["term"], True)
        changed = vocab.update_config({"autoStream": False, "streamBatchSize": 36})
        self.assertEqual(changed["daily"], v["daily"])
        self.assertEqual(changed["dailyCleared"], 1)
        with patch.object(vocab_stream, "stream_new_vocab", return_value={"added": 0}) as fetch:
            vocab.stream_and_refresh()
        self.assertEqual(fetch.call_args.kwargs["target_count"], 36)
        self.assertEqual(len(vocab.update_config({"dailySize": 6})["daily"]), 6)

    def test_reject_invalid_explicit_settings(self):
        before = vocab.get_vocab_state()
        for bad in (
            {"enabledDomains": ["other"]},
            {"dailySize": 100},
            {"autoStream": "true"},
            {"customWeights": {"1": 0, "2": 0, "3": 0}},
            {"mode": "other"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                vocab.update_config(bad)
        self.assertEqual(vocab.get_vocab_state()["config"], before["config"])

    def test_corrupt_progress_never_replaces_good_backup(self):
        vocab.get_vocab_state()
        vocab.toggle_mastered(self.seed[0]["term"], True)
        vocab.toggle_mastered(self.seed[1]["term"], True)
        bak = vocab.PROGRESS_PATH.with_suffix(".bak.json")
        prior = bak.read_bytes()
        vocab.PROGRESS_PATH.write_bytes(b"{")
        with self.assertLogs(level="WARNING"):
            result = vocab.toggle_mastered(self.seed[3]["term"], True)
        self.assertIn(self.seed[0]["term"], result["mastered"])
        self.assertEqual(bak.read_bytes(), prior)
        bak.write_bytes(b"bad")
        vocab.PROGRESS_PATH.write_bytes(b"bad")
        with self.assertLogs(level="WARNING"), self.assertRaises(InvalidStore):
            vocab.get_vocab_state()
        self.assertEqual(vocab.PROGRESS_PATH.read_bytes(), b"bad")

    def test_sentence_quality(self):
        pick = vocab_stream._pick_clean_sentence
        self.assertEqual(
            pick("We show that this new method can increase charge mobility near the interface", "charge"), ""
        )
        self.assertEqual(pick("We show how to discharge these materials more efficiently over time.", "charge"), "")
        self.assertEqual(
            pick(r"We measured the $\int_x{3}$ distribution by changing the applied voltage.", "distribution"), ""
        )
        self.assertIn(
            "SiO2",
            pick(
                "Highly uniform thin films were fabricated on $SiO_2$ wafers by atomic layer deposition.", "wafers"
            ),
        )

    def test_stream_preserves_changes_made_while_fetching(self):
        first = self.seed[0]["term"]

        def collect(**kwargs):
            vocab.toggle_mastered(first, True)
            return {"ok": True, "added": 2}

        with patch.object(vocab_stream, "stream_new_vocab", side_effect=collect):
            data = vocab.stream_and_refresh()
        self.assertIn(first, data["mastered"])

    def test_arxiv_single_request_spacing(self):
        self.enterContext(patch.object(vocab_stream, "_next_arxiv", 0.0))
        with (
            patch.object(vocab_stream, "_http_get", return_value=b"<feed/>"),
            patch.object(vocab_stream.stopping, "wait", return_value=False) as wait,
            patch.object(vocab_stream.time, "monotonic", return_value=100),
        ):
            vocab_stream._fetch_arxiv("eda", "eda")
            vocab_stream._fetch_arxiv("ai", "ai")
        self.assertGreaterEqual(wait.call_args.args[0], 3.0)


class Translation(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.isolate(translator)
        self.enterContext(patch.object(translator, "_CACHE", {}))
        self.enterContext(patch.object(translator, "_DIRTY", False))

    def test_cache_read_does_not_wait_for_model(self):
        entered, release = threading.Event(), threading.Event()

        def worker(direction, sentences):
            self.assertEqual(len(sentences), 1)
            entered.set()
            release.wait(3)
            return ["新进展"]

        with patch.object(translator, "_run_worker", side_effect=worker), ThreadPoolExecutor(2) as pool:
            slow = pool.submit(translator.translate_batch, ["Research", "Research"], "en_zh")
            self.assertTrue(entered.wait(1))
            try:
                cached = pool.submit(translator.enrich_snapshot, [{"title": "Research"}], [], [], cache_only=True)
                self.assertEqual(cached.result(timeout=0.5), 1)
            finally:
                release.set()
            self.assertEqual(slow.result(timeout=1), ["新进展", "新进展"])
        rows = [{"title": "Research"}]
        self.assertEqual(translator.enrich_snapshot(rows, [], [], cache_only=True), 0)
        self.assertEqual(rows[0]["titleZh"], "新进展")

    def test_bad_cached_translation_is_retried_and_rejected_results_do_not_loop(self):
        source = "Crowd crush kills 21 people at an event"
        key = translator._key("en_zh", source)
        translator._CACHE[key] = "有21人在活动上，"
        rows = [{"title": source}]
        self.assertEqual(translator.enrich_snapshot(rows, [], [], cache_only=True), 1)
        self.assertNotIn("titleZh", rows[0])
        with patch.object(translator, "_run_worker", return_value=["活动发生踩踏，21人死亡。"]):
            translator.enrich_snapshot(rows, [], [])
        self.assertEqual(rows[0]["titleZh"], "活动发生踩踏，21人死亡。")
        text = "Another test headline"
        rows = [{"title": text}]
        with patch.object(translator, "_run_worker", return_value=[r"{\fn黑体}你好"]) as worker:
            translator.enrich_snapshot(rows, [], [])
            self.assertEqual(translator.enrich_snapshot(rows, [], [], cache_only=True), 0)
            translator.enrich_snapshot(rows, [], [])
            worker.assert_called_once()
            self.assertNotIn("titleZh", rows[0])

    def test_latin_product_name_from_domestic_feed_and_repeated_symbols(self):
        product = {"lang": "zh", "title": "DeepSeek Harness"}
        self.assertEqual(translator.enrich_snapshot([], [product], [], cache_only=True), 0)
        self.assertEqual(product["titleEn"], product["title"])
        self.assertFalse(translator._usable("Batteries for large vehicles", "====翻译===== 5", "en_zh"))
        self.assertTrue(translator.supported_trend_title("São Paulo signs a new agreement"))
        self.assertFalse(translator.supported_trend_title("கருத்து அறிக்கை 2027"))
        self.assertFalse(translator.supported_trend_title("An English name भी हैं"))

    def test_missing_model_does_not_poison_cache(self):
        with patch.object(translator, "_run_worker", return_value=[""]):
            self.assertEqual(translator.translate_batch(["Research"], "en_zh"), ["Research"])
        self.assertFalse(translator._CACHE)
        self.assertEqual(translator._clean_output("排泄物", "en_zh", "waste"), "排泄物")
        self.assertEqual(translator._clean_output("排泄物", "en_zh", "exciton"), "激子")
