// Derive every view model from the raw PocketBase records (events, matches, meta).
// Pure function: no DOM, no network — tested in derive.test.mjs.

const BUCKETS = [
  ["viel stärker", (d) => d > 150],
  ["stärker", (d) => d > 50 && d <= 150],
  ["gleich", (d) => Math.abs(d) <= 50],
  ["schwächer", (d) => d < -50 && d >= -150],
  ["viel schwächer", (d) => d < -150],
];

// PocketBase date "2025-11-30 18:00:00.000Z" -> Date (mytt local time stored as UTC)
export const toDate = (s) => new Date(s.replace(" ", "T"));
export const yearFrac = (d) => d.getUTCFullYear() + (d - Date.UTC(d.getUTCFullYear(), 0, 1)) / 31536e6;
export const seasonOf = (d) => {
  const y = d.getUTCMonth() >= 6 ? d.getUTCFullYear() : d.getUTCFullYear() - 1;
  return `${String(y % 100).padStart(2, "0")}/${String((y + 1) % 100).padStart(2, "0")}`;
};

export function derive(rawEvents, rawMatches, meta) {
  const events = rawEvents
    .map((e) => ({ ...e, date: toDate(e.date) }))
    .sort((a, b) => a.date - b.date);
  const evById = new Map(events.map((e) => [e.event_id, e]));

  const matches = rawMatches
    .map((m) => {
      const ev = evById.get(m.event_id);
      const k = ev?.alteration_constant || 16;
      // league matches are named "League | Home : Away", tournaments by their title
      const [league, fixture] = (m.competition || "").split(" | ");
      return {
        id: m.id, date: toDate(m.date), season: m.season, comp: league, fixture: fixture || "", kind: m.kind,
        oppId: m.opponent_id, opp: m.opponent_name || "Unbekannt", team: m.opponent_team || "",
        oppTtr: m.opponent_ttr, own: m.own_ttr, exp: m.expected ?? 0.5, won: !!m.won,
        sw: m.sets_own ?? 0, sl: m.sets_other ?? 0, sets: m.games || [],
        // per-match TTR effect: the formula is applied per event and rounded once,
        // so this is the unrounded share of this match
        delta: k * ((m.won ? 1 : 0) - (m.expected ?? 0.5)),
        evBefore: ev?.ttr_before, evAfter: ev?.ttr_after,
      };
    })
    .sort((a, b) => a.date - b.date || a.id.localeCompare(b.id));
  matches.forEach((m, i) => (m.idx = i));

  // seasons: TTR from first event's before to last event's after
  const sMap = new Map();
  for (const e of events) {
    const s = seasonOf(e.date);
    const x = sMap.get(s) || { id: s, first: e.date, start: e.ttr_before, end: e.ttr_after, ms: [] };
    x.end = e.ttr_after;
    sMap.set(s, x);
  }
  for (const m of matches) {
    if (!sMap.has(m.season)) sMap.set(m.season, { id: m.season, first: m.date, start: m.own, end: m.own, ms: [] });
    sMap.get(m.season).ms.push(m);
  }
  const seasons = [...sMap.values()]
    .sort((a, b) => a.first - b.first)
    .map((s, i) => {
      const five = s.ms.filter((m) => m.sets.length === 5);
      const comps = new Map();
      s.ms.forEach((m) => m.kind === "meeting" && comps.set(m.comp, (comps.get(m.comp) || 0) + 1));
      const league = [...comps].sort((a, b) => b[1] - a[1])[0]?.[0] || "Turniere";
      return {
        idx: i, id: s.id, league, start: s.start, end: s.end, delta: s.end - s.start,
        w: s.ms.filter((m) => m.won).length, l: s.ms.filter((m) => !m.won).length,
        oppAvg: s.ms.length ? Math.round(s.ms.reduce((a, m) => a + m.oppTtr, 0) / s.ms.length) : null,
        five: [five.filter((m) => m.won).length, five.filter((m) => !m.won).length],
        ids: s.ms.map((m) => m.idx),
      };
    });
  const seasonIdx = new Map(seasons.map((s) => [s.id, s.idx]));
  matches.forEach((m) => (m.seasonIdx = seasonIdx.get(m.season)));

  // opponents
  const oMap = new Map();
  for (const m of matches) {
    const key = m.oppId || m.opp;
    const o = oMap.get(key) || { key, name: m.opp, team: "", n: 0, w: 0, l: 0, sw: 0, sl: 0, five: [0, 0], expW: 0, ttr: 0, ids: [] };
    o.n++; m.won ? o.w++ : o.l++; o.sw += m.sw; o.sl += m.sl; o.expW += m.exp;
    o.ttr = m.oppTtr; o.name = m.opp; if (m.team) o.team = m.team; o.ids.push(m.idx);
    if (m.sets.length === 5) o.five[m.won ? 0 : 1]++;
    oMap.set(key, o);
  }
  const opponents = [...oMap.values()].sort((a, b) => b.n - a.n || b.ids.at(-1) - a.ids.at(-1));
  opponents.forEach((o, i) => (o.idx = i));
  const oppIdx = new Map(opponents.map((o) => [o.key, o.idx]));
  matches.forEach((m) => (m.oppIdx = oppIdx.get(m.oppId || m.opp)));

  const expect = BUCKETS.map(([label, f]) => {
    const ms = matches.filter((m) => f(m.oppTtr - m.own));
    return { label, n: ms.length, exp: ms.reduce((a, m) => a + m.exp, 0) / (ms.length || 1), act: ms.filter((m) => m.won).length / (ms.length || 1) };
  }).filter((b) => b.n >= 5);

  const curve = events.length ? [[yearFrac(events[0].date) - 0.001, events[0].ttr_before], ...events.map((e) => [yearFrac(e.date), e.ttr_after])] : [];
  const wins = matches.filter((m) => m.won);
  const best = wins.length ? wins.reduce((a, m) => (m.exp < a.exp ? m : a)) : null;

  return {
    events, matches, seasons, opponents, expect, curve, best,
    current: seasons.at(-1) || null,
    ttr: meta?.ttr ?? events.at(-1)?.ttr_after ?? null,
    max: meta?.max_ttr ? { ttr: meta.max_ttr, date: meta.max_ttr_date ? toDate(meta.max_ttr_date) : null } : null,
    syncedAt: meta?.synced_at ? toDate(meta.synced_at) : null,
    since: events[0]?.date.getUTCFullYear() ?? null,
  };
}
