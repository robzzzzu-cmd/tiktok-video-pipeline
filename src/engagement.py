"""Engagement utilities: category-aware automatic comment polls for TikTok & YouTube."""

from __future__ import annotations

from typing import Optional


CATEGORY_POLLS = {
    "aitah": (
        "📊 QUICK POLL — Who was in the wrong here?\n"
        "👍 Like = NTA (Not the asshole)\n"
        "💬 Reply = YTA (OP was wrong)\n"
        "Drop your verdict below! 👇"
    ),
    "love": (
        "📊 QUICK POLL — What would you have done?\n"
        "👍 Like = Walk away immediately\n"
        "💬 Reply = Hear them out first\n"
        "Vote in the replies! 👇"
    ),
    "revenge": (
        "📊 QUICK POLL — Deserved karma or too far?\n"
        "👍 Like = 100% deserved\n"
        "💬 Reply = Went too far\n"
        "Settle this below! 👇"
    ),
    "entitled": (
        "📊 QUICK POLL — How would you have handled this?\n"
        "👍 Like = Shut them down on the spot\n"
        "💬 Reply = Let it go to keep the peace\n"
        "Tell me below! 👇"
    ),
    "inheritance": (
        "📊 QUICK POLL — Who was in the right here?\n"
        "👍 Like = OP deserved to keep it\n"
        "💬 Reply = Should have split it with family\n"
        "Drop your take below! 👇"
    ),
    "confession": (
        "📊 QUICK POLL — Would you confess or keep the secret?\n"
        "👍 Like = Tell the truth\n"
        "💬 Reply = Take it to the grave\n"
        "Vote below! 👇"
    ),
}

DEFAULT_POLL = (
    "📊 QUICK POLL — Whose side are you on?\n"
    "👍 Like = OP was 100% right\n"
    "💬 Reply = OP was in the wrong\n"
    "Drop your verdict below! 👇"
)


def build_comment_poll(
    title: str = "",
    category: str = "auto",
    platform: str = "tiktok",
    part_num: int = 0,
    is_compilation: bool = False,
) -> str:
    """Builds an engaging interactive comment poll tailored to the story category & platform.

    Note: Neither TikTok nor YouTube provides a public API for native interactive poll widgets
    inside video comments, so this uses the high-engagement 'Like vs Reply' comment poll format
    that drives algorithmic comment & like velocity.
    """
    if is_compilation:
        return (
            "📊 QUICK POLL — Which story in this compilation had the craziest twist?\n"
            "💬 Drop the chapter number or timestamp below!\n"
            "👍 Like if you want more 30+ minute Reddit story marathons! 🍿"
        )

    cat_key = (category or "").strip().lower()
    if cat_key not in CATEGORY_POLLS:
        # Infer from title when category is 'auto'
        t_low = (title or "").lower()
        if any(w in t_low for w in ("aita", "asshole", "wibta")):
            cat_key = "aitah"
        elif any(w in t_low for w in ("husband", "wife", "boyfriend", "girlfriend", "fiancé", "wedding", "cheating")):
            cat_key = "love"
        elif any(w in t_low for w in ("karma", "revenge", "fired", "boss")):
            cat_key = "revenge"
        elif any(w in t_low for w in ("will", "inheritance", "estate", "house")):
            cat_key = "inheritance"
        elif any(w in t_low for w in ("secret", "confess", "never told", "dna")):
            cat_key = "confession"

    poll_body = CATEGORY_POLLS.get(cat_key, DEFAULT_POLL)

    if platform.lower() == "tiktok" and part_num == 1:
        return f"👉 Part 2 is ALREADY posted on my profile!\n\n{poll_body}"

    return poll_body
