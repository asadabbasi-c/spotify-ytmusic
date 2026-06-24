"""
Spotify to YouTube Music Migration
===================================
Migrates your Spotify liked songs or any playlist into a private YouTube Music
playlist.

Usage:
    python migrate.py                              # migrate liked songs
    python migrate.py PLAYLIST_URL_OR_ID           # migrate a specific playlist
    python migrate.py --all                        # migrate all your playlists

Uses ytmusicapi (unauthenticated) for song search and the YouTube Data API v3
for playlist operations, with automatic OAuth token refresh.

Requirements: pip install spotipy ytmusicapi requests python-dotenv
Full setup:   see README.md
"""

import json
import os
import sys
import time
import logging
from pathlib import Path

import requests as http_requests
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from ytmusicapi import YTMusic

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ─────────────────────────────────────────────
# CONFIG (loaded from .env or environment)
# ─────────────────────────────────────────────

SPOTIFY_CLIENT_ID     = os.environ["SPOTIFY_CLIENT_ID"]
SPOTIFY_CLIENT_SECRET = os.environ["SPOTIFY_CLIENT_SECRET"]
SPOTIFY_REDIRECT_URI  = os.environ.get("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback")

YT_CLIENT_ID          = os.environ["YT_CLIENT_ID"]
YT_CLIENT_SECRET      = os.environ["YT_CLIENT_SECRET"]

OAUTH_FILE            = os.environ.get("OAUTH_FILE", "oauth.json")
REQUEST_DELAY         = float(os.environ.get("REQUEST_DELAY", "1.0"))
PROGRESS_DIR          = os.environ.get("PROGRESS_DIR", ".")

# ─────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("migration.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)


class YouTubeAPI:
    """Thin wrapper around YouTube Data API v3 with automatic token refresh."""

    BASE = "https://www.googleapis.com/youtube/v3"
    TOKEN_URL = "https://oauth2.googleapis.com/token"

    def __init__(self, oauth_file: str, client_id: str, client_secret: str):
        self.oauth_file = oauth_file
        self.client_id = client_id
        self.client_secret = client_secret
        with open(oauth_file) as f:
            self.oauth_data = json.load(f)
        self._ensure_fresh_token()

    def _ensure_fresh_token(self):
        if time.time() > self.oauth_data.get("expires_at", 0) - 60:
            self._refresh_token()
        self.headers = {
            "Authorization": f"Bearer {self.oauth_data['access_token']}",
            "Content-Type": "application/json",
        }

    def _refresh_token(self):
        log.info("Refreshing OAuth token...")
        r = http_requests.post(self.TOKEN_URL, data={
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.oauth_data["refresh_token"],
            "grant_type": "refresh_token",
        })
        r.raise_for_status()
        new = r.json()
        self.oauth_data["access_token"] = new["access_token"]
        self.oauth_data["expires_at"] = int(time.time()) + new.get("expires_in", 3600)
        with open(self.oauth_file, "w") as f:
            json.dump(self.oauth_data, f, indent=1)

    def create_playlist(self, title: str, description: str = "") -> str:
        self._ensure_fresh_token()
        r = http_requests.post(
            f"{self.BASE}/playlists",
            params={"part": "snippet,status"},
            headers=self.headers,
            json={
                "snippet": {"title": title, "description": description},
                "status": {"privacyStatus": "private"},
            },
        )
        r.raise_for_status()
        playlist_id = r.json()["id"]
        log.info(f"Created playlist '{title}' (ID: {playlist_id})")
        return playlist_id

    def add_to_playlist(self, playlist_id: str, video_id: str):
        self._ensure_fresh_token()
        r = http_requests.post(
            f"{self.BASE}/playlistItems",
            params={"part": "snippet"},
            headers=self.headers,
            json={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {
                        "kind": "youtube#video",
                        "videoId": video_id,
                    },
                }
            },
        )
        r.raise_for_status()


def extract_playlist_id(url_or_id: str) -> str:
    """Extract Spotify playlist ID from a URL or return as-is if already an ID."""
    if "spotify.com" in url_or_id:
        # https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=...
        path = url_or_id.split("playlist/")[-1]
        return path.split("?")[0].split("/")[0]
    return url_or_id


def get_spotify_liked_songs(sp: spotipy.Spotify) -> list[dict]:
    songs = []
    offset = 0
    limit = 50

    log.info("Fetching liked songs from Spotify...")

    while True:
        results = sp.current_user_saved_tracks(limit=limit, offset=offset)
        items = results.get("items", [])

        if not items:
            break

        for item in items:
            track = item.get("track")
            if not track:
                continue

            artists = ", ".join(a["name"] for a in track.get("artists", []))
            songs.append({
                "title":   track["name"],
                "artist":  artists,
                "album":   track.get("album", {}).get("name", ""),
                "spotify_id": track["id"],
            })

        offset += limit
        log.info(f"  Fetched {len(songs)} songs so far...")

        if results["next"] is None:
            break

    log.info(f"Total liked songs: {len(songs)}")
    return songs


def get_spotify_playlist_songs(sp: spotipy.Spotify, playlist_id: str) -> tuple[str, list[dict]]:
    """Fetch all songs from a Spotify playlist. Returns (playlist_name, songs)."""
    playlist = sp.playlist(playlist_id, fields="name")
    name = playlist["name"]
    songs = []
    offset = 0
    limit = 100

    log.info(f"Fetching playlist: {name}")

    while True:
        results = sp.playlist_items(
            playlist_id, limit=limit, offset=offset,
            fields="items(track(id,name,artists(name),album(name))),next"
        )
        items = results.get("items", [])

        if not items:
            break

        for item in items:
            track = item.get("track")
            if not track or not track.get("id"):
                continue

            artists = ", ".join(a["name"] for a in track.get("artists", []))
            songs.append({
                "title":   track["name"],
                "artist":  artists,
                "album":   track.get("album", {}).get("name", ""),
                "spotify_id": track["id"],
            })

        offset += limit
        log.info(f"  Fetched {len(songs)} songs so far...")

        if results["next"] is None:
            break

    log.info(f"Total songs in '{name}': {len(songs)}")
    return name, songs


def get_all_user_playlists(sp: spotipy.Spotify) -> list[dict]:
    """Fetch all playlists owned by the current user."""
    playlists = []
    offset = 0
    limit = 50
    user_id = sp.current_user()["id"]

    while True:
        results = sp.current_user_playlists(limit=limit, offset=offset)
        items = results.get("items", [])

        if not items:
            break

        for p in items:
            if p["owner"]["id"] == user_id:
                playlists.append({"id": p["id"], "name": p["name"], "count": p["tracks"]["total"]})

        offset += limit

        if results["next"] is None:
            break

    return playlists


def progress_file_for(label: str) -> str:
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in label)
    return os.path.join(PROGRESS_DIR, f"progress_{safe}.json")


def load_progress(filepath: str) -> dict:
    if Path(filepath).exists():
        with open(filepath) as f:
            return json.load(f)
    return {"done": [], "failed": [], "not_found": []}


def save_progress(progress: dict, filepath: str):
    with open(filepath, "w") as f:
        json.dump(progress, f, indent=2)


def search_and_add(ytmusic: YTMusic, yt_api: YouTubeAPI, song: dict, progress: dict, playlist_id: str) -> str:
    spotify_id = song["spotify_id"]

    if spotify_id in progress["done"] or spotify_id in progress["not_found"]:
        return "skipped"

    query = f"{song['title']} {song['artist']}"

    try:
        results = ytmusic.search(query, filter="songs", limit=5)

        if not results:
            log.warning(f"  Not found: {query}")
            progress["not_found"].append({**song, "reason": "no_results"})
            return "not_found"

        top = results[0]
        video_id = top.get("videoId")

        if not video_id:
            log.warning(f"  No videoId for: {query}")
            progress["not_found"].append({**song, "reason": "no_video_id"})
            return "not_found"

        time.sleep(REQUEST_DELAY)

        yt_api.add_to_playlist(playlist_id, video_id)
        progress["done"].append(spotify_id)

        found_title  = top.get("title", "?")
        found_artist = ", ".join(a["name"] for a in top.get("artists", []))
        log.info(f"  Added: {song['title']} by {song['artist']}")
        log.debug(f"     Matched: {found_title} by {found_artist}")

        return "added"

    except Exception as e:
        log.error(f"  Error for '{query}': {e}")
        progress["failed"].append({**song, "error": str(e)})
        return "error"


def print_summary(progress: dict, total: int):
    done       = len(progress["done"])
    not_found  = len(progress["not_found"])
    failed     = len(progress["failed"])

    print("\n" + "="*50)
    print("MIGRATION SUMMARY")
    print("="*50)
    print(f"  Total songs:   {total}")
    print(f"  Added:         {done}")
    print(f"  Not found:     {not_found}")
    print(f"  Errors:        {failed}")
    print(f"  Skipped:       {total - done - not_found - failed}")
    print("="*50)

    if progress["not_found"]:
        print("\nSongs not found on YouTube Music:")
        for s in progress["not_found"]:
            print(f"  - {s['title']} by {s['artist']}")

    if progress["failed"]:
        print("\nSongs with errors (check migration.log):")
        for s in progress["failed"]:
            print(f"  - {s['title']} by {s['artist']}: {s.get('error','')}")


def migrate_songs(ytmusic: YTMusic, yt_api: YouTubeAPI, songs: list[dict],
                  yt_playlist_name: str, progress_path: str):
    """Run the migration for a list of songs into a YouTube playlist."""
    progress = load_progress(progress_path)
    already_done = len(progress["done"]) + len(progress["not_found"])
    if already_done:
        log.info(f"Resuming -- {already_done} songs already processed, skipping those.")

    playlist_id = progress.get("playlist_id")
    if not playlist_id:
        playlist_id = yt_api.create_playlist(yt_playlist_name, "Migrated from Spotify")
        progress["playlist_id"] = playlist_id
        save_progress(progress, progress_path)
    else:
        log.info(f"Resuming with existing playlist (ID: {playlist_id})")

    log.info(f"Starting migration of {len(songs)} songs to '{yt_playlist_name}'...")

    for i, song in enumerate(songs, 1):
        log.info(f"[{i}/{len(songs)}] {song['title']} -- {song['artist']}")
        search_and_add(ytmusic, yt_api, song, progress, playlist_id)

        if i % 10 == 0:
            save_progress(progress, progress_path)

    save_progress(progress, progress_path)
    print_summary(progress, len(songs))


def main():
    scopes = "user-library-read playlist-read-private playlist-read-collaborative"

    log.info("Authenticating with Spotify...")
    sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
        client_id=SPOTIFY_CLIENT_ID,
        client_secret=SPOTIFY_CLIENT_SECRET,
        redirect_uri=SPOTIFY_REDIRECT_URI,
        scope=scopes,
    ))

    log.info("Connecting to YouTube Music...")
    ytmusic = YTMusic()
    yt_api = YouTubeAPI(OAUTH_FILE, YT_CLIENT_ID, YT_CLIENT_SECRET)

    args = sys.argv[1:]

    if not args:
        # Default: migrate liked songs
        songs = get_spotify_liked_songs(sp)
        yt_name = os.environ.get("YT_PLAYLIST_NAME", "Spotify Liked Songs")
        migrate_songs(ytmusic, yt_api, songs, yt_name, progress_file_for("liked"))

    elif args[0] == "--all":
        # Migrate all user-owned playlists
        playlists = get_all_user_playlists(sp)
        log.info(f"Found {len(playlists)} playlists:")
        for p in playlists:
            log.info(f"  - {p['name']} ({p['count']} songs)")

        for p in playlists:
            name, songs = get_spotify_playlist_songs(sp, p["id"])
            if not songs:
                log.info(f"Skipping empty playlist: {name}")
                continue
            migrate_songs(ytmusic, yt_api, songs, name, progress_file_for(name))
            print()

    else:
        # Migrate a specific playlist by URL or ID
        playlist_id = extract_playlist_id(args[0])
        name, songs = get_spotify_playlist_songs(sp, playlist_id)
        migrate_songs(ytmusic, yt_api, songs, name, progress_file_for(name))


if __name__ == "__main__":
    main()
