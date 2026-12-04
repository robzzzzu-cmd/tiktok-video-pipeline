"""Unit tests for story generation, text cleaning, and gender detection."""

from src.story_generator import (
    clean_text_for_narration,
    detect_narrator_gender,
    trim_to_target_words,
    get_curated_fallback_story,
)


def test_clean_text_markdown_and_links():
    raw = "Check [this link](https://reddit.com) for context. **Bold** and *italic* text."
    cleaned = clean_text_for_narration(raw)
    assert "https://reddit.com" not in cleaned
    assert "this link" in cleaned
    assert "**" not in cleaned
    assert "*" not in cleaned


def test_clean_text_acronym_expansions():
    raw = "AITA for telling my MIL that my SIL and BF are not invited? WIBTA if I left?"
    cleaned = clean_text_for_narration(raw)
    assert "Am I the asshole" in cleaned
    assert "mother-in-law" in cleaned
    assert "sister-in-law" in cleaned
    assert "boyfriend" in cleaned
    assert "Would I be the asshole" in cleaned


def test_clean_text_strips_edits():
    raw = "This is my initial post.\n\nEdit: Thanks for the gold! More info here.\nUpdate: We broke up."
    cleaned = clean_text_for_narration(raw)
    assert "initial post" in cleaned
    assert "Thanks for the gold" not in cleaned
    assert "We broke up" not in cleaned


def test_detect_narrator_gender_explicit_tags():
    assert detect_narrator_gender("I (24F) have a sister who hates me.", "AITA?") == "female"
    assert detect_narrator_gender("I (28M) decided to move out last night.", "AITA?") == "male"
    assert detect_narrator_gender("Me [22f] and my friend [23m] went out.", "Story") == "female"
    assert detect_narrator_gender("I am a 30 year old man with two dogs.", "Help") == "male"
    assert detect_narrator_gender("I am a 25 year old woman with an issue.", "Advice") == "female"


def test_detect_narrator_gender_relationship_inference():
    assert detect_narrator_gender("My husband told me he doesn't want to go.", "") == "female"
    assert detect_narrator_gender("My wife left for a business trip.", "") == "male"


def test_trim_to_target_words():
    words = [f"word{i}" for i in range(100)]
    text = " ".join(words) + ". Extra sentence here."
    trimmed = trim_to_target_words(text, min_words=20, max_words=50)
    assert len(trimmed.split()) <= 55


def test_curated_fallback_stories():
    story_f = get_curated_fallback_story("female", category="inheritance")
    assert story_f.narrator_gender == "female"
    assert story_f.word_count > 150
    assert story_f.title != ""

    story_m = get_curated_fallback_story("male", category="love")
    assert story_m.narrator_gender == "male"
    assert story_m.word_count > 150
    assert story_m.title != ""


def test_story_categories_drama_focus():
    from src.story_generator import STORY_CATEGORIES
    expected = {"aitah", "love", "revenge", "entitled", "inheritance", "confession"}
    assert set(STORY_CATEGORIES.keys()) == expected


def test_curated_fallback_all_categories():
    categories = [
        "love", "inheritance", "entitled", "revenge", "confession", "aitah"
    ]
    for cat in categories:
        story_f = get_curated_fallback_story("female", category=cat)
        assert story_f.word_count > 100
        assert story_f.title != ""
        story_m = get_curated_fallback_story("male", category=cat)
        assert story_m.word_count > 100
        assert story_m.title != ""


def test_clean_story_title():
    from src.story_generator import clean_story_title
    # Preserves AITA and WIBTA prefixes for aitah category
    assert "Am I the asshole for" in clean_story_title("AITA for walking out of my sister's wedding?", category="aitah")
    assert clean_story_title("[UPDATE] My roommate stole my car") == "My roommate stole my car"
    assert "Would I be the asshole if" in clean_story_title("WIBTA if I told my parents the truth?", category="aitah")
    # Cleanly strips AITA prefixes for non-AITAH categories (love, inheritance, entitled, revenge, confession)
    assert "Walking out" in clean_story_title("AITA for walking out of my sister's wedding?", category="love")
    assert "My sister sold" in clean_story_title("AITA for my sister sold our house?", category="inheritance")
    assert "Reporting my boss" in clean_story_title("AITA for reporting my boss?", category="revenge")
    assert "Finding out my DNA" in clean_story_title("AITA for finding out my DNA?", category="confession")
    # Repairs UTF-8 mojibake quotes/apostrophes
    assert clean_story_title("Attraction doesn\u00e2\u20ac\u2122t make sense", category="love") == "Attraction doesn't make sense"
    # Does not corrupt lowercase 'so' into 'significant other'
    assert clean_story_title("He called the cops, so I ordered a survey", category="revenge") == "He called the cops, so I ordered a survey"


def test_fetch_from_huggingface_reddit():
    from src.story_generator import fetch_from_huggingface_reddit
    story = fetch_from_huggingface_reddit()
    # If network is available, it returns an authentic story
    if story:
        assert story.word_count >= 100
        assert story.source == "reddit_dataset"
        assert story.narrator_gender in ("male", "female")


def test_split_story_into_two_parts():
    from src.story_generator import split_story_into_two_parts

    # Construct a 700-word narrative across multiple sentences with suspense turning point
    sentences = []
    # 25 sentences with ~15 words each = 375 words in first half
    for i in range(25):
        if i == 20:
            sentences.append(f"Sentence {i} then out of nowhere the police arrived at my door.")
        else:
            sentences.append(f"Sentence {i} contains some descriptive story text about what was happening that day.")
    # Another 25 sentences = 375 words in second half
    for i in range(25, 50):
        sentences.append(f"Sentence {i} describes the aftermath and confrontation that followed.")

    body = " ".join(sentences)
    title = "My Roommate Did the Unthinkable"

    p1, p2 = split_story_into_two_parts(title=title, body=body, min_part1_words=300)

    # Part 1 assertions
    p1_words = len(p1.split())
    assert p1_words >= 300, f"Part 1 word count ({p1_words}) must be >= 300"
    assert p1.startswith("My Roommate Did the Unthinkable")
    assert p1.endswith("Check my profile for part two!")

    # Part 2 assertions
    assert p2.startswith("Part two. Picking up right where we left off.")
    p2_words = len(p2.split())
    assert p2_words >= 200

    # Total combined story flow intact
    assert "confrontation that followed" in p2


def test_main_imports():
    import src.main
    assert hasattr(src.main, "run_pipeline")
    assert hasattr(src.main, "parse_arguments")


def test_build_caption():
    from src.tiktok_uploader import build_caption
    caption = build_caption("My family excluded me from vacation")
    assert "My family excluded me from vacation" in caption
    assert "#fyp" in caption
    assert "#storytime" in caption
    assert "#viral" in caption
    assert "#redditstories" in caption
    assert "#redditreadings" in caption


def test_parse_cookie_data():
    from src.tiktok_uploader import parse_cookie_data
    # JSON array
    json_cookies = '[{"name": "sessionid", "value": "123456", "domain": ".tiktok.com"}]'
    res = parse_cookie_data(json_cookies)
    assert len(res) == 1
    assert res[0]["name"] == "sessionid"
    assert res[0]["value"] == "123456"

    # Header string
    header_cookies = "sessionid=abc1234; ttwid=xyz5678"
    res_hdr = parse_cookie_data(header_cookies)
    assert len(res_hdr) == 2
    assert res_hdr[0]["name"] == "sessionid"
    assert res_hdr[1]["name"] == "ttwid"
