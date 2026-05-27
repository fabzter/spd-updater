"""CLI entry point — typer app with all commands."""

import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from spd_updater import __version__

app = typer.Typer(
    name="spd-updater",
    help="Install, update, and sync Shattered Pixel Dungeon",
    add_completion=False,
)

console = Console()


# ─── Helper ────────────────────────────────────────────────────────

def _check_java() -> bool:
    """Check if Java is available and meets version requirements."""
    import subprocess
    try:
        result = subprocess.run(
            ["java", "-version"],
            capture_output=True, text=True,
        )
        output = result.stderr or result.stdout
        return "version" in output.lower()
    except FileNotFoundError:
        return False


# ─── status ────────────────────────────────────────────────────────

@app.command()
def status():
    """Show installed version, save location, and sync status."""
    from spd_updater.db import get_active_install, get_sync_config
    from spd_updater.save_manager import get_save_dir

    install = get_active_install()
    sync_cfg = get_sync_config()

    table = Table(title="SPD Updater Status")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("CLI Version", __version__)

    if install:
        table.add_row("Installed Version", install["version_tag"])
        table.add_row("Version Code", str(install["version_code"]))
        table.add_row("Install Path", install["install_path"])
    else:
        table.add_row("Installed Version", "[red]Not installed[/red]")

    table.add_row("Save Directory", str(get_save_dir()))

    if sync_cfg:
        table.add_row("Cloud Provider", sync_cfg["provider"])
        table.add_row("Last Sync", sync_cfg.get("last_sync_at") or "Never")
    else:
        table.add_row("Cloud Sync", "[dim]Not configured[/dim]")

    java_ok = _check_java()
    table.add_row("Java Available", "✅" if java_ok else "❌ (required)")

    console.print(table)


# ─── versions ──────────────────────────────────────────────────────

@app.command()
def versions(
    limit: int = typer.Option(10, "--limit", "-n", help="Number of releases to show"),
):
    """List available SPD releases from GitHub."""
    from spd_updater.github_api import list_releases

    console.print("[bold]Fetching releases from GitHub...[/bold]")
    try:
        releases = list_releases(limit=limit)
    except Exception as e:
        console.print(f"[red]Error fetching releases: {e}[/red]")
        raise typer.Exit(1)

    if not releases:
        console.print("[yellow]No releases found.[/yellow]")
        return

    table = Table(title=f"Shattered Pixel Dungeon Releases (latest {len(releases)})")
    table.add_column("Version", style="cyan")
    table.add_column("Code", style="dim")
    table.add_column("JAR Size", style="green")
    table.add_column("URL", style="blue")

    for rel in releases:
        size_mb = rel.jar_asset_size / (1024 * 1024)
        table.add_row(
            rel.tag_name,
            str(rel.version_code),
            f"{size_mb:.1f} MB",
            rel.release_url,
        )

    console.print(table)


# ─── install ───────────────────────────────────────────────────────

@app.command()
def install(
    version: Optional[str] = typer.Option(
        None, "--version", "-v", help="Specific version tag to install (e.g. v3.2.5)"
    ),
):
    """Install Shattered Pixel Dungeon (macOS .app bundle)."""
    import platform
    from spd_updater.github_api import get_latest_release, get_release
    from spd_updater.installer.macos import MacOSInstaller
    from spd_updater.save_manager import get_save_dir

    system = platform.system()
    if system != "Darwin":
        console.print(f"[red]Install is only supported on macOS currently. Detected: {system}[/red]")
        raise typer.Exit(1)

    if not _check_java():
        console.print("[red]Java is required but not found.[/red]")
        console.print("Install Java 11+ from https://adoptium.net")
        raise typer.Exit(1)

    console.print("[bold]Fetching release info...[/bold]")
    if version:
        release = get_release(version)
        if not release:
            console.print(f"[red]Version {version} not found.[/red]")
            raise typer.Exit(1)
    else:
        release = get_latest_release()
        if not release:
            console.print("[red]Could not determine latest release.[/red]")
            raise typer.Exit(1)

    console.print(f"Found release: [cyan]{release.tag_name}[/cyan] (code {release.version_code})")

    installer = MacOSInstaller()
    install_path = installer.install(release)
    console.print(f"[green]✅ Installed to {install_path}[/green]")

    save_dir = get_save_dir()
    if save_dir.exists():
        console.print(
            f"[dim]Save directory exists at {save_dir}. "
            f"SPD will auto-migrate saves when launched.[/dim]"
        )

    console.print("\n[bold]You can now launch SPD from Spotlight or Finder![/bold]")


# ─── update ────────────────────────────────────────────────────────

@app.command()
def update():
    """Update to the latest SPD release."""
    import platform
    from spd_updater.github_api import get_latest_release
    from spd_updater.db import get_active_install, deactivate_install

    system = platform.system()
    if system != "Darwin":
        console.print(f"[red]Update is only supported on macOS currently.[/red]")
        raise typer.Exit(1)

    current = get_active_install()
    if not current:
        console.print("[yellow]No SPD installation found. Use 'install' first.[/yellow]")
        raise typer.Exit(1)

    console.print(f"Current version: [cyan]{current['version_tag']}[/cyan]")

    latest = get_latest_release()
    if not latest:
        console.print("[red]Could not fetch latest release.[/red]")
        raise typer.Exit(1)

    if latest.tag_name == current["version_tag"]:
        console.print("[green]Already up to date![/green]")
        return

    console.print(f"Latest version: [cyan]{latest.tag_name}[/cyan]")

    old_path = Path(current["install_path"])
    if old_path.exists():
        import shutil
        console.print(f"Removing old install at [dim]{old_path}[/dim]")
        shutil.rmtree(old_path, ignore_errors=True)

    deactivate_install(str(old_path))

    from spd_updater.installer.macos import MacOSInstaller
    installer = MacOSInstaller()
    install_path = installer.install(latest)

    console.print(f"[green]✅ Updated to {latest.tag_name} at {install_path}[/green]")


# ─── uninstall ─────────────────────────────────────────────────────

@app.command()
def uninstall(
    purge: bool = typer.Option(
        False, "--purge", help="Remove save files as well"
    ),
    force: bool = typer.Option(
        False, "--force", "-f", help="Skip confirmation prompts"
    ),
):
    """Uninstall SPD and optionally remove saves."""
    import shutil
    from spd_updater.db import get_active_install, deactivate_install
    from spd_updater.save_manager import get_save_dir

    install = get_active_install()
    if not install:
        console.print("[yellow]No SPD installation found.[/yellow]")
        return

    install_path = Path(install["install_path"])

    if not force:
        confirm = typer.confirm(f"Remove {install_path}?")
        if not confirm:
            console.print("Aborted.")
            return

    if install_path.exists():
        shutil.rmtree(install_path, ignore_errors=True)
        console.print(f"[green]Removed {install_path}[/green]")

    deactivate_install(str(install_path))

    if purge:
        save_dir = get_save_dir()
        if save_dir.exists():
            if not force:
                confirm = typer.confirm(
                    f"[red]Also delete all save data at {save_dir}?[/red]"
                )
                if not confirm:
                    console.print("Saves preserved.")
                    return
            shutil.rmtree(save_dir, ignore_errors=True)
            console.print(f"[red]Deleted save data at {save_dir}[/red]")

    console.print("[green]✅ Uninstall complete.[/green]")


# ─── clean ─────────────────────────────────────────────────────────

@app.command()
def clean(
    force: bool = typer.Option(
        False, "--force", "-f", help="Skip confirmation prompts"
    ),
):
    """Remove SPD, all save data, and install history. Keeps sync config and backups."""
    import shutil
    from spd_updater.db import get_active_install, deactivate_install, db_cursor
    from spd_updater.save_manager import get_save_dir

    install = get_active_install()
    if install:
        install_path = Path(install["install_path"])
        if install_path.exists():
            if not force:
                confirm = typer.confirm(f"Remove {install_path}?")
                if not confirm:
                    console.print("Aborted.")
                    raise typer.Exit(0)
            shutil.rmtree(install_path, ignore_errors=True)
            console.print(f"[green]Removed {install_path}[/green]")
        deactivate_install(str(install_path))

    save_dir = get_save_dir()
    if save_dir.exists():
        if not force:
            confirm = typer.confirm(f"[red]Delete all SPD save data at {save_dir}?[/red]")
            if not confirm:
                console.print("Saves preserved.")
            else:
                shutil.rmtree(save_dir, ignore_errors=True)
                console.print(f"[red]Deleted save data.[/red]")
        else:
            shutil.rmtree(save_dir, ignore_errors=True)
            console.print(f"[red]Deleted save data.[/red]")

    with db_cursor() as cur:
        cur.execute("DELETE FROM installs")
    console.print("[yellow]Cleared install history.[/yellow]")
    console.print("[dim]Sync configuration and backup records preserved.[/dim]")

    console.print("\n[bold green]✅ Clean complete.[/bold green]")
    console.print("\n[dim]To fully reset the Python environment, run:[/dim]")
    console.print("  [cyan]pipenv --rm && pipenv install --dev[/cyan]")


# ─── launch ────────────────────────────────────────────────────────

def _notify(title: str, text: str) -> None:
    """Show a macOS notification via osascript."""
    import subprocess
    import platform
    if platform.system() != "Darwin":
        return
    try:
        subprocess.run(
            ["osascript", "-e", f'display notification "{text}" with title "{title}"'],
            capture_output=True, timeout=5,
        )
    except Exception:
        pass


def _dialog(text: str, buttons: list[str], default: str = "", title: str = "SPD Updater") -> str:
    """Show a native macOS dialog, return the button clicked."""
    import subprocess
    btn_list = ", ".join(f'"{b}"' for b in buttons)
    default_clause = f'default button "{default}"' if default else ""
    script = f'display dialog "{text}" buttons {{{btn_list}}} {default_clause} with title "{title}"'
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=60,
    )
    for b in buttons:
        if b in (result.stdout or ""):
            return b
    return ""


def _choose_file(prompt: str) -> Path | None:
    """Show a native file chooser for JSON files."""
    import subprocess
    script = (
        f'POSIX path of (choose file with prompt "{prompt}" '
        'of type {"public.json"} default location (path to downloads folder))'
    )
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=60,
    )
    path_str = (result.stdout or "").strip()
    if path_str and result.returncode == 0:
        return Path(path_str)
    return None


def _setup_sync_via_dialogs() -> bool:
    """Run sync setup using native macOS dialogs (for Finder-launched sessions)."""
    import json, webbrowser, subprocess
    from spd_updater.sync.google_drive import GoogleDriveProvider

    ans = _dialog(
        "Google Drive sync needs OAuth credentials.\n\n"
        "You'll need to:\n"
        "1. Open Google Cloud Console\n"
        "2. Create a Desktop OAuth client\n"
        "3. Download the JSON file\n"
        "4. Authorize SPD Updater\n\n"
        "Continue?",
        buttons=["Continue", "Cancel"], default="Continue",
    )
    if ans != "Continue":
        return False

    ans = _dialog(
        "Open Google Cloud Console in your browser?\n\n"
        "Go to: APIs & Services → Credentials\n"
        "Create OAuth client ID → Desktop app → Download JSON\n\n"
        "⚠️  Make sure the Drive API is enabled first:\n"
        "console.cloud.google.com/apis/library/drive.googleapis.com",
        buttons=["Open Console", "Cancel"], default="Open Console",
    )
    if ans != "Open Console":
        return False
    webbrowser.open("https://console.cloud.google.com/apis/credentials")

    creds_path = _choose_file("Select the downloaded OAuth credentials JSON file")
    if not creds_path or not creds_path.exists():
        _dialog("No credentials file selected. Setup cancelled.", buttons=["OK"], default="OK")
        return False

    try:
        with open(creds_path) as f:
            data = json.load(f)
        key = "installed" if "installed" in data else "web"
        if "client_id" not in data[key]:
            _dialog("Invalid credentials file.", buttons=["OK"], default="OK")
            return False
    except Exception:
        _dialog("Could not read credentials file.", buttons=["OK"], default="OK")
        return False

    ans = _dialog(
        "Your browser will open. Sign in to Google and click Allow.\n\n"
        "SPD Updater only accesses its own 'SPD Saves' folder.",
        buttons=["Authorize", "Cancel"], default="Authorize",
    )
    if ans != "Authorize":
        return False

    try:
        provider = GoogleDriveProvider()
        provider.setup(creds_path)
    except Exception as e:
        _dialog(f"Authorization failed: {e}", buttons=["OK"], default="OK")
        return False

    _dialog("Google Drive sync is now active!\n\nYour saves will sync automatically on every launch.",
            buttons=["OK"], default="OK")
    return True


@app.command()
def launch():
    """Launch SPD with pre/post cloud sync."""
    import subprocess
    from spd_updater.db import get_active_install, get_sync_config
    from spd_updater.sync.google_drive import GoogleDriveProvider

    install = get_active_install()
    if not install:
        console.print("[red]SPD is not installed. Run 'spd-updater install' first.[/red]")
        raise typer.Exit(1)

    if not _check_java():
        console.print("[red]Java is required but not found.[/red]")
        raise typer.Exit(1)

    jar_path = Path(install["install_path"]) / "Contents" / "Java" / "ShatteredPD.jar"
    if not jar_path.exists():
        console.print(f"[red]JAR not found at {jar_path}[/red]")
        raise typer.Exit(1)

    # Pre-sync: ensure sync is configured, offer setup if not
    sync_cfg = get_sync_config()
    if not sync_cfg:
        console.print("[dim]Cloud sync not configured — saves are local only.[/dim]")
        _notify("Shattered Pixel Dungeon", "Cloud sync not configured. Saves are local only.")
        if sys.stdin.isatty():
            if typer.confirm("Set up Google Drive sync now? (takes ~1 min)", default=False):
                from spd_updater.sync.setup_wizard import run_setup_wizard
                if run_setup_wizard():
                    sync_cfg = get_sync_config()
        else:
            if _setup_sync_via_dialogs():
                sync_cfg = get_sync_config()

    # Pre-sync pull
    if sync_cfg:
        console.print("[bold]Pulling cloud saves...[/bold]")
        _notify("Shattered Pixel Dungeon", "Syncing saves from Google Drive…")
        try:
            provider = GoogleDriveProvider()
            provider.pull()
            console.print("[green]Sync pull complete.[/green]")
        except Exception as e:
            console.print(f"[yellow]Sync pull failed: {e}[/yellow]")
            _notify("SPD Sync", f"Pull failed: {e}")

    # Launch SPD
    console.print("[bold]Launching Shattered Pixel Dungeon...[/bold]")
    result = subprocess.run(
        ["java", "-XstartOnFirstThread", "-jar", str(jar_path)],
        cwd=install["install_path"],
    )

    if result.returncode != 0:
        console.print(f"[yellow]SPD exited with code {result.returncode}[/yellow]")

    # Post-sync push
    if sync_cfg:
        console.print("[bold]Pushing saves to cloud...[/bold]")
        _notify("Shattered Pixel Dungeon", "Uploading saves to Google Drive…")
        try:
            provider = GoogleDriveProvider()
            provider.push()
            console.print("[green]Sync push complete.[/green]")
            _notify("Shattered Pixel Dungeon", "Saves synced to Google Drive ✓")
        except Exception as e:
            console.print(f"[yellow]Sync push failed: {e}[/yellow]")
            _notify("SPD Sync", f"Push failed: {e}")

    console.print("[dim]SPD closed. Until next time![/dim]")


# ─── sync group ────────────────────────────────────────────────────

sync_app = typer.Typer(help="Cloud save sync commands")
app.add_typer(sync_app, name="sync")


@sync_app.command(name="setup")
def sync_setup():
    """Configure Google Drive cloud save sync — step-by-step wizard."""
    from spd_updater.sync.setup_wizard import run_setup_wizard
    run_setup_wizard()


@sync_app.command(name="push")
def sync_push(
    force: bool = typer.Option(False, "--force", "-f", help="Push all files regardless of hash/mtime comparison"),
):
    """Push local saves to Google Drive."""
    from spd_updater.sync.google_drive import GoogleDriveProvider
    from spd_updater.db import get_sync_config

    if not get_sync_config():
        console.print("[yellow]Sync not configured. Run 'spd-updater sync setup' first.[/yellow]")
        raise typer.Exit(1)

    try:
        provider = GoogleDriveProvider()
        provider.push(force=force)
        console.print("[green]✅ Saves pushed to Google Drive.[/green]")
    except Exception as e:
        console.print(f"[red]Push failed: {e}[/red]")
        raise typer.Exit(1)


@sync_app.command(name="pull")
def sync_pull(
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite all local files regardless of comparison"),
    strategy: str = typer.Option("newer", "--strategy", "-s", help="Conflict strategy: newer (default), remote, local, prompt"),
):
    """Download saves from Google Drive.
    
    Conflict strategies:
      newer  — keep whichever file is newer (default)
      remote — always take the cloud version  
      local  — always keep the local version
      prompt — ask for each conflicting file
    """
    from spd_updater.sync.google_drive import GoogleDriveProvider
    from spd_updater.db import get_sync_config

    valid = {"newer", "remote", "local", "prompt"}
    if strategy not in valid:
        console.print(f"[red]Invalid strategy: {strategy}. Use one of: {', '.join(sorted(valid))}[/red]")
        raise typer.Exit(1)

    if not get_sync_config():
        console.print("[yellow]Sync not configured. Run 'spd-updater sync setup' first.[/yellow]")
        raise typer.Exit(1)

    try:
        provider = GoogleDriveProvider()
        provider.pull(force=force, conflict_strategy=strategy)
        console.print(f"[green]✅ Saves pulled from Google Drive (strategy: {strategy}).[/green]")
    except Exception as e:
        console.print(f"[red]Pull failed: {e}[/red]")
        raise typer.Exit(1)


@sync_app.command(name="status")
def sync_status():
    """Show cloud sync configuration status."""
    from spd_updater.db import get_sync_config

    cfg = get_sync_config()
    if not cfg:
        console.print("[yellow]Sync not configured.[/yellow]")
        return

    table = Table(title="Cloud Sync Status")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("Provider", cfg["provider"])
    table.add_row("Refresh Token", "✅ Configured" if cfg.get("refresh_token") else "❌ Missing")
    table.add_row("Remote Folder ID", cfg.get("remote_folder_id") or "Not created yet")
    table.add_row("Last Sync", cfg.get("last_sync_at") or "Never")

    console.print(table)


# ─── backup / restore ──────────────────────────────────────────────

@app.command()
def backup(
    tag: Optional[str] = typer.Option(None, "--tag", help="Version tag for the backup"),
):
    """Create a version-pinned save backup."""
    from spd_updater.save_manager import backup_saves
    from spd_updater.db import record_backup

    version_tag = tag or "manual"
    backup_path = backup_saves(version_tag)
    record_backup(version_tag, str(backup_path))
    console.print(f"[green]✅ Backup saved to {backup_path}[/green]")


@app.command()
def restore(
    tag: str = typer.Option(..., "--tag", help="Version tag to restore from"),
):
    """Restore saves from a version-pinned backup."""
    from spd_updater.db import get_backup_by_tag
    from spd_updater.save_manager import restore_saves

    backup = get_backup_by_tag(tag)
    if not backup:
        console.print(f"[red]No backup found for tag '{tag}'.[/red]")
        raise typer.Exit(1)

    confirm = typer.confirm(
        f"Restore saves from backup {backup['backup_path']}? This will overwrite current saves."
    )
    if not confirm:
        console.print("Aborted.")
        return

    restore_saves(Path(backup["backup_path"]))
    console.print("[green]✅ Saves restored.[/green]")


@app.command()
def backups():
    """List available save backups."""
    from spd_updater.db import get_backups

    items = get_backups()
    if not items:
        console.print("[yellow]No backups found.[/yellow]")
        return

    table = Table(title="Save Backups")
    table.add_column("ID", style="dim")
    table.add_column("Version", style="cyan")
    table.add_column("Path", style="green")
    table.add_column("Created", style="dim")

    for b in items:
        table.add_row(str(b["id"]), b["version_tag"], b["backup_path"], b["created_at"])

    console.print(table)


# ─── main ──────────────────────────────────────────────────────────

def main():
    app()


if __name__ == "__main__":
    main()
