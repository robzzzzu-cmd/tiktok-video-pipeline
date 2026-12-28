"""Configuration management for the TikTok video pipeline."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from dotenv import load_dotenv

# Load .env if present
load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class PipelineConfig(BaseModel):
    """Pipeline configuration parameters loaded from environment or defaults."""

    # Paths
    project_root: Path = Field(default=PROJECT_ROOT)
    output_dir: Path = Field(default=PROJECT_ROOT / "output")
    data_dir: Path = Field(default=PROJECT_ROOT / "data")
    fonts_dir: Path = Field(default=PROJECT_ROOT / "fonts")
    temp_dir: Path = Field(default=PROJECT_ROOT / "temp")
    youtube_catalog_path: Path = Field(
        default_factory=lambda: Path(
            os.getenv("YOUTUBE_CATALOG_PATH", str(PROJECT_ROOT / "data" / "youtube_catalog.json"))
        )
    )

    # API Keys & Secrets
    gemini_api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY")
    )
    reddit_client_id: Optional[str] = Field(
        default_factory=lambda: os.getenv("REDDIT_CLIENT_ID")
    )
    reddit_client_secret: Optional[str] = Field(
        default_factory=lambda: os.getenv("REDDIT_CLIENT_SECRET")
    )
    reddit_user_agent: str = Field(
        default_factory=lambda: os.getenv(
            "REDDIT_USER_AGENT", "Mozilla/5.0 (compatible; TikTokStoryBot/1.0)"
        )
    )

    # TikTok Credentials
    tiktok_access_token: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_ACCESS_TOKEN")
    )
    tiktok_client_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_CLIENT_KEY")
    )
    tiktok_client_secret: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_CLIENT_SECRET")
    )
    tiktok_refresh_token: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_REFRESH_TOKEN")
    )
    tiktok_session_id: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_SESSION_ID")
    )
    tiktok_cookies: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_COOKIES")
    )
    tiktok_privacy_level: str = Field(
        default_factory=lambda: os.getenv("TIKTOK_PRIVACY_LEVEL", "PUBLIC_TO_EVERYONE")  # 'PUBLIC_TO_EVERYONE' (Fully hands-free) or 'SELF_ONLY'
    )
    fail_on_upload_error: bool = Field(
        default_factory=lambda: os.getenv("FAIL_ON_UPLOAD_ERROR", "false").lower() in ("true", "1", "yes")
    )
    tiktok_proxy_server: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_PROXY_SERVER") or os.getenv("PROXY_SERVER")
    )
    tiktok_proxy_username: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_PROXY_USERNAME") or os.getenv("PROXY_USERNAME")
    )
    tiktok_proxy_password: Optional[str] = Field(
        default_factory=lambda: os.getenv("TIKTOK_PROXY_PASSWORD") or os.getenv("PROXY_PASSWORD")
    )
    tiktok_upload_profile_cover: bool = Field(
        default_factory=lambda: os.getenv("TIKTOK_UPLOAD_PROFILE_COVER", "true").lower() in ("true", "1", "yes")
    )
    auto_comment_poll: bool = Field(
        default_factory=lambda: os.getenv("AUTO_COMMENT_POLL", "true").lower() in ("true", "1", "yes")
    )

    # YouTube Publishing & Long-Form Compilation Settings
    youtube_enabled: bool = Field(
        default_factory=lambda: os.getenv("YOUTUBE_ENABLED", "true").lower() in ("true", "1", "yes")
    )
    youtube_client_id: Optional[str] = Field(
        default_factory=lambda: os.getenv("YOUTUBE_CLIENT_ID")
    )
    youtube_client_secret: Optional[str] = Field(
        default_factory=lambda: os.getenv("YOUTUBE_CLIENT_SECRET")
    )
    youtube_refresh_token: Optional[str] = Field(
        default_factory=lambda: os.getenv("YOUTUBE_REFRESH_TOKEN")
    )
    youtube_privacy_status: str = Field(
        default_factory=lambda: os.getenv("YOUTUBE_PRIVACY_STATUS", "public")  # 'public', 'unlisted', or 'private'
    )
    youtube_short_max_seconds: float = Field(
        default_factory=lambda: float(os.getenv("YOUTUBE_SHORT_MAX_SECONDS", "178.0"))
    )
    yt_compilation_min_seconds: int = Field(
        default_factory=lambda: int(os.getenv("YT_COMPILATION_MIN_SECONDS", "1800"))  # 30 minutes
    )
    yt_compilation_width: int = 1920
    yt_compilation_height: int = 1080
    youtube_hashtags: List[str] = Field(
        default_factory=lambda: [
            "#Shorts",
            "#redditstories",
            "#storytime",
            "#aitah",
            "#redditreadings",
        ]
    )

    # YouTube Background Video & Footage Library
    bg_style: str = Field(
        default_factory=lambda: os.getenv("BG_STYLE", "auto")  # 'auto', 'minecraft', 'subway_surfers', 'gta', 'satisfying', 'beamng'
    )
    background_video_url: str = Field(
        default_factory=lambda: os.getenv(
            "BACKGROUND_VIDEO_URL", "https://www.youtube.com/watch?v=9or33zyZJgM"
        )
    )
    background_video_total_seconds: int = Field(
        default_factory=lambda: int(os.getenv("BACKGROUND_VIDEO_TOTAL_SECONDS", "3600"))
    )
    background_video_presets: dict = Field(
        default_factory=lambda: {
            "minecraft": [
                "https://www.youtube.com/watch?v=9or33zyZJgM",
                "https://www.youtube.com/watch?v=intRX7BRGa0",
                "https://www.youtube.com/watch?v=n_Dv4JMiwK8",
            ],
            "subway_surfers": [
                "https://www.youtube.com/watch?v=tPEE9ZW8OP0",
                "https://www.youtube.com/watch?v=zZ7AimPACzc",
                "https://www.youtube.com/watch?v=0k5kPuhzE84",
            ],
            "gta": [
                "https://www.youtube.com/watch?v=9PqN5qH80h0",
                "https://www.youtube.com/watch?v=k5q4J6gVf_I",
                "https://www.youtube.com/watch?v=U0k9z_sU_eU",
            ],
            "satisfying": [
                "https://www.youtube.com/watch?v=nE5f_8W7k9s",
                "https://www.youtube.com/watch?v=VF7b4Q7_7i4",
                "https://www.youtube.com/watch?v=8mG5Q3m3dF8",
            ],
            "beamng": [
                "https://www.youtube.com/watch?v=p4v3H1mB9nE",
                "https://www.youtube.com/watch?v=9or33zyZJgM",
            ],
        }
    )
    youtube_cookies: Optional[str] = Field(
        default_factory=lambda: os.getenv("YOUTUBE_COOKIES")
    )
    background_video_fallback_url: Optional[str] = Field(
        default_factory=lambda: os.getenv("BACKGROUND_VIDEO_FALLBACK_URL")
    )
    background_music_url: str = Field(
        default_factory=lambda: (
            os.getenv("BACKGROUND_MUSIC_URL")
            if os.getenv("BACKGROUND_MUSIC_URL") and os.getenv("BACKGROUND_MUSIC_URL").strip()
            else "https://www.tiktok.com/music/son-original-7306937893019274016"
        )
    )
    include_background_music: bool = Field(
        default_factory=lambda: os.getenv("INCLUDE_BACKGROUND_MUSIC", "false").lower() in ("true", "1", "yes")
    )
    bg_music_volume_db: str = Field(
        default_factory=lambda: os.getenv("BG_MUSIC_VOLUME_DB") or "-17dB"
    )

    # Story & Voice Settings
    video_length: str = Field(
        default_factory=lambda: os.getenv("VIDEO_LENGTH", "multipart")  # 'multipart' (Part 1 & Part 2 >=75s each, full <=3m for YT Shorts), 'short' (~70-85s), or 'full' (~2-2.5m)
    )
    min_part_words: int = Field(
        default_factory=lambda: int(os.getenv("MIN_PART_WORDS", "300"))  # Part 1 target word floor (>=75s @ ~240 WPM / +24% rate)
    )
    tiktok_handle: str = Field(
        default_factory=lambda: os.getenv("TIKTOK_HANDLE", "1jevan1")
    )
    story_source: str = Field(
        default_factory=lambda: os.getenv("STORY_SOURCE", "auto")  # 'auto', 'reddit', 'gemini'
    )
    story_category: str = Field(
        default_factory=lambda: os.getenv("STORY_CATEGORY", "auto")  # 'auto', 'aitah', 'love', 'revenge', 'entitled', 'inheritance', 'confession'
    )
    subreddits: List[str] = Field(
        default_factory=lambda: [
            "AITAH",
            "relationship_advice",
            "TrueOffMyChest",
            "pettyrevenge",
            "confession",
            "EntitledPeople",
            "familydrama",
            "tifu",
            "offmychest",
            "MaliciousCompliance",
            "AmItheAsshole",
        ]
    )
    category_colors: dict = Field(
        default_factory=lambda: {
            "aitah": "&H0000FFFF&",          # High-contrast TikTok Yellow
            "love": "&H0020A5FF&",           # Amber Coral
            "revenge": "&H0032CD32&",        # Lime Green
            "entitled": "&H00008CFF&",       # Dark Orange
            "inheritance": "&H0000D7FF&",    # Gold
            "confession": "&H00D020FF&",     # Magenta
        }
    )
    target_words_min: int = Field(
        default_factory=lambda: int(
            os.getenv(
                "TARGET_WORDS_MIN",
                "600" if os.getenv("VIDEO_LENGTH", "multipart") in ("multipart", "multi_part", "two_part", "twopart")
                else ("275" if os.getenv("VIDEO_LENGTH") == "short" else "500")
            )
        )
    )
    target_words_max: int = Field(
        default_factory=lambda: int(
            os.getenv(
                "TARGET_WORDS_MAX",
                "710" if os.getenv("VIDEO_LENGTH", "multipart") in ("multipart", "multi_part", "two_part", "twopart")
                else ("340" if os.getenv("VIDEO_LENGTH") == "short" else "600")
            )
        )
    )

    # Voice Profiles
    voice_male_primary: str = "en-US-ChristopherNeural"
    voice_male_fallback: str = "en-US-GuyNeural"
    voice_female_primary: str = "en-US-JennyNeural"
    voice_female_fallback: str = "en-US-AriaNeural"
    tts_rate: str = Field(
        default_factory=lambda: os.getenv("TTS_RATE", "+24%")
    )

    # Subtitle Styles (ASS)
    font_name: str = "Montserrat ExtraBold"
    font_size: int = 76
    subtitle_alignment: int = 5                # 5 = Middle-Center (dead center of the screen)
    subtitle_margin_v: int = 0                 # 0 offset from middle
    primary_color_ass: str = "&H00FFFFFF&"     # White (AABBGGRR)
    outline_color_ass: str = "&H00000000&"     # Black
    highlight_color_ass: str = "&H0000FFFF&"   # Bright Yellow (BB=00, GG=FF, RR=FF)
    outline_width: int = 5
    shadow_depth: int = 2

    # Video Compositing
    video_width: int = 1080
    video_height: int = 1920
    video_fps: int = 30
    bg_audio_volume_db: str = "-22dB"

    # Publishing Metadata
    hashtags: List[str] = Field(
        default_factory=lambda: [
            "#redditstories",
            "#storytime",
            "#redditreadings",
            "#askreddit",
            "#aitah",
            "#viral",
            "#fyp",
        ]
    )

    model_config = ConfigDict(arbitrary_types_allowed=True)


# Global default configuration instance
config = PipelineConfig()
