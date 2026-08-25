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
        from ..history import fetch_history_range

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
            return await fetch_history_range(start, end, client=scraper.http_client())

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
        delta_icon = lambda d: ("[green]+" if (d or 0) > 0 else "[red]" if (d or 0) < 0 else "[dim]") + (
            f"{d:+d}[/]" if d is not None else "—"
        )
        for ev in self._events:
            table.add_row(
                ev.get("formattedEventDate", ""),
                (ev.get("event_name") or "")[:60],
                ev.get("type", ""),
                delta_icon(ev.get("ttr_delta")),
                str(ev.get("ttr_after", "")),
                f"{len(ev.get('match') or [])}/{ev.get('match_count', 0)}",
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
            total_delta = sum(d or 0 for d in events["ttr_delta"].to_list())
            ups = sum(1 for d in events["ttr_delta"].to_list() if (d or 0) > 0)
            downs = sum(1 for d in events["ttr_delta"].to_list() if (d or 0) < 0)
            lines.append("")
            lines.append("[bold]TTR Events (fetched)[/]")
            lines.append(f"Events: {events.height} | Net Δ: {total_delta:+d}")
            lines.append(f"TTR up: {ups} | down: {downs}")

            # sparkline of TTR over time (oldest -> newest)
            ttrs = [v for v in reversed(events["ttr_after"].to_list()) if v]
            if len(ttrs) > 2:
                lines.append("")
                lines.append("[bold]TTR trajectory[/] (oldest → newest)")
                lines.append(_sparkline(ttrs, width=70))
                lo, hi = min(ttrs), max(ttrs)
                first, last = ttrs[0], ttrs[-1]
                lines.append(f"[dim]{lo} ┤ {first} → {last} ({last - first:+d}) ┤ {hi}[/]")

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
            current = current.replace(
                "[bold]TTR Summary[/]\n[dim]loading from API...[/]",
                "[bold]TTR Summary[/]\n"
                f"Highest TTR: [bold]{s.max_ttr}[/]"
                f" ({s.max_ttr_date.strftime('%d.%m.%Y') if s.max_ttr_date else '?'})"
                f" · Q-TTR computed: {s.qttr_date.strftime('%d.%m.%Y') if s.qttr_date else '?'}",
            )
            body.update(current)


def _sparkline(values: list[int], width: int = 60) -> str:
    """Render a unicode block-character sparkline of integer values."""
    blocks = "▁▂▃▄▅▆▇█"
    if not values:
        return ""
    # downsample to fit width
    step = max(1, len(values) // width)
    sampled = values[::step][:width]
    lo, hi = min(sampled), max(sampled)
    rng = hi - lo or 1
    return "".join(blocks[min(7, int((v - lo) * 8 / rng))] for v in sampled)
