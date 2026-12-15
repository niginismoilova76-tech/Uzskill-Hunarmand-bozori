"""To'liq oqim testlari: haqiqiy server, haqiqiy SQLite (vaqtinchalik papkada).

Ishga tushirish:  python -m unittest discover -s tests -v
"""
import base64
import http.cookiejar
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TMP = tempfile.TemporaryDirectory()
os.environ["HB_DATA"] = TMP.name
os.environ["HB_ADMIN_PASSWORD"] = "Admin12345"

import server  # noqa: E402
from hb import api, db  # noqa: E402

# Server faqat JPEG imzosi (FFD8FF), hajm va base64 to'g'riligini tekshiradi
JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 200 + b"\xff\xd9").decode()


class Client(object):
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, body=None, headers=None):
        h = {"X-Requested-With": "hb"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(req) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, raw

    def get(self, p):
        return self.call("GET", p)

    def post(self, p, b=None):
        return self.call("POST", p, b if b is not None else {})


class FlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.srv.daemon_threads = True
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def client(self):
        return Client(self.base)

    def register(self, c, role, phone, name, **kw):
        body = dict(role=role, phone=phone, name=name, password="parol12345")
        body.update(kw)
        st, data = c.post("/api/register", body)
        self.assertEqual(st, 201, data)
        return data["user"]

    def admin(self):
        c = self.client()
        st, d = c.post("/api/login", {"phone": "998900000000", "password": "Admin12345"})
        self.assertEqual(st, 200, d)
        return c

    # ------------------------------------------------------------------
    def test_01_full_retail_flow_with_escrow_and_payouts(self):
        admin = self.admin()
        agent_c = self.client()
        agent = self.register(agent_c, "agent", "+998 90 111 00 01", "Test Agent", region="Buxoro")
        self.assertEqual(agent["status"], "pending")
        # tasdiqlanmagan agent usta qo'sha olmaydi
        st, _ = agent_c.post("/api/agent/makers", {})
        self.assertEqual(st, 403)
        st, q = admin.get("/api/admin/queue")
        self.assertTrue(any(u["id"] == agent["id"] for u in q["users"]))
        self.assertEqual(admin.post("/api/admin/review", {"type": "user", "id": agent["id"], "decision": "approve"})[0], 200)

        maker_c = self.client()
        maker = self.register(maker_c, "hunarmand", "998902220001", "Zarifa", region="Buxoro",
                              craft="Zardo'zlik", agent_phone="998901110001")
        # tasdiqlanmagan usta mahsulot qo'sha olmaydi
        st, _ = maker_c.post("/api/maker/products", {"name": "Sumka", "category": "Zardo'zlik", "price": 100000, "stock": 5})
        self.assertEqual(st, 403)
        admin.post("/api/admin/review", {"type": "user", "id": maker["id"], "decision": "approve"})
        st, p = maker_c.post("/api/maker/products", {"name": "Zardo'z sumka", "category": "Zardo'zlik",
                                                      "description": "Qo'lda", "price": 480000, "stock": 6, "image": JPEG})
        self.assertEqual(st, 201, p)
        pid = p["id"]
        # tasdiqlanguncha katalogda ko'rinmaydi
        st, lst = self.client().get("/api/products")
        self.assertFalse(any(x["id"] == pid for x in lst["products"]))
        self.assertEqual(self.client().get("/api/products/%d" % pid)[0], 404)
        self.assertEqual(admin.post("/api/admin/review", {"type": "product", "id": pid, "decision": "approve"})[0], 200)
        st, lst = self.client().get("/api/products")
        self.assertTrue(any(x["id"] == pid and x["image"] for x in lst["products"]))

        buyer_c = self.client()
        self.register(buyer_c, "xaridor", "998903330001", "Malika")
        # 3 ta xarid: 2 dona
        st, res = buyer_c.post("/api/checkout", {"items": [{"product_id": pid, "qty": 2}],
                                                  "address": "Buxoro sh., 12-uy", "phone": "998903330001"})
        self.assertEqual(st, 201, res)
        o = res["orders"][0]
        self.assertEqual(o["subtotal"], 960000)
        self.assertEqual(o["delivery_fee"], 35000)
        self.assertEqual(o["total"], 995000)
        self.assertNotIn("commission", o)             # xaridor komissiyani ko'rmaydi
        self.assertEqual(o["actions"], ["pay", "cancel"])
        # to'lanmagan buyurtma hunarmandga ko'rinmaydi
        self.assertEqual(maker_c.get("/api/orders")[1]["orders"], [])
        # omborda 4 qoldi
        self.assertEqual(self.client().get("/api/products/%d" % pid)[1]["product"]["stock"], 4)
        # to'lov
        self.assertEqual(buyer_c.post("/api/orders/%d/pay" % o["id"])[0], 200)
        self.assertEqual(buyer_c.post("/api/orders/%d/pay" % o["id"])[0], 409)   # ikki marta to'lab bo'lmaydi
        mo = maker_c.get("/api/orders")[1]["orders"][0]
        self.assertEqual(mo["commission"], 144000)    # 15%
        self.assertEqual(mo["maker_net"], 816000)
        self.assertEqual(mo["address"], "Buxoro sh., 12-uy")
        self.assertEqual(mo["actions"], ["accept", "reject"])
        # boshqa hunarmand buni ko'rmaydi / bajara olmaydi
        other = self.client()
        self.register(other, "hunarmand", "998902220099", "Boshqa", region="Xorazm", craft="Kulolchilik")
        self.assertEqual(other.post("/api/orders/%d/action" % o["id"], {"action": "accept"})[0], 404)
        # buyurtma oqimi
        self.assertEqual(buyer_c.post("/api/orders/%d/action" % o["id"], {"action": "confirm"})[0], 409)
        self.assertEqual(maker_c.post("/api/orders/%d/action" % o["id"], {"action": "ship"})[0], 409)
        self.assertEqual(maker_c.post("/api/orders/%d/action" % o["id"], {"action": "accept"})[0], 200)
        self.assertEqual(buyer_c.post("/api/orders/%d/action" % o["id"], {"action": "cancel"})[0], 409)
        self.assertEqual(maker_c.post("/api/orders/%d/action" % o["id"], {"action": "ship"})[0], 200)
        # hali pul o'tmagan
        st, ov = maker_c.get("/api/maker/overview")
        self.assertEqual((ov["escrow"], ov["payout_pending"], ov["sales"]), (816000, 0, 0))
        self.assertEqual(buyer_c.post("/api/orders/%d/action" % o["id"], {"action": "confirm"})[0], 200)
        st, ov = maker_c.get("/api/maker/overview")
        self.assertEqual((ov["escrow"], ov["payout_pending"], ov["sales"]), (0, 816000, 960000))
        # agent ulushi: 144000 * 20% = 28800
        st, ag = agent_c.get("/api/agent/overview")
        self.assertEqual(ag["earned"], 28800)
        self.assertEqual(ag["makers"][0]["sales"], 960000)
        # baho
        self.assertEqual(buyer_c.post("/api/orders/%d/review" % o["id"], {"rating": 5, "comment": "Zo'r"})[0], 201)
        self.assertEqual(buyer_c.post("/api/orders/%d/review" % o["id"], {"rating": 5})[0], 409)
        self.assertEqual(self.client().get("/api/products/%d" % pid)[1]["product"]["rating"], 5.0)
        # admin hisoboti
        st, ao = admin.get("/api/admin/overview")
        self.assertEqual((ao["commission"], ao["agent_cut"], ao["platform_net"]), (144000, 28800, 115200))
        st, led = admin.get("/api/admin/ledger?status=pending")
        kinds = sorted(x["kind"] for x in led["ledger"])
        self.assertEqual(kinds, ["agent_payout", "maker_payout"])
        for x in led["ledger"]:
            self.assertEqual(admin.post("/api/admin/ledger/%d/paid" % x["id"])[0], 200)
        self.assertEqual(maker_c.get("/api/maker/overview")[1]["payout_paid"], 816000)

    def test_02_cancel_refund_and_restock(self):
        admin = self.admin()
        mc, bc = self.client(), self.client()
        m = self.register(mc, "hunarmand", "998902220010", "Usta A", region="Samarqand", craft="Kulolchilik")
        admin.post("/api/admin/review", {"type": "user", "id": m["id"], "decision": "approve"})
        pid = mc.post("/api/maker/products", {"name": "Lagan", "category": "Kulolchilik", "price": 300000, "stock": 3})[1]["id"]
        admin.post("/api/admin/review", {"type": "product", "id": pid, "decision": "approve"})
        self.register(bc, "xaridor", "998903330010", "Jasur")
        # omborda yetarli emas
        st, r = bc.post("/api/checkout", {"items": [{"product_id": pid, "qty": 4}], "address": "Toshkent, 1-uy", "phone": "998903330010"})
        self.assertEqual(st, 409, r)
        o = bc.post("/api/checkout", {"items": [{"product_id": pid, "qty": 3}], "address": "Toshkent, 1-uy", "phone": "998903330010"})[1]["orders"][0]
        self.assertEqual(mc.get("/api/maker/products")[1]["products"][0]["stock"], 0)
        bc.post("/api/orders/%d/pay" % o["id"])
        # hunarmand rad etadi -> pul qaytariladi, ombor tiklanadi
        self.assertEqual(mc.post("/api/orders/%d/action" % o["id"], {"action": "reject"})[0], 200)
        self.assertEqual(mc.get("/api/maker/products")[1]["products"][0]["stock"], 3)
        st, led = admin.get("/api/admin/ledger?status=pending")
        refunds = [x for x in led["ledger"] if x["kind"] == "refund" and x["code"] == o["code"]]
        self.assertEqual(refunds[0]["amount"], 3 * 300000 + 35000)
        self.assertEqual(bc.get("/api/orders")[1]["orders"][0]["pay_status"], "refunded")

    def test_03_wholesale_request_flow(self):
        admin = self.admin()
        fc, mc = self.client(), self.client()
        self.register(fc, "firma", "998904440001", "Anvar", company="Silk Road Interiors")
        m = self.register(mc, "hunarmand", "998902220020", "Rustam", region="Farg'ona", craft="Kulolchilik")
        admin.post("/api/admin/review", {"type": "user", "id": m["id"], "decision": "approve"})
        st, r = fc.post("/api/requests", {"category": "Kulolchilik", "title": "60 ta lagan", "qty": 60, "budget": 300000, "note": "3 hafta"})
        self.assertEqual(st, 201, r)
        rid = r["id"]
        # firma xaridor emas: hunarmand so'rov yarata olmaydi
        self.assertEqual(mc.post("/api/requests", {"category": "Kulolchilik", "title": "x y z", "qty": 1, "budget": 5000})[0], 403)
        reqs = mc.get("/api/requests")[1]["requests"]
        self.assertTrue(reqs[0]["match"])
        self.assertEqual(mc.post("/api/requests/%d/offers" % rid, {"price": 285000, "lead_days": 21})[0], 201)
        self.assertEqual(mc.post("/api/requests/%d/offers" % rid, {"price": 280000, "lead_days": 21})[0], 409)
        offers = fc.get("/api/requests")[1]["requests"][0]["offers"]
        self.assertEqual(len(offers), 1)
        st, acc = fc.post("/api/requests/%d/accept" % rid, {"offer_id": offers[0]["id"], "address": "Toshkent, Amir Temur 7", "phone": "998904440001"})
        self.assertEqual(st, 201, acc)
        self.assertEqual(fc.post("/api/requests/%d/accept" % rid, {"offer_id": offers[0]["id"], "address": "Toshkent, Amir Temur 7", "phone": "998904440001"})[0], 404)
        o = fc.get("/api/orders")[1]["orders"][0]
        self.assertEqual((o["kind"], o["subtotal"], o["status"], o["pay_status"]), ("ulgurji", 17100000, "yangi", "unpaid"))
        self.assertEqual(fc.post("/api/orders/%d/pay" % o["id"])[0], 200)
        # agentsiz usta: agent ulushi 0, komissiya 15%
        mo = mc.get("/api/orders")[1]["orders"][0]
        self.assertEqual((mo["commission"], mo["maker_net"]), (2565000, 14535000))

    def test_04_security_and_validation(self):
        c = self.client()
        # CSRF sarlavhasiz yozuv rad etiladi
        st, _ = c.call("POST", "/api/login", {"phone": "998900000000", "password": "x"}, headers={"X-Requested-With": ""})
        self.assertEqual(st, 403)
        # kirmasdan himoyalangan marshrut
        self.assertEqual(c.get("/api/orders")[0], 401)
        self.assertEqual(c.get("/api/admin/overview")[0], 401)
        # xaridor admin marshrutiga kira olmaydi
        self.register(c, "xaridor", "998903330077", "Test")
        self.assertEqual(c.get("/api/admin/overview")[0], 403)
        self.assertEqual(c.post("/api/admin/settings")[0], 405)
        # admin sifatida ro'yxatdan o'tib bo'lmaydi
        st, _ = self.client().post("/api/register", {"role": "admin", "phone": "998905550001", "name": "Hack", "password": "parol12345"})
        self.assertEqual(st, 400)
        # zaif parol, noto'g'ri telefon, takroriy telefon
        self.assertEqual(self.client().post("/api/register", {"role": "xaridor", "phone": "998905550002", "name": "Ab", "password": "12345678"})[0], 400)
        self.assertEqual(self.client().post("/api/register", {"role": "xaridor", "phone": "12345", "name": "Ab", "password": "parol12345"})[0], 400)
        self.assertEqual(self.client().post("/api/register", {"role": "xaridor", "phone": "998903330077", "name": "Ab", "password": "parol12345"})[0], 409)
        # noto'g'ri rasm / SQL in'ektsiya urinishi qidiruvda ishlamaydi
        self.assertEqual(self.client().get("/api/products?q=%27%20OR%201%3D1%3B--")[0], 200)
        # yo'l bo'ylab chiqish (path traversal)
        st, _ = self.client().get("/../server.py")
        self.assertEqual(st, 404)
        st, _ = self.client().get("/uploads/..%2f..%2fhunarbozori.db")
        self.assertEqual(st, 404)
        # chiqish sessiyani bekor qiladi
        c.post("/api/logout")
        self.assertIsNone(c.get("/api/me")[1]["user"])

    def test_05_admin_settings_apply_only_to_new_orders(self):
        admin = self.admin()
        st, s = admin.call("PUT", "/api/admin/settings", {"commission_pct": 10, "agent_share_pct": 25, "delivery_fee": 20000})
        self.assertEqual((st, s["commission_pct"], s["delivery_fee"]), (200, 10.0, 20000))
        self.assertEqual(admin.call("PUT", "/api/admin/settings", {"commission_pct": 80, "agent_share_pct": 25, "delivery_fee": 20000})[0], 400)
        self.assertEqual(self.client().get("/api/meta")[1]["delivery_fee"], 20000)
        admin.call("PUT", "/api/admin/settings", {"commission_pct": 15, "agent_share_pct": 20, "delivery_fee": 35000})

    def test_06_demo_seed_is_consistent(self):
        # alohida bazada demo ma'lumotlar xatosiz yuklanishi va hisoblar mos kelishi kerak
        from hb.seed import seed_demo
        with tempfile.TemporaryDirectory() as d:
            old = os.environ["HB_DATA"]
            os.environ["HB_DATA"] = d
            try:
                db.init(demo=True)
                con = db.connect()
                try:
                    self.assertFalse(seed_demo(con))   # ikkinchi marta yuklanmaydi
                    n = con.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
                    self.assertEqual(n, 5)
                    bad = con.execute("SELECT COUNT(*) FROM orders WHERE maker_net + commission != subtotal").fetchone()[0]
                    self.assertEqual(bad, 0)
                finally:
                    con.close()
            finally:
                os.environ["HB_DATA"] = old


if __name__ == "__main__":
    unittest.main()
