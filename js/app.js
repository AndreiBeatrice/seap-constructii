/* Șantierul public – logica site-ului.
   Citește data/meta.json și data/proceduri.json (fetch relativ), aplică filtrele
   și redesenează harta, graficele, termenele și cardurile.
   Regula: nu estimăm nimic; câmp lipsă => „date indisponibile”. */
(function () {
  "use strict";
  const { hbar, line, showTip, hideTip, esc } = window.Charts;
  const NA = '<span class="na">date indisponibile</span>';
  const PAGE = 24;

  const state = { all: [], meta: null, filtered: [], shown: PAGE, metric: "valoare", judet: "" };
  // element lipsă (de ex. o pagină veche din cache) => nod gol, ca restul site-ului să funcționeze
  const $ = id => document.getElementById(id) || document.createElement("span");

  /* ---------- formatare ---------- */
  const nf = new Intl.NumberFormat("ro-RO", { maximumFractionDigits: 0 });
  const ron = v => (v == null ? "date indisponibile" : nf.format(v) + " RON");
  function scurt(v) {
    if (v == null) return "–";
    if (v >= 1e9) return (v / 1e9).toLocaleString("ro-RO", { maximumFractionDigits: 2 }) + " mld";
    if (v >= 1e6) return (v / 1e6).toLocaleString("ro-RO", { maximumFractionDigits: 1 }) + " mil";
    return nf.format(v);
  }
  const LUNI = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "noi", "dec"];
  const lunaTxt = l => (l ? `${LUNI[+l.slice(5, 7) - 1]} ${l.slice(0, 4)}` : "–");
  const dataTxt = d => (d ? new Date(d).toLocaleString("ro-RO", { dateStyle: "medium", timeStyle: d.length > 10 ? "short" : undefined }) : null);
  const fara = s => (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

  /* ---------- explicații CPV (grupe principale) ---------- */
  const CPV_GRUPE = {
    "451": "Lucrări de pregătire a șantierului (demolări, terasamente, foraje).",
    "452": "Lucrări de construcții complete sau parțiale și lucrări de geniu civil (clădiri, drumuri, poduri, rețele).",
    "453": "Lucrări de instalații în clădiri (electrice, termice, sanitare, izolații).",
    "454": "Lucrări de finisare a construcțiilor (tencuieli, pardoseli, zugrăveli, renovări).",
    "455": "Închiriere de echipament de construcții cu operator.",
    "450": "Lucrări de construcții – cod general al diviziunii 45.",
    "712": "Servicii de arhitectură și servicii conexe (proiectare arhitecturală, supraveghere de arhitectură).",
    "713": "Servicii de inginerie (proiectare tehnică, consultanță, studii).",
    "714": "Servicii de urbanism și de arhitectură peisagistică.",
    "715": "Servicii conexe construcțiilor (supravegherea lucrărilor, management de proiect în construcții).",
    "716": "Servicii de testare tehnică, analiză și consultanță.",
    "717": "Servicii de monitorizare și de control.",
    "718": "Servicii de consultanță privind alimentarea cu apă și deșeurile.",
    "719": "Servicii de laborator.",
    "710": "Servicii de arhitectură, construcții, inginerie și inspecție – cod general al diviziunii 71."
  };
  function explicaCpv(cpv) {
    if (!cpv) return null;
    const div = cpv.startsWith("45") ? "Diviziunea 45 – Lucrări de construcții." : "Diviziunea 71 – Servicii de arhitectură, construcții, inginerie și inspecție.";
    return `${div} ${CPV_GRUPE[cpv.slice(0, 3)] || ""}`;
  }

  /* ---------- județe ---------- */
  const judNume = {};
  window.JUDETE.forEach(([cod, nume]) => { judNume[fara(nume)] = cod; judNume[cod.toLowerCase()] = cod; });
  judNume["bucuresti"] = "B"; judNume["municipiul bucuresti"] = "B";
  const codJudet = j => (j ? judNume[fara(j).replace(/^judetul\s+/, "")] || null : null);
  const numeJudet = cod => (window.JUDETE.find(j => j[0] === cod) || [])[1] || cod;

  /* ---------- încărcare ---------- */
  // data/proceduri.json vine în format compact pe coloane (vezi scripts/build_data.py, scrie_compact):
  // {campuri, dictionare: {camp: [valori]}, randuri: [[...]]}; refacem obiectele obișnuite.
  function expand(d) {
    if (Array.isArray(d)) return d; // format vechi: listă de obiecte
    const C = d.campuri, D = d.dictionare;
    return d.randuri.map(row => {
      const o = {};
      for (let i = 0; i < C.length; i++) {
        let v = i < row.length ? row[i] : null;
        if (v != null && D[C[i]]) v = D[C[i]][v];
        o[C[i]] = v;
      }
      o.sursa = o.sursa_fisier ? o.sursa_fisier + (o.sursa_loc ? "#" + o.sursa_loc : "") : null;
      if (!o.luna_publicare && o.data_publicare) o.luna_publicare = o.data_publicare.slice(0, 7);
      return o;
    });
  }
  const PLAFON = "Cu acord cadru"; // valoarea acordului-cadru e un plafon, nu o cheltuială

  async function load() {
    try {
      const [meta, recs] = await Promise.all([
        // no-cache: browserul revalidează (răspuns 304 dacă datele nu s-au schimbat), deci nu rămâne cu date vechi
        fetch("data/meta.json", { cache: "no-cache" }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }),
        fetch("data/proceduri.json", { cache: "no-cache" }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      ]);
      state.meta = meta;
      state.all = expand(recs).map(r => ({
        ...r, _jud: codJudet(r.judet),
        _val: r.tip_anunt === "atribuire" ? r.valoare_contract : r.valoare_estimata,
        _txt: fara([r.obiect, r.autoritate, r.castigator, r.nr_anunt, r.nr_initiere, r.cpv, r.cpv_denumire].join(" "))
      }));
    } catch (e) {
      document.querySelectorAll("[data-meta]").forEach(n => (n.textContent = "dată indisponibilă"));
      $("cards").innerHTML = `<p class="empty">Datele nu au putut fi încărcate (${esc(e.message)}). Deschideți site-ul printr-un server web (de ex. GitHub Pages), nu direct din fișier.</p>`;
      return;
    }
    document.querySelectorAll("[data-meta]").forEach(n => {
      const v = state.meta[n.dataset.meta];
      n.textContent = v ? new Date(v).toLocaleDateString("ro-RO") : "dată indisponibilă";
    });
    fillSelects();
    bind();
    apply();
  }

  function fillSelects() {
    const uniq = k => [...new Set(state.all.map(r => r[k]).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ro"));
    const add = (id, vals) => vals.forEach(v => $(id).insertAdjacentHTML("beforeend", `<option>${esc(v)}</option>`));
    add("f-sub", uniq("subdomeniu"));
    add("f-proc", uniq("procedura"));
    add("f-stare", uniq("stare"));
    window.JUDETE.slice().sort((a, b) => a[1].localeCompare(b[1], "ro"))
      .forEach(([cod, nume]) => $("f-judet").insertAdjacentHTML("beforeend", `<option value="${cod}">${esc(nume)}</option>`));
    const luni = state.all.map(r => r.luna_publicare).filter(Boolean).sort();
    if (luni.length) { $("f-de").min = $("f-pana").min = luni[0]; $("f-de").max = $("f-pana").max = luni[luni.length - 1]; }
  }

  function bind() {
    ["f-text", "f-de", "f-pana", "f-cpv", "f-sub", "f-proc", "f-stare", "f-tip", "f-vmin", "f-vmax"].forEach(id =>
      $(id).addEventListener("input", () => apply()));
    $("f-judet").addEventListener("input", e => { state.judet = e.target.value; apply(); });
    $("f-reset").addEventListener("click", () => {
      document.querySelectorAll(".filter-grid input, .filter-grid select").forEach(i => (i.value = ""));
      state.judet = ""; apply();
    });
    $("sort").addEventListener("input", () => { state.shown = PAGE; renderCards(); });
    $("more").addEventListener("click", () => { state.shown += PAGE; renderCards(); });
    document.querySelectorAll("[data-metric]").forEach(b => b.addEventListener("click", () => {
      state.metric = b.dataset.metric;
      document.querySelectorAll("[data-metric]").forEach(x => x.classList.toggle("on", x === b));
      renderMap();
    }));
  }

  /* ---------- filtrare ---------- */
  // filtrele curente, citite o singură dată din formular (nu pentru fiecare înregistrare)
  function readFilters() {
    const t = fara($("f-text").value.trim());
    return {
      words: t ? t.split(/\s+/) : [], de: $("f-de").value, pana: $("f-pana").value,
      cpv: $("f-cpv").value, sub: $("f-sub").value, proc: $("f-proc").value, stare: $("f-stare").value,
      tip: $("f-tip").value, vmin: parseFloat($("f-vmin").value), vmax: parseFloat($("f-vmax").value)
    };
  }
  // valoarea afișată/însumată: estimată pentru participare, de contract pentru atribuire
  function matches(r, f, ignoreJudet) {
    return (!f.words.length || f.words.every(w => r._txt.includes(w))) &&
      (!f.de || (r.luna_publicare && r.luna_publicare >= f.de)) &&
      (!f.pana || (r.luna_publicare && r.luna_publicare <= f.pana)) &&
      (!f.cpv || (r.cpv || "").startsWith(f.cpv)) &&
      (!f.sub || r.subdomeniu === f.sub) &&
      (!f.proc || r.procedura === f.proc) &&
      (!f.stare || r.stare === f.stare) &&
      (!f.tip || r.tip_anunt === f.tip) &&
      (isNaN(f.vmin) || (r._val != null && r._val >= f.vmin)) &&
      (isNaN(f.vmax) || (r._val != null && r._val <= f.vmax)) &&
      (ignoreJudet || !state.judet || r._jud === state.judet);
  }
  // pentru hartă și graficul pe județe: valoarea estimată a procedurilor; doar când filtrul
  // „Tip anunț” = atribuire, valoarea contractelor (fără plafoanele acordurilor-cadru)
  const mapVal = r => (state.f && state.f.tip === "atribuire"
    ? (r.acord_cadru === PLAFON ? 0 : r.valoare_contract || 0)
    : (r.tip_anunt === "participare" ? r.valoare_estimata || 0 : 0));

  function apply() {
    const f = (state.f = readFilters());
    f.text = f.words.join(" ");
    state.filtered = state.all.filter(r => matches(r, f, false));
    $("f-judet").value = state.judet;
    const act = [];
    if (state.judet) act.push(`județ: ${numeJudet(state.judet)}`);
    if (f.text) act.push(`text: „${$("f-text").value.trim()}”`);
    $("activ").textContent = act.length ? "Filtre active – " + act.join(" · ") : "";
    state.shown = PAGE;
    render();
  }

  /* ---------- randare ---------- */
  function render() {
    renderStats();
    renderMap();
    renderDeadlines();
    renderCharts();
    renderCards();
  }

  function animate(node, to, fmtFn) {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || to == null) { node.textContent = fmtFn(to); return; }
    const t0 = performance.now(), dur = 900;
    const step = t => {
      const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      node.textContent = fmtFn(to * e);
      if (p < 1) requestAnimationFrame(step); else node.textContent = fmtFn(to);
    };
    requestAnimationFrame(step);
  }

  function renderStats() {
    const rs = state.filtered;
    const cuVal = rs.filter(r => r.tip_anunt === "participare" && r.valoare_estimata != null);
    const total = cuVal.reduce((s, r) => s + r.valoare_estimata, 0);
    const ctr = rs.filter(r => r.tip_anunt === "atribuire" && r.valoare_contract != null && r.acord_cadru !== PLAFON);
    const totalC = ctr.reduce((s, r) => s + r.valoare_contract, 0);
    const nP = rs.filter(r => r.tip_anunt === "participare").length;
    animate($("st-nr"), nP, v => nf.format(Math.round(v)));
    animate($("st-ctr-nr"), rs.length - nP, v => nf.format(Math.round(v)));
    animate($("st-val"), cuVal.length ? total : null, v => (v == null ? "date indisponibile" : scurt(v)));
    animate($("st-ctr"), ctr.length ? totalC : null, v => (v == null ? "date indisponibile" : scurt(v)));
    $("st-val").title = cuVal.length ? `${nf.format(total)} RON, din ${nf.format(cuVal.length)} proceduri cu valoare publicată` : "";
    $("st-ctr").title = ctr.length ? `${nf.format(totalC)} RON, din ${nf.format(ctr.length)} contracte (fără plafoanele acordurilor-cadru)` : "";
    const p = state.meta.perioada_acoperita || {};
    $("st-per").textContent = p.de_la ? `${lunaTxt(p.de_la)} – ${lunaTxt(p.pana_la)}` : "date indisponibile";
    $("st-col").textContent = state.meta.data_colectarii ? new Date(state.meta.data_colectarii).toLocaleDateString("ro-RO") : "date indisponibile";
  }

  function renderMap() {
    const map = $("map");
    map.innerHTML = "";
    // agregăm pe județ toate înregistrările care trec filtrele, cu excepția filtrului de județ,
    // ca harta să rămână comparabilă după click
    const agg = {};
    let fara = 0;
    state.all.forEach(r => {
      if (!matches(r, state.f, true)) return;
      if (!r._jud) { fara++; return; }
      const a = (agg[r._jud] = agg[r._jud] || { n: 0, v: 0 });
      a.n++; a.v += mapVal(r);
    });
    const key = state.metric === "valoare" ? "v" : "n";
    const vals = Object.values(agg).map(a => a[key]).filter(v => v > 0);
    // clase după rang (cincimi): fiecare culoare grupează ~1/5 din județele cu date,
    // ca un singur județ foarte mare (București) să nu aplatizeze restul hărții
    const ordonate = vals.slice().sort((x, y) => x - y);
    const max = ordonate.length ? ordonate[ordonate.length - 1] : 0;
    const clasa = v => (!v || !max ? -1 : Math.min(4, Math.floor((ordonate.indexOf(v) / ordonate.length) * 5)));
    window.JUDETE.forEach(([cod, nume, c, r]) => {
      const a = agg[cod];
      const k = a ? clasa(a[key]) : -1;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "tile" + (state.judet === cod ? " sel" : "") + (k >= 3 ? " dark-ink" : "");
      b.style.gridColumn = c + 1; b.style.gridRow = r + 1;
      b.style.background = k < 0 ? "var(--na)" : `var(--seq-${k})`;
      b.innerHTML = `${cod}<small>${a ? (state.metric === "valoare" ? scurt(a.v) : a.n) : "–"}</small>`;
      const info = a ? `${nf.format(a.n)} anunțuri · ${ron(a.v)}` : "date indisponibile";
      b.setAttribute("aria-label", `${nume}: ${info}`);
      b.addEventListener("mousemove", e => showTip(e, `<strong>${esc(nume)}</strong><br>${esc(info)}`));
      b.addEventListener("mouseleave", hideTip);
      b.addEventListener("click", () => { state.judet = state.judet === cod ? "" : cod; apply(); });
      map.appendChild(b);
    });
    $("map-legend").innerHTML = max
      ? `<span>cele mai mici 20%</span>${[0, 1, 2, 3, 4].map(i => `<i style="background:var(--seq-${i})"></i>`).join("")}<span>cele mai mari 20%</span>
         <i style="background:var(--na)"></i><span>date indisponibile</span>`
      : "";
    const ce = state.f.tip === "atribuire" ? "valoarea contractelor atribuite (fără plafoanele acordurilor-cadru)" : "valoarea estimată a procedurilor (anunțuri de participare)";
    $("map-note").textContent = `Colorare după valoare: ${ce}. Județul este cel al autorității contractante – din raportul SEAP (2024 T1–T3) sau din registrul public ANAF, după CUI (sediul autorității); locul efectiv al lucrării poate fi altul (de ex. companiile naționale cu sediul în București).` +
      (fara ? ` ${nf.format(fara)} anunțuri din selecție nu au județ și apar în totaluri ca „necunoscut”.` : "");
  }

  function renderDeadlines() {
    const now = Date.now(), zi = 864e5;
    const open = state.filtered
      .filter(r => r.termen && /desfasurare|desfășurare/i.test(r.stare || "") && new Date(r.termen).getTime() > now)
      .sort((a, b) => new Date(a.termen) - new Date(b.termen))
      .slice(0, 10);
    const box = $("deadlines");
    if (!open.length) { box.innerHTML = `<p class="empty">Nicio procedură în desfășurare cu termen viitor în selecția curentă (sau date indisponibile).</p>`; return; }
    const orizont = 45 * zi;
    box.innerHTML = "";
    open.forEach(r => {
      const ramas = new Date(r.termen).getTime() - now;
      const zile = Math.floor(ramas / zi);
      const d = document.createElement("div");
      d.className = "dl"; d.tabIndex = 0;
      d.innerHTML = `<span class="t" title="${esc(r.obiect || "")}">${esc(r.obiect || "date indisponibile")}</span>
        <span class="days">${zile < 1 ? "sub 1 zi" : zile + (zile === 1 ? " zi" : " zile")}</span>
        <div class="bar-wrap" aria-hidden="true"><div class="bar-fill" style="width:${Math.max(3, 100 - (ramas / orizont) * 100)}%"></div></div>
        <span class="meta" style="grid-column:1/-1;font-size:.8rem;color:var(--ink-2)">${esc(r.autoritate || "")} · termen ${esc(dataTxt(r.termen))}</span>`;
      d.addEventListener("click", () => openDetail(r));
      d.addEventListener("keydown", e => { if (e.key === "Enter") openDetail(r); });
      box.appendChild(d);
    });
  }

  function groupBy(rs, keyFn, valFn) {
    const m = new Map();
    rs.forEach(r => {
      const k = keyFn(r);
      if (k == null || k === "") return;
      const a = m.get(k) || { label: k, value: 0, n: 0 };
      a.value += valFn(r); a.n++;
      m.set(k, a);
    });
    return [...m.values()];
  }

  function renderCharts() {
    const rs = state.filtered;
    const cuJud = rs.filter(r => r._jud);
    const atr = state.f.tip === "atribuire";
    $("ch-judet-cap").textContent = atr ? "Valoarea contractelor pe județ (top 15, fără plafoane de acord-cadru)" : "Valoare estimată pe județ (top 15)";
    hbar($("ch-judet"),
      groupBy(cuJud, r => numeJudet(r._jud), mapVal).filter(g => g.value > 0).sort((a, b) => b.value - a.value).slice(0, 15)
        .map(g => ({ ...g, extra: `${nf.format(g.n)} anunțuri` })),
      { format: ron, labelHead: "Județ", valueHead: atr ? "Valoare contracte" : "Valoare estimată", aria: "Valoare pe județ",
        emptyMsg: "Date indisponibile: sursa colectată nu conține județul procedurii.",
        onClick: g => { state.judet = window.JUDETE.find(j => j[1] === g.label)[0]; apply(); } });

    const tipLuna = state.f.tip || "participare";
    $("ch-luna-cap").textContent = tipLuna === "atribuire" ? "Evoluție lunară – număr de anunțuri de atribuire (contracte)" : "Evoluție lunară – număr de proceduri (anunțuri de participare)";
    const luni = groupBy(rs.filter(r => r.tip_anunt === tipLuna), r => r.luna_publicare, () => 1).sort((a, b) => a.label.localeCompare(b.label));
    line($("ch-luna"), luni.map(g => ({ label: lunaTxt(g.label), value: g.value })),
      { format: v => nf.format(v) + (tipLuna === "atribuire" ? " contracte" : " proceduri"), labelHead: "Lună", valueHead: "Număr", aria: "Număr de anunțuri pe lună" });

    hbar($("ch-aut"),
      groupBy(rs.filter(r => r.tip_anunt === "participare" && r.valoare_estimata != null), r => r.autoritate, r => r.valoare_estimata).sort((a, b) => b.value - a.value).slice(0, 10)
        .map(g => ({ ...g, extra: `${nf.format(g.n)} proceduri` })),
      { format: ron, labelHead: "Autoritate", valueHead: "Valoare estimată", aria: "Top autorități contractante",
        emptyMsg: "Nicio procedură (anunț de participare) cu valoare estimată în selecție.",
        onClick: g => { $("f-text").value = g.label; apply(); } });

    // câștigători: contracte efective (fără plafoanele acordurilor-cadru, care nu sunt cheltuieli);
    // la asocieri, valoarea contractului apare o singură dată, pe numele asocierii („A + B”)
    hbar($("ch-cast"),
      groupBy(rs.filter(r => r.castigator && r.valoare_contract != null && r.acord_cadru !== PLAFON), r => r.castigator, r => r.valoare_contract).sort((a, b) => b.value - a.value).slice(0, 10)
        .map(g => ({ ...g, extra: `${nf.format(g.n)} contracte` })),
      { format: ron, labelHead: "Câștigător", valueHead: "Valoare contract", aria: "Top câștigători",
        emptyMsg: "Niciun contract atribuit în selecția curentă.",
        onClick: g => { $("f-text").value = g.label; apply(); } });

    hbar($("ch-proc"),
      groupBy(rs, r => r.procedura, () => 1).sort((a, b) => b.value - a.value),
      { format: v => nf.format(v), labelHead: "Procedură", valueHead: "Număr", aria: "Distribuția pe tipuri de procedură",
        onClick: g => { $("f-proc").value = g.label; apply(); } });

    hbar($("ch-sub"),
      groupBy(rs, r => r.subdomeniu, () => 1).sort((a, b) => b.value - a.value),
      { format: v => nf.format(v), labelHead: "Subdomeniu", valueHead: "Număr", aria: "Subdomenii CPV",
        onClick: g => { $("f-sub").value = g.label; apply(); } });

    // verificare: suma pe județe (inclusiv „necunoscut”) = total
    const total = rs.reduce((s, r) => s + mapVal(r), 0);
    const pe = groupBy(rs, r => r._jud || "necunoscut", mapVal).reduce((s, g) => s + g.value, 0);
    const dif = Math.abs(total - pe) < 0.01 ? 0 : total - pe;
    $("check-note").textContent = `Verificare (${atr ? "valoarea contractelor, fără plafoane de acord-cadru" : "valoarea estimată a procedurilor"}): suma pe județe (inclusiv „necunoscut”) = ${ron(pe)}; total general = ${ron(total)}; diferență ${dif === 0 ? "0 (corect)" : ron(dif)}. Valorile sunt cele din anunțuri, fără TVA, așa cum apar în SEAP. La contracte, data este cea a publicării anunțului de atribuire; o asociere de firme apare o singură dată („A + B”). Valoarea unui acord-cadru este un plafon, de aceea nu intră în totalurile de contracte.`;
  }

  function sorted() {
    const s = $("sort").value, rs = state.filtered.slice();
    if (s === "val") rs.sort((a, b) => (b._val ?? -1) - (a._val ?? -1));
    else if (s === "termen") {
      const now = Date.now();
      const t = r => { const x = r.termen ? new Date(r.termen).getTime() : NaN; return x > now ? x : Infinity; };
      rs.sort((a, b) => t(a) - t(b));
    } else rs.sort((a, b) => ((b.data_publicare || b.luna_publicare || "") > (a.data_publicare || a.luna_publicare || "") ? 1 : -1));
    return rs;
  }

  function renderCards() {
    const rs = sorted();
    $("count").textContent = `${nf.format(rs.length)} anunțuri`;
    const box = $("cards");
    box.innerHTML = "";
    if (!rs.length) { box.innerHTML = `<p class="empty">Niciun anunț pentru filtrele alese.</p>`; }
    rs.slice(0, state.shown).forEach(r => {
      const c = document.createElement("button");
      c.type = "button"; c.className = "pcard" + (r.tip_anunt === "atribuire" ? " atr" : "");
      const atr = r.tip_anunt === "atribuire";
      const val = atr ? r.valoare_contract : r.valoare_estimata;
      c.innerHTML = `<div class="tags"><span class="tag st">${esc(r.stare || "stare indisponibilă")}</span><span class="tag">${esc(r.subdomeniu || "")}</span><span class="tag">${esc(atr ? "contract atribuit" : "participare")}</span>${r.acord_cadru && r.acord_cadru !== "Fara acord cadru" ? `<span class="tag">${esc(r.acord_cadru === PLAFON ? "acord-cadru (plafon)" : "contract subsecvent")}</span>` : ""}</div>
        <h3>${r.obiect ? esc(r.obiect) : `${esc(r.cpv_denumire || "obiect indisponibil")} <small class="na">(titlu indisponibil în sursă)</small>`}</h3>
        <span class="meta">${esc(r.autoritate || "autoritate indisponibilă")}</span>
        ${atr ? `<span class="meta"><strong>Câștigător:</strong> ${r.castigator ? esc(r.castigator) : NA}</span>` : ""}
        <span class="val">${val != null ? esc(ron(val)) + (atr ? ' <small class="na">contract</small>' : ' <small class="na">estimat</small>') : NA}</span>
        <span class="meta">${esc(r.procedura || "")} · ${esc(r.data_publicare ? new Date(r.data_publicare).toLocaleDateString("ro-RO") : lunaTxt(r.luna_publicare))} · ${esc(r.nr_anunt || "")}</span>`;
      c.addEventListener("click", () => openDetail(r));
      box.appendChild(c);
    });
    $("more").hidden = state.shown >= rs.length;
  }

  function openDetail(r) {
    const v = x => (x == null || x === "" ? NA : esc(x));
    const atr = r.tip_anunt === "atribuire";
    const link = r.link
      ? `<a href="${esc(r.link)}" target="_blank" rel="noopener">Deschide anunțul original în SEAP ↗</a>`
      : `Link direct indisponibil în sursa colectată. Căutați numărul <strong>${esc(r.nr_anunt || "")}</strong> pe <a href="https://e-licitatie.ro/pub/notices/${atr ? "ca-notices" : "contract-notices"}/list/0/0" target="_blank" rel="noopener">e-licitatie.ro ↗</a>.`;
    const extraAtr = atr ? `
        <dt>Anunțul de inițiere</dt><dd>${v(r.nr_initiere)}${r.nr_initiere && !r.obiect ? '<br><small class="na">titlul procedurii nu apare în raportul de contracte; anunțul de inițiere nu e în perioada colectată</small>' : ""}</dd>
        <dt>Lot</dt><dd>${v(r.nr_lot)}</dd>
        <dt>Număr și data contractului</dt><dd>${v(r.nr_contract)}${r.data_contract ? " · " + esc(new Date(r.data_contract).toLocaleDateString("ro-RO")) : ""}</dd>
        <dt>Acord-cadru</dt><dd>${v(r.acord_cadru)}${r.acord_cadru === PLAFON ? '<br><small class="na">valoarea este plafonul acordului-cadru, nu o cheltuială; nu intră în totalurile de contracte</small>' : ""}</dd>` : "";
    $("d-body").innerHTML = `
      <p class="eyebrow">${esc(atr ? "Anunț de atribuire (contract)" : "Anunț de participare")} · ${v(r.nr_anunt)}</p>
      <h2 id="d-title" style="border:0;font-size:1.2rem">${r.obiect ? esc(r.obiect) : `${v(r.cpv_denumire)} <small class="na">(titlu indisponibil în sursă)</small>`}</h2>
      <dl class="fields">
        <dt>Autoritate contractantă</dt><dd>${v(r.autoritate)}${r.cui_autoritate ? ` (CUI ${esc(r.cui_autoritate)})` : ""}</dd>
        <dt>Județ</dt><dd>${v(r.judet)}${r.judet_sursa ? `<br><small class="na">sursa: ${esc(r.judet_sursa)}</small>` : ""}</dd>
        <dt>Cod CPV</dt><dd>${v(r.cpv)} – ${v(r.cpv_denumire)}</dd>
        <dt>Subdomeniu (clasificare proprie)</dt><dd>${v(r.subdomeniu)}</dd>
        <dt>Tip contract</dt><dd>${v(r.tip_contract)}</dd>
        <dt>Tip procedură</dt><dd>${v(r.procedura)}</dd>
        <dt>Valoare estimată</dt><dd>${r.valoare_estimata != null ? esc(ron(r.valoare_estimata)) : NA}</dd>
        <dt>Data publicării</dt><dd>${r.data_publicare ? esc(new Date(r.data_publicare).toLocaleDateString("ro-RO")) : (r.luna_publicare ? "luna " + esc(lunaTxt(r.luna_publicare)) : NA)}</dd>
        <dt>Termen depunere oferte</dt><dd>${v(dataTxt(r.termen))}</dd>
        <dt>Stare</dt><dd>${v(r.stare)}</dd>
        <dt>Câștigător</dt><dd>${v(r.castigator)}${r.cui_castigator ? `<br><small class="na">CUI ${esc(r.cui_castigator)}</small>` : ""}</dd>
        <dt>Valoare contract</dt><dd>${r.valoare_contract != null ? esc(ron(r.valoare_contract)) : NA}</dd>${extraAtr}
        <dt>Înregistrarea sursă</dt><dd><code>${v(r.sursa)}</code></dd>
      </dl>
      <div class="cpv-box"><strong>Ce înseamnă codul CPV?</strong><br>${v(explicaCpv(r.cpv))}</div>
      <p>${link}</p>
      <p class="note">Date orientative din SEAP (rapoartele data.gov.ro și exporturi e-licitatie.ro), actualizate la ${esc(state.meta.data_colectarii ? new Date(state.meta.data_colectarii).toLocaleDateString("ro-RO") : "dată indisponibilă")}; verificați anunțul original.</p>`;
    $("detail").showModal();
  }

  /* ---------- tema ---------- */
  const pref = localStorage.getItem("tema") || (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = pref;
  document.getElementById("tema").addEventListener("click", () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    localStorage.setItem("tema", t);
  });

  load();
})();
