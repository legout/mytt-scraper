/// <reference path="../pb_data/types.d.ts" />
// mytt-web schema: events, matches, meta (see docs/plans/mytt-web.md).
// Read access for logged-in users only; writes only by the superuser (mytt export).
migrate((app) => {
  const authed = '@request.auth.id != ""';
  const base = (name, fields, indexes = []) =>
    new Collection({
      type: "base", name, fields, indexes,
      listRule: authed, viewRule: authed, createRule: null, updateRule: null, deleteRule: null,
    });
  const int = (name, required = false) => ({ type: "number", name, onlyInt: true, required });

  app.save(base("events", [
    { type: "text", name: "event_id", required: true },
    { type: "date", name: "date", required: true },
    { type: "text", name: "name" },
    { type: "text", name: "type" },
    int("ttr_before"), int("ttr_after"),
    { type: "number", name: "expected_result" },
    int("alteration_constant"), int("match_count"),
  ], [
    "CREATE UNIQUE INDEX idx_events_event_id ON events (event_id)",
    "CREATE INDEX idx_events_date ON events (date)",
  ]));

  app.save(base("matches", [
    { type: "text", name: "key", required: true }, // event_id:opponent_id:scheduled
    { type: "text", name: "event_id", required: true },
    { type: "date", name: "date", required: true },
    { type: "text", name: "season", required: true }, // "25/26"
    { type: "text", name: "competition" },
    { type: "text", name: "kind" }, // meeting | tournament (TTR history has singles only)
    { type: "text", name: "opponent_id" },
    { type: "text", name: "opponent_name" },
    { type: "text", name: "opponent_team" },
    int("opponent_ttr"), int("own_ttr"), // own_ttr = TTR before the event
    { type: "number", name: "expected", min: 0, max: 1 },
    { type: "bool", name: "won" },
    int("sets_own"), int("sets_other"),
    { type: "json", name: "games" }, // [[own, other], ...]
  ], [
    "CREATE UNIQUE INDEX idx_matches_key ON matches (key)",
    "CREATE INDEX idx_matches_date ON matches (date)",
    "CREATE INDEX idx_matches_opponent ON matches (opponent_id)",
  ]));

  app.save(base("meta", [
    { type: "date", name: "synced_at", required: true },
    int("ttr"), int("max_ttr"),
    { type: "date", name: "max_ttr_date" },
    { type: "date", name: "qttr_date" },
  ]));

  // no self sign-up: accounts are created by the admin
  const users = app.findCollectionByNameOrId("users");
  users.createRule = null;
  app.save(users);

  // batch API lets mytt export upsert many records per request
  const settings = app.settings();
  settings.batch.enabled = true;
  settings.batch.maxRequests = 200;
  app.save(settings);
}, (app) => {
  for (const name of ["meta", "matches", "events"]) {
    app.delete(app.findCollectionByNameOrId(name));
  }
  const users = app.findCollectionByNameOrId("users");
  users.createRule = "";
  app.save(users);
});
