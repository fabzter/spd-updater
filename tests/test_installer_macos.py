"""Tests for installer/macos.py"""

import json
import stat
from pathlib import Path

import pytest

from spd_updater.github_api import Release
from spd_updater.installer.macos import MacOSInstaller


@pytest.fixture
def sample_release():
    return Release(
        tag_name="v3.3.8",
        version_code=896,
        jar_asset_name="ShatteredPD-v3.3.8-Java.jar",
        jar_asset_url="https://example.com/ShatteredPD-v3.3.8-Java.jar",
        jar_asset_size=50000000,
        sha256_url="",
        release_url="https://github.com/00-Evan/shattered-pixel-dungeon/releases/tag/v3.3.8",
    )


class TestMacOSInstaller:
    def test_get_install_target_user_fallback(self, monkeypatch, tmp_path):
        """Test install target falls back to ~/Applications when /Applications is not writable."""
        installer = MacOSInstaller()

        # Mock /Applications as non-writable
        def mock_access(path, mode):
            if str(path) == "/Applications":
                return False
            return True

        monkeypatch.setattr("os.access", mock_access)
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)

        target = installer._get_install_target()
        assert str(tmp_path) in str(target)
        assert str(target).endswith("Shattered Pixel Dungeon.app")

    def test_create_bundle_structure(self, tmp_path):
        """Test .app bundle directory creation."""
        installer = MacOSInstaller()
        app_path = tmp_path / "Shattered Pixel Dungeon.app"

        dirs = installer._create_bundle_structure(app_path)

        assert dirs["app"].exists()
        assert dirs["contents"].exists()
        assert dirs["macos"].exists()
        assert dirs["resources"].exists()
        assert dirs["java"].exists()

    def test_recreate_removes_existing(self, tmp_path):
        """Test that recreating a bundle removes the old one."""
        installer = MacOSInstaller()
        app_path = tmp_path / "Shattered Pixel Dungeon.app"
        app_path.mkdir()
        (app_path / "old_file.txt").write_text("old")

        installer._create_bundle_structure(app_path)
        # Old file should be gone
        assert not (app_path / "old_file.txt").exists()
        assert (app_path / "Contents").exists()

    def test_write_launcher(self, tmp_path):
        """Test launcher script is created and executable."""
        installer = MacOSInstaller()
        macos_dir = tmp_path / "MacOS"
        macos_dir.mkdir()
        jar_path = tmp_path / "Java" / "ShatteredPD.jar"

        installer._write_launcher(macos_dir, jar_path)

        launcher = macos_dir / "launcher"
        assert launcher.exists()
        content = launcher.read_text()
        assert "#!/bin/bash" in content
        assert "spd-updater" in content

        # Check executable
        mode = launcher.stat().st_mode
        assert mode & stat.S_IXUSR

    def test_write_info_plist(self, tmp_path, sample_release):
        """Test Info.plist content."""
        import plistlib
        installer = MacOSInstaller()
        contents_dir = tmp_path / "Contents"
        contents_dir.mkdir()

        installer._write_info_plist(contents_dir, sample_release)

        plist_path = contents_dir / "Info.plist"
        assert plist_path.exists()

        with open(plist_path, "rb") as f:
            plist = plistlib.load(f)

        assert plist["CFBundleName"] == "Shattered Pixel Dungeon"
        assert plist["CFBundleIdentifier"] == "com.shatteredpixel.shatteredpixeldungeon"
        assert plist["CFBundleExecutable"] == "launcher"
        assert plist["CFBundleVersion"] == "3.3.8"  # 'v' prefix stripped
        assert plist["LSRequiresNativeExecution"] is True

    def test_install_integration(self, tmp_path, sample_release, monkeypatch, httpx_mock):
        """Integration test for the full install flow."""
        installer = MacOSInstaller()

        # Mock get_install_target to use tmp_path
        app_path = tmp_path / "Shattered Pixel Dungeon.app"
        monkeypatch.setattr(installer, "_get_install_target", lambda: app_path)

        # Skip actual icon download
        def mock_download_icon(platform, dest_dir):
            icon_path = Path(dest_dir) / "icon.icns"
            icon_path.write_text("fake icon")
            return icon_path

        monkeypatch.setattr(
            "spd_updater.installer.macos.download_icon", mock_download_icon
        )

        # Mock JAR download
        jar_content = b"fake jar content"
        httpx_mock.add_response(
            url=sample_release.jar_asset_url,
            content=jar_content,
        )

        # Mock database
        monkeypatch.setattr(
            "spd_updater.installer.macos.record_install",
            lambda *a, **kw: 1,
        )

        result = installer.install(sample_release)
        assert result == app_path
        assert app_path.exists()
        assert (app_path / "Contents" / "Java" / "ShatteredPD.jar").exists()
        assert (app_path / "Contents" / "MacOS" / "launcher").exists()
        assert (app_path / "Contents" / "Info.plist").exists()

    def test_uninstall(self, tmp_path):
        """Test uninstalling removes the .app bundle."""
        installer = MacOSInstaller()
        app_path = tmp_path / "Shattered Pixel Dungeon.app"
        app_path.mkdir(parents=True)
        (app_path / "Contents").mkdir()
        (app_path / "Contents" / "test.txt").write_text("test")

        installer.uninstall(app_path)
        assert not app_path.exists()
