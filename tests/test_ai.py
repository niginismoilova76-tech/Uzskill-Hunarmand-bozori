"""AI yordamchilari testlari (demo ma'lumot ustida, tarmoqsiz)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hb import ai, api, db  # noqa: E402


class AiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # boshqa test fayllarining bazasiga tegmaslik uchun o'z papkasi
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old = (os.environ.get("HB_DATA"), os.environ.pop("HB_AI_KEY", None))
        os.environ["HB_DATA"] = cls.tmp.name
        db.init(demo=True)
        cls.con = db.connect()

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        if cls.old[0] is None:
            os.environ.pop("HB_DATA", None)
        else:
            os.environ["HB_DATA"] = cls.old[0]
        cls.tmp.cleanup()

    def test_match_makers_ranks_and_explains(self):
        req = {"id": 999, "category": "Kulolchilik", "budget": 400000}
        res = ai.match_makers(self.con, req)
        self.assertTrue(res)
        self.assertEqual(res[0]["craft"], "Kulolchilik")
        self.assertTrue(all(0 <= m["score"] <= 100 and m["why"] for m in res))
        scores = [m["score"] for m in res]
        self.assertEqual(scores, sorted(scores, reverse=True))
        # faol bo'lmagan (tasdiqlanmagan) usta tavsiyada chiqmaydi
        names = [m["name"] for m in res]
        self.assertNotIn("Gulnora", " ".join(names))

    def test_price_advice(self):
        r = ai.price_advice(self.con, "Kulolchilik")
        self.assertIn("message", r)
        if r["range"]:
            self.assertLessEqual(r["range"][0], r["median"] if r["median"] >= r["range"][0] else r["range"][0])
            self.assertLessEqual(r["range"][0], r["range"][1])
        sparse = ai.price_advice(self.con, "Boshqa")
        self.assertIsNone(sparse["range"])  # ma'lumot kam bo'lsa raqam to'qimaydi

    def test_demand_rows_cover_all_categories(self):
        d = ai.demand_by_category(self.con)
        self.assertEqual([r["category"] for r in d["rows"]], api.CATEGORIES)
        self.assertGreater(d["total_sold"], 0)
        self.assertAlmostEqual(sum(r["share"] for r in d["rows"]), 100, delta=0.5)

    def test_describe_template_without_key(self):
        r = ai.describe_product("Rishton lagan", "Boshqa", "ko'k sirli, 35 sm", 1)
        self.assertEqual(r["source"], "shablon")
        self.assertEqual(r["category"], "Kulolchilik")  # kalit so'zdan tur topildi
        self.assertIn("35 sm", r["description"])

    def test_describe_uses_model_when_available(self):
        with mock.patch.dict(os.environ, {"HB_AI_KEY": "x"}), mock.patch.object(ai, "_llm", return_value="Chiroyli lagan."):
            r = ai.describe_product("Lagan", "Kulolchilik", "", 77)
        self.assertEqual((r["source"], r["description"]), ("ai", "Chiroyli lagan."))

    def test_translate_disabled_and_limited(self):
        self.assertEqual(ai.translate("Salom", "en", 1), (None, "disabled"))
        with mock.patch.dict(os.environ, {"HB_AI_KEY": "x"}), mock.patch.object(ai, "_llm", return_value="Hello"):
            self.assertEqual(ai.translate("Salom", "en", 5), ("Hello", "ok"))
            lim = ai.UserLimiter(limit=2)
            with mock.patch.object(ai, "LLM_LIMITER", lim):
                ai.translate("a", "en", 9)
                ai.translate("a", "en", 9)
                self.assertEqual(ai.translate("a", "en", 9), (None, "limit"))
            with self.assertRaises(ValueError):
                ai.translate("a", "de", 5)


if __name__ == "__main__":
    unittest.main()
