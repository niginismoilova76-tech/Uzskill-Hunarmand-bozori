"""Hunar Bozori: biznes mantiq va API marshrutlari.

Har bir marshrut (method, regex, ruxsat etilgan rollar) bilan ro'yxatdan o'tadi.
Barcha pul summalari butun so'mda saqlanadi. Komissiya va agent ulushi
buyurtma yaratilgan paytdagi foizda buyurtmaning o'zida qotiriladi, shuning
uchun keyin sozlama o'zgarsa ham eski buyurtmalar hisobi o'zgarmaydi.
"""
import base64
import binascii
import hashlib
import re
import secrets
import sqlite3
import time

from . import ai, db
from .payments import get_provider
from .security import DUMMY_HASH, LoginLimiter, hash_password, verify_password

CATEGORIES = [
    "Kulolchilik", "Zardo'zlik", "Kashtachilik va tikuv", "Gilam va to'qimachilik",
    "Yog'och o'ymakorligi", "Milliy kiyim", "Boshqa",
]
REGIONS = [
    "Qoraqalpog'iston", "Andijon", "Buxoro", "Farg'ona", "Jizzax", "Xorazm", "Namangan",
    "Navoiy", "Qashqadaryo", "Samarqand", "Sirdaryo", "Surxondaryo", "Toshkent viloyati",
    "Toshkent shahri",
]
BUYER_ROLES = ("xaridor", "firma")
SESSION_SECONDS = 14 * 86400
MAX_IMAGE_BYTES = 700_000
LIMITER = LoginLimiter()


class ApiError(Exception):
    def __init__(self, status, message):
        Exception.__init__(self, message)
        self.status = status
        self.message = message


class Ctx(object):
    def __init__(self, con, user, body, query, ip, token):
        self.con = con
        self.user = user
        self.body = body
        self.query = query
        self.ip = ip
        self.token = token
        self.set_token = None     # yangi sessiya tokeni (cookie yoziladi)
        self.clear_token = False  # cookie o'chiriladi


ROUTES = []


def route(method, pattern, roles=None):
    """roles: None = ochiq, 'auth' = istalgan kirgan foydalanuvchi, tuple = shu rollar."""
    rx = re.compile("^" + pattern + "$")

    def deco(fn):
        ROUTES.append((method, rx, roles, fn))
        return fn
    return deco


def dispatch(method, path, ctx):
    path_matched = False
    for m, rx, roles, fn in ROUTES:
        match = rx.match(path)
        if not match:
            continue
        path_matched = True
        if m != method:
            continue
        if roles is not None:
            if ctx.user is None:
                raise ApiError(401, "Davom etish uchun tizimga kiring")
            if roles != "auth" and ctx.user["role"] not in roles:
                raise ApiError(403, "Bu amal sizning rolingiz uchun emas")
        result = fn(ctx, *match.groups())
        if isinstance(result, tuple):
            return result
        return 200, result
    if path_matched:
        raise ApiError(405, "Metod ruxsat etilmagan")
    raise ApiError(404, "Topilmadi")


# ---------------------------------------------------------------- yordamchilar

def rnd(x):
    return int(x + 0.5)


def norm_phone(value):
    d = re.sub(r"\D", "", str(value or ""))
    if len(d) == 9:
        d = "998" + d
    if not re.fullmatch(r"998[0-9]{9}", d):
        raise ApiError(400, "Telefon raqami noto'g'ri. Namuna: +998 90 123 45 67")
    return d


def s_field(body, key, label, lo=1, hi=200, required=True):
    v = body.get(key)
    if v is None or v == "":
        if required:
            raise ApiError(400, "%s kiritilmagan" % label)
        return ""
    if not isinstance(v, str):
        raise ApiError(400, "%s noto'g'ri" % label)
    v = v.strip()
    if len(v) < lo or len(v) > hi:
        raise ApiError(400, "%s: %d–%d belgi bo'lishi kerak" % (label, lo, hi))
    return v


def i_field(body, key, label, lo, hi):
    v = body.get(key)
    if isinstance(v, str) and re.fullmatch(r"[0-9]{1,12}", v.strip()):
        v = int(v.strip())
    if isinstance(v, bool) or not isinstance(v, int) or v < lo or v > hi:
        raise ApiError(400, "%s: %d dan %d gacha butun son kiriting" % (label, lo, hi))
    return v


def f_field(body, key, label, lo, hi):
    v = body.get(key)
    if isinstance(v, str):
        try:
            v = float(v.replace(",", "."))
        except ValueError:
            v = None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < lo or v > hi:
        raise ApiError(400, "%s: %s dan %s gacha son kiriting" % (label, lo, hi))
    return float(v)


def choice_field(body, key, label, options):
    v = body.get(key)
    if v not in options:
        raise ApiError(400, "%s noto'g'ri tanlangan" % label)
    return v


def password_field(body, key="password", label="Parol"):
    pw = body.get(key)
    if not isinstance(pw, str) or len(pw) < 8 or len(pw) > 128:
        raise ApiError(400, "%s kamida 8 ta belgidan iborat bo'lishi kerak" % label)
    if not (re.search(r"[A-Za-z]", pw) and re.search(r"[0-9]", pw)):
        raise ApiError(400, "%s harf va raqamdan iborat bo'lishi kerak" % label)
    return pw


def require_active(user):
    if user["status"] != "active":
        raise ApiError(403, "Hisobingiz admin tasdig'ini kutmoqda")


def user_view(u):
    return {k: u[k] for k in ("id", "role", "name", "phone", "region", "craft", "bio", "company", "status")}


def int_list(text, limit=60):
    out = []
    for part in str(text).split(","):
        part = part.strip()
        if re.fullmatch(r"[0-9]{1,12}", part):
            out.append(int(part))
    return out[:limit]


def save_image(data_url):
    m = re.fullmatch(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", data_url or "")
    if not m:
        raise ApiError(400, "Rasm JPEG formatida bo'lishi kerak")
    try:
        raw = base64.b64decode(m.group(1), validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "Rasm buzilgan")
    if len(raw) > MAX_IMAGE_BYTES or raw[:3] != b"\xff\xd8\xff":
        raise ApiError(400, "Rasm juda katta yoki JPEG emas (eng ko'pi bilan 700 KB)")
    name = secrets.token_hex(16) + ".jpg"
    (db.upload_dir() / name).write_bytes(raw)
    return name


def drop_image(name):
    if name and re.fullmatch(r"[0-9a-f]{32}\.jpg", name):
        try:
            (db.upload_dir() / name).unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- sessiyalar

def create_session(con, user_id):
    token = secrets.token_urlsafe(32)
    th = hashlib.sha256(token.encode()).hexdigest()
    ts = int(time.time())
    con.execute("DELETE FROM sessions WHERE expires_at < ?", (ts,))
    con.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES(?,?,?)",
                (th, user_id, ts + SESSION_SECONDS))
    return token


def user_from_token(con, token):
    if not token:
        return None
    th = hashlib.sha256(token.encode()).hexdigest()
    row = con.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?", (th, int(time.time()))).fetchone()
    if row is None or row["status"] == "blocked":
        return None
    return row


# ---------------------------------------------------------------- autentifikatsiya

@route("GET", r"/api/meta")
def meta(ctx):
    s = db.get_settings(ctx.con)
    return {"categories": CATEGORIES, "regions": REGIONS, "delivery_fee": s["delivery_fee"],
            "ai": {"translate": ai.llm_enabled(), "llm": ai.llm_enabled()}}


@route("GET", r"/api/me")
def me(ctx):
    return {"user": user_view(ctx.user) if ctx.user else None}


@route("POST", r"/api/register")
def register(ctx):
    b, con = ctx.body, ctx.con
    role = b.get("role")
    if role not in ("xaridor", "firma", "hunarmand", "agent"):
        raise ApiError(400, "Rol noto'g'ri tanlangan")
    name = s_field(b, "name", "Ism", 2, 80)
    phone = norm_phone(b.get("phone"))
    pw = password_field(b)
    company = region = craft = bio = None
    agent_id = None
    if role == "firma":
        company = s_field(b, "company", "Firma nomi", 2, 100)
    if role in ("hunarmand", "agent"):
        region = choice_field(b, "region", "Hudud", REGIONS)
    if role == "hunarmand":
        craft = choice_field(b, "craft", "Hunar yo'nalishi", CATEGORIES)
        bio = s_field(b, "bio", "Tavsif", 0, 500, required=False)
        if b.get("agent_phone"):
            ap = norm_phone(b.get("agent_phone"))
            agent = con.execute("SELECT id FROM users WHERE phone=? AND role='agent' AND status='active'",
                                (ap,)).fetchone()
            if not agent:
                raise ApiError(400, "Bunday faol agent topilmadi. Agent bo'lmasa maydonni bo'sh qoldiring")
            agent_id = agent["id"]
    status = "pending" if role in ("hunarmand", "agent") else "active"
    try:
        with db.tx(con):
            cur = con.execute(
                "INSERT INTO users(role, phone, name, pw_hash, region, craft, bio, company, agent_id, status, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (role, phone, name, hash_password(pw), region, craft, bio, company, agent_id, status, db.now()))
            uid = cur.lastrowid
            ctx.set_token = create_session(con, uid)
    except sqlite3.IntegrityError:
        raise ApiError(409, "Bu telefon raqami allaqachon ro'yxatdan o'tgan")
    user = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return 201, {"user": user_view(user)}


@route("POST", r"/api/login")
def login(ctx):
    b, con = ctx.body, ctx.con
    phone = norm_phone(b.get("phone"))
    pw = b.get("password")
    if not isinstance(pw, str) or not pw or len(pw) > 128:
        raise ApiError(400, "Parol kiritilmagan")
    key = "%s|%s" % (ctx.ip, phone)
    if not LIMITER.allowed(key):
        raise ApiError(429, "Juda ko'p xato urinish. 10 daqiqadan keyin qayta urinib ko'ring")
    u = con.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
    ok = verify_password(pw, u["pw_hash"] if u else DUMMY_HASH)
    if not (u and ok):
        LIMITER.fail(key)
        raise ApiError(401, "Telefon raqami yoki parol noto'g'ri")
    if u["status"] == "blocked":
        raise ApiError(403, "Hisob bloklangan. Administrator bilan bog'laning")
    LIMITER.reset(key)
    with db.tx(con):
        ctx.set_token = create_session(con, u["id"])
    return {"user": user_view(u)}


@route("POST", r"/api/logout")
def logout(ctx):
    if ctx.token:
        th = hashlib.sha256(ctx.token.encode()).hexdigest()
        ctx.con.execute("DELETE FROM sessions WHERE token_hash=?", (th,))
    ctx.clear_token = True
    return {"ok": True}


@route("POST", r"/api/me/password", roles="auth")
def change_password(ctx):
    b, u = ctx.body, ctx.user
    if not verify_password(str(b.get("old") or ""), u["pw_hash"]):
        raise ApiError(400, "Joriy parol noto'g'ri")
    new = password_field(b, "new", "Yangi parol")
    with db.tx(ctx.con):
        ctx.con.execute("UPDATE users SET pw_hash=? WHERE id=?", (hash_password(new), u["id"]))
        th = hashlib.sha256((ctx.token or "").encode()).hexdigest()
        ctx.con.execute("DELETE FROM sessions WHERE user_id=? AND token_hash != ?", (u["id"], th))
    return {"ok": True}


# ---------------------------------------------------------------- mahsulotlar

PRODUCT_SELECT = """
SELECT p.id, p.name, p.category, p.description, p.price, p.stock, p.image, p.status, p.maker_id,
       u.name AS maker_name, u.region AS maker_region, u.craft AS maker_craft, u.bio AS maker_bio,
       (SELECT ROUND(AVG(rating), 1) FROM reviews r WHERE r.maker_id = u.id) AS rating,
       (SELECT COUNT(*) FROM reviews r WHERE r.maker_id = u.id) AS rating_n
FROM products p JOIN users u ON u.id = p.maker_id
"""


def prod_view(r):
    return {
        "id": r["id"], "name": r["name"], "category": r["category"], "description": r["description"],
        "price": r["price"], "stock": r["stock"], "image": r["image"], "status": r["status"],
        "maker_id": r["maker_id"], "maker_name": r["maker_name"], "maker_region": r["maker_region"],
        "maker_craft": r["maker_craft"], "rating": r["rating"], "rating_n": r["rating_n"],
    }


@route("GET", r"/api/products")
def list_products(ctx):
    q = ctx.query
    where = ["p.status='active'", "u.status='active'"]
    args = []
    if q.get("cat"):
        where.append("p.category=?")
        args.append(q["cat"])
    if q.get("region"):
        where.append("u.region=?")
        args.append(q["region"])
    if q.get("maker") and re.fullmatch(r"[0-9]{1,12}", q["maker"]):
        where.append("p.maker_id=?")
        args.append(int(q["maker"]))
    if q.get("ids") is not None:
        ids = int_list(q["ids"])
        if not ids:
            return {"products": []}
        where.append("p.id IN (%s)" % ",".join("?" * len(ids)))
        args.extend(ids)
    if q.get("q"):
        term = q["q"].strip().lower()[:60]
        where.append("(instr(lower(p.name), ?) > 0 OR instr(lower(p.description), ?) > 0 OR instr(lower(u.name), ?) > 0)")
        args.extend([term, term, term])
    rows = ctx.con.execute(PRODUCT_SELECT + " WHERE " + " AND ".join(where) + " ORDER BY p.id DESC LIMIT 200", args)
    return {"products": [prod_view(r) for r in rows]}


@route("GET", r"/api/products/([0-9]+)")
def get_product(ctx, pid):
    r = ctx.con.execute(PRODUCT_SELECT + " WHERE p.id=?", (int(pid),)).fetchone()
    if not r:
        raise ApiError(404, "Mahsulot topilmadi")
    public = r["status"] == "active"
    owner = ctx.user is not None and (ctx.user["id"] == r["maker_id"] or ctx.user["role"] == "admin")
    if not public and not owner:
        raise ApiError(404, "Mahsulot topilmadi")
    out = prod_view(r)
    out["maker_bio"] = r["maker_bio"]
    out["reviews"] = [
        {"rating": x["rating"], "comment": x["comment"], "name": x["name"], "created_at": x["created_at"]}
        for x in ctx.con.execute(
            "SELECT r.rating, r.comment, r.created_at, b.name FROM reviews r JOIN users b ON b.id = r.buyer_id "
            "WHERE r.maker_id=? ORDER BY r.created_at DESC LIMIT 5", (r["maker_id"],))]
    return {"product": out}


@route("GET", r"/api/maker/products", roles=("hunarmand",))
def maker_products(ctx):
    rows = ctx.con.execute(PRODUCT_SELECT + " WHERE p.maker_id=? ORDER BY p.id DESC", (ctx.user["id"],))
    return {"products": [prod_view(r) for r in rows]}


@route("POST", r"/api/maker/products", roles=("hunarmand",))
def create_product(ctx):
    require_active(ctx.user)
    b = ctx.body
    name = s_field(b, "name", "Nomi", 2, 100)
    category = choice_field(b, "category", "Turi", CATEGORIES)
    desc = s_field(b, "description", "Tavsif", 0, 1000, required=False)
    price = i_field(b, "price", "Narx", 1000, 100_000_000)
    stock = i_field(b, "stock", "Soni", 0, 100_000)
    image = save_image(b["image"]) if b.get("image") else None
    cur = ctx.con.execute(
        "INSERT INTO products(maker_id, name, category, description, price, stock, image, status, created_at) "
        "VALUES(?,?,?,?,?,?,?,'pending',?)",
        (ctx.user["id"], name, category, desc, price, stock, image, db.now()))
    return 201, {"id": cur.lastrowid}


@route("PATCH", r"/api/maker/products/([0-9]+)", roles=("hunarmand",))
def update_product(ctx, pid):
    require_active(ctx.user)
    b, con = ctx.body, ctx.con
    p = con.execute("SELECT * FROM products WHERE id=? AND maker_id=?", (int(pid), ctx.user["id"])).fetchone()
    if not p:
        raise ApiError(404, "Mahsulot topilmadi")
    sets = {}
    text_changed = False
    if "price" in b:
        sets["price"] = i_field(b, "price", "Narx", 1000, 100_000_000)
    if "stock" in b:
        sets["stock"] = i_field(b, "stock", "Soni", 0, 100_000)
    if "name" in b:
        v = s_field(b, "name", "Nomi", 2, 100)
        if v != p["name"]:
            sets["name"], text_changed = v, True
    if "description" in b:
        v = s_field(b, "description", "Tavsif", 0, 1000, required=False)
        if v != p["description"]:
            sets["description"], text_changed = v, True
    if "category" in b:
        v = choice_field(b, "category", "Turi", CATEGORIES)
        if v != p["category"]:
            sets["category"], text_changed = v, True
    old_image = None
    if b.get("image"):
        sets["image"] = save_image(b["image"])
        old_image = p["image"]
        text_changed = True
    status = p["status"]
    if "visible" in b:
        if status not in ("active", "hidden"):
            raise ApiError(409, "Mahsulot hali tasdiqlanmagan")
        status = "active" if b["visible"] else "hidden"
    if text_changed:
        status = "pending"
    if status != p["status"]:
        sets["status"] = status
    if sets:
        cols = ", ".join("%s=?" % k for k in sets)  # kalitlar yuqorida qat'iy belgilangan
        con.execute("UPDATE products SET %s WHERE id=?" % cols, list(sets.values()) + [p["id"]])
    drop_image(old_image)
    return {"ok": True, "status": status}


# ---------------------------------------------------------------- buyurtmalar

ORDER_SELECT = """
SELECT o.*, b.name AS buyer_name, b.company AS buyer_company, b.phone AS buyer_phone,
       m.name AS maker_name, m.region AS maker_region, a.name AS agent_name
FROM orders o
JOIN users b ON b.id = o.buyer_id
JOIN users m ON m.id = o.maker_id
LEFT JOIN users a ON a.id = o.agent_id
"""


def add_event(con, order_id, status, note, user_id):
    con.execute("INSERT INTO order_events(order_id, status, note, user_id, at) VALUES(?,?,?,?,?)",
                (order_id, status, note, user_id, db.now()))


def money_split(subtotal, settings, has_agent):
    commission = rnd(subtotal * settings["commission_pct"] / 100.0)
    agent_cut = rnd(commission * settings["agent_share_pct"] / 100.0) if has_agent else 0
    return commission, agent_cut, subtotal - commission


def insert_order(con, kind, buyer, maker, lines, address, phone, note, settings, request_id=None):
    """lines: [(product_id yoki None, nomi, narx, soni)]. Tranzaksiya ichida chaqiriladi."""
    subtotal = sum(price * qty for _, _, price, qty in lines)
    commission, agent_cut, maker_net = money_split(subtotal, settings, maker["agent_id"] is not None)
    ts = db.now()
    cur = con.execute(
        "INSERT INTO orders(code, kind, buyer_id, maker_id, agent_id, subtotal, delivery_fee, commission_pct, commission, "
        "agent_share_pct, agent_cut, maker_net, address, phone, note, request_id, created_at, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (secrets.token_hex(6), kind, buyer["id"], maker["id"], maker["agent_id"], subtotal, settings["delivery_fee"],
         settings["commission_pct"], commission, settings["agent_share_pct"], agent_cut, maker_net,
         address, phone, note, request_id, ts, ts))
    oid = cur.lastrowid
    con.execute("UPDATE orders SET code=? WHERE id=?", ("B-%d" % (1000 + oid), oid))
    for pid, name, price, qty in lines:
        if pid is not None:
            r = con.execute("UPDATE products SET stock = stock - ? WHERE id=? AND stock >= ?", (qty, pid, qty))
            if r.rowcount != 1:
                raise ApiError(409, "«%s» omborda yetarli emas" % name)
        con.execute("INSERT INTO order_items(order_id, product_id, name, price, qty) VALUES(?,?,?,?,?)",
                    (oid, pid, name, price, qty))
    add_event(con, oid, "yangi", "Buyurtma yaratildi", buyer["id"])
    return oid


def place_orders(con, buyer, items, address, phone, note):
    if not isinstance(items, list) or not items or len(items) > 40:
        raise ApiError(400, "Savat bo'sh yoki juda katta")
    qty = {}
    for it in items:
        if not isinstance(it, dict):
            raise ApiError(400, "Savat ma'lumoti noto'g'ri")
        pid = i_field(it, "product_id", "Mahsulot", 1, 10 ** 9)
        q = i_field(it, "qty", "Miqdor", 1, 10000)
        qty[pid] = qty.get(pid, 0) + q
    settings = db.get_settings(con)
    groups = {}
    for pid, q in qty.items():
        r = con.execute(PRODUCT_SELECT + " WHERE p.id=? AND p.status='active' AND u.status='active'", (pid,)).fetchone()
        if not r:
            raise ApiError(400, "Savatdagi mahsulotlardan biri endi sotuvda emas. Savatni yangilang")
        if q > r["stock"]:
            raise ApiError(409, "«%s» omborda faqat %d dona bor" % (r["name"], r["stock"]))
        groups.setdefault(r["maker_id"], []).append((pid, r["name"], r["price"], q))
    created = []
    with db.tx(con):
        for maker_id, lines in groups.items():
            maker = con.execute("SELECT * FROM users WHERE id=?", (maker_id,)).fetchone()
            created.append(insert_order(con, "chakana", buyer, maker, lines, address, phone, note, settings))
    return created


def pay_order(con, order_id, buyer):
    with db.tx(con):
        o = con.execute("SELECT * FROM orders WHERE id=? AND buyer_id=?", (order_id, buyer["id"])).fetchone()
        if not o:
            raise ApiError(404, "Buyurtma topilmadi")
        if o["pay_status"] != "unpaid" or o["status"] != "yangi":
            raise ApiError(409, "Bu buyurtma uchun to'lov talab qilinmaydi")
        total = o["subtotal"] + o["delivery_fee"]
        ref = get_provider().charge(total, o["code"])
        con.execute("UPDATE orders SET pay_status='held', pay_ref=?, updated_at=? WHERE id=?", (ref, db.now(), o["id"]))
        con.execute("INSERT INTO ledger(order_id, kind, user_id, amount, status, created_at, paid_at) "
                    "VALUES(?, 'payin', ?, ?, 'paid', ?, ?)", (o["id"], buyer["id"], total, db.now(), db.now()))
        add_event(con, o["id"], "yangi", "To'lov qabul qilindi va platformada saqlanmoqda", buyer["id"])


def allowed_actions(o, viewer, has_review):
    acts = []
    st, ps, role = o["status"], o["pay_status"], viewer["role"]
    if role in BUYER_ROLES and o["buyer_id"] == viewer["id"]:
        if st == "yangi" and ps == "unpaid":
            acts += ["pay", "cancel"]
        elif st == "yangi" and ps == "held":
            acts.append("cancel")
        elif st == "jonatildi":
            acts.append("confirm")
        elif st == "yetkazildi" and not has_review:
            acts.append("review")
    elif role == "hunarmand" and o["maker_id"] == viewer["id"] and ps == "held":
        if st == "yangi":
            acts += ["accept", "reject"]
        elif st == "tayyorlanmoqda":
            acts.append("ship")
    elif role == "admin":
        if st == "jonatildi":
            acts.append("deliver")
        if st in ("yangi", "tayyorlanmoqda", "jonatildi"):
            acts.append("cancel")
    return acts


def restock(con, order_id):
    for it in con.execute("SELECT product_id, qty FROM order_items WHERE order_id=? AND product_id IS NOT NULL", (order_id,)):
        con.execute("UPDATE products SET stock = stock + ? WHERE id=?", (it["qty"], it["product_id"]))


def cancel_order(con, o, note, user_id):
    restock(con, o["id"])
    refund = o["pay_status"] == "held"
    ts = db.now()
    con.execute("UPDATE orders SET status='bekor', pay_status=?, updated_at=? WHERE id=?",
                ("refunded" if refund else o["pay_status"], ts, o["id"]))
    if refund:
        get_provider().refund(o["pay_ref"], o["subtotal"] + o["delivery_fee"])
        con.execute("INSERT INTO ledger(order_id, kind, user_id, amount, status, created_at) "
                    "VALUES(?, 'refund', ?, ?, 'pending', ?)", (o["id"], o["buyer_id"], o["subtotal"] + o["delivery_fee"], ts))
    add_event(con, o["id"], "bekor", note, user_id)


def release_funds(con, o, note, user_id):
    ts = db.now()
    con.execute("UPDATE orders SET status='yetkazildi', pay_status='released', updated_at=? WHERE id=?", (ts, o["id"]))
    con.execute("INSERT INTO ledger(order_id, kind, user_id, amount, status, created_at) "
                "VALUES(?, 'maker_payout', ?, ?, 'pending', ?)", (o["id"], o["maker_id"], o["maker_net"], ts))
    if o["agent_id"] and o["agent_cut"] > 0:
        con.execute("INSERT INTO ledger(order_id, kind, user_id, amount, status, created_at) "
                    "VALUES(?, 'agent_payout', ?, ?, 'pending', ?)", (o["id"], o["agent_id"], o["agent_cut"], ts))
    add_event(con, o["id"], "yetkazildi", note, user_id)


def set_status(con, o, status, note, user_id):
    con.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?", (status, db.now(), o["id"]))
    add_event(con, o["id"], status, note, user_id)


def perform_action(con, order_id, viewer, action):
    with db.tx(con):
        o = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        visible = o and (viewer["role"] == "admin" or o["buyer_id"] == viewer["id"] or o["maker_id"] == viewer["id"])
        if not visible:
            raise ApiError(404, "Buyurtma topilmadi")
        has_review = con.execute("SELECT 1 FROM reviews WHERE order_id=?", (o["id"],)).fetchone() is not None
        if action in ("pay", "review") or action not in allowed_actions(o, viewer, has_review):
            raise ApiError(409, "Bu amalni hozir bajarib bo'lmaydi")
        uid = viewer["id"]
        if action == "accept":
            set_status(con, o, "tayyorlanmoqda", "Hunarmand buyurtmani qabul qildi", uid)
        elif action == "reject":
            cancel_order(con, o, "Hunarmand buyurtmani rad etdi. Pul qaytariladi", uid)
        elif action == "ship":
            set_status(con, o, "jonatildi", "Buyurtma jo'natildi", uid)
        elif action == "confirm":
            release_funds(con, o, "Xaridor qabul qilganini tasdiqladi. Pul hunarmandga o'tkazishga tayyor", uid)
        elif action == "deliver":
            release_funds(con, o, "Administrator yetkazilganini tasdiqladi", uid)
        elif action == "cancel":
            who = "Administrator" if viewer["role"] == "admin" else "Xaridor"
            cancel_order(con, o, "%s buyurtmani bekor qildi" % who, uid)


def build_orders(con, rows, viewer):
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    ph = ",".join("?" * len(ids))
    items, events, reviews = {}, {}, {}
    for it in con.execute("SELECT * FROM order_items WHERE order_id IN (%s) ORDER BY id" % ph, ids):
        items.setdefault(it["order_id"], []).append(
            {"product_id": it["product_id"], "name": it["name"], "price": it["price"], "qty": it["qty"]})
    for ev in con.execute("SELECT * FROM order_events WHERE order_id IN (%s) ORDER BY id" % ph, ids):
        events.setdefault(ev["order_id"], []).append({"status": ev["status"], "note": ev["note"], "at": ev["at"]})
    for rv in con.execute("SELECT * FROM reviews WHERE order_id IN (%s)" % ph, ids):
        reviews[rv["order_id"]] = {"rating": rv["rating"], "comment": rv["comment"]}
    role = viewer["role"]
    out = []
    for r in rows:
        o = {
            "id": r["id"], "code": r["code"], "kind": r["kind"], "status": r["status"], "pay_status": r["pay_status"],
            "created_at": r["created_at"], "updated_at": r["updated_at"], "subtotal": r["subtotal"],
            "maker_name": r["maker_name"], "maker_region": r["maker_region"],
            "items": items.get(r["id"], []), "events": events.get(r["id"], []), "review": reviews.get(r["id"]),
            "actions": allowed_actions(r, viewer, r["id"] in reviews),
        }
        buyer_label = r["buyer_company"] or r["buyer_name"]
        if role in BUYER_ROLES:
            o.update(delivery_fee=r["delivery_fee"], total=r["subtotal"] + r["delivery_fee"],
                     address=r["address"], phone=r["phone"], note=r["note"])
        elif role == "hunarmand":
            o.update(buyer_name=buyer_label, commission=r["commission"], commission_pct=r["commission_pct"],
                     maker_net=r["maker_net"])
            if r["pay_status"] in ("held", "released"):
                o.update(address=r["address"], phone=r["phone"], note=r["note"])
        elif role == "agent":
            o.update(agent_cut=r["agent_cut"])
        else:
            o.update(buyer_name=buyer_label, buyer_phone=r["buyer_phone"], agent_name=r["agent_name"],
                     delivery_fee=r["delivery_fee"], total=r["subtotal"] + r["delivery_fee"],
                     commission=r["commission"], commission_pct=r["commission_pct"], agent_cut=r["agent_cut"],
                     maker_net=r["maker_net"], address=r["address"], phone=r["phone"], note=r["note"])
        out.append(o)
    return out


@route("POST", r"/api/checkout", roles=BUYER_ROLES)
def checkout(ctx):
    b = ctx.body
    address = s_field(b, "address", "Manzil", 5, 300)
    phone = norm_phone(b.get("phone"))
    note = s_field(b, "note", "Izoh", 0, 300, required=False)
    ids = place_orders(ctx.con, ctx.user, b.get("items"), address, phone, note)
    rows = ctx.con.execute(ORDER_SELECT + " WHERE o.id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
    return 201, {"orders": build_orders(ctx.con, rows, ctx.user)}


@route("GET", r"/api/orders", roles="auth")
def list_orders(ctx):
    u = ctx.user
    if u["role"] in BUYER_ROLES:
        where, args = "o.buyer_id=?", [u["id"]]
    elif u["role"] == "hunarmand":
        where, args = "o.maker_id=? AND o.pay_status != 'unpaid'", [u["id"]]
    elif u["role"] == "agent":
        where, args = "o.agent_id=? AND o.pay_status != 'unpaid'", [u["id"]]
    else:
        where, args = "1=1", []
    rows = ctx.con.execute(ORDER_SELECT + " WHERE " + where + " ORDER BY o.id DESC LIMIT 300", args).fetchall()
    return {"orders": build_orders(ctx.con, rows, u)}


@route("POST", r"/api/orders/([0-9]+)/pay", roles=BUYER_ROLES)
def api_pay(ctx, oid):
    pay_order(ctx.con, int(oid), ctx.user)
    return {"ok": True}


@route("POST", r"/api/orders/([0-9]+)/action", roles="auth")
def api_action(ctx, oid):
    action = ctx.body.get("action")
    if not isinstance(action, str):
        raise ApiError(400, "Amal ko'rsatilmagan")
    perform_action(ctx.con, int(oid), ctx.user, action)
    return {"ok": True}


@route("POST", r"/api/orders/([0-9]+)/review", roles=BUYER_ROLES)
def api_review(ctx, oid):
    b, con, u = ctx.body, ctx.con, ctx.user
    rating = i_field(b, "rating", "Baho", 1, 5)
    comment = s_field(b, "comment", "Izoh", 0, 300, required=False)
    with db.tx(con):
        o = con.execute("SELECT * FROM orders WHERE id=? AND buyer_id=?", (int(oid), u["id"])).fetchone()
        if not o:
            raise ApiError(404, "Buyurtma topilmadi")
        if o["status"] != "yetkazildi":
            raise ApiError(409, "Faqat yetkazilgan buyurtmaga baho berish mumkin")
        if con.execute("SELECT 1 FROM reviews WHERE order_id=?", (o["id"],)).fetchone():
            raise ApiError(409, "Bu buyurtmaga baho berilgan")
        con.execute("INSERT INTO reviews(order_id, buyer_id, maker_id, rating, comment, created_at) VALUES(?,?,?,?,?,?)",
                    (o["id"], u["id"], o["maker_id"], rating, comment, db.now()))
    return 201, {"ok": True}


# ---------------------------------------------------------------- ulgurji so'rovlar

def request_view(con, r, viewer):
    out = {"id": r["id"], "category": r["category"], "title": r["title"], "qty": r["qty"], "budget": r["budget"],
           "deadline": r["deadline"], "note": r["note"], "status": r["status"], "created_at": r["created_at"],
           "firm_name": r["company"] or r["firm_name"]}
    if viewer["role"] == "hunarmand":
        mine = con.execute("SELECT * FROM offers WHERE request_id=? AND maker_id=?", (r["id"], viewer["id"])).fetchone()
        out["my_offer"] = None if not mine else {
            "price": mine["price"], "lead_days": mine["lead_days"], "note": mine["note"], "status": mine["status"]}
        out["match"] = r["category"] == viewer["craft"]
    else:
        offers = con.execute(
            "SELECT o.*, u.name AS maker_name, u.region AS maker_region, "
            "(SELECT ROUND(AVG(rating),1) FROM reviews v WHERE v.maker_id=u.id) AS rating "
            "FROM offers o JOIN users u ON u.id=o.maker_id WHERE o.request_id=? ORDER BY o.price", (r["id"],))
        out["offers"] = [{"id": x["id"], "maker_id": x["maker_id"], "maker_name": x["maker_name"],
                          "maker_region": x["maker_region"], "rating": x["rating"], "price": x["price"],
                          "lead_days": x["lead_days"], "note": x["note"], "status": x["status"]} for x in offers]
    return out


REQUEST_SELECT = "SELECT r.*, f.company, f.name AS firm_name FROM requests r JOIN users f ON f.id = r.firm_id"


@route("GET", r"/api/requests", roles=("firma", "hunarmand", "admin"))
def list_requests(ctx):
    u, con = ctx.user, ctx.con
    if u["role"] == "firma":
        rows = con.execute(REQUEST_SELECT + " WHERE r.firm_id=? ORDER BY r.id DESC LIMIT 100", (u["id"],)).fetchall()
    elif u["role"] == "hunarmand":
        rows = con.execute(REQUEST_SELECT + " WHERE r.status='open' ORDER BY r.id DESC LIMIT 100").fetchall()
    else:
        rows = con.execute(REQUEST_SELECT + " ORDER BY r.id DESC LIMIT 100").fetchall()
    data = [request_view(con, r, u) for r in rows]
    if u["role"] == "hunarmand":
        data.sort(key=lambda x: (not x["match"], x["id"] * -1))
    return {"requests": data}


@route("POST", r"/api/requests", roles=("firma",))
def create_request(ctx):
    b = ctx.body
    category = choice_field(b, "category", "Turi", CATEGORIES)
    title = s_field(b, "title", "Nima kerak", 3, 120)
    qty = i_field(b, "qty", "Miqdor", 1, 100_000)
    budget = i_field(b, "budget", "Byudjet", 1000, 100_000_000)
    deadline = s_field(b, "deadline", "Muddat", 0, 10, required=False)
    if deadline and not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", deadline):
        raise ApiError(400, "Muddat sanasi noto'g'ri")
    note = s_field(b, "note", "Izoh", 0, 500, required=False)
    cur = ctx.con.execute(
        "INSERT INTO requests(firm_id, category, title, qty, budget, deadline, note, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (ctx.user["id"], category, title, qty, budget, deadline or None, note, db.now()))
    return 201, {"id": cur.lastrowid}


@route("POST", r"/api/requests/([0-9]+)/offers", roles=("hunarmand",))
def create_offer(ctx, rid):
    require_active(ctx.user)
    b, con = ctx.body, ctx.con
    price = i_field(b, "price", "Narx (bir dona)", 1000, 100_000_000)
    lead = i_field(b, "lead_days", "Tayyorlash muddati (kun)", 1, 365)
    note = s_field(b, "note", "Izoh", 0, 300, required=False)
    with db.tx(con):
        r = con.execute("SELECT * FROM requests WHERE id=?", (int(rid),)).fetchone()
        if not r or r["status"] != "open":
            raise ApiError(404, "So'rov topilmadi yoki yopilgan")
        try:
            con.execute("INSERT INTO offers(request_id, maker_id, price, lead_days, note, created_at) VALUES(?,?,?,?,?,?)",
                        (r["id"], ctx.user["id"], price, lead, note, db.now()))
        except sqlite3.IntegrityError:
            raise ApiError(409, "Siz bu so'rovga taklif yuborgansiz")
    return 201, {"ok": True}


@route("POST", r"/api/requests/([0-9]+)/accept", roles=("firma",))
def accept_offer(ctx, rid):
    b, con, u = ctx.body, ctx.con, ctx.user
    offer_id = i_field(b, "offer_id", "Taklif", 1, 10 ** 9)
    address = s_field(b, "address", "Yetkazish manzili", 5, 300)
    phone = norm_phone(b.get("phone"))
    settings = db.get_settings(con)
    with db.tx(con):
        r = con.execute("SELECT * FROM requests WHERE id=? AND firm_id=?", (int(rid), u["id"])).fetchone()
        if not r or r["status"] != "open":
            raise ApiError(404, "So'rov topilmadi yoki yopilgan")
        of = con.execute("SELECT * FROM offers WHERE id=? AND request_id=? AND status='sent'", (offer_id, r["id"])).fetchone()
        if not of:
            raise ApiError(404, "Taklif topilmadi")
        maker = con.execute("SELECT * FROM users WHERE id=? AND status='active'", (of["maker_id"],)).fetchone()
        if not maker:
            raise ApiError(409, "Hunarmand hozir faol emas")
        oid = insert_order(con, "ulgurji", u, maker, [(None, r["title"], of["price"], r["qty"])],
                           address, phone, "Ulgurji so'rov #%d" % r["id"], settings, request_id=r["id"])
        con.execute("UPDATE offers SET status = CASE WHEN id=? THEN 'accepted' ELSE 'rejected' END WHERE request_id=?",
                    (of["id"], r["id"]))
        con.execute("UPDATE requests SET status='closed' WHERE id=?", (r["id"],))
    return 201, {"order_id": oid}


@route("POST", r"/api/requests/([0-9]+)/cancel", roles=("firma",))
def cancel_request(ctx, rid):
    con, u = ctx.con, ctx.user
    with db.tx(con):
        r = con.execute("SELECT * FROM requests WHERE id=? AND firm_id=?", (int(rid), u["id"])).fetchone()
        if not r or r["status"] != "open":
            raise ApiError(404, "So'rov topilmadi yoki yopilgan")
        con.execute("UPDATE requests SET status='cancelled' WHERE id=?", (r["id"],))
        con.execute("UPDATE offers SET status='rejected' WHERE request_id=? AND status='sent'", (r["id"],))
    return {"ok": True}


# ---------------------------------------------------------------- hunarmand paneli

def sum1(con, sql, args=()):
    row = con.execute(sql, args).fetchone()
    return row[0] or 0


@route("GET", r"/api/maker/overview", roles=("hunarmand",))
def maker_overview(ctx):
    con, uid = ctx.con, ctx.user["id"]
    s = db.get_settings(con)
    return {
        "status": ctx.user["status"],
        "commission_pct": s["commission_pct"],
        "sales": sum1(con, "SELECT SUM(subtotal) FROM orders WHERE maker_id=? AND pay_status='released'", (uid,)),
        "escrow": sum1(con, "SELECT SUM(maker_net) FROM orders WHERE maker_id=? AND pay_status='held'", (uid,)),
        "payout_pending": sum1(con, "SELECT SUM(amount) FROM ledger WHERE user_id=? AND kind='maker_payout' AND status='pending'", (uid,)),
        "payout_paid": sum1(con, "SELECT SUM(amount) FROM ledger WHERE user_id=? AND kind='maker_payout' AND status='paid'", (uid,)),
        "new_orders": sum1(con, "SELECT COUNT(*) FROM orders WHERE maker_id=? AND pay_status='held' AND status='yangi'", (uid,)),
        "rating": con.execute("SELECT ROUND(AVG(rating),1) AS a, COUNT(*) AS n FROM reviews WHERE maker_id=?", (uid,)).fetchone()["a"],
    }


# ---------------------------------------------------------------- agent

@route("GET", r"/api/agent/overview", roles=("agent",))
def agent_overview(ctx):
    con, uid = ctx.con, ctx.user["id"]
    makers = []
    for m in con.execute("SELECT * FROM users WHERE agent_id=? AND role='hunarmand' ORDER BY id DESC", (uid,)):
        makers.append({
            "id": m["id"], "name": m["name"], "craft": m["craft"], "region": m["region"], "status": m["status"],
            "orders": sum1(con, "SELECT COUNT(*) FROM orders WHERE maker_id=? AND pay_status IN ('held','released')", (m["id"],)),
            "sales": sum1(con, "SELECT SUM(subtotal) FROM orders WHERE maker_id=? AND pay_status='released'", (m["id"],)),
            "cut": sum1(con, "SELECT SUM(agent_cut) FROM orders WHERE maker_id=? AND agent_id=? AND pay_status='released'", (m["id"], uid)),
        })
    s = db.get_settings(con)
    return {
        "status": ctx.user["status"], "agent_share_pct": s["agent_share_pct"], "makers": makers,
        "earned": sum1(con, "SELECT SUM(agent_cut) FROM orders WHERE agent_id=? AND pay_status='released'", (uid,)),
        "expected": sum1(con, "SELECT SUM(agent_cut) FROM orders WHERE agent_id=? AND pay_status='held'", (uid,)),
        "paid": sum1(con, "SELECT SUM(amount) FROM ledger WHERE user_id=? AND kind='agent_payout' AND status='paid'", (uid,)),
    }


@route("POST", r"/api/agent/makers", roles=("agent",))
def agent_add_maker(ctx):
    require_active(ctx.user)
    b = ctx.body
    name = s_field(b, "name", "Usta ismi", 2, 80)
    phone = norm_phone(b.get("phone"))
    pw = password_field(b, "password", "Vaqtinchalik parol")
    region = choice_field(b, "region", "Hudud", REGIONS)
    craft = choice_field(b, "craft", "Hunar yo'nalishi", CATEGORIES)
    bio = s_field(b, "bio", "Tavsif", 0, 500, required=False)
    try:
        cur = ctx.con.execute(
            "INSERT INTO users(role, phone, name, pw_hash, region, craft, bio, agent_id, status, created_at) "
            "VALUES('hunarmand',?,?,?,?,?,?,?,'pending',?)",
            (phone, name, hash_password(pw), region, craft, bio, ctx.user["id"], db.now()))
    except sqlite3.IntegrityError:
        raise ApiError(409, "Bu telefon raqami allaqachon ro'yxatdan o'tgan")
    return 201, {"id": cur.lastrowid}


# ---------------------------------------------------------------- admin

@route("GET", r"/api/admin/overview", roles=("admin",))
def admin_overview(ctx):
    con = ctx.con
    paid = "pay_status IN ('held','released')"
    users = {}
    for r in con.execute("SELECT role, status, COUNT(*) AS n FROM users GROUP BY role, status"):
        users.setdefault(r["role"], {})[r["status"]] = r["n"]
    commission = sum1(con, "SELECT SUM(commission) FROM orders WHERE pay_status='released'")
    agent_cut = sum1(con, "SELECT SUM(agent_cut) FROM orders WHERE pay_status='released'")
    return {
        "gmv": sum1(con, "SELECT SUM(subtotal) FROM orders WHERE " + paid),
        "orders": sum1(con, "SELECT COUNT(*) FROM orders WHERE " + paid),
        "delivered": sum1(con, "SELECT COUNT(*) FROM orders WHERE status='yetkazildi'"),
        "commission": commission, "agent_cut": agent_cut, "platform_net": commission - agent_cut,
        "escrow": sum1(con, "SELECT SUM(subtotal + delivery_fee) FROM orders WHERE pay_status='held'"),
        "delivery_fees": sum1(con, "SELECT SUM(delivery_fee) FROM orders WHERE " + paid),
        "payouts_pending": sum1(con, "SELECT SUM(amount) FROM ledger WHERE kind IN ('maker_payout','agent_payout') AND status='pending'"),
        "refunds_pending": sum1(con, "SELECT SUM(amount) FROM ledger WHERE kind='refund' AND status='pending'"),
        "queue": sum1(con, "SELECT COUNT(*) FROM users WHERE status='pending'") + sum1(con, "SELECT COUNT(*) FROM products WHERE status='pending'"),
        "users": users,
    }


@route("GET", r"/api/admin/queue", roles=("admin",))
def admin_queue(ctx):
    con = ctx.con
    users = [{"id": u["id"], "role": u["role"], "name": u["name"], "phone": u["phone"], "region": u["region"],
              "craft": u["craft"], "bio": u["bio"], "agent_name": u["agent_name"], "created_at": u["created_at"]}
             for u in con.execute(
                 "SELECT u.*, a.name AS agent_name FROM users u LEFT JOIN users a ON a.id=u.agent_id "
                 "WHERE u.status='pending' ORDER BY u.id")]
    products = [{"id": p["id"], "name": p["name"], "category": p["category"], "description": p["description"],
                 "price": p["price"], "stock": p["stock"], "image": p["image"], "maker_name": p["maker_name"],
                 "maker_status": p["maker_status"]}
                for p in con.execute(
                    "SELECT p.*, u.name AS maker_name, u.status AS maker_status FROM products p "
                    "JOIN users u ON u.id=p.maker_id WHERE p.status='pending' ORDER BY p.id")]
    return {"users": users, "products": products}


@route("POST", r"/api/admin/review", roles=("admin",))
def admin_review(ctx):
    b, con = ctx.body, ctx.con
    kind = b.get("type")
    decision = b.get("decision")
    eid = i_field(b, "id", "ID", 1, 10 ** 9)
    if kind not in ("user", "product") or decision not in ("approve", "reject"):
        raise ApiError(400, "So'rov noto'g'ri")
    with db.tx(con):
        if kind == "user":
            r = con.execute("UPDATE users SET status=? WHERE id=? AND status='pending'",
                            ("active" if decision == "approve" else "blocked", eid))
        else:
            r = con.execute("UPDATE products SET status=? WHERE id=? AND status='pending'",
                            ("active" if decision == "approve" else "rejected", eid))
        if r.rowcount != 1:
            raise ApiError(404, "Kutilayotgan yozuv topilmadi")
    return {"ok": True}


@route("GET", r"/api/admin/settings", roles=("admin",))
def admin_get_settings(ctx):
    return db.get_settings(ctx.con)


@route("PUT", r"/api/admin/settings", roles=("admin",))
def admin_put_settings(ctx):
    b = ctx.body
    c = f_field(b, "commission_pct", "Komissiya (%)", 0, 30)
    a = f_field(b, "agent_share_pct", "Agent ulushi (%)", 0, 100)
    d = i_field(b, "delivery_fee", "Yetkazish haqi", 0, 500_000)
    with db.tx(ctx.con):
        db.set_setting(ctx.con, "commission_pct", c)
        db.set_setting(ctx.con, "agent_share_pct", a)
        db.set_setting(ctx.con, "delivery_fee", d)
    return db.get_settings(ctx.con)


@route("GET", r"/api/admin/ledger", roles=("admin",))
def admin_ledger(ctx):
    status = ctx.query.get("status")
    where = "l.kind != 'payin'"
    args = []
    if status in ("pending", "paid"):
        where += " AND l.status=?"
        args.append(status)
    rows = ctx.con.execute(
        "SELECT l.*, u.name, u.phone, u.role, o.code FROM ledger l JOIN users u ON u.id=l.user_id "
        "JOIN orders o ON o.id=l.order_id WHERE " + where + " ORDER BY l.status DESC, l.id DESC LIMIT 300", args)
    return {"ledger": [{"id": r["id"], "kind": r["kind"], "amount": r["amount"], "status": r["status"],
                        "created_at": r["created_at"], "paid_at": r["paid_at"], "name": r["name"],
                        "phone": r["phone"], "role": r["role"], "code": r["code"]} for r in rows]}


@route("POST", r"/api/admin/ledger/([0-9]+)/paid", roles=("admin",))
def admin_ledger_paid(ctx, lid):
    r = ctx.con.execute("UPDATE ledger SET status='paid', paid_at=? WHERE id=? AND status='pending' AND kind != 'payin'",
                        (db.now(), int(lid)))
    if r.rowcount != 1:
        raise ApiError(404, "Kutilayotgan to'lov topilmadi")
    return {"ok": True}


@route("GET", r"/api/admin/users", roles=("admin",))
def admin_users(ctx):
    role = ctx.query.get("role")
    where, args = "1=1", []
    if role in ("xaridor", "hunarmand", "firma", "agent", "admin"):
        where, args = "u.role=?", [role]
    rows = ctx.con.execute(
        "SELECT u.*, a.name AS agent_name FROM users u LEFT JOIN users a ON a.id=u.agent_id WHERE " + where +
        " ORDER BY u.id DESC LIMIT 300", args)
    return {"users": [dict(user_view(u), agent_name=u["agent_name"], created_at=u["created_at"]) for u in rows]}


@route("POST", r"/api/admin/users/([0-9]+)/status", roles=("admin",))
def admin_user_status(ctx, uid):
    status = ctx.body.get("status")
    if status not in ("active", "blocked"):
        raise ApiError(400, "Holat noto'g'ri")
    uid = int(uid)
    if uid == ctx.user["id"]:
        raise ApiError(409, "O'zingizning hisobingizni o'zgartira olmaysiz")
    with db.tx(ctx.con):
        r = ctx.con.execute("UPDATE users SET status=? WHERE id=? AND role != 'admin'", (status, uid))
        if r.rowcount != 1:
            raise ApiError(404, "Foydalanuvchi topilmadi")
        if status == "blocked":
            ctx.con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    return {"ok": True}


# ---------------------------------------------------------------- sun'iy intellekt (tavsiya beradi, qaror insonniki)

@route("GET", r"/api/requests/([0-9]+)/matches", roles=("firma", "admin"))
def ai_matches(ctx, rid):
    r = ctx.con.execute("SELECT * FROM requests WHERE id=?", (int(rid),)).fetchone()
    if not r or (ctx.user["role"] == "firma" and r["firm_id"] != ctx.user["id"]):
        raise ApiError(404, "So'rov topilmadi")
    return {"matches": ai.match_makers(ctx.con, r),
            "note": "Tavsiya platforma ma'lumotidan hisoblangan. Ustani tanlash sizning qaroringiz."}


@route("GET", r"/api/ai/price", roles=("hunarmand", "admin"))
def ai_price(ctx):
    cat = ctx.query.get("category", "")
    if cat not in CATEGORIES:
        raise ApiError(400, "Turi noto'g'ri")
    return ai.price_advice(ctx.con, cat)


@route("GET", r"/api/ai/demand", roles=("hunarmand", "admin"))
def ai_demand(ctx):
    return ai.demand_by_category(ctx.con)


@route("POST", r"/api/ai/describe", roles=("hunarmand",))
def ai_describe(ctx):
    require_active(ctx.user)
    b = ctx.body
    name = s_field(b, "name", "Nomi", 2, 100)
    category = choice_field(b, "category", "Turi", CATEGORIES)
    notes = s_field(b, "notes", "Qaydlar", 0, 500, required=False)
    return ai.describe_product(name, category, notes, ctx.user["id"])


@route("POST", r"/api/ai/translate", roles="auth")
def ai_translate(ctx):
    text = s_field(ctx.body, "text", "Matn", 1, 1000)
    target = choice_field(ctx.body, "target", "Til", list(ai.LANGS))
    out, state = ai.translate(text, target, ctx.user["id"])
    if state == "disabled":
        raise ApiError(503, "Tarjimon sozlanmagan (HB_AI_KEY kerak)")
    if state == "limit":
        raise ApiError(429, "Tarjima limiti tugadi, keyinroq urinib ko'ring")
    if not out:
        raise ApiError(502, "Tarjima olinmadi, qayta urinib ko'ring")
    return {"text": out, "target": target, "note": "Mashina tarjimasi: muhim matnni odam tekshirsin."}
