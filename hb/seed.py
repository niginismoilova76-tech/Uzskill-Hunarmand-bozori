"""Taqdimot uchun namunaviy ma'lumotlar (faqat `--demo` bilan ishga tushirilganda)."""
import secrets
import shutil
from pathlib import Path

from . import api, db
from .security import hash_password

DEMO_PASSWORD = "demo12345"


def seed_demo(con):
    if con.execute("SELECT COUNT(*) FROM users WHERE role != 'admin'").fetchone()[0] > 0:
        return False
    pw = hash_password(DEMO_PASSWORD)
    ts = db.now()

    def add_user(role, phone, name, status="active", **kw):
        cur = con.execute(
            "INSERT INTO users(role, phone, name, pw_hash, region, craft, bio, company, agent_id, status, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (role, phone, name, pw, kw.get("region"), kw.get("craft"), kw.get("bio"), kw.get("company"),
             kw.get("agent_id"), status, ts))
        return con.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()

    dilshod = add_user("agent", "998901110001", "Dilshod (Buxoro)", region="Buxoro")
    nargiza = add_user("agent", "998901110002", "Nargiza (Samarqand)", region="Samarqand")
    zarifa = add_user("hunarmand", "998902220001", "Zarifa opa", region="Buxoro", craft="Zardo'zlik",
                      bio="Buxoro zardo'zligi, 20 yillik tajriba. Uyda ishlayman.", agent_id=dilshod["id"])
    rustam = add_user("hunarmand", "998902220002", "Rustam usta", region="Farg'ona", craft="Kulolchilik",
                      bio="Rishton kulolchiligi, oilaviy ustaxona.", agent_id=dilshod["id"])
    shahlo = add_user("hunarmand", "998902220003", "Shahlo", region="Samarqand", craft="Gilam va to'qimachilik",
                      bio="Qo'lda to'qilgan ipak va suzani.", agent_id=nargiza["id"])
    xiva = add_user("hunarmand", "998902220004", "Ota-Bola ustaxonasi", region="Xorazm", craft="Yog'och o'ymakorligi",
                    bio="Xiva yog'och o'ymakorligi.", agent_id=nargiza["id"])
    add_user("hunarmand", "998902220005", "Gulnora", status="pending", region="Buxoro", craft="Kashtachilik va tikuv",
             bio="Kashta va do'ppi tikaman. Hozir ro'yxatdan o'tdim.", agent_id=dilshod["id"])
    malika = add_user("xaridor", "998903330001", "Malika")
    jasur = add_user("xaridor", "998903330002", "Jasur")
    firm = add_user("firma", "998904440001", "Anvar Qodirov", company="Silk Road Interiors")

    def demo_image(slug):
        """hb/demo_images/<slug>.jpg ni yuklamalar papkasiga nusxalaydi (chizilgan namunaviy rasm)."""
        src = Path(__file__).parent / "demo_images" / (slug + ".jpg")
        if not slug or not src.exists():
            return None
        name = secrets.token_hex(16) + ".jpg"
        shutil.copyfile(str(src), str(db.upload_dir() / name))
        return name

    def add_product(maker, name, cat, price, stock, desc, status="active", image=None):
        cur = con.execute(
            "INSERT INTO products(maker_id, name, category, description, price, stock, image, status, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)", (maker["id"], name, cat, desc, price, stock, demo_image(image), status, ts))
        return cur.lastrowid

    p_sumka = add_product(zarifa, "Zardo'z sumka", "Zardo'zlik", 480000, 6, "Qo'lda zardo'zlik bilan bezatilgan, baxmal asos.", image="sumka")
    p_doppi = add_product(zarifa, "Zarbop do'ppi", "Zardo'zlik", 260000, 14, "Buxoro zarbop do'ppisi, o'lchami 56–58.", image="doppi")
    p_lagan = add_product(rustam, "Rishton lagan (35 sm)", "Kulolchilik", 340000, 9, "Rishton sirli sopoli, qo'lda bo'yalgan.", image="lagan")
    add_product(rustam, "Choynak to'plami", "Kulolchilik", 420000, 5, "Choynak va 6 ta piyola.", image="choynak")
    add_product(shahlo, "Suzani (150×200)", "Gilam va to'qimachilik", 1250000, 3, "Ipak ipda kashta qilingan suzani.", image="suzani")
    p_romol = add_product(shahlo, "Ipak ro'mol", "Gilam va to'qimachilik", 310000, 11, "Tabiiy ipak, qo'lda bo'yalgan.", image="romol")
    add_product(xiva, "O'yma Qur'on rahlasi", "Yog'och o'ymakorligi", 380000, 7, "Yong'oq daraxtidan, qo'lda o'yilgan.", image="rahla")
    p_sandiq = add_product(xiva, "Naqshli sandiq", "Yog'och o'ymakorligi", 950000, 2, "Xiva naqshlari bilan, o'lchami 60×35.", image="sandiq")
    add_product(shahlo, "Kichik suzani", "Gilam va to'qimachilik", 640000, 4, "Devor uchun kichik suzani.", status="pending", image="suzani_kichik")

    def run(order_id, user, action):
        api.perform_action(con, order_id, user, action)

    def retail(buyer, lines, address, phone):
        ids = api.place_orders(con, buyer, [{"product_id": pid, "qty": q} for pid, q in lines], address, phone, "")
        for oid in ids:
            api.pay_order(con, oid, buyer)
        return ids

    def review(order_id, buyer, rating, comment):
        row = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        con.execute("INSERT INTO reviews(order_id, buyer_id, maker_id, rating, comment, created_at) VALUES(?,?,?,?,?,?)",
                    (order_id, buyer["id"], row["maker_id"], rating, comment, db.now()))

    # 1) to'liq yakunlangan buyurtmalar
    o1 = retail(malika, [(p_doppi, 2)], "Buxoro sh., Mustaqillik ko'chasi 12", "998903330001")[0]
    run(o1, zarifa, "accept"), run(o1, zarifa, "ship"), run(o1, malika, "confirm")
    review(o1, malika, 5, "Juda chiroyli, aytilgan muddatda yetib keldi.")
    o2 = retail(jasur, [(p_lagan, 1)], "Toshkent sh., Chilonzor 9-kvartal 14", "998903330002")[0]
    run(o2, rustam, "accept"), run(o2, rustam, "ship"), run(o2, jasur, "confirm")
    review(o2, jasur, 4, "Sifati yaxshi, qadoqlash biroz sodda.")
    # 2) yo'lda va yangi buyurtmalar
    o3 = retail(malika, [(p_romol, 3)], "Buxoro sh., Mustaqillik ko'chasi 12", "998903330001")[0]
    run(o3, shahlo, "accept"), run(o3, shahlo, "ship")
    retail(jasur, [(p_sandiq, 1)], "Toshkent sh., Chilonzor 9-kvartal 14", "998903330002")
    # 3) ulgurji: yopilgan so'rov va yakunlangan buyurtma
    settings = db.get_settings(con)
    with db.tx(con):
        rid = con.execute(
            "INSERT INTO requests(firm_id, category, title, qty, budget, note, status, created_at) "
            "VALUES(?,?,?,?,?,?, 'closed', ?)",
            (firm["id"], "Zardo'zlik", "Zardo'z sumka (sovg'a uchun)", 20, 450000, "Konferensiya sovg'alari", db.now())).lastrowid
        con.execute("INSERT INTO offers(request_id, maker_id, price, lead_days, note, status, created_at) "
                    "VALUES(?,?,?,?,?, 'accepted', ?)", (rid, zarifa["id"], 430000, 14, "", db.now()))
        wo = api.insert_order(con, "ulgurji", firm, zarifa, [(None, "Zardo'z sumka (sovg'a uchun)", 430000, 20)],
                              "Toshkent sh., Amir Temur ko'chasi 7", "998904440001", "Ulgurji so'rov #%d" % rid,
                              settings, request_id=rid)
    api.pay_order(con, wo, firm)
    run(wo, zarifa, "accept"), run(wo, zarifa, "ship"), run(wo, firm, "confirm")
    # 4) ochiq so'rov (taklif kutilmoqda va bitta taklif bor)
    with db.tx(con):
        rid2 = con.execute(
            "INSERT INTO requests(firm_id, category, title, qty, budget, note, created_at) VALUES(?,?,?,?,?,?,?)",
            (firm["id"], "Kulolchilik", "Mehmonxona uchun lagan", 60, 300000,
             "Mehmonxona uchun, 3 hafta ichida", db.now())).lastrowid
        con.execute("INSERT INTO offers(request_id, maker_id, price, lead_days, note, created_at) VALUES(?,?,?,?,?,?)",
                    (rid2, rustam["id"], 285000, 21, "Rishton naqshi, sirlangan", db.now()))
    # Zarifa opaning bitta to'lovi o'tkazilgan deb belgilanadi
    con.execute("UPDATE ledger SET status='paid', paid_at=? WHERE kind='maker_payout' AND user_id=? AND id=("
                "SELECT MIN(id) FROM ledger WHERE kind='maker_payout' AND user_id=?)",
                (db.now(), zarifa["id"], zarifa["id"]))
    return True
