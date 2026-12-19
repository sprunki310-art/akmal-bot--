/* Новогодняя тема: только украшения. Ничего из логики магазина не меняет:
   читает DOM, добавляет декоративные элементы (pointer-events:none) и слушает ответы apiFetch,
   чтобы после успешной покупки показать салют. Выключается флагом NY_THEME в index.html. */
(function () {
  'use strict';
  if (!window.NY_THEME) return;
  var root = document.documentElement;
  if (!root.hasAttribute('data-ny')) root.setAttribute('data-ny', '');

  var FX_KEY = 'akmal_ny_fx';
  var reducedMq = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  function fxEnabled() { return root.getAttribute('data-ny-fx') !== 'off' && !reducedMq.matches; }
  function lang() { try { return currentLang === 'uz' ? 'uz' : 'ru'; } catch (e) { return 'ru'; } }
  function svgEl(html) { var d = document.createElement('div'); d.innerHTML = html.trim(); return d.firstChild; }
  var DPR = Math.min(window.devicePixelRatio || 1, 1.5);

  /* ── Тема Telegram: цвета шапки и, если пользователь сам не выбирал, светлая/тёмная ── */
  var tgApp = window.Telegram && window.Telegram.WebApp;
  try {
    if (typeof THEME_COLORS === 'object') { THEME_COLORS.light = '#EEF4FD'; THEME_COLORS.dark = '#06112B'; }
    var saved = null; try { saved = localStorage.getItem('akmal_theme'); } catch (e) {}
    if (typeof applyTheme === 'function') {
      if (!saved && tgApp && tgApp.colorScheme) applyTheme(tgApp.colorScheme === 'dark' ? 'dark' : 'light', false);
      else applyTheme(currentTheme(), false);
      if (tgApp && tgApp.onEvent) tgApp.onEvent('themeChanged', function () {
        var s = null; try { s = localStorage.getItem('akmal_theme'); } catch (e) {}
        if (!s) applyTheme(tgApp.colorScheme === 'dark' ? 'dark' : 'light', false);
      });
    }
  } catch (e) {}

  /* ── Слои ── */
  function layer(tag, id) {
    var el = document.createElement(tag); el.id = id; el.className = 'ny-layer'; el.setAttribute('aria-hidden', 'true');
    document.body.appendChild(el); return el;
  }
  var snowCanvas = layer('canvas', 'nySnow');
  var fxCanvas = layer('canvas', 'nyFx');
  var sparks = layer('div', 'nySparks');
  // снег позади приложения
  document.body.insertBefore(snowCanvas, document.body.firstChild);

  /* ── Снег: три слоя глубины, 30 кадров/с, пауза в фоне ── */
  var snow = { ctx: snowCanvas.getContext('2d'), flakes: [], w: 0, h: 0, raf: 0, last: 0, color: '244,248,255' };
  function snowResize() {
    snow.w = window.innerWidth; snow.h = window.innerHeight;
    snowCanvas.width = Math.round(snow.w * DPR); snowCanvas.height = Math.round(snow.h * DPR);
    snow.ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    var total = Math.min(110, Math.round(snow.w * snow.h / 7000));
    snow.flakes = [];
    var layers = [[0.5, 0.6, 1.2, 0.25, 0.5, 0.35], [0.35, 1.2, 2.0, 0.5, 0.9, 0.6], [0.15, 2.0, 3.2, 0.9, 1.4, 0.85]];
    layers.forEach(function (L) {
      for (var i = 0; i < Math.round(total * L[0]); i++) snow.flakes.push({
        x: Math.random() * snow.w, y: Math.random() * snow.h, r: L[1] + Math.random() * (L[2] - L[1]),
        v: L[3] + Math.random() * (L[4] - L[3]), a: L[5], ph: Math.random() * 6.28, sw: 0.3 + Math.random() * 0.7
      });
    });
  }
  function snowFrame(t) {
    snow.raf = requestAnimationFrame(snowFrame);
    if (t - snow.last < 33) return;
    var dt = Math.min(3, (t - snow.last) / 16.7 || 1); snow.last = t;
    var c = snow.ctx, f, i, light = root.getAttribute('data-theme') !== 'dark';
    c.clearRect(0, 0, snow.w, snow.h);
    c.fillStyle = light ? 'rgb(120,150,205)' : 'rgb(' + snow.color + ')';
    for (i = 0; i < snow.flakes.length; i++) {
      f = snow.flakes[i];
      f.y += f.v * dt; f.ph += 0.02 * dt; f.x += Math.sin(f.ph) * f.sw * 0.35 * dt;
      if (f.y > snow.h + 4) { f.y = -4; f.x = Math.random() * snow.w; }
      if (f.x > snow.w + 4) f.x = -4; else if (f.x < -4) f.x = snow.w + 4;
      c.globalAlpha = light ? f.a * 0.7 : f.a;
      c.beginPath(); c.arc(f.x, f.y, f.r, 0, 6.283); c.fill();
    }
    c.globalAlpha = 1;
  }
  function snowStart() { if (!snow.raf && fxEnabled() && !document.hidden) { snow.last = 0; snow.raf = requestAnimationFrame(snowFrame); } }
  function snowStop() { if (snow.raf) cancelAnimationFrame(snow.raf); snow.raf = 0; snow.ctx.clearRect(0, 0, snow.w, snow.h); }
  snowResize();
  var resizeT; window.addEventListener('resize', function () { clearTimeout(resizeT); resizeT = setTimeout(function () { snowResize(); buildGarlands(); }, 150); });
  document.addEventListener('visibilitychange', function () { document.hidden ? snowStop() : snowStart(); });

  /* ── Гирлянды ── */
  var BULBS = ['#FF4D5E', '#FFD66B', '#3DDC97', '#6FB7FF', '#FF9A3D'];
  function garland(host) {
    var g = host.querySelector(':scope > .ny-garland');
    if (!g) { g = document.createElement('div'); g.className = 'ny-garland'; g.setAttribute('aria-hidden', 'true'); host.appendChild(g); }
    var w = host.clientWidth || window.innerWidth;
    if (g._w === w) return; g._w = w;
    var swag = w < 360 ? 90 : 110, n = Math.max(1, Math.round(w / swag)), sw = w / n, sag = 9, d = 'M0 2', html = '', k = 0;
    for (var i = 0; i < n; i++) {
      var x0 = i * sw; d += ' Q' + (x0 + sw / 2).toFixed(1) + ' ' + (2 + sag * 2) + ' ' + (x0 + sw).toFixed(1) + ' 2';
      for (var j = 1; j <= 3; j++) {
        var fr = j / 4, x = x0 + sw * fr, y = 2 + sag * 4 * fr * (1 - fr);
        html += '<i class="ny-bulb" style="left:' + x.toFixed(1) + 'px;top:' + (y + 1).toFixed(1) + 'px;--c:' + BULBS[k % BULBS.length] + ';--d:-' + ((k * 0.37) % 2.4).toFixed(2) + 's"></i>';
        k++;
      }
    }
    g.innerHTML = '<svg viewBox="0 0 ' + w + ' 22" preserveAspectRatio="none"><path class="ny-wire" d="' + d + '"/></svg>' + html;
  }
  function buildGarlands() { document.querySelectorAll('.page .header').forEach(function (h) { h.querySelectorAll(':scope > .ny-garland').forEach(function (g) { g._w = 0; }); garland(h); }); }

  /* ── Шапка Деда Мороза на логотипе ── */
  var HAT = '<svg class="ny-hat" viewBox="0 0 34 30" aria-hidden="true"><path d="M4 22C6 10 14 3 24 4c4 .4 6 4 5 8-1-2-3-3-5-2 1 4 1 8 0 12z" fill="#D7263D"/><path d="M8 21c4-9 9-14 16-14" stroke="#A3142A" stroke-width="2" fill="none" opacity=".5"/><rect x="2" y="20" width="25" height="7" rx="3.5" fill="#F4F8FF"/><circle cx="29" cy="12" r="3.6" fill="#F4F8FF"/></svg>';
  function decorateLogos() {
    document.querySelectorAll('.logo').forEach(function (l) {
      if (l.querySelector('.ny-hat')) return;
      var img = l.querySelector('.logo-mark-img');
      if (img && /akmal-logo/.test(img.getAttribute('src') || '')) l.insertBefore(svgEl(HAT), l.firstChild);
    });
  }

  /* ── Ёлка с подарками и обратный отсчёт на главной ── */
  var TREE = '<svg class="ny-tree" viewBox="0 0 132 162" aria-hidden="true">' +
    '<defs><linearGradient id="nyPine" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1FA578"/><stop offset="1" stop-color="#0A4E3A"/></linearGradient>' +
    '<radialGradient id="nyStarG"><stop offset="0" stop-color="#FFF6D0"/><stop offset="1" stop-color="#E2B04A"/></radialGradient></defs>' +
    '<rect x="60" y="120" width="12" height="14" rx="2" fill="#5B3A1E"/>' +
    '<path d="M66 20L38 58h12L28 88h14L16 124h100L90 88h14L82 58h12z" fill="url(#nyPine)"/>' +
    '<path d="M44 56q22 10 44 0M34 86q32 14 64 0M24 120q42 14 84 0" stroke="#EBC56F" stroke-width="1.6" fill="none" opacity=".9"/>' +
    '<circle class="tw" cx="52" cy="66" r="3.6" fill="#FF4D5E"/><circle class="tw d1" cx="80" cy="70" r="3.4" fill="#FFD66B"/>' +
    '<circle class="tw d2" cx="44" cy="98" r="3.8" fill="#6FB7FF"/><circle class="tw d3" cx="70" cy="94" r="3.6" fill="#FF4D5E"/>' +
    '<circle class="tw d1" cx="92" cy="104" r="3.6" fill="#FFD66B"/><circle class="tw" cx="58" cy="112" r="3.4" fill="#3DDC97"/>' +
    '<circle class="tw d3" cx="34" cy="116" r="3.2" fill="#FFD66B"/><circle class="tw d2" cx="100" cy="118" r="3.2" fill="#FF4D5E"/>' +
    '<g class="ny-star"><path d="M66 3l3.5 7.2 7.9 1.1-5.7 5.6 1.4 7.9L66 21l-7.1 3.8 1.4-7.9-5.7-5.6 7.9-1.1z" fill="url(#nyStarG)" stroke="#FFF2C4" stroke-width=".8"/></g>' +
    '<rect x="22" y="128" width="26" height="22" rx="2.5" fill="#D7263D"/><rect x="33" y="128" width="4" height="22" fill="#EBC56F"/><rect x="22" y="136" width="26" height="4" fill="#EBC56F"/>' +
    '<path d="M35 128c-6-7-12-3-6 0zM35 128c6-7 12-3 6 0z" fill="#EBC56F"/>' +
    '<rect x="52" y="134" width="22" height="16" rx="2.5" fill="#EBC56F"/><rect x="61" y="134" width="4" height="16" fill="#13805E"/>' +
    '<rect x="80" y="124" width="30" height="26" rx="2.5" fill="#13805E"/><rect x="93" y="124" width="4" height="26" fill="#F4F8FF"/><rect x="80" y="134" width="30" height="4" fill="#F4F8FF"/>' +
    '<path d="M95 124c-7-8-14-3-7 0zM95 124c7-8 14-3 7 0z" fill="#F4F8FF"/></svg>';
  var SPRIG = '<svg class="ny-sprig tl" viewBox="0 0 70 44" aria-hidden="true"><path d="M2 8C20 14 40 22 66 40" stroke="#5B3A1E" stroke-width="2" fill="none"/>' +
    '<g stroke="#1FA578" stroke-width="2.2" stroke-linecap="round"><path d="M10 11l-4 8M10 11l2-9M20 15l-4 9M20 15l3-9M30 20l-3 9M30 20l4-9M40 26l-2 9M40 26l5-8M50 32l-1 8M50 32l6-6"/></g>' +
    '<circle cx="24" cy="26" r="4" fill="#D7263D"/><circle cx="25.5" cy="24.5" r="1.2" fill="#fff" opacity=".7"/><circle cx="46" cy="38" r="3.4" fill="#EBC56F"/></svg>';
  var hero = null;
  function buildHero() {
    var home = document.getElementById('page-home'), card = home && home.querySelector('.balance-card');
    if (!card || document.getElementById('nyHero')) return;
    hero = document.createElement('section');
    hero.id = 'nyHero'; hero.className = 'ny-hero';
    hero.innerHTML = SPRIG + '<div class="ny-hero-text"><div class="ny-hero-kicker" id="nyKicker"></div><div class="ny-hero-title" id="nyTitle"></div>' +
      '<div class="ny-countdown" id="nyCountdown" aria-live="off"><div><b id="nyD">0</b><span id="nyDl"></span></div><div><b id="nyH">00</b><span id="nyHl"></span></div>' +
      '<div><b id="nyM">00</b><span id="nyMl"></span></div><div><b id="nyS">00</b><span id="nySl"></span></div></div></div>' + TREE;
    home.insertBefore(hero, card);
  }
  var T = {
    ru: { kick: 'Akmal\'s Stars · ', title: 'До Нового года', done: 'С Новым годом!', d: 'дн', h: 'час', m: 'мин', s: 'сек',
          fx: 'Новогодние эффекты', fxd: 'Снег, гирлянды и салют' },
    uz: { kick: 'Akmal\'s Stars · ', title: 'Yangi yilgacha', done: 'Yangi yil muborak!', d: 'kun', h: 'soat', m: 'daq', s: 'son',
          fx: 'Yangi yil effektlari', fxd: 'Qor, gulchambar va salyut' }
  };
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function setText(id, v) { var el = document.getElementById(id); if (el && el.textContent !== String(v)) el.textContent = v; }
  function tick() {
    var t = T[lang()], now = new Date(), y = now.getFullYear();
    var celebrating = now.getMonth() === 0 && now.getDate() <= 14;
    var target = new Date(celebrating ? y : y + 1, 0, 1, 0, 0, 0);
    setText('nyKicker', t.kick + (celebrating ? y : y + 1));
    var cd = document.getElementById('nyCountdown');
    if (celebrating) { setText('nyTitle', t.done); if (cd) cd.style.display = 'none'; }
    else {
      if (cd) cd.style.display = '';
      var s = Math.max(0, Math.floor((target - now) / 1000));
      setText('nyTitle', t.title);
      setText('nyD', Math.floor(s / 86400)); setText('nyH', pad(Math.floor(s / 3600) % 24));
      setText('nyM', pad(Math.floor(s / 60) % 60)); setText('nyS', pad(s % 60));
      setText('nyDl', t.d); setText('nyHl', t.h); setText('nyMl', t.m); setText('nySl', t.s);
    }
    setText('nyFxLabel', t.fx); setText('nyFxDesc', t.fxd);
  }

  /* ── Кнопка отключения эффектов в профиле ── */
  function buildFxToggle() {
    var list = document.querySelector('#page-profile .profile-actions');
    if (!list || document.getElementById('nyFxRow')) return;
    var row = document.createElement('div');
    row.className = 'profile-action'; row.id = 'nyFxRow'; row.setAttribute('role', 'switch'); row.tabIndex = 0;
    row.innerHTML = '<div class="pa-icon" style="display:flex;align-items:center;justify-content:center;">' +
      '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" style="color:var(--ny-gold)"><path d="M12 2v20M3.3 7l17.4 10M3.3 17L20.7 7M12 2l-2.5 2.5M12 2l2.5 2.5M12 22l-2.5-2.5M12 22l2.5-2.5"/></svg></div>' +
      '<div><div class="pa-label" id="nyFxLabel"></div><div class="pa-desc" id="nyFxDesc"></div></div><span class="ny-fx-switch" id="nyFxSwitch"></span>';
    row.addEventListener('click', function () { setFx(root.getAttribute('data-ny-fx') === 'off'); });
    row.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); row.click(); } });
    list.appendChild(row);
    syncFxSwitch();
  }
  function syncFxSwitch() {
    var on = root.getAttribute('data-ny-fx') !== 'off', sw = document.getElementById('nyFxSwitch'), row = document.getElementById('nyFxRow');
    if (sw) sw.classList.toggle('on', on);
    if (row) row.setAttribute('aria-checked', on ? 'true' : 'false');
  }
  function setFx(on) {
    if (on) root.removeAttribute('data-ny-fx'); else root.setAttribute('data-ny-fx', 'off');
    try { localStorage.setItem(FX_KEY, on ? 'on' : 'off'); } catch (e) {}
    syncFxSwitch();
    on ? snowStart() : snowStop();
    try { if (tgApp && tgApp.HapticFeedback) tgApp.HapticFeedback.selectionChanged(); } catch (e) {}
  }
  try { if (localStorage.getItem(FX_KEY) === 'off') root.setAttribute('data-ny-fx', 'off'); } catch (e) {}
  if (reducedMq.addEventListener) reducedMq.addEventListener('change', function () { fxEnabled() ? snowStart() : snowStop(); });

  /* ── Иконки категорий и плавное появление динамических карточек ── */
  var CARD_SEL = '.svc-card,.pop-card,.prod-card,.game-card,.tier-card';
  function tagCards(scope) {
    (scope || document).querySelectorAll(CARD_SEL).forEach(function (c) {
      if (c.hasAttribute('data-ny-cat')) return;
      var img = c.querySelector('img'), src = img ? (img.getAttribute('src') || '') : '';
      var cat = c.classList.contains('tier-card') || /(^|\/)premium\.png/i.test(src) ? 'crown' : /(^|\/)stars\.png/i.test(src) ? 'star' : 'gift';
      c.setAttribute('data-ny-cat', cat);
    });
  }
  var pending = false;
  var mo = new MutationObserver(function (muts) {
    if (fxEnabled()) muts.forEach(function (m) {
      m.addedNodes.forEach(function (n) {
        if (n.nodeType === 1 && n.parentElement && /^(sheetBody|gsBody|ordersContent|adminTabBody|miniModalBody)$/.test(n.parentElement.id) && !n.classList.contains('ny-reveal')) n.classList.add('ny-reveal');
      });
    });
    if (pending) return; pending = true;
    requestAnimationFrame(function () { pending = false; tagCards(); });
  });

  /* ── Искры при нажатии на карточку ── */
  var SPARK_COLORS = ['#FFE08A', '#EBC56F', '#FFFFFF', '#FF6B7A'];
  document.addEventListener('pointerdown', function (e) {
    if (!fxEnabled() || !e.target.closest) return;
    var card = e.target.closest(CARD_SEL + ',.sheet-btn,.topup-btn,.prod-card-btn');
    if (!card) return;
    for (var i = 0; i < 9; i++) {
      var s = document.createElement('i'), a = Math.random() * 6.283, r = 18 + Math.random() * 26;
      s.className = 'ny-spark';
      s.style.cssText = 'left:' + e.clientX + 'px;top:' + e.clientY + 'px;--c:' + SPARK_COLORS[i % 4] + ';--x:' + (Math.cos(a) * r).toFixed(1) + 'px;--y:' + (Math.sin(a) * r).toFixed(1) + 'px';
      sparks.appendChild(s);
    }
    setTimeout(function () { for (var k = 0; k < 9 && sparks.firstChild; k++) sparks.removeChild(sparks.firstChild); }, 750);
  }, { passive: true });

  /* ── Салют и конфетти после успешной оплаты ── */
  var fx = { ctx: fxCanvas.getContext('2d'), parts: [], raf: 0, until: 0, last: 0 };
  var FW_COLORS = ['#FFD66B', '#FF4D5E', '#3DDC97', '#6FB7FF', '#FFFFFF', '#EBC56F'];
  function burst(x, y) {
    var c = FW_COLORS[Math.floor(Math.random() * FW_COLORS.length)];
    for (var i = 0; i < 46; i++) {
      var a = (i / 46) * 6.283, sp = 2 + Math.random() * 2.6;
      fx.parts.push({ x: x, y: y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 1, decay: 0.012 + Math.random() * 0.01, c: c, r: 1.8, k: 'fw' });
    }
  }
  function celebrate() {
    if (!fxEnabled()) return;
    var w = window.innerWidth, h = window.innerHeight;
    fxCanvas.width = Math.round(w * DPR); fxCanvas.height = Math.round(h * DPR); fx.ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    for (var i = 0; i < 90; i++) fx.parts.push({ x: Math.random() * w, y: -20 - Math.random() * h * 0.5, vx: (Math.random() - 0.5) * 1.2, vy: 2 + Math.random() * 2.5,
      life: 1, decay: 0.006, c: FW_COLORS[i % FW_COLORS.length], r: 3 + Math.random() * 3, rot: Math.random() * 6, vr: (Math.random() - 0.5) * 0.3, k: 'cf' });
    [0, 380, 760, 1150, 1500].forEach(function (d) { setTimeout(function () { burst(w * (0.2 + Math.random() * 0.6), h * (0.15 + Math.random() * 0.3)); }, d); });
    fx.until = performance.now() + 3600;
    try { if (tgApp && tgApp.HapticFeedback) tgApp.HapticFeedback.notificationOccurred('success'); } catch (e) {}
    if (!fx.raf) fx.raf = requestAnimationFrame(fxFrame);
  }
  function fxFrame(t) {
    var c = fx.ctx, w = window.innerWidth, h = window.innerHeight;
    var dt = fx.last ? Math.min(4, (t - fx.last) / 16.7) : 1; fx.last = t;   // физика по времени: на 15 и 60 fps одинаково
    c.clearRect(0, 0, w, h);
    var hardStop = t > fx.until + 1200;
    fx.parts = hardStop ? [] : fx.parts.filter(function (p) {
      p.x += p.vx * dt; p.y += p.vy * dt;
      if (p.k === 'fw') { p.vy += 0.045 * dt; var fr = Math.pow(0.985, dt); p.vx *= fr; p.vy *= fr; }
      else { p.rot += p.vr * dt; p.x += Math.sin(p.rot) * 0.6 * dt; }
      p.life -= p.decay * dt;
      if (p.life <= 0 || p.y > h + 30) return false;
      c.globalAlpha = Math.max(0, Math.min(1, p.life));
      c.fillStyle = p.c;
      if (p.k === 'fw') { c.beginPath(); c.arc(p.x, p.y, p.r, 0, 6.283); c.fill(); }
      else { c.save(); c.translate(p.x, p.y); c.rotate(p.rot); c.fillRect(-p.r, -p.r * 0.45, p.r * 2, p.r * 0.9); c.restore(); }
      return true;
    });
    c.globalAlpha = 1;
    if (fx.parts.length || t < fx.until) fx.raf = requestAnimationFrame(fxFrame);
    else { fx.raf = 0; fx.last = 0; c.clearRect(0, 0, w, h); }
  }
  window.nyCelebrate = celebrate;

  // Успешная покупка: оборачиваем apiFetch, ответ возвращаем без изменений.
  var BUY_RE = /^\/api\/(buy\/(stars|premium)|games\/[a-z]+\/buy)\b/;
  try {
    if (typeof apiFetch === 'function') {
      var origApiFetch = apiFetch;
      apiFetch = function (url, options) {
        var p = origApiFetch.apply(this, arguments);
        if (typeof url === 'string' && BUY_RE.test(url)) {
          p.then(function (d) { if (d && d.ok && !d.error) setTimeout(celebrate, 150); }, function () {});
        }
        return p;
      };
    }
  } catch (e) {}

  /* ── Старт ── */
  function init() {
    decorateLogos(); buildHero(); buildGarlands(); buildFxToggle(); tagCards(); tick();
    setInterval(tick, 1000);
    mo.observe(document.body, { childList: true, subtree: true });
    snowStart();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
