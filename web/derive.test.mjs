// Run: node --test web/derive.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { derive, seasonOf, toDate } from "./derive.js";

const ev = (event_id, date, before, after, k = 16) => ({ event_id, date: `${date} 18:00:00.000Z`, ttr_before: before, ttr_after: after, alteration_constant: k });
const m = (id, event_id, date, opp, won, exp, oppTtr, own, season, sets) => ({
  id, event_id, date: `${date} 18:00:00.000Z`, season, competition: "Kreisliga A", kind: "meeting",
  opponent_id: opp, opponent_name: opp, opponent_team: "TTC X", opponent_ttr: oppTtr, own_ttr: own,
  expected: exp, won, sets_own: won ? 3 : 1, sets_other: won ? 1 : 3, games: sets,
});
const G4 = [[11, 5], [9, 11], [11, 7], [11, 9]];
const G5 = [[11, 5], [9, 11], [11, 7], [9, 11], [11, 9]];

const EVENTS = [ev("e1", "2024-09-10", 1600, 1610), ev("e2", "2025-03-01", 1610, 1605), ev("e3", "2025-09-20", 1605, 1620)];
const MATCHES = [
  m("a", "e1", "2024-09-10", "NU1", true, 0.5, 1600, 1600, "24/25", G4),
  m("b", "e1", "2024-09-10", "NU2", true, 0.6, 1580, 1600, "24/25", G5),
  m("c", "e2", "2025-03-01", "NU1", false, 0.55, 1590, 1610, "24/25", G4),
  m("d", "e3", "2025-09-20", "NU1", true, 0.3, 1760, 1605, "25/26", G4),
];

test("season boundary is July", () => {
  assert.equal(seasonOf(toDate("2025-07-01 00:00:00.000Z")), "25/26");
  assert.equal(seasonOf(toDate("2025-06-30 23:00:00.000Z")), "24/25");
});

test("seasons take TTR from first event before to last event after", () => {
  const d = derive(EVENTS, MATCHES, null);
  assert.deepEqual(d.seasons.map((s) => [s.id, s.start, s.end, s.delta, s.w, s.l]), [
    ["24/25", 1600, 1605, 5, 2, 1],
    ["25/26", 1605, 1620, 15, 1, 0],
  ]);
  assert.equal(d.current.id, "25/26");
  assert.deepEqual(d.seasons[0].five, [1, 0]);
});

test("opponents aggregate across seasons, most frequent first", () => {
  const d = derive(EVENTS, MATCHES, null);
  const o = d.opponents[0];
  assert.equal(o.key, "NU1");
  assert.deepEqual([o.n, o.w, o.l], [3, 2, 1]);
  assert.ok(Math.abs(o.expW - 1.35) < 1e-9);
  assert.equal(d.matches.find((x) => x.id === "c").oppIdx, 0);
});

test("best win is the least expected win; curve and ttr come from events/meta", () => {
  const d = derive(EVENTS, MATCHES, { ttr: 1620, max_ttr: 1700, max_ttr_date: "2024-11-30 00:00:00.000Z", synced_at: "2026-12-12 14:24:00.000Z" });
  assert.equal(d.best.id, "d");
  assert.equal(d.ttr, 1620);
  assert.equal(d.max.ttr, 1700);
  assert.equal(d.curve.length, EVENTS.length + 1);
  assert.equal(d.curve.at(-1)[1], 1620);
  assert.equal(d.since, 2024);
});

test("league matches split 'League | Home : Away'; tournaments keep their title", () => {
  const ms = [
    { ...MATCHES[0], competition: "BL-Erwachsene | TSV A : TSV B" },
    { ...MATCHES[3], competition: "Bezirksrangliste Herren", kind: "tournament" },
  ];
  const d = derive(EVENTS, ms, null);
  assert.deepEqual([d.matches[0].comp, d.matches[0].fixture], ["BL-Erwachsene", "TSV A : TSV B"]);
  assert.deepEqual([d.matches[1].comp, d.matches[1].fixture], ["Bezirksrangliste Herren", ""]);
  assert.equal(d.seasons[0].league, "BL-Erwachsene");
  assert.equal(d.seasons[1].league, "Turniere");
});

test("per-match delta is K * (result - expectation)", () => {
  const d = derive(EVENTS, MATCHES, null);
  assert.ok(Math.abs(d.matches.find((x) => x.id === "b").delta - 16 * 0.4) < 1e-9);
});

test("empty data does not throw", () => {
  const d = derive([], [], null);
  assert.equal(d.current, null);
  assert.equal(d.best, null);
  assert.deepEqual(d.curve, []);
});
