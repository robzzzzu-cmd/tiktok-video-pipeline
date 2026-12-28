"""Main CLI entry point orchestrating the entire TikTok automated video pipeline."""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

from src.config import config
from src.story_generator import get_story, split_story_into_two_parts
from src.tts_engine import generate_voiceover
from src.subtitles import generate_ass_subtitles
from src.reddit_card import generate_reddit_card, generate_tiktok_profile_cover
from src.video_composer import (
    download_background_clip,
    download_background_music,
    extract_video_frame,
    probe_video_duration,
    render_final_video,
)
from src.tiktok_uploader import publish_to_tiktok
from src.youtube_uploader import (
    build_youtube_short_metadata,
    upload_to_youtube,
)
from src.youtube_compilation import (
    build_and_publish_compilation,
    get_uncompiled_duration,
    get_uncompiled_shorts,
    load_catalog,
    record_uploaded_short,
)

# Setup structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("tiktok_pipeline")


def _run_youtube_short_and_compilation(
    story,
    timestamp_str: str,
    matched_cat: str,
    highlight_color: str,
    category_label: str,
    bg_style: str,
    temp_run_dir: Path,
    bg_music_path: Optional[Path] = None,
    reusable_short_video: Optional[Path] = None,
    reusable_duration: Optional[float] = None,
    dry_run: bool = False,
    skip_upload: bool = False,
    force_compilation: bool = False,
    yt_compilation_min_seconds: Optional[int] = None,
) -> dict:
    """Renders & uploads the full unsplit story as a <=3-minute YouTube Short,
    tracks it in the persistent catalog, and triggers the 30+ min 16:9 compilation when ready.
    """
    yt_short_path = config.output_dir / f"youtube_short_{timestamp_str}.mp4"
    max_short_sec = config.youtube_short_max_seconds

    if (
        reusable_short_video
        and reusable_short_video.exists()
        and reusable_duration is not None
        and reusable_duration <= max_short_sec
    ):
        shutil.copy2(reusable_short_video, yt_short_path)
        short_duration = float(reusable_duration)
        logger.info("Reused rendered full-story video for YouTube Short (%.1fs): %s", short_duration, yt_short_path)
    else:
        logger.info("=========================================================")
        logger.info("Rendering Full-Length YouTube Short (<= %.0fs)...", max_short_sec)
        logger.info("=========================================================")
        full_narration = story.full_narration_text()
        yt_tts = generate_voiceover(
            text=full_narration,
            gender=story.narrator_gender,
            output_dir=temp_run_dir,
            filename_prefix=f"yt_short_voiceover_{timestamp_str}",
        )
        title_words = len(story.title.split())
        yt_card_dur = (
            yt_tts.word_timings[title_words - 1].end
            if (yt_tts.word_timings and len(yt_tts.word_timings) >= title_words)
            else 3.6
        )
        yt_card_dur = max(2.5, min(5.5, float(yt_card_dur)))

        yt_card_path = temp_run_dir / f"yt_short_card_{timestamp_str}.png"
        generate_reddit_card(
            title=story.title,
            subreddit=story.subreddit or f"r/{matched_cat}",
            part_num=0,
            category=matched_cat,
            output_path=yt_card_path,
            tiktok_handle=config.tiktok_handle,
        )

        yt_ass_path = temp_run_dir / f"yt_short_captions_{timestamp_str}.ass"
        generate_ass_subtitles(
            word_timings=yt_tts.word_timings,
            output_ass_path=yt_ass_path,
            highlight_color=highlight_color,
            story_title=story.title,
            category_tag=category_label,
            skip_until_seconds=yt_card_dur,
            show_header_badge=False,
        )

        yt_raw_bg = temp_run_dir / f"yt_short_bg_{timestamp_str}.mp4"
        download_background_clip(
            target_duration=yt_tts.duration_seconds,
            output_path=yt_raw_bg,
            bg_style=bg_style,
        )

        render_final_video(
            background_video=yt_raw_bg,
            voiceover_audio=yt_tts.audio_path,
            subtitles_ass=yt_ass_path,
            output_video=yt_short_path,
            duration=yt_tts.duration_seconds,
            background_music=bg_music_path,
            reddit_card_image=yt_card_path,
            reddit_card_duration=yt_card_dur,
            max_duration_seconds=max_short_sec,
        )
        short_duration = probe_video_duration(str(yt_short_path)) or min(yt_tts.duration_seconds, max_short_sec)
        logger.info("YouTube Short rendered successfully (%.1fs): %s", short_duration, yt_short_path)

    yt_meta = build_youtube_short_metadata(
        title=story.title,
        category=matched_cat,
        subreddit=story.subreddit,
    )

    yt_upload_res = {"status": "skipped"}
    if not skip_upload:
        logger.info("Uploading full-length Short to YouTube: '%s'...", yt_meta["title"])
        yt_upload_res = upload_to_youtube(
            video_path=yt_short_path,
            title=yt_meta["title"],
            description=yt_meta["description"],
            tags=yt_meta["tags"],
            category_id=yt_meta["category_id"],
            is_short=True,
            story_category=matched_cat,
            dry_run=dry_run,
        )
        logger.info("YouTube Short upload result: %s", yt_upload_res)

    # Record in persistent catalog whenever uploaded to YouTube
    if yt_upload_res.get("status") == "success":
        record_uploaded_short(
            story_id=timestamp_str,
            title=story.title,
            body=story.body,
            category=matched_cat,
            subreddit=story.subreddit,
            narrator_gender=story.narrator_gender,
            duration_seconds=short_duration,
            youtube_video_id=yt_upload_res.get("video_id"),
            youtube_url=yt_upload_res.get("video_url"),
        )

    # Check if >=30 minutes of uploaded Shorts have accumulated for a 16:9 compilation
    compilation_res = build_and_publish_compilation(
        temp_dir=temp_run_dir,
        bg_style=bg_style,
        background_music=bg_music_path,
        min_seconds=yt_compilation_min_seconds,
        force=force_compilation,
        dry_run=dry_run,
        skip_upload=skip_upload,
    )

    catalog_snapshot = load_catalog()
    uncompiled_secs = get_uncompiled_duration(catalog_snapshot)
    uncompiled_count = len(get_uncompiled_shorts(catalog_snapshot))
    threshold_secs = yt_compilation_min_seconds if yt_compilation_min_seconds is not None else config.yt_compilation_min_seconds

    return {
        "short": {
            "title": yt_meta["title"],
            "video_path": str(yt_short_path),
            "duration_seconds": round(short_duration, 2),
            "upload": yt_upload_res,
        },
        "catalog_status": {
            "uncompiled_shorts_count": uncompiled_count,
            "uncompiled_minutes": round(uncompiled_secs / 60.0, 2),
            "target_minutes": round(threshold_secs / 60.0, 2),
        },
        "compilation": compilation_res,
    }


def run_pipeline(
    source: str = "auto",
    gender: Optional[str] = None,
    subreddit: Optional[str] = None,
    category: str = "auto",
    bg_style: str = "auto",
    privacy: str = "public",
    length: str = "multipart",
    include_bg_music: bool = False,
    fail_on_upload_error: bool = False,
    dry_run: bool = False,
    skip_upload: bool = False,
    keep_temp: bool = False,
    enable_youtube: Optional[bool] = None,
    youtube_only: bool = False,
    upload_profile_cover: Optional[bool] = None,
    auto_comment_poll: Optional[bool] = None,
    force_compilation: bool = False,
    yt_compilation_min_seconds: Optional[int] = None,
) -> Path:
    """Runs the end-to-end video generation and auto-publishing workflow (TikTok + YouTube)."""
    if privacy:
        config.tiktok_privacy_level = "SELF_ONLY" if privacy.lower() in ("self_only", "self", "private", "draft") else "PUBLIC_TO_EVERYONE"
    if length:
        config.video_length = length
        if length in ("multipart", "multi_part", "two_part", "twopart"):
            config.video_length = "multipart"
            config.target_words_min = 600
            config.target_words_max = 710
            config.min_part_words = 300
        elif length == "short":
            config.target_words_min = 275
            config.target_words_max = 340
        elif length == "full":
            config.target_words_min = 500
            config.target_words_max = 600
    if include_bg_music is not None:
        config.include_background_music = include_bg_music
    if fail_on_upload_error:
        config.fail_on_upload_error = True
    if upload_profile_cover is not None:
        config.tiktok_upload_profile_cover = upload_profile_cover
    if auto_comment_poll is not None:
        config.auto_comment_poll = auto_comment_poll

    yt_active = config.youtube_enabled if enable_youtube is None else enable_youtube
    if youtube_only:
        yt_active = True

    timestamp_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    temp_run_dir = config.temp_dir / f"run_{timestamp_str}"
    temp_run_dir.mkdir(parents=True, exist_ok=True)
    config.output_dir.mkdir(parents=True, exist_ok=True)

    summary_path = config.output_dir / "latest_run_summary.json"

    logger.info("=========================================================")
    logger.info("Starting Automated TikTok Storytime Pipeline")
    logger.info(
        "Run ID: %s | Source: %s | Category: %s | Style: %s | Length: %s | Privacy: %s",
        timestamp_str,
        source,
        category,
        bg_style,
        config.video_length,
        config.tiktok_privacy_level,
    )
    logger.info("=========================================================")

    try:
        # Step 1: Story Ingestion
        logger.info("[Step 1/5] Ingesting / generating viral dramatic story...")
        story = get_story(
            source=source,
            gender_override=gender if gender != "auto" else None,
            preferred_subreddit=subreddit,
            category=category,
        )
        logger.info("Story Title: '%s'", story.title)
        logger.info(
            "Narrator Gender: %s | Words: %d | Source: %s",
            story.narrator_gender,
            story.word_count,
            story.source,
        )

        matched_cat = story.tags[-1] if (story.tags and story.tags[-1] in config.category_colors) else category
        highlight_color = config.category_colors.get(matched_cat, config.highlight_color_ass)
        category_label = story.subreddit if story.subreddit else matched_cat.upper()

        bg_music_path = None
        if config.include_background_music:
            logger.info("Downloading quiet background music...")
            bg_music_path = temp_run_dir / f"bg_music_{timestamp_str}.mp3"
            download_background_music(
                music_url=config.background_music_url,
                output_path=bg_music_path,
            )
        else:
            logger.info("Background music mixing is disabled (clean voiceover ready for native TikTok trending sound).")

        use_multipart = config.video_length == "multipart" and not youtube_only
        if use_multipart and story.word_count < 500:
            logger.warning(
                "Story has %d words (< 500 needed for two >=1-minute parts at %s speed). Rendering as a single >=1-minute video.",
                story.word_count,
                config.tts_rate,
            )
            use_multipart = False

        if use_multipart:
            logger.info("Multi-part mode enabled: splitting story into Part 1 and Part 2 (>=1.5 mins each)...")
            part1_narration, part2_narration = split_story_into_two_parts(
                title=story.title,
                body=story.body,
                min_part1_words=config.min_part_words,
            )

            parts_spec = [
                (1, f"{story.title} [Part 1]", f"{category_label} • PART 1", part1_narration),
                (2, f"{story.title} [Part 2]", f"{category_label} • PART 2", part2_narration),
            ]

            rendered_parts = []
            for p_num, p_title, p_badge, p_narration in parts_spec:
                logger.info("=========================================================")
                logger.info("Processing Video Part %d/2: '%s'", p_num, p_title)
                logger.info("=========================================================")
                logger.info("[Part %d - Step 2/5] Synthesizing voiceover...", p_num)
                tts_result = generate_voiceover(
                    text=p_narration,
                    gender=story.narrator_gender,
                    output_dir=temp_run_dir,
                    filename_prefix=f"voiceover_{timestamp_str}_part{p_num}",
                )
                logger.info(
                    "Part %d Voiceover generated: %.2f seconds using voice '%s' (%d words tracked)",
                    p_num,
                    tts_result.duration_seconds,
                    tts_result.voice_used,
                    len(tts_result.word_timings),
                )

                # Calculate authentic Reddit Card visual hook duration based on title/intro narration
                if p_num == 1:
                    title_words = len(story.title.split())
                    card_dur = tts_result.word_timings[title_words - 1].end if (tts_result.word_timings and len(tts_result.word_timings) >= title_words) else 3.6
                else:
                    intro_words = 8  # 'Part two. Picking up right where we left off.'
                    card_dur = tts_result.word_timings[intro_words - 1].end if (tts_result.word_timings and len(tts_result.word_timings) >= intro_words) else 3.2
                card_dur = max(2.5, min(5.5, float(card_dur)))

                logger.info("[Part %d - Step 2.5/5] Generating high-visibility Reddit Card hook graphic...", p_num)
                card_path = temp_run_dir / f"reddit_card_{timestamp_str}_part{p_num}.png"
                generate_reddit_card(
                    title=story.title,
                    subreddit=story.subreddit or f"r/{matched_cat}",
                    part_num=p_num,
                    category=matched_cat,
                    output_path=card_path,
                    tiktok_handle=config.tiktok_handle,
                )

                logger.info("[Part %d - Step 3/5] Generating TikTok subtitles (synchronized after Reddit Card fade)...", p_num)
                ass_path = temp_run_dir / f"captions_{timestamp_str}_part{p_num}.ass"
                generate_ass_subtitles(
                    word_timings=tts_result.word_timings,
                    output_ass_path=ass_path,
                    highlight_color=highlight_color,
                    story_title=p_title,
                    category_tag=p_badge,
                    skip_until_seconds=card_dur,
                    show_header_badge=False,
                )
                logger.info("Part %d subtitles written to %s", p_num, ass_path)

                logger.info("[Part %d - Step 4/5] Extracting '%s' background segment...", p_num, bg_style)
                raw_bg_path = temp_run_dir / f"background_{timestamp_str}_part{p_num}.mp4"
                download_background_clip(
                    target_duration=tts_result.duration_seconds,
                    output_path=raw_bg_path,
                    bg_style=bg_style,
                )

                logger.info("[Part %d - Step 5/5] Compositing vertical 1080x1920 video with Reddit Card hook...", p_num)
                part_video_path = config.output_dir / f"tiktok_video_{timestamp_str}_part{p_num}.mp4"
                render_final_video(
                    background_video=raw_bg_path,
                    voiceover_audio=tts_result.audio_path,
                    subtitles_ass=ass_path,
                    output_video=part_video_path,
                    duration=tts_result.duration_seconds,
                    background_music=bg_music_path,
                    reddit_card_image=card_path,
                    reddit_card_duration=card_dur,
                )
                logger.info("Part %d video rendered successfully: %s", p_num, part_video_path)

                # Generate profile-grid-only cover image with large PART 1 / PART 2 badge
                # (keeps in-video aesthetic completely clean!)
                cover_path = None
                if config.tiktok_upload_profile_cover:
                    opening_frame = temp_run_dir / f"opening_frame_{timestamp_str}_part{p_num}.png"
                    extracted = extract_video_frame(part_video_path, opening_frame, timestamp_sec=0.4)
                    cover_path = config.output_dir / f"tiktok_cover_{timestamp_str}_part{p_num}.png"
                    generate_tiktok_profile_cover(
                        title=story.title,
                        part_num=p_num,
                        subreddit=story.subreddit or f"r/{matched_cat}",
                        category=matched_cat,
                        output_path=cover_path,
                        base_frame_path=opening_frame if extracted else None,
                        tiktok_handle=config.tiktok_handle,
                    )

                rendered_parts.append({
                    "part_num": p_num,
                    "title": p_title,
                    "video_path": part_video_path,
                    "cover_path": cover_path,
                    "duration": round(tts_result.duration_seconds, 2),
                    "tts_result": tts_result,
                })

            # Step 6: Multi-Part Publishing (TikTok)
            published_parts_summary = []
            for idx, p_info in enumerate(rendered_parts):
                p_num = p_info["part_num"]
                p_video = p_info["video_path"]
                p_cover = p_info.get("cover_path")
                p_title = p_info["title"]
                upload_res = {"status": "skipped"}
                if not skip_upload:
                    if idx > 0:
                        logger.info("Waiting 15 seconds before uploading Part %d to prevent TikTok concurrency rate limits...", p_num)
                        time.sleep(15)
                    logger.info("Publishing Part %d to TikTok: '%s'...", p_num, p_title)
                    upload_res = publish_to_tiktok(
                        video_path=p_video,
                        title=p_title,
                        dry_run=dry_run,
                        cover_path=p_cover,
                        category=matched_cat,
                        part_num=p_num,
                    )
                    logger.info("Part %d publish result: %s", p_num, upload_res)
                    has_creds = bool(config.tiktok_access_token or config.tiktok_session_id or config.tiktok_cookies)
                    if not dry_run and has_creds and upload_res.get("status") not in ("success", "simulated"):
                        fail_reason = upload_res.get("reason", "unknown")
                        fail_msg = upload_res.get("message", "Upload failed")
                        print(f"::error title=TikTok Upload Part {p_num} Failed::[{fail_reason}] {fail_msg}")
                        if config.fail_on_upload_error:
                            raise RuntimeError(f"TikTok upload failed for Part {p_num} ({fail_reason}): {fail_msg}")

                published_parts_summary.append({
                    "part": p_num,
                    "title": p_title,
                    "video_path": str(p_video),
                    "cover_path": str(p_cover) if p_cover else None,
                    "video_size_bytes": p_video.stat().st_size if p_video.exists() else 0,
                    "duration_seconds": p_info["duration"],
                    "upload": upload_res,
                })

            # Step 7: YouTube Full-Length Short + Automatic 30+ Min Compilation
            youtube_summary = None
            if yt_active:
                youtube_summary = _run_youtube_short_and_compilation(
                    story=story,
                    timestamp_str=timestamp_str,
                    matched_cat=matched_cat,
                    highlight_color=highlight_color,
                    category_label=category_label,
                    bg_style=bg_style,
                    temp_run_dir=temp_run_dir,
                    bg_music_path=bg_music_path,
                    dry_run=dry_run,
                    skip_upload=skip_upload,
                    force_compilation=force_compilation,
                    yt_compilation_min_seconds=yt_compilation_min_seconds,
                )

            overall_status = "completed"
            if not skip_upload and any(p["upload"].get("status") not in ("success", "simulated", "skipped") for p in published_parts_summary):
                overall_status = "upload_failed"

            summary = {
                "timestamp": timestamp_str,
                "status": overall_status,
                "category": matched_cat,
                "bg_style": bg_style,
                "length_mode": "multipart",
                "story": {
                    "title": story.title,
                    "gender": story.narrator_gender,
                    "total_words": story.word_count,
                    "source": story.source,
                    "subreddit": story.subreddit,
                },
                "parts": published_parts_summary,
                "youtube": youtube_summary,
            }
            with open(summary_path, "w", encoding="utf-8") as f_sum:
                json.dump(summary, f_sum, indent=2)

            logger.info("Multi-part run summary saved to %s", summary_path)
            logger.info("=========================================================")
            logger.info("Both Part 1 and Part 2 generated and published successfully!")
            logger.info("=========================================================")
            return rendered_parts[0]["video_path"]

        else:
            # Single-video pipeline mode (short or full)
            final_video_path = config.output_dir / f"tiktok_video_{timestamp_str}.mp4"
            narration_text = story.full_narration_text()

            logger.info("[Step 2/5] Synthesizing voiceover and word boundary timings...")
            tts_result = generate_voiceover(
                text=narration_text,
                gender=story.narrator_gender,
                output_dir=temp_run_dir,
                filename_prefix=f"voiceover_{timestamp_str}",
            )
            logger.info(
                "Voiceover generated: %.2f seconds using voice '%s' (%d words tracked)",
                tts_result.duration_seconds,
                tts_result.voice_used,
                len(tts_result.word_timings),
            )

            title_words = len(story.title.split())
            card_dur = tts_result.word_timings[title_words - 1].end if (tts_result.word_timings and len(tts_result.word_timings) >= title_words) else 3.6
            card_dur = max(2.5, min(5.5, float(card_dur)))

            logger.info("[Step 2.5/5] Generating high-visibility Reddit Card hook graphic...")
            card_path = temp_run_dir / f"reddit_card_{timestamp_str}.png"
            generate_reddit_card(
                title=story.title,
                subreddit=story.subreddit or f"r/{matched_cat}",
                part_num=0,
                category=matched_cat,
                output_path=card_path,
                tiktok_handle=config.tiktok_handle,
            )

            logger.info("[Step 3/5] Generating TikTok animated word-highlight subtitles...")
            ass_path = temp_run_dir / f"captions_{timestamp_str}.ass"
            generate_ass_subtitles(
                word_timings=tts_result.word_timings,
                output_ass_path=ass_path,
                highlight_color=highlight_color,
                story_title=story.title,
                category_tag=category_label,
                skip_until_seconds=card_dur,
                show_header_badge=False,
            )
            logger.info("Subtitles written to %s (highlight color: %s)", ass_path, highlight_color)

            logger.info("[Step 4/5] Extracting random '%s' background segment...", bg_style)
            raw_bg_path = temp_run_dir / f"background_{timestamp_str}.mp4"
            download_background_clip(
                target_duration=tts_result.duration_seconds,
                output_path=raw_bg_path,
                bg_style=bg_style,
            )

            logger.info("[Step 5/5] Compositing final vertical 1080x1920 video with Reddit Card hook...")
            render_final_video(
                background_video=raw_bg_path,
                voiceover_audio=tts_result.audio_path,
                subtitles_ass=ass_path,
                output_video=final_video_path,
                duration=tts_result.duration_seconds,
                background_music=bg_music_path,
                reddit_card_image=card_path,
                reddit_card_duration=card_dur,
            )
            logger.info("Final video successfully rendered: %s", final_video_path)

            upload_result = {"status": "skipped"}
            if not skip_upload and not youtube_only:
                logger.info("Publishing generated video to TikTok...")
                upload_result = publish_to_tiktok(
                    video_path=final_video_path,
                    title=story.title,
                    dry_run=dry_run,
                    category=matched_cat,
                    part_num=0,
                )
                logger.info("Publish result: %s", upload_result)
                has_creds = bool(config.tiktok_access_token or config.tiktok_session_id or config.tiktok_cookies)
                if not dry_run and has_creds and upload_result.get("status") not in ("success", "simulated"):
                    fail_reason = upload_result.get("reason", "unknown")
                    fail_msg = upload_result.get("message", "Upload failed")
                    print(f"::error title=TikTok Upload Failed::[{fail_reason}] {fail_msg}")
                    if config.fail_on_upload_error:
                        raise RuntimeError(f"TikTok upload failed ({fail_reason}): {fail_msg}")

            # YouTube Full-Length Short + Automatic 30+ Min Compilation
            youtube_summary = None
            if yt_active:
                youtube_summary = _run_youtube_short_and_compilation(
                    story=story,
                    timestamp_str=timestamp_str,
                    matched_cat=matched_cat,
                    highlight_color=highlight_color,
                    category_label=category_label,
                    bg_style=bg_style,
                    temp_run_dir=temp_run_dir,
                    bg_music_path=bg_music_path,
                    reusable_short_video=final_video_path,
                    reusable_duration=tts_result.duration_seconds,
                    dry_run=dry_run,
                    skip_upload=skip_upload,
                    force_compilation=force_compilation,
                    yt_compilation_min_seconds=yt_compilation_min_seconds,
                )

            run_status = "completed" if upload_result.get("status") in ("success", "simulated", "skipped") else "upload_failed"
            summary = {
                "timestamp": timestamp_str,
                "status": run_status,
                "category": matched_cat,
                "bg_style": bg_style,
                "story": {
                    "title": story.title,
                    "gender": story.narrator_gender,
                    "word_count": story.word_count,
                    "source": story.source,
                    "subreddit": story.subreddit,
                },
                "audio": {
                    "voice": tts_result.voice_used,
                    "duration_seconds": round(tts_result.duration_seconds, 2),
                    "words_aligned": len(tts_result.word_timings),
                },
                "video_path": str(final_video_path),
                "video_size_bytes": final_video_path.stat().st_size if final_video_path.exists() else 0,
                "upload": upload_result,
                "youtube": youtube_summary,
            }
            with open(summary_path, "w", encoding="utf-8") as f_sum:
                json.dump(summary, f_sum, indent=2)

            logger.info("Run summary saved to %s", summary_path)
            logger.info("=========================================================")
            logger.info("Pipeline completed successfully!")
            logger.info("=========================================================")
            return final_video_path

    finally:
        # Cleanup temp directory if not explicitly preserved
        if not keep_temp and temp_run_dir.exists():
            logger.info("Cleaning up temporary run directory %s...", temp_run_dir)
            shutil.rmtree(temp_run_dir, ignore_errors=True)


def parse_arguments() -> argparse.Namespace:
    """Parses command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Automated TikTok Video Generation and Publishing Pipeline",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--source",
        choices=["auto", "reddit", "gemini"],
        default="auto",
        help="Story generation source.",
    )
    parser.add_argument(
        "--gender",
        choices=["auto", "male", "female"],
        default="auto",
        help="Narrator voice gender. If 'auto', detects from story content.",
    )
    parser.add_argument(
        "--subreddit",
        type=str,
        default=None,
        help="Optional specific subreddit to fetch story from.",
    )
    parser.add_argument(
        "--category",
        choices=[
            "auto", "aitah", "love", "revenge", "entitled", "inheritance", "confession"
        ],
        default="auto",
        help="Story category: aitah, love, revenge, entitled, inheritance, confession (focused exclusively on viral drama).",
    )
    parser.add_argument(
        "--bg-style",
        choices=["auto", "minecraft", "subway_surfers", "gta", "satisfying", "beamng"],
        default="auto",
        help="Background gameplay style: 'minecraft', 'subway_surfers', 'gta', 'satisfying', 'beamng', or 'auto'.",
    )
    parser.add_argument(
        "--privacy",
        choices=["public", "self_only"],
        default="public",
        help="TikTok upload privacy: 'public' (Direct publication to feed, hands-free) or 'self_only'.",
    )
    parser.add_argument(
        "--length",
        choices=["multipart", "short", "full"],
        default="multipart",
        help="Story length mode: 'multipart' (Part 1 & Part 2 >=2m each with cliffhanger CTA and auto-publishing both parts), 'short' (~60-80s), or 'full' (~3.5m).",
    )
    parser.add_argument(
        "--include-bg-music",
        action="store_true",
        help="Mix background music into the MP4 (disabled by default for native in-app sound addition).",
    )
    parser.add_argument(
        "--fail-on-upload-error",
        action="store_true",
        help="Raise an error and fail the pipeline job if TikTok upload fails.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Execute the full pipeline and simulate TikTok upload without actual posting.",
    )
    parser.add_argument(
        "--skip-upload",
        action="store_true",
        help="Render video but skip publishing completely.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Preserve temporary audio, subtitle, and raw clip files.",
    )
    parser.add_argument(
        "--upload-only",
        type=str,
        default=None,
        help="Upload an existing video file directly to TikTok without generating a new one.",
    )
    parser.add_argument(
        "--skip-youtube",
        action="store_true",
        help="Skip YouTube Shorts rendering/uploading and 30-min compilation checks.",
    )
    parser.add_argument(
        "--youtube-only",
        action="store_true",
        help="Skip TikTok posting and run only the YouTube Short + compilation pipeline.",
    )
    parser.add_argument(
        "--no-profile-cover",
        action="store_true",
        help="Disable profile-grid-only PART 1 / PART 2 cover image generation and upload.",
    )
    parser.add_argument(
        "--no-comment-poll",
        action="store_true",
        help="Disable automatic comment poll posting after TikTok / YouTube uploads.",
    )
    parser.add_argument(
        "--yt-compilation-minutes",
        type=int,
        default=None,
        help="Minutes of uploaded YouTube Shorts required before auto-compiling a 16:9 YouTube video (default 30).",
    )
    parser.add_argument(
        "--force-compilation",
        action="store_true",
        help="Force building & uploading a 16:9 YouTube compilation from currently queued Shorts regardless of duration.",
    )
    parser.add_argument(
        "--compile-only",
        action="store_true",
        help="Skip generating a new story and only run the YouTube compilation check/builder.",
    )
    return parser.parse_args()


def main() -> None:
    """CLI execution entrypoint."""
    args = parse_arguments()

    if args.compile_only:
        timestamp_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
        temp_run_dir = config.temp_dir / f"compile_{timestamp_str}"
        temp_run_dir.mkdir(parents=True, exist_ok=True)
        try:
            min_secs = args.yt_compilation_minutes * 60 if args.yt_compilation_minutes else None
            res = build_and_publish_compilation(
                temp_dir=temp_run_dir,
                bg_style=args.bg_style,
                min_seconds=min_secs,
                force=args.force_compilation,
                dry_run=args.dry_run,
                skip_upload=args.skip_upload,
            )
            logger.info("Compile-only result: %s", res)
        finally:
            if not args.keep_temp and temp_run_dir.exists():
                shutil.rmtree(temp_run_dir, ignore_errors=True)
        sys.exit(0)

    if args.upload_only:
        video_path = Path(args.upload_only)
        if not video_path.exists():
            logger.error("Specified video file does not exist: %s", video_path)
            sys.exit(1)
        logger.info("Uploading existing video: %s", video_path)
        result = publish_to_tiktok(video_path, title="Viral Storytime", dry_run=args.dry_run)
        logger.info("Upload result: %s", result)
        sys.exit(0)

    try:
        min_secs = args.yt_compilation_minutes * 60 if args.yt_compilation_minutes else None
        run_pipeline(
            source=args.source,
            gender=args.gender,
            subreddit=args.subreddit,
            category=args.category,
            bg_style=args.bg_style,
            privacy=args.privacy,
            length=args.length,
            include_bg_music=args.include_bg_music,
            fail_on_upload_error=args.fail_on_upload_error,
            dry_run=args.dry_run,
            skip_upload=args.skip_upload,
            keep_temp=args.keep_temp,
            enable_youtube=not args.skip_youtube,
            youtube_only=args.youtube_only,
            upload_profile_cover=not args.no_profile_cover,
            auto_comment_poll=not args.no_comment_poll,
            force_compilation=args.force_compilation,
            yt_compilation_min_seconds=min_secs,
        )
    except Exception as e:
        logger.exception("Pipeline failed with unhandled exception: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
