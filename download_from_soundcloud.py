"""Script to download tracks directly from SoundCloud track or playlist URLs."""
import argparse
import os
import sys
from typing import Dict

from convert_tracks_to_mp3 import convert_to_mp3
from src.data_handling import (
    COLUMN_ARTIST_NAME,
    COLUMN_SOUNDCLOUD_URL,
    COLUMN_TRACK_NAME,
    COLUMN_YOUTUBE_ID,
    get_song_filename,
    get_song_search_string_variants,
    get_youtube_url,
    sanitize_filename,
)
from src.file_metadata import (
    FILE_EXTENSION_MP3,
    SUPPORTED_FORMATS,
    get_file_bit_rate_kbps,
    prepare_metadata_tags,
    set_file_metadata_tags,
)
from src.soundcloud_download import (
    get_audio_from_soundcloud,
    get_soundcloud_track_info,
)
from src.soundcloud_playlist_export import (
    fetch_playlist,
    is_playlist_url,
    normalize_url,
)
from src.soundcloud_search import (
    NoMatchingSoundcloudTrackFoundError,
    find_best_matching_soundcloud_track,
    search_soundcloud_tracks,
)
from src.youtube_download import get_audio_from_youtube
from src.youtube_music_search import (
    NoMatchingYoutubeMusicVideoFoundError,
    find_best_matching_youtube_music_video,
    get_youtube_music_search_results,
)

DEFAULT_OUTPUT_DIR = "soundcloud_downloads"
DEFAULT_MP3_KBPS = 128  # for the rare file whose own bitrate can't be read


def find_elsewhere(row: Dict) -> Dict:
    """Find a playlist track that can't be downloaded directly: on YouTube Music, or
    else as another SoundCloud upload. Returns the best match."""
    for search_string in get_song_search_string_variants(row):
        try:
            return find_best_matching_youtube_music_video(
                db_entry=row,
                search_results=get_youtube_music_search_results(search_string),
            )
        except NoMatchingYoutubeMusicVideoFoundError:
            continue
    for search_string in get_song_search_string_variants(row):
        try:
            return find_best_matching_soundcloud_track(
                db_entry=row, search_results=search_soundcloud_tracks(search_string)
            )
        except NoMatchingSoundcloudTrackFoundError:
            continue
    raise LookupError(
        "protected or preview-only on SoundCloud, and no match found on YouTube Music "
        "or elsewhere on SoundCloud"
    )


def download_match(match: Dict, output_dir: str, filename: str) -> str:
    """Download a match returned by find_elsewhere. Returns the filepath."""
    if "video_id" in match:
        print(f"'{filename}': using YouTube match '{match['title']}'")
        youtube_url = get_youtube_url({COLUMN_YOUTUBE_ID: match["video_id"]})
        return get_audio_from_youtube(youtube_url, output_dir, filename)
    print(f"'{filename}': using SoundCloud match '{match['title']}'")
    return get_audio_from_soundcloud(match["permalink_url"], output_dir, filename)


def ensure_mp3(filepath: str) -> str:
    """Convert a download to MP3 at its own bitrate, unless it already is one."""
    base, extension = os.path.splitext(filepath)
    if extension == FILE_EXTENSION_MP3:
        return filepath
    mp3_filepath = base + FILE_EXTENSION_MP3
    bitrate_kbps = min(int(get_file_bit_rate_kbps(filepath) or DEFAULT_MP3_KBPS), 320)
    converted = convert_to_mp3(filepath, mp3_filepath, f"{bitrate_kbps}k")
    os.remove(filepath)
    if not converted:
        # Don't leave a partial file behind: the next run would skip it as done.
        if os.path.exists(mp3_filepath):
            os.remove(mp3_filepath)
        raise RuntimeError("conversion to MP3 failed")
    return mp3_filepath


def download_track(row: Dict, output_dir: str, artist_in_title: bool, search_elsewhere: bool):
    """Download one track, unless it already was in a previous run, and tag it."""
    song_filename = get_song_filename(row)
    if any(
        os.path.exists(os.path.join(output_dir, song_filename + ext))
        for ext in SUPPORTED_FORMATS
    ):
        print(f"Skipping '{song_filename}', already downloaded.")
        return

    output_filepath = None
    if row[COLUMN_SOUNDCLOUD_URL]:
        try:
            output_filepath = get_audio_from_soundcloud(
                track_url=row[COLUMN_SOUNDCLOUD_URL],
                output_dir=output_dir,
                filename=song_filename,
            )
        except Exception as error:
            if not search_elsewhere:
                raise
            print(f"SoundCloud download failed, looking elsewhere: {error}")
    if output_filepath is None:
        output_filepath = download_match(find_elsewhere(row), output_dir, song_filename)
    output_filepath = ensure_mp3(output_filepath)

    metadata_tags = prepare_metadata_tags(
        music_df_row=row,
        file_extension=FILE_EXTENSION_MP3,
        artist_in_title=artist_in_title,
    )
    set_file_metadata_tags(filepath=output_filepath, metadata_tags=metadata_tags)


def download_playlist(url: str, output_dir: str, artist_in_title: bool) -> int:
    """Download a playlist into its own subfolder. Returns the number of failures."""
    title, rows, n_unavailable = fetch_playlist(url)
    playlist_dir = os.path.join(output_dir, sanitize_filename(title))
    os.makedirs(playlist_dir, exist_ok=True)
    print(f"Downloading playlist '{title}' ({len(rows)} tracks) into {playlist_dir}")
    if n_unavailable:
        print(f"{n_unavailable} track(s) are unavailable on SoundCloud and were skipped.")

    n_errors = 0
    for row in rows:
        try:
            download_track(row, playlist_dir, artist_in_title, search_elsewhere=True)
        except Exception as error:
            n_errors += 1
            print(f"Error downloading '{get_song_filename(row)}': {error}")
    return n_errors


def main():
    """Download each provided SoundCloud URL and write metadata tags."""
    parser = argparse.ArgumentParser(
        description="Script to download audio tracks from SoundCloud URLs."
    )
    parser.add_argument(
        "urls",
        nargs="+",
        help="One or more SoundCloud track, playlist or album URLs",
        type=str,
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Destination folder for the downloads (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--ait",
        "--artist-in-title",
        action="store_true",
        help="Include artist name in track title metadata (format: 'ARTIST - TRACK TITLE')",
    )
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    print("Starting downloads into ", args.output_dir)

    n_errors = 0
    for pasted_url in args.urls:
        try:
            url = normalize_url(pasted_url)
            if not url:
                raise ValueError("not a SoundCloud link")
            if is_playlist_url(url):
                n_errors += download_playlist(url, args.output_dir, args.ait)
                continue
            track_info = get_soundcloud_track_info(url)
            row = {
                COLUMN_ARTIST_NAME: track_info["artist"],
                COLUMN_TRACK_NAME: track_info["track"],
                COLUMN_SOUNDCLOUD_URL: url,
            }
            download_track(row, args.output_dir, args.ait, search_elsewhere=False)
        except Exception as error:
            n_errors += 1
            print(f"Error downloading {pasted_url}: {error}")

    print("Finished song downloads.\n")
    if n_errors:
        print(f"{n_errors} download(s) failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
