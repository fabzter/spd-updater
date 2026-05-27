"""Tests for save_manager.py"""

import shutil
from pathlib import Path

import pytest

from spd_updater.save_manager import (
    get_save_dir,
    backup_saves,
    restore_saves,
    delete_saves,
    has_saves,
)


class TestGetSaveDir:
    def test_macos_path(self, monkeypatch):
        monkeypatch.setattr("platform.system", lambda: "Darwin")
        monkeypatch.setattr("pathlib.Path.home", lambda: Path("/Users/testuser"))

        result = get_save_dir()
        assert str(result) == "/Users/testuser/Library/Application Support/Shattered Pixel Dungeon"

    def test_linux_path_xdg(self, monkeypatch):
        monkeypatch.setattr("platform.system", lambda: "Linux")
        monkeypatch.setattr("pathlib.Path.home", lambda: Path("/home/testuser"))
        monkeypatch.setitem(__import__("os").environ if hasattr(__import__("os"), "environ") else {}, "XDG_DATA_HOME", "/custom/data")

        result = get_save_dir()
        assert str(result) == "/custom/data/.shatteredpixel/shatteredpixeldungeon"

    def test_linux_path_default(self, monkeypatch):
        monkeypatch.setattr("platform.system", lambda: "Linux")
        monkeypatch.setattr("pathlib.Path.home", lambda: Path("/home/testuser"))
        # Ensure XDG_DATA_HOME is not set
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)

        result = get_save_dir()
        expected = str(Path("/home/testuser/.local/share/.shatteredpixel/shatteredpixeldungeon"))
        assert str(result) == expected


class TestBackupRestore:
    def test_backup_and_restore(self, tmp_path, monkeypatch):
        """Test backing up saves and restoring them."""
        # Create a fake save dir
        save_dir = tmp_path / "saves"
        save_dir.mkdir(parents=True)
        (save_dir / "slot0").mkdir()
        (save_dir / "slot0" / "game.dat").write_text("save data 0")
        (save_dir / "rankings.dat").write_text("rankings data")

        # Override get_save_dir to return our fake dir
        monkeypatch.setattr("spd_updater.save_manager.get_save_dir", lambda: save_dir)
        
        # Also override the backup root directory
        backup_root = tmp_path / "backups"
        monkeypatch.setattr(
            "spd_updater.save_manager.Path",
            lambda x: Path(x) if x != str(Path.home() / ".local" / "share" / "spd-updater" / "backups") else backup_root.parent / "spd-updater" / "backups"
        )

        # Use the actual platformdirs
        import platformdirs
        data_dir = tmp_path / "spd_data"
        monkeypatch.setattr(platformdirs, "user_data_dir", lambda *a, **kw: str(data_dir))

        # Backup
        backup_path = backup_saves("v3.2.5")
        assert backup_path.exists()
        assert (backup_path / "slot0" / "game.dat").read_text() == "save data 0"
        assert (backup_path / "rankings.dat").read_text() == "rankings data"

        # Modify saves (simulating changed state)
        (save_dir / "slot0" / "game.dat").write_text("modified data")

        # Restore
        restore_saves(backup_path)
        assert (save_dir / "slot0" / "game.dat").read_text() == "save data 0"

    def test_backup_empty_saves(self, tmp_path, monkeypatch):
        """Test backing up when no saves exist."""
        empty_dir = tmp_path / "empty_saves"

        monkeypatch.setattr("spd_updater.save_manager.get_save_dir", lambda: empty_dir)

        import platformdirs
        data_dir = tmp_path / "spd_data"
        monkeypatch.setattr(platformdirs, "user_data_dir", lambda *a, **kw: str(data_dir))

        backup_path = backup_saves("empty")
        assert backup_path.exists()
        assert not any(backup_path.iterdir())  # Empty backup dir


class TestHasSaves:
    def test_has_saves_true(self, tmp_path, monkeypatch):
        save_dir = tmp_path / "saves"
        save_dir.mkdir()
        (save_dir / "game.dat").write_text("data")

        monkeypatch.setattr("spd_updater.save_manager.get_save_dir", lambda: save_dir)
        assert has_saves()

    def test_has_saves_false_empty(self, tmp_path, monkeypatch):
        save_dir = tmp_path / "empty_saves"
        save_dir.mkdir()

        monkeypatch.setattr("spd_updater.save_manager.get_save_dir", lambda: save_dir)
        assert not has_saves()

    def test_has_saves_false_missing(self, tmp_path, monkeypatch):
        save_dir = tmp_path / "nonexistent"

        monkeypatch.setattr("spd_updater.save_manager.get_save_dir", lambda: save_dir)
        assert not has_saves()
