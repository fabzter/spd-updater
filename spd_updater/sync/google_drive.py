"""Google Drive cloud save sync provider.

Uses OAuth2 for authentication and the Drive REST API (v3) for file operations.
Syncs the SPD save directory structure to a 'SPD Saves' folder in Google Drive.
"""

import json
import os
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

import httpx

from spd_updater.sync.base import CloudProvider
from spd_updater.save_manager import get_save_dir
from spd_updater.db import get_sync_config, set_sync_config, update_sync_timestamp

# Google OAuth2 endpoints
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/auth"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3"

# OAuth2 scopes
SCOPES = [
    "https://www.googleapis.com/auth/drive",
]

# Folder name to store SPD saves in Drive
SPD_FOLDER_NAME = "SPD Saves"

# Local redirect server port for OAuth2 callback
OAUTH_PORT = 18080
REDIRECT_URI = f"http://localhost:{OAUTH_PORT}"


class GoogleDriveProvider(CloudProvider):
    """Google Drive sync provider using OAuth2 + Drive REST API."""

    def __init__(self):
        self._config = get_sync_config()

    def _get_credentials(self) -> dict | None:
        """Get stored credentials, refreshing if needed."""
        cfg = self._config or get_sync_config()
        if not cfg:
            return None

        creds = {}
        if cfg.get("credentials_json"):
            creds["client_config"] = json.loads(cfg["credentials_json"])
        if cfg.get("refresh_token"):
            creds["refresh_token"] = cfg["refresh_token"]

        if not creds.get("refresh_token"):
            return None

        # Refresh access token
        try:
            resp = httpx.post(TOKEN_URL, data={
                "client_id": creds["client_config"]["installed"]["client_id"],
                "client_secret": creds["client_config"]["installed"]["client_secret"],
                "refresh_token": creds["refresh_token"],
                "grant_type": "refresh_token",
            })
            resp.raise_for_status()
            token_data = resp.json()
            creds["access_token"] = token_data["access_token"]
            creds["token_expiry"] = time.time() + token_data.get("expires_in", 3600)
            return creds
        except Exception:
            return None

    def _get_http_client(self) -> httpx.Client:
        """Get an authenticated httpx client."""
        creds = self._get_credentials()
        if not creds or not creds.get("access_token"):
            raise RuntimeError("Not authenticated. Run 'spd-updater sync setup' first.")

        return httpx.Client(
            headers={
                "Authorization": f"Bearer {creds['access_token']}",
            },
            timeout=30.0,
        )

    def _find_or_create_folder(self, client: httpx.Client) -> str:
        """Find or create the 'SPD Saves' folder in Drive. Returns folder ID."""
        # Search for existing folder
        query = f"name = '{SPD_FOLDER_NAME}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        resp = client.get(
            f"{DRIVE_API_BASE}/files",
            params={"q": query, "fields": "files(id, name)"},
        )
        resp.raise_for_status()
        data = resp.json()

        files = data.get("files", [])
        if files:
            return files[0]["id"]

        # Create folder
        metadata = {
            "name": SPD_FOLDER_NAME,
            "mimeType": "application/vnd.google-apps.folder",
        }
        resp = client.post(
            f"{DRIVE_API_BASE}/files",
            json=metadata,
            params={"fields": "id"},
        )
        resp.raise_for_status()
        folder_id = resp.json()["id"]

        # Store folder ID
        set_sync_config(
            provider="google_drive",
            credentials_json=self._config.get("credentials_json") if self._config else None,
            refresh_token=self._config.get("refresh_token") if self._config else None,
            remote_folder_id=folder_id,
        )
        self._config = get_sync_config()

        return folder_id

    def _list_drive_files(self, client: httpx.Client, folder_id: str) -> dict[str, dict]:
        """List all files in the SPD Saves folder.
        
        Returns dict mapping relative path to file metadata.
        """
        result = {}
        page_token = None

        while True:
            params = {
                "q": f"'{folder_id}' in parents and trashed = false",
                "fields": "nextPageToken, files(id, name, modifiedTime, mimeType, md5Checksum, size)",
                "pageSize": 100,
            }
            if page_token:
                params["pageToken"] = page_token

            resp = client.get(f"{DRIVE_API_BASE}/files", params=params)
            resp.raise_for_status()
            data = resp.json()

            for f in data.get("files", []):
                result[f["name"]] = f

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        # Also handle subdirectories (slot0/, slot1/, etc.)
        # Actually for simplicity, we flatten the structure
        # The save dir has: slot0/game.dat, slot0/depth*.dat, slot1/game.dat, etc.
        # We upload flat with prefix naming: slot0_game.dat, slot0_depth1_1.dat, etc.
        # But better to recurse into subfolders
        
        # For the initial implementation, files in subdirs will use their full relative path as name
        return result

    def _list_subdir_files(self, client: httpx.Client, folder_id: str, prefix: str = "") -> dict[str, dict]:
        """Recursively list files in a folder and subfolders.
        
        Returns dict mapping relative path to file metadata.
        """
        result = {}
        page_token = None

        while True:
            params = {
                "q": f"'{folder_id}' in parents and trashed = false",
                "fields": "nextPageToken, files(id, name, modifiedTime, mimeType, md5Checksum, size)",
                "pageSize": 100,
            }
            if page_token:
                params["pageToken"] = page_token

            resp = client.get(f"{DRIVE_API_BASE}/files", params=params)
            resp.raise_for_status()
            data = resp.json()

            for f in data.get("files", []):
                name = f["name"]
                full_path = f"{prefix}{name}" if prefix else name
                
                if f["mimeType"] == "application/vnd.google-apps.folder":
                    # Recurse into subfolder
                    sub_results = self._list_subdir_files(client, f["id"], f"{full_path}/")
                    result.update(sub_results)
                else:
                    result[full_path] = f

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return result

    def setup(self, credentials_path: Path) -> None:
        """Perform OAuth2 flow to obtain and store credentials."""
        # Read client credentials
        with open(credentials_path) as f:
            client_config = json.load(f)

        # Extract client info
        if "installed" in client_config:
            client_id = client_config["installed"]["client_id"]
            client_secret = client_config["installed"]["client_secret"]
        elif "web" in client_config:
            client_id = client_config["web"]["client_id"]
            client_secret = client_config["web"]["client_secret"]
        else:
            raise ValueError("Unrecognized credentials JSON format. Expected 'installed' or 'web' key.")

        # Build auth URL
        from urllib.parse import urlencode
        import socket
        import threading

        params = {
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent",
        }
        auth_url = f"{AUTH_URL}?{urlencode(params)}"

        # Start a local HTTP server to receive the OAuth callback
        auth_code = None
        server_ready = threading.Event()
        server_error = None

        def serve():
            nonlocal auth_code, server_error
            try:
                server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server.bind(("localhost", OAUTH_PORT))
                server.listen(1)
                server.settimeout(120)  # 2 minute timeout
                server_ready.set()

                conn, _ = server.accept()
                with conn:
                    data = conn.recv(4096).decode("utf-8", errors="replace")
                    
                    # Parse the request to get the auth code
                    if "GET /?" in data or "GET /?" in data:
                        # Extract code from query string
                        start = data.find("code=")
                        if start >= 0:
                            start += 5
                            end = data.find("&", start)
                            if end < 0:
                                end = data.find(" ", start)
                            if end >= 0:
                                auth_code = data[start:end]

                    # Send response
                    if auth_code:
                        response = (
                            "HTTP/1.1 200 OK\r\n"
                            "Content-Type: text/html\r\n"
                            "Connection: close\r\n"
                            "\r\n"
                            "<html><body><h1>Success!</h1>"
                            "<p>You can close this window. SPD Updater has been authorized.</p>"
                            "</body></html>"
                        )
                    else:
                        response = (
                            "HTTP/1.1 400 Bad Request\r\n"
                            "Content-Type: text/html\r\n"
                            "Connection: close\r\n"
                            "\r\n"
                            "<html><body><h1>Authorization failed</h1>"
                            "<p>No authorization code received.</p>"
                            "</body></html>"
                        )
                    conn.sendall(response.encode("utf-8"))
            except Exception as e:
                server_error = str(e)
                server_ready.set()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        server_ready.wait(timeout=5)

        # Open browser for authorization
        print(f"\nOpening browser for Google authorization...")
        webbrowser.open(auth_url)

        print(f"Waiting for authorization (timeout: 120s)...")
        thread.join(timeout=125)

        if not auth_code:
            raise RuntimeError(
                f"Authorization timed out or failed. {server_error or 'No auth code received.'}"
            )

        # Exchange auth code for tokens
        resp = httpx.post(TOKEN_URL, data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": auth_code,
            "grant_type": "authorization_code",
            "redirect_uri": REDIRECT_URI,
        })
        resp.raise_for_status()
        token_data = resp.json()

        refresh_token = token_data.get("refresh_token")
        if not refresh_token:
            raise RuntimeError("No refresh token received. Try revoking access and re-authorizing.")

        # Store configuration
        set_sync_config(
            provider="google_drive",
            credentials_json=json.dumps(client_config),
            refresh_token=refresh_token,
            remote_folder_id=None,  # Will be created on first sync
        )

        print("✅ Authorization successful!")

    def push(self) -> None:
        """Upload local saves to Google Drive."""
    def push(self, force: bool = False) -> None:
        """Upload local saves to Google Drive.
        
        If force=True, upload all files regardless of hash/mtime comparison.
        """
        save_dir = get_save_dir()
        if not save_dir.exists():
            print("No save directory found. Nothing to push.")
            return

        client = self._get_http_client()
        try:
            folder_id = self._find_or_create_folder(client)
            self._sync_local_to_remote(client, save_dir, folder_id, force=force)
            update_sync_timestamp()
        finally:
            client.close()

    def _sync_local_to_remote(self, client: httpx.Client, local_dir: Path, folder_id: str, force: bool = False) -> None:
        """Walk local directory and upload changed files to Drive.
        
        If force=True, upload all files regardless of comparison.
        """
        import hashlib
        remote_files = self._list_subdir_files(client, folder_id)

        for local_file in local_dir.rglob("*"):
            if not local_file.is_file():
                continue

            relative = str(local_file.relative_to(local_dir))
            # Compute local hash to avoid pushing unchanged/corrupted files
            local_hash = hashlib.md5(local_file.read_bytes()).hexdigest()

            remote = remote_files.get(relative)
            if remote:
                if force:
                    pass  # Always upload when forcing
                else:
                    # Check if remote has same content (by comparing with remote md5 if available)
                    remote_md5 = remote.get("md5Checksum", "")
                    if remote_md5 and remote_md5 == local_hash:
                        continue  # Remote is up to date
                    # Fall back to mtime if no md5
                    if not remote_md5:
                        local_mtime = local_file.stat().st_mtime
                        local_mtime_iso = datetime.fromtimestamp(local_mtime, tz=timezone.utc).isoformat()
                        remote_mtime = remote.get("modifiedTime", "")
                        if remote_mtime >= local_mtime_iso:
                            continue

                # Update existing file
                self._upload_file(client, local_file, remote["id"], update=True)
            else:
                # Create new file — need to handle subdirectories
                # Create folders as needed
                parent_id = self._ensure_path(client, folder_id, local_file, local_dir)
                self._create_file(client, local_file, parent_id)

    def _ensure_path(self, client: httpx.Client, root_folder_id: str, file_path: Path, base_dir: Path) -> str:
        """Ensure the directory path exists in Drive, return the parent folder ID."""
        relative = file_path.parent.relative_to(base_dir)
        if str(relative) == ".":
            return root_folder_id

        current_id = root_folder_id
        for part in relative.parts:
            # Check if subfolder exists
            query = (
                f"name = '{part}' and "
                f"'{current_id}' in parents and "
                f"mimeType = 'application/vnd.google-apps.folder' and "
                f"trashed = false"
            )
            resp = client.get(
                f"{DRIVE_API_BASE}/files",
                params={"q": query, "fields": "files(id)"},
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get("files"):
                current_id = data["files"][0]["id"]
            else:
                # Create folder
                metadata = {
                    "name": part,
                    "mimeType": "application/vnd.google-apps.folder",
                    "parents": [current_id],
                }
                resp = client.post(
                    f"{DRIVE_API_BASE}/files",
                    json=metadata,
                    params={"fields": "id"},
                )
                resp.raise_for_status()
                current_id = resp.json()["id"]

        return current_id

    def _upload_file(self, client: httpx.Client, local_file: Path, file_id: str, update: bool = False) -> None:
        """Upload/update a file in Drive."""
        with open(local_file, "rb") as f:
            if update:
                # Update existing file
                resp = client.patch(
                    f"{DRIVE_UPLOAD_URL}/files/{file_id}",
                    content=f.read(),
                    params={"uploadType": "media"},
                )
                resp.raise_for_status()
            else:
                # Should use the create path instead
                self._create_file(client, local_file, file_id)

    def _create_file(self, client: httpx.Client, local_file: Path, parent_id: str) -> None:
        """Create a new file in Drive."""
        metadata = {
            "name": local_file.name,
            "parents": [parent_id],
        }

        with open(local_file, "rb") as f:
            # Multipart upload with metadata
            boundary = "spd_upload_boundary"
            body = (
                f"--{boundary}\r\n"
                f"Content-Type: application/json\r\n\r\n"
                f"{json.dumps(metadata)}\r\n"
                f"--{boundary}\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8") + f.read() + f"\r\n--{boundary}--\r\n".encode("utf-8")

            resp = client.post(
                f"{DRIVE_UPLOAD_URL}/files",
                content=body,
                params={"uploadType": "multipart", "fields": "id"},
                headers={
                    "Content-Type": f"multipart/related; boundary={boundary}",
                },
            )
            resp.raise_for_status()

    def pull(self) -> None:
        """Download saves from Google Drive to local."""
    def pull(self, force: bool = False, conflict_strategy: str = "newer") -> None:
        """Download saves from Google Drive to local."""
        client = self._get_http_client()
        try:
            cfg = self._config or get_sync_config()
            if not cfg or not cfg.get("remote_folder_id"):
                folder_id = self._find_or_create_folder(client)
            else:
                folder_id = cfg["remote_folder_id"]

            save_dir = get_save_dir()
            self._sync_remote_to_local(client, folder_id, save_dir, force=force, conflict_strategy=conflict_strategy)
            update_sync_timestamp()
        finally:
            client.close()

    def _sync_remote_to_local(self, client: httpx.Client, folder_id: str, local_dir: Path,
                              force: bool = False, conflict_strategy: str = "newer") -> None:
        """Download changed files from Drive to local."""
        remote_files = self._list_subdir_files(client, folder_id)
        local_dir.mkdir(parents=True, exist_ok=True)

        for relative, meta in remote_files.items():
            local_file = local_dir / relative
            remote_mtime = meta.get("modifiedTime", "")
            remote_size = int(meta.get("size", 0))

            # Decide whether to download
            should_download = True
            if not force:
                if not local_file.exists():
                    should_download = True  # Missing — always download
                elif conflict_strategy == "remote":
                    should_download = True  # Always take cloud
                elif conflict_strategy == "local":
                    should_download = False  # Always keep local
                elif conflict_strategy == "prompt":
                    # Ask user which to keep
                    local_mtime_str = datetime.fromtimestamp(
                        local_file.stat().st_mtime, tz=timezone.utc
                    ).strftime("%b %d %Y %H:%M")
                    remote_mtime_str = remote_mtime[:16] if remote_mtime else "unknown"
                    choice = self._ask_conflict(relative, local_mtime_str, remote_mtime_str, 
                                                local_file.stat().st_size, remote_size)
                    should_download = choice == "remote"
                else:  # "newer" — default
                    if local_file.stat().st_size != remote_size:
                        should_download = True
                    else:
                        remote_md5 = meta.get("md5Checksum", "")
                        if remote_md5:
                            import hashlib
                            local_hash = hashlib.md5(local_file.read_bytes()).hexdigest()
                            if local_hash == remote_md5:
                                should_download = False
                            else:
                                local_mtime_str = datetime.fromtimestamp(
                                    local_file.stat().st_mtime, tz=timezone.utc
                                ).strftime("%b %d %Y %H:%M")
                                remote_mtime_str = remote_mtime[:16] if remote_mtime else "unknown"
                                choice = self._ask_conflict(
                                    relative, local_mtime_str, remote_mtime_str,
                                    local_file.stat().st_size, remote_size,
                                )
                                should_download = choice == "remote"
                        else:
                            local_mtime = datetime.fromtimestamp(
                                local_file.stat().st_mtime, tz=timezone.utc
                            ).isoformat()
                            if local_mtime >= remote_mtime:
                                should_download = False

            if not should_download:
                continue

            # Download file
            local_file.parent.mkdir(parents=True, exist_ok=True)
            resp = client.get(
                f"{DRIVE_API_BASE}/files/{meta['id']}",
                params={"alt": "media"},
            )
            resp.raise_for_status()
            with open(local_file, "wb") as f:
                f.write(resp.content)

    def _ask_conflict(self, filename: str, local_time: str, remote_time: str,
                      local_size: int, remote_size: int) -> str:
        """Ask user to resolve a sync conflict. Returns 'remote' or 'local'."""
        import sys
        import subprocess as _sp

        if sys.stdin.isatty():
            import typer
            choice = typer.confirm(
                f"Conflict: {filename}\n"
                f"  Remote: {remote_time} ({remote_size} bytes)\n"
                f"  Local:  {local_time} ({local_size} bytes)\n"
                f"  Take remote version?",
                default=True,
            )
            return "remote" if choice else "local"
        else:
            # Native macOS dialog
            script = (
                f'display dialog "Sync conflict for {filename}\\n\\n'
                f'Remote (cloud): {remote_time} — {remote_size} bytes\\n'
                f'Local (yours):  {local_time} — {local_size} bytes\\n\\n'
                f'Which version do you want to keep?"'
                f' buttons {{"Keep Local", "Take Remote"}}'
                f' default button "Take Remote"'
                f' with title "SPD Sync Conflict"'
            )
            result = _sp.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=120,
            )
            return "remote" if "Take Remote" in (result.stdout or "") else "local"

    def status(self) -> dict:
        """Return provider status."""
        cfg = self._config or get_sync_config()
        if not cfg:
            return {"configured": False}

        return {
            "configured": True,
            "provider": cfg.get("provider"),
            "has_refresh_token": bool(cfg.get("refresh_token")),
            "remote_folder_id": cfg.get("remote_folder_id"),
            "last_sync": cfg.get("last_sync_at"),
        }
