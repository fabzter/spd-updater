"""Tests for db.py"""

import sqlite3

import pytest

from spd_updater.db import (
    get_db,
    record_install,
    get_active_install,
    get_all_installs,
    deactivate_install,
    record_backup,
    get_backups,
    get_backup_by_tag,
    get_sync_config,
    set_sync_config,
    update_sync_timestamp,
    clear_sync_config,
)


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    """Override the DB path to use a temp directory."""
    db_path = tmp_path / "test_spd_updater.db"

    def mock_db_path():
        return db_path

    monkeypatch.setattr("spd_updater.db._db_path", mock_db_path)
    monkeypatch.setattr("spd_updater.db._data_dir", lambda: tmp_path)
    
    # Ensure a clean start
    if db_path.exists():
        db_path.unlink()
    
    yield db_path
    
    # Cleanup
    if db_path.exists():
        db_path.unlink()


class TestInstallOperations:
    def test_record_and_get_active(self, temp_db):
        record_install("v3.3.8", 896, "/Applications/Shattered Pixel Dungeon.app")
        install = get_active_install()

        assert install is not None
        assert install["version_tag"] == "v3.3.8"
        assert install["version_code"] == 896
        assert install["is_active"] == 1

    def test_only_one_active(self, temp_db):
        record_install("v3.3.8", 896, "/Apps/SPD-v3.3.8.app")
        record_install("v3.2.5", 877, "/Apps/SPD-v3.2.5.app")

        install = get_active_install()
        assert install["version_tag"] == "v3.2.5"

        all_installs = get_all_installs()
        assert len(all_installs) == 2
        active_count = sum(1 for i in all_installs if i["is_active"])
        assert active_count == 1

    def test_deactivate_install(self, temp_db):
        record_install("v3.3.8", 896, "/Apps/SPD.app")
        deactivate_install("/Apps/SPD.app")

        install = get_active_install()
        assert install is None

    def test_no_install_returns_none(self, temp_db):
        assert get_active_install() is None
        assert get_all_installs() == []


class TestBackupOperations:
    def test_record_and_get_backups(self, temp_db):
        record_backup("v3.3.8", "/backups/v3.3.8")
        record_backup("v3.2.5", "/backups/v3.2.5")

        backups = get_backups()
        assert len(backups) == 2
        assert backups[0]["version_tag"] == "v3.2.5"  # most recent first
        assert backups[1]["version_tag"] == "v3.3.8"

    def test_get_backup_by_tag(self, temp_db):
        record_backup("v3.3.8", "/backups/v3.3.8-a")
        record_backup("v3.3.8", "/backups/v3.3.8-b")

        backup = get_backup_by_tag("v3.3.8")
        assert backup is not None
        assert backup["backup_path"] == "/backups/v3.3.8-b"  # latest

    def test_no_backup_for_tag(self, temp_db):
        assert get_backup_by_tag("nonexistent") is None

    def test_empty_backups(self, temp_db):
        assert get_backups() == []


class TestSyncConfig:
    def test_set_and_get(self, temp_db):
        set_sync_config(
            "google_drive",
            credentials_json='{"installed":{"client_id":"test"}}',
            refresh_token="test_refresh_token",
            remote_folder_id="folder123",
        )

        cfg = get_sync_config()
        assert cfg is not None
        assert cfg["provider"] == "google_drive"
        assert cfg["refresh_token"] == "test_refresh_token"
        assert cfg["remote_folder_id"] == "folder123"
        assert "test" in cfg["credentials_json"]

    def test_upsert_replaces(self, temp_db):
        set_sync_config("google_drive", refresh_token="old")
        set_sync_config("google_drive", refresh_token="new")

        cfg = get_sync_config()
        assert cfg["refresh_token"] == "new"

    def test_update_timestamp(self, temp_db):
        set_sync_config("google_drive")
        cfg_before = get_sync_config()
        assert cfg_before["last_sync_at"] is None

        update_sync_timestamp()
        cfg_after = get_sync_config()
        assert cfg_after["last_sync_at"] is not None

    def test_clear_config(self, temp_db):
        set_sync_config("google_drive", refresh_token="test")
        clear_sync_config()
        assert get_sync_config() is None

    def test_no_config_returns_none(self, temp_db):
        assert get_sync_config() is None
