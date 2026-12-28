"""YouTube Shorts catalog persistence and automatic 30+ minute 16:9 compilation engine."""

from __future__ import annotations

import datetime
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import config
from src.reddit_card import (
    generate_chapter_card,
    generate_reddit_card,
    generate_youtube_thumbnail,
)
from src.subtitles import generate_ass_subtitles
from src.tts_engine import generate_voiceover
from src.video_composer import (
    concat_video_segments,
    download_background_clip,
    extract_video_frame,
    probe_video_duration,
    render_final_video,
    render_image_clip,
)
from src.youtube_uploader import (
    build_youtube_compilation_metadata,
    upload_to_youtube,
)

logger = logging.getLogger(__name__)


def _empty_catalog() -> Dict[str, Any]:
    return {
        "version": 1,
        "shorts": [],
        "compilations": [],
    }


def load_catalog(catalog_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads the persistent YouTube Shorts & compilations catalog JSON."""
    path = Path(catalog_path or config.youtube_catalog_path)
    if not path.exists():
        return _empty_catalog()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return _empty_catalog()
        data.setdefault("version", 1)
        data.setdefault("shorts", [])
        data.setdefault("compilations", [])
        return data
    except Exception as e:
        logger.warning("Could not parse YouTube catalog at %s (%s); initializing fresh catalog.", path, e)
        return _empty_catalog()


def save_catalog(catalog: Dict[str, Any], catalog_path: Optional[Path] = None) -> Path:
    """Saves the YouTube catalog JSON cleanly to disk."""
    path = Path(catalog_path or config.youtube_catalog_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(path)
    return path


def record_uploaded_short(
    story_id: str,
    title: str,
    body: str,
    category: str,
    subreddit: Optional[str],
    narrator_gender: str,
    duration_seconds: float,
    youtube_video_id: Optional[str] = None,
    youtube_url: Optional[str] = None,
    catalog_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Records a newly uploaded YouTube Short in the catalog for future 30+ min compilation."""
    catalog = load_catalog(catalog_path)

    norm_title = title.strip().lower()
    for existing in catalog["shorts"]:
        if existing.get("id") == story_id or (
            youtube_video_id and existing.get("youtube_video_id") == youtube_video_id
        ) or existing.get("title", "").strip().lower() == norm_title:
            logger.info("Short '%s' is already recorded in YouTube catalog; skipping duplicate.", title[:60])
            return existing

    entry = {
        "id": story_id,
        "title": title.strip(),
        "body": body.strip(),
        "category": category or "aitah",
        "subreddit": subreddit or f"r/{category or 'AITAH'}",
        "narrator_gender": narrator_gender or "male",
        "duration_seconds": round(float(duration_seconds), 2),
        "youtube_video_id": youtube_video_id,
        "youtube_url": youtube_url,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "compiled_into": None,
    }
    catalog["shorts"].append(entry)
    save_catalog(catalog, catalog_path)

    uncompiled_secs = get_uncompiled_duration(catalog)
    logger.info(
        "Recorded Short '%s' (%.1fs) in YouTube catalog. Uncompiled pool: %.1f / %.1f min (%d stories).",
        title[:50],
        duration_seconds,
        uncompiled_secs / 60.0,
        config.yt_compilation_min_seconds / 60.0,
        len(get_uncompiled_shorts(catalog)),
    )
    return entry


def get_uncompiled_shorts(catalog: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Returns all cataloged Shorts that have not yet been compiled into a long-form video."""
    return [s for s in catalog.get("shorts", []) if not s.get("compiled_into")]


def get_uncompiled_duration(catalog: Dict[str, Any]) -> float:
    """Returns the total duration (in seconds) of uncompiled Shorts."""
    return sum(float(s.get("duration_seconds", 0.0)) for s in get_uncompiled_shorts(catalog))


def should_trigger_compilation(
    catalog: Dict[str, Any],
    min_seconds: Optional[int] = None,
) -> bool:
    """Returns True when enough uncompiled Shorts have accumulated (>= 30 minutes by default)."""
    threshold = int(min_seconds if min_seconds is not None else config.yt_compilation_min_seconds)
    uncompiled = get_uncompiled_shorts(catalog)
    if len(uncompiled) < 2:
        return False
    return get_uncompiled_duration(catalog) >= threshold


def build_and_publish_compilation(
    temp_dir: Path,
    bg_style: str = "auto",
    background_music: Optional[Path] = None,
    catalog_path: Optional[Path] = None,
    min_seconds: Optional[int] = None,
    force: bool = False,
    dry_run: bool = False,
    skip_upload: bool = False,
) -> Optional[Dict[str, Any]]:
    """Checks the Shorts catalog and, once >=30 mins are ready (or force=True), renders & uploads a 16:9 compilation."""
    catalog = load_catalog(catalog_path)
    uncompiled = get_uncompiled_shorts(catalog)
    total_uncompiled = get_uncompiled_duration(catalog)
    threshold = int(min_seconds if min_seconds is not None else config.yt_compilation_min_seconds)

    if not force and not should_trigger_compilation(catalog, min_seconds=threshold):
        logger.info(
            "YouTube long-form compilation threshold not yet reached: %.1f / %.1f minutes (%d stories queued).",
            total_uncompiled / 60.0,
            threshold / 60.0,
            len(uncompiled),
        )
        return None

    if not uncompiled:
        logger.warning("No uncompiled Shorts available in YouTube catalog; skipping compilation.")
        return None

    timestamp_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    comp_id = f"comp_{timestamp_str}"
    comp_number = len(catalog.get("compilations", [])) + 1
    comp_work_dir = temp_dir / f"yt_compilation_{timestamp_str}"
    comp_work_dir.mkdir(parents=True, exist_ok=True)

    comp_w = config.yt_compilation_width
    comp_h = config.yt_compilation_height

    logger.info("=========================================================")
    logger.info(
        "Building YouTube Long-Form Compilation #%d (%d stories, ~%.1f minutes)...",
        comp_number,
        len(uncompiled),
        total_uncompiled / 60.0,
    )
    logger.info("=========================================================")

    segment_paths: List[Path] = []
    chapters: List[Dict[str, Any]] = []
    cumulative_seconds = 0.0
    first_story_video: Optional[Path] = None

    for idx, entry in enumerate(uncompiled, start=1):
        s_title = entry.get("title", f"Story {idx}")
        s_body = entry.get("body", "")
        s_cat = entry.get("category", "aitah")
        s_sub = entry.get("subreddit", f"r/{s_cat}")
        s_gender = entry.get("narrator_gender", "male")

        logger.info("[Compilation %d/%d] Rendering widescreen 16:9 chapter: '%s'", idx, len(uncompiled), s_title[:65])

        # Record exact chapter start timestamp BEFORE the chapter card
        chapters.append({
            "story_id": entry.get("id"),
            "title": s_title,
            "subreddit": s_sub,
            "start_seconds": round(cumulative_seconds, 2),
        })

        # 1. Chapter title transition card (2.5s)
        chap_img = comp_work_dir / f"chapter_{idx:02d}_card.png"
        chap_clip = comp_work_dir / f"chapter_{idx:02d}_intro.mp4"
        generate_chapter_card(
            story_index=idx,
            total_stories=len(uncompiled),
            title=s_title,
            subreddit=s_sub,
            output_path=chap_img,
            canvas_size=(comp_w, comp_h),
        )
        render_image_clip(
            image_path=chap_img,
            output_video=chap_clip,
            duration=2.5,
            width=comp_w,
            height=comp_h,
        )
        segment_paths.append(chap_clip)
        chap_dur = probe_video_duration(str(chap_clip)) or 2.5
        cumulative_seconds += chap_dur

        # 2. Voiceover narration for full story
        clean_t = s_title.strip()
        if clean_t and clean_t[-1] not in ".!?":
            clean_t += "."
        narration = f"{clean_t} {s_body}".strip()
        tts_res = generate_voiceover(
            text=narration,
            gender=s_gender,
            output_dir=comp_work_dir,
            filename_prefix=f"comp_voice_{idx:02d}",
        )

        # 3. 16:9 Widescreen Reddit Card overlay
        title_words = len(s_title.split())
        card_dur = (
            tts_res.word_timings[title_words - 1].end
            if (tts_res.word_timings and len(tts_res.word_timings) >= title_words)
            else 3.6
        )
        card_dur = max(2.5, min(5.5, float(card_dur)))

        card_img = comp_work_dir / f"comp_reddit_card_{idx:02d}.png"
        generate_reddit_card(
            title=s_title,
            subreddit=s_sub,
            part_num=0,
            category=s_cat,
            output_path=card_img,
            canvas_size=(comp_w, comp_h),
            tiktok_handle=config.tiktok_handle,
        )

        # 4. 16:9 Widescreen dynamic subtitles
        highlight_color = config.category_colors.get(s_cat, config.highlight_color_ass)
        ass_path = comp_work_dir / f"comp_subs_{idx:02d}.ass"
        generate_ass_subtitles(
            word_timings=tts_res.word_timings,
            output_ass_path=ass_path,
            highlight_color=highlight_color,
            font_size=82,
            story_title=s_title,
            category_tag=s_sub,
            skip_until_seconds=card_dur,
            show_header_badge=False,
            play_res_x=comp_w,
            play_res_y=comp_h,
            max_words_per_chunk=5,
            max_chars_per_chunk=34,
        )

        # 5. Fresh widescreen background clip
        raw_bg = comp_work_dir / f"comp_bg_{idx:02d}.mp4"
        download_background_clip(
            target_duration=tts_res.duration_seconds,
            output_path=raw_bg,
            bg_style=bg_style,
        )

        # 6. Render 1920x1080 story segment
        seg_video = comp_work_dir / f"comp_story_{idx:02d}.mp4"
        render_final_video(
            background_video=raw_bg,
            voiceover_audio=tts_res.audio_path,
            subtitles_ass=ass_path,
            output_video=seg_video,
            duration=tts_res.duration_seconds,
            background_music=background_music,
            reddit_card_image=card_img,
            reddit_card_duration=card_dur,
            output_width=comp_w,
            output_height=comp_h,
        )
        segment_paths.append(seg_video)
        if first_story_video is None:
            first_story_video = seg_video

        seg_dur = probe_video_duration(str(seg_video)) or tts_res.duration_seconds
        cumulative_seconds += seg_dur

    # 7. Concatenate all chapters into final long-form compilation MP4
    comp_video_path = config.output_dir / f"youtube_compilation_{timestamp_str}.mp4"
    concat_video_segments(segment_paths, comp_video_path)
    actual_total_dur = probe_video_duration(str(comp_video_path)) or cumulative_seconds

    # 8. Generate 1280x720 high-CTR YouTube thumbnail
    bg_frame_path = comp_work_dir / "thumb_bg_frame.png"
    has_frame = False
    if first_story_video:
        has_frame = extract_video_frame(first_story_video, bg_frame_path, timestamp_sec=6.0)

    thumb_path = config.output_dir / f"youtube_compilation_{timestamp_str}_thumb.jpg"
    generate_youtube_thumbnail(
        lead_title=uncompiled[0].get("title", "Wild Reddit Stories"),
        story_count=len(uncompiled),
        total_minutes=max(1, int(round(actual_total_dur / 60.0))),
        subreddit=uncompiled[0].get("subreddit", "r/AITAH"),
        output_path=thumb_path,
        background_frame_path=bg_frame_path if has_frame else None,
        tiktok_handle=config.tiktok_handle,
    )

    # 9. Build SEO metadata with clickable chapters and upload
    meta = build_youtube_compilation_metadata(
        chapters=chapters,
        total_duration_seconds=actual_total_dur,
        compilation_number=comp_number,
    )

    upload_res: Dict[str, Any] = {"status": "skipped"}
    if not skip_upload:
        upload_res = upload_to_youtube(
            video_path=comp_video_path,
            title=meta["title"],
            description=meta["description"],
            tags=meta["tags"],
            category_id=meta["category_id"],
            is_short=False,
            thumbnail_path=thumb_path,
            story_category="auto",
            dry_run=dry_run,
        )

    # 10. Mark compiled stories in catalog if upload succeeded (so next 30-min cycle starts fresh)
    if upload_res.get("status") == "success":
        story_ids = [s.get("id") for s in uncompiled]
        for s in catalog["shorts"]:
            if s.get("id") in story_ids:
                s["compiled_into"] = upload_res.get("video_id") or comp_id

        catalog["compilations"].append({
            "id": comp_id,
            "compilation_number": comp_number,
            "title": meta["title"],
            "story_ids": story_ids,
            "story_count": len(story_ids),
            "total_duration_seconds": round(actual_total_dur, 2),
            "chapters": chapters,
            "youtube_video_id": upload_res.get("video_id"),
            "youtube_url": upload_res.get("video_url"),
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        })
        save_catalog(catalog, catalog_path)
        logger.info("Marked %d stories as compiled into %s.", len(story_ids), upload_res.get("video_url"))

    return {
        "compilation_id": comp_id,
        "compilation_number": comp_number,
        "title": meta["title"],
        "story_count": len(uncompiled),
        "total_duration_seconds": round(actual_total_dur, 2),
        "video_path": str(comp_video_path),
        "thumbnail_path": str(thumb_path),
        "chapters": chapters,
        "upload": upload_res,
    }
