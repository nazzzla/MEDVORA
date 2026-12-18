/* MEDVORA front-end core: theme, shell, drawer, modal, toast, command palette, notifications, forms. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const csrf = () => ($('meta[name="csrf-token"]') || {}).content || "";
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const MV = (window.MV = window.MV || {});
  MV.$ = $; MV.$$ = $$; MV.csrf = csrf;
  MV.icons = () => { if (window.lucide) window.lucide.createIcons(); };
  MV.rupiah = (v) => "Rp " + Math.round(Number(v) || 0).toLocaleString("id-ID");
  MV.num = (v) => Math.round(Number(v) || 0).toLocaleString("id-ID");
  MV.esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  MV.fetchJSON = async (url, opts = {}) => {
    const o = Object.assign({ headers: {} }, opts);
    o.headers["X-Requested-With"] = "fetch";
    o.headers["Accept"] = "application/json";
    if (o.method && o.method !== "GET") { o.headers["X-CSRFToken"] = csrf(); if (o.body && typeof o.body !== "string") { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.body); } }
    const r = await fetch(url, o);
    return r.json();
  };

  /* ---------- theme ---------- */
  const root = document.documentElement;
  const sysDark = window.matchMedia("(prefers-color-scheme: dark)");
  MV.theme = () => localStorage.getItem("mv-theme") || "system";
  MV.applyTheme = (mode) => {
    const eff = mode === "system" ? (sysDark.matches ? "dark" : "light") : mode;
    root.setAttribute("data-theme", eff);
    root.dataset.themeMode = mode;
    $$("[data-theme-label]").forEach((e) => (e.textContent = { light: "Terang", dark: "Gelap", system: "Sistem" }[mode]));
    $$("[data-theme-icon]").forEach((e) => { e.setAttribute("data-lucide", eff === "dark" ? "moon" : "sun"); });
    document.dispatchEvent(new CustomEvent("mv:theme", { detail: eff }));
  };
  MV.setTheme = (mode) => {
    localStorage.setItem("mv-theme", mode);
    MV.applyTheme(mode);
    if (!$("#themeToggle")) return;
    const ic = $("#themeToggle [data-theme-icon]");
    if (ic) { ic.outerHTML = `<i data-lucide="${root.dataset.theme === "dark" ? "moon" : "sun"}" data-theme-icon></i>`; MV.icons(); }
    fetch("/inventory/preferences/theme", { method: "POST", headers: { "X-CSRFToken": csrf(), "Content-Type": "application/json" }, body: JSON.stringify({ theme: mode }) }).catch(() => {});
  };
  sysDark.addEventListener("change", () => { if (MV.theme() === "system") MV.applyTheme("system"); });

  /* ---------- toast & confirm ---------- */
  MV.toast = (msg, type = "info", ms = 5200) => {
    let box = $(".toasts");
    if (!box) { box = document.createElement("div"); box.className = "toasts"; box.setAttribute("role", "status"); box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    const ic = { success: "check-circle-2", danger: "alert-octagon", warning: "alert-triangle", info: "info" }[type] || "info";
    const el = document.createElement("div");
    el.className = "toast " + type;
    el.innerHTML = `<i data-lucide="${ic}"></i><div class="tt">${MV.esc(msg)}</div><button aria-label="Tutup"><i data-lucide="x"></i></button>`;
    box.appendChild(el); MV.icons();
    const close = () => { el.style.opacity = 0; setTimeout(() => el.remove(), 180); };
    el.querySelector("button").onclick = close;
    if (ms) setTimeout(close, ms);
  };
  MV.confirm = (message, opts = {}) => new Promise((res) => {
    const m = $("#confirmModal");
    $("#confirmTitle").textContent = opts.title || "Konfirmasi tindakan";
    $("#confirmMsg").textContent = message;
    const ok = $("#confirmOk"); ok.textContent = opts.ok || "Ya, lanjutkan";
    ok.className = "btn " + (opts.danger ? "btn-danger" : "btn-primary");
    m.classList.add("open");
    const done = (v) => { m.classList.remove("open"); ok.onclick = cancel.onclick = null; res(v); };
    const cancel = $("#confirmCancel");
    ok.onclick = () => done(true); cancel.onclick = () => done(false);
    ok.focus();
  });

  /* ---------- shell ---------- */
  const sidebar = $("#sidebar");
  const collapsedKey = "mv-sidebar-collapsed";
  MV.toggleSidebar = () => {
    if (window.innerWidth <= 1024) { sidebar.classList.toggle("mobile-open"); $("#sbOverlay").classList.toggle("open", sidebar.classList.contains("mobile-open")); return; }
    const c = root.classList.toggle("sidebar-collapsed");
    localStorage.setItem(collapsedKey, c ? "1" : "0");
  };
  $$("[data-toggle-sidebar]").forEach((b) => b.addEventListener("click", MV.toggleSidebar));
  const sbOverlay = $("#sbOverlay"); if (sbOverlay) sbOverlay.addEventListener("click", MV.toggleSidebar);
  $$(".nav-group-btn").forEach((b) => b.addEventListener("click", () => {
    const g = b.closest(".nav-group"); g.classList.toggle("collapsed");
    const st = JSON.parse(localStorage.getItem("mv-nav") || "{}"); st[g.dataset.group] = g.classList.contains("collapsed"); localStorage.setItem("mv-nav", JSON.stringify(st));
    b.setAttribute("aria-expanded", String(!g.classList.contains("collapsed")));
  }));
  (function restoreNav() {
    const st = JSON.parse(localStorage.getItem("mv-nav") || "{}");
    $$(".nav-group").forEach((g) => { if (st[g.dataset.group] && !g.dataset.active) g.classList.add("collapsed"); });
  })();
  // tooltips in collapsed sidebar
  let tip;
  $$(".nav-link").forEach((a) => {
    a.addEventListener("mouseenter", () => {
      if (!root.classList.contains("sidebar-collapsed") || window.innerWidth <= 1024) return;
      tip = document.createElement("div"); tip.className = "tip"; tip.textContent = a.dataset.label; document.body.appendChild(tip);
      const r = a.getBoundingClientRect(); tip.style.left = r.right + 10 + "px"; tip.style.top = r.top + r.height / 2 - tip.offsetHeight / 2 + "px";
    });
    a.addEventListener("mouseleave", () => tip && tip.remove());
  });

  /* ---------- dropdowns ---------- */
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-dd]");
    $$(".dd-panel.open").forEach((p) => { if (!t || p !== t.parentElement.querySelector(".dd-panel")) p.classList.remove("open"); });
    if (t) { const p = t.parentElement.querySelector(".dd-panel"); p.classList.toggle("open"); t.setAttribute("aria-expanded", p.classList.contains("open")); if (t.dataset.dd === "notif") MV.loadNotifications(); }
  });

  /* ---------- modal ---------- */
  MV.openModal = (id, fill) => {
    const m = $("#" + id); if (!m) return;
    if (fill) Object.entries(fill).forEach(([k, v]) => { const el = $(`[name="${k}"]`, m); if (!el) return; if (el.type === "checkbox") el.checked = !!v && v !== "false"; else el.value = v ?? ""; });
    m.classList.add("open"); const f = $("input:not([type=hidden]),select,textarea", m); if (f) setTimeout(() => f.focus(), 40);
    MV.icons();
  };
  MV.closeModal = (m) => m.classList.remove("open");
  document.addEventListener("click", (e) => {
    const o = e.target.closest("[data-modal-open]");
    if (o) { e.preventDefault(); let fill = null; if (o.dataset.fill) { try { fill = JSON.parse(o.dataset.fill); } catch (_) {} } const t = $("#" + o.dataset.modalOpen + " [data-modal-title]"); if (t && o.dataset.title) t.textContent = o.dataset.title; MV.openModal(o.dataset.modalOpen, fill); }
    const c = e.target.closest("[data-modal-close]"); if (c) MV.closeModal(c.closest(".modal"));
    if (e.target.classList.contains("modal") && !e.target.querySelector(".cmdk")) MV.closeModal(e.target);
  });

  /* ---------- drawer ---------- */
  const drawer = $("#drawer"), dOverlay = $("#drawerOverlay");
  MV.closeDrawer = () => { drawer.classList.remove("open"); dOverlay.classList.remove("open"); document.body.style.overflow = ""; };
  MV.openDrawer = async (url, title) => {
    drawer.classList.add("open"); dOverlay.classList.add("open"); document.body.style.overflow = "hidden";
    const body = $("#drawerBody"); $("#drawerTitle").textContent = title || "Detail";
    body.innerHTML = '<div class="skeleton" style="height:90px;margin-bottom:14px"></div><div class="skeleton" style="height:220px;margin-bottom:14px"></div><div class="skeleton" style="height:160px"></div>';
    try {
      const sep = url.includes("?") ? "&" : "?";
      const r = await fetch(url + sep + "drawer=1", { headers: { "X-Requested-With": "fetch" } });
      if (!r.ok) throw new Error(r.status);
      body.innerHTML = await r.text();
      const t = $("[data-drawer-title]", body); if (t) $("#drawerTitle").textContent = t.dataset.drawerTitle;
      const full = $("#drawerFull"); full.href = url; full.classList.remove("hidden");
      MV.icons(); MV.initTrend && MV.initTrend(body);
      const rec = $("[data-recent]", body); if (rec) MV.addRecent(JSON.parse(rec.dataset.recent));
    } catch (err) { body.innerHTML = '<div class="empty"><div class="ic"><i data-lucide="alert-triangle"></i></div><strong>Gagal memuat detail</strong><span>Anda mungkin tidak memiliki izin atau sesi berakhir.</span></div>'; MV.icons(); }
  };
  document.addEventListener("click", (e) => {
    const d = e.target.closest("[data-drawer]");
    if (d && !e.target.closest("a:not([data-drawer]),button,form,input,select")) { e.preventDefault(); MV.openDrawer(d.dataset.drawer, d.dataset.title); }
    else if (d && d.tagName === "A") { e.preventDefault(); MV.openDrawer(d.dataset.drawer, d.dataset.title); }
    if (e.target.closest("[data-drawer-close]") || e.target === dOverlay) MV.closeDrawer();
  });

  /* ---------- recents ---------- */
  MV.recents = () => { try { return JSON.parse(localStorage.getItem("mv-recent") || "[]"); } catch (_) { return []; } };
  MV.addRecent = (r) => { const a = MV.recents().filter((x) => x.url !== r.url); a.unshift(r); localStorage.setItem("mv-recent", JSON.stringify(a.slice(0, 6))); };

  /* ---------- command palette ---------- */
  const cmdk = $("#cmdk");
  let cmdSel = 0, cmdItems = [], cmdTimer;
  const NAVS = window.MV_NAV || [];
  function renderCmd(groups) {
    const list = $("#cmdkList"); cmdItems = [];
    if (!groups.length) { list.innerHTML = '<div class="empty" style="padding:28px"><strong>Tidak ada hasil</strong><span>Coba kata kunci lain: kode barang, batch, PO, atau nama menu.</span></div>'; return; }
    list.innerHTML = groups.map((g) => `<div class="cmdk-group">${MV.esc(g.title)}</div>` + g.items.map((it) => { cmdItems.push(it); return `<a class="cmdk-item" href="${MV.esc(it.url)}" data-i="${cmdItems.length - 1}"><div class="ic"><i data-lucide="${MV.esc(it.icon || "arrow-right")}"></i></div><div><strong>${MV.esc(it.title)}</strong><span>${MV.esc(it.sub || "")}</span></div></a>`; }).join("")).join("");
    cmdSel = 0; markSel(); MV.icons();
  }
  function markSel() { $$(".cmdk-item").forEach((e, i) => { e.classList.toggle("sel", i === cmdSel); if (i === cmdSel) e.scrollIntoView({ block: "nearest" }); }); }
  async function runCmd(q) {
    q = q.trim().toLowerCase();
    const groups = [];
    if (!q) {
      const rc = MV.recents(); if (rc.length) groups.push({ title: "Terakhir dibuka", items: rc.map((r) => ({ title: r.title, sub: r.sub, url: r.url, icon: "history" })) });
      groups.push({ title: "Navigasi cepat", items: NAVS.slice(0, 8).map((n) => ({ title: n.label, sub: n.group, url: n.url, icon: "corner-down-right" })) });
      return renderCmd(groups);
    }
    const menus = NAVS.filter((n) => n.label.toLowerCase().includes(q)).slice(0, 5).map((n) => ({ title: n.label, sub: "Menu · " + n.group, url: n.url, icon: "layout-grid" }));
    if (menus.length) groups.push({ title: "Menu aplikasi", items: menus });
    if (q.length >= 2) {
      try {
        const r = await MV.fetchJSON("/inventory/api/search?q=" + encodeURIComponent(q));
        const by = {}; (r.results || []).forEach((x) => (by[x.group] = by[x.group] || []).push(x));
        Object.entries(by).forEach(([t, items]) => groups.push({ title: t, items }));
      } catch (_) {}
    }
    renderCmd(groups);
  }
  MV.openCmd = () => { cmdk.classList.add("open"); const i = $("#cmdkInput"); i.value = ""; i.focus(); runCmd(""); };
  MV.closeCmd = () => cmdk.classList.remove("open");
  if (cmdk) {
    $("#cmdkInput").addEventListener("input", (e) => { clearTimeout(cmdTimer); cmdTimer = setTimeout(() => runCmd(e.target.value), 160); });
    $("#cmdkInput").addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); cmdSel = Math.min(cmdItems.length - 1, cmdSel + 1); markSel(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); cmdSel = Math.max(0, cmdSel - 1); markSel(); }
      else if (e.key === "Enter") { e.preventDefault(); const it = cmdItems[cmdSel]; if (it) { MV.addRecent({ title: it.title, sub: it.sub, url: it.url }); location.href = it.url; } }
      else if (e.key === "Escape") MV.closeCmd();
    });
    cmdk.addEventListener("click", (e) => { if (e.target === cmdk) MV.closeCmd(); const a = e.target.closest(".cmdk-item"); if (a) { const it = cmdItems[a.dataset.i]; MV.addRecent({ title: it.title, sub: it.sub, url: it.url }); } });
  }
  $$("[data-open-cmd]").forEach((b) => b.addEventListener("click", MV.openCmd));
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); cmdk && (cmdk.classList.contains("open") ? MV.closeCmd() : MV.openCmd()); }
    if (e.key === "Escape") { MV.closeDrawer && MV.closeDrawer(); $$(".modal.open").forEach((m) => { if (m.id !== "cmdk") MV.closeModal(m); }); $$(".dd-panel.open").forEach((p) => p.classList.remove("open")); }
    const tag = (e.target.tagName || "").toLowerCase();
    if (!e.ctrlKey && !e.metaKey && !e.altKey && !["input", "textarea", "select"].includes(tag) && e.key === "?" ) { MV.toast("Pintasan: Ctrl+K cari · G lalu D dashboard · N barang baru · [ ] sidebar", "info", 6000); }
  });
  // quick action shortcuts (g then x)
  let gPending = false;
  document.addEventListener("keydown", (e) => {
    const tag = (e.target.tagName || "").toLowerCase(); if (["input", "textarea", "select"].includes(tag) || e.ctrlKey || e.metaKey) return;
    if (e.key === "g") { gPending = true; setTimeout(() => (gPending = false), 900); return; }
    if (gPending) { const map = { d: "/inventory/", i: "/inventory/items", s: "/inventory/stock", m: "/inventory/receipts", k: "/inventory/issues", r: "/inventory/requests", p: "/inventory/procurement/po" }; if (map[e.key]) location.href = map[e.key]; gPending = false; }
    if (e.key === "[") MV.toggleSidebar();
  });

  /* ---------- notifications ---------- */
  MV.loadNotifications = async () => {
    const box = $("#notifList"); if (!box) return;
    try {
      const r = await MV.fetchJSON("/inventory/api/notifications");
      const ic = { Tinggi: "alert-triangle", Sedang: "bell-ring", Rendah: "info" };
      box.innerHTML = r.items.length ? r.items.map((n) => `<a class="notif-item ${n.read ? "" : "unread"}" href="${MV.esc(n.link || "#")}" data-nid="${n.id}"><span class="badge ${n.priority === "Tinggi" ? "b-danger" : n.priority === "Sedang" ? "b-warning" : "b-info"}" style="height:22px"><i data-lucide="${ic[n.priority]}"></i></span><div><strong>${MV.esc(n.title)}</strong><span>${MV.esc(n.message || "")}</span></div></a>`).join("") : '<div class="empty" style="padding:28px"><strong>Tidak ada notifikasi</strong></div>';
      MV.setUnread(r.unread); MV.icons();
    } catch (_) { box.innerHTML = '<div class="empty"><strong>Gagal memuat</strong></div>'; }
  };
  MV.setUnread = (n) => { const b = $("#notifCount"); if (!b) return; b.textContent = n > 99 ? "99+" : n; b.classList.toggle("hidden", !n); };
  document.addEventListener("click", async (e) => {
    const a = e.target.closest(".notif-item[data-nid]");
    if (a) { MV.fetchJSON("/inventory/api/notifications/read", { method: "POST", body: { ids: [a.dataset.nid] } }); }
    if (e.target.closest("[data-read-all]")) { e.preventDefault(); const r = await MV.fetchJSON("/inventory/api/notifications/read", { method: "POST", body: { all: true } }); MV.setUnread(r.unread); MV.loadNotifications(); $$("[data-notif-row]").forEach((x) => x.classList.remove("unread")); MV.toast("Semua notifikasi ditandai dibaca.", "success"); }
    const one = e.target.closest("[data-read-one]"); if (one) { e.preventDefault(); const r = await MV.fetchJSON("/inventory/api/notifications/read", { method: "POST", body: { ids: [one.dataset.readOne] } }); MV.setUnread(r.unread); one.closest("[data-notif-row]").classList.remove("unread"); one.remove(); }
  });

  /* ---------- forms: confirm, double-submit protection ---------- */
  document.addEventListener("submit", async (e) => {
    const f = e.target; if (f.dataset.skip) return;
    if (f.dataset.confirm && !f._ok) {
      e.preventDefault();
      const ok = await MV.confirm(f.dataset.confirm, { danger: f.dataset.danger === "1", ok: f.dataset.ok, title: f.dataset.title });
      if (ok) { f._ok = true; (e.submitter ? f.requestSubmit(e.submitter) : f.requestSubmit()); }
      return;
    }
    if (f._busy) { e.preventDefault(); return; }
    f._busy = true;
    $$("button[type=submit],input[type=submit]", f).forEach((b) => b.classList.add("loading"));
    setTimeout(() => { f._busy = false; $$("button.loading", f).forEach((b) => b.classList.remove("loading")); }, 8000);
  });
  $$("[data-pw-toggle]").forEach((b) => b.addEventListener("click", () => { const i = b.parentElement.querySelector("input"); const show = i.type === "password"; i.type = show ? "text" : "password"; b.innerHTML = `<i data-lucide="${show ? "eye-off" : "eye"}"></i>`; b.setAttribute("aria-label", show ? "Sembunyikan password" : "Tampilkan password"); MV.icons(); }));
  // auto-submit filter selects
  $$("form[data-autosubmit] select, form[data-autosubmit] input[type=date]").forEach((el) => el.addEventListener("change", () => el.form.requestSubmit()));
  $$(".link-row[data-href]").forEach((r) => r.addEventListener("click", (e) => { if (e.target.closest("a,button,input,select,form")) return; location.href = r.dataset.href; }));

  /* ---------- line items ---------- */
  MV.initLines = (box) => {
    const body = $("tbody", box), tpl = $("template", box);
    const calc = () => {
      let total = 0, qty = 0;
      $$("tr", body).forEach((tr) => {
        const q = Number($("[data-q]", tr)?.value || 0), p = Number($("[data-p]", tr)?.value || 0);
        const sub = q * p; const out = $("[data-sub]", tr); if (out) out.textContent = MV.rupiah(sub); total += sub; qty += q;
      });
      const t = $("[data-total]", box); if (t) t.textContent = MV.rupiah(total);
      const tq = $("[data-totalqty]", box); if (tq) tq.textContent = MV.num(qty);
      const c = $("[data-count]", box); if (c) c.textContent = $$("tr", body).length;
    };
    const bind = (tr) => {
      const sel = $("select[data-item]", tr);
      if (sel) sel.addEventListener("change", () => {
        const o = sel.selectedOptions[0]; const p = $("[data-p]", tr);
        if (p && o && o.dataset.price && (!p.value || p.dataset.auto === "1")) { p.value = o.dataset.price; p.dataset.auto = "1"; }
        const u = $("[data-unit]", tr); if (u) u.textContent = o?.dataset.unit || "";
        const ex = $("[data-exp]", tr); if (ex && o) { const has = o.dataset.expiry === "1"; ex.disabled = !has; ex.required = has; if (!has) ex.value = ""; ex.placeholder = has ? "" : "Tanpa expiry"; }
        const av = $("[data-avail]", tr); if (av) MV.checkAvail && MV.checkAvail(tr);
        calc();
      });
      $$("input", tr).forEach((i) => i.addEventListener("input", () => { if (i.matches("[data-p]")) i.dataset.auto = "0"; calc(); if (i.matches("[data-q]")) MV.checkAvail && MV.checkAvail(tr); }));
      const rm = $("[data-remove]", tr); if (rm) rm.addEventListener("click", () => { if ($$("tr", body).length > 1) { tr.remove(); calc(); } else { $$("input,select", tr).forEach((i) => (i.value = "")); calc(); } });
      if (sel && sel.value) sel.dispatchEvent(new Event("change"));
    };
    MV.addLine = (vals) => {
      const tr = tpl.content.firstElementChild.cloneNode(true); body.appendChild(tr);
      if (vals) Object.entries(vals).forEach(([k, v]) => { const el = $(`[name="${k}"]`, tr); if (el) el.value = v; });
      bind(tr); MV.icons(); calc(); return tr;
    };
    $$("tr", body).forEach(bind);
    const add = $("[data-add-line]", box); if (add) add.addEventListener("click", () => MV.addLine());
    if (!$$("tr", body).length) MV.addLine();
    calc(); box._calc = calc;
  };
  $$("[data-lines]").forEach(MV.initLines);

  /* ---------- table helpers ---------- */
  $$("[data-colvis]").forEach((dd) => {
    const key = "mv-cols-" + dd.dataset.colvis; const saved = JSON.parse(localStorage.getItem(key) || "{}");
    const table = document.getElementById(dd.dataset.target);
    const apply = (c, on) => $$("." + c, table).forEach((e) => e.classList.toggle("hidden", !on));
    $$("input[type=checkbox]", dd).forEach((cb) => { if (saved[cb.value] === false) { cb.checked = false; apply(cb.value, false); } cb.addEventListener("change", () => { saved[cb.value] = cb.checked; localStorage.setItem(key, JSON.stringify(saved)); apply(cb.value, cb.checked); }); });
  });
  $$("[data-save-filter]").forEach((b) => b.addEventListener("click", async () => {
    const r = await MV.fetchJSON("/inventory/preferences/filters", { method: "POST", body: { table: b.dataset.saveFilter, query: location.search.replace(/^\?/, "") } });
    MV.toast(r.success ? "Filter tersimpan untuk akun Anda." : "Gagal menyimpan filter.", r.success ? "success" : "danger");
  }));

  /* ---------- count-up KPIs ---------- */
  MV.countUp = () => $$("[data-count-to]").forEach((el) => {
    const to = Number(el.dataset.countTo), isMoney = el.dataset.money === "1"; const fmt = (v) => (isMoney ? MV.rupiah(v) : MV.num(v));
    if (reduce || to === 0) { el.textContent = fmt(to); return; }
    const t0 = performance.now(), d = 700;
    const step = (t) => { const p = Math.min(1, (t - t0) / d); el.textContent = fmt(to * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(step); else el.textContent = (el.dataset.short ? el.dataset.short : fmt(to)); };
    requestAnimationFrame(step);
  });

  /* ---------- trend mini chart (drawer) ---------- */
  MV.initTrend = (scope) => $$("[data-trend]", scope || document).forEach((c) => {
    if (!window.Chart || c._done) return; c._done = true;
    const d = JSON.parse(c.dataset.trend);
    new Chart(c, { type: "bar", data: { labels: d.map((x) => x.label), datasets: [{ data: d.map((x) => x.v), backgroundColor: getComputedStyle(root).getPropertyValue("--primary"), borderRadius: 4, maxBarThickness: 12 }] }, options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { display: false }, y: { beginAtZero: true, ticks: { precision: 0, color: getComputedStyle(root).getPropertyValue("--muted") }, grid: { color: getComputedStyle(root).getPropertyValue("--border") } } } } });
  });

  /* ---------- flashes + boot ---------- */
  document.addEventListener("DOMContentLoaded", () => {
    MV.applyTheme(MV.theme());
    const fl = $("#flash-data"); if (fl) { try { JSON.parse(fl.textContent).forEach(([c, m]) => MV.toast(m, { danger: "danger", success: "success", warning: "warning", error: "danger" }[c] || "info", c === "danger" ? 8000 : 5200)); } catch (_) {} }
    MV.icons(); MV.countUp(); MV.initTrend();
    const tb = $("#themeToggle"); if (tb) tb.addEventListener("click", () => { const order = ["light", "dark", "system"]; MV.setTheme(order[(order.indexOf(MV.theme()) + 1) % 3]); MV.toast("Tema: " + { light: "Terang", dark: "Gelap", system: "Ikuti sistem" }[MV.theme()], "info", 1800); });
    const r = $("[data-recent]"); if (r) { try { MV.addRecent(JSON.parse(r.dataset.recent)); } catch (_) {} }
    $$("input[data-barcode-lookup]").forEach((inp) => inp.addEventListener("keydown", async (e) => { if (e.key !== "Enter") return; e.preventDefault(); const r = await fetch("/inventory/items/lookup?code=" + encodeURIComponent(inp.value.trim()), { headers: { Accept: "application/json" } }); if (r.ok) { const j = await r.json(); location.href = j.url; } else MV.toast("Barcode/kode tidak ditemukan.", "warning"); }));
  });
})();
