"""Interactive Google Drive sync setup wizard."""


def run_setup_wizard() -> None:
    """Run the 4-step interactive setup wizard for Google Drive cloud sync."""
def run_setup_wizard(auto: bool = False) -> bool:
    """Run the setup wizard. Returns True if sync was configured.
    
    When auto=True, skips interactive prompts — suitable for Finder-launched
    sessions. Auto-detects credentials JSON in ~/Downloads/.
    """
    import json
    import webbrowser
    import sys
    from pathlib import Path

    import typer
    from rich.console import Console
    from rich.panel import Panel

    from spd_updater.db import get_sync_config
    from spd_updater.sync.google_drive import GoogleDriveProvider

    console = Console()
    has_tty = sys.stdin.isatty()

    # ── Welcome ──
    if not auto:
    console.print()
    console.print(Panel.fit(
        "[bold cyan]Google Drive Cloud Sync Setup[/bold cyan]\n\n"
        "This connects SPD Updater to your Google Drive.\n"
        "Your save files will sync automatically on every launch.\n\n"
        "[dim]You'll need a Google account. Takes ~3 minutes.[/dim]"
    ))

    existing = get_sync_config()
    if existing:
        if auto:
            return True  # Already configured, nothing to do
        console.print("[yellow]Cloud sync is already configured.[/yellow]")
        if not typer.confirm("Reconfigure?"):
            console.print("Keeping existing configuration.")
            return True

    # ── Step 1: Create OAuth credentials ──
    if not auto:
    console.print()
    console.print("[bold]Step 1 of 4:[/bold] Create OAuth credentials in Google Cloud Console")
    console.print()

    if auto or typer.confirm("Open the credentials page in your browser?", default=True):
        webbrowser.open("https://console.cloud.google.com/apis/credentials")

    if not auto:
    console.print()
    console.print(Panel(
        "[bold]On that page:[/bold]\n\n"
        "1. Select or create a project (dropdown at top)\n"
        "2. Click [bold]+ CREATE CREDENTIALS[/bold] → [bold]OAuth client ID[/bold]\n"
        "3. If asked to configure consent screen:\n"
        "   • Choose [bold]External[/bold], app name: \"SPD Updater\"\n"
        "   • Enter your email, click through the screens\n"
        "4. Application type: [bold]Desktop app[/bold]\n"
        "5. Name: [bold]SPD Updater[/bold]\n"
        "6. Click [bold]CREATE[/bold], then [bold]DOWNLOAD JSON[/bold]",
        title="Instructions",
        border_style="blue",
    ))

    console.print()
    console.print(Panel(
        "[bold yellow]⚠️  Before creating credentials:[/bold yellow]\n\n"
        "Your Google Cloud project [bold]MUST have the Drive API enabled[/bold].\n\n"
        "Open this URL in your browser:\n"
        "[cyan underline]https://console.cloud.google.com/apis/library/drive.googleapis.com[/cyan underline]\n\n"
        "If the page says [bold]ENABLE[/bold] (blue button), click it.\n"
        "If it says [bold green]API ENABLED[/bold green], you're all set.",
        title="Drive API Prerequisite",
        border_style="yellow",
    ))

    # ── Step 2: Load credentials ──
    if not auto:
    console.print()
    console.print("[bold]Step 2 of 4:[/bold] Point me to the downloaded JSON file")
    console.print()

    creds_path = None
    if auto:
        # Auto-detect credentials in ~/Downloads/
        downloads = Path.home() / "Downloads"
        candidates = sorted(downloads.glob("client_secret_*.json"), 
                          key=lambda p: p.stat().st_mtime, reverse=True)
        if candidates:
            creds_path = candidates[0]
        else:
            return False  # No credentials found, can't auto-setup
    else:
    while True:
            raw = typer.prompt("Path to credentials JSON")
            creds_path = Path(raw).expanduser()

        if not creds_path.exists():
            console.print(f"[red]Not found: {creds_path}[/red]")
                continue

        try:
            with open(creds_path) as f:
                data = json.load(f)
            key = "installed" if "installed" in data else "web" if "web" in data else None
            if not key:
                console.print("[red]Unrecognized format. Expected 'installed' or 'web' key.[/red]")
            continue
            if "client_id" not in data[key]:
                console.print("[red]Missing client_id. Is this the right file?[/red]")
                continue
            console.print(f"[green]✓[/green] Looks good")
            break
        except json.JSONDecodeError:
            console.print("[red]Not valid JSON. Make sure you downloaded the file, not the webpage.[/red]")
                continue

    # Validate the (possibly auto-detected) credentials
    try:
            with open(creds_path) as f:
                data = json.load(f)
        key = "installed" if "installed" in data else "web"
            if "client_id" not in data[key]:
            return False
    except Exception:
        return False

    # ── Step 3: Authorize ──
    if not auto:
    console.print()
    console.print("[bold]Step 3 of 4:[/bold] Authorize SPD Updater")
    console.print()
    console.print("Your browser will open. Sign in and click [bold]Allow[/bold].")
    console.print()

    if not typer.confirm("Ready?", default=True):
        console.print("Setup aborted.")
            return False

    try:
        provider = GoogleDriveProvider()
        provider.setup(creds_path)
        if not auto:
        console.print("[green]✓[/green] Authorization successful")
    except Exception as e:
        if not auto:
        console.print(f"[red]Authorization failed: {e}[/red]")
        console.print("[yellow]Try again — make sure you click Allow in the browser.[/yellow]")
        return False

    # ── Step 4: Verify ──
    if not auto:
    console.print()
    console.print("[bold]Step 4 of 4:[/bold] Testing connection...")

    try:
        client = provider._get_http_client()
        folder_id = provider._find_or_create_folder(client)
        client.close()
        if not auto:
        console.print("[green]✓[/green] Connected to Google Drive")
        console.print(f"[green]✓[/green] 'SPD Saves' folder ready")
    except Exception as e:
        if not auto:
        console.print(f"[yellow]⚠[/yellow] Connection test had an issue: {e}")
        console.print("[dim]Sync may still work. Check ~/Library/Logs/spd-updater.log[/dim]")

    # ── Done ──
    if not auto:
    console.print()
    console.print(Panel.fit(
        "[bold green]✅ Google Drive sync is active![/bold green]\n\n"
        "Your saves now sync automatically:\n"
        "• [bold]Before[/bold] each launch — pulls latest saves\n"
        "• [bold]After[/bold] each session — pushes your saves\n\n"
        "[dim]Just double-click the app in /Applications to play.[/dim]"
    ))
    
    return True
