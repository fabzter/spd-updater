# SPD Updater

Install, update, and sync **Shattered Pixel Dungeon** on macOS with Google Drive cloud saves.

## Quick Start

```bash
git clone https://github.com/fabzter/spd-updater.git
cd spd-updater
pipenv install --dev
pipenv run spd-updater install
```

Double-click **Shattered Pixel Dungeon** in `/Applications`. Done.

## Commands

| Command | What it does |
|---------|-------------|
| `spd-updater install` | Install latest SPD as a native macOS `.app` |
| `spd-updater install --version v3.2.5` | Install a specific release |
| `spd-updater update` | Upgrade to the latest SPD release |
| `spd-updater launch` | Sync saves → launch SPD → sync saves |
| `spd-updater uninstall` | Remove the `.app` |
| `spd-updater uninstall --purge` | Remove `.app` + save data |
| `spd-updater clean --force` | Full reset (keeps sync config & backups) |
| `spd-updater status` | Show install, save location, sync status, Java check |
| `spd-updater versions` | List available SPD releases from GitHub |

### Cloud Sync (Google Drive)

| Command | What it does |
|---------|-------------|
| `spd-updater sync setup` | Interactive setup wizard (opens browser, ~3 min) |
| `spd-updater sync push` | Upload saves to Drive |
| `spd-updater sync pull` | Download saves from Drive |
| `spd-updater sync pull --force` | Overwrite all local files |
| `spd-updater sync pull --strategy prompt` | Ask for each conflicting file |
| `spd-updater sync status` | Show sync configuration |

**Sync happens automatically** every time you launch the `.app`:
- **Before** launch — pulls latest saves from Drive
- **After** you quit — pushes your saves to Drive

Conflict strategies for `sync pull --strategy`:
- `newer` (default) — keep whichever file is newer/different
- `remote` — always take the cloud version
- `local` — always keep the local version
- `prompt` — ask for each conflict (native macOS dialog from Finder)

### Save Backups

| Command | What it does |
|---------|-------------|
| `spd-updater backup --tag v3.3.8` | Snapshot saves for a version |
| `spd-updater backups` | List all backups |
| `spd-updater restore --tag v3.3.8` | Restore saves from backup |

## Requirements

- macOS (Apple Silicon or Intel)
- Java 11+ ([Adoptium](https://adoptium.net))
- Python 3.11+
- [pipenv](https://pipenv.pypa.io)

## How It Works

### macOS .app Bundle

```
Shattered Pixel Dungeon.app/
└── Contents/
    ├── Info.plist          # macOS metadata (Spotlight-indexed)
    ├── MacOS/
    │   └── launcher        # Runs spd-updater launch
    ├── Resources/
    │   └── icon.icns       # SPD icon from upstream repo
    └── Java/
        └── ShatteredPD.jar # From GitHub Releases (SHA256-verified)
```

The `.app` appears in Spotlight and Finder like any native app.

### Save File Locations

| Platform | Path |
|----------|------|
| macOS | `~/Library/Application Support/Shattered Pixel Dungeon/` |
| Windows | `%USERPROFILE%/Application Data/.shatteredpixel/shatteredpixeldungeon/` |
| Linux | `~/.shatteredpixel/shatteredpixeldungeon/` |

SPD auto-migrates saves forward on version upgrades.

### Google Drive Sync

- OAuth2 desktop app authentication (no client secret in the repo)
- Interactive wizard guides you through setup
- Files are stored in `SPD Saves/` folder in your Drive
- Uses MD5 hash comparison to detect real changes (not just timestamps)
- Native macOS conflict dialog when files differ on both sides

## Development

```bash
pipenv install --dev    # Install with test dependencies
pipenv run pytest       # Run tests (51 tests)
pipenv run spd-updater --help
```

### Project Structure

```
spd_updater/
├── cli.py               # Typer CLI commands
├── github_api.py        # GitHub Releases API + SHA256 verification
├── db.py                # SQLite persistence
├── save_manager.py      # Cross-platform save file management
├── installer/
│   ├── base.py          # Installer ABC
│   └── macos.py         # macOS .app bundle creation
└── sync/
    ├── base.py          # CloudProvider ABC
    ├── google_drive.py  # Google Drive OAuth2 + REST API
    └── setup_wizard.py  # Interactive setup wizard
```

### Dependencies

| Package | Purpose |
|---------|---------|
| `typer[all]` | CLI framework (includes `rich`) |
| `httpx` | HTTP client (GitHub API + Google Drive) |
| `platformdirs` | Cross-platform path resolution |
| `google-auth-oauthlib` | OAuth2 for Google Drive |

All pure Python, no native extensions.

## License

MIT
