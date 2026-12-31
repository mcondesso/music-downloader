"""Module for exporting a public SoundCloud playlist (or album) straight to CSV
from a pasted URL - no login needed, like the YouTube source.

Only some SoundCloud tracks can actually be downloaded from SoundCloud (see
`has_usable_stream`). Those get their "Soundcloud URL" filled in, so
they arrive pre-matched. The rest are still exported, with that column blank, so
the matching stage can look for them elsewhere."""
from typing import Dict, List, Tuple
from urllib.parse import urlparse

import requests

from src.csv_handling import write_csv
from src.data_handling import (
    COLUMN_ARTIST_NAME,
    COLUMN_GENRES,
    COLUMN_SOUNDCLOUD_URL,
    COLUMN_TEMPO,
    COLUMN_TRACK_DURATION,
    COLUMN_TRACK_NAME,
    COLUMN_YOUTUBE_ID,
)
from src.soundcloud_download import get_artist_and_track_name, resolve_url
from src.soundcloud_search import (
    HEADERS,
    SoundcloudClientIdUnavailableError,
    get_client_id,
    has_usable_stream,
)

TRACKS_URL = "https://api-v2.soundcloud.com/tracks"
TRACKS_BATCH_SIZE = 50  # most IDs the tracks endpoint accepts per request
SHORT_LINK_HOST = "on.soundcloud.com"
DEFAULT_PLAYLIST_TITLE = "SoundCloud Playlist"

EXPORT_COLUMNS = [
    COLUMN_ARTIST_NAME,
    COLUMN_TRACK_NAME,
    COLUMN_TRACK_DURATION,
    COLUMN_GENRES,
    COLUMN_TEMPO,
    COLUMN_YOUTUBE_ID,
    COLUMN_SOUNDCLOUD_URL,
]


class SoundcloudPlaylistUnavailableError(Exception):
    """The playlist couldn't be fetched (private, deleted, or not a playlist)."""


def normalize_url(text: str) -> str:
    """Clean up a pasted SoundCloud link: add a missing scheme, and expand the
    on.soundcloud.com short links the mobile app shares. Returns "" if it isn't
    a SoundCloud link."""
    url = (text or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    if _get_host(url) == SHORT_LINK_HOST:
        with requests.get(url, headers=HEADERS, timeout=15, stream=True) as response:
            url = response.url
    host = _get_host(url)
    return url if host == "soundcloud.com" or host.endswith(".soundcloud.com") else ""


def is_playlist_url(url: str) -> bool:
    """Whether a (normalized) SoundCloud URL points at a playlist or album. Looks
    at the path only: a track opened from a playlist mentions it in its query."""
    try:
        return "/sets/" in urlparse(url).path
    except ValueError:
        return False


def fetch_playlist(playlist_url: str) -> Tuple[str, List[Dict], int]:
    """Fetch a playlist's tracks as CSV-shaped rows, in playlist order. Returns
    (playlist title, rows, number of tracks SoundCloud returned no data for)."""
    try:
        client_id = get_client_id()
        playlist = resolve_url(playlist_url, client_id)
        if "tracks" not in playlist:
            raise SoundcloudPlaylistUnavailableError("That SoundCloud link isn't a playlist.")
        track_ids = [track["id"] for track in playlist["tracks"]]
        tracks_by_id = _fetch_tracks_by_id(track_ids, client_id)
    except requests.HTTPError as exc:
        # Deliberately doesn't include the original message: its URL carries the client_id.
        status = exc.response.status_code if exc.response is not None else None
        if status in (401, 403, 404):
            message = "Couldn't fetch that playlist - it may be private, deleted, or not a playlist link."
        else:
            message = f"SoundCloud returned an error (HTTP {status}) - try again later."
        raise SoundcloudPlaylistUnavailableError(message) from exc
    except requests.RequestException as exc:
        raise SoundcloudPlaylistUnavailableError("Couldn't reach SoundCloud - try again later.") from exc
    except SoundcloudClientIdUnavailableError as exc:
        raise SoundcloudPlaylistUnavailableError(str(exc)) from exc

    rows = [_build_row(tracks_by_id[track_id]) for track_id in track_ids if track_id in tracks_by_id]
    # Leading/trailing dots are dropped because the title ends up naming a folder.
    title = (playlist.get("title") or "").strip(" .") or DEFAULT_PLAYLIST_TITLE
    return title, rows, len(track_ids) - len(rows)


def export_playlist_to_csv(playlist_url: str, output_path: str) -> Tuple[str, int]:
    """Write a playlist's tracks to a CSV. Returns (playlist title, number of
    skipped tracks), same as the YouTube source."""
    title, rows, skipped = fetch_playlist(playlist_url)
    write_csv(output_path, rows, EXPORT_COLUMNS)
    return title, skipped


def _get_host(url: str) -> str:
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


def _fetch_tracks_by_id(track_ids: List[int], client_id: str) -> Dict[int, dict]:
    """Fetch full track data. A resolved playlist only includes it for the first
    few tracks (the rest are bare IDs), and this endpoint doesn't preserve order."""
    tracks = {}
    for start in range(0, len(track_ids), TRACKS_BATCH_SIZE):
        batch = track_ids[start : start + TRACKS_BATCH_SIZE]
        response = requests.get(
            TRACKS_URL,
            params={"ids": ",".join(map(str, batch)), "client_id": client_id},
            headers=HEADERS,
            timeout=15,
        )
        response.raise_for_status()
        tracks.update({track["id"]: track for track in response.json()})
    return tracks


def _build_row(track: dict) -> Dict:
    artist, track_name = get_artist_and_track_name(track)
    # For preview-only tracks "duration" is the preview's; "full_duration" is the song's.
    duration_ms = track.get("full_duration") or track.get("duration") or 0
    return {
        COLUMN_ARTIST_NAME: artist,
        COLUMN_TRACK_NAME: track_name,
        COLUMN_TRACK_DURATION: duration_ms // 1000,
        COLUMN_GENRES: track.get("genre") or "",
        COLUMN_TEMPO: "",
        COLUMN_YOUTUBE_ID: "",
        COLUMN_SOUNDCLOUD_URL: (
            track.get("permalink_url") or "" if has_usable_stream(track) else ""
        ),
    }
