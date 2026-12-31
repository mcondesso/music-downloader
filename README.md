# Track Tracker

## Web UI

Run the whole workflow from a browser:

```
poetry run streamlit run app.py
```

Then point it at an Exportify CSV (or a CSV that already has a "Youtube ID" column)
and click Start. Matching, downloading and MP3 conversion run one after another,
with progress bars and logs for each stage. You can also log into Spotify or Tidal
to pick a playlist directly, or paste a public/unlisted YouTube playlist URL —
YouTube tracks arrive pre-matched, so the Matching step is skipped.

Public SoundCloud playlists and albums work the same way: paste the URL, no login
needed. Tracks SoundCloud offers without copy protection arrive pre-matched and are
downloaded from there. For the rest (most label releases, for example), the Matching
step looks on YouTube Music first, then for another matching upload on SoundCloud.

## Main Workflow

The main workflow is automated via the `run.sh` script:

```
./run.sh [--mp3] <path_to_file_extracted_by_exportify.csv>
```

This will:
1. Generate a new CSV with Youtube IDs for each song (`create_db_with_youtube_ids.py`).
2. Download the tracks from Youtube (`download_tracks.py`).
3. Only with `--mp3`: convert all downloaded tracks to MP3 format and delete the originals (`convert_tracks_to_mp3.py`).

All downloaded files are saved in a folder named after your input file (without `.csv`). By default they stay as `.m4a`. YouTube's audio is already AAC, and the download only repackages it, so the `.m4a` is the best quality you can get. Converting to MP3 re-encodes it a second time and loses quality for no benefit. Use `--mp3` only if your player can't play `.m4a`, and run `check_hardware_compat.py` on the folder if you're unsure.

---

## Individual Scripts

* `create_db_with_youtube_ids.py` takes a CSV file with song data from Exportify as input and creates a new CSV containing:
    * For each song, we store "Track Name", "Artist Name(s)", "Duration (ms)", as well as a likely corresponding "Youtube ID".
* `download_tracks.py` takes the CSV created by the previous step as input and downloads the songs from the matched youtube video.
    * Audio-only downloads are losslessly remuxed from YouTube's fragmented DASH MP4 into a standard `.m4a` container, so the files also load on hardware players (DJ decks, car stereos) that reject fragmented MP4s.
    * If YouTube downloads suddenly start failing, YouTube has probably changed something. Update the downloader with `poetry update yt-dlp` and try again.
    * After the download, the `Title` and `Contributing Artists` are set into the file's metadata tags.
* `convert_tracks_to_mp3.py` converts all audio files in a directory to MP3 format (128kbps by default), preserving metadata. Use:
    * `poetry run python convert_tracks_to_mp3.py <download_folder> [-d]`
    * The `-d` flag deletes original files after conversion.
* `check_hardware_compat.py` checks audio files for compatibility with hardware DJ players (Pioneer/AlphaTheta CDJ/XDJ and similar) and reports a fix for each problem it finds — fragmented MP4 downloads, unsupported codecs (HE-AAC, Opus, ALAC), out-of-range sample rates, and WAV header traps. Use:
    * `poetry run python check_hardware_compat.py <file_or_folder>` (add `--all` to also list passing files)

---

## SoundCloud: download_from_soundcloud.py

To download tracks directly from SoundCloud track, playlist or album URLs (no CSV needed):

```
poetry run python download_from_soundcloud.py <url> [<url> ...] [-o <output_folder>] [--ait]
```

* Metadata (artist/track) is derived from the SoundCloud title (`Artist - Track`
  when the title contains a dash, otherwise the credited artist, or the uploader
  if there is none)
  and written into the file's tags, like `download_tracks.py` does.
* Playlists are saved to a subfolder named after the playlist. Playlist tracks
  that are copy-protected or preview-only on SoundCloud are looked up on YouTube
  Music instead, and then as another matching upload on SoundCloud.
* Files are saved as `.mp3`. SoundCloud's MP3 streams are kept as they are; other
  audio is converted (needs `ffmpeg`).
* Already-downloaded tracks are skipped, matching the behaviour of
  `download_tracks.py`.
* Individual track URLs are not looked up elsewhere: they only work for tracks
  SoundCloud offers in full and without copy protection.
* Use it only where you have the rights to do so.

---

## Directory Scanning: create_db_from_directory.py

If you have a folder of music files and want to generate a CSV database from their metadata:

* `create_db_from_directory.py` scans a directory for audio files and creates a CSV DB with columns:
    * Artist Name(s), Track Name, Duration (s), Genres, Tempo, Absolute Filepath, Bit rate, Youtube ID
* Usage:
    * `poetry run python create_db_from_directory.py <music_folder>`

## Setup and Run
## Setup

1. Install Python 3.11 or newer
1. [Install poetry](https://python-poetry.org/docs/#installing-with-the-official-installer) for package management
2. `poetry install`
3. `sudo apt-get install ffmpeg` (needed to convert downloads to MP3)
