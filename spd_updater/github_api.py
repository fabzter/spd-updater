"""GitHub Releases API client for Shattered Pixel Dungeon."""

import hashlib
import re
from pathlib import Path
from typing import NamedTuple

import httpx

GITHUB_REPO = "00-Evan/shattered-pixel-dungeon"
GITHUB_API_BASE = "https://api.github.com"
ICONS_BASE = "https://raw.githubusercontent.com/00-Evan/shattered-pixel-dungeon/master"


class Release(NamedTuple):
    """A GitHub release with the fields we care about."""
    tag_name: str          # e.g. "v3.3.8"
    version_code: int      # e.g. 896
    jar_asset_name: str    # e.g. "ShatteredPD-v3.3.8-Java.jar"
    jar_asset_url: str     # download URL for the JAR
    jar_asset_size: int    # file size in bytes
    sha256_url: str        # URL for the SHA256 digest file
    release_url: str       # HTML URL for the release page


def _parse_version_code(tag_name: str) -> int:
    """Extract the internal version code from a release tag.
    
    The version code is embedded in release body text like:
    "version code 896"
    """
    # We'll get this from the release body; caller passes it
    return 0  # overwritten by caller


def _jar_asset_name(version_tag: str) -> str:
    """Construct the expected JAR asset name from a version tag."""
    # "v3.3.8" -> "ShatteredPD-v3.3.8-Java.jar"
    return f"ShatteredPD-{version_tag}-Java.jar"


def _extract_version_code(body: str) -> int | None:
    """Try to find the version code in release body text."""
    # Look for "version number: NNN" pattern (case-insensitive)
    match = re.search(r'version\s*(?:code|number)[\s:]*(\d+)', body, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def _get_client() -> httpx.Client:
    """Create a configured httpx client with GitHub API headers."""
    return httpx.Client(
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "spd-updater/0.1.0",
        },
        follow_redirects=True,
        timeout=30.0,
    )


def list_releases(limit: int = 20) -> list[Release]:
    """List recent releases from GitHub."""
    client = _get_client()
    releases: list[Release] = []

    try:
        resp = client.get(
            f"{GITHUB_API_BASE}/repos/{GITHUB_REPO}/releases",
            params={"per_page": min(limit, 100)},
        )
        resp.raise_for_status()
        data = resp.json()

        for rel in data[:limit]:
            tag = rel["tag_name"]
            version_code = _extract_version_code(rel.get("body", "")) or 0
            jar_name = _jar_asset_name(tag)

            # Find the JAR and SHA256 assets
            jar_url = None
            jar_size = 0
            sha_url = None

            for asset in rel.get("assets", []):
                if asset["name"] == jar_name:
                    jar_url = asset["browser_download_url"]
                    jar_size = asset["size"]
                if asset["name"].endswith(".sha256") or asset["name"].endswith(".sha256sum"):
                    sha_url = asset["browser_download_url"]

            if jar_url:
                releases.append(Release(
                    tag_name=tag,
                    version_code=version_code,
                    jar_asset_name=jar_name,
                    jar_asset_url=jar_url,
                    jar_asset_size=jar_size,
                    sha256_url=sha_url or "",
                    release_url=rel["html_url"],
                ))

        return releases
    finally:
        client.close()


def get_latest_release() -> Release | None:
    """Get the latest (non-prerelease, non-draft) release."""
    client = _get_client()
    try:
        resp = client.get(
            f"{GITHUB_API_BASE}/repos/{GITHUB_REPO}/releases/latest"
        )
        resp.raise_for_status()
        rel = resp.json()
        tag = rel["tag_name"]
        version_code = _extract_version_code(rel.get("body", "")) or 0
        jar_name = _jar_asset_name(tag)

        jar_url = None
        jar_size = 0
        sha_url = None

        for asset in rel.get("assets", []):
            if asset["name"] == jar_name:
                jar_url = asset["browser_download_url"]
                jar_size = asset["size"]
            if asset["name"].endswith(".sha256") or asset["name"].endswith(".sha256sum"):
                sha_url = asset["browser_download_url"]

        if not jar_url:
            return None

        return Release(
            tag_name=tag,
            version_code=version_code,
            jar_asset_name=jar_name,
            jar_asset_url=jar_url,
            jar_asset_size=jar_size,
            sha256_url=sha_url or "",
            release_url=rel["html_url"],
        )
    finally:
        client.close()


def get_release(version_tag: str) -> Release | None:
    """Get a specific release by tag name."""
    client = _get_client()
    try:
        # GitHub API: GET /repos/{owner}/{repo}/releases/tags/{tag}
        resp = client.get(
            f"{GITHUB_API_BASE}/repos/{GITHUB_REPO}/releases/tags/{version_tag}"
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        rel = resp.json()
        tag = rel["tag_name"]
        version_code = _extract_version_code(rel.get("body", "")) or 0
        jar_name = _jar_asset_name(tag)

        jar_url = None
        jar_size = 0
        sha_url = None

        for asset in rel.get("assets", []):
            if asset["name"] == jar_name:
                jar_url = asset["browser_download_url"]
                jar_size = asset["size"]
            if asset["name"].endswith(".sha256") or asset["name"].endswith(".sha256sum"):
                sha_url = asset["browser_download_url"]

        if not jar_url:
            return None

        return Release(
            tag_name=tag,
            version_code=version_code,
            jar_asset_name=jar_name,
            jar_asset_url=jar_url,
            jar_asset_size=jar_size,
            sha256_url=sha_url or "",
            release_url=rel["html_url"],
        )
    finally:
        client.close()


def _compute_sha256(file_path: Path) -> str:
    """Compute SHA256 hex digest of a file."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def download_jar(release: Release, dest_dir: Path, progress_callback=None) -> Path:
    """Download the JAR file to dest_dir/ShatteredPD.jar.
    
    Verifies SHA256 if a digest asset is available.
    Returns the path to the downloaded file.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / "ShatteredPD.jar"

    client = _get_client()
    try:
        # Download the JAR
        with client.stream("GET", release.jar_asset_url) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0))
            downloaded = 0
            with open(dest_path, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress_callback:
                        progress_callback(downloaded, total)

        # Verify SHA256 if available
        if release.sha256_url:
            sha_resp = client.get(release.sha256_url)
            sha_resp.raise_for_status()
            expected_hashes = sha_resp.text.strip().split("\n")
            # Parse: "abcdef123...  ShatteredPD-v3.3.8-Java.jar"
            expected = None
            for line in expected_hashes:
                parts = line.strip().split()
                if len(parts) >= 2 and release.jar_asset_name in parts[1]:
                    expected = parts[0]
                    break
                elif len(parts) == 1 and len(parts[0]) == 64:
                    # Just a bare hash
                    expected = parts[0]
                    break

            if expected:
                actual = _compute_sha256(dest_path)
                if actual != expected:
                    dest_path.unlink(missing_ok=True)
                    raise ValueError(
                        f"SHA256 verification failed!\n"
                        f"Expected: {expected}\n"
                        f"Got:      {actual}"
                    )

        return dest_path
    finally:
        client.close()


def download_icon(platform: str, dest_dir: Path) -> Path:
    """Download the appropriate icon file from the SPD repository.
    
    Args:
        platform: 'macos', 'windows', or 'linux'
        dest_dir: Directory to save the icon into
    
    Returns:
        Path to the downloaded icon file
    """
    icon_map = {
        "macos": ("desktop/src/main/assets/icons/mac.icns", "icon.icns"),
        "windows": ("desktop/src/main/assets/icons/windows.ico", "icon.ico"),
        "linux": ("desktop/src/main/assets/icons/icon_256.png", "icon.png"),
    }

    if platform not in icon_map:
        raise ValueError(f"Unknown platform: {platform}")

    repo_path, filename = icon_map[platform]
    url = f"{ICONS_BASE}/{repo_path}"

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / filename

    client = _get_client()
    try:
        resp = client.get(url)
        resp.raise_for_status()
        with open(dest_path, "wb") as f:
            f.write(resp.content)
        return dest_path
    finally:
        client.close()
