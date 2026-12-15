# Hunar Bozori MVP

Python 3.9+ standart kutubxonasi bilan ishlaydi (hech narsa o'rnatish shart emas). Baza: SQLite (`data/hunarbozori.db`).

## Ishga tushirish (PowerShell)

```powershell
python server.py --demo      # namunaviy ma'lumotlar bilan (taqdimot uchun)
python server.py             # toza baza, admin paroli konsolda bir marta ko'rsatiladi
python server.py --host 0.0.0.0 --port 8000   # boshqa qurilmalar ham ochsin
```

Brauzerda: http://localhost:8000

Demo hisoblar (parol hammasida `demo12345`):

| Rol | Telefon |
|---|---|
| Admin | 998900000000 |
| Agent | 998901110001 |
| Hunarmand | 998902220001 (Zarifa opa), 998902220004 (Xiva ustaxonasi) |
| Xaridor | 998903330001 |
| Firma | 998904440001 |

Demo bazani tozalash: `data` papkasini o'chirib, qayta ishga tushiring.

## Nima ishlaydi

- Ro'yxatdan o'tish va kirish (telefon + parol, scrypt xesh, HttpOnly sessiya cookie, kirish urinishlari cheklangan).
- Hunarmand/agent hisobi admin tasdig'idan keyin faollashadi. Mahsulot ham moderatsiyadan o'tadi.
- Katalog, qidiruv, filtr, savat, buyurtma (har bir hunarmandga alohida), rasm yuklash.
- Escrow: to'lov platformada ushlab turiladi, xaridor "Qabul qildim" desa hunarmand va agent ulushi to'lov ro'yxatiga tushadi. Bekor qilinsa pul qaytarish yozuvi yaratiladi, ombor tiklanadi.
- Ulgurji so'rov: firma so'rov yuboradi, hunarmandlar taklif beradi, firma tanlaydi, ulgurji buyurtma yaratiladi.
- Baholash (1–5), hunarmand paneli, agent paneli (jalb qilingan ustalar va ulush), admin paneli (statistika, moderatsiya, buyurtmalar, to'lovlar, foydalanuvchilar, stavkalar).
- Stavkalar admin paneldan o'zgaradi: komissiya 15%, agent ulushi 20% (komissiyadan), yetkazish 35 000 so'm. Stavka buyurtma yaratilganda buyurtmada qotiriladi.

## AI funksiyalari (slayd 10, `hb/ai.py`)

AI faqat tavsiya beradi, hech narsani o'zi o'zgartirmaydi. Qaror doim odamniki.

| Funksiya | Qayerda | Kalit kerakmi |
|---|---|---|
| Aqlli moslashtirish | Firma, "Ulgurji so'rovlar": "AI: mos ustalar" | Yo'q (yo'nalish, katalog, narx, reyting, tajriba bo'yicha ball, sababi yozib ko'rsatiladi) |
| Narx va talab maslahati | Hunarmand paneli va Admin | Yo'q (platforma ma'lumotidan; faol mahsulot yoki sotuv kam bo'lsa raqam bermaydi) |
| Mahsulot yordamchisi | Hunarmand, yangi mahsulot: "AI: tavsif yozib ber" | Yo'q: shablon va kalit so'zdan tur topadi. Kalit bo'lsa til modeli yozadi |
| Tarjimon (UZ/RU/EN) | Mahsulot sahifasida | Ha, kalitsiz o'chiq turadi |

Til modelini yoqish (PowerShell):

```powershell
$env:HB_AI_KEY = "sk-ant-..."        # Anthropic API kaliti
$env:HB_AI_MODEL = "claude-haiku-5-5"  # ixtiyoriy
python server.py --demo
```

Til modeli har bir foydalanuvchiga soatiga 30 ta so'rov bilan cheklangan. Mahsulot matni modelga yuboriladi, shuning uchun ma'lumot himoyasi shartlarida (slayd 21, 4-band) buni hisobga oling.

## Hali yo'q (ataylab)

- Haqiqiy to'lov. `hb/payments.py` dagi `TestProvider` pul yechmaydi. Click/Payme/Uzum kabi litsenziyali provayder bilan almashtiriladi. Escrow uchun to'lov tashkiloti bilan shartnoma va huquqiy maslahat kerak.
- Hunarmand va agentga pul o'tkazish: admin "To'lovlar" bo'limida qo'lda "To'landi" deb belgilaydi.
- SMS tasdiqlash, parolni tiklash, yetkazib berish hamkori integratsiyasi, ko'p tilli interfeys. Narx maslahati sotuv kam bo'lganda ishonchsiz (demoda ham shunday).

## Productionga chiqarishda

- HTTPS orqasida ishga tushiring (nginx/Caddy) va `HB_SECURE_COOKIE=1`, proksi ortida bo'lsa `HB_TRUST_PROXY=1` o'rnating.
- Admin paroli: `HB_ADMIN_PHONE`, `HB_ADMIN_PASSWORD` muhit o'zgaruvchilari yoki birinchi ishga tushishda konsolda ko'rsatilgan parol.
- `data/` papkasini muntazam zaxiralang (baza va yuklangan rasmlar shu yerda).
- Ko'p foydalanuvchi uchun SQLite o'rniga PostgreSQL ga o'tish kerak bo'ladi.

## Testlar

```powershell
python -m unittest discover -s tests -v
```

## Tuzilma

`server.py` HTTP server · `hb/api.py` biznes mantiq va marshrutlar · `hb/db.py` sxema · `hb/seed.py` demo ma'lumot · `static/` interfeys.
