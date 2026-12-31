"""Module for handling youtube download"""
from yt_dlp.utils import DownloadError

from src.audio_download import download_audio_as_m4a


class BotDetectionError(Exception):
    """YouTube asked to confirm we're not a bot. Usually temporary, so callers
    retry these after a pause."""


def get_audio_from_youtube(youtube_url: str, output_dir: str, filename: str) -> str:
    """Download a video's audio from YouTube as .m4a. Returns the final filepath."""
    print(f"\nDownloading '{filename}' from YouTube")
    try:
        return download_audio_as_m4a(youtube_url, output_dir, filename)
    except DownloadError as error:
        # yt-dlp has no dedicated exception for this, only YouTube's own message:
        # "Sign in to confirm you're not a bot".
        if "not a bot" in str(error):
            raise BotDetectionError(str(error)) from error
        raise
