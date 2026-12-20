/* Grafice SVG simple, fără biblioteci externe.
   Fiecare grafic are tooltip la hover și un tabel cu datele (accesibilitate). */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const tip = () => document.getElementById("tooltip");

  function el(name, attrs, parent) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function showTip(evt, html) {
    const t = tip();
    t.innerHTML = html;
    t.hidden = false;
    const x = Math.min(evt.clientX + 14, window.innerWidth - t.offsetWidth - 8);
    const y = Math.max(evt.clientY - t.offsetHeight - 10, 8);
    t.style.left = x + "px";
    t.style.top = y + "px";
  }
  function hideTip() { tip().hidden = true; }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  function tableView(container, rows, labelHead, valueHead, fmt) {
    const d = document.createElement("details");
    d.innerHTML = `<summary>Vezi datele ca tabel</summary>
      <table><thead><tr><th>${esc(labelHead)}</th><th class="num">${esc(valueHead)}</th></tr></thead>
      <tbody>${rows.map(r => `<tr><td>${esc(r.label)}</td><td class="num">${esc(fmt(r.value))}</td></tr>`).join("")}</tbody></table>`;
    container.appendChild(d);
  }

  function empty(container, msg) {
    container.innerHTML = `<p class="empty">${esc(msg || "date indisponibile")}</p>`;
  }

  /* Bare orizontale: rows = [{label, value, key?}] */
  function hbar(container, rows, opts) {
    container.innerHTML = "";
    rows = rows.filter(r => r.value != null);
    if (!rows.length) return empty(container, opts.emptyMsg);
    const fmt = opts.format || (v => v.toLocaleString("ro-RO"));
    const W = 560, rowH = 26, labelW = 190, valW = 92, top = 4;
    const H = top + rows.length * rowH;
    const max = Math.max(...rows.map(r => r.value)) || 1;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.aria || "" }, container);
    const plotW = W - labelW - valW;
    rows.forEach((r, i) => {
      const y = top + i * rowH;
      const w = Math.max(2, (r.value / max) * plotW);
      const lab = r.label.length > 30 ? r.label.slice(0, 29) + "…" : r.label;
      el("text", { x: labelW - 8, y: y + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, svg).textContent = lab;
      // bară subțire, capăt rotunjit
      el("rect", { x: labelW, y: y + 6, width: w, height: rowH - 12, rx: 3, class: "bar" }, svg);
      el("text", { x: labelW + w + 6, y: y + rowH / 2 + 4, class: "val" }, svg).textContent = fmt(r.value);
      const hit = el("rect", { x: 0, y, width: W, height: rowH, class: "hit", tabindex: opts.onClick ? 0 : -1 }, svg);
      hit.addEventListener("mousemove", e => showTip(e, `<strong>${esc(r.label)}</strong><br>${esc(fmt(r.value))}${r.extra ? "<br>" + esc(r.extra) : ""}`));
      hit.addEventListener("mouseleave", hideTip);
      if (opts.onClick) {
        hit.addEventListener("click", () => opts.onClick(r));
        hit.addEventListener("keydown", e => { if (e.key === "Enter") opts.onClick(r); });
      }
    });
    tableView(container, rows, opts.labelHead || "Element", opts.valueHead || "Valoare", fmt);
  }

  /* Linie pe luni: rows = [{label:"2024-01", value}] */
  function line(container, rows, opts) {
    container.innerHTML = "";
    if (!rows.length) return empty(container, opts.emptyMsg);
    const fmt = opts.format || (v => v.toLocaleString("ro-RO"));
    const W = 560, H = 240, L = 44, R = 12, T = 12, B = 30;
    const max = Math.max(...rows.map(r => r.value)) || 1;
    const n = rows.length;
    const x = i => L + (n === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (n - 1));
    const y = v => T + (H - T - B) * (1 - v / max);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.aria || "" }, container);
    for (let k = 0; k <= 4; k++) {
      const v = (max * k) / 4, yy = y(v);
      el("line", { x1: L, x2: W - R, y1: yy, y2: yy, class: "gridline" }, svg);
      el("text", { x: L - 6, y: yy + 4, "text-anchor": "end", class: "axis" }, svg).textContent = Math.round(v).toLocaleString("ro-RO");
    }
    const step = Math.max(1, Math.ceil(n / 8));
    rows.forEach((r, i) => {
      if (i % step === 0 || i === n - 1)
        el("text", { x: x(i), y: H - 8, "text-anchor": "middle", class: "axis" }, svg).textContent = r.label;
    });
    if (n > 1) el("path", { d: rows.map((r, i) => `${i ? "L" : "M"}${x(i)},${y(r.value)}`).join(""), class: "line" }, svg);
    rows.forEach((r, i) => {
      el("circle", { cx: x(i), cy: y(r.value), r: 4, class: "dot" }, svg);
      const w = (W - L - R) / Math.max(n - 1, 1);
      const hit = el("rect", { x: x(i) - w / 2, y: T, width: w, height: H - T - B, class: "hit" }, svg);
      hit.addEventListener("mousemove", e => showTip(e, `<strong>${esc(r.label)}</strong><br>${esc(fmt(r.value))}${r.extra ? "<br>" + esc(r.extra) : ""}`));
      hit.addEventListener("mouseleave", hideTip);
    });
    tableView(container, rows, opts.labelHead || "Lună", opts.valueHead || "Valoare", fmt);
  }

  window.Charts = { hbar, line, showTip, hideTip, esc };
})();
