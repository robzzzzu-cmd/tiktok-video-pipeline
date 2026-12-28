"""Unit tests for comment polls, YouTube Shorts metadata, and 30-min compilation catalog."""

from pathlib import Path
import sys

from src.engagement import build_comment_poll
from src.subtitles import generate_ass_subtitles
from src.tiktok_uploader import publish_to_tiktok
from src.tts_engine import WordTiming
from src.youtube_compilation import (
    get_uncompiled_duration,
    get_uncompiled_shorts,
    load_catalog,
    record_uploaded_short,
    save_catalog,
    should_trigger_compilation,
)
from src.youtube_uploader import (
    build_youtube_compilation_metadata,
    build_youtube_short_metadata,
    format_chapter_timestamp,
    upload_to_youtube,
)


def test_build_comment_poll_categories_and_platforms():
    p1 = build_comment_poll(
        title="AITA for canceling my sister's wedding?",
        category="aitah",
        platform="tiktok",
        part_num=1,
    )
    assert "Part 2 is ALREADY posted" in p1
    assert "NTA" in p1 and "YTA" in p1

    p2 = build_comment_poll(
        title="AITA for canceling my sister's wedding?",
        category="aitah",
        platform="tiktok",
        part_num=2,
    )
    assert "Part 2 is ALREADY posted" not in p2
    assert "POLL" in p2

    yt_revenge = build_comment_poll(
        title="Boss tried to steal my commission",
        category="revenge",
        platform="youtube",
        part_num=0,
    )
    assert "karma" in yt_revenge.lower() or "deserved" in yt_revenge.lower()

    yt_comp = build_comment_poll(platform="youtube", is_compilation=True)
    assert "compilation" in yt_comp.lower()
    assert "timestamp" in yt_comp.lower()


def test_format_chapter_timestamp():
    assert format_chapter_timestamp(0) == "00:00"
    assert format_chapter_timestamp(165) == "02:45"
    assert format_chapter_timestamp(1805) == "30:05"
    assert format_chapter_timestamp(3661) == "1:01:01"


def test_build_youtube_short_metadata():
    meta = build_youtube_short_metadata(
        title="Am I the asshole for walking out of my sister's wedding? [Part 1]",
        category="aitah",
        subreddit="AITAH",
    )
    assert len(meta["title"]) <= 100
    assert "#Shorts" in meta["title"]
    assert "[Part 1]" not in meta["title"]
    assert "#Shorts" in meta["description"]
    assert "r/AITAH" in meta["description"]
    assert "Shorts" in meta["tags"]

    # Very long title still respects 100-char YouTube limit
    long_meta = build_youtube_short_metadata(title="A" * 140, category="love")
    assert len(long_meta["title"]) <= 100
    assert long_meta["title"].endswith("#Shorts")


def test_build_youtube_compilation_metadata():
    chapters = [
        {"title": "My neighbor tore down my fence so I called a surveyor", "start_seconds": 0.0},
        {"title": "My boss stole my bonus so I triggered an audit", "start_seconds": 172.0},
        {"title": "My sister demanded my inheritance", "start_seconds": 350.0},
    ]
    meta = build_youtube_compilation_metadata(
        chapters=chapters,
        total_duration_seconds=1890.0,
        compilation_number=2,
    )
    assert len(meta["title"]) <= 100
    assert "00:00 Story 1:" in meta["description"]
    assert "02:52 Story 2:" in meta["description"]
    assert "05:50 Story 3:" in meta["description"]
    assert "32+ minute" in meta["description"]


def test_youtube_upload_dry_run_and_unauthenticated(tmp_path: Path, monkeypatch):
    dummy_video = tmp_path / "short.mp4"
    dummy_video.write_bytes(b"mp4data")

    dry = upload_to_youtube(
        video_path=dummy_video,
        title="Wild story #Shorts",
        description="Full story",
        is_short=True,
        story_category="aitah",
        dry_run=True,
    )
    assert dry["status"] == "simulated"
    assert dry["is_short"] is True
    assert dry["comment_poll"] is not None

    from src.config import config

    monkeypatch.setattr(config, "youtube_client_id", None)
    monkeypatch.setattr(config, "youtube_client_secret", None)
    monkeypatch.setattr(config, "youtube_refresh_token", None)
    unauth = upload_to_youtube(
        video_path=dummy_video,
        title="Wild story #Shorts",
        description="Full story",
        is_short=True,
        dry_run=False,
    )
    assert unauth["status"] == "unauthenticated"
    assert unauth["reason"] == "no_credentials"


def test_youtube_catalog_30min_trigger_and_dedup(tmp_path: Path):
    catalog_file = tmp_path / "youtube_catalog.json"
    cat = load_catalog(catalog_file)
    assert get_uncompiled_shorts(cat) == []
    assert get_uncompiled_duration(cat) == 0.0
    assert should_trigger_compilation(cat, min_seconds=1800) is False

    # Record 10 Shorts of 160s each = 1600s (< 1800s)
    for i in range(10):
        record_uploaded_short(
            story_id=f"run_{i}",
            title=f"Dramatic Reddit Story Number {i}",
            body="Full dramatic story body text here.",
            category="aitah",
            subreddit="AITAH",
            narrator_gender="female" if i % 2 == 0 else "male",
            duration_seconds=160.0,
            youtube_video_id=f"yt_id_{i}",
            youtube_url=f"https://www.youtube.com/shorts/yt_id_{i}",
            catalog_path=catalog_file,
        )

    # Duplicate recording should be ignored
    record_uploaded_short(
        story_id="run_0",
        title="Dramatic Reddit Story Number 0",
        body="Duplicate.",
        category="aitah",
        subreddit="AITAH",
        narrator_gender="female",
        duration_seconds=160.0,
        youtube_video_id="yt_id_0",
        catalog_path=catalog_file,
    )

    cat = load_catalog(catalog_file)
    assert len(get_uncompiled_shorts(cat)) == 10
    assert get_uncompiled_duration(cat) == 1600.0
    assert should_trigger_compilation(cat, min_seconds=1800) is False

    # Add 2 more Shorts (160s each -> total 1920s = 32 mins >= 30 mins!)
    for i in range(10, 12):
        record_uploaded_short(
            story_id=f"run_{i}",
            title=f"Dramatic Reddit Story Number {i}",
            body="More dramatic story text.",
            category="revenge",
            subreddit="pettyrevenge",
            narrator_gender="male",
            duration_seconds=160.0,
            youtube_video_id=f"yt_id_{i}",
            catalog_path=catalog_file,
        )

    cat = load_catalog(catalog_file)
    assert len(get_uncompiled_shorts(cat)) == 12
    assert get_uncompiled_duration(cat) == 1920.0
    assert should_trigger_compilation(cat, min_seconds=1800) is True

    # Simulate marking compiled -> uncompiled queue resets to 0
    for s in cat["shorts"]:
        s["compiled_into"] = "comp_video_999"
    save_catalog(cat, catalog_file)

    cat_after = load_catalog(catalog_file)
    assert len(get_uncompiled_shorts(cat_after)) == 0
    assert should_trigger_compilation(cat_after, min_seconds=1800) is False


def test_tiktok_dry_run_includes_profile_cover_and_poll(tmp_path: Path):
    dummy_vid = tmp_path / "part1.mp4"
    dummy_vid.write_bytes(b"video")
    dummy_cover = tmp_path / "cover_part1.png"
    dummy_cover.write_bytes(b"png")

    res = publish_to_tiktok(
        video_path=dummy_vid,
        title="My crazy neighbor [Part 1]",
        dry_run=True,
        cover_path=dummy_cover,
        category="entitled",
        part_num=1,
    )
    assert res["status"] == "simulated"
    assert res["cover_path"] == str(dummy_cover)
    assert "Part 2 is ALREADY posted" in res["comment_poll"]


def test_generate_ass_subtitles_widescreen(tmp_path: Path):
    timings = [
        WordTiming(word="STORY", start=0.0, end=0.5),
        WordTiming(word="TIME", start=0.5, end=1.0),
    ]
    out_ass = tmp_path / "wide.ass"
    generate_ass_subtitles(
        word_timings=timings,
        output_ass_path=out_ass,
        play_res_x=1920,
        play_res_y=1080,
        show_header_badge=False,
    )
    content = out_ass.read_text(encoding="utf-8")
    assert "PlayResX: 1920" in content
    assert "PlayResY: 1080" in content


def test_main_cli_new_flags(monkeypatch):
    from src.main import parse_arguments

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "--skip-youtube",
            "--no-profile-cover",
            "--no-comment-poll",
            "--yt-compilation-minutes",
            "35",
            "--force-compilation",
            "--compile-only",
        ],
    )
    args = parse_arguments()
    assert args.skip_youtube is True
    assert args.no_profile_cover is True
    assert args.no_comment_poll is True
    assert args.yt_compilation_minutes == 35
    assert args.force_compilation is True
    assert args.compile_only is True
