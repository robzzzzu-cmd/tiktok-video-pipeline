"""Video compositing module using yt-dlp partial downloads and ffmpeg compositing."""

from __future__ import annotations

import logging
import math
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import requests

from src.config import config

logger = logging.getLogger(__name__)


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escapes file paths for ffmpeg filter arguments (subtitles and fontsdir).

    Handles both POSIX and Windows path delimiters and colons.
    """
    posix_path = str(path.resolve()).replace("\\", "/")
    # Escape colons (e.g., C:/ -> C\:/)
    escaped = posix_path.replace(":", "\\:").replace("'", "\\'")
    return escaped


def has_audio_stream(video_path: Path) -> bool:
    """Checks whether the media file contains at least one audio stream."""
    if not shutil.which("ffprobe"):
        return True

    try:
        cmd = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index",
            "-of", "csv=p=0",
            str(video_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return bool(result.stdout.strip())
    except Exception:
        return True


def normalize_video_url(url: str) -> str:
    """Normalizes video URLs (e.g., Hugging Face blob -> resolve for direct streaming)."""
    clean_url = url.strip()
    if "huggingface.co" in clean_url and "/blob/" in clean_url:
        clean_url = clean_url.replace("/blob/", "/resolve/")
    return clean_url


def resolve_huggingface_video_url(url: str) -> str:
    """Validates a Hugging Face dataset video URL and auto-discovers updated video files if renamed/replaced.

    If the configured URL returns HTTP 404 (e.g., user uploaded a newer higher-quality video
    to the same Hugging Face dataset repo), queries the Hugging Face tree API to locate active
    video assets (.mp4/.mkv/.mov/.webm) in that dataset and returns a properly encoded resolve URL.
    """
    stream_url = normalize_video_url(url)
    hf_match = re.match(
        r"^https?://huggingface\.co/datasets/([^/]+/[^/]+)(?:/(?:resolve|blob)/([^/]+)/(.+))?/?$",
        stream_url,
    )
    if not hf_match:
        return stream_url

    repo_id = hf_match.group(1)
    branch = hf_match.group(2) or "main"
    file_part = hf_match.group(3)

    # If a specific file URL was provided, check if it is still reachable
    if file_part:
        try:
            head_resp = requests.head(stream_url, allow_redirects=False, timeout=10)
            if head_resp.status_code in (200, 301, 302, 307, 308):
                return stream_url
            logger.warning(
                "Configured Hugging Face video URL returned HTTP %d; auto-discovering active video in dataset '%s'...",
                head_resp.status_code,
                repo_id,
            )
        except Exception as e:
            logger.warning("HEAD check failed for Hugging Face URL (%s); trying dataset tree discovery...", e)

    # Auto-discover video files from the dataset repository tree
    api_url = f"https://huggingface.co/api/datasets/{repo_id}/tree/{branch}"
    try:
        resp = requests.get(api_url, timeout=12)
        if resp.status_code == 200:
            entries = resp.json()
            video_exts = (".mp4", ".mkv", ".mov", ".webm")
            video_files = [
                item["path"]
                for item in entries
                if item.get("type") == "file" and str(item.get("path", "")).lower().endswith(video_exts)
            ]
            if video_files:
                chosen_path = random.choice(video_files)
                encoded_path = quote(chosen_path, safe="/")
                resolved = f"https://huggingface.co/datasets/{repo_id}/resolve/{branch}/{encoded_path}"
                logger.info("Auto-discovered Hugging Face dataset video: %s", chosen_path)
                return resolved
    except Exception as e:
        logger.warning("Failed to query Hugging Face dataset tree '%s': %s", repo_id, e)

    return stream_url


def probe_video_duration(url_or_path: str) -> Optional[float]:
    """Probes the total duration in seconds of a remote video URL or local file."""
    # 1. Try ffprobe (fastest on remote files via HTTP Range)
    if shutil.which("ffprobe"):
        try:
            cmd = [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                url_or_path,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if res.returncode == 0 and res.stdout.strip():
                val = float(res.stdout.strip())
                if val > 1.0:
                    logger.info("ffprobe detected duration: %.2fs for %s", val, url_or_path[:80])
                    return val
        except Exception as e:
            logger.debug("ffprobe duration check failed: %s", e)

    # 2. Try yt-dlp metadata
    if shutil.which("yt-dlp"):
        try:
            cmd = ["yt-dlp", "--print", "duration", "--no-warnings", "--no-playlist", url_or_path]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            if res.returncode == 0 and res.stdout.strip():
                val = float(res.stdout.strip().split("\n")[0])
                if val > 1.0:
                    logger.info("yt-dlp detected duration: %.2fs for %s", val, url_or_path[:80])
                    return val
        except Exception as e:
            logger.debug("yt-dlp duration check failed: %s", e)

    return None


def extract_random_clip_from_url(
    url: str,
    target_duration: float,
    output_path: Path,
) -> bool:
    """Extracts a random section matching target_duration from a long video URL (e.g. Hugging Face).

    Uses fast remote HTTP range seeking with ffmpeg, falling back to yt-dlp download sections.
    """
    stream_url = resolve_huggingface_video_url(url)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Probe total duration or fallback to configured total seconds
    probed_duration = probe_video_duration(stream_url)
    total_seconds = probed_duration if (probed_duration and probed_duration > 30) else float(config.background_video_total_seconds)

    clip_duration = math.ceil(target_duration) + 3  # Add 3s safety buffer
    max_start = max(0, int(total_seconds - clip_duration - 15))
    start_sec = random.randint(10, max_start) if max_start > 15 else 0
    end_sec = int(start_sec + clip_duration)

    logger.info(
        "Extracting random section (%ds to %ds, duration %.1fs) from fallback URL: %s",
        start_sec,
        end_sec,
        target_duration,
        stream_url[:80],
    )

    temp_clip = output_path.parent / f"temp_remote_clip_{int(time.time())}_{random.randint(100, 999)}.mp4"
    if temp_clip.exists():
        temp_clip.unlink()

    # Strategy A: Fast remote HTTP Range seeking via ffmpeg
    if shutil.which("ffmpeg"):
        logger.info("Strategy A: Seeking remote stream with ffmpeg Range requests at offset %ds...", start_sec)
        cmd_ffmpeg = [
            "ffmpeg",
            "-y",
            "-ss", str(start_sec),
            "-i", stream_url,
            "-t", str(clip_duration),
            "-an",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "18",
            "-avoid_negative_ts", "make_zero",
            str(temp_clip),
        ]
        try:
            res = subprocess.run(cmd_ffmpeg, capture_output=True, text=True, timeout=150)
            if res.returncode == 0 and temp_clip.exists() and temp_clip.stat().st_size > 51200:
                if output_path.exists():
                    output_path.unlink()
                temp_clip.rename(output_path)
                logger.info("Successfully extracted random section using ffmpeg stream seeking: %s", output_path)
                return True
            logger.warning("ffmpeg stream seeking did not produce valid video: stderr: %s", res.stderr[-200:] if res.stderr else "N/A")
        except Exception as e:
            logger.warning("ffmpeg stream seeking failed: %s", e)
            if temp_clip.exists():
                temp_clip.unlink()

    # Strategy B: yt-dlp partial section download
    if shutil.which("yt-dlp"):
        logger.info("Strategy B: Downloading section %d-%ds using yt-dlp...", start_sec, end_sec)
        cmd_ytdlp = [
            "yt-dlp",
            "--download-sections", f"*{start_sec}-{end_sec}",
            "--force-keyframes-at-cuts",
            "-f", "best[ext=mp4]/best",
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--no-check-certificates",
            "--retries", "3",
            "--socket-timeout", "20",
            "-o", str(temp_clip),
            stream_url,
        ]
        try:
            res = subprocess.run(cmd_ytdlp, capture_output=True, text=True, timeout=120)
            if res.returncode == 0 and temp_clip.exists() and temp_clip.stat().st_size > 51200:
                if output_path.exists():
                    output_path.unlink()
                temp_clip.rename(output_path)
                logger.info("Successfully extracted random section using yt-dlp download-sections: %s", output_path)
                return True
            logger.warning("yt-dlp download-sections failed: stderr: %s", res.stderr[-200:] if res.stderr else "N/A")
        except Exception as e:
            logger.warning("yt-dlp download-sections failed: %s", e)
            if temp_clip.exists():
                temp_clip.unlink()

    # Strategy C: Download full video to local cache then slice locally
    cached_source = output_path.parent / "fallback_source_full.mp4"
    if not (cached_source.exists() and cached_source.stat().st_size > 1048576):
        logger.info("Strategy C: Downloading full fallback video for local slicing...")
        try:
            cmd_dl = [
                "yt-dlp",
                "-f", "best[ext=mp4]/best",
                "-o", str(cached_source),
                stream_url,
            ]
            subprocess.run(cmd_dl, check=True, capture_output=True, timeout=300)
        except Exception as e:
            logger.warning("Failed to download fallback full video: %s", e)

    if cached_source.exists() and cached_source.stat().st_size > 1048576 and shutil.which("ffmpeg"):
        logger.info("Slicing random section locally from cached fallback video...")
        local_duration = probe_video_duration(str(cached_source)) or total_seconds
        local_max_start = max(0, int(local_duration - clip_duration - 10))
        local_start = random.randint(10, local_max_start) if local_max_start > 15 else 0
        cmd_slice = [
            "ffmpeg",
            "-y",
            "-ss", str(local_start),
            "-i", str(cached_source),
            "-t", str(clip_duration),
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-c:a", "aac",
            str(temp_clip),
        ]
        try:
            subprocess.run(cmd_slice, check=True, capture_output=True)
            if temp_clip.exists() and temp_clip.stat().st_size > 51200:
                if output_path.exists():
                    output_path.unlink()
                temp_clip.rename(output_path)
                logger.info("Successfully sliced random section locally: %s", output_path)
                return True
        except Exception as e:
            logger.warning("Local slicing failed: %s", e)
            if temp_clip.exists():
                temp_clip.unlink()

    return False


def download_background_clip(
    target_duration: float,
    output_path: Path,
    bg_style: Optional[str] = None,
    max_retries: int = 3,
) -> Path:
    """Downloads a random segment matching target_duration from a gameplay/ASMR background video.

    Picks footage matching bg_style (minecraft, subway_surfers, gta, satisfying, beamng, or auto).
    Prioritizes BACKGROUND_VIDEO_FALLBACK_URL if provided, then queries YouTube preset pool,
    and falls back to dynamic procedural generation if all network sources are unavailable.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Check if user configured BACKGROUND_VIDEO_FALLBACK_URL (e.g. Hugging Face / direct stream)
    if config.background_video_fallback_url:
        logger.info(
            "BACKGROUND_VIDEO_FALLBACK_URL detected. Extracting random section matching %.1fs...",
            target_duration,
        )
        if extract_random_clip_from_url(config.background_video_fallback_url, target_duration, output_path):
            return output_path
        logger.warning("Fallback URL extraction failed. Trying YouTube extraction presets...")

    # 2. Select background visual style and candidate video URLs
    style_key = bg_style if (bg_style and bg_style != "auto") else config.bg_style
    if not style_key or style_key == "auto" or style_key not in config.background_video_presets:
        style_key = random.choice(list(config.background_video_presets.keys()))

    logger.info("Selected background footage style: '%s'", style_key)
    candidate_urls = list(config.background_video_presets.get(style_key, []))
    if config.background_video_url and config.background_video_url not in candidate_urls:
        candidate_urls.append(config.background_video_url)
    random.shuffle(candidate_urls)

    total_seconds = config.background_video_total_seconds
    max_start = max(10, int(total_seconds - target_duration - 30))

    # 3. Iterate through candidate URLs in the selected style
    for url_idx, video_url in enumerate(candidate_urls[:max_retries]):
        start_sec = random.randint(15, max_start)
        end_sec = int(start_sec + math.ceil(target_duration) + 3)

        logger.info(
            "Downloading '%s' section %d-%ds from %s (attempt %d/%d)...",
            style_key,
            start_sec,
            end_sec,
            video_url,
            url_idx + 1,
            max_retries,
        )

        temp_download = output_path.parent / f"raw_bg_{url_idx + 1}.mp4"
        if temp_download.exists():
            temp_download.unlink()

        cookies_arg = []
        if config.youtube_cookies:
            cookies_file = output_path.parent / "yt_cookies.txt"
            cookies_file.write_text(config.youtube_cookies, encoding="utf-8")
            cookies_arg = ["--cookies", str(cookies_file)]

        client_extractors = [
            "youtube:player_client=ios",
            "youtube:player_client=android",
            "youtube:player_client=mweb",
        ]
        extractor_choice = client_extractors[url_idx % len(client_extractors)]

        cmd = [
            "yt-dlp",
            "--download-sections", f"*{start_sec}-{end_sec}",
            "--force-keyframes-at-cuts",
            "--extractor-args", extractor_choice,
            "-f", "bv*[height<=1080]+ba/b[height<=1080]/best",
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--no-check-certificates",
            "--geo-bypass",
            "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "--retries", "3",
            "--socket-timeout", "20",
        ] + cookies_arg + [
            "-o", str(temp_download),
            video_url,
        ]

        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            if temp_download.exists() and temp_download.stat().st_size > 10240:
                if output_path.exists():
                    output_path.unlink()
                temp_download.rename(output_path)
                logger.info("Successfully downloaded YouTube background video segment: %s", output_path)
                return output_path
        except subprocess.CalledProcessError as e:
            logger.warning(
                "yt-dlp YouTube download failed for %s on attempt %d: %s | stderr: %s",
                video_url,
                url_idx + 1,
                e,
                e.stderr[-300:] if e.stderr else "N/A",
            )
            if temp_download.exists():
                temp_download.unlink()
            time.sleep(2)
        except Exception as e:
            logger.warning("yt-dlp YouTube unexpected error on attempt %d: %s", url_idx + 1, e)
            if temp_download.exists():
                temp_download.unlink()
            time.sleep(2)

    # 4. If YouTube was blocked and fallback URL wasn't tried yet:
    if config.background_video_fallback_url:
        logger.info("Retrying extraction from BACKGROUND_VIDEO_FALLBACK_URL...")
        if extract_random_clip_from_url(config.background_video_fallback_url, target_duration, output_path):
            return output_path

    # 5. If all downloads failed, generate an animated satisfying dynamic gradient video
    logger.warning("YouTube & fallback downloads blocked. Generating dynamic animated satisfying background.")
    return generate_procedural_background(target_duration, output_path)


def generate_procedural_background(duration: float, output_path: Path) -> Path:
    """Generates an animated, satisfying 1080x1920 dynamic spiral visual background using ffmpeg."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required but not installed.")

    logger.info("Creating animated satisfying spiral background with duration %.1fs...", duration)
    # Use ffmpeg's animated gradient filter with soothing ASMR ambient hum
    filter_graph = (
        f"gradients=s={config.video_width}x{config.video_height}:"
        f"type=spiral:speed=0.025:nb_colors=4:"
        f"c0=0x111e38:c1=0x1e3c72:c2=0x2a5298:c3=0x0f2027:r={config.video_fps}"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i", filter_graph,
        "-f", "lavfi",
        "-i", f"anoisesrc=d={duration + 2}:c=pink:r=44100:a=0.01",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-t", str(duration + 1),
        str(output_path),
    ]

    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError:
        # Fallback to standard color source if gradients filter not supported in this ffmpeg build
        logger.info("Gradients filter fallback to color source...")
        cmd_fallback = [
            "ffmpeg",
            "-y",
            "-f", "lavfi",
            "-i", f"color=c=0x162032:s={config.video_width}x{config.video_height}:d={duration + 2}:r={config.video_fps}",
            "-f", "lavfi",
            "-i", f"anullsrc=r=44100:cl=stereo:d={duration + 2}",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-t", str(duration + 1),
            str(output_path),
        ]
        subprocess.run(cmd_fallback, check=True, capture_output=True)

    return output_path


def download_background_music(
    music_url: Optional[str] = None,
    output_path: Optional[Path] = None,
    max_retries: int = 2,
) -> Path:
    """Provides quiet background music from bundled asset, custom web URL, or ambient generator.

    Ensures the pipeline always has a clean, quiet background music track.
    """
    if output_path is None:
        output_path = config.temp_dir / "background_music.mp3"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists() and output_path.stat().st_size > 10240:
        return output_path

    # Check if bundled music asset exists FIRST (100% reliable, zero network dependency)
    bundled_music = config.project_root / "assets" / "background_music.mp3"

    # If a custom non-default URL is passed, attempt downloading that custom track
    is_custom_url = (
        music_url
        and str(music_url).strip()
        and str(music_url).strip() != "https://www.tiktok.com/music/son-original-7306937893019274016"
        and not str(music_url).strip().startswith("https://www.tiktok.com/music/")
    )

    if is_custom_url and shutil.which("yt-dlp"):
        for attempt in range(1, max_retries + 1):
            logger.info("Downloading custom background music from %s (attempt %d/%d)...", music_url, attempt, max_retries)
            cmd = [
                "yt-dlp",
                "-x",
                "--audio-format", "mp3",
                "--no-playlist",
                "--no-check-certificates",
                "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "--socket-timeout", "15",
                "-o", str(output_path),
                str(music_url),
            ]
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if res.returncode == 0 and output_path.exists() and output_path.stat().st_size > 10240:
                    logger.info("Successfully downloaded custom background music: %s", output_path)
                    return output_path
                logger.warning("yt-dlp music download failed: %s", res.stderr[-200:] if res.stderr else "N/A")
            except Exception as e:
                logger.warning("Error downloading custom background music: %s", e)

    # Use bundled authentic TikTok piano music asset
    if bundled_music.exists() and bundled_music.stat().st_size > 10240:
        shutil.copy2(bundled_music, output_path)
        logger.info("Using bundled authentic background music asset from %s (%d bytes)", bundled_music, bundled_music.stat().st_size)
        return output_path

    # If download fails, generate soothing, quiet ambient background music using ffmpeg
    logger.info("Generating quiet ambient background music using ffmpeg synthesizer...")
    return generate_quiet_ambient_music(duration=180.0, output_path=output_path)


def generate_quiet_ambient_music(duration: float, output_path: Path) -> Path:
    """Generates a gentle, soothing ambient harmonic soundscape using ffmpeg."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required for ambient music generation.")

    codec = ["-c:a", "libmp3lame"] if output_path.suffix.lower() == ".mp3" else ["-c:a", "aac"]
    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i", f"sine=frequency=220:duration={duration + 10}",
        "-af", "volume=0.03",
        *codec,
        "-b:a", "128k",
        str(output_path),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except Exception:
        # Fallback to anullsrc silent audio if sine fails
        cmd_alt = [
            "ffmpeg",
            "-y",
            "-f", "lavfi",
            "-i", "anullsrc=r=44100:cl=stereo",
            "-t", str(duration + 10),
            *codec,
            str(output_path),
        ]
        subprocess.run(cmd_alt, check=True, capture_output=True)

    return output_path


def render_final_video(
    background_video: Path,
    voiceover_audio: Path,
    subtitles_ass: Path,
    output_video: Path,
    duration: float,
    background_music: Optional[Path] = None,
    reddit_card_image: Optional[Path] = None,
    reddit_card_duration: float = 3.6,
    output_width: Optional[int] = None,
    output_height: Optional[int] = None,
    max_duration_seconds: Optional[float] = None,
) -> Path:
    """Composites a vertical 9:16 or widescreen 16:9 video using ffmpeg.

    Applies:
    - Target crop & scale (default 1080x1920, or custom e.g. 1920x1080 for YouTube compilations)
    - Optional authentic Reddit Card graphic hook (fading out smoothly at title end)
    - Burn-in ASS dynamic subtitles centered in the middle of the screen
    - Optional gentle speed-fit if max_duration_seconds is set (guarantees YouTube Shorts <= 180s)
    - Mixes TTS voiceover as primary audio + optional quiet background music
    - Completely removes all sounds from the background video
    - Exports optimized fast-start H.264 MP4
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg executable not found in system PATH.")

    output_video.parent.mkdir(parents=True, exist_ok=True)
    if output_video.exists():
        output_video.unlink()

    target_w = output_width or config.video_width
    target_h = output_height or config.video_height

    # Prepare escaped subtitle and font paths
    escaped_subtitles = escape_ffmpeg_filter_path(subtitles_ass)
    escaped_fontsdir = escape_ffmpeg_filter_path(config.fonts_dir)

    input_args = [
        "-y",
        "-stream_loop", "-1",
        "-i", str(background_video),
        "-i", str(voiceover_audio),
    ]

    next_idx = 2
    card_idx = None
    if reddit_card_image and Path(reddit_card_image).exists():
        card_idx = next_idx
        input_args.extend(["-i", str(reddit_card_image)])
        next_idx += 1

    music_idx = None
    if background_music and Path(background_music).exists():
        music_idx = next_idx
        input_args.extend(["-stream_loop", "-1", "-i", str(background_music)])
        next_idx += 1

    # Compute optional gentle speed-up factor so YouTube Shorts never exceed 180s
    speed_factor = 1.0
    final_duration = float(duration)
    if max_duration_seconds and duration > max_duration_seconds:
        needed_speed = duration / max_duration_seconds
        if needed_speed <= 1.25:
            speed_factor = needed_speed
            final_duration = max_duration_seconds
            logger.info(
                "Applying gentle %.2fx speed-fit (%.1fs -> %.1fs) to stay within %.1fs Shorts limit.",
                speed_factor,
                duration,
                final_duration,
                max_duration_seconds,
            )
        else:
            # Cap tempo at 1.25x to keep voice natural and trim cleanly at max_duration_seconds
            speed_factor = 1.25
            final_duration = max_duration_seconds
            logger.warning(
                "Audio duration (%.1fs) significantly exceeds %.1fs limit; applying 1.25x tempo and capping at %.1fs.",
                duration,
                max_duration_seconds,
                max_duration_seconds,
            )

    # Base background scaling and cropping to target resolution
    base_bg = (
        f"[0:v]scale={target_w}:{target_h}:"
        f"force_original_aspect_ratio=increase,"
        f"crop={target_w}:{target_h}:"
        f"(in_w-{target_w})/2:(in_h-{target_h})/2,"
        f"fps={config.video_fps}"
    )

    # Video filter chain with optional Reddit Card overlay
    if card_idx is not None:
        card_dur = max(2.0, min(7.0, float(reddit_card_duration)))
        fade_d = 0.45
        fade_st = max(0.1, card_dur - fade_d)
        video_filter = (
            f"{base_bg}[bg];"
            f"[{card_idx}:v]format=rgba,fade=t=out:st={fade_st:.2f}:d={fade_d:.2f}:alpha=1[card_faded];"
            f"[bg][card_faded]overlay=0:0:enable='between(t,0,{card_dur:.2f})'[v_card];"
            f"[v_card]subtitles='{escaped_subtitles}':fontsdir='{escaped_fontsdir}'[v_pre]"
        )
    else:
        video_filter = (
            f"{base_bg}[bg];"
            f"[bg]subtitles='{escaped_subtitles}':fontsdir='{escaped_fontsdir}'[v_pre]"
        )

    if speed_factor > 1.001:
        video_filter = f"{video_filter};[v_pre]setpts=PTS/{speed_factor:.5f}[v]"
    else:
        video_filter = video_filter.replace("[v_pre]", "[v]")

    # Audio filter chain
    if music_idx is not None:
        voice_chain = f"[1:a]atempo={speed_factor:.5f},volume=1.0[voice]" if speed_factor > 1.001 else "[1:a]volume=1.0[voice]"
        audio_filter = (
            f"[{music_idx}:a]volume={config.bg_music_volume_db}[bg_music];"
            f"{voice_chain};"
            f"[voice][bg_music]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]"
        )
        filter_complex = f"{video_filter};{audio_filter}"
        map_args = ["-map", "[v]", "-map", "[a]"]
    elif speed_factor > 1.001:
        audio_filter = f"[1:a]atempo={speed_factor:.5f}[a]"
        filter_complex = f"{video_filter};{audio_filter}"
        map_args = ["-map", "[v]", "-map", "[a]"]
    else:
        filter_complex = video_filter
        map_args = ["-map", "[v]", "-map", "1:a"]

    cmd = ["ffmpeg"] + input_args + ["-filter_complex", filter_complex] + map_args

    cmd.extend([
        "-c:v", "libx264",
        "-profile:v", "high",
        "-level", "4.2",
        "-preset", "veryfast",
        "-crf", "19",
        "-maxrate", "6500k",
        "-bufsize", "13000k",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-ar", "44100",
        "-ac", "2",
        "-b:a", "192k",
        "-t", f"{final_duration:.3f}",
        "-movflags", "+faststart",
        str(output_video),
    ])

    logger.info("Executing ffmpeg compositing command...")
    start_time = time.time()

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        logger.error("ffmpeg stdout:\n%s", proc.stdout)
        logger.error("ffmpeg stderr:\n%s", proc.stderr)
        raise RuntimeError(f"ffmpeg video rendering failed with code {proc.returncode}")

    render_duration = time.time() - start_time
    file_size_mb = output_video.stat().st_size / (1024 * 1024)
    logger.info(
        "Successfully rendered final video in %.1fs: %s (%.2f MB)",
        render_duration,
        output_video,
        file_size_mb,
    )
    return output_video


def extract_video_frame(
    video_path: Path,
    output_image: Path,
    timestamp_sec: float = 0.4,
) -> bool:
    """Extracts a single clean frame from a rendered video for cover/thumbnail compositing."""
    if not shutil.which("ffmpeg") or not Path(video_path).exists():
        return False

    output_image.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss", f"{max(0.0, timestamp_sec):.2f}",
        "-i", str(video_path),
        "-frames:v", "1",
        str(output_image),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return res.returncode == 0 and output_image.exists() and output_image.stat().st_size > 1024
    except Exception as e:
        logger.warning("Failed to extract frame from %s: %s", video_path, e)
        return False


def render_image_clip(
    image_path: Path,
    output_video: Path,
    duration: float = 2.5,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """Renders a static image (e.g. chapter title card) into an H.264/AAC clip matching compilation specs."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg executable not found in system PATH.")

    output_video.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = max(0.2, duration - 0.35)
    cmd = [
        "ffmpeg",
        "-y",
        "-loop", "1",
        "-i", str(image_path),
        "-f", "lavfi",
        "-i", f"anullsrc=r=44100:cl=stereo:d={duration:.2f}",
        "-vf", f"scale={width}:{height},fps={config.video_fps},fade=t=in:st=0:d=0.30,fade=t=out:st={fade_out_start:.2f}:d=0.35",
        "-c:v", "libx264",
        "-profile:v", "high",
        "-level", "4.2",
        "-preset", "veryfast",
        "-crf", "19",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-ar", "44100",
        "-ac", "2",
        "-b:a", "192k",
        "-t", f"{duration:.3f}",
        "-movflags", "+faststart",
        str(output_video),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        logger.error("render_image_clip stderr:\n%s", proc.stderr[-500:] if proc.stderr else "")
        raise RuntimeError(f"ffmpeg chapter card clip failed with code {proc.returncode}")
    return output_video


def concat_video_segments(segment_paths: list[Path], output_video: Path) -> Path:
    """Concatenates uniform-spec H.264/AAC MP4 segments cleanly into a single fast-start MP4."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg executable not found in system PATH.")
    if not segment_paths:
        raise ValueError("No video segments provided for concatenation.")

    output_video.parent.mkdir(parents=True, exist_ok=True)
    if output_video.exists():
        output_video.unlink()

    concat_list = output_video.parent / f"concat_list_{int(time.time())}.txt"
    try:
        lines = []
        for seg in segment_paths:
            posix_seg = str(Path(seg).resolve()).replace("\\", "/").replace("'", "'\\''")
            lines.append(f"file '{posix_seg}'")
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

        # Stream-copy concat (instant, lossless because all segments share identical codec/fps/sample rate)
        cmd = [
            "ffmpeg",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c", "copy",
            "-movflags", "+faststart",
            str(output_video),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            logger.warning("Stream-copy concat failed (%s); falling back to re-encode concat...", proc.stderr[-200:] if proc.stderr else "")
            cmd_reencode = [
                "ffmpeg",
                "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_list),
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "20",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-ar", "44100",
                "-ac", "2",
                "-b:a", "192k",
                "-movflags", "+faststart",
                str(output_video),
            ]
            proc2 = subprocess.run(cmd_reencode, capture_output=True, text=True)
            if proc2.returncode != 0:
                raise RuntimeError(f"ffmpeg concat failed with code {proc2.returncode}: {proc2.stderr[-400:]}")
    finally:
        if concat_list.exists():
            concat_list.unlink(missing_ok=True)

    return output_video
