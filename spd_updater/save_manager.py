"""Save file management — locate, backup, and restore SPD saves."""

import shutil
import os
import platform
from pathlib import Path


def get_save_dir() -> Path:
    """Get the platform-appropriate SPD save directory."""
    home = Path.home()

    system = platform.system()
    if system == "Darwin":
        return home / "Library" / "Application Support" / "Shattered Pixel Dungeon"
    elif system == "Windows":
        return home / "Application Data" / ".shatteredpixel" / "shatteredpixeldungeon"
    else:
        # Linux — check XDG_DATA_HOME first
        xdg = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
        return xdg / ".shatteredpixel" / "shatteredpixeldungeon"


def backup_saves(version_tag: str) -> Path:
    """Copy save files to a version-pinned backup directory.
    
    Returns the backup directory path.
    """
    import platformdirs
    save_dir = get_save_dir()
    backup_root = Path(platformdirs.user_data_dir("spd-updater", "spd-updater")) / "backups"
    backup_dir = backup_root / version_tag

    if backup_dir.exists():
        shutil.rmtree(backup_dir)

    if save_dir.exists():
        shutil.copytree(save_dir, backup_dir)
    else:
        backup_dir.mkdir(parents=True, exist_ok=True)

    return backup_dir


def restore_saves(backup_path: Path) -> None:
    """Restore save files from a backup directory.
    
    Overwrites current saves.
    """
    save_dir = get_save_dir()

    if save_dir.exists():
        shutil.rmtree(save_dir)

    if backup_path.exists():
        shutil.copytree(backup_path, save_dir)


def delete_saves() -> None:
    """Delete all save files."""
    save_dir = get_save_dir()
    if save_dir.exists():
        shutil.rmtree(save_dir)


def has_saves() -> bool:
    """Check if save files exist."""
    save_dir = get_save_dir()
    return save_dir.exists() and any(save_dir.iterdir())
