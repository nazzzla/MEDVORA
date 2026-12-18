/* MEDVORA dashboard charts — data from /inventory/api/charts (real DB). */
(function () {
  "use strict";
  const MV = window.MV, $ = MV.$;
  const PAL = ["#087F73", "#6D85D6", "#2BB5A5", "#A9B9E4", "#123C3A", "#F59E0B", "#3B82F6", "#94A3B8"];
  const STATUS_COL = { Aman: "#16A34A", Menipis: "#F59E0B", Kritis: "#EF4444", Habis: "#991B1B", Kedaluwarsa: "#B45309", Karantina: "#7C5CC4", Overstock: "#3B82F6" };
  const charts = {};
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const short = (v) => v >= 1e9 ? (v / 1e9).toFixed(1).replace(".", ",") + " M" : v >= 1e6 ? (v / 1e6).toFixed(1).replace(".", ",") + " jt" : v >= 1e3 ? Math.round(v / 1e3) + " rb" : String(v);
  const tipRp = { callbacks: { label: (c) => ` ${c.dataset.label ? c.dataset.label + ": " : (c.label ? c.label + ": " : "")}${MV.rupiah(c.parsed.y ?? c.parsed.x ?? c.parsed)}` } };
  function base() {
    Chart.defaults.font.family = '"Inter", system-ui, sans-serif';
    Chart.defaults.font.size = 11.5;
    Chart.defaults.color = css("--muted");
    Chart.defaults.borderColor = css("--border");
  }
  function mk(id, cfg) { const el = document.getElementById(id); if (!el) return; if (charts[id]) charts[id].destroy(); charts[id] = new Chart(el, cfg); }
  function empty(id, msg) { const el = document.getElementById(id); if (!el) return false; const box = el.parentElement; let e = box.querySelector(".empty"); if (e) e.remove(); return true; }
  function noData(id) { const el = document.getElementById(id); const box = el.parentElement; if (charts[id]) { charts[id].destroy(); delete charts[id]; } el.style.display = "none"; if (!box.querySelector(".empty")) box.insertAdjacentHTML("beforeend", '<div class="empty" style="padding:30px"><div class="ic"><i data-lucide="bar-chart-3"></i></div><strong>Belum ada data</strong><span>Tidak ada transaksi pada periode ini.</span></div>'); MV.icons(); }
  function hasData(id, arr) { const el = document.getElementById(id); if (!el) return false; const box = el.parentElement; const e = box.querySelector(".empty"); if (arr.some((v) => v > 0)) { if (e) e.remove(); el.style.display = ""; return true; } noData(id); return false; }
  const scaleY = () => ({ beginAtZero: true, grid: { color: css("--border") }, border: { display: false }, ticks: { callback: short } });
  const scaleX = () => ({ grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 10 } });
  const legend = { position: "bottom", labels: { usePointStyle: true, boxWidth: 8, padding: 14 } };

  function render(d) {
    base();
    if (hasData("chFlow", [...d.inflow, ...d.outflow]))
      mk("chFlow", { type: "line", data: { labels: d.labels, datasets: [
        { label: "Barang masuk", data: d.inflow, borderColor: PAL[0], backgroundColor: "rgba(8,127,115,.14)", fill: true, tension: .35, pointRadius: 0, pointHoverRadius: 5, borderWidth: 2.4 },
        { label: "Barang keluar", data: d.outflow, borderColor: PAL[1], backgroundColor: "rgba(109,133,214,.10)", fill: true, tension: .35, pointRadius: 0, pointHoverRadius: 5, borderWidth: 2.4 }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, plugins: { legend, tooltip: tipRp }, scales: { x: scaleX(), y: scaleY() } } });
    if (hasData("chCat", d.category.values))
      mk("chCat", { type: "doughnut", data: { labels: d.category.labels, datasets: [{ data: d.category.values, backgroundColor: d.category.labels.map((_, i) => PAL[i % PAL.length]), borderWidth: 2, borderColor: css("--surface") }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "right", labels: { usePointStyle: true, boxWidth: 8, font: { size: 11 } } }, tooltip: { callbacks: { label: (c) => ` ${c.label}: ${MV.rupiah(c.parsed)}` } } } } });
    if (hasData("chStatus", d.status.values))
      mk("chStatus", { type: "doughnut", data: { labels: d.status.labels, datasets: [{ data: d.status.values, backgroundColor: d.status.labels.map((l) => STATUS_COL[l] || "#94A3B8"), borderWidth: 2, borderColor: css("--surface") }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "right", labels: { usePointStyle: true, boxWidth: 8 } }, tooltip: { callbacks: { label: (c) => ` ${c.label}: ${c.parsed} barang` } } } } });
    if (hasData("chDept", d.departments.values))
      mk("chDept", { type: "bar", data: { labels: d.departments.labels, datasets: [{ label: "Nilai pemakaian", data: d.departments.values, backgroundColor: PAL[0], borderRadius: 6, maxBarThickness: 22 }] },
        options: { indexAxis: "y", responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${MV.rupiah(c.parsed.x)}` } } }, scales: { x: scaleY(), y: { grid: { display: false } } } } });
    if (hasData("chTop", d.top_items.values))
      mk("chTop", { type: "bar", data: { labels: d.top_items.labels.map((l) => l.length > 26 ? l.slice(0, 25) + "…" : l), datasets: [{ label: "Nilai pemakaian", data: d.top_items.values, backgroundColor: PAL[1], borderRadius: 6, maxBarThickness: 22 }] },
        options: { indexAxis: "y", responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${MV.rupiah(c.parsed.x)}` } } }, scales: { x: scaleY(), y: { grid: { display: false } } } } });
    if (hasData("chValue", d.value))
      mk("chValue", { type: "line", data: { labels: d.labels, datasets: [{ label: "Nilai persediaan", data: d.value, borderColor: PAL[4], backgroundColor: "rgba(18,60,58,.10)", fill: true, tension: .3, pointRadius: 0, pointHoverRadius: 5, borderWidth: 2.4 }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, plugins: { legend: { display: false }, tooltip: tipRp }, scales: { x: scaleX(), y: Object.assign(scaleY(), { beginAtZero: false }) } } });
    if (hasData("chProc", d.procurement))
      mk("chProc", { type: "bar", data: { labels: d.labels, datasets: [{ label: "Nilai PO", data: d.procurement, backgroundColor: PAL[2], borderRadius: 6, maxBarThickness: 26 }] },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: tipRp }, scales: { x: scaleX(), y: scaleY() } } });
  }
  let range = "30d";
  async function load(r, extra) {
    range = r || range;
    const root = $("#chartsRoot"); root.classList.add("loading");
    try {
      const j = await MV.fetchJSON("/inventory/api/charts?range=" + range + (extra || ""));
      if (!j.success) throw 0;
      render(j.data);
      $("#rangeLabel").textContent = new Date(j.data.range.start).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" }) + " – " + new Date(j.data.range.end).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
    } catch (e) { MV.toast("Gagal memuat grafik.", "danger"); }
    root.classList.remove("loading");
  }
  document.addEventListener("DOMContentLoaded", () => {
    if (!$("#chartsRoot")) return;
    load("30d");
    document.querySelectorAll("[data-range]").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("[data-range]").forEach((x) => x.classList.toggle("on", x === b));
      const cu = $("#customRange"); cu.classList.toggle("hidden", b.dataset.range !== "custom");
      if (b.dataset.range !== "custom") load(b.dataset.range);
    }));
    $("#applyRange").addEventListener("click", () => { const s = $("#rStart").value, e = $("#rEnd").value; if (!s || !e || s > e) return MV.toast("Rentang tanggal tidak valid.", "warning"); load("custom", `&start=${s}&end=${e}`); });
  });
  document.addEventListener("mv:theme", () => { if ($("#chartsRoot")) load(); });
})();
