"""SQLite: sxema, ulanish, sozlamalar, boshlang'ich admin."""
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .security import hash_password

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SETTINGS = {
    "commission_pct": "15",      # platforma komissiyasi, tovar summasidan %
    "agent_share_pct": "20",     # agent ulushi, komissiyadan %
    "delivery_fee": "35000",     # har bir buyurtma uchun yetkazish haqi, so'm
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  role TEXT NOT NULL CHECK(role IN ('xaridor','hunarmand','firma','agent','admin')),
  phone TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  pw_hash TEXT NOT NULL,
  region TEXT, craft TEXT, bio TEXT, company TEXT,
  agent_id INTEGER REFERENCES users(id),
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','pending','blocked')),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS products(
  id INTEGER PRIMARY KEY,
  maker_id INTEGER NOT NULL REFERENCES users(id),
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  price INTEGER NOT NULL CHECK(price > 0),
  stock INTEGER NOT NULL CHECK(stock >= 0),
  image TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','active','hidden','rejected')),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests(
  id INTEGER PRIMARY KEY,
  firm_id INTEGER NOT NULL REFERENCES users(id),
  category TEXT NOT NULL,
  title TEXT NOT NULL,
  qty INTEGER NOT NULL CHECK(qty > 0),
  budget INTEGER NOT NULL CHECK(budget > 0),
  deadline TEXT,
  note TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','closed','cancelled')),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offers(
  id INTEGER PRIMARY KEY,
  request_id INTEGER NOT NULL REFERENCES requests(id),
  maker_id INTEGER NOT NULL REFERENCES users(id),
  price INTEGER NOT NULL CHECK(price > 0),
  lead_days INTEGER NOT NULL CHECK(lead_days > 0),
  note TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'sent' CHECK(status IN ('sent','accepted','rejected')),
  created_at TEXT NOT NULL,
  UNIQUE(request_id, maker_id)
);
CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK(kind IN ('chakana','ulgurji')),
  buyer_id INTEGER NOT NULL REFERENCES users(id),
  maker_id INTEGER NOT NULL REFERENCES users(id),
  agent_id INTEGER REFERENCES users(id),
  status TEXT NOT NULL DEFAULT 'yangi'
    CHECK(status IN ('yangi','tayyorlanmoqda','jonatildi','yetkazildi','bekor')),
  pay_status TEXT NOT NULL DEFAULT 'unpaid'
    CHECK(pay_status IN ('unpaid','held','released','refunded')),
  pay_ref TEXT,
  subtotal INTEGER NOT NULL,
  delivery_fee INTEGER NOT NULL,
  commission_pct REAL NOT NULL,
  commission INTEGER NOT NULL,
  agent_share_pct REAL NOT NULL,
  agent_cut INTEGER NOT NULL,
  maker_net INTEGER NOT NULL,
  address TEXT NOT NULL,
  phone TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  request_id INTEGER REFERENCES requests(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_items(
  id INTEGER PRIMARY KEY,
  order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  product_id INTEGER REFERENCES products(id),
  name TEXT NOT NULL,
  price INTEGER NOT NULL,
  qty INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS order_events(
  id INTEGER PRIMARY KEY,
  order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  note TEXT NOT NULL,
  user_id INTEGER REFERENCES users(id),
  at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews(
  order_id INTEGER PRIMARY KEY REFERENCES orders(id),
  buyer_id INTEGER NOT NULL REFERENCES users(id),
  maker_id INTEGER NOT NULL REFERENCES users(id),
  rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
  comment TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY,
  order_id INTEGER NOT NULL REFERENCES orders(id),
  kind TEXT NOT NULL CHECK(kind IN ('payin','maker_payout','agent_payout','refund')),
  user_id INTEGER NOT NULL REFERENCES users(id),
  amount INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','paid')),
  created_at TEXT NOT NULL,
  paid_at TEXT
);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_products_status ON products(status, category);
CREATE INDEX IF NOT EXISTS idx_orders_buyer ON orders(buyer_id);
CREATE INDEX IF NOT EXISTS idx_orders_maker ON orders(maker_id);
CREATE INDEX IF NOT EXISTS idx_orders_agent ON orders(agent_id);
CREATE INDEX IF NOT EXISTS idx_ledger_user ON ledger(user_id, kind, status);
"""


def data_dir():
    d = Path(os.environ.get("HB_DATA") or (ROOT / "data"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def upload_dir():
    d = data_dir() / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect():
    con = sqlite3.connect(str(data_dir() / "hunarbozori.db"), timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


@contextmanager
def tx(con):
    """Yozuv tranzaksiyasi: xatoda hammasi bekor qilinadi."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def get_settings(con):
    rows = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM settings")}
    merged = dict(DEFAULT_SETTINGS)
    merged.update(rows)
    return {
        "commission_pct": float(merged["commission_pct"]),
        "agent_share_pct": float(merged["agent_share_pct"]),
        "delivery_fee": int(float(merged["delivery_fee"])),
    }


def set_setting(con, key, value):
    con.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def init(demo=False):
    """Sxemani yaratadi, admin yo'q bo'lsa yaratadi. (admin_phone, parol yoki None) qaytaradi."""
    con = connect()
    try:
        con.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v))
        created = None
        if not con.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            phone = os.environ.get("HB_ADMIN_PHONE") or "998900000000"
            password = os.environ.get("HB_ADMIN_PASSWORD")
            generated = False
            if not password:
                if demo:
                    password = "demo12345"
                else:
                    password = secrets.token_urlsafe(9)
                    generated = True
            con.execute(
                "INSERT INTO users(role, phone, name, pw_hash, status, created_at) "
                "VALUES('admin', ?, 'Administrator', ?, 'active', ?)",
                (phone, hash_password(password), now()),
            )
            created = (phone, password if (generated or demo) else None)
        if demo:
            from .seed import seed_demo
            seed_demo(con)
        return created
    finally:
        con.close()
