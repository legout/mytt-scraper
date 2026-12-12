// Synthetic, deterministic demo data (invented names, seeded RNG).
// Every number on every screen is derived from MATCHES, so all views agree.
(function () {
  let seed = 20261212;
  const rnd = () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const gauss = () => { let u = 0; for (let i = 0; i < 6; i++) u += rnd(); return u - 3; };

  // name, club, base TTR, how often met (weight)
  const OPP = [
    ["Jens Meixner", "Post SV Ratingstadt", 1590, 6], ["Tim Kowalski", "SC Kleve 63", 1545, 5],
    ["Kai Hollunder", "SV Walsum 04", 1700, 4], ["Nils Brandt", "TuS Niederelk 1910", 1655, 3],
    ["Markus Vogt", "DJK St. Tönis", 1630, 3], ["Lukas Schmitt", "TV Asberg", 1570, 3],
    ["Felix Berger", "TTC Moers", 1615, 3], ["Robert Dahm", "SV Rheinkamp", 1685, 2],
    ["Minh Nguyen", "TTV Krefeld", 1745, 1], ["Jonas Walter", "Post SV Ratingstadt", 1650, 2],
    ["Sven Kühn", "SC Kleve 63", 1520, 2], ["Ali Demir", "TuS Niederelk 1910", 1600, 2],
    ["Paul Weber", "DJK St. Tönis", 1480, 2], ["Erik Lang", "TV Asberg", 1560, 2],
    ["Marco Ricci", "TTC Moers", 1710, 1], ["Jan Hoppe", "SV Walsum 04", 1535, 2],
  ];
  OPP.forEach(o => (o[3] = Math.ceil(o[3] / 2))); // a league rival is met 2–4 times a season, not 6
  // long tail: occasional opponents (tournaments, cup, other leagues)
  const FIRST = ["Ben","Lars","Tobias","Stefan","Florian","Daniel","Mario","Uwe","Kevin","Dennis","Frank","Oliver","Peter","Rene","Timo","Yannick","Marcel","Christian","Andreas","Dirk"];
  const LAST = ["Becker","Hofmann","Schulz","Krämer","Arnold","Busch","Fuchs","Graf","Jäger","Keller","Lorenz","Möller","Peters","Roth","Sauer","Thiel","Vogel","Winter","Ziegler","Haas"];
  const CLUBS = ["TTC Kamp-Lintfort","SV Budberg","TuS Xanten","TTV Geldern","DJK Kevelaer","SC Wesel","TV Voerde","TTF Neukirchen"];
  for (let i = 0; i < 40; i++) OPP.push([`${FIRST[i % 20]} ${LAST[(i * 7 + Math.floor(i / 20) * 3) % 20]}`, CLUBS[i % 8], Math.round(1610 + gauss() * 120), 1]);
  // id, league, wins, losses, TTR change (oldest first)
  const SEASONS = [
    ["18/19", "1. Kreisklasse", 24, 13, 21], ["19/20", "Kreisliga B", 19, 12, 14],
    ["20/21", "Kreisliga B", 8, 5, 11], ["21/22", "Kreisliga B", 14, 9, 11],
    ["22/23", "Kreisliga B", 29, 15, 22], ["23/24", "Kreisliga A", 27, 21, -12],
    ["24/25", "Kreisliga A", 31, 17, 18], ["25/26", "Kreisliga A", 23, 11, 34],
  ];
  const NOW = 1627;
  const expP = (own, opp) => 1 / (1 + Math.pow(10, (opp - own) / 150));
  const wsum = OPP.reduce((a, o) => a + o[3], 0);
  const pickOpp = () => { let r = rnd() * wsum; for (const o of OPP) { r -= o[3]; if (r <= 0) return o; } return OPP[0]; };

  function sets(won) {
    const loserSets = rnd() < 0.3 ? 0 : rnd() < 0.57 ? 1 : 2;
    const total = 3 + loserSets, loserIdx = new Set();
    while (loserIdx.size < loserSets) loserIdx.add(Math.floor(rnd() * (total - 1)));
    const out = [];
    for (let i = 0; i < total; i++) {
      const byWinner = !loserIdx.has(i);
      let lo = 3 + Math.floor(rnd() * 7), hi = 11;
      if (rnd() < 0.12) { lo = 10 + Math.floor(rnd() * 2); hi = lo + 2; }
      out.push(byWinner === won ? [hi, lo] : [lo, hi]); // own perspective
    }
    return out;
  }

  // older career (2008–2018) only as TTR points, no match details
  const curve = [[2008.25,1318],[2009,1361],[2010,1372],[2011,1401],[2012,1410],[2013,1441],[2014,1470],[2015,1478],[2016,1503],[2017,1512],[2018,1534]];
  let ttr = NOW - SEASONS.reduce((a, s) => a + s[4], 0);
  const matches = [], seasons = [];

  SEASONS.forEach(([id, league, w, l, delta], si) => {
    const year = 2000 + Number(id.slice(0, 2)), n = w + l, start = ttr;
    const ms = [];
    for (let i = 0; i < n; i++) {
      const o = pickOpp(), date = new Date(Date.UTC(year, 7, 25));
      date.setUTCDate(date.getUTCDate() + Math.round((i * 245) / n));
      const comp = rnd() < 0.1 ? "Pokal" : rnd() < 0.08 ? "Turnier" : league;
      const oppTtr = Math.round(start + (o[2] - 1640) + gauss() * 20); // league level moves with the player
      ms.push({ opp: o[0], club: o[1], oppTtr, date, comp, exp: expP(start, oppTtr) });
    }
    // exactly w wins, weighted by expectation; bias: over-performs vs stronger, under vs weaker
    const wt = ms.map(m => { const d = m.oppTtr - start; return Math.min(0.95, Math.max(0.05, m.exp + (d > 50 ? 0.08 : d < -50 ? -0.07 : 0))); });
    const won = new Set();
    while (won.size < w) {
      const free = ms.map((_, i) => i).filter(i => !won.has(i));
      let r = rnd() * free.reduce((a, i) => a + wt[i], 0);
      for (const i of free) { r -= wt[i]; if (r <= 0) { won.add(i); break; } }
    }
    ms.forEach((m, i) => { m.won = won.has(i); m.delta = Math.round(16 * ((m.won ? 1 : 0) - m.exp)); });
    let diff = delta - ms.reduce((a, m) => a + m.delta, 0);
    // nudge so the season sums to its real TTR change, spread evenly over wins (or losses)
    const pool = ms.filter(m => m.won === diff > 0);
    for (let j = 0; diff !== 0; j++) { pool[j % pool.length].delta += Math.sign(diff); diff -= Math.sign(diff); }
    curve.push([year + 0.58, start]);
    ms.forEach((m, i) => {
      m.sets = sets(m.won);
      m.sw = m.sets.filter(s => s[0] > s[1]).length; m.sl = m.sets.length - m.sw;
      m.own = ttr; ttr += m.delta; m.after = ttr;
      m.season = seasons.length; m.id = matches.length;
      matches.push(m);
      curve.push([year + 0.6 + (0.75 * i) / n, ttr]);
    });
    const five = ms.filter(m => m.sets.length === 5);
    seasons.push({ id, league, year, w, l, delta, start, end: ttr,
      oppAvg: Math.round(ms.reduce((a, m) => a + m.oppTtr, 0) / n),
      five: [five.filter(m => m.won).length, five.filter(m => !m.won).length] });
  });

  const byOpp = {};
  matches.forEach(m => {
    const o = (byOpp[m.opp] ||= { name: m.opp, club: m.club, n: 0, w: 0, l: 0, sw: 0, sl: 0, five: [0, 0], expW: 0, ttr: 0, ids: [] });
    o.n++; m.won ? o.w++ : o.l++; o.sw += m.sw; o.sl += m.sl; o.expW += m.exp; o.ttr = m.oppTtr; o.ids.push(m.id);
    if (m.sets.length === 5) o.five[m.won ? 0 : 1]++;
  });
  const opponents = Object.values(byOpp).sort((a, b) => b.n - a.n);
  opponents.forEach((o, i) => (o.idx = i));

  const B = [["viel stärker", d => d > 150], ["stärker", d => d > 50 && d <= 150], ["gleich", d => Math.abs(d) <= 50], ["schwächer", d => d < -50 && d >= -150], ["viel schwächer", d => d < -150]];
  const expect = B.map(([label, f]) => {
    const ms = matches.filter(m => f(m.oppTtr - m.own));
    return { label, n: ms.length, exp: ms.reduce((a, m) => a + m.exp, 0) / (ms.length || 1), act: ms.filter(m => m.won).length / (ms.length || 1) };
  }).filter(b => b.n >= 5); // shortcut: hide buckets too small to mean anything; real app may show n instead

  window.D = { player: { name: "Volker Steiner", club: "TTC Grünwald 1958", ttr: NOW }, curve, matches, seasons, opponents, expect };
})();
