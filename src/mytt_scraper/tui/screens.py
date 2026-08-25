"""TUI Screens for mytt-scraper."""

from pathlib import Path
from typing import Any

from textual.app import ComposeResult
from textual.containers import Center, Vertical, Horizontal
from textual.screen import Screen, ModalScreen
from textual.widgets import (
    Button, Footer, Header, Input, Label, Static, DataTable,
    Switch, Checkbox, ProgressBar, RichLog, Select, TextArea
)
from textual.reactive import reactive
from textual.worker import Worker, WorkerState

from ..utils.auth import login_with_playwright
from ..utils.query_model import (
    Filter, FilterOp, Query, Sort, SortDirection,
    Aggregation, AggFunc, GroupBy
)
from ..utils.query_executor import (
    PolarsQueryExecutor, DuckDBQueryExecutor,
    ValidationError, QueryExecutorError, UnsafeQueryError
)
from ..utils.table_provider import TableInfo, TableProvider, TableSource

__all__ = [
    "LoginScreen", "MainMenuScreen", "SearchScreen",
    "UserIdInputScreen", "ResultScreen", "BatchFetchScreen",
    "TablePreviewScreen", "TableListScreen"
]


class LoginScreen(Screen):
    """Screen for user login with stored-session-first flow.

    If a fresh persisted session exists (.mytt-session), offers a one-press
    "Continue as <name>" path — no credentials needed. Otherwise falls back
    to the username/password form. Credentials are session-only.
    """

    BINDINGS = [("q", "quit", "Quit")]

    def __init__(self) -> None:
        super().__init__()
        self._login_worker: Worker | None = None
        self._username: str = ""
        self._password: str = ""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="login-container"):
            yield Label("MyTischtennis Login", id="login-title")
            # Stored-session shortcut (mounted only when a fresh session exists)
            with Center(id="stored-session-area"):
                yield Button("Continue with stored session", id="continue-btn", variant="success")
            yield Static("", id="session-info")
            yield Input(placeholder="Username", id="username")
            yield Input(placeholder="Password", password=True, id="password")
            with Center():
                yield Button("Login with credentials", id="login-btn", variant="primary")
            yield Static("Enter credentials to continue", id="login-status")
        yield Footer()

    def on_mount(self) -> None:
        """Show/hide the stored-session shortcut based on session freshness."""
        from ..session_store import DEFAULT_SESSION_PATH, is_fresh, load_storage_state

        area = self.query_one("#stored-session-area", Center)
        info = self.query_one("#session-info", Static)
        state = load_storage_state(DEFAULT_SESSION_PATH)
        if is_fresh(state):
            age_hours = 0
            ts = (state or {}).get("mytt_saved_at")
            if ts:
                import time

                age_hours = int((time.time() - float(ts)) / 3600)
            info.update(
                f"[green]✓ Stored session found ({age_hours}h old)[/]"
            )
        else:
            area.display = False
            info.update("[dim]No stored session — enter credentials[/]")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle login button press."""
        if event.button.id == "login-btn":
            self._start_login()
        elif event.button.id == "continue-btn":
            self._start_stored_session_login()

    def _enter_app(self, username: str, password: str = "") -> None:
        """Create the searcher and move to the main menu."""
        self._username = username
        self._password = password
        status = self.query_one("#login-status", Static)
        status.update("[green]✓ Authenticated![/]")
        self.app.set_searcher(username, password, headless=True)
        self.set_timer(0.4, lambda: self.app.switch_screen("main_menu"))

    def _start_stored_session_login(self) -> None:
        """Enter the app using the stored session (no credentials needed)."""
        continue_btn = self.query_one("#continue-btn", Button)
        status = self.query_one("#login-status", Static)
        login_btn = self.query_one("#login-btn", Button)
        continue_btn.disabled = True
        login_btn.disabled = True
        status.update("[yellow]🔄 Verifying stored session...[/]")
        from ..session_store import DEFAULT_SESSION_PATH, load_storage_state, to_cookie_jar

        state = load_storage_state(DEFAULT_SESSION_PATH)
        cookies = to_cookie_jar(state)
        # Username unknown from the session file; use a display placeholder.
        # The real account identity comes from the cookies themselves.
        username = "stored-session"
        self._username = username
        s = self.app.set_searcher(username, "", headless=True)
        for name, value in cookies.items():
            s.session.cookies.set(name, value)
        status.update("[green]✓ Session loaded[/]")
        self.set_timer(0.3, lambda: self.app.switch_screen("main_menu"))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Enter in username/password triggers login."""
        if event.input.id in ("username", "password"):
            self._start_login()

    def _start_login(self) -> None:
        """Validate inputs and start background login worker."""
        username_input = self.query_one("#username", Input)
        password_input = self.query_one("#password", Input)
        login_btn = self.query_one("#login-btn", Button)
        status = self.query_one("#login-status", Static)

        self._username = username_input.value.strip()
        self._password = password_input.value

        if not self._username or not self._password:
            status.update("[red]Please enter both username and password[/]")
            return

        # Disable inputs and button during login
        username_input.disabled = True
        password_input.disabled = True
        login_btn.disabled = True
        login_btn.label = "Logging in..."

        # Update status
        status.update("[yellow]🔄 Starting login process...[/]")

        # Run login in background worker to keep UI responsive
        self._login_worker = self.run_worker(
            self._do_login(self._username, self._password),
            name="login_worker",
            description="Login to mytischtennis.de",
        )

    async def _do_login(self, username: str, password: str) -> dict:
        """Background worker task to perform login via Playwright.

        Args:
            username: Email/username for login
            password: Password for login

        Returns:
            Dict with 'success' bool and 'cookies' dict if successful
        """
        # Update status directly (async worker runs on main thread)
        self._update_status("[yellow]🌐 Connecting to mytischtennis.de...[/]")

        try:
            # Browser login; persists a reusable storage state on disk
            result = await login_with_playwright(username, password, headless=True)

            if result:
                cookies_dict = {
                    c.get("name", ""): c.get("value", "") for c in result.get("cookies", [])
                }
                return {'success': True, 'cookies': cookies_dict}
            else:
                return {'success': False, 'cookies': {}}
        except Exception as e:
            # Log error and return failure
            self._update_status(f"[red]❌ Error during login: {e}[/]")
            return {'success': False, 'cookies': {}}

    def _update_status(self, message: str) -> None:
        """Update the status display.

        Args:
            message: Status message to display
        """
        status = self.query_one("#login-status", Static)
        status.update(message)

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        """Handle worker state changes (completion, error, etc.).

        Args:
            event: Worker state change event
        """
        if event.worker.name != "login_worker":
            return

        if event.state == WorkerState.SUCCESS:
            # Login completed, check result
            result = event.worker.result
            if result and result.get('success'):
                self._handle_login_success(result.get('cookies', {}))
            else:
                self._handle_login_failure("Login failed. Please check your credentials.")
        elif event.state == WorkerState.ERROR:
            # Worker encountered an error
            error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
            self._handle_login_failure(f"Login error: {error_msg}")
        elif event.state == WorkerState.CANCELLED:
            # Worker was cancelled
            self._handle_login_failure("Login was cancelled.")

    def _handle_login_success(self, cookies: dict = None) -> None:
        """Handle successful login - store scraper and navigate to main menu.

        Args:
            cookies: Dictionary of cookies from successful login
        """
        status = self.query_one("#login-status", Static)
        status.update("[green]✓ Login successful![/]")

        # Create and store authenticated scraper in app state
        # Using PlayerSearcher which extends MyTischtennisScraper
        self.app.set_searcher(self._username, self._password, headless=True)

        # Transfer cookies to the scraper's session
        if cookies:
            scraper = self.app.get_scraper()
            if scraper:
                for name, value in cookies.items():
                    scraper.session.cookies.set(name, value)

        # Clear credentials from memory (session-only)
        self._password = ""

        # Navigate to main menu after brief delay to show success
        self.set_timer(0.5, lambda: self.app.switch_screen("main_menu"))

    def _handle_login_failure(self, message: str) -> None:
        """Handle login failure - show error and allow retry.

        Args:
            message: Error message to display
        """
        status = self.query_one("#login-status", Static)
        status.update(f"[red]❌ {message}[/]")

        # Re-enable inputs and button for retry
        self._enable_login_form()

    def _enable_login_form(self) -> None:
        """Re-enable the login form for retry."""
        username_input = self.query_one("#username", Input)
        password_input = self.query_one("#password", Input)
        login_btn = self.query_one("#login-btn", Button)

        username_input.disabled = False
        password_input.disabled = False
        login_btn.disabled = False
        login_btn.label = "Login"

        # Clear password for security
        password_input.value = ""
        self._password = ""

    def action_quit(self) -> None:
        """Quit the application."""
        # Cancel any running login worker
        if self._login_worker and self._login_worker.is_running:
            self._login_worker.cancel()
        self.app.exit()


class MainMenuScreen(Screen):
    """Main menu screen with navigation to all features.

    Supports fetching own profile and fetching external profiles by user ID,
    with background workers to keep the UI responsive.
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("l", "logout", "Logout"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._fetch_worker: Worker | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="menu-container"):
            yield Label("Main Menu", id="menu-title")
            yield Static("Select an action to continue", id="menu-status")
            with Center():
                yield Button("Fetch My Profile", id="fetch-profile", variant="primary")
            with Center():
                yield Button("Search Players", id="search-players")
            with Center():
                yield Button("Fetch by User ID", id="fetch-by-id")
            with Center():
                yield Button("Head-to-Head", id="head-to-head")
            with Center():
                yield Button("TTR History", id="history-screen")
            with Center():
                yield Button("Statistics", id="stats-screen")
            with Center():
                yield Button("View Tables", id="view-tables", disabled=True)
        yield Footer()

    def on_mount(self) -> None:
        """Check authentication on mount and update button states."""
        if not self.app.is_authenticated():
            self.notify("Not authenticated. Please login.", severity="error")
            self.app.switch_screen("login")
        self._update_view_tables_button()

    def _update_status(self, message: str) -> None:
        """Update the status display.

        Args:
            message: Status message to display
        """
        status = self.query_one("#menu-status", Static)
        status.update(message)

    def _set_buttons_enabled(self, enabled: bool) -> None:
        """Enable or disable all menu buttons.

        Args:
            enabled: True to enable, False to disable
        """
        for button_id in ["fetch-profile", "search-players", "fetch-by-id"]:
            button = self.query_one(f"#{button_id}", Button)
            button.disabled = not enabled
        # View tables button is controlled separately based on table availability
        self._update_view_tables_button()

    def _update_view_tables_button(self) -> None:
        """Update the View Tables button state based on available tables."""
        view_tables_btn = self.query_one("#view-tables", Button)
        view_tables_btn.disabled = not self.app.has_any_tables(include_disk=True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle menu button presses."""
        button_id = event.button.id

        if button_id == "fetch-profile":
            self._start_fetch_own_profile()
        elif button_id == "search-players":
            self.app.push_screen("search")
        elif button_id == "fetch-by-id":
            self._show_user_id_input()
        elif button_id == "head-to-head":
            self.app.push_screen("head_to_head")
        elif button_id == "history-screen":
            self.app.push_screen("history")
        elif button_id == "stats-screen":
            self.app.push_screen("stats")
        elif button_id == "view-tables":
            self.app.push_screen("table_list")

    def _start_fetch_own_profile(self) -> None:
        """Start fetching the user's own profile in a background worker."""
        scraper = self.app.get_scraper()
        if not scraper:
            self.notify("Not authenticated", severity="error")
            return

        # Disable buttons during operation
        self._set_buttons_enabled(False)
        self._update_status("[yellow]🔄 Fetching your profile...[/]")

        # Run fetch in background worker
        self._fetch_worker = self.run_worker(
            self._do_fetch_own_profile(scraper),
            name="fetch_profile_worker",
            description="Fetch own profile data",
        )

    async def _do_fetch_own_profile(self, scraper) -> dict:
        """Background worker to fetch own profile.

        Args:
            scraper: Authenticated scraper instance

        Returns:
            Dictionary with success status and result info
        """
        self._update_status("[yellow]🌐 Logging in and fetching data...[/]")

        try:
            # Reuse persisted session if fresh; browser-login only on expiry
            from ..session_store import DEFAULT_SESSION_PATH, load_storage_state, to_cookie_jar, is_fresh

            state = load_storage_state(DEFAULT_SESSION_PATH)
            if not is_fresh(state):
                self._update_status("[yellow]🔐 Browser login (captcha auto-solve)...[/]")
                state = await login_with_playwright(
                    scraper.username,
                    scraper.password,
                    headless=scraper.headless,
                )
            if not state:
                return {"success": False, "error": "Login failed"}

            # Seed the scraper's requests session with the stored cookies
            for name, value in to_cookie_jar(state).items():
                scraper.session.cookies.set(name, value)

            self._update_status("[yellow]🌐 Fetching data from server...[/]")

            # Fetch own profile data
            data, remaining = await scraper.afetch_own_community()

            if data:
                self._update_status("[yellow]📊 Extracting tables...[/]")

                # Extract and save tables to CSV (existing behavior)
                scraper.extract_and_save_tables(data, remaining)

                # Extract in-memory tables and store in app state
                tables = scraper.extract_flat_tables(data, remaining, backend="polars")
                self.app.set_tables(tables)

                # Get list of tables that were written
                tables_dir = scraper.tables_dir
                tables_written = self._get_tables_written(tables_dir)

                return {
                    "success": True,
                    "type": "own_profile",
                    "tables_dir": str(tables_dir),
                    "tables_written": tables_written,
                }
            else:
                return {"success": False, "error": "Failed to fetch profile data"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    def _show_user_id_input(self) -> None:
        """Show the user ID input modal screen."""
        self.app.push_screen(UserIdInputScreen(), callback=self._on_user_id_entered)

    def _on_user_id_entered(self, user_id: str | None) -> None:
        """Handle user ID input from modal.

        Args:
            user_id: The entered user ID, or None if cancelled
        """
        if not user_id:
            return  # User cancelled

        scraper = self.app.get_scraper()
        if not scraper:
            self.notify("Not authenticated", severity="error")
            return

        # Disable buttons during operation
        self._set_buttons_enabled(False)
        self._update_status(f"[yellow]🔄 Fetching profile for user: {user_id}...[/]")

        # Run fetch in background worker
        self._fetch_worker = self.run_worker(
            self._do_fetch_external_profile(scraper, user_id),
            name="fetch_external_worker",
            description=f"Fetch external profile: {user_id}",
        )

    async def _do_fetch_external_profile(self, scraper, user_id: str) -> dict:
        """Background worker to fetch external profile.

        Args:
            scraper: Authenticated scraper instance
            user_id: User ID to fetch

        Returns:
            Dictionary with success status and result info
        """
        self._update_status("[yellow]🌐 Logging in and fetching data...[/]")

        try:
            # Reuse persisted session if fresh; browser-login only on expiry
            from ..session_store import DEFAULT_SESSION_PATH, load_storage_state, to_cookie_jar, is_fresh

            state = load_storage_state(DEFAULT_SESSION_PATH)
            if not is_fresh(state):
                self._update_status("[yellow]🔐 Browser login (captcha auto-solve)...[/]")
                state = await login_with_playwright(
                    scraper.username,
                    scraper.password,
                    headless=scraper.headless,
                )
            if not state:
                return {"success": False, "error": "Login failed"}

            for name, value in to_cookie_jar(state).items():
                scraper.session.cookies.set(name, value)

            self._update_status(f"[yellow]🌐 Fetching profile for {user_id}...[/]")

            # Fetch external profile data
            data, remaining = await scraper.afetch_external_profile(user_id)

            if data:
                self._update_status("[yellow]📊 Extracting tables...[/]")

                # Extract and save tables to CSV (existing behavior)
                prefix = f"{user_id}_"
                scraper.extract_and_save_tables(data, remaining, prefix=prefix)

                # Extract in-memory tables and store in app state
                tables = scraper.extract_flat_tables(data, remaining, backend="polars")
                self.app.set_tables(tables)

                # Get list of tables that were written
                tables_dir = scraper.tables_dir
                tables_written = self._get_tables_written(tables_dir, prefix=prefix)

                return {
                    "success": True,
                    "type": "external_profile",
                    "user_id": user_id,
                    "tables_dir": str(tables_dir),
                    "tables_written": tables_written,
                }
            else:
                return {"success": False, "error": "Failed to fetch profile data"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    def _get_tables_written(self, tables_dir: Path, prefix: str = "") -> list[str]:
        """Get list of CSV files written to tables directory.

        Args:
            tables_dir: Directory where tables are stored
            prefix: Optional filename prefix to filter by

        Returns:
            List of filenames
        """
        if not tables_dir.exists():
            return []

        files = []
        for f in tables_dir.iterdir():
            if f.is_file() and f.suffix == ".csv":
                if not prefix or f.name.startswith(prefix):
                    files.append(f.name)

        return sorted(files)

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        """Handle worker state changes for fetch operations.

        Args:
            event: Worker state change event
        """
        if event.worker.name not in ["fetch_profile_worker", "fetch_external_worker"]:
            return

        if event.state == WorkerState.SUCCESS:
            result = event.worker.result
            if result and result.get("success"):
                self._handle_fetch_success(result)
            else:
                error = result.get("error", "Unknown error") if result else "Unknown error"
                self._handle_fetch_failure(error)
        elif event.state == WorkerState.ERROR:
            error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
            self._handle_fetch_failure(error_msg)
        elif event.state == WorkerState.CANCELLED:
            self._handle_fetch_failure("Operation was cancelled")

    def _handle_fetch_success(self, result: dict) -> None:
        """Handle successful fetch operation.

        Args:
            result: Result dictionary from fetch operation
        """
        self._update_status("[green]✓ Fetch completed successfully![/]")

        # Show result screen with summary
        self.app.push_screen(ResultScreen(result))

        # Re-enable buttons
        self._set_buttons_enabled(True)

    def _handle_fetch_failure(self, message: str) -> None:
        """Handle fetch failure.

        Args:
            message: Error message to display
        """
        self._update_status(f"[red]❌ {message}[/]")
        self.notify(f"Fetch failed: {message}", severity="error")

        # Re-enable buttons for retry
        self._set_buttons_enabled(True)

    def action_logout(self) -> None:
        """Logout and return to login screen."""
        # Cancel any running worker
        if self._fetch_worker and self._fetch_worker.is_running:
            self._fetch_worker.cancel()
        self.app.clear_scraper()
        self.app.switch_screen("login")


class SearchScreen(Screen):
    """Screen for searching players with API/Playwright toggle and multi-select results.

    Features:
    - Search mode toggle (API vs Playwright)
    - Results displayed in a DataTable with checkboxes for multi-select
    - Multi-select support for batch fetching
    - Background worker for non-blocking search
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("escape", "back", "Back"),
        ("space", "toggle_selection", "Toggle Select"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._search_worker: Worker | None = None
        self._search_results: list[dict] = []
        self._selected_user_ids: set[str] = set()

    def _log_debug(self, message: str) -> None:
        """No-op unless MYTT_TUI_DEBUG is set (avoids tui_debug.log litter)."""
        import os

        if not os.environ.get("MYTT_TUI_DEBUG"):
            return
        import datetime
        from pathlib import Path

        log_file = Path("tui_debug.log")
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] [SearchScreen] {message}\n")

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="search-container"):
            yield Label("Search Players", id="search-title")

            # Search input
            yield Input(placeholder="Search by name...", id="search-input")

            with Center():
                yield Button("Search", id="search-btn", variant="primary")

            yield Static("Enter a name to search", id="search-status")

            # Selection controls (hidden until results)
            with Horizontal(id="selection-controls"):
                yield Button("Select All", id="select-all-btn", disabled=True)
                yield Button("Clear Selection", id="clear-selection-btn", disabled=True)
                yield Static("0 selected", id="selection-count")

            # Results table (initially hidden/empty)
            yield DataTable(id="results-table")

            # Fetch button
            with Center():
                yield Button(
                    "Fetch Selected Players",
                    id="fetch-btn",
                    variant="success",
                    disabled=True
                )

        yield Footer()

    def on_mount(self) -> None:
        """Initialize the results table."""
        table = self.query_one("#results-table", DataTable)
        table.add_columns("✓", "Name", "Club", "TTR", "User ID")
        table.cursor_type = "row"
        table.disabled = True  # Disabled until we have results

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses."""
        if event.button.id == "search-btn":
            self._start_search()
        elif event.button.id == "select-all-btn":
            self._select_all()
        elif event.button.id == "clear-selection-btn":
            self._clear_selection()
        elif event.button.id == "fetch-btn":
            self._start_batch_fetch()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Enter in the search field triggers search."""
        if event.input.id == "search-input":
            self._start_search()

    def _start_search(self) -> None:
        """Validate inputs and start background search worker."""
        query_input = self.query_one("#search-input", Input)
        search_btn = self.query_one("#search-btn", Button)
        status = self.query_one("#search-status", Static)
        table = self.query_one("#results-table", DataTable)

        query = query_input.value.strip()

        if not query:
            status.update("[red]Please enter a search term[/]")
            return

        # Check authentication
        if not self.app.is_authenticated():
            status.update("[red]Not authenticated. Please login first.[/]")
            return

        # Disable controls during search
        query_input.disabled = True
        search_btn.disabled = True
        search_btn.label = "Searching..."

        # Clear previous results (but keep columns)
        table.clear()
        table.disabled = True
        self._search_results = []
        self._selected_user_ids.clear()
        self._update_selection_ui()

        status.update(f"[yellow]🔄 Searching for '{query}'...[/]")

        # Run search in background worker
        scraper = self.app.get_scraper()
        self._search_worker = self.run_worker(
            self._do_search(scraper, query),
            name="search_worker",
            description=f"Search for players: {query}",
        )

    async def _do_search(self, scraper, query: str) -> list[dict]:
        """Background worker to perform player search via the async client.

        Reuses the persisted session when fresh; browser-login otherwise.

        Args:
            scraper: Authenticated scraper instance (PlayerSearcher)
            query: Search query string

        Returns:
            List of player dictionaries
        """
        try:
            if not hasattr(scraper, "asearch_players"):
                self._update_status("[red]❌ Scraper doesn't support search[/]")
                return []

            # Seed cookies from the stored session if the scraper has none.
            if not scraper.session.cookies:
                from ..session_store import (
                    DEFAULT_SESSION_PATH,
                    is_fresh,
                    load_storage_state,
                    to_cookie_jar,
                )

                state = load_storage_state(DEFAULT_SESSION_PATH)
                if not is_fresh(state):
                    self._update_status(
                        "[yellow]🔐 Browser login (captcha auto-solve)...[/]"
                    )
                    state = await login_with_playwright(
                        scraper.username, scraper.password, scraper.headless
                    )
                if state:
                    for name, value in to_cookie_jar(state).items():
                        scraper.session.cookies.set(name, value)
                else:
                    self._update_status("[red]❌ Login failed. Cannot search.[/]")
                    return []

            return await scraper.asearch_players(query)
        except Exception as e:
            self._update_status(f"[red]Search error: {e}[/]")
            return []

    def _update_status(self, message: str) -> None:
        """Update the status display."""
        status = self.query_one("#search-status", Static)
        status.update(message)

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        """Handle search worker completion."""
        self._log_debug(f"Worker state changed: {event.worker.name} -> {event.state}")

        if event.worker.name != "search_worker":
            self._log_debug(f"Ignoring worker: {event.worker.name}")
            return

        if event.state == WorkerState.SUCCESS:
            results = event.worker.result or []
            self._log_debug(f"Worker SUCCESS, results count: {len(results)}")
            self._handle_search_success(results)
        elif event.state == WorkerState.ERROR:
            error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
            self._log_debug(f"Worker ERROR: {error_msg}")
            self._handle_search_failure(f"Search error: {error_msg}")
        elif event.state == WorkerState.CANCELLED:
            self._log_debug("Worker CANCELLED")
            self._handle_search_failure("Search was cancelled")

    def _handle_search_success(self, results: list[dict]) -> None:
        """Handle successful search - populate results table."""
        self._log_debug(f"_handle_search_success called with {len(results)} results")

        self._search_results = results
        status = self.query_one("#search-status", Static)
        table = self.query_one("#results-table", DataTable)

        # Clear table first
        self._log_debug(f"Clearing table (current rows: {table.row_count})")
        table.clear()
        self._log_debug(f"Table cleared, rows now: {table.row_count}")

        if not results:
            self._log_debug("No results, showing 'No players found'")
            status.update("[yellow]No players found[/]")
            table.disabled = True
            self._set_selection_controls_enabled(False)
        else:
            self._log_debug(f"Populating table with {len(results)} players")
            status.update(f"[green]✓ Found {len(results)} player(s)[/]")
            table.disabled = False
            self._set_selection_controls_enabled(True)

            # Populate table
            for i, player in enumerate(results):
                # Build display name
                name = player.get('name', '')
                if not name:
                    firstname = player.get('firstname', player.get('firstName', ''))
                    lastname = player.get('lastname', player.get('lastName', ''))
                    name = f"{firstname} {lastname}".strip()

                club = player.get('club', player.get('clubName', 'N/A'))
                ttr = str(player.get('ttr', 'N/A'))
                user_id = player.get('user_id', player.get('personId', 'N/A'))

                self._log_debug(f"Adding row {i}: name='{name}', club='{club}', ttr='{ttr}', user_id='{user_id}'")

                # Checkbox column shows "☐" or "☑" based on selection
                checkbox = "☐"

                try:
                    table.add_row(checkbox, name, club, ttr, user_id, key=user_id)
                    self._log_debug(f"Row {i} added successfully")
                except Exception as e:
                    self._log_debug(f"ERROR adding row {i}: {e}")

            self._log_debug(f"Finished adding rows. Table now has {table.row_count} rows")

            # Force table update
            table.focus()
            table.refresh()

        # Re-enable controls
        self._enable_search_form()

    def _handle_search_failure(self, message: str) -> None:
        """Handle search failure."""
        self._update_status(f"[red]❌ {message}[/]")
        self._enable_search_form()
        self._set_selection_controls_enabled(False)

    def _enable_search_form(self) -> None:
        """Re-enable search form controls."""
        query_input = self.query_one("#search-input", Input)
        search_btn = self.query_one("#search-btn", Button)

        query_input.disabled = False
        search_btn.disabled = False
        search_btn.label = "Search"

    def _set_selection_controls_enabled(self, enabled: bool) -> None:
        """Enable or disable selection control buttons."""
        select_all_btn = self.query_one("#select-all-btn", Button)
        clear_selection_btn = self.query_one("#clear-selection-btn", Button)

        select_all_btn.disabled = not enabled
        clear_selection_btn.disabled = not enabled

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Handle row selection in results table - toggle checkbox."""
        try:
            user_id = event.row_key.value
            if not user_id:
                self._log_debug("Row selected but no user_id in row_key")
                return

            self._log_debug(f"Row selected: {user_id}")
            table = self.query_one("#results-table", DataTable)

            # Toggle selection
            if user_id in self._selected_user_ids:
                self._selected_user_ids.discard(user_id)
                self._log_debug(f"Deselected {user_id}")
            else:
                self._selected_user_ids.add(user_id)
                self._log_debug(f"Selected {user_id}")

            # Update the checkbox display for this row
            self._update_row_checkbox(table, user_id)
            self._update_selection_ui()
        except Exception as e:
            self._log_debug(f"Error in on_data_table_row_selected: {e}")
            import traceback
            self._log_debug(traceback.format_exc())

    def action_toggle_selection(self) -> None:
        """Toggle selection of the currently highlighted row."""
        table = self.query_one("#results-table", DataTable)
        if table.cursor_row is None:
            return

        # Get the row key at cursor position
        row_key = table.get_row_at(table.cursor_row)
        if row_key and len(row_key) > 4:
            user_id = row_key[4]  # User ID is in the 5th column

            # Toggle selection
            if user_id in self._selected_user_ids:
                self._selected_user_ids.discard(user_id)
            else:
                self._selected_user_ids.add(user_id)

            self._update_row_checkbox(table, user_id)
            self._update_selection_ui()

    def _update_row_checkbox(self, table: DataTable, user_id: str) -> None:
        """Update the checkbox display for a specific row."""
        try:
            # Get current row data
            row = table.get_row(user_id)
            if row:
                checkbox = "☑" if user_id in self._selected_user_ids else "☐"
                # Update the checkbox cell directly
                # Get the first column key (checkbox column)
                # columns is a dict, need to get the first key
                if table.columns:
                    first_col_key = next(iter(table.columns.keys()))
                    table.update_cell(user_id, first_col_key, checkbox)
        except Exception as e:
            self._log_debug(f"Error updating checkbox for {user_id}: {e}")

    def _select_all(self) -> None:
        """Select all players in the results."""
        try:
            table = self.query_one("#results-table", DataTable)
            
            for player in self._search_results:
                user_id = player.get('user_id', player.get('personId', ''))
                if user_id:
                    self._selected_user_ids.add(user_id)
                    self._update_row_checkbox(table, user_id)
            
            self._update_selection_ui()
        except Exception as e:
            self._log_debug(f"Error in _select_all: {e}")
            import traceback
            self._log_debug(traceback.format_exc())

    def _clear_selection(self) -> None:
        """Clear all selections."""
        table = self.query_one("#results-table", DataTable)

        for user_id in list(self._selected_user_ids):
            self._update_row_checkbox(table, user_id)

        self._selected_user_ids.clear()
        self._update_selection_ui()

    def _update_selection_ui(self) -> None:
        """Update selection count display and fetch button state."""
        count_label = self.query_one("#selection-count", Static)
        fetch_btn = self.query_one("#fetch-btn", Button)

        count = len(self._selected_user_ids)
        count_label.update(f"{count} selected")
        fetch_btn.disabled = count == 0

        if count > 0:
            fetch_btn.label = f"Fetch {count} Player{'s' if count > 1 else ''}"
        else:
            fetch_btn.label = "Fetch Selected Players"

    def _start_batch_fetch(self) -> None:
        """Start batch fetch for selected players."""
        if not self._selected_user_ids:
            self.notify("No players selected", severity="warning")
            return

        # Get player info for selected users
        selected_players = []
        for player in self._search_results:
            user_id = player.get('user_id', player.get('personId', ''))
            if user_id in self._selected_user_ids:
                selected_players.append(player)

        # Push the batch fetch screen
        self.app.push_screen(BatchFetchScreen(selected_players))

    def action_back(self) -> None:
        """Return to main menu."""
        # Cancel any running worker
        if self._search_worker and self._search_worker.is_running:
            self._search_worker.cancel()
        self.app.pop_screen()


class BatchFetchScreen(Screen):
    """Screen for batch fetching multiple player profiles with progress tracking.

    Features:
    - Progress bar showing overall completion
    - Per-player status log
    - Error handling without aborting
    - Completion summary with success/failure counts
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("escape", "cancel", "Cancel"),
        ("c", "cancel", "Cancel Fetch"),
    ]

    def __init__(self, players: list[dict]) -> None:
        super().__init__()
        self._players = players
        self._fetch_worker: Worker | None = None
        self._cancelled = False
        self._results: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="batch-fetch-container"):
            yield Label("Batch Fetch Progress", id="batch-fetch-title")

            # Progress section
            with Vertical(id="progress-section"):
                yield Static(
                    f"Fetching {len(self._players)} player(s)...",
                    id="progress-status"
                )
                yield ProgressBar(
                    total=len(self._players),
                    show_eta=False,
                    id="progress-bar"
                )

            # Stats section
            with Horizontal(id="stats-section"):
                yield Static("✓ Success: 0", id="success-count", classes="stat")
                yield Static("✗ Failed: 0", id="failure-count", classes="stat")
                yield Static("⏳ Remaining: 0", id="remaining-count", classes="stat")

            # Log of per-player results
            yield Label("Fetch Log:", id="log-label")
            yield RichLog(id="fetch-log", highlight=True, markup=True)

            # Action buttons
            with Center():
                yield Button(
                    "Cancel",
                    id="cancel-btn",
                    variant="error"
                )
                yield Button(
                    "Back to Search",
                    id="back-btn",
                    variant="primary",
                    disabled=True
                )

        yield Footer()

    def on_mount(self) -> None:
        """Start batch fetch when screen mounts."""
        self._update_stats()
        self._start_batch_fetch()

    def _start_batch_fetch(self) -> None:
        """Start the background worker for batch fetching."""
        scraper = self.app.get_scraper()
        if not scraper:
            self._log_message("[red]❌ Not authenticated[/]")
            return

        self._fetch_worker = self.run_worker(
            self._do_batch_fetch(scraper),
            name="batch_fetch_worker",
            description=f"Batch fetch {len(self._players)} players",
        )

    async def _do_batch_fetch(self, scraper) -> dict:
        """Background worker to fetch all selected players sequentially.

        Args:
            scraper: Authenticated scraper instance

        Returns:
            Dictionary with summary statistics
        """
        success_count = 0
        failure_count = 0
        failed_players: list[tuple[str, str]] = []
        tables_dir = scraper.tables_dir if hasattr(scraper, 'tables_dir') else Path("tables")

        # Ensure logged in using async login (can't use asyncio.run inside running event loop)
        self._log_message("[yellow]🔐 Logging in...[/]")

        try:
            # Reuse persisted session if fresh; browser-login only on expiry
            from ..session_store import DEFAULT_SESSION_PATH, load_storage_state, to_cookie_jar, is_fresh

            state = load_storage_state(DEFAULT_SESSION_PATH)
            if not is_fresh(state):
                self._log_message("[yellow]🔐 Browser login (captcha auto-solve)...[/]")
                state = await login_with_playwright(
                    scraper.username,
                    scraper.password,
                    headless=scraper.headless,
                )
            if not state:
                self._log_message("[red]❌ Login failed[/]")
                return {
                    "success": False,
                    "error": "Login failed",
                    "success_count": 0,
                    "failure_count": len(self._players),
                }

            for name, value in to_cookie_jar(state).items():
                scraper.session.cookies.set(name, value)
        except Exception as e:
            self._log_message(f"[red]❌ Login error: {e}[/]")
            return {
                "success": False,
                "error": str(e),
                "success_count": 0,
                "failure_count": len(self._players),
            }

        self._log_message("[green]✓ Logged in successfully[/]")

        # Fetch each player
        for i, player in enumerate(self._players, 1):
            if self._cancelled:
                self._log_message("[yellow]⚠ Fetch cancelled by user[/]")
                break

            user_id = player.get('user_id', player.get('personId', ''))
            name = self._get_player_name(player)

            # Update progress
            self._update_progress(i - 1, name)

            # Log start
            self._log_message(f"[{i}/{len(self._players)}] Fetching: [bold]{name}[/] ({user_id})")

            try:
                # Fetch the player via async path (extract + save CSVs)
                if hasattr(scraper, 'afetch_external_profile'):
                    data, remaining = await scraper.afetch_external_profile(user_id)

                    if data:
                        prefix = f"batch_{i}_"
                        scraper.extract_and_save_tables(data, remaining, prefix=prefix)
                        success_count += 1
                        self._log_message(
                            f"  [green]✓ Success[/] - Data fetched for {name}"
                        )
                    else:
                        failure_count += 1
                        failed_players.append((name, "No data returned"))
                        self._log_message(
                            f"  [red]✗ Failed[/] - No data for {name}"
                        )
                else:
                    failure_count += 1
                    failed_players.append((name, "Scraper doesn't support external profile"))
                    self._log_message(
                        f"  [red]✗ Failed[/] - Scraper doesn't support external profile fetch"
                    )

            except Exception as e:
                failure_count += 1
                failed_players.append((name, str(e)))
                self._log_message(
                    f"  [red]✗ Error[/] - {name}: {e}"
                )

            # Small delay between requests to be polite
            if i < len(self._players) and not self._cancelled:
                import asyncio
                await asyncio.sleep(0.5)

            # Update stats
            self._update_stats(success_count, failure_count, len(self._players) - i)

        # Complete progress bar
        self._update_progress(success_count + failure_count, "Complete")

        # Log summary
        self._log_message(f"\n[bold]{'='*50}[/]")
        self._log_message(
            f"[bold]Batch Fetch Complete:[/] {success_count} success, {failure_count} failed"
        )
        self._log_message(f"[dim]Output directory: {tables_dir}[/dim]")

        if failed_players:
            self._log_message("\n[red]Failed players:[/]")
            for name, error in failed_players:
                self._log_message(f"  • [red]{name}[/]: {error}")

        # Enable back button
        self._enable_back_button()

        return {
            "success": True,
            "success_count": success_count,
            "failure_count": failure_count,
            "total": len(self._players),
            "tables_dir": str(tables_dir),
            "failed_players": failed_players,
        }

    def _get_player_name(self, player: dict) -> str:
        """Get display name for a player."""
        name = player.get('name', '')
        if not name:
            firstname = player.get('firstname', player.get('firstName', ''))
            lastname = player.get('lastname', player.get('lastName', ''))
            name = f"{firstname} {lastname}".strip()
        if not name:
            name = player.get('user_id', player.get('personId', 'Unknown'))
        return name

    def _update_progress(self, completed: int, current: str) -> None:
        """Update the progress bar."""
        progress_bar = self.query_one("#progress-bar", ProgressBar)
        progress_bar.advance(1)

        status = self.query_one("#progress-status", Static)
        if current == "Complete":
            status.update(f"Complete - {completed} player(s) processed")
        else:
            status.update(f"Fetching: {current}")

    def _update_stats(self, success: int = 0, failure: int = 0, remaining: int = 0) -> None:
        """Update the statistics display."""
        success_label = self.query_one("#success-count", Static)
        failure_label = self.query_one("#failure-count", Static)
        remaining_label = self.query_one("#remaining-count", Static)

        success_label.update(f"✓ Success: {success}")
        failure_label.update(f"✗ Failed: {failure}")
        remaining_label.update(f"⏳ Remaining: {remaining}")

    def _log_message(self, message: str) -> None:
        """Add a message to the fetch log."""
        log = self.query_one("#fetch-log", RichLog)
        log.write(message)

    def _enable_back_button(self) -> None:
        """Enable the back button and disable cancel."""
        cancel_btn = self.query_one("#cancel-btn", Button)
        back_btn = self.query_one("#back-btn", Button)

        cancel_btn.disabled = True
        back_btn.disabled = False

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses."""
        if event.button.id == "cancel-btn":
            self.action_cancel()
        elif event.button.id == "back-btn":
            self.app.pop_screen()

    def action_cancel(self) -> None:
        """Cancel the batch fetch operation."""
        self._cancelled = True
        if self._fetch_worker and self._fetch_worker.is_running:
            self._fetch_worker.cancel()
        self._log_message("[yellow]⚠ Cancelling...[/]")

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        """Handle worker state changes."""
        if event.worker.name != "batch_fetch_worker":
            return

        if event.state in [WorkerState.SUCCESS, WorkerState.ERROR, WorkerState.CANCELLED]:
            self._enable_back_button()

            if event.state == WorkerState.ERROR:
                error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
                self._log_message(f"[red]❌ Worker error: {error_msg}[/]")


class UserIdInputScreen(ModalScreen[str | None]):
    """Modal screen for entering a user ID."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="userid-dialog"):
            yield Label("Enter User ID", id="userid-title")
            yield Input(placeholder="User ID (e.g., abc123...)", id="userid-input")
            with Horizontal(id="userid-buttons"):
                yield Button("Cancel", id="cancel-btn", variant="error")
                yield Button("Fetch", id="fetch-btn", variant="primary")

    def on_mount(self) -> None:
        """Focus the input on mount."""
        self.query_one("#userid-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Enter in the user-id field triggers fetch."""
        if event.input.id == "userid-input":
            user_id = event.value.strip()
            if user_id:
                self.dismiss(user_id)
            else:
                self.notify("Please enter a user ID", severity="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses."""
        if event.button.id == "fetch-btn":
            user_id = self.query_one("#userid-input", Input).value.strip()
            if user_id:
                self.dismiss(user_id)
            else:
                self.notify("Please enter a user ID", severity="warning")
        elif event.button.id == "cancel-btn":
            self.dismiss(None)

    def action_cancel(self) -> None:
        """Cancel and close the modal."""
        self.dismiss(None)


class ResultScreen(ModalScreen[None]):
    """Modal screen for showing fetch results summary."""

    BINDINGS = [
        ("escape", "close", "Close"),
        ("q", "close", "Close"),
    ]

    def __init__(self, result: dict) -> None:
        super().__init__()
        self.result = result

    def compose(self) -> ComposeResult:
        with Vertical(id="result-dialog"):
            yield Label("Fetch Results", id="result-title")

            # Show summary based on result type
            if self.result.get("type") == "own_profile":
                yield Label("[green]✓ Successfully fetched your profile![/]")
            elif self.result.get("type") == "external_profile":
                user_id = self.result.get("user_id", "Unknown")
                yield Label(f"[green]✓ Successfully fetched profile for:[/] {user_id}")

            yield Label(f"\n[bold]Tables directory:[/] {self.result.get('tables_dir', 'N/A')}")

            tables = self.result.get("tables_written", [])
            if tables:
                yield Label(f"\n[bold]Files written ({len(tables)}):[/]")
                for table in tables[:10]:  # Show first 10
                    yield Label(f"  • {table}")
                if len(tables) > 10:
                    yield Label(f"  ... and {len(tables) - 10} more")
            else:
                yield Label("\n[yellow]No tables were written[/]")

            with Center():
                yield Button("Close", id="close-btn", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press."""
        if event.button.id == "close-btn":
            self.dismiss(None)

    def action_close(self) -> None:
        """Close the modal."""
        self.dismiss(None)


class TablePreviewScreen(Screen):
    """Screen for previewing a table with filter panel and apply/reset actions.

    Features:
    - DataTable display for tabular data
    - Filter panel with column, operator, and value inputs
    - SQL mode for advanced DuckDB queries
    - Apply action runs query in background worker and refreshes DataTable
    - Reset action clears query and shows base preview
    - Validation errors shown in status area

    Supports both in-memory Polars DataFrames and CSV files.
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("escape", "back", "Back"),
        ("r", "reset", "Reset All"),
        ("a", "apply", "Apply Query"),
    ]

    # Reactive state for query mode (False = Builder, True = SQL)
    sql_mode: reactive[bool] = reactive(False)

    def __init__(
        self,
        table_name: str,
        provider: TableProvider,
        limit: int = 200,
    ) -> None:
        """Initialize the table preview screen.

        Args:
            table_name: Internal name of the table to preview
            provider: TableProvider for accessing table data
            limit: Maximum rows to display (default 200 for performance)
        """
        super().__init__()
        self.table_name = table_name
        self.provider = provider
        self.limit = limit
        self._query_worker: Worker | None = None
        self._columns: list[str] = []
        self._dtypes: dict[str, str] = {}
        self._base_data: Any = None  # Store original data for reset
        self._total_rows: int = 0  # Total row count for status display

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="table-preview-container"):
            yield Label(f"Table: {self.table_name}", id="table-preview-title")

            # Query mode toggle
            with Horizontal(id="query-mode-toggle"):
                yield Label("Mode:")
                yield Switch(id="sql-mode-switch", value=False)
                yield Static("Builder", id="mode-label")

            # Query controls container
            with Vertical(id="query-controls"):
                # Builder mode controls (filter, sort, groupby)
                with Vertical(id="builder-controls"):
                    # Filter panel
                    with Horizontal(id="filter-panel"):
                        yield Label("Filter:", id="filter-label")
                        yield Select(
                            options=[("Select column...", "")],
                            id="filter-column",
                            allow_blank=False,
                        )
                        yield Select(
                            options=[
                                ("=", "eq"),
                                ("≠", "ne"),
                                (">", "gt"),
                                ("≥", "gte"),
                                ("<", "lt"),
                                ("≤", "lte"),
                                ("contains", "contains"),
                            ],
                            id="filter-operator",
                            allow_blank=False,
                            value="eq",
                        )
                        yield Input(placeholder="Value", id="filter-value")

                    # Sort panel
                    with Horizontal(id="sort-panel"):
                        yield Label("Sort:", id="sort-label")
                        yield Select(
                            options=[("Select column...", "")],
                            id="sort-column",
                            allow_blank=False,
                        )
                        yield Select(
                            options=[
                                ("Ascending", "asc"),
                                ("Descending", "desc"),
                            ],
                            id="sort-direction",
                            allow_blank=False,
                            value="asc",
                        )

                    # Groupby panel
                    with Horizontal(id="groupby-panel"):
                        yield Label("Group:", id="groupby-label")
                        yield Select(
                            options=[("Select column...", "")],
                            id="groupby-column",
                            allow_blank=False,
                        )
                        yield Select(
                            options=[
                                ("Count", "count"),
                                ("Sum", "sum"),
                                ("Mean", "mean"),
                                ("Min", "min"),
                                ("Max", "max"),
                            ],
                            id="groupby-agg",
                            allow_blank=False,
                            value="count",
                        )

                    # Action buttons
                    with Horizontal(id="query-actions"):
                        yield Button("Apply", id="apply-btn", variant="primary")
                        yield Button("Reset", id="reset-btn", variant="error")

                # SQL mode controls (hidden by default)
                with Vertical(id="sql-controls"):
                    with Vertical(id="sql-input-container"):
                        yield TextArea(
                            "SELECT * FROM data LIMIT 100",
                            id="sql-input",
                            language="sql",
                        )
                    with Horizontal(id="sql-actions"):
                        yield Button("Run SQL", id="run-sql-btn", variant="primary")
                        yield Button("Reset SQL", id="reset-sql-btn", variant="error")

            # Status area
            yield Static("Loading...", id="filter-status")

            # Data table
            yield DataTable(id="preview-table")

        yield Footer()

    def on_mount(self) -> None:
        """Initialize the table on mount."""
        table = self.query_one("#preview-table", DataTable)
        table.cursor_type = "row"
        table.zebra_stripes = True

        # Load data in background worker
        self._query_worker = self.run_worker(
            self._load_data(),
            name="load_data_worker",
            description=f"Load table data for {self.table_name}",
        )

    async def _load_data(self) -> dict[str, Any]:
        """Background worker to load initial data using TableProvider.

        Uses lazy loading with .head() for disk-based tables to avoid
        loading entire files into memory.

        Returns:
            Dictionary with columns, data, and status
        """
        import polars as pl

        try:
            # Get table info for metadata
            table_info = self.provider.get_table_info(self.table_name)
            if table_info is None:
                return {"success": False, "error": f"Table '{self.table_name}' not found"}

            # Get data from provider
            result = self.provider.get_data(self.table_name)
            if result is None:
                return {"success": False, "error": f"No data available for '{self.table_name}'"}

            data, source = result

            if source == TableSource.MEMORY:
                # In-memory data (Polars DataFrame or PyArrow Table)
                self._update_status(f"[yellow]📂 Loading {table_info.display_name}...[/]")
                if hasattr(data, "to_polars"):
                    # PyArrow Table - convert to Polars
                    df = data.to_polars()
                else:
                    # Polars DataFrame
                    df = data
                # Store base data for reset
                self._base_data = df.clone()

            else:
                # Disk-based: data is a Path - use lazy loading with .head()
                csv_path = data
                self._update_status(f"[yellow]📂 Loading {table_info.display_name} (lazy)...[/]")
                # Use lazy evaluation: scan CSV and only load first N rows
                # This avoids loading the entire file into memory
                lazy_df = pl.scan_csv(csv_path)
                # Get total row count first (fast metadata operation)
                self._total_rows = table_info.row_count if table_info.row_count >= 0 else 0
                # Load only the first N rows for display
                df = lazy_df.head(self.limit).collect()
                # For reset functionality, we'd need to reload - store the path
                self._base_data = csv_path  # Store path for re-loading

            # Get column info
            columns = df.columns
            dtypes = {col: str(dtype) for col, dtype in zip(df.columns, df.dtypes)}

            # Get total row count for memory tables
            if source == TableSource.MEMORY:
                self._total_rows = len(df) if hasattr(df, "__len__") else 0
                # Apply limit for memory tables too
                if self.limit and len(df) > self.limit:
                    df = df.head(self.limit)

            return {
                "success": True,
                "columns": columns,
                "dtypes": dtypes,
                "df": df,
                "row_count": self._total_rows,
                "source": source,
            }

        except Exception as e:
            return {"success": False, "error": str(e)}

    def _update_status(self, message: str) -> None:
        """Update the status display.

        Args:
            message: Status message to display
        """
        status = self.query_one("#filter-status", Static)
        status.update(message)

    def _update_column_select(self, columns: list[str], dtypes: dict[str, str]) -> None:
        """Update the column dropdowns with available columns.

        Args:
            columns: List of column names
            dtypes: Dictionary mapping column names to types
        """
        self._columns = columns
        self._dtypes = dtypes

        # Filter column dropdown
        filter_select = self.query_one("#filter-column", Select)
        options = [(f"{col} ({dtypes.get(col, 'unknown')})", col) for col in columns]
        filter_select.set_options(options)
        if options:
            filter_select.value = options[0][1]

        # Sort column dropdown
        sort_select = self.query_one("#sort-column", Select)
        sort_options = [(f"{col} ({dtypes.get(col, 'unknown')})", col) for col in columns]
        sort_select.set_options(sort_options)
        if sort_options:
            sort_select.value = sort_options[0][1]

        # Groupby column dropdown
        groupby_select = self.query_one("#groupby-column", Select)
        groupby_options = [(f"{col} ({dtypes.get(col, 'unknown')})", col) for col in columns]
        groupby_select.set_options(groupby_options)
        if groupby_options:
            groupby_select.value = groupby_options[0][1]

    def _populate_table(self, df: Any) -> None:
        """Populate the DataTable with data.

        Args:
            df: Polars DataFrame
        """
        import polars as pl

        table = self.query_one("#preview-table", DataTable)
        table.clear(columns=True)

        # Add columns
        columns = df.columns
        table.add_columns(*columns)

        # Add rows (convert to list of lists for DataTable)
        rows = df.rows()
        for row in rows:
            # Convert each value to string for display
            str_row = [str(v) if v is not None else "" for v in row]
            table.add_row(*str_row)

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        """Handle worker state changes.

        Args:
            event: Worker state change event
        """
        if event.worker.name == "load_data_worker":
            if event.state == WorkerState.SUCCESS:
                result = event.worker.result
                if result and result.get("success"):
                    self._update_column_select(result["columns"], result["dtypes"])
                    self._populate_table(result["df"])
                    total_count = result.get("row_count", 0)
                    displayed_count = len(result["df"]) if hasattr(result["df"], "__len__") else 0
                    self._update_status(
                        f"[green]✓ Showing {displayed_count:,} of {total_count:,} rows[/]"
                    )
                else:
                    error = result.get("error", "Unknown error") if result else "Unknown error"
                    self._update_status(f"[red]❌ Error: {error}[/]")
            elif event.state == WorkerState.ERROR:
                error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
                self._update_status(f"[red]❌ Error: {error_msg}[/]")
            # Re-enable apply button after load completes
            apply_btn = self.query_one("#apply-btn", Button)
            apply_btn.disabled = False
            apply_btn.label = "Apply"

        elif event.worker.name == "query_worker":
            if event.state == WorkerState.SUCCESS:
                result = event.worker.result
                if result and result.get("success"):
                    self._populate_table(result["df"])
                    result_count = result.get("result_count", 0)
                    total_count = result.get("total_count", 0)
                    self._update_status(
                        f"[green]✓ Showing {result_count} of {total_count} rows[/]"
                    )
                else:
                    error = result.get("error", "Unknown error") if result else "Unknown error"
                    self._update_status(f"[red]❌ Query error: {error}[/]")
            elif event.state == WorkerState.ERROR:
                error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
                self._update_status(f"[red]❌ Query error: {error_msg}[/]")
            # Re-enable apply button
            apply_btn = self.query_one("#apply-btn", Button)
            apply_btn.disabled = False
            apply_btn.label = "Apply"

        elif event.worker.name == "sql_query_worker":
            if event.state == WorkerState.SUCCESS:
                result = event.worker.result
                if result and result.get("success"):
                    self._populate_table(result["df"])
                    result_count = result.get("result_count", 0)
                    total_count = result.get("total_count", 0)
                    self._update_status(
                        f"[green]✓ SQL returned {result_count} rows[/]"
                    )
                else:
                    error = result.get("error", "Unknown error") if result else "Unknown error"
                    self._update_status(f"[red]❌ SQL error: {error}[/]")
            elif event.state == WorkerState.ERROR:
                error_msg = str(event.worker.error) if event.worker.error else "Unknown error"
                self._update_status(f"[red]❌ Query error: {error_msg}[/]")
            # Re-enable SQL run button
            run_btn = self.query_one("#run-sql-btn", Button)
            run_btn.disabled = False
            run_btn.label = "Run SQL"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses.

        Args:
            event: Button press event
        """
        button_id = event.button.id
        if button_id == "apply-btn":
            self._apply_query()
        elif button_id == "reset-btn":
            self._reset_query()
        elif button_id == "run-sql-btn":
            self._run_sql_query()
        elif button_id == "reset-sql-btn":
            self._reset_sql_query()
        elif event.button.id == "reset-btn":
            self._reset_query()

    def _get_filter_from_ui(self) -> Filter | None:
        """Build a Filter from the UI inputs.

        Returns:
            Filter object or None if invalid
        """
        column_select = self.query_one("#filter-column", Select)
        operator_select = self.query_one("#filter-operator", Select)
        value_input = self.query_one("#filter-value", Input)

        column = column_select.value
        if not column:
            return None

        op_str = operator_select.value or "eq"
        op_map = {
            "eq": FilterOp.EQ,
            "ne": FilterOp.NE,
            "gt": FilterOp.GT,
            "gte": FilterOp.GTE,
            "lt": FilterOp.LT,
            "lte": FilterOp.LTE,
            "contains": FilterOp.CONTAINS,
        }
        op = op_map.get(op_str, FilterOp.EQ)

        value = value_input.value.strip()
        if not value and op not in (FilterOp.IS_NULL, FilterOp.IS_NOT_NULL):
            return None

        # Try to convert value based on column type
        dtype = self._dtypes.get(column, "").lower()
        if "int" in dtype:
            try:
                value = int(value)
            except ValueError:
                self._update_status(f"[red]❌ Invalid integer: {value}[/]")
                return None
        elif "float" in dtype or "double" in dtype:
            try:
                value = float(value)
            except ValueError:
                self._update_status(f"[red]❌ Invalid number: {value}[/]")
                return None

        return Filter(column, op, value)

    def _get_sort_from_ui(self) -> Sort | None:
        """Build a Sort from the UI inputs.

        Returns:
            Sort object or None if not selected
        """
        column_select = self.query_one("#sort-column", Select)
        direction_select = self.query_one("#sort-direction", Select)

        column = column_select.value
        if not column:
            return None

        direction_str = direction_select.value or "asc"
        direction = SortDirection.DESC if direction_str == "desc" else SortDirection.ASC

        return Sort(column, direction)

    def _get_groupby_from_ui(self) -> GroupBy | None:
        """Build a GroupBy from the UI inputs.

        Returns:
            GroupBy object or None if not selected
        """
        column_select = self.query_one("#groupby-column", Select)
        agg_select = self.query_one("#groupby-agg", Select)

        column = column_select.value
        if not column:
            return None

        agg_str = agg_select.value or "count"
        agg_map = {
            "count": AggFunc.COUNT,
            "sum": AggFunc.SUM,
            "mean": AggFunc.MEAN,
            "min": AggFunc.MIN,
            "max": AggFunc.MAX,
        }
        agg_func = agg_map.get(agg_str, AggFunc.COUNT)

        # For count, use "*" as column; otherwise use selected column
        agg_column = "*" if agg_func == AggFunc.COUNT else column

        aggregation = Aggregation(agg_column, agg_func, alias=f"{agg_str}_{column}")
        return GroupBy(columns=[column], aggregations=[aggregation])

    def _apply_query(self) -> None:
        """Apply filter, sort, and groupby, then refresh the table."""
        # Get filter (optional - can be None)
        filter_spec = self._get_filter_from_ui()

        # Get sort (optional)
        sort_spec = self._get_sort_from_ui()

        # Get groupby (optional)
        groupby_spec = self._get_groupby_from_ui()

        # Disable apply button during query
        apply_btn = self.query_one("#apply-btn", Button)
        apply_btn.disabled = True
        apply_btn.label = "Applying..."

        self._update_status("[yellow]🔄 Applying query...[/]")

        # Run query in background worker
        self._query_worker = self.run_worker(
            self._do_query(filter_spec, sort_spec, groupby_spec),
            name="query_worker",
            description="Apply query to table",
        )

    async def _do_query(
        self,
        filter_spec: Filter | None,
        sort_spec: Sort | None,
        groupby_spec: GroupBy | None,
    ) -> dict[str, Any]:
        """Background worker to apply query operations.

        Args:
            filter_spec: Optional filter specification
            sort_spec: Optional sort specification
            groupby_spec: Optional groupby specification

        Returns:
            Dictionary with result data and status
        """
        import polars as pl
        from pathlib import Path

        try:
            if self._base_data is None:
                return {"success": False, "error": "No data loaded"}

            # Load data if disk-based (Path)
            if isinstance(self._base_data, Path):
                # For disk-based tables, load with limit first
                base_df = pl.scan_csv(self._base_data).head(self.limit).collect()
            else:
                base_df = self._base_data

            # Build query
            filters = [filter_spec] if filter_spec else []
            sort = [sort_spec] if sort_spec else []

            query = Query(
                filters=filters,
                sort=sort,
                groupby=groupby_spec,
                limit=self.limit,
            )

            # Execute query
            executor = PolarsQueryExecutor(validate=True)
            result_df = executor.execute(base_df, query)

            return {
                "success": True,
                "df": result_df,
                "result_count": len(result_df),
                "total_count": self._total_rows,
            }

        except ValidationError as e:
            return {"success": False, "error": str(e)}
        except QueryExecutorError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            return {"success": False, "error": f"Unexpected error: {e}"}

    def _reset_query(self) -> None:
        """Reset all query controls and show base preview."""
        import polars as pl
        from pathlib import Path

        # Clear filter inputs
        value_input = self.query_one("#filter-value", Input)
        value_input.value = ""

        # Reset sort to first column, ascending
        sort_column = self.query_one("#sort-column", Select)
        if self._columns:
            sort_column.value = self._columns[0]
        sort_direction = self.query_one("#sort-direction", Select)
        sort_direction.value = "asc"

        # Reset groupby to first column, count
        groupby_column = self.query_one("#groupby-column", Select)
        if self._columns:
            groupby_column.value = self._columns[0]
        groupby_agg = self.query_one("#groupby-agg", Select)
        groupby_agg.value = "count"

        # Reset to base data
        if self._base_data is not None:
            if isinstance(self._base_data, Path):
                # Disk-based: reload from CSV using lazy loading
                lazy_df = pl.scan_csv(self._base_data)
                df = lazy_df.head(self.limit).collect()
            else:
                # In-memory: use DataFrame directly
                df = self._base_data.head(self.limit) if self.limit else self._base_data
            self._populate_table(df)
            displayed_count = len(df)
            self._update_status(f"[green]✓ Reset - showing {displayed_count:,} of {self._total_rows:,} rows[/]")

    def action_back(self) -> None:
        """Return to previous screen."""
        # Cancel any running worker
        if self._query_worker and self._query_worker.is_running:
            self._query_worker.cancel()
        self.app.pop_screen()

    def action_reset(self) -> None:
        """Reset query action (key binding)."""
        self._reset_query()

    def action_apply(self) -> None:
        """Apply query action (key binding)."""
        if self.sql_mode:
            self._run_sql_query()
        else:
            self._apply_query()

    # SQL Mode methods
    def watch_sql_mode(self, sql_mode: bool) -> None:
        """React to SQL mode toggle changes.

        Args:
            sql_mode: True for SQL mode, False for Builder mode
        """
        # Update mode label
        mode_label = self.query_one("#mode-label", Static)
        mode_label.update("SQL" if sql_mode else "Builder")

        # Show/hide appropriate controls
        builder_controls = self.query_one("#builder-controls", Vertical)
        sql_controls = self.query_one("#sql-controls", Vertical)

        builder_controls.display = not sql_mode
        sql_controls.display = sql_mode

    def on_switch_changed(self, event: Switch.Changed) -> None:
        """Handle SQL mode toggle."""
        if event.switch.id == "sql-mode-switch":
            self.sql_mode = event.value

    def _get_sql_from_ui(self) -> str | None:
        """Get SQL query from the text area.

        Returns:
            SQL query string or None if empty
        """
        sql_input = self.query_one("#sql-input", TextArea)
        sql = sql_input.text.strip()
        if not sql:
            return None
        return sql

    def _run_sql_query(self) -> None:
        """Execute SQL query and refresh the table."""
        sql = self._get_sql_from_ui()
        if not sql:
            self._update_status("[red]❌ Please enter a SQL query[/]")
            return

        # Disable run button during query
        run_btn = self.query_one("#run-sql-btn", Button)
        run_btn.disabled = True
        run_btn.label = "Running..."

        self._update_status("[yellow]🔄 Executing SQL...[/]")

        # Run query in background worker
        self._query_worker = self.run_worker(
            self._do_sql_query(sql),
            name="sql_query_worker",
            description="Execute SQL query",
        )

    async def _do_sql_query(self, sql: str) -> dict[str, Any]:
        """Background worker to execute SQL query.

        Args:
            sql: SQL query string

        Returns:
            Dictionary with result data and status
        """
        import polars as pl
        from pathlib import Path

        try:
            executor = DuckDBQueryExecutor(validate=True, max_rows=self.limit or 1000)

            if self._base_data is not None:
                if isinstance(self._base_data, Path):
                    # Disk-based: query CSV file directly
                    result_df = executor.execute_sql_csv(
                        str(self._base_data), sql, table_name="data"
                    )
                else:
                    # In-memory data
                    result_df = executor.execute_sql(self._base_data, sql, table_name="data")
            else:
                return {"success": False, "error": "No data source available"}

            return {
                "success": True,
                "df": result_df,
                "result_count": len(result_df),
                "total_count": self._total_rows,
            }

        except UnsafeQueryError as e:
            return {"success": False, "error": f"Unsafe query: {e}"}
        except ValidationError as e:
            return {"success": False, "error": str(e)}
        except QueryExecutorError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            return {"success": False, "error": f"Unexpected error: {e}"}

    def _reset_sql_query(self) -> None:
        """Reset SQL query to default."""
        sql_input = self.query_one("#sql-input", TextArea)
        sql_input.text = "SELECT * FROM data LIMIT 100"
        self._reset_query()


class TableListScreen(Screen):
    """Screen for listing available tables and selecting one to view.

    Features:
    - Lists in-memory tables from the current session
    - Lists disk-based tables from tables/ directory
    - Shows friendly display names with source indicators
    - Indicates source (memory vs disk) with icons
    - Selecting a table opens TablePreviewScreen
    - Navigation back to main menu
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("escape", "back", "Back"),
    ]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="menu-container"):
            yield Label("View Tables", id="menu-title")
            yield Static("Select a table to view", id="menu-status")

            # Source legend
            with Horizontal(id="source-legend"):
                yield Static("🟢 In-memory  🔵 On disk", id="source-legend-text")

            # Table list will be populated dynamically
            with Center(id="table-list-container"):
                yield Static("Loading tables...", id="table-list-status")

            with Center():
                yield Button("Back to Main Menu", id="back-btn", variant="primary")
        yield Footer()

    def on_mount(self) -> None:
        """Populate the table list on mount."""
        self._populate_table_list()

    def _populate_table_list(self) -> None:
        """Populate the table list with available tables from all sources."""
        container = self.query_one("#table-list-container", Center)
        status = self.query_one("#table-list-status", Static)

        # Get table provider from app
        provider = self.app.get_table_provider()
        table_infos = provider.discover(include_disk=True)

        if not table_infos:
            status.update("[yellow]No tables available. Fetch data first.[/]")
            return

        # Clear existing content and show table buttons
        status.remove()

        for info in table_infos:
            # Build button label with source indicator
            source_icon = "🟢" if info.source == TableSource.MEMORY else "🔵"
            row_count_str = f"{info.row_count} rows" if info.row_count >= 0 else "unknown rows"
            button_label = f"{source_icon} {info.display_name} ({row_count_str})"

            # Store the internal name for lookup when button is pressed
            container.mount(
                Button(
                    button_label,
                    id=f"table-{info.name}",
                    variant="primary" if info.source == TableSource.MEMORY else "default"
                )
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses."""
        button_id = event.button.id

        if button_id == "back-btn":
            self.app.pop_screen()
        elif button_id and button_id.startswith("table-"):
            table_name = button_id[6:]  # Remove "table-" prefix
            self._open_table(table_name)

    def _open_table(self, table_name: str) -> None:
        """Open a table in the preview screen.

        Args:
            table_name: Name of the table to open
        """
        # Get table provider and pass it to TablePreviewScreen
        # The preview screen will handle lazy loading via the provider
        provider = self.app.get_table_provider()

        # Verify table exists before opening
        if not provider.has_table(table_name):
            self.notify(f"Table '{table_name}' not found", severity="error")
            return

        # Pass provider to TablePreviewScreen for lazy loading
        self.app.push_screen(
            TablePreviewScreen(table_name=table_name, provider=provider)
        )

    def action_back(self) -> None:
        """Return to main menu."""
        self.app.pop_screen()
