"""New feature screens: Head-to-Head, TTR History, Statistics dashboard.

Built on the library modules (head_to_head, history, statistics) with the
async client paths. All fetches run as Textual workers to keep the UI
responsive.
"""

from typing import Any

from textual.app import ComposeResult
from textual.containers import Center, Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Static,
)
from textual.worker import Worker, WorkerState

__all__ = ["HeadToHeadScreen", "HistoryScreen", "StatsScreen"]


class HeadToHeadScreen(Screen):
    """Head-to-head comparison vs any player.

    Flow: enter opponent name -> resolve via player search -> pick candidate
    -> view all recorded matches with per-game scores.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("r", "reset", "Reset"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._worker: Worker | None = None
        self._candidates: list[tuple[str, str, str]] = []  # (nu_id, name, club)

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="h2h-container"):
            yield Label("Head-to-Head", id="h2h-title")
            yield Static(
                "Enter an opponent name (e.g. 'Lorrmann, Jens') and press Search.",
                id="h2h-status",
            )
            with Horizontal(id="h2h-search-row"):
                yield Input(placeholder="Opponent name...", id="h2h-name-input")
                yield Button("Search", id="h2h-search-btn", variant="primary")
            yield DataTable(id="h2h-table")
            with Center():
                yield Button("Back", id="h2h-back-btn", variant="default")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#h2h-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = True
        table.add_columns("NU-ID", "Player", "Club")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Enter in the opponent-name field triggers resolve."""
        if event.input.id == "h2h-name-input":
            self._start_resolve()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "h2h-back-btn":
            self.app.pop_screen()
        elif event.button.id == "h2h-search-btn":
            self._start_resolve()

    def action_back(self) -> None:
        self.app.pop_screen()

    def _update_status(self, msg: str) -> None:
        self.query_one("#h2h-status", Static).update(msg)

    def _start_resolve(self) -> None:
        from ..head_to_head import resolve_person_id

        name_input = self.query_one("#h2h-name-input", Input)
        btn = self.query_one("#h2h-search-btn", Button)
        query = name_input.value.strip()
        if not query:
            self._update_status("[red]Please enter a name[/]")
            return

        name_input.disabled = True
        btn.disabled = True
        self._update_status(f"[yellow]🔍 Resolving '{query}'...[/]")

        scraper = self.app.get_scraper()
        # seed cookies if needed
        if not scraper.session.cookies:
            from ..session_store import (
                DEFAULT_SESSION_PATH,
                load_storage_state,
                to_cookie_jar,
            )

            for n, v in to_cookie_jar(load_storage_state(DEFAULT_SESSION_PATH)).items():
                scraper.session.cookies.set(n, v)

        async def do_resolve():
            return await resolve_person_id(query, scraper.http_client())

        self._worker = self.run_worker(do_resolve(), name="h2h_resolve")

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.name == "h2h_resolve" and event.state == WorkerState.SUCCESS:
            name_input = self.query_one("#h2h-name-input", Input)
            btn = self.query_one("#h2h-search-btn", Button)
            name_input.disabled = False
            btn.disabled = False

            candidates = event.worker.result or []
            self._candidates = candidates
            if not candidates:
                self._update_status("[red]No players found[/]")
                return
            if len(candidates) == 1:
                self._show_h2h(candidates[0][0], candidates[0][1])
                return
            # multiple candidates: show picker in the table
            self._update_status("Multiple matches — select one:")
            table = self.query_one("#h2h-table", DataTable)
            table.clear()
            for nu_id, name, club in candidates:
                table.add_row(nu_id, name, club, key=nu_id)
        elif event.worker.name == "h2h_fetch" and event.state == WorkerState.SUCCESS:
            h2h = event.worker.result
            self._render_matches(h2h)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.row_key and event.row_key.value:
            nu_id = str(event.row_key.value)
            name = next((n for i, n, _ in self._candidates if i == nu_id), nu_id)
            self._show_h2h(nu_id, name)

    def _show_h2h(self, nu_id: str, name: str) -> None:
        from ..head_to_head import fetch_head_to_head

        self._update_status(f"[yellow]⚔ Fetching head-to-head vs {name}...[/]")
        table = self.query_one("#h2h-table", DataTable)
        table.clear()

        async def do_fetch():
            return await fetch_head_to_head(nu_id)

        self.run_worker(do_fetch(), name="h2h_fetch")

    def _render_matches(self, h2h) -> None:
        table = self.query_one("#h2h-table", DataTable)
        table.clear(columns=True)
        table.add_columns("Date", "Type", "Sets", "Result", "Games")
        for m in sorted(h2h.matches, key=lambda m: m.date, reverse=True):
            verdict = "[green]WIN[/]" if m.won else "[red]LOSS[/]"
            games = "  ".join(f"{g.own}:{g.other}" for g in m.games)
            table.add_row(
                m.date.strftime("%d.%m.%Y"), m.kind, m.result, verdict, games
            )
        emoji = "🏆" if h2h.wins > h2h.losses else "😬"
        self._update_status(
            f"{emoji} Balance vs {len(h2h.matches)} matches: "
            f"[bold]{h2h.balance}[/] (wins:losses)"
        )


class MatchDetailScreen(Screen):
    """Modal-style detail view of one history event's matches."""

    BINDINGS = [("escape", "back", "Back")]

    def __init__(self, event: dict[str, Any]) -> None:
        super().__init__()
        self._event = event

    def compose(self) -> ComposeResult:
        ev = self._event
        yield Header(show_clock=True)
        with Vertical(id="matchdetail-container"):
            yield Label(
                f"{ev.get('formattedEventDate', '')} — {ev.get('event_name', '')}",
                id="md-title",
            )
            yield Static("", id="md-status")
            yield DataTable(id="md-table")
            with Center():
                yield Button("Back", id="md-back-btn", variant="default")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#md-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = True
        table.add_columns("#", "Opponent", "Sets (you:opp)", "Games", "TTR opp")

        ev = self._event
        wins = 0
        own_ttr = ev.get("ttr_before")
        for i, m in enumerate(ev.get("match") or [], 1):
            o, t = m.get("own_sets") or 0, m.get("other_sets") or 0
            won = o > t
            wins += won
            verdict = "[green]W[/]" if won else "[red]L[/]"
            # per-game scores
            games_parts = []
            for k in range(1, 8):
                go, gt = m.get(f"own_set{k}"), m.get(f"other_set{k}")
                if not go:  # 0/None = game not played
                    break
                games_parts.append(f"{go}:{gt}")
            games = "  ".join(games_parts) or "—"
            table.add_row(
                f"{verdict}", str(m.get("other_person_name", "?")),
                f"{o}:{t}", games, str(m.get("other_ttr", "?")),
                key=str(i),
            )

        n = len(ev.get("match") or [])
        emoji = "🏆" if wins * 2 > n else ("😐" if wins == n // 2 else "💪")
        delta = ev.get("ttr_delta") or 0
        color = "green" if delta >= 0 else "red"
        status = self.query_one("#md-status", Static)
        status.update(
            f"{emoji} {wins}:{n - wins} in matches | TTR {own_ttr} → {ev.get('ttr_after')} "
            f"([{color}]{delta:+d}[/])"
        )
        table.focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "md-back-btn":
            self.app.pop_screen()

    def action_back(self) -> None:
        self.app.pop_screen()


class HistoryScreen(Screen):
    """Full TTR-history browser: fetch by year range, browse events+matches."""

    BINDINGS = [
        ("escape", "back", "Back"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._worker: Worker | None = None
        self._events: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="history-container"):
            yield Label("TTR History", id="history-title")
            with Horizontal(id="history-range-row"):
                yield Input(placeholder="From (YYYY)", value="2005", id="history-from")
                yield Input(placeholder="To (YYYY)", value="2026", id="history-to")
                yield Button("Fetch", id="history-fetch-btn", variant="primary")
            yield Static("Fetch your complete match history.", id="history-status")
            yield DataTable(id="history-table")
            with Center():
                yield Button("Back", id="history-back-btn", variant="default")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#history-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = True
        table.add_columns("Date", "Event", "Type", "Δ TTR", "TTR", "Matches")
        table.focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter on an event row opens the match-detail view."""
        if event.row_key.value is None:
            return
        try:
            ev = next(
                e for e in self._events
                if str(e.get("event_id")) == str(event.row_key.value)
            )
        except StopIteration:
            return
        matches = ev.get("match") or []
        if not matches:
            self._update_status(
                f"[dim]No match details for {ev.get('formattedEventDate')} "
                f"(event_id {ev.get('event_id')})[/]"
            )
            return
        self.app.push_screen(MatchDetailScreen(ev))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Enter in a year field triggers fetch."""
        if event.input.id in ("history-from", "history-to"):
            self._start_fetch()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "history-back-btn":
            self.app.pop_screen()
        elif event.button.id == "history-fetch-btn":
            self._start_fetch()

    def action_back(self) -> None:
        self.app.pop_screen()

    def _update_status(self, msg: str) -> None:
        self.query_one("#history-status", Static).update(msg)

    def _start_fetch(self) -> None:
        import asyncio

        from ..config import HISTORY_ENDPOINT
        from ..history import parse_history_blob, merge_histories, even_windows
        from ..http_client import CaptchaBlocked

        f_in = self.query_one("#history-from", Input)
        t_in = self.query_one("#history-to", Input)
        btn = self.query_one("#history-fetch-btn", Button)

        try:
            start = f"{int(f_in.value.strip())}-01-01"
            end = f"{int(t_in.value.strip())}-12-31"
        except ValueError:
            self._update_status("[red]Years must be numeric[/]")
            return

        btn.disabled = True
        self._update_status("[yellow]⏳ Fetching history (this walks date windows — may take minutes)...[/]")

        scraper = self.app.get_scraper()
        if not scraper.session.cookies:
            from ..session_store import (
                DEFAULT_SESSION_PATH,
                load_storage_state,
                to_cookie_jar,
            )

            for n, v in to_cookie_jar(load_storage_state(DEFAULT_SESSION_PATH)).items():
                scraper.session.cookies.set(n, v)

        async def do_fetch():
            """Walk windows via the ttr-historie endpoint (not velocity-limited
            the way the community history route is)."""
            from datetime import date as _date

            s, e = _date.fromisoformat(start), _date.fromisoformat(end)
            client = scraper.http_client()
            parts = []
            for w_start, w_end in even_windows(s, e, 92):
                url = (
                    f"https://www.mytischtennis.de/rankings/ttr-historie"
                    f"?show=everything&match-filter=all"
                    f"&from={w_start.isoformat()}&until={w_end.isoformat()}"
                    f"&_data=routes%2F%24"
                )
                await client._throttle()
                async with client._client:
                    from fastreq import ReturnType

                    resp = await client._client.request(
                        url, return_type=ReturnType.RESPONSE
                    )
                if resp.status_code != 200:
                    raise RuntimeError(f"history {w_start}..{w_end} -> {resp.status_code}")
                parts.append(parse_history_blob({}, resp.text))
            events = merge_histories(parts)
            # sort newest first for display
            return sorted(
                events,
                key=lambda ev: ev.get("event_date_time") or "",
                reverse=True,
            )

        self._worker = self.run_worker(do_fetch(), name="history_fetch")

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.name != "history_fetch":
            return
        btn = self.query_one("#history-fetch-btn", Button)
        btn.disabled = False
        if event.state == WorkerState.SUCCESS:
            self._events = event.worker.result or []
            self._render_events()
        elif event.state == WorkerState.ERROR:
            self._update_status(f"[red]History fetch failed: {event.worker.error}[/]")

    def _render_events(self) -> None:
        table = self.query_one("#history-table", DataTable)
        table.clear()
        if not self._events:
            self._update_status("No events found.")
            return
        mc_claimed = sum(e.get("match_count") or 0 for e in self._events)
        mc_embedded = sum(len(e.get("match") or []) for e in self._events)
        for ev in self._events:
            d = ev.get("ttr_delta")
            color = "green" if (d or 0) > 0 else ("red" if (d or 0) < 0 else "dim")
            delta_str = f"[{color}]{d:+d}[/]" if d is not None else "—"
            table.add_row(
                ev.get("formattedEventDate", ""),
                (ev.get("event_name") or "")[:60],
                ev.get("type", ""),
                delta_str,
                str(ev.get("ttr_after", "")),
                f"{len(ev.get('match') or [])}/{ev.get('match_count', 0)}",
                key=str(ev.get("event_id")),
            )
        pct = 100 * mc_embedded / mc_claimed if mc_claimed else 100
        self._update_status(
            f"[green]✓ {len(self._events)} events | {mc_embedded}/{mc_claimed} "
            f"match details ({pct:.0f}%)[/]"
        )


class StatsScreen(Screen):
    """Personal statistics dashboard: TTR summary + quick aggregates."""

    BINDINGS = [
        ("escape", "back", "Back"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._worker: Worker | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="stats-container"):
            yield Label("Statistics", id="stats-title")
            yield Static("Loading...", id="stats-body")
            with Center():
                yield Button("Back", id="stats-back-btn", variant="default")
        yield Footer()

    def on_mount(self) -> None:
        self._refresh()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "stats-back-btn":
            self.app.pop_screen()

    def action_back(self) -> None:
        self.app.pop_screen()

    def _refresh(self) -> None:
        from ..aggregations import (
            home_away_split,
            opponent_stats,
            season_ttr_deltas,
            sparkline,
            ttr_summary_from_events,
        )

        body = self.query_one("#stats-body", Static)
        tables = self.app.get_tables()

        lines: list[str] = []

        # 1. TTR summary (live API)
        lines.append("[bold]TTR Summary[/]")
        lines.append("[dim]loading from API...[/]")

        # 2. Aggregates from already-fetched data
        events = tables.get("ttr_history_events")
        matches = tables.get("ttr_history_matches")
        if events is not None and events.height:
            ev_dicts = events.to_dicts()
            s = ttr_summary_from_events(ev_dicts)
            if s["current"] is not None:
                lines.append("")
                lines.append("[bold]TTR Trajectory[/]")
                lines.append(
                    f"Current: [bold]{s['current']}[/] | start {s['start']} "
                    f"(net {s['net_delta']:+d}) | min {s['min']} | max {s['max']}"
                )
                lines.append(f"Events: {s['events']} | ↑ {s['ups']} / ↓ {s['downs']}")
                ttrs = [
                    e["ttr_after"]
                    for e in sorted(ev_dicts, key=lambda x: x["event_date_time"])
                    if e.get("ttr_after") is not None
                ]
                lines.append(f"[cyan]{sparkline(ttrs, width=70)}[/]")
                lines.append("")

            hs = home_away_split(ev_dicts)
            lines.append("[bold]Home/Away[/]")
            lines.append(f"🏠 {hs['home']}   ✈ {hs['away']}"
                         + (f"   ? {hs['unknown']}" if hs["unknown"] else ""))

            seasons = season_ttr_deltas(ev_dicts)
            if seasons:
                lines.append("")
                lines.append("[bold]Net Δ per season[/]")
                for year, d in seasons:
                    color = "green" if d > 0 else ("red" if d < 0 else "dim")
                    bar = "█" * min(20, abs(d) // 5)
                    lines.append(f"  {year}: [{color}]{d:+d} {bar}[/]")

            rows = opponent_stats(ev_dicts, top=10)
            if rows:
                lines.append("")
                lines.append("[bold]Top opponents[/] (by matches)")
                for r in rows:
                    color = "green" if r["win_pct"] >= 50 else "red"
                    lines.append(
                        f"  {r['opponent'][:26]:26s} {r['matches']:3d}  "
                        f"[{color}]{r['win_pct']:3d}%[/] ({r['wins']}W/{r['losses']}L)"
                    )

        if matches is not None and matches.height:
            own = matches["own_sets"].to_list()
            other = matches["other_sets"].to_list()
            wins = sum(1 for o, t in zip(own, other) if o > t)
            lines.append("")
            lines.append("[bold]Recent matches (embedded)[/]")
            lines.append(f"Wins: {wins} / {matches.height}")

        body.update("\n".join(lines))

        # kick off the live summary fetch
        async def do_summary():
            from ..statistics import fetch_ttr_summary

            return await fetch_ttr_summary()

        self._worker = self.run_worker(do_summary(), name="stats_summary")

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.name != "stats_summary":
            return
        if event.state == WorkerState.SUCCESS:
            s = event.worker.result
            body = self.query_one("#stats-body", Static)
            current = str(body.render())
            # replace the loading placeholder
            qttr = s.qttr_date.strftime("%d.%m.%Y") if s.qttr_date else "?"
            maxd = s.max_ttr_date.strftime("%d.%m.%Y") if s.max_ttr_date else "?"
            current = current.replace(
                "[bold]TTR Summary[/]\n[dim]loading from API...[/]",
                "[bold]TTR Summary (live)[/]\n"
                f"Highest TTR: [bold]{s.max_ttr}[/] on {maxd}"
                f" · Q-TTR computed: {qttr}",
            )
            body.update(current)
