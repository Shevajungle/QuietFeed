import copy
import unittest
from pathlib import Path

from plugins.lab import quiet as q


def config():
    return q.load(Path(q.__file__).with_name("config.json")) | {"enabled": True}


def cfg():
    return q.compile_config(config())


def make(i, text):
    return dict(
        url=f"https://example.org/{i}",
        date="2026-12-29T08:00:00+00:00",
        text=text,
        links=[],
        channel="synthetic",
        cohort="current",
        sample_id=i,
    )


class FilterTest(unittest.TestCase):
    def test_disabled(self):
        data = [make(1, "Любой текст.")]
        self.assertEqual(q.evaluate(data, q.compile_config({"enabled": False})), (data, []))

    def test_important_retained(self):
        data = [make(1, "Власти сообщили об изменении закона о налогах.")]
        a = q.evaluate(data, cfg())[0][0]
        self.assertIn(a["route"], ("context", "priority"))
        self.assertEqual(a["status"], "unknown")

    def test_clickbait_no_factcheck(self):
        a = q.evaluate([make(1, "ШОК!!! ВЫ НЕ ПОВЕРИТЕ!!!")], cfg())[0][0]
        self.assertEqual(a["status"], "unknown")
        self.assertNotEqual(a["route"], "pass")

    def test_duplicate(self):
        a, b = q.evaluate(
            [
                make(1, "Городская библиотека открыла новый бесплатный читальный зал."),
                make(2, "Городская библиотека открыла новый бесплатный читальный зал."),
            ],
            cfg(),
        )[0]
        self.assertEqual(b["route"], "duplicate")
        self.assertEqual(b["parent"], a["url"])

    def test_dedup_disabled(self):
        c = cfg()
        c["dedup"]["enabled"] = False
        text = "Городская библиотека открыла новый бесплатный читальный зал."
        rows, _ = q.evaluate([make(1, text), make(2, text)], c)
        self.assertNotEqual(rows[1]["route"], "duplicate")

    def test_stale(self):
        r = make(1, "Новое сообщение.")
        e = dict(url=r["url"], digest="wrong")
        a = q.evaluate([r], cfg(), [e])[0][0]
        self.assertTrue(a["stale"])
        self.assertEqual(a["route"], "priority")

    def test_bad_config(self):
        c = config()
        c["weights"]["anxiety"]["alarm"] = -1
        with self.assertRaises(ValueError):
            q.compile_config(c)

    def test_correction(self):
        r = make(1, "Опровержение: ранее опубликованная информация не подтвердилась.")
        a = q.evaluate([r], cfg())[0][0]
        self.assertNotIn(a["route"], ("skip", "duplicate", "pass"))

    def test_determinism(self):
        data = [make(1, "Открылась выставка."), make(2, "Власти сообщили об изменении закона.")]
        self.assertEqual(q.evaluate(copy.deepcopy(data), cfg()), q.evaluate(data, cfg()))


if __name__ == "__main__":
    unittest.main()
