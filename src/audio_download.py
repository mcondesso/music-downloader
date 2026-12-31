"""Module for downloading a page's audio as a clean .m4a file with yt-dlp. Shared by
the YouTube and SoundCloud downloads."""
import os
import shutil
import subprocess
import tempfile

import imageio_ffmpeg
from yt_dlp import YoutubeDL

from src.file_metadata import FILE_EXTENSION_M4A

NUM_RETRIES = 5

# AAC audio only, so it can go into an .m4a untouched. Prefers an audio-only
# stream, and falls back to a video that includes audio.
AUDIO_FORMAT = "bestaudio[acodec^=mp4a]/best[acodec^=mp4a]"


def download_audio_as_m4a(url: str, output_dir: str, filename: str) -> str:
    """Download the audio behind a URL as .m4a. Returns the final filepath."""
    # Work in a temporary folder so an interrupted download never leaves a partial
    # file in output_dir, where the next run would skip it as already downloaded.
    with tempfile.TemporaryDirectory() as tmp_dir:
        downloaded_filepath = _download_audio(url, tmp_dir)
        m4a_filepath = os.path.join(tmp_dir, "clean" + FILE_EXTENSION_M4A)
        _remux_to_clean_m4a(downloaded_filepath, m4a_filepath)
        return shutil.move(
            m4a_filepath, os.path.join(output_dir, filename + FILE_EXTENSION_M4A)
        )


def _download_audio(url: str, output_dir: str) -> str:
    """Download the best AAC audio available, exactly as the site serves it."""
    options = {
        "format": AUDIO_FORMAT,
        "outtmpl": os.path.join(output_dir.replace("%", "%%"), "download.%(ext)s"),
        "noplaylist": True,
        "retries": NUM_RETRIES,
        "fragment_retries": NUM_RETRIES,
        "fixup": "never",  # _remux_to_clean_m4a takes care of the container
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "quiet": True,
        "noprogress": True,
    }
    with YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=True)
    return info["requested_downloads"][0]["filepath"]


def _remux_to_clean_m4a(input_filepath: str, m4a_filepath: str) -> None:
    """Remux downloaded audio into a standard .m4a container.

    YouTube serves audio-only streams as fragmented DASH MP4 (a `sidx` index
    followed by many `moof`/`mdat` fragment pairs). Desktop software plays these
    files fine, but hardware decoders (DJ players such as Pioneer/AlphaTheta
    CDJ/XDJ, some car stereos) expect a standard progressive MP4 with a single
    `moov` index and reject the fragmented files with "unsupported file format"
    errors.

    Remuxing with ffmpeg (`-c copy`) rewrites only the container: the AAC audio
    stream is copied bit-for-bit, so the operation is lossless and takes well
    under a second per file. Mapping only the audio also drops any video.
    """
    subprocess.run(
        [
            # Bundled binary, so this works without a system-wide ffmpeg installation.
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-y",
            "-i",
            input_filepath,
            "-map",
            "0:a:0",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            m4a_filepath,
        ],
        check=True,
    )
