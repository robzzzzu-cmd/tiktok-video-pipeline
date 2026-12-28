"""Automated YouTube publishing module (YouTube Data API v3) for Shorts, long-form compilations, thumbnails, and comment polls."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.config import config
from src.engagement import build_comment_poll

logger = logging.getLogger(__name__)

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def has_youtube_credentials() -> bool:
    """Returns True if OAuth 2.0 client credentials and refresh token are configured."""
    return bool(
        config.youtube_client_id
        and config.youtube_client_id.strip()
        and config.youtube_client_secret
        and config.youtube_client_secret.strip()
        and config.youtube_refresh_token
        and config.youtube_refresh_token.strip()
    )


def format_chapter_timestamp(seconds: float) -> str:
    """Formats seconds into YouTube chapter timestamp ('MM:SS' or 'H:MM:SS')."""
    total_sec = max(0, int(round(seconds)))
    hours = total_sec // 3600
    minutes = (total_sec % 3600) // 60
    secs = total_sec % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def build_youtube_short_metadata(
    title: str,
    category: str = "aitah",
    subreddit: Optional[str] = None,
    hashtags: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Builds SEO-optimized YouTube Shorts title (<=100 chars), description, and tags."""
    tags_list = list(hashtags or config.youtube_hashtags)
    if "#Shorts" not in tags_list and "#shorts" not in [t.lower() for t in tags_list]:
        tags_list.insert(0, "#Shorts")

    clean_title = title.strip()
    for strip_tag in ("[Part 1]", "[Part 2]", "[part 1]", "[part 2]"):
        clean_title = clean_title.replace(strip_tag, "").strip()

    # YouTube titles have a strict 100-character maximum
    suffix = " #Shorts"
    if len(clean_title) + len(suffix) <= 100:
        yt_title = f"{clean_title}{suffix}"
    else:
        yt_title = clean_title[: 100 - len(suffix) - 3].rstrip() + "..." + suffix

    sub_label = subreddit or f"r/{category}"
    if not sub_label.startswith("r/"):
        sub_label = f"r/{sub_label}"

    tags_line = " ".join(tags_list)
    description = (
        f"{clean_title}\n\n"
        f"Full uncut story from {sub_label}! Who was in the wrong? Drop your vote in the comments below!\n\n"
        f"Subscribe for daily Reddit stories and weekly 30+ minute story compilations!\n\n"
        f"{tags_line}"
    )

    api_tags = [
        "Shorts",
        "reddit stories",
        "reddit readings",
        "storytime",
        "aitah",
        "reddit drama",
        category,
        sub_label.replace("r/", ""),
    ]
    # Deduplicate tags preserving order
    seen = set()
    clean_api_tags = []
    for t in api_tags:
        t_clean = str(t).strip()
        if t_clean and t_clean.lower() not in seen:
            seen.add(t_clean.lower())
            clean_api_tags.append(t_clean)

    return {
        "title": yt_title,
        "description": description,
        "tags": clean_api_tags,
        "category_id": "24",  # Entertainment
    }


def build_youtube_compilation_metadata(
    chapters: List[Dict[str, Any]],
    total_duration_seconds: float,
    compilation_number: int = 1,
) -> Dict[str, Any]:
    """Builds YouTube long-form compilation title, chapterized description, and tags."""
    total_minutes = max(1, int(round(total_duration_seconds / 60.0)))
    story_count = len(chapters)

    lead_title = (chapters[0].get("title", "Wild Reddit Stories") if chapters else "Wild Reddit Stories").strip()
    if len(lead_title) > 58:
        lead_title = lead_title[:55].rstrip() + "..."

    raw_title = f"{lead_title} | {total_minutes}+ Min Reddit Stories Compilation #{compilation_number}"
    if len(raw_title) > 100:
        raw_title = f"{story_count} Insane Reddit Stories ({total_minutes}+ Min Compilation #{compilation_number})"
    if len(raw_title) > 100:
        raw_title = raw_title[:97].rstrip() + "..."

    chapter_lines = []
    for idx, ch in enumerate(chapters, start=1):
        ts = format_chapter_timestamp(float(ch.get("start_seconds", 0.0)))
        ch_title = str(ch.get("title", f"Story {idx}")).strip()
        if len(ch_title) > 80:
            ch_title = ch_title[:77].rstrip() + "..."
        chapter_lines.append(f"{ts} Story {idx}: {ch_title}")

    chapters_block = "\n".join(chapter_lines)
    description = (
        f"Sit back and enjoy {story_count} of our wildest full Reddit stories in one {total_minutes}+ minute marathon!\n\n"
        f"Which story had the craziest twist? Vote in the comments with the chapter number!\n\n"
        f"Chapters:\n"
        f"{chapters_block}\n\n"
        f"Subscribe for daily Reddit Shorts and full-length story compilations!\n\n"
        f"#redditstories #redditcompilation #aitah #storytime #redditreadings"
    )

    api_tags = [
        "reddit stories",
        "reddit stories compilation",
        "reddit readings",
        "aitah compilation",
        "am i the asshole",
        "storytime compilation",
        "reddit drama",
        "long reddit stories",
        "reddit stories to fall asleep to",
    ]

    return {
        "title": raw_title,
        "description": description,
        "tags": api_tags,
        "category_id": "24",  # Entertainment
    }


def _build_youtube_client():
    """Creates an authenticated YouTube Data API v3 client using OAuth 2.0 refresh token."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as e:
        raise ImportError(
            "YouTube API libraries not installed. Install google-api-python-client, "
            "google-auth, and google-auth-oauthlib."
        ) from e

    creds = Credentials(
        token=None,
        refresh_token=config.youtube_refresh_token.strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=config.youtube_client_id.strip(),
        client_secret=config.youtube_client_secret.strip(),
        scopes=YOUTUBE_SCOPES,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def post_youtube_comment(youtube_client: Any, video_id: str, comment_text: str) -> Tuple[bool, Optional[str]]:
    """Posts a top-level comment (e.g. automatic poll) on a YouTube video."""
    try:
        body = {
            "snippet": {
                "videoId": video_id,
                "topLevelComment": {
                    "snippet": {
                        "textOriginal": comment_text,
                    }
                },
            }
        }
        resp = youtube_client.commentThreads().insert(part="snippet", body=body).execute()
        comment_id = resp.get("id")
        logger.info("Posted YouTube automatic poll comment (id=%s) on video %s.", comment_id, video_id)
        return True, comment_id
    except Exception as e:
        logger.warning("Could not post YouTube comment poll on %s (non-fatal): %s", video_id, e)
        return False, None


def set_youtube_thumbnail(youtube_client: Any, video_id: str, thumbnail_path: Path) -> bool:
    """Uploads a custom 1280x720 thumbnail to a YouTube video (non-fatal if channel unverified)."""
    if not thumbnail_path or not Path(thumbnail_path).exists():
        return False
    try:
        from googleapiclient.http import MediaFileUpload

        mime = "image/jpeg" if thumbnail_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        media = MediaFileUpload(str(thumbnail_path), mimetype=mime, resumable=False)
        youtube_client.thumbnails().set(videoId=video_id, media_body=media).execute()
        logger.info("Uploaded custom YouTube thumbnail '%s' to video %s.", thumbnail_path.name, video_id)
        return True
    except Exception as e:
        logger.warning("Custom YouTube thumbnail upload skipped/failed on %s (non-fatal): %s", video_id, e)
        return False


def upload_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: Optional[List[str]] = None,
    category_id: str = "24",
    privacy_status: Optional[str] = None,
    is_short: bool = True,
    thumbnail_path: Optional[Path] = None,
    story_category: str = "auto",
    post_comment_poll: Optional[bool] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Uploads a video (Short or long-form compilation) to YouTube via Data API v3."""
    privacy = (privacy_status or config.youtube_privacy_status or "public").strip().lower()
    if privacy not in ("public", "unlisted", "private"):
        privacy = "public"

    should_comment = config.auto_comment_poll if post_comment_poll is None else post_comment_poll
    poll_text = build_comment_poll(
        title=title,
        category=story_category,
        platform="youtube",
        part_num=0,
        is_compilation=not is_short,
    )

    if dry_run:
        logger.info("[DRY-RUN] Simulating YouTube %s upload for '%s'.", "Short" if is_short else "Compilation", video_path.name)
        return {
            "status": "simulated",
            "method": "dry_run",
            "is_short": is_short,
            "title": title,
            "video_path": str(video_path),
            "thumbnail_path": str(thumbnail_path) if thumbnail_path else None,
            "comment_poll": poll_text if should_comment else None,
            "privacy_status": privacy,
        }

    if not has_youtube_credentials():
        logger.warning(
            "YouTube credentials not configured (YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN). "
            "Skipping YouTube upload; rendered video saved at %s.",
            video_path,
        )
        return {
            "status": "unauthenticated",
            "method": "none",
            "reason": "no_credentials",
            "message": "Configure YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, and YOUTUBE_REFRESH_TOKEN to enable YouTube auto-publishing.",
            "video_path": str(video_path),
        }

    if not Path(video_path).exists():
        return {
            "status": "failed",
            "method": "youtube_api",
            "reason": "missing_file",
            "message": f"Video file not found: {video_path}",
            "video_path": str(video_path),
        }

    try:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload

        youtube = _build_youtube_client()

        body = {
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "tags": (tags or [])[:30],
                "categoryId": category_id,
            },
            "status": {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": False,
            },
        }

        media = MediaFileUpload(
            str(video_path),
            mimetype="video/mp4",
            chunksize=8 * 1024 * 1024,
            resumable=True,
        )

        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        logger.info(
            "Uploading YouTube %s '%s' (%.2f MB, privacy=%s)...",
            "Short" if is_short else "Compilation",
            title[:70],
            video_path.stat().st_size / (1024 * 1024),
            privacy,
        )

        response = None
        retries = 0
        while response is None:
            try:
                status_prog, response = request.next_chunk()
                if status_prog:
                    logger.info("YouTube upload progress: %d%%", int(status_prog.progress() * 100))
            except HttpError as e_http:
                if e_http.resp.status in (500, 502, 503, 504) and retries < 4:
                    retries += 1
                    wait_s = 2 ** retries
                    logger.warning("Transient YouTube HTTP %d; retrying in %ds...", e_http.resp.status, wait_s)
                    time.sleep(wait_s)
                    continue
                raise

        video_id = response.get("id")
        if not video_id:
            return {
                "status": "failed",
                "method": "youtube_api",
                "reason": "no_video_id",
                "message": f"Unexpected YouTube response: {response}",
                "video_path": str(video_path),
            }

        video_url = (
            f"https://www.youtube.com/shorts/{video_id}"
            if is_short
            else f"https://www.youtube.com/watch?v={video_id}"
        )
        logger.info("Successfully uploaded YouTube video: %s", video_url)

        # Optional custom thumbnail (primarily for long-form compilations)
        thumb_uploaded = False
        if thumbnail_path and not is_short:
            thumb_uploaded = set_youtube_thumbnail(youtube, video_id, thumbnail_path)

        # Optional automatic poll comment
        comment_posted = False
        comment_id = None
        if should_comment:
            # Brief pause so YouTube finishes initializing the comment thread endpoint
            time.sleep(3)
            comment_posted, comment_id = post_youtube_comment(youtube, video_id, poll_text)

        return {
            "status": "success",
            "method": "youtube_api",
            "is_short": is_short,
            "video_id": video_id,
            "video_url": video_url,
            "title": title[:100],
            "privacy_status": privacy,
            "thumbnail_uploaded": thumb_uploaded,
            "comment_poll_posted": comment_posted,
            "comment_id": comment_id,
            "video_path": str(video_path),
        }

    except Exception as e:
        logger.error("YouTube upload failed: %s", e)
        return {
            "status": "failed",
            "method": "youtube_api",
            "reason": "api_exception",
            "message": str(e),
            "video_path": str(video_path),
        }


def run_interactive_oauth_setup() -> None:
    """One-time local OAuth flow to obtain YOUTUBE_REFRESH_TOKEN for GitHub Secrets / .env."""
    if not (config.youtube_client_id and config.youtube_client_secret):
        print(
            "Error: Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET in your .env file first.\n"
            "Create a Desktop App OAuth 2.0 Client at https://console.cloud.google.com/apis/credentials\n"
            "and enable 'YouTube Data API v3'."
        )
        sys.exit(1)

    from google_auth_oauthlib.flow import InstalledAppFlow

    client_config = {
        "installed": {
            "client_id": config.youtube_client_id.strip(),
            "client_secret": config.youtube_client_secret.strip(),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }
    flow = InstalledAppFlow.from_client_config(client_config, scopes=YOUTUBE_SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    print("\n=== YouTube OAuth Setup Complete ===")
    print(f"YOUTUBE_REFRESH_TOKEN={creds.refresh_token}")
    print("\nAdd YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, and YOUTUBE_REFRESH_TOKEN to your .env / GitHub Secrets.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="YouTube Data API v3 OAuth helper")
    parser.add_argument("--auth", action="store_true", help="Run one-time browser OAuth to print YOUTUBE_REFRESH_TOKEN")
    args = parser.parse_args()
    if args.auth:
        run_interactive_oauth_setup()
    else:
        parser.print_help()
