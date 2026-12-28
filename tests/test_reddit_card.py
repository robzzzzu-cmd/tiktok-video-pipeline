"""Unit tests for the Dark-Mode Reddit Card generator."""

from pathlib import Path
from PIL import Image

from src.reddit_card import (
    generate_chapter_card,
    generate_reddit_card,
    generate_tiktok_profile_cover,
    generate_youtube_thumbnail,
    _wrap_text,
    _load_font,
)


def test_wrap_text():
    font = _load_font(None, 30)
    text = "AITA for telling my mother in law that she cannot move into our new house?"
    lines = _wrap_text(text, font, max_width=500)
    assert len(lines) >= 2
    reconstructed = " ".join(lines)
    assert "mother in law" in reconstructed


def test_generate_reddit_card_part1(tmp_path: Path):
    out = tmp_path / "test_card_p1.png"
    res = generate_reddit_card(
        title="AITA for canceling my sister's wedding venue after what she did?",
        subreddit="r/AITAH",
        part_num=1,
        category="aitah",
        output_path=out,
        tiktok_handle="1jevan1",
    )
    assert res.exists()
    assert res.stat().st_size > 15000  # High-res 2x supersampled PNG with badges & Snoo

    with Image.open(res) as img:
        assert img.size == (1080, 1920)
        assert img.mode == "RGBA"
        # Card should occupy the center-upper focal region with non-transparent pixels
        bbox = img.getbbox()
        assert bbox is not None
        card_width = bbox[2] - bbox[0]
        assert card_width >= 960


def test_generate_reddit_card_part2(tmp_path: Path):
    out = tmp_path / "test_card_p2.png"
    res = generate_reddit_card(
        title="My Sister's Wedding Drama [Part 2]",
        subreddit="r/relationship_advice",
        part_num=2,
        category="confession",
        output_path=out,
        tiktok_handle="1jevan1",
    )
    assert res.exists()
    with Image.open(res) as img:
        assert img.size == (1080, 1920)
        assert img.mode == "RGBA"


def test_generate_reddit_card_widescreen(tmp_path: Path):
    out = tmp_path / "test_card_16x9.png"
    res = generate_reddit_card(
        title="AITA for walking out of my sister's wedding after seeing the seating chart?",
        subreddit="r/AITAH",
        part_num=0,
        category="aitah",
        output_path=out,
        canvas_size=(1920, 1080),
        tiktok_handle="1jevan1",
    )
    assert res.exists()
    with Image.open(res) as img:
        assert img.size == (1920, 1080)
        assert img.mode == "RGBA"
        bbox = img.getbbox()
        assert bbox is not None
        assert (bbox[2] - bbox[0]) >= 1200


def test_generate_tiktok_profile_cover_parts(tmp_path: Path):
    for part_num in (1, 2):
        out = tmp_path / f"cover_part{part_num}.png"
        res = generate_tiktok_profile_cover(
            title="Babysitting my own daughter?",
            part_num=part_num,
            subreddit="r/familydrama",
            category="aitah",
            output_path=out,
            tiktok_handle="1jevan1",
        )
        assert res.exists()
        assert res.stat().st_size > 20000
        with Image.open(res) as img:
            assert img.size == (1080, 1920)


def test_generate_chapter_card_and_youtube_thumbnail(tmp_path: Path):
    chap = tmp_path / "chapter_1.png"
    generate_chapter_card(
        story_index=1,
        total_stories=12,
        title="My roommate stole my car while I was on vacation",
        subreddit="r/EntitledPeople",
        output_path=chap,
    )
    assert chap.exists()
    with Image.open(chap) as img:
        assert img.size == (1920, 1080)

    thumb = tmp_path / "yt_thumb.jpg"
    generate_youtube_thumbnail(
        lead_title="My roommate stole my car while I was on vacation",
        story_count=12,
        total_minutes=32,
        subreddit="r/EntitledPeople",
        output_path=thumb,
        tiktok_handle="1jevan1",
    )
    assert thumb.exists()
    with Image.open(thumb) as img:
        assert img.size == (1280, 720)

