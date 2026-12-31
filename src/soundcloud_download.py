"""Module for downloading a track's audio from SoundCloud, given a permalink URL
found by soundcloud_search.py. Uses the same unprotected streams SoundCloud's own web
player does: progressive (plain HTTP mp3) if there is one, otherwise HLS (AAC)."""
import os
from typing import Tuple

import requests

from src.audio_download import download_audio_as_m4a
from src.file_metadata import FILE_EXTENSION_MP3
from src.soundcloud_search import HEADERS, RESOLVE_URL, get_client_id, has_usable_stream


class NoUsableStreamError(Exception):
    """Exception raised when SoundCloud doesn't offer a track's full audio as an
    unprotected stream (DRM-protected or preview-only tracks)."""


def get_artist_and_track_name(track: dict) -> Tuple[str, str]:
    """Work out (artist, track name) from SoundCloud's track data. Titles
    frequently embed the artist as 'Artist - Track'; when they do not, use the
    artist credited in the release metadata, or else the uploader (which is
    often a label or channel rather than the artist)."""
    title = (track.get("title") or "").strip()
    if " - " in title:
        artist, track_name = title.split(" - ", 1)
        return artist.strip(), track_name.strip()
    credited_artist = ((track.get("publisher_metadata") or {}).get("artist") or "").strip()
    uploader = ((track.get("user") or {}).get("username") or "").strip()
    return credited_artist or uploader, title


def get_soundcloud_track_info(track_url: str) -> dict:
    """Fetch a track's metadata without downloading it.

    Returns a dict with 'artist', 'track' and 'duration' (seconds).
    """
    client_id = get_client_id()
    track = resolve_url(track_url, client_id)

    artist, track_name = get_artist_and_track_name(track)

    return {
        "artist": artist,
        "track": track_name,
        "duration": int((track.get("duration") or 0) / 1000),
    }


def get_audio_from_soundcloud(track_url: str, output_dir: str, filename: str) -> str:
    """Download a track's audio from SoundCloud. Returns the final filepath: .mp3
    for progressive streams (no conversion needed afterwards), .m4a for HLS ones."""
    print(f"\nDownloading '{filename}' from SoundCloud")

    client_id = get_client_id()
    track = resolve_url(track_url, client_id)
    if not has_usable_stream(track):
        raise NoUsableStreamError(
            f"SoundCloud only offers {track_url} as a protected stream or a preview"
        )

    progressive = next(
        (
            t
            for t in track["media"]["transcodings"]
            if t.get("format", {}).get("protocol") == "progressive"
        ),
        None,
    )
    if progressive is None:
        return download_audio_as_m4a(track_url, output_dir, filename)

    stream_url = _get_stream_url(progressive, client_id)
    output_filepath = os.path.join(output_dir, filename + FILE_EXTENSION_MP3)
    with requests.get(stream_url, headers=HEADERS, timeout=30, stream=True) as response:
        response.raise_for_status()
        with open(output_filepath, "wb") as f:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                f.write(chunk)

    return output_filepath


def resolve_url(url: str, client_id: str) -> dict:
    """Look up what a soundcloud.com URL points at (a track, playlist, user...)."""
    response = requests.get(
        RESOLVE_URL, params={"url": url, "client_id": client_id}, headers=HEADERS, timeout=15
    )
    response.raise_for_status()
    return response.json()


def _get_stream_url(transcoding: dict, client_id: str) -> str:
    response = requests.get(
        transcoding["url"], params={"client_id": client_id}, headers=HEADERS, timeout=15
    )
    response.raise_for_status()
    return response.json()["url"]
