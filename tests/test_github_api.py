"""Tests for github_api.py"""

import json
from pathlib import Path

import pytest
import httpx

from spd_updater.github_api import (
    list_releases,
    get_latest_release,
    get_release,
    download_jar,
    download_icon,
    Release,
    _extract_version_code,
    _jar_asset_name,
)


class TestExtractVersionCode:
    def test_extract_from_number_format(self):
        assert _extract_version_code("version number: 896") == 896
        assert _extract_version_code("Version Number: 123") == 123

    def test_extract_from_code_format(self):
        assert _extract_version_code("version code 896") == 896
        assert _extract_version_code("Version Code: 456") == 456

    def test_no_match(self):
        assert _extract_version_code("no version info here") is None
        assert _extract_version_code("") is None


class TestJarAssetName:
    def test_standard_tag(self):
        assert _jar_asset_name("v3.3.8") == "ShatteredPD-v3.3.8-Java.jar"

    def test_beta_tag(self):
        assert _jar_asset_name("v2.0.0-BETA") == "ShatteredPD-v2.0.0-BETA-Java.jar"


class TestListReleases:
    def test_returns_releases(self, httpx_mock):
        """Test that list_releases parses the GitHub API response correctly."""
        mock_response = [
            {
                "tag_name": "v3.3.8",
                "html_url": "https://github.com/00-Evan/shattered-pixel-dungeon/releases/tag/v3.3.8",
                "body": "version number: 896\nSome release notes",
                "assets": [
                    {
                        "name": "ShatteredPD-v3.3.8-Java.jar",
                        "browser_download_url": "https://example.com/ShatteredPD-v3.3.8-Java.jar",
                        "size": 50000000,
                    },
                    {
                        "name": "ShatteredPD-v3.3.8-Java.jar.sha256",
                        "browser_download_url": "https://example.com/ShatteredPD-v3.3.8-Java.jar.sha256",
                    },
                ],
            },
            {
                "tag_name": "v3.2.5",
                "html_url": "https://github.com/00-Evan/shattered-pixel-dungeon/releases/tag/v3.2.5",
                "body": "version number: 877",
                "assets": [
                    {
                        "name": "ShatteredPD-v3.2.5-Java.jar",
                        "browser_download_url": "https://example.com/ShatteredPD-v3.2.5-Java.jar",
                        "size": 51000000,
                    },
                ],
            },
        ]

        httpx_mock.add_response(
            url="https://api.github.com/repos/00-Evan/shattered-pixel-dungeon/releases?per_page=20",
            json=mock_response,
        )

        releases = list_releases()

        assert len(releases) == 2
        assert releases[0].tag_name == "v3.3.8"
        assert releases[0].version_code == 896
        assert releases[0].jar_asset_name == "ShatteredPD-v3.3.8-Java.jar"
        assert "sha256" in releases[0].sha256_url.lower()

        assert releases[1].tag_name == "v3.2.5"
        assert releases[1].version_code == 877
        assert releases[1].sha256_url == ""  # No SHA256 asset

    def test_respects_limit(self, httpx_mock):
        """Test that limit parameter is respected."""
        mock_response = [
            {
                "tag_name": f"v1.{i}.0",
                "html_url": f"https://example.com/v1.{i}.0",
                "body": "",
                "assets": [
                    {
                        "name": f"ShatteredPD-v1.{i}.0-Java.jar",
                        "browser_download_url": f"https://example.com/ShatteredPD-v1.{i}.0-Java.jar",
                        "size": 10000000,
                    },
                ],
            }
            for i in range(10)
        ]

        httpx_mock.add_response(
            url="https://api.github.com/repos/00-Evan/shattered-pixel-dungeon/releases?per_page=5",
            json=mock_response[:5],
        )

        releases = list_releases(limit=5)
        assert len(releases) == 5


class TestGetLatestRelease:
    def test_returns_latest(self, httpx_mock):
        mock_response = {
            "tag_name": "v3.3.8",
            "html_url": "https://github.com/00-Evan/shattered-pixel-dungeon/releases/tag/v3.3.8",
            "body": "version number: 896",
            "assets": [
                {
                    "name": "ShatteredPD-v3.3.8-Java.jar",
                    "browser_download_url": "https://example.com/ShatteredPD-v3.3.8-Java.jar",
                    "size": 50000000,
                },
                {
                    "name": "ShatteredPD-v3.3.8-Java.jar.sha256",
                    "browser_download_url": "https://example.com/ShatteredPD-v3.3.8-Java.jar.sha256",
                },
            ],
        }

        httpx_mock.add_response(
            url="https://api.github.com/repos/00-Evan/shattered-pixel-dungeon/releases/latest",
            json=mock_response,
        )

        release = get_latest_release()
        assert release is not None
        assert release.tag_name == "v3.3.8"
        assert release.version_code == 896

    def test_no_jar_asset(self, httpx_mock):
        """Test that a release with no JAR returns None."""
        mock_response = {
            "tag_name": "v3.3.8",
            "html_url": "https://example.com/v3.3.8",
            "body": "",
            "assets": [],
        }

        httpx_mock.add_response(
            url="https://api.github.com/repos/00-Evan/shattered-pixel-dungeon/releases/latest",
            json=mock_response,
        )

        release = get_latest_release()
        assert release is None


class TestGetRelease:
    def test_returns_specific_release(self, httpx_mock):
        mock_response = {
            "tag_name": "v3.2.5",
            "html_url": "https://github.com/00-Evan/shattered-pixel-dungeon/releases/tag/v3.2.5",
            "body": "version number: 877",
            "assets": [
                {
                    "name": "ShatteredPD-v3.2.5-Java.jar",
                    "browser_download_url": "https://example.com/ShatteredPD-v3.2.5-Java.jar",
                    "size": 51000000,
                },
                {
                    "name": "ShatteredPD-v3.2.5-Java.jar.sha256sum",
                    "browser_download_url": "https://example.com/ShatteredPD-v3.2.5-Java.jar.sha256sum",
                },
            ],
        }

        httpx_mock.add_response(
            url="https://api.github.com/repos/00-Evan/shattered-pixel-dungeon/releases/tags/v3.2.5",
            json=mock_response,
        )

        release = get_release("v3.2.5")
        assert release is not None
        assert release.tag_name == "v3.2.5"
        assert release.version_code == 877

    def test_not_found(self, httpx_mock):
        httpx_mock.add_response(
            url="https://api.github.com/repos/00-Evan/shattered-pixel-dungeon/releases/tags/v99.99.99",
            status_code=404,
        )

        release = get_release("v99.99.99")
        assert release is None


class TestDownloadJar:
    def test_downloads_and_verifies(self, httpx_mock, tmp_path):
        """Test downloading a JAR with SHA256 verification."""
        jar_content = b"fake jar content for testing"
        sha256_hash = "f7e5a3b4c6d8e2f1a0b9c8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a2b1c0d9e8f7"

        release = Release(
            tag_name="v3.3.8",
            version_code=896,
            jar_asset_name="ShatteredPD-v3.3.8-Java.jar",
            jar_asset_url="https://example.com/ShatteredPD-v3.3.8-Java.jar",
            jar_asset_size=len(jar_content),
            sha256_url="https://example.com/ShatteredPD-v3.3.8-Java.jar.sha256",
            release_url="https://example.com",
        )

        # But actual SHA256 of "fake jar content for testing"
        import hashlib
        actual_hash = hashlib.sha256(jar_content).hexdigest()
        sha256_response = f"{actual_hash}  ShatteredPD-v3.3.8-Java.jar"

        httpx_mock.add_response(url=release.jar_asset_url, content=jar_content)
        httpx_mock.add_response(url=release.sha256_url, text=sha256_response)

        dest = tmp_path / "java"
        result = download_jar(release, dest)
        assert result.exists()
        assert result.read_bytes() == jar_content

    def test_sha256_mismatch_raises(self, httpx_mock, tmp_path):
        """Test that a SHA256 mismatch raises ValueError and deletes the file."""
        jar_content = b"fake jar content"

        release = Release(
            tag_name="v3.3.8",
            version_code=896,
            jar_asset_name="ShatteredPD-v3.3.8-Java.jar",
            jar_asset_url="https://example.com/ShatteredPD-v3.3.8-Java.jar",
            jar_asset_size=len(jar_content),
            sha256_url="https://example.com/ShatteredPD-v3.3.8-Java.jar.sha256",
            release_url="https://example.com",
        )

        httpx_mock.add_response(url=release.jar_asset_url, content=jar_content)
        httpx_mock.add_response(
            url=release.sha256_url,
            text="0000000000000000000000000000000000000000000000000000000000000000  ShatteredPD-v3.3.8-Java.jar",
        )

        dest = tmp_path / "java"
        with pytest.raises(ValueError, match="SHA256 verification failed"):
            download_jar(release, dest)

    def test_no_sha256_still_downloads(self, httpx_mock, tmp_path):
        """Test that download works even without SHA256 verification."""
        jar_content = b"fake jar content"

        release = Release(
            tag_name="v3.3.8",
            version_code=896,
            jar_asset_name="ShatteredPD-v3.3.8-Java.jar",
            jar_asset_url="https://example.com/ShatteredPD-v3.3.8-Java.jar",
            jar_asset_size=len(jar_content),
            sha256_url="",
            release_url="https://example.com",
        )

        httpx_mock.add_response(url=release.jar_asset_url, content=jar_content)

        dest = tmp_path / "java"
        result = download_jar(release, dest)
        assert result.exists()
        assert result.read_bytes() == jar_content


class TestDownloadIcon:
    def test_downloads_macos_icon(self, httpx_mock, tmp_path):
        icon_content = b"fake icns data"
        httpx_mock.add_response(
            url="https://raw.githubusercontent.com/00-Evan/shattered-pixel-dungeon/master/desktop/src/main/assets/icons/mac.icns",
            content=icon_content,
        )

        result = download_icon("macos", tmp_path)
        assert result.name == "icon.icns"
        assert result.read_bytes() == icon_content

    def test_unknown_platform_raises(self):
        with pytest.raises(ValueError, match="Unknown platform"):
            download_icon("solaris", Path("/tmp"))
