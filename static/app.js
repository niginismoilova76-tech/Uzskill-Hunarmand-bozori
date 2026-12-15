/* Hunar Bozori: bitta sahifali ilova (hash marshrutlash). Kutubxonasiz, faqat brauzer API. */
(function () {
  'use strict';

  const app = document.getElementById('app');
  const hdr = document.getElementById('hdr');
  const S = { user: null, meta: { categories: [], regions: [], delivery_fee: 0 }, cart: loadCart(), img: null };

  const ST = { yangi: 'Yangi', tayyorlanmoqda: 'Tayyorlanmoqda', jonatildi: "Jo'natildi", yetkazildi: 'Yetkazildi', bekor: 'Bekor qilingan' };
  const STEPS = ['yangi', 'tayyorlanmoqda', 'jonatildi', 'yetkazildi'];
  const PAY = { unpaid: "To'lanmagan", held: "Escrow'da saqlanmoqda", released: "Hunarmandga o'tkazishga tayyor", refunded: 'Qaytarilgan' };
  const ROLE = { xaridor: 'Xaridor', hunarmand: 'Hunarmand', firma: 'Firma', agent: 'Agent', admin: 'Admin' };
  const ACT = { pay: "To'lash (test)", cancel: 'Bekor qilish', confirm: 'Qabul qildim', accept: 'Qabul qilish', reject: 'Rad etish', ship: "Jo'natildi", deliver: 'Yetkazildi deb belgilash' };
  const USTAT = { active: 'Faol', pending: 'Tasdiq kutilmoqda', blocked: 'Bloklangan' };
  const PSTAT = { active: 'Katalogda', pending: 'Tekshiruvda', hidden: 'Yashirilgan', rejected: 'Rad etilgan' };
  const LKIND = { maker_payout: 'Hunarmandga', agent_payout: 'Agentga', refund: 'Xaridorga qaytarish' };
  const BUYERS = ['xaridor', 'firma'];

  // ------------------------------------------------------------ yordamchilar
  function loadCart() { try { return JSON.parse(localStorage.getItem('hb_cart') || '{}') || {}; } catch (e) { return {}; } }
  function saveCart() { try { localStorage.setItem('hb_cart', JSON.stringify(S.cart)); } catch (e) { /* private rejim */ } renderHeader(); }
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const som = (n) => String(Math.round(n || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + " so'm";
  const num = (v) => parseInt(String(v == null ? '' : v).replace(/\D/g, ''), 10) || 0;
  const pct = (n) => String(Math.round(n * 100) / 100).replace('.', ',') + '%';
  function dt(s) {
    if (!s) return '';
    const d = new Date(String(s).replace(' ', 'T') + 'Z'); const p = (n) => String(n).padStart(2, '0');
    return p(d.getDate()) + '.' + p(d.getMonth() + 1) + '.' + d.getFullYear() + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  const hue = (cat) => 20 + Math.max(0, S.meta.categories.indexOf(cat)) * 47;
  const stars = (r, n) => (r ? '<span class="stars" title="' + n + ' ta baho">★ ' + String(r).replace('.', ',') + ' <span class="muted">(' + n + ')</span></span>' : '<span class="muted small">Baho yo\'q</span>');
  const opts = (list, sel, blank) => (blank ? '<option value="">' + esc(blank) + '</option>' : '') + list.map((x) => '<option' + (x === sel ? ' selected' : '') + '>' + esc(x) + '</option>').join('');
  const fd = (form) => { const o = {}; new FormData(form).forEach((v, k) => { o[k] = typeof v === 'string' ? v.trim() : v; }); return o; };
  const go = (path) => { location.hash = '#' + path; };
  let toastTimer;
  function toast(msg, isErr) {
    const t = document.getElementById('toast'); t.textContent = msg; t.className = isErr ? 'err' : ''; t.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, isErr ? 5000 : 2600);
  }
  async function api(method, url, body) {
    const opt = { method, credentials: 'same-origin', headers: { 'X-Requested-With': 'hb' } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    const r = await fetch(url, opt);
    let data = null; try { data = await r.json(); } catch (e) { /* bo'sh javob */ }
    if (!r.ok) { const err = new Error((data && data.error) || 'Xatolik yuz berdi'); err.status = r.status; throw err; }
    return data;
  }
  function need(...roles) {
    if (!S.user) throw { redirect: '/login' };
    if (roles.length && roles.indexOf(S.user.role) < 0) throw { redirect: '/' };
  }
  function img(p, cls) {
    return p.image
      ? '<img src="/uploads/' + esc(p.image) + '" alt="' + esc(p.name) + '" loading="lazy">'
      : '<div class="ph" style="--h:' + hue(p.category) + '"><span>' + esc(p.category) + '</span></div>';
  }
  function pendingBanner() {
    if (S.user && S.user.status === 'pending') {
      return '<div class="notice warn"><b>Hisobingiz admin tasdig\'ini kutmoqda.</b> Tasdiqlangach ' + (S.user.role === 'hunarmand' ? "mahsulot qo'sha olasiz va so'rovlarga taklif yuborasiz." : "hunarmandlar qo'sha olasiz.") + '</div>';
    }
    return '';
  }

  // ------------------------------------------------------------ sarlavha
  function renderHeader() {
    const u = S.user; const cur = location.hash.slice(1).split('?')[0] || '/';
    const links = [['/', 'Katalog']];
    if (u) {
      if (u.role === 'xaridor') links.push(['/orders', 'Buyurtmalarim']);
      if (u.role === 'firma') links.push(['/requests', "Ulgurji so'rovlar"], ['/orders', 'Buyurtmalar']);
      if (u.role === 'hunarmand') links.push(['/maker', 'Panelim'], ['/orders', 'Buyurtmalar'], ['/requests', "So'rovlar"]);
      if (u.role === 'agent') links.push(['/agent', 'Panelim']);
      if (u.role === 'admin') links.push(['/admin', 'Boshqaruv']);
    }
    const nav = links.map(([p, t]) => '<a href="#' + p + '"' + ((cur === p || (p !== '/' && cur.indexOf(p) === 0)) ? ' aria-current="page"' : '') + '>' + t + '</a>').join('');
    const count = Object.values(S.cart).reduce((a, b) => a + b, 0);
    const cart = (!u || BUYERS.indexOf(u.role) >= 0) ? '<a class="btn ghost sm" href="#/cart">Savat' + (count ? ' (' + count + ')' : '') + '</a>' : '';
    const who = u
      ? '<span class="pill">' + esc(ROLE[u.role]) + '</span> <span>' + esc(u.company || u.name) + '</span> <button class="btn ghost sm" data-act="logout">Chiqish</button>'
      : '<a class="btn ghost sm" href="#/login">Kirish</a> <a class="btn sm" href="#/register">Ro\'yxatdan o\'tish</a>';
    hdr.innerHTML = '<a class="brand" href="#/">Hunar Bozori <small>UzSkill</small></a><nav class="nav" aria-label="Asosiy">' + nav + '</nav><div class="who">' + cart + who + '</div>';
  }

  function demandTable(d) {
    const LV = { yuqori: 'ok', "o'rtacha": 'lime', past: '', "ma'lumot kam": 'warn' };
    return '<div class="scroll"><table><thead><tr><th>Turi</th><th>Talab</th><th class="r">Sotilgan</th><th class="r">Ochiq so\'rov</th><th class="r">Mahsulot</th><th class="r">Usta</th></tr></thead><tbody>' +
      d.rows.map((r) => '<tr><td>' + esc(r.category) + '</td><td><span class="badge ' + (LV[r.level] || '') + '">' + esc(r.level) + '</span></td><td class="r num">' + r.sold_qty + '</td><td class="r num">' + r.open_requests + '</td><td class="r num">' + r.products + '</td><td class="r num">' + r.makers + '</td></tr>').join('') +
      '</tbody></table></div><p class="muted small" style="margin-top:6px">' + esc(d.note) + '</p>';
  }

  // ------------------------------------------------------------ katalog
  function card(p) {
    return '<a class="card" href="#/p/' + p.id + '">' + img(p) + '<div class="cb"><h3>' + esc(p.name) + '</h3><p class="muted small">' + esc(p.maker_name) + ' · ' + esc(p.maker_region) + '</p><p><span class="price">' + som(p.price) + '</span> ' + (p.stock < 1 ? '<span class="badge">Tugagan</span>' : '') + '</p>' + stars(p.rating, p.rating_n) + '</div></a>';
  }

  async function viewCatalog(q) {
    const cat = q.get('cat') || '', region = q.get('region') || '', text = q.get('q') || '';
    const p = new URLSearchParams(); if (cat) p.set('cat', cat); if (region) p.set('region', region); if (text) p.set('q', text);
    const { products } = await api('GET', '/api/products?' + p);
    const chip = (c, label) => {
      const x = new URLSearchParams(); if (c) x.set('cat', c); if (region) x.set('region', region); if (text) x.set('q', text);
      return '<a class="chip" href="#/?' + x + '"' + (cat === c ? ' aria-current="true"' : '') + '>' + esc(label) + '</a>';
    };
    const intro = S.user ? '' : '<div class="notice"><b>Hunar Bozori</b>: hunarmand mahsulotini to\'g\'ridan-to\'g\'ri xaridorga va firmalarga yetkazadi. To\'lov buyurtma yetkazilgunicha platformada saqlanadi. <a href="#/register?role=hunarmand"><b>Hunarmand sifatida qo\'shilish</b></a></div>';
    return intro + '<div class="head"><h1>Katalog</h1><span class="muted">' + products.length + ' ta mahsulot</span></div>' +
      '<div class="filters"><form data-form="filter"><input type="hidden" name="cat" value="' + esc(cat) + '">' +
      '<input type="search" name="q" placeholder="Qidirish: nomi, usta" value="' + esc(text) + '" aria-label="Qidirish">' +
      '<select name="region" aria-label="Hudud">' + opts(S.meta.regions, region, 'Barcha hududlar') + '</select>' +
      '<button class="btn sm" type="submit">Topish</button></form></div>' +
      '<div class="chips">' + chip('', 'Hammasi') + S.meta.categories.map((c) => chip(c, c)).join('') + '</div>' +
      (products.length ? '<div class="grid">' + products.map(card).join('') + '</div>' : '<p class="empty">Hozircha mahsulot topilmadi.</p>');
  }

  async function viewProduct(q, id) {
    const { product: p } = await api('GET', '/api/products/' + id);
    const canBuy = p.status === 'active' && (!S.user || BUYERS.indexOf(S.user.role) >= 0);
    const reviews = p.reviews.length ? p.reviews.map((r) => '<div class="row"><div class="l"><span class="stars">' + '★'.repeat(r.rating) + '</span> <b>' + esc(r.name) + '</b><p class="muted small">' + esc(r.comment) + '</p></div><span class="muted small">' + dt(r.created_at) + '</span></div>').join('') : '<p class="muted">Hali baho yo\'q.</p>';
    return '<p class="small"><a href="#/">← Katalog</a></p><div class="detail"><div>' + img(p) + '</div><div class="stack">' +
      (p.status !== 'active' ? '<span class="badge warn">' + esc(PSTAT[p.status] || p.status) + '</span>' : '') +
      '<h1>' + esc(p.name) + '</h1><div class="big num">' + som(p.price) + '</div>' +
      '<p class="muted">' + esc(p.category) + ' · ' + (p.stock > 0 ? 'omborda ' + p.stock + ' dona' : 'tugagan') + '</p>' +
      '<p id="pdesc">' + esc(p.description || 'Tavsif kiritilmagan.').replace(/\n/g, '<br>') + '</p>' +
      (S.meta.ai && S.meta.ai.translate && p.description ? '<p class="small"><span class="muted">Tarjima (AI):</span> <button class="btn ghost sm" data-act="translate" data-lang="uz">UZ</button> <button class="btn ghost sm" data-act="translate" data-lang="ru">RU</button> <button class="btn ghost sm" data-act="translate" data-lang="en">EN</button></p><div id="ptr" class="notice" hidden></div>' : '') +
      (canBuy && p.stock > 0 ? '<div class="qty"><input id="qty" type="number" min="1" max="' + p.stock + '" value="1" aria-label="Miqdor"><button class="btn" data-act="addcart" data-id="' + p.id + '">Savatga qo\'shish</button></div>' : '') +
      (S.user && !canBuy && p.status === 'active' ? '<p class="muted small">Xarid qilish uchun xaridor yoki firma hisobi kerak.</p>' : '') +
      '<div class="panel"><h3>Usta: ' + esc(p.maker_name) + '</h3><p class="muted small">' + esc(p.maker_craft || '') + ' · ' + esc(p.maker_region) + '</p><p>' + esc(p.maker_bio || '') + '</p><p>' + stars(p.rating, p.rating_n) + '</p></div></div></div>' +
      '<div class="panel" style="margin-top:16px"><h3>Xaridorlar fikri</h3>' + reviews + '</div>';
  }

  // ------------------------------------------------------------ savat va to'lov
  async function viewCart() {
    const ids = Object.keys(S.cart);
    if (!ids.length) return '<div class="head"><h1>Savat</h1></div><p class="empty">Savat bo\'sh. <a href="#/">Katalogga o\'tish</a></p>';
    const { products } = await api('GET', '/api/products?ids=' + ids.join(','));
    const by = {}; products.forEach((p) => { by[p.id] = p; });
    let changed = false;
    ids.forEach((id) => {
      const p = by[id];
      if (!p || p.stock < 1) { delete S.cart[id]; changed = true; } else if (S.cart[id] > p.stock) { S.cart[id] = p.stock; changed = true; }
    });
    if (changed) { saveCart(); toast("Savat omborga moslab yangilandi"); }
    const left = Object.keys(S.cart); if (!left.length) return viewCart();
    const groups = {};
    left.forEach((id) => { const p = by[id]; (groups[p.maker_id] = groups[p.maker_id] || { name: p.maker_name, region: p.maker_region, lines: [] }).lines.push({ p, q: S.cart[id] }); });
    let sub = 0; const fee = S.meta.delivery_fee; let fees = 0;
    const html = Object.keys(groups).map((mid) => {
      const g = groups[mid]; const gs = g.lines.reduce((a, l) => a + l.p.price * l.q, 0); sub += gs; fees += fee;
      return '<div class="panel"><h3>' + esc(g.name) + ' <span class="muted small">· ' + esc(g.region) + '</span></h3>' + g.lines.map((l) =>
        '<div class="row"><div class="l"><a href="#/p/' + l.p.id + '"><b>' + esc(l.p.name) + '</b></a><p class="muted small num">' + som(l.p.price) + '</p></div>' +
        '<div class="actions"><button class="btn ghost sm" data-act="cartdec" data-id="' + l.p.id + '" aria-label="Kamaytirish">−</button><b class="num">' + l.q + '</b>' +
        '<button class="btn ghost sm" data-act="cartinc" data-id="' + l.p.id + '" aria-label="Ko\'paytirish">+</button>' +
        '<button class="btn ghost sm" data-act="cartdel" data-id="' + l.p.id + '">Olib tashlash</button></div></div>').join('') +
        '<div class="money"><div><span>Tovarlar</span><span class="num">' + som(gs) + '</span></div><div><span>Yetkazish haqi</span><span class="num">' + som(fee) + '</span></div></div></div>';
    }).join('');
    const nOrders = Object.keys(groups).length;
    let side;
    if (!S.user) side = '<p>Buyurtma berish uchun hisobga kiring.</p><a class="btn" href="#/login?next=/cart">Kirish</a> <a class="btn ghost" href="#/register">Ro\'yxatdan o\'tish</a>';
    else if (BUYERS.indexOf(S.user.role) < 0) side = '<p class="muted">Buyurtma berish faqat xaridor va firma hisobi uchun.</p>';
    else side = '<form class="form one" data-form="checkout"><label>Yetkazish manzili<textarea name="address" required minlength="5" placeholder="Viloyat, shahar, ko\'cha, uy"></textarea></label>' +
      '<label>Telefon<input name="phone" required value="' + esc(S.user.phone) + '"></label><label>Izoh (ixtiyoriy)<input name="note" maxlength="300"></label>' +
      '<div class="notice test">TEST rejimi: karta so\'ralmaydi, haqiqiy pul yechilmaydi. Pul buyurtma yetkazilguncha platformada saqlanadi.</div>' +
      '<button class="btn lime" type="submit">To\'lash (test) va buyurtma berish</button></form>';
    return '<div class="head"><h1>Savat</h1></div><div class="cols"><div>' + html + '</div><aside class="panel"><h3>Jami</h3>' +
      '<div class="money"><div><span>Tovarlar</span><span class="num">' + som(sub) + '</span></div><div><span>Yetkazish (' + nOrders + ' ta buyurtma)</span><span class="num">' + som(fees) + '</span></div><div class="tot"><span>To\'lanadi</span><span class="num">' + som(sub + fees) + '</span></div></div>' +
      '<p class="muted small" style="margin:8px 0 12px">Har bir hunarmanddan alohida buyurtma yaratiladi.</p>' + side + '</aside></div>';
  }

  // ------------------------------------------------------------ buyurtmalar
  function orderCard(o) {
    const role = S.user.role; const idx = STEPS.indexOf(o.status);
    const steps = o.status === 'bekor' ? '' : '<div class="steps" aria-hidden="true">' + STEPS.map((s, i) => '<i class="' + (i <= idx ? 'on' : '') + '"></i>').join('') + '</div>';
    const statusBadge = '<span class="badge ' + (o.status === 'yetkazildi' ? 'ok' : o.status === 'bekor' ? 'bad' : 'lime') + '">' + ST[o.status] + '</span>';
    const payBadge = '<span class="badge ' + (o.pay_status === 'unpaid' ? 'warn' : o.pay_status === 'refunded' ? 'bad' : '') + '">' + PAY[o.pay_status] + '</span>';
    const who = role === 'hunarmand' ? 'Xaridor: <b>' + esc(o.buyer_name) + '</b>'
      : role === 'admin' ? '<b>' + esc(o.buyer_name) + '</b> → <b>' + esc(o.maker_name) + '</b>' + (o.agent_name ? ' · agent ' + esc(o.agent_name) : '')
      : 'Hunarmand: <b>' + esc(o.maker_name) + '</b> · ' + esc(o.maker_region);
    const lines = o.items.map((i) => '<div><span>' + esc(i.name) + ' × ' + i.qty + '</span><span class="num">' + som(i.price * i.qty) + '</span></div>').join('');
    let money = '<div><span>Tovarlar</span><span class="num">' + som(o.subtotal) + '</span></div>';
    if (role === 'xaridor' || role === 'firma') money += '<div><span>Yetkazish haqi</span><span class="num">' + som(o.delivery_fee) + '</span></div><div class="tot"><span>Jami</span><span class="num">' + som(o.total) + '</span></div>';
    else if (role === 'hunarmand') money += '<div><span>Platforma komissiyasi (' + pct(o.commission_pct) + ')</span><span class="num">−' + som(o.commission) + '</span></div><div class="tot"><span>Sizga</span><span class="num">' + som(o.maker_net) + '</span></div>';
    else if (role === 'agent') money += '<div class="tot"><span>Sizning ulushingiz</span><span class="num">' + som(o.agent_cut) + '</span></div>';
    else money += '<div><span>Yetkazish haqi</span><span class="num">' + som(o.delivery_fee) + '</span></div><div><span>Komissiya (' + pct(o.commission_pct) + ')</span><span class="num">' + som(o.commission) + '</span></div><div><span>Agent ulushi</span><span class="num">' + som(o.agent_cut) + '</span></div><div class="tot"><span>Hunarmandga</span><span class="num">' + som(o.maker_net) + '</span></div>';
    const ship = o.address ? '<p class="small"><span class="muted">Manzil:</span> ' + esc(o.address) + ' · ' + esc(o.phone) + (o.note ? ' · ' + esc(o.note) : '') + '</p>' : '';
    const hist = '<details><summary>Tarix</summary>' + o.events.map((e) => '<p class="small"><span class="muted">' + dt(e.at) + '</span> ' + esc(e.note) + '</p>').join('') + '</details>';
    let rev = '';
    if (o.review) rev = '<p class="small"><span class="stars">' + '★'.repeat(o.review.rating) + '</span> ' + esc(o.review.comment) + '</p>';
    else if (o.actions.indexOf('review') >= 0) rev = '<details><summary>Baho berish</summary><form class="form" data-form="review" data-id="' + o.id + '"><label>Baho<select name="rating"><option>5</option><option>4</option><option>3</option><option>2</option><option>1</option></select></label><label>Izoh<input name="comment" maxlength="300"></label><button class="btn sm" type="submit">Yuborish</button></form></details>';
    const btns = o.actions.filter((a) => a !== 'review').map((a) => '<button class="btn sm' + ((a === 'cancel' || a === 'reject') ? ' danger' : (a === 'pay' ? ' lime' : '')) + '" data-act="order" data-id="' + o.id + '" data-op="' + a + '">' + ACT[a] + '</button>').join('');
    return '<article class="order"><header><div><b>' + esc(o.code) + '</b> <span class="badge">' + (o.kind === 'ulgurji' ? 'Ulgurji' : 'Chakana') + '</span> <span class="muted small">' + dt(o.created_at) + '</span></div><div class="actions">' + statusBadge + payBadge + '</div></header>' +
      '<p class="small" style="margin-top:4px">' + who + '</p>' + steps + '<div class="lines">' + lines + '</div>' + ship + '<div class="money">' + money + '</div>' + rev + hist + (btns ? '<div class="actions" style="margin-top:10px">' + btns + '</div>' : '') + '</article>';
  }

  async function viewOrders() {
    need();
    const { orders } = await api('GET', '/api/orders');
    return pendingBanner() + '<div class="head"><h1>Buyurtmalar</h1><span class="muted">' + orders.length + ' ta</span></div>' +
      (orders.length ? orders.map(orderCard).join('') : '<p class="empty">Hozircha buyurtma yo\'q.</p>');
  }

  // ------------------------------------------------------------ ulgurji so'rovlar
  async function viewRequests() {
    need('firma', 'hunarmand');
    const { requests } = await api('GET', '/api/requests');
    if (S.user.role === 'firma') {
      const list = requests.map((r) => {
        const offers = r.offers.length ? '<div class="scroll"><table><thead><tr><th>Usta</th><th class="r">Narx (dona)</th><th class="r">Jami</th><th>Muddat</th><th></th></tr></thead><tbody>' + r.offers.map((o) =>
          '<tr><td><b>' + esc(o.maker_name) + '</b><br><span class="muted small">' + esc(o.maker_region) + ' · ' + (o.rating ? '★ ' + o.rating : 'baho yo\'q') + '</span>' + (o.note ? '<br><span class="small">' + esc(o.note) + '</span>' : '') + '</td><td class="r num">' + som(o.price) + '</td><td class="r num">' + som(o.price * r.qty) + '</td><td>' + o.lead_days + ' kun</td><td>' +
          (o.status === 'accepted' ? '<span class="badge ok">Tanlangan</span>' : o.status === 'rejected' ? '<span class="badge">Rad</span>' : r.status === 'open' ? '<details><summary class="btn sm">Tanlash</summary><form class="form one" data-form="accept" data-id="' + r.id + '" data-offer="' + o.id + '"><label>Yetkazish manzili<input name="address" required minlength="5"></label><label>Telefon<input name="phone" required value="' + esc(S.user.phone) + '"></label><button class="btn sm" type="submit">Buyurtma yaratish</button></form></details>' : '') + '</td></tr>').join('') + '</tbody></table></div>'
          : '<p class="muted">Hunarmandlar hali taklif yubormagan.</p>';
        const st = r.status === 'open' ? '<span class="badge lime">Ochiq</span>' : r.status === 'closed' ? '<span class="badge ok">Yopilgan</span>' : '<span class="badge">Bekor</span>';
        return '<div class="panel"><div class="head" style="margin-bottom:8px"><div><h3>' + esc(r.title) + '</h3><p class="muted small">' + esc(r.category) + ' · ' + r.qty + ' dona · byudjet ' + som(r.budget) + '/dona' + (r.deadline ? ' · muddat ' + esc(r.deadline) : '') + '</p>' + (r.note ? '<p class="small">' + esc(r.note) + '</p>' : '') + '</div><div class="actions">' + st + (r.status === 'open' ? '<button class="btn ghost sm" data-act="aimatch" data-id="' + r.id + '">AI: mos ustalar</button><button class="btn danger sm" data-act="reqcancel" data-id="' + r.id + '">Bekor qilish</button>' : '') + '</div></div><div id="ai-m' + r.id + '"></div>' + offers + '</div>';
      }).join('') || '<p class="empty">Hali so\'rov yuborilmagan.</p>';
      return '<div class="head"><h1>Ulgurji so\'rovlar</h1></div><div class="cols"><div>' + list + '</div><aside class="panel"><h3>Yangi so\'rov</h3><form class="form one" data-form="rfq">' +
        '<label>Turi<select name="category">' + opts(S.meta.categories, '') + '</select></label><label>Nima kerak<input name="title" required minlength="3" maxlength="120" placeholder="Masalan, 60 ta lagan"></label>' +
        '<label>Miqdor (dona)<input name="qty" type="number" min="1" required></label><label>Byudjet (so\'m/dona)<input name="budget" type="number" min="1000" required></label>' +
        '<label>Muddat (ixtiyoriy)<input name="deadline" type="date"></label><label>Izoh<textarea name="note" maxlength="500" placeholder="Qadoq, yetkazish, sifat talablari"></textarea></label>' +
        '<button class="btn" type="submit">So\'rov yuborish</button></form></aside></div>';
    }
    const list = requests.map((r) => {
      const mine = r.my_offer;
      const box = mine ? '<span class="badge ' + (mine.status === 'accepted' ? 'ok' : '') + '">Taklifingiz: ' + som(mine.price) + ' · ' + mine.lead_days + ' kun · ' + (mine.status === 'sent' ? 'javob kutilmoqda' : mine.status === 'accepted' ? 'qabul qilindi' : 'rad etildi') + '</span>'
        : (S.user.status === 'active' ? '<form class="form" data-form="offer" data-id="' + r.id + '"><label>Narx (so\'m/dona)<input name="price" type="number" min="1000" required></label><label>Muddat (kun)<input name="lead_days" type="number" min="1" max="365" required></label><label>Izoh<input name="note" maxlength="300"></label><button class="btn sm" type="submit">Taklif yuborish</button></form>' : '<p class="muted small">Taklif yuborish uchun hisobingiz tasdiqlanishi kerak.</p>');
      return '<div class="panel"><h3>' + esc(r.title) + (r.match ? ' <span class="badge lime">Yo\'nalishingizga mos</span>' : '') + '</h3><p class="muted small">' + esc(r.firm_name) + ' · ' + esc(r.category) + ' · ' + r.qty + ' dona · byudjet ' + som(r.budget) + '/dona' + (r.deadline ? ' · muddat ' + esc(r.deadline) : '') + '</p>' + (r.note ? '<p class="small">' + esc(r.note) + '</p>' : '') + '<div style="margin-top:10px">' + box + '</div></div>';
    }).join('') || '<p class="empty">Hozircha ochiq so\'rov yo\'q.</p>';
    return pendingBanner() + '<div class="head"><h1>Ulgurji so\'rovlar</h1><span class="muted">firmalardan</span></div>' + list;
  }

  // ------------------------------------------------------------ hunarmand paneli
  async function viewMaker() {
    need('hunarmand');
    const [ov, pr, dm] = await Promise.all([api('GET', '/api/maker/overview'), api('GET', '/api/maker/products'), api('GET', '/api/ai/demand')]);
    const active = ov.status === 'active';
    const rows = pr.products.map((p) => '<div class="row"><div class="l" style="display:flex;gap:10px"><div style="width:56px;flex:none">' + (p.image ? '<img class="thumb" src="/uploads/' + esc(p.image) + '" alt="">' : '<div class="ph thumb" style="--h:' + hue(p.category) + '"></div>') + '</div><div><b>' + esc(p.name) + '</b> <span class="badge ' + (p.status === 'active' ? 'ok' : p.status === 'rejected' ? 'bad' : 'warn') + '">' + esc(PSTAT[p.status]) + '</span><p class="muted small">' + esc(p.category) + '</p></div></div>' +
      '<form class="actions" data-form="product-edit" data-id="' + p.id + '"><input name="price" value="' + p.price + '" inputmode="numeric" style="width:110px" aria-label="Narx"><input name="stock" value="' + p.stock + '" inputmode="numeric" style="width:70px" aria-label="Soni"><button class="btn sm ghost" type="submit">Saqlash</button><label class="btn sm ghost" style="cursor:pointer">' + (p.image ? 'Rasmni almashtirish' : 'Rasm qo\'shish') + '<input type="file" accept="image/*" data-img-for="' + p.id + '" hidden></label>' +
      (p.status === 'active' ? '<button class="btn sm ghost" type="button" data-act="ptoggle" data-id="' + p.id + '" data-show="0">Yashirish</button>' : p.status === 'hidden' ? '<button class="btn sm ghost" type="button" data-act="ptoggle" data-id="' + p.id + '" data-show="1">Ko\'rsatish</button>' : '') + '</form></div>').join('') || '<p class="empty">Hali mahsulot qo\'shilmagan.</p>';
    return pendingBanner() + '<div class="head"><h1>Hunarmand paneli</h1><span class="muted">' + esc(S.user.name) + ' · ' + esc(S.user.region) + '</span></div>' +
      '<div class="stats"><div class="stat"><small>Jami savdo</small><b>' + som(ov.sales) + '</b></div><div class="stat"><small>Yo\'lda (escrow)</small><b>' + som(ov.escrow) + '</b></div><div class="stat"><small>O\'tkazilishi kutilmoqda</small><b>' + som(ov.payout_pending) + '</b></div><div class="stat hl"><small>Hisobingizga o\'tgan</small><b>' + som(ov.payout_paid) + '</b></div><div class="stat"><small>Yangi buyurtmalar</small><b>' + ov.new_orders + '</b></div><div class="stat"><small>Reyting</small><b>' + (ov.rating ? '★ ' + String(ov.rating).replace('.', ',') : '—') + '</b></div></div>' +
      (ov.new_orders ? '<div class="notice"><b>' + ov.new_orders + ' ta yangi buyurtma</b> sizni kutmoqda. <a href="#/orders">Ko\'rish</a></div>' : '') +
      '<div class="cols"><div class="panel"><h3>Mahsulotlarim</h3><p class="muted small" style="margin-bottom:6px">Narx va sonni shu yerning o\'zida o\'zgartirasiz. Platforma komissiyasi: ' + pct(ov.commission_pct) + '.</p>' + rows + '</div>' +
      '<aside class="panel"><h3>Yangi mahsulot</h3>' + (active ? '<form class="form one" data-form="product-new"><label>Nomi<input name="name" required minlength="2" maxlength="100"></label><label>Turi<select name="category">' + opts(S.meta.categories, S.user.craft) + '</select></label><label>Narx (so\'m)<input name="price" inputmode="numeric" required></label><label>Soni (dona)<input name="stock" inputmode="numeric" value="5" required></label><label>Tavsif<textarea name="description" maxlength="1000" placeholder="Material, o\'lcham, tayyorlash muddati"></textarea></label><div class="actions"><button class="btn ghost sm" type="button" data-act="aidesc">AI: tavsif yozib ber</button><button class="btn ghost sm" type="button" data-act="aiprice">AI: narx maslahati</button></div><div id="aibox" class="notice" hidden></div><label>Rasm<input type="file" accept="image/*" data-img></label><img id="imgprev" alt="" hidden style="max-width:100%;border-radius:10px"><button class="btn" type="submit">Moderatsiyaga yuborish</button><p class="muted small">Admin tasdiqlagach katalogda chiqadi.</p></form>' : '<p class="muted">Hisobingiz tasdiqlangach mahsulot qo\'sha olasiz.</p>') + '</aside></div>' +
      '<div class="panel"><h3>AI: talab maslahati</h3><p class="muted small" style="margin-bottom:6px">Qaysi turga talab borligi platformadagi sotuv va ochiq so\'rovlardan hisoblanadi. Bu tavsiya, qaror sizniki.</p>' + demandTable(dm) + '</div>';
  }

  // ------------------------------------------------------------ agent
  async function viewAgent() {
    need('agent');
    const ov = await api('GET', '/api/agent/overview');
    const rows = ov.makers.map((m) => '<tr><td><b>' + esc(m.name) + '</b></td><td>' + esc(m.craft) + '</td><td>' + esc(m.region) + '</td><td class="r num">' + m.orders + '</td><td class="r num">' + som(m.sales) + '</td><td class="r num">' + som(m.cut) + '</td><td><span class="badge ' + (m.status === 'active' ? 'ok' : 'warn') + '">' + USTAT[m.status] + '</span></td></tr>').join('');
    return pendingBanner() + '<div class="head"><h1>Agent paneli</h1><span class="muted">' + esc(S.user.name) + '</span></div>' +
      '<div class="stats"><div class="stat"><small>Jalb qilgan ustalar</small><b>' + ov.makers.length + '</b></div><div class="stat hl"><small>Ulushingiz (yetkazilgan)</small><b>' + som(ov.earned) + '</b></div><div class="stat"><small>Yo\'lda (kutilmoqda)</small><b>' + som(ov.expected) + '</b></div><div class="stat"><small>Sizga to\'langan</small><b>' + som(ov.paid) + '</b></div><div class="stat"><small>Ulush stavkasi</small><b>komissiyaning ' + pct(ov.agent_share_pct) + '</b></div></div>' +
      '<div class="cols"><div class="panel"><h3>Ustalarim</h3>' + (rows ? '<div class="scroll"><table><thead><tr><th>Usta</th><th>Yo\'nalish</th><th>Hudud</th><th class="r">Buyurtma</th><th class="r">Savdo</th><th class="r">Ulush</th><th>Holat</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : '<p class="empty">Hali usta jalb qilinmagan.</p>') + '</div>' +
      '<aside class="panel"><h3>Usta qo\'shish</h3><p class="muted small" style="margin-bottom:8px">Usta uchun hisob yarating va telefon hamda vaqtinchalik parolni unga bering. Admin tasdiqlagach usta kira oladi.</p>' +
      (ov.status === 'active' ? '<form class="form one" data-form="agent-maker"><label>Ismi<input name="name" required></label><label>Telefon<input name="phone" required placeholder="+998 90 123 45 67"></label><label>Vaqtinchalik parol<input name="password" required minlength="8"></label><label>Hudud<select name="region">' + opts(S.meta.regions, S.user.region) + '</select></label><label>Yo\'nalish<select name="craft">' + opts(S.meta.categories, '') + '</select></label><label>Qisqa tavsif<textarea name="bio" maxlength="500"></textarea></label><button class="btn" type="submit">Tasdiqlashga yuborish</button></form>' : '<p class="muted">Hisobingiz tasdiqlangach usta qo\'sha olasiz.</p>') + '</aside></div>';
  }

  // ------------------------------------------------------------ admin
  async function viewAdmin(q, tab) {
    need('admin'); tab = tab || 'overview';
    const tabs = [['overview', 'Umumiy'], ['queue', 'Moderatsiya'], ['orders', 'Buyurtmalar'], ['ledger', "To'lovlar"], ['users', 'Foydalanuvchilar'], ['settings', 'Sozlamalar']];
    const nav = '<div class="tabs">' + tabs.map((t) => '<a href="#/admin/' + t[0] + '"' + (t[0] === tab ? ' aria-current="page"' : '') + '>' + t[1] + '</a>').join('') + '</div>';
    let body = '';
    if (tab === 'overview') {
      const [o, dm] = await Promise.all([api('GET', '/api/admin/overview'), api('GET', '/api/ai/demand')]);
      const urows = Object.keys(o.users).map((r) => '<tr><td>' + esc(ROLE[r]) + '</td><td class="r num">' + (o.users[r].active || 0) + '</td><td class="r num">' + (o.users[r].pending || 0) + '</td><td class="r num">' + (o.users[r].blocked || 0) + '</td></tr>').join('');
      body = '<div class="stats"><div class="stat"><small>Aylanma (to\'langan buyurtmalar)</small><b>' + som(o.gmv) + '</b></div><div class="stat"><small>Buyurtmalar / yetkazilgan</small><b>' + o.orders + ' / ' + o.delivered + '</b></div><div class="stat"><small>Komissiya (yetkazilgan)</small><b>' + som(o.commission) + '</b></div><div class="stat"><small>Agentlarga ulush</small><b>' + som(o.agent_cut) + '</b></div><div class="stat hl"><small>Platformada qoladi</small><b>' + som(o.platform_net) + '</b></div><div class="stat"><small>Escrow (ushlab turilgan pul)</small><b>' + som(o.escrow) + '</b></div><div class="stat"><small>Yetkazish haqlari (logistika uchun)</small><b>' + som(o.delivery_fees) + '</b></div><div class="stat"><small>To\'lanishi kerak (usta + agent)</small><b>' + som(o.payouts_pending) + '</b></div><div class="stat"><small>Qaytarilishi kerak</small><b>' + som(o.refunds_pending) + '</b></div></div>' +
        (o.queue ? '<div class="notice"><b>' + o.queue + ' ta</b> yozuv moderatsiyani kutmoqda. <a href="#/admin/queue">Ko\'rish</a></div>' : '') +
        '<div class="panel"><h3>Foydalanuvchilar</h3><div class="scroll"><table><thead><tr><th>Rol</th><th class="r">Faol</th><th class="r">Kutmoqda</th><th class="r">Bloklangan</th></tr></thead><tbody>' + urows + '</tbody></table></div></div><div class="panel"><h3>AI: tur bo\'yicha talab</h3>' + demandTable(dm) + '</div>';
    } else if (tab === 'queue') {
      const d = await api('GET', '/api/admin/queue');
      const btn = (type, id) => '<div class="actions"><button class="btn sm" data-act="review" data-type="' + type + '" data-id="' + id + '" data-decision="approve">Tasdiqlash</button><button class="btn sm danger" data-act="review" data-type="' + type + '" data-id="' + id + '" data-decision="reject">Rad etish</button></div>';
      const us = d.users.map((u) => '<div class="row"><div class="l"><b>' + esc(u.name) + '</b> <span class="badge">' + esc(ROLE[u.role]) + '</span><p class="muted small">' + esc(u.phone) + ' · ' + esc(u.region || '') + (u.craft ? ' · ' + esc(u.craft) : '') + (u.agent_name ? ' · agent ' + esc(u.agent_name) : '') + '</p>' + (u.bio ? '<p class="small">' + esc(u.bio) + '</p>' : '') + '</div>' + btn('user', u.id) + '</div>').join('');
      const ps = d.products.map((p) => '<div class="row"><div class="l" style="display:flex;gap:10px">' + (p.image ? '<img class="thumb" src="/uploads/' + esc(p.image) + '" alt="">' : '<div class="ph thumb" style="--h:' + hue(p.category) + '"></div>') + '<div><b>' + esc(p.name) + '</b> <span class="muted small">' + som(p.price) + ' · ' + p.stock + ' dona</span><p class="muted small">' + esc(p.maker_name) + ' · ' + esc(p.category) + (p.maker_status !== 'active' ? ' · usta hali tasdiqlanmagan' : '') + '</p><p class="small">' + esc(p.description) + '</p></div></div>' + btn('product', p.id) + '</div>').join('');
      body = '<div class="panel"><h3>Hunarmand va agentlar</h3>' + (us || '<p class="empty">Kutayotgan hisob yo\'q.</p>') + '</div><div class="panel"><h3>Mahsulotlar</h3>' + (ps || '<p class="empty">Kutayotgan mahsulot yo\'q.</p>') + '</div>';
    } else if (tab === 'orders') {
      const { orders } = await api('GET', '/api/orders');
      body = orders.length ? orders.map(orderCard).join('') : '<p class="empty">Buyurtma yo\'q.</p>';
    } else if (tab === 'ledger') {
      const { ledger } = await api('GET', '/api/admin/ledger');
      body = '<div class="panel"><h3>Hunarmand, agent va qaytarish to\'lovlari</h3><p class="muted small" style="margin-bottom:8px">Pulni bank yoki to\'lov tizimi orqali o\'tkazgach, "To\'landi" tugmasini bosing. MVP\'da o\'tkazma qo\'lda bajariladi.</p><div class="scroll"><table><thead><tr><th>Buyurtma</th><th>Kimga</th><th>Turi</th><th class="r">Summa</th><th>Holat</th><th></th></tr></thead><tbody>' +
        ledger.map((l) => '<tr><td>' + esc(l.code) + '<br><span class="muted small">' + dt(l.created_at) + '</span></td><td><b>' + esc(l.name) + '</b><br><span class="muted small">' + esc(l.phone) + '</span></td><td>' + LKIND[l.kind] + '</td><td class="r num">' + som(l.amount) + '</td><td>' + (l.status === 'paid' ? '<span class="badge ok">To\'langan ' + dt(l.paid_at) + '</span>' : '<span class="badge warn">Kutmoqda</span>') + '</td><td>' + (l.status === 'pending' ? '<button class="btn sm" data-act="ledgerpaid" data-id="' + l.id + '">To\'landi</button>' : '') + '</td></tr>').join('') + '</tbody></table></div>' + (ledger.length ? '' : '<p class="empty">Hozircha to\'lov yo\'q.</p>') + '</div>';
    } else if (tab === 'users') {
      const role = q.get('role') || '';
      const { users } = await api('GET', '/api/admin/users' + (role ? '?role=' + role : ''));
      const chips = '<div class="chips"><a class="chip" href="#/admin/users"' + (!role ? ' aria-current="true"' : '') + '>Hammasi</a>' + Object.keys(ROLE).map((r) => '<a class="chip" href="#/admin/users?role=' + r + '"' + (role === r ? ' aria-current="true"' : '') + '>' + ROLE[r] + '</a>').join('') + '</div>';
      body = chips + '<div class="panel"><div class="scroll"><table><thead><tr><th>Ism</th><th>Rol</th><th>Telefon</th><th>Hudud</th><th>Holat</th><th></th></tr></thead><tbody>' + users.map((u) => '<tr><td><b>' + esc(u.company || u.name) + '</b>' + (u.craft ? '<br><span class="muted small">' + esc(u.craft) + '</span>' : '') + '</td><td>' + esc(ROLE[u.role]) + '</td><td class="num">' + esc(u.phone) + '</td><td>' + esc(u.region || '') + '</td><td><span class="badge ' + (u.status === 'active' ? 'ok' : u.status === 'blocked' ? 'bad' : 'warn') + '">' + USTAT[u.status] + '</span></td><td>' + (u.role === 'admin' ? '' : u.status === 'blocked' ? '<button class="btn sm ghost" data-act="userstatus" data-id="' + u.id + '" data-status="active">Qaytarish</button>' : '<button class="btn sm danger" data-act="userstatus" data-id="' + u.id + '" data-status="blocked">Bloklash</button>') + '</td></tr>').join('') + '</tbody></table></div></div>';
    } else if (tab === 'settings') {
      const s = await api('GET', '/api/admin/settings');
      body = '<div class="panel" style="max-width:520px"><h3>Stavkalar</h3><form class="form one" data-form="settings"><label>Platforma komissiyasi (% tovar summasidan)<input name="commission_pct" value="' + s.commission_pct + '" inputmode="decimal"></label><label>Agent ulushi (% komissiyadan)<input name="agent_share_pct" value="' + s.agent_share_pct + '" inputmode="decimal"></label><label>Yetkazish haqi (so\'m, har buyurtmaga)<input name="delivery_fee" value="' + s.delivery_fee + '" inputmode="numeric"></label><button class="btn" type="submit">Saqlash</button><p class="muted small">Yangi stavka faqat yangi buyurtmalarga qo\'llanadi. Mavjud buyurtmalar o\'z stavkasida qoladi.</p></form></div>';
    }
    return '<div class="head"><h1>Boshqaruv</h1></div>' + nav + body;
  }

  // ------------------------------------------------------------ kirish va ro'yxatdan o'tish
  function viewLogin(q) {
    if (S.user) throw { redirect: '/' };
    return '<div class="auth panel"><h1 style="margin-bottom:12px">Kirish</h1><form class="form one" data-form="login" data-next="' + esc(q.get('next') || '') + '"><label>Telefon<input name="phone" required autocomplete="username" placeholder="+998 90 123 45 67"></label><label>Parol<input name="password" type="password" required autocomplete="current-password"></label><button class="btn" type="submit">Kirish</button></form><p class="muted small" style="margin-top:12px">Hisobingiz yo\'qmi? <a href="#/register">Ro\'yxatdan o\'ting</a></p></div>';
  }
  function viewRegister(q) {
    if (S.user) throw { redirect: '/' };
    const role = ROLE[q.get('role')] && q.get('role') !== 'admin' ? q.get('role') : 'xaridor';
    return '<div class="auth panel"><h1 style="margin-bottom:12px">Ro\'yxatdan o\'tish</h1><form class="form one" data-form="register">' +
      '<label>Men kimman<select name="role" data-roleswitch>' + ['xaridor', 'hunarmand', 'firma', 'agent'].map((r) => '<option value="' + r + '"' + (r === role ? ' selected' : '') + '>' + ROLE[r] + '</option>').join('') + '</select></label>' +
      '<label>Ism<input name="name" required minlength="2" autocomplete="name"></label>' +
      '<label>Telefon<input name="phone" required autocomplete="username" placeholder="+998 90 123 45 67"></label>' +
      '<label>Parol (kamida 8 ta, harf va raqam)<input name="password" type="password" required minlength="8" autocomplete="new-password"></label>' +
      '<label data-for="firma"' + (role === 'firma' ? '' : ' hidden') + '>Firma nomi<input name="company"></label>' +
      '<label data-for="hunarmand agent"' + (role === 'hunarmand' || role === 'agent' ? '' : ' hidden') + '>Hudud<select name="region">' + opts(S.meta.regions, 'Buxoro') + '</select></label>' +
      '<label data-for="hunarmand"' + (role === 'hunarmand' ? '' : ' hidden') + '>Hunar yo\'nalishi<select name="craft">' + opts(S.meta.categories, '') + '</select></label>' +
      '<label data-for="hunarmand"' + (role === 'hunarmand' ? '' : ' hidden') + '>O\'zingiz haqingizda<textarea name="bio" maxlength="500"></textarea></label>' +
      '<label data-for="hunarmand"' + (role === 'hunarmand' ? '' : ' hidden') + '>Agent telefoni (bo\'lsa)<input name="agent_phone" placeholder="+998 ..."></label>' +
      '<button class="btn" type="submit">Ro\'yxatdan o\'tish</button><p class="muted small">Hunarmand va agent hisoblari admin tasdig\'idan keyin to\'liq ishlaydi.</p></form></div>';
  }
  async function afterAuth(user, next) {
    S.user = user; renderHeader();
    const home = { admin: '/admin', hunarmand: '/maker', agent: '/agent', firma: '/requests' }[user.role];
    go(next || home || '/');
  }

  // ------------------------------------------------------------ marshrutlash
  const routes = [
    [/^\/?$/, viewCatalog], [/^\/p\/(\d+)$/, viewProduct], [/^\/cart$/, viewCart], [/^\/login$/, viewLogin],
    [/^\/register$/, viewRegister], [/^\/orders$/, viewOrders], [/^\/requests$/, viewRequests], [/^\/maker$/, viewMaker],
    [/^\/agent$/, viewAgent], [/^\/admin(?:\/(\w+))?$/, viewAdmin],
  ];
  let routeSeq = 0;
  async function route() {
    const seq = ++routeSeq; S.img = null;
    const h = location.hash.slice(1) || '/'; const parts = h.split('?'); const q = new URLSearchParams(parts[1] || '');
    renderHeader();
    for (const [rx, fn] of routes) {
      const m = parts[0].match(rx); if (!m) continue;
      try {
        const html = await fn(q, ...m.slice(1));
        if (seq === routeSeq) { app.innerHTML = html; window.scrollTo(0, 0); }
      } catch (e) {
        if (e && e.redirect) { go(e.redirect); return; }
        if (e && e.status === 401) { S.user = null; renderHeader(); go('/login'); return; }
        if (seq === routeSeq) app.innerHTML = '<div class="notice warn">' + esc((e && e.message) || 'Xatolik yuz berdi') + '</div><p><a href="#/">Katalogga qaytish</a></p>';
      }
      return;
    }
    app.innerHTML = '<p class="empty">Sahifa topilmadi. <a href="#/">Katalog</a></p>';
  }

  // ------------------------------------------------------------ tugmalar (event delegation)
  const acts = {
    async logout() { await api('POST', '/api/logout', {}); S.user = null; renderHeader(); go('/'); toast('Tizimdan chiqdingiz'); },
    addcart(el) {
      const e = document.getElementById('qty'); const q = e ? Math.max(1, num(e.value)) : 1;
      S.cart[el.dataset.id] = (S.cart[el.dataset.id] || 0) + q; saveCart(); toast("Savatga qo'shildi");
    },
    cartinc(el) { S.cart[el.dataset.id] = (S.cart[el.dataset.id] || 0) + 1; saveCart(); return route(); },
    cartdec(el) { S.cart[el.dataset.id] = (S.cart[el.dataset.id] || 1) - 1; if (S.cart[el.dataset.id] < 1) delete S.cart[el.dataset.id]; saveCart(); return route(); },
    cartdel(el) { delete S.cart[el.dataset.id]; saveCart(); return route(); },
    async order(el) {
      const op = el.dataset.op, id = el.dataset.id;
      if ((op === 'cancel' || op === 'reject') && !confirm('Buyurtmani bekor qilasizmi? Pul xaridorga qaytariladi.')) return;
      if (op === 'confirm' && !confirm("Mahsulotni olganingizni tasdiqlaysizmi? Pul hunarmandga o'tkaziladi.")) return;
      if (op === 'pay') await api('POST', '/api/orders/' + id + '/pay', {}); else await api('POST', '/api/orders/' + id + '/action', { action: op });
      toast(op === 'pay' ? "To'lov qabul qilindi (test)" : 'Bajarildi'); return route();
    },
    async aidesc(el) {
      const f = el.closest('form'); const d = fd(f);
      if (!d.name || d.name.length < 2) { toast('Avval mahsulot nomini yozing', true); return; }
      const r = await api('POST', '/api/ai/describe', { name: d.name, category: d.category, notes: d.description });
      f.querySelector('[name=description]').value = r.description;
      const sel = f.querySelector('[name=category]'); const changed = r.category !== d.category;
      if (changed) sel.value = r.category;
      const box = document.getElementById('aibox'); box.hidden = false;
      box.textContent = (r.source === 'ai' ? 'AI yozdi. ' : 'Shablon asosida yozildi. ') + (changed ? 'Turi "' + r.category + '" deb o\'zgartirildi. ' : '') + r.message;
    },
    async aiprice(el) {
      const f = el.closest('form'); const d = fd(f);
      const r = await api('GET', '/api/ai/price?category=' + encodeURIComponent(d.category));
      const box = document.getElementById('aibox'); box.hidden = false;
      box.textContent = (r.range ? "Tavsiya oralig'i: " + som(r.range[0]) + ' dan ' + som(r.range[1]) + ' gacha (o\'rtacha ' + som(r.median) + '). ' : '') + r.message + ' Talab: ' + r.demand + '.' + (r.open_requests ? ' Ochiq ulgurji so\'rov: ' + r.open_requests + '.' : '');
    },
    async aimatch(el) {
      const r = await api('GET', '/api/requests/' + el.dataset.id + '/matches');
      document.getElementById('ai-m' + el.dataset.id).innerHTML = '<div class="notice"><b>AI tavsiya qilgan ustalar</b> <span class="muted small">(qaror sizniki)</span>' + (r.matches.length ? r.matches.map((m) => '<div class="row"><div class="l"><b>' + esc(m.name) + '</b> <span class="muted small">' + esc(m.region) + ' · ' + esc(m.craft) + '</span><p class="small muted">' + m.why.map(esc).join(', ') + (m.offered ? ' · taklif yuborgan' : '') + '</p></div><span class="badge lime">' + m.score + ' / 100</span></div>').join('') : '<p class="muted">Mos usta topilmadi.</p>') + '</div>';
    },
    async translate(el) {
      const box = document.getElementById('ptr'); const src = document.getElementById('pdesc');
      if (el.dataset.lang === 'uz' && box.dataset.orig === '1') { box.hidden = true; }
      const r = await api('POST', '/api/ai/translate', { text: src.innerText, target: el.dataset.lang });
      box.hidden = false; box.dataset.orig = '1'; box.textContent = r.text + '  (' + r.note + ')';
    },
    async ptoggle(el) { await api('PATCH', '/api/maker/products/' + el.dataset.id, { visible: el.dataset.show === '1' }); toast('Saqlandi'); return route(); },
    async reqcancel(el) { if (!confirm("So'rovni bekor qilasizmi?")) return; await api('POST', '/api/requests/' + el.dataset.id + '/cancel', {}); toast("So'rov bekor qilindi"); return route(); },
    async review(el) { await api('POST', '/api/admin/review', { type: el.dataset.type, id: num(el.dataset.id), decision: el.dataset.decision }); toast(el.dataset.decision === 'approve' ? 'Tasdiqlandi' : 'Rad etildi'); return route(); },
    async ledgerpaid(el) { await api('POST', '/api/admin/ledger/' + el.dataset.id + '/paid', {}); toast("To'langan deb belgilandi"); return route(); },
    async userstatus(el) { if (el.dataset.status === 'blocked' && !confirm('Foydalanuvchini bloklaysizmi?')) return; await api('POST', '/api/admin/users/' + el.dataset.id + '/status', { status: el.dataset.status }); toast('Saqlandi'); return route(); },
  };
  const forms = {
    filter(f) { const d = fd(f); const p = new URLSearchParams(); ['cat', 'region', 'q'].forEach((k) => { if (d[k]) p.set(k, d[k]); }); go('/?' + p); },
    async login(f) { const d = fd(f); const r = await api('POST', '/api/login', { phone: d.phone, password: d.password }); await afterAuth(r.user, f.dataset.next); toast('Xush kelibsiz'); },
    async register(f) {
      const d = fd(f); const b = { role: d.role, name: d.name, phone: d.phone, password: d.password };
      if (d.role === 'firma') b.company = d.company;
      if (d.role === 'hunarmand') { b.region = d.region; b.craft = d.craft; b.bio = d.bio; b.agent_phone = d.agent_phone; }
      if (d.role === 'agent') b.region = d.region;
      const r = await api('POST', '/api/register', b); await afterAuth(r.user); toast("Ro'yxatdan o'tdingiz");
    },
    async checkout(f) {
      const d = fd(f); const items = Object.keys(S.cart).map((id) => ({ product_id: num(id), qty: S.cart[id] }));
      const r = await api('POST', '/api/checkout', { items, address: d.address, phone: d.phone, note: d.note });
      let failed = 0;
      for (const o of r.orders) { try { await api('POST', '/api/orders/' + o.id + '/pay', {}); } catch (e) { failed++; } }
      S.cart = {}; saveCart(); go('/orders');
      toast(failed ? "Buyurtma yaratildi, to'lov to'liq o'tmadi. Buyurtmalar sahifasida to'lang" : "Buyurtma qabul qilindi. To'lov platformada saqlanmoqda", !!failed);
    },
    async 'product-new'(f) {
      const d = fd(f);
      await api('POST', '/api/maker/products', { name: d.name, category: d.category, price: num(d.price), stock: num(d.stock), description: d.description, image: S.img || undefined });
      toast('Moderatsiyaga yuborildi'); return route();
    },
    async 'product-edit'(f) { const d = fd(f); await api('PATCH', '/api/maker/products/' + f.dataset.id, { price: num(d.price), stock: num(d.stock) }); toast('Saqlandi'); return route(); },
    async rfq(f) {
      const d = fd(f);
      await api('POST', '/api/requests', { category: d.category, title: d.title, qty: num(d.qty), budget: num(d.budget), deadline: d.deadline, note: d.note });
      toast("So'rov yuborildi"); return route();
    },
    async offer(f) { const d = fd(f); await api('POST', '/api/requests/' + f.dataset.id + '/offers', { price: num(d.price), lead_days: num(d.lead_days), note: d.note }); toast('Taklif yuborildi'); return route(); },
    async accept(f) {
      const d = fd(f); await api('POST', '/api/requests/' + f.dataset.id + '/accept', { offer_id: num(f.dataset.offer), address: d.address, phone: d.phone });
      toast("Ulgurji buyurtma yaratildi. Buyurtmalar bo'limida to'lang"); go('/orders');
    },
    async review(f) { const d = fd(f); await api('POST', '/api/orders/' + f.dataset.id + '/review', { rating: num(d.rating), comment: d.comment }); toast('Rahmat! Baho saqlandi'); return route(); },
    async 'agent-maker'(f) { const d = fd(f); await api('POST', '/api/agent/makers', d); toast('Admin tasdig\'iga yuborildi'); return route(); },
    async settings(f) { const d = fd(f); await api('PUT', '/api/admin/settings', d); toast('Stavkalar saqlandi'); return route(); },
  };

  async function guarded(fn, el) {
    if (el && el.disabled) return;
    if (el) el.disabled = true;
    try { await fn(); } catch (e) {
      if (e && e.status === 401) { S.user = null; renderHeader(); go('/login'); toast('Sessiya tugadi. Qayta kiring', true); } else toast((e && e.message) || 'Xatolik yuz berdi', true);
    } finally { if (el && el.isConnected) el.disabled = false; }
  }
  document.addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-act]'); if (!el || !acts[el.dataset.act]) return;
    ev.preventDefault(); guarded(() => acts[el.dataset.act](el), el);
  });
  document.addEventListener('submit', (ev) => {
    const f = ev.target; const h = f.dataset && f.dataset.form; if (!h || !forms[h]) return;
    ev.preventDefault(); const btn = f.querySelector('button[type="submit"]'); guarded(() => forms[h](f), btn);
  });
  document.addEventListener('change', async (ev) => {
    const t = ev.target;
    if (t.matches && t.matches('[data-roleswitch]')) {
      const form = t.form;
      form.querySelectorAll('[data-for]').forEach((l) => { l.hidden = l.dataset.for.split(' ').indexOf(t.value) < 0; });
    }
    if (t.matches && t.matches('input[data-img-for]') && t.files && t.files[0]) {
      guarded(async () => {
        const data = await readImage(t.files[0]);
        await api('PATCH', '/api/maker/products/' + t.dataset.imgFor, { image: data });
        toast('Rasm saqlandi. Admin tasdiqlagach katalogda chiqadi');
        return route();
      });
      return;
    }
    if (t.matches && t.matches('input[data-img]') && t.files && t.files[0]) {
      try {
        S.img = await readImage(t.files[0]);
        const p = document.getElementById('imgprev'); if (p) { p.src = S.img; p.hidden = false; }
      } catch (e) { S.img = null; toast(e.message, true); }
    }
  });
  function readImage(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onerror = () => reject(new Error("Fayl o'qilmadi"));
      fr.onload = () => {
        const im = new Image();
        im.onerror = () => reject(new Error("Rasm o'qilmadi"));
        im.onload = () => {
          const k = Math.min(1, 900 / Math.max(im.width, im.height));
          const w = Math.round(im.width * k), h = Math.round(im.height * k);
          const c = document.createElement('canvas'); c.width = w; c.height = h;
          const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, w, h); x.drawImage(im, 0, 0, w, h);
          resolve(c.toDataURL('image/jpeg', 0.82));
        };
        im.src = fr.result;
      };
      fr.readAsDataURL(file);
    });
  }

  // ------------------------------------------------------------ ishga tushirish
  async function boot() {
    try {
      S.meta = await api('GET', '/api/meta');
      S.user = (await api('GET', '/api/me')).user;
    } catch (e) {
      app.innerHTML = '<div class="notice warn">Serverga ulanib bo\'lmadi. Sahifani yangilang.</div>'; return;
    }
    window.addEventListener('hashchange', route);
    route();
  }
  boot();
})();
