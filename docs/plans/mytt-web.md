# mytt-web — Plan

Stand 2026-12-12. Grundlage: `PRODUCT.md` (Zweck, Nutzer, Prinzipien) und das freigegebene Mockup `sketches/dashboard/app.html`.

## Ziel

Private Handy-Web-App zur Analyse der eigenen Karriere. Snapshot-Modell: der Scraper exportiert, PocketBase hält Daten und Login, die App liest nur. Erreichbar nur im Tailnet.

```
mytt-scraper ──(mytt export, wöchentlich)──▶ PocketBase (SQLite, Auth, pb_public/) ◀── Handy (Tailnet)
```

## UI (aus dem Mockup)

Vier Tabs, dunkles Theme als Standard, helles per Umschalter (in `localStorage` gemerkt).

| Screen | Inhalt | Drill-down |
|---|---|---|
| Übersicht | TTR + Siegquoten-Ring, Kurve (Saison / 3 Saisons / Karriere), Leiste (5. Satz, Gegner-Ø, Spiele), Erwartung vs. Ergebnis, Form (12), TTR je Saison, Top-3-Rivalen, Bester Sieg | Balken → Saison, Rivale → Gegner, Form/Bester Sieg → Spiel |
| Saisons | Liste: Saison, Liga, Bilanz, TTR Start → Ende, Δ | Saison: Leiste, Kurve der Saison, Spielliste |
| Gegner | Suche (Name/Verein), Sortierung (Häufigste / Beste Bilanz / Stärkste) | Gegner: Bilanz, Sätze, 5. Satz, Erwartung vs. Siege, alle Duelle |
| Spiele | Filter Alle / Siege / Niederlagen, Saison-Auswahl | Spiel als Bottom-Sheet: Sätze, Erwartung, TTR vorher → nachher, Link zu allen Duellen |

Regeln, die beim Bau gelten:

- Jede Zahl gibt es nur an einer Stelle der Übersicht; Details stehen in den Drill-downs.
- Eine Zeilenvorlage je Ding (Spiel, Gegner, Saison) für alle Screens.
- Alle Kennzahlen werden im Client aus den Spielen berechnet (siehe Datenmodell) — keine vorberechneten Aggregate, die auseinanderlaufen können.
- Neu gegenüber dem Mockup: Login-Screen, Lade-, Leer- und Fehlerzustand, „Stand"-Datum aus dem letzten Sync.

## Datenmodell (PocketBase)

Drei Collections. Alles andere (Saisons, Gegner, Erwartungs-Buckets, Form, Kurve) wird im Client aus `matches` und `events` abgeleitet — ein `getFullList` über ca. 1.500 Spiele ist klein.

| Collection | Felder | Natürlicher Schlüssel |
|---|---|---|
| `events` | `event_id`, `date`, `name`, `type`, `ttr_before`, `ttr_after`, `expected_result` | `event_id` |
| `matches` | `key`, `event_id`, `date`, `season` („25/26"), `competition`, `opponent_id`, `opponent_name`, `opponent_team`, `opponent_ttr`, `own_ttr`, `ttr_before`, `ttr_after`, `expected` (0–1), `won`, `sets_own`, `sets_other`, `games` (JSON `[[11,7],…]`) | `key` = `event_id` + Spielnummer |
| `meta` (ein Datensatz) | `synced_at`, `ttr`, `max_ttr`, `max_ttr_date`, `qttr_date` | — |

- PB-Record-IDs werden deterministisch aus dem natürlichen Schlüssel erzeugt (15 Zeichen Hex aus SHA-1). Damit ist jeder Export ein Upsert ohne vorheriges Nachschlagen und doppelte Datensätze sind ausgeschlossen.
- Saison = Datum Juli–Juni („25/26"). Nur Einzel zählen für die Statistik; Doppel werden mitgespeichert, aber gefiltert.
- API-Regeln: list/view nur für eingeloggte Nutzer (`@request.auth.id != ""`), Schreiben nur für den Superuser (Export). Collections und Regeln als Migration in `pb_migrations/` versioniert.

## Export (`mytt export`)

Neuer Befehl im bestehenden Repo, nutzt nur vorhandene Bausteine:

1. Session über `ensure_session()`; ein abgelaufener Login (`SessionExpired`) bricht ab, statt leere Daten zu pushen.
2. Historie über `HistoryFetcher` — **inkrementell** ab `meta.synced_at` minus 30 Tage Puffer; der volle Lauf nur beim ersten Mal. Hält das Rate-Limit-Budget klein.
3. `fetch_ttr_summary()` für Höchstwert und QTTR-Datum.
4. Mapping auf die drei Collections, Upsert über die PB-REST-API (Batch-API, falls in den PB-Settings aktiviert, sonst einzeln). `requests` ist schon Dependency.
5. Zuerst als `--json out.json` (offline testbar, Fixture für Tests), dann `--pb URL`.

PB-URL und Superuser-Zugang nur aus Umgebungsvariablen (`MYTT_PB_URL`, `MYTT_PB_EMAIL`, `MYTT_PB_PASSWORD`), nie im Repo oder Chat.

## Frontend

- `pb_public/index.html` + `app.js` + vendored `pocketbase.umd.js`, kein Build-Schritt.
- Der Ableitungsteil aus `sketches/dashboard/app-data.js` (Saisons, Gegner, Buckets, Kurve) wird zur Datenschicht über PB-Records; die View-Funktionen aus `app.html` werden übernommen.
- Login über `pb.collection("users").authWithPassword`, Token in `pb.authStore`.

## Schritte

1. **Export** — Code fertig 2026-12-12: `src/mytt_scraper/export.py` (Mapping, deterministische IDs, PocketBase-Batch-Upsert), CLI `scripts/export.py` (`--json`, `--pb`, `--full`, `--since`, `--login`), Tests `tests/test_export.py`. Erster Live-Lauf 2026-12-12: ganze Karriere seit 2005 in ca. 135 Anfragen ohne einen 429/403 — 535 Events, 1.582 Spiele (100 % der von myTT gemeldeten Spiele mit Satzdetails), TTR-Kette lückenlos, 22 Saisons. Inkrementeller Lauf (`--pb` ohne `--full`) danach: 24 Anfragen.
   Datenfragen geklärt: Siegerwartung gibt es pro Spiel (`expected_result`, deutsche Dezimalzahl); die TTR-Historie enthält nur Einzel (`meeting` / `tournament`); Gegner haben nur den Mannschaftsnamen (bei Turnieren leer), keinen Verein; nicht gespielte Sätze kommen als `0:0`; pro Spiel gibt es kein TTR-Delta, nur pro Event (die App rechnet es mit `alteration_constant` nach).
2. **PocketBase-Setup** — erledigt 2026-12-12: eigene Instanz (nicht die vorhandene öffentliche), nur im Tailnet, per HTTPS. Migration `pb_migrations/1765540000_mytt_init.js` angewandt (Collections, Regeln, keine Selbstregistrierung, Batch-API an). Betriebsdetails im privaten Ops-Repo, nicht hier. Offen: App-User anlegen (Admin-UI).
3. **Export → PB** — erledigt 2026-12-12 (Upsert, inkrementell ab letztem Sync minus 30 Tage, `meta` zuletzt). Schlüssel `event_id:gegner:zeit`, bei zwei Spielen gegen denselben Gegner zur selben Zeit (Turnier: Gruppe + KO) mit Suffix `#1`.
4. **Frontend-Port** — erledigt 2026-12-12: `web/` (statisch, kein Build): `index.html`, `app.js` (Views, Login, Zustände), `derive.js` (alle Kennzahlen aus den Rohdaten, Tests: `node --test web/derive.test.mjs`), PocketBase-JS-SDK 0.29.0 unter `web/vendor/`, Manifest + Icons für „Zum Home-Bildschirm". Deploy: `rsync -a --delete --exclude '*.test.mjs' web/ <worker>:/var/lib/mytt-pb/public/`. Lange Listen (707 Gegner, 1.582 Spiele) zeigen je 100 Einträge mit „weitere anzeigen". Per-Spiel-TTR ist eine Näherung (`K × (Ergebnis − Erwartung)`), weil myTT nur pro Spieltag rundet.
5. **Betrieb** — erledigt 2026-12-12: PocketBase läuft als Container-Stack, nur im Tailnet. Täglicher Export als systemd-User-Timer auf demselben Host (06:15 + bis 30 min Zufall, `Persistent=true`): `uv run --no-sync python scripts/export.py --login --pb` aus einem Checkout des Repos, Zugangsdaten in einer EnvironmentFile (600), PocketBase über localhost. Ein Lauf kostet 2 Anfragen (TTR-Summary + ein Fenster); eingeloggt wird nur ohne gültige Session. Logs: `journalctl --user -u mytt-export.service`. Auf dem Handy als App (Chrome) geprüft.

## Offene Fragen

- Host für PocketBase: dieser Rechner oder ein anderer im Tailnet?
- Liefert der History-Payload den Gegner-Verein zuverlässig (`other_team_name` ist der Mannschaftsname, nicht der Verein)?
- Ist `expected_result` pro Spiel oder nur pro Event vorhanden? Falls nur pro Event, wird die Erwartung pro Spiel aus beiden TTR-Werten berechnet (Formel wie im Mockup).
- Doppel ganz ausblenden oder als eigener Filter in „Spiele"?
