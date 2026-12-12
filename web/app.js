// mytt-web: reads events/matches/meta from PocketBase (same origin), renders the views.
import { derive, yearFrac } from "./derive.js";

const pb = new window.PocketBase(location.origin);
const $ = (id) => document.getElementById(id);
const M = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fmtD = (d) => d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit", timeZone: "UTC" });
const sgn = (v) => { const r = Math.round(v); return (r > 0 ? "+" : r < 0 ? "−" : "±") + Math.abs(r); };
const pct = (x) => (x * 100).toFixed(1).replace(".", ",") + " %";
const ini = (n) => n.split(/[ ,]+/).filter(Boolean).slice(0, 2).map((x) => x[0]).join("");
const pm = (v) => (v >= 0 ? "p" : "m");
// mytt names come as "Last, First"
const nice = (n) => (n.includes(", ") ? n.split(", ").reverse().join(" ") : n);
const ADJ = { "viel stärker": "viel stärkere", "stärker": "stärkere", "gleich": "gleich starke", "schwächer": "schwächere", "viel schwächer": "viel schwächere" };
const PAGE = 100;

let D = null; // derived data
let range = "karriere";

const themeBtn = `<button class="theme" data-act="theme" aria-label="Hell/Dunkel umschalten">
 <svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>
 <svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>`;
const topBar = (t) => `<header class="top"><div class="grow"><h1>${t}</h1></div>${themeBtn}</header>`;
const topBack = (href, label, t) => `<header class="top"><div class="grow"><button class="back" data-go="${href}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M15 5l-7 7 7 7"/></svg>${label}</button><h1>${t}</h1></div>${themeBtn}</header>`;

/* one row template per thing, used on every screen */
const matchRow = (m, { opp = true } = {}) => `<button class="item" data-m="${m.idx}"><i class="res ${m.won ? "w" : "l"}">${m.won ? "S" : "N"}</i>
 <span class="mi"><b>${esc(opp ? nice(m.opp) : m.comp)}</b><small class="num">${fmtD(m.date)} · ${opp ? esc(m.comp) + " · " + m.oppTtr : "TTR " + m.oppTtr}</small></span>
 <span class="rt"><b class="num">${m.sw}:${m.sl}</b><small class="num ${pm(m.delta)}">${sgn(m.delta)}</small></span></button>`;
const oppRow = (o) => `<button class="item" data-go="#/gegner/${o.idx}"><span class="ini">${esc(ini(nice(o.name)))}</span>
 <span class="mi"><b>${esc(nice(o.name))}</b><small>${esc(o.team || "Turniere")} · ${o.n} ${o.n === 1 ? "Duell" : "Duelle"}</small></span>
 <span class="bal"><b class="num">${o.w}:${o.l}</b><div class="t"><i style="width:${(o.w / o.n) * 100}%"></i></div></span></button>`;
const seasonRow = (s) => `<button class="item" data-go="#/saison/${s.idx}"><span class="sid num">${s.id}</span>
 <span class="mi"><b>${esc(s.league)}</b><small class="num">${s.w}:${s.l} · ${s.w + s.l ? pct(s.w / (s.w + s.l)) : "–"} Siege</small></span>
 <span class="rt"><b class="num ${pm(s.delta)}">${sgn(s.delta)}</b><small class="num">${s.start} → ${s.end}</small></span></button>`;
const listMore = (rows, shown, id) => rows.slice(0, shown).join("") + (rows.length > shown ? `<button class="more-btn" data-more="${id}">${rows.length - shown} weitere anzeigen</button>` : "");

const curveSvg = (id) => `<svg class="curve" id="${id}" viewBox="0 0 340 120" preserveAspectRatio="none"></svg>`;
function drawCurve(el, pts) {
  if (pts.length < 2) { el.innerHTML = ""; return; }
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys) - 15, y1 = Math.max(...ys) + 15;
  const X = (v) => ((v - x0) / (x1 - x0 || 1)) * 336 + 2, Y = (v) => 114 - ((v - y0) / (y1 - y0)) * 106;
  const d = pts.map((p, i) => (i ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join(" ");
  el.innerHTML = [30, 60, 90].map((y) => `<line class="gd" x1="0" x2="340" y1="${y}" y2="${y}" stroke-dasharray="2 4" vector-effect="non-scaling-stroke"/>`).join("") +
    `<defs><linearGradient id="g${el.id}" x1="0" y1="0" x2="0" y2="1"><stop class="st1" offset="0" stop-opacity=".22"/><stop class="st1" offset="1" stop-opacity="0"/></linearGradient></defs>
    <path d="${d} L${X(x1)} 120 L${X(x0)} 120Z" fill="url(#g${el.id})"/><path class="ln" d="${d}" fill="none" stroke-width="2.2" vector-effect="non-scaling-stroke"/>`;
}

/* ---------- views ---------- */
const V = {};
V.overview = () => {
  const cur = D.current, q = cur.w + cur.l ? cur.w / (cur.w + cur.l) : 0;
  const ex = D.expect.map((e) => ({ ...e, diff: Math.round((e.act - e.exp) * 100) }));
  const best = ex.length ? ex.reduce((a, e) => (e.diff > a.diff ? e : a)) : null;
  const worst = ex.length ? ex.reduce((a, e) => (e.diff < a.diff ? e : a)) : null;
  const form = D.matches.slice(-12).reverse();
  const bw = D.best;
  const name = pb.authStore.record?.name || "";
  return `<header class="top"><div class="grow"><div class="k">Karriere · seit ${D.since}</div><div class="n">${esc(name) || "Meine Karriere"}</div>
   <div class="c">${D.syncedAt ? "Stand " + fmtD(D.syncedAt) : ""}</div></div>${themeBtn}</header>
 <section class="card">
  <div class="hero"><div><div class="lbl">TTR</div><div class="big num">${D.ttr ?? "–"}</div><div class="d num" id="delta"></div></div>
  <div class="ring"><svg viewBox="0 0 36 36"><circle class="tr" cx="18" cy="18" r="15.5" fill="none" stroke-width="3"/><circle class="pr" cx="18" cy="18" r="15.5" fill="none" stroke-width="3" stroke-linecap="round" stroke-dasharray="${(q * 97.4).toFixed(1)} 97.4"/></svg><div><b class="num">${pct(q)}</b><small class="num">${cur.w}:${cur.l}<br>Saison ${cur.id}</small></div></div></div>
  ${curveSvg("c-main")}
  <div class="tabs" id="tabs"><button data-r="saison">Saison</button><button data-r="drei">3 Saisons</button><button data-r="karriere">Karriere</button>
   ${D.max ? `<span class="mx num">max ${D.max.ttr}${D.max.date ? " · " + M[D.max.date.getUTCMonth()] + " " + String(D.max.date.getUTCFullYear()).slice(2) : ""}</span>` : ""}</div>
 </section>
 <div class="strip">
  <div><b class="num">${cur.five[0]}:${cur.five[1]}</b><small>5. Satz ${cur.id}</small></div>
  <div><b class="num">${cur.oppAvg ?? "–"}</b><small>Gegner-Ø ${cur.id}</small></div>
  <div><b class="num">${D.matches.length.toLocaleString("de-DE")}</b><small>Spiele erfasst</small></div>
 </div>
 ${ex.length ? `<section class="card">
  <h2>Erwartung vs. Ergebnis</h2><div class="sub">Siegquote nach Gegnerstärke, alle Spiele</div>
  <div class="dots">${ex.map((e) => {
    const lo = e.diff < 0, a = Math.min(e.act, e.exp) * 100, b = Math.max(e.act, e.exp) * 100;
    return `<div class="r"><span>${e.label}</span><div class="axis"><s class="${lo ? "lo" : ""}" style="left:${a}%;width:${b - a}%"></s><u style="left:${e.exp * 100}%"></u><i class="${lo ? "lo" : ""}" style="left:${e.act * 100}%"></i></div><b class="d num ${lo ? "lo" : ""}">${sgn(e.diff)}</b></div>`;
  }).join("")}</div>
  <div class="ticks"><span></span><div><span>0 %</span><span>50 %</span><span>100 %</span></div><span></span></div>
  <div class="legend"><span><i></i>über Erwartung</span><span><i class="lo"></i>unter Erwartung</span><span><u></u>erwartet (TTR-Formel)</span><span>Zahl rechts: Abweichung in Prozentpunkten</span></div>
  ${best.diff > 0 ? `<p class="note">Gegen <b>${ADJ[best.label]} Gegner</b> liegt deine Siegquote am weitesten über der Erwartung (${sgn(best.diff)} Prozentpunkte)${worst.diff < 0 ? `, gegen <b>${ADJ[worst.label]}</b> am weitesten darunter (${sgn(worst.diff)})` : ""}.</p>` : ""}
 </section>` : ""}
 <section class="card">
  <div class="hd"><h2>Form</h2><a href="#/spiele">${form.filter((m) => m.won).length} aus ${form.length} · alle Spiele</a></div>
  <div class="form">${form.map((m) => `<i class="${m.won ? "w" : "l"}" data-m="${m.idx}" style="cursor:pointer">${m.won ? "S" : "N"}</i>`).join("")}</div>
 </section>
 <section class="card">
  <div class="hd"><h2>TTR je Saison</h2><a href="#/saisons">alle ${D.seasons.length}</a></div><div class="sub">Letzte 8 Saisons, Veränderung vom Start bis zum Ende</div>
  <svg class="bars" id="bars" viewBox="0 0 330 160"></svg>
 </section>
 <section class="card riv"><div class="hd" style="margin-bottom:4px"><h2>Rivalen</h2><a href="#/gegner">alle Gegner</a></div>${D.opponents.slice(0, 3).map(oppRow).join("")}</section>
 ${bw ? `<section class="card" data-m="${bw.idx}" style="cursor:pointer">
  <div class="lbl">Bester Sieg</div>
  <div style="display:flex;gap:14px;align-items:center;margin-top:8px"><span class="num p" style="font-size:30px;font-weight:700">${bw.sw}:${bw.sl}</span><div><b>gegen ${esc(nice(bw.opp))} (${bw.oppTtr})</b><div class="sub num">${esc(bw.comp)} · ${fmtD(bw.date)} · Erwartung ${Math.round(bw.exp * 100)} %</div></div></div>
 </section>` : ""}
 <div class="foot"><span>Daten: mytischtennis.de</span><button data-act="logout">Abmelden</button></div>`;
};
V.overview.after = () => {
  const tabs = $("tabs");
  const show = (r) => {
    range = r;
    const startOf = (s) => yearFrac(D.matches[s.ids[0]].date) - 0.001;
    const sIdx = D.seasons.length - 1;
    const from = r === "saison" ? startOf(D.seasons[sIdx]) : r === "drei" ? startOf(D.seasons[Math.max(0, sIdx - 2)]) : -Infinity;
    // include the point right before the window so the curve starts at the season-start TTR
    const i0 = Math.max(0, D.curve.findIndex((p) => p[0] >= from) - 1);
    const pts = D.curve.slice(r === "karriere" ? 0 : i0);
    drawCurve($("c-main"), pts);
    const dl = pts.length ? pts.at(-1)[1] - pts[0][1] : 0;
    $("delta").innerHTML = `<span class="${pm(dl)}">${sgn(dl)}</span> ${r === "saison" ? "diese Saison" : r === "drei" ? "in 3 Saisons" : "seit " + D.since}`;
    tabs.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.r === r));
  };
  tabs.onclick = (e) => { const b = e.target.closest("button"); if (b) show(b.dataset.r); };
  show(range);
  const ss = D.seasons.slice(-8), v = ss.map((s) => s.delta);
  const mx = Math.max(0, ...v), mn = Math.min(0, ...v), t = 16, bt = 128, k = (bt - t) / (mx - mn || 1), zero = t + mx * k, w = 330 / Math.max(1, v.length);
  $("bars").innerHTML = `<line class="zero" x1="0" x2="330" y1="${zero}" y2="${zero}"/>` + ss.map((s, i) => {
    const x = i * w + 6, bw = w - 12, h = Math.abs(s.delta) * k, y = s.delta >= 0 ? zero - h : zero, last = i === ss.length - 1;
    return `<g data-go="#/saison/${s.idx}"><rect x="${i * w}" y="0" width="${w}" height="160" fill="transparent"/><rect class="${s.delta >= 0 ? "up" : "dn"}" x="${x}" y="${y}" width="${bw}" height="${h}" rx="3"/><text class="${last ? "cur" : ""}" x="${x + bw / 2}" y="${s.delta >= 0 ? y - 4 : y + h + 12}" text-anchor="middle">${sgn(s.delta)}</text><text class="${last ? "cur" : ""}" x="${x + bw / 2}" y="157" text-anchor="middle">${s.id}</text></g>`;
  }).join("");
};

V.saisons = () => `${topBar("Saisons")}<section class="card list">${D.seasons.slice().reverse().map(seasonRow).join("")}</section>`;

V.saison = (i) => {
  const s = D.seasons[i];
  if (!s) return notFound();
  const ms = s.ids.map((j) => D.matches[j]);
  return `${topBack("#/saisons", "Saisons", "Saison " + s.id)}
 <div class="strip" style="margin-top:4px">
  <div><b class="num">${s.w}:${s.l}</b><small>${s.w + s.l ? pct(s.w / (s.w + s.l)) : "–"} Siege</small></div>
  <div><b class="num ${pm(s.delta)}">${sgn(s.delta)}</b><small>TTR</small></div>
  <div><b class="num">${s.oppAvg ?? "–"}</b><small>Gegner-Ø</small></div>
 </div>
 <section class="card"><div class="hd"><h2>${esc(s.league)}</h2><span class="sub num">5. Satz ${s.five[0]}:${s.five[1]}</span></div>
  ${curveSvg("c-season")}<div class="endpoints num"><span>Start ${s.start}</span><span>Ende ${s.end}</span></div></section>
 <section class="card list">${ms.slice().reverse().map((m) => matchRow(m)).join("")}</section>`;
};
V.saison.after = (i) => {
  const s = D.seasons[i];
  if (!s) return;
  const evs = D.events.filter((e) => e.date >= D.matches[s.ids[0]]?.date && e.date <= D.matches[s.ids.at(-1)]?.date);
  drawCurve($("c-season"), [[0, s.start], ...evs.map((e, j) => [j + 1, e.ttr_after])]);
};

let oq = "", osort = "n", oShown = PAGE;
const sorts = { n: ["Häufigste", (a, b) => b.n - a.n], bil: ["Beste Bilanz", (a, b) => b.w / b.n - a.w / a.n || b.n - a.n], ttr: ["Stärkste", (a, b) => b.ttr - a.ttr] };
const oppList = () => D.opponents.filter((o) => (o.name + " " + o.team).toLowerCase().includes(oq.toLowerCase())).sort(sorts[osort][1]);
V.gegner = () => `${topBar("Gegner")}
 <input class="search" id="oq" type="search" placeholder="Name oder Mannschaft" value="${esc(oq)}" autocomplete="off">
 <div class="ctrl" id="osort">${Object.entries(sorts).map(([k, [l]]) => `<button class="chip ${k === osort ? "on" : ""}" data-s="${k}">${l}</button>`).join("")}</div>
 <div class="count" id="ocount"></div><section class="card list" id="olist"></section>`;
V.gegner.after = () => {
  const fill = () => {
    const l = oppList();
    $("olist").innerHTML = listMore(l.map(oppRow), oShown, "opp") || `<div class="more" style="border:0">Kein Gegner gefunden.</div>`;
    $("ocount").textContent = `${l.length} Gegner`;
  };
  $("oq").oninput = (e) => { oq = e.target.value; oShown = PAGE; fill(); };
  $("osort").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; osort = b.dataset.s; oShown = PAGE; $("osort").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); fill(); };
  V.gegner.fill = fill;
  fill();
};

V.gegnerD = (i) => {
  const o = D.opponents[i];
  if (!o) return notFound();
  const ms = o.ids.map((id) => D.matches[id]).reverse();
  return `${topBack("#/gegner", "Gegner", esc(nice(o.name)))}
 <section class="card" style="display:flex;gap:14px;align-items:center;margin-top:4px"><span class="ini big">${esc(ini(nice(o.name)))}</span><div><b style="font-size:17px">${esc(o.team || "Turniere")}</b><div class="sub num">TTR ${o.ttr} · zuletzt ${fmtD(ms[0].date)}</div></div></section>
 <div class="strip">
  <div><b class="num">${o.w}:${o.l}</b><small>Bilanz</small></div>
  <div><b class="num">${o.sw}:${o.sl}</b><small>Sätze</small></div>
  <div><b class="num">${o.five[0]}:${o.five[1]}</b><small>5. Satz</small></div>
 </div>
 <section class="card"><h2>Erwartung</h2>
  <p class="note" style="margin-top:8px">Laut TTR-Formel ${o.expW.toFixed(1).replace(".", ",")} Siege erwartet, tatsächlich <b>${o.w}</b> – ${o.w - o.expW >= 0 ? "über" : "unter"} Erwartung.</p></section>
 <section class="card list">${ms.map((m) => matchRow(m, { opp: false })).join("")}</section>`;
};

let mf = "alle", msel = "alle", mShown = PAGE;
V.spiele = () => `${topBar("Spiele")}
 <div class="ctrl" id="mf">${[["alle", "Alle"], ["s", "Siege"], ["n", "Niederlagen"]].map(([k, l]) => `<button class="chip ${k === mf ? "on" : ""}" data-f="${k}">${l}</button>`).join("")}
 <select class="sel" id="msel" aria-label="Saison"><option value="alle">Alle Saisons</option>${D.seasons.slice().reverse().map((s) => `<option value="${s.idx}" ${String(s.idx) === msel ? "selected" : ""}>${s.id}</option>`).join("")}</select></div>
 <div class="count" id="mcount"></div><section class="card list" id="mlist"></section>`;
V.spiele.after = () => {
  const fill = () => {
    const l = D.matches.filter((m) => (msel === "alle" || m.seasonIdx === +msel) && (mf === "alle" || (mf === "s") === m.won)).reverse();
    $("mlist").innerHTML = listMore(l.map((m) => matchRow(m)), mShown, "match") || `<div class="more" style="border:0">Keine Spiele.</div>`;
    $("mcount").textContent = `${l.length.toLocaleString("de-DE")} Spiele · ${l.filter((m) => m.won).length.toLocaleString("de-DE")} Siege`;
  };
  $("mf").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; mf = b.dataset.f; mShown = PAGE; $("mf").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); fill(); };
  $("msel").onchange = (e) => { msel = e.target.value; mShown = PAGE; fill(); };
  V.spiele.fill = fill;
  fill();
};

const notFound = () => `${topBar("Nicht gefunden")}<div class="state"><p>Diese Ansicht gibt es nicht.</p><button class="btn ghost" data-go="#/">Zur Übersicht</button></div>`;

/* ---------- match sheet ---------- */
function openSheet(i) {
  const m = D.matches[i], o = D.opponents[m.oppIdx];
  $("sheet").innerHTML = `<div class="grab"></div>
  <div class="sub num">${fmtD(m.date)} · ${esc(m.comp)} · Saison ${m.season}</div>
  ${m.fixture ? `<div class="sub">${esc(m.fixture)}</div>` : ""}
  <h2 style="margin-top:4px">gegen ${esc(nice(m.opp))} <span class="sub num">(${m.oppTtr})</span></h2>
  <div class="big num"><span class="${m.won ? "p" : "m"}">${m.sw}:${m.sl}</span> <span style="font-size:16px;font-weight:600;color:var(--mut)">${m.won ? "Sieg" : "Niederlage"}</span></div>
  <div class="sets">${m.sets.map((s) => `<span class="num ${s[0] > s[1] ? "w" : ""}">${s[0]}:${s[1]}</span>`).join("")}</div>
  <div class="kv num"><span>Erwartung</span><b>${Math.round(m.exp * 100)} % Siegchance</b>
   <span>TTR-Wirkung</span><b class="${pm(m.delta)}">≈ ${sgn(m.delta)}</b>
   <span>Spieltag/Turnier</span><b>${m.evBefore} → ${m.evAfter}</b>
   <span>Bilanz gegen ${esc(nice(m.opp).split(" ")[0])}</span><b>${o.w}:${o.l}</b></div>
  <button class="link" data-go="#/gegner/${o.idx}">Alle Duelle gegen ${esc(nice(m.opp))} →</button>`;
  $("sheet").classList.add("on"); $("scrim").classList.add("on");
}
function closeSheet() { $("sheet").classList.remove("on"); $("scrim").classList.remove("on"); }
$("scrim").onclick = closeSheet;
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });

/* ---------- auth + loading states ---------- */
function showLogin(msg = "") {
  document.body.classList.add("auth");
  $("main").innerHTML = `<header class="top"><div class="grow"><div class="k">mytt</div><div class="n">Anmelden</div></div>${themeBtn}</header>
  <form class="card login" id="login">
   <label for="em">E-Mail</label><input id="em" type="email" autocomplete="username" required>
   <label for="pw">Passwort</label><input id="pw" type="password" autocomplete="current-password" required>
   <div class="err" id="lerr" role="alert">${esc(msg)}</div>
   <button class="btn" id="lbtn" type="submit">Anmelden</button></form>`;
  $("login").onsubmit = async (e) => {
    e.preventDefault();
    $("lbtn").disabled = true; $("lerr").textContent = "";
    try {
      await pb.collection("users").authWithPassword($("em").value.trim(), $("pw").value);
      await load();
    } catch (err) {
      $("lerr").textContent = err?.status === 400 ? "E-Mail oder Passwort falsch." : "Anmeldung fehlgeschlagen. Ist das Tailnet verbunden?";
      $("lbtn").disabled = false;
    }
  };
}

async function load() {
  document.body.classList.remove("auth");
  $("main").innerHTML = `<div class="state"><p>Lade Daten …</p></div>`;
  try {
    const [events, matches, meta] = await Promise.all([
      pb.collection("events").getFullList({ batch: 1000, sort: "date" }),
      pb.collection("matches").getFullList({ batch: 1000, sort: "date" }),
      pb.collection("meta").getFullList().then((r) => r[0] || null),
    ]);
    D = derive(events, matches, meta);
  } catch (err) {
    if (err?.status === 401 || err?.status === 403) { pb.authStore.clear(); return showLogin("Sitzung abgelaufen, bitte neu anmelden."); }
    $("main").innerHTML = `<div class="state"><h2>Daten nicht erreichbar</h2><p>${esc(err?.message || "Unbekannter Fehler")}</p><button class="btn" data-act="reload">Erneut versuchen</button></div>`;
    return;
  }
  if (!D.matches.length) {
    $("main").innerHTML = `${topBar("mytt")}<div class="state"><h2>Noch keine Daten</h2><p>Der Export (<code>scripts/export.py --pb</code>) hat noch nichts geschrieben.</p><button class="btn" data-act="reload">Neu laden</button></div>`;
    return;
  }
  render();
}

/* ---------- router + global clicks ---------- */
function render() {
  if (!D) return;
  const [, a = "", b] = (location.hash || "#/").split("/");
  const r = a === "" ? ["overview"] : a === "saison" ? ["saison", +b] : a === "gegner" && b !== undefined ? ["gegnerD", +b] : [a];
  const view = V[r[0]] || V.overview;
  closeSheet();
  $("main").innerHTML = view(r[1]);
  view.after && view.after(r[1]);
  const tab = a === "" ? "overview" : a.startsWith("saison") ? "saisons" : a;
  $("nav").querySelectorAll("a").forEach((x) => x.classList.toggle("on", x.dataset.tab === tab));
  window.scrollTo(0, 0);
}
document.addEventListener("click", (e) => {
  const act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "theme") { const n = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = n; localStorage.setItem("mytt-theme", n); return; }
  if (act === "logout") { pb.authStore.clear(); D = null; location.hash = "#/"; return showLogin(); }
  if (act === "reload") return load();
  const more = e.target.closest("[data-more]")?.dataset.more;
  if (more === "opp") { oShown += PAGE; return V.gegner.fill(); }
  if (more === "match") { mShown += PAGE; return V.spiele.fill(); }
  const m = e.target.closest("[data-m]"); if (m) { openSheet(+m.dataset.m); return; }
  const g = e.target.closest("[data-go]"); if (g) { g.dataset.go === location.hash ? closeSheet() : (location.hash = g.dataset.go); }
});
addEventListener("hashchange", render);

pb.authStore.isValid && pb.authStore.record?.collectionName === "users" ? load() : showLogin();
