"""Generates high-visibility, studio-grade Reddit post card banners for viral TikTok video hooks."""

from __future__ import annotations

import logging
import math
import random
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from src.config import config

logger = logging.getLogger(__name__)


def _discover_montserrat_fonts() -> List[str]:
    """Searches common Linux/Windows font directories for Montserrat ExtraBold/Bold/SemiBold."""
    found: List[str] = []
    search_roots = [
        config.fonts_dir,
        Path("/usr/share/fonts/opentype/montserrat"),
        Path("/usr/share/fonts/truetype/montserrat"),
        Path("/usr/share/fonts"),
    ]
    preferred_names = [
        "Montserrat-ExtraBold.ttf",
        "Montserrat-ExtraBold.otf",
        "Montserrat-Bold.ttf",
        "Montserrat-Bold.otf",
        "Montserrat-SemiBold.ttf",
        "Montserrat-SemiBold.otf",
    ]
    for root in search_roots[:3]:
        if root and root.exists():
            for name in preferred_names:
                candidate = root / name
                if candidate.exists() and str(candidate) not in found:
                    found.append(str(candidate))
    if not found and search_roots[3].exists():
        try:
            for p in sorted(search_roots[3].rglob("*Montserrat*")):
                if p.suffix.lower() in (".ttf", ".otf") and ("Bold" in p.name or "ExtraBold" in p.name):
                    found.append(str(p))
        except Exception:
            pass
    return found


def _load_font(
    font_path: Optional[Path],
    size: int,
    weight: str = "bold",
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Attempts to load a crisp TrueType/OpenType font, falling back to system or default fonts."""
    candidates: List[str] = []
    if font_path and font_path.exists():
        candidates.append(str(font_path))

    montserrat_fonts = _discover_montserrat_fonts()
    if weight == "extrabold":
        candidates.extend([f for f in montserrat_fonts if "ExtraBold" in f])
        candidates.extend([f for f in montserrat_fonts if "Bold" in f and "SemiBold" not in f])
    elif weight == "semibold":
        candidates.extend([f for f in montserrat_fonts if "SemiBold" in f])
        candidates.extend([f for f in montserrat_fonts if "Bold" in f])
    else:
        candidates.extend([f for f in montserrat_fonts if "Bold" in f and "ExtraBold" not in f])
        candidates.extend(montserrat_fonts)

    candidates.extend([
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:\\Windows\\Fonts\\segoeuib.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
        "C:\\Windows\\Fonts\\segoeui.ttf",
        "Arial Bold",
    ])

    for c in candidates:
        try:
            return ImageFont.truetype(c, size)
        except Exception:
            continue

    return ImageFont.load_default()


def _text_size(font: ImageFont.ImageFont, text: str) -> Tuple[int, int]:
    """Measures rendered width and height of text safely across Pillow versions."""
    try:
        bbox = font.getbbox(text)
        return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])
    except Exception:
        return len(text) * 18, 24


def _wrap_text(text: str, font: ImageFont.ImageFont, max_width: int) -> List[str]:
    """Word-wraps text so each line fits within max_width pixels."""
    words = text.strip().split()
    if not words:
        return []

    lines: List[str] = []
    current_line: List[str] = []

    for word in words:
        test_line = " ".join(current_line + [word])
        w, _ = _text_size(font, test_line)
        if w <= max_width:
            current_line.append(word)
        else:
            if current_line:
                lines.append(" ".join(current_line))
                current_line = [word]
            else:
                lines.append(word)
                current_line = []

    if current_line:
        lines.append(" ".join(current_line))

    return lines


def _draw_snoo_avatar(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int) -> None:
    """Draws a crisp vector Reddit Snoo alien icon inside an orange circle."""
    reddit_orange = (255, 69, 0, 255)
    ring_highlight = (255, 110, 50, 255)
    white = (255, 255, 255, 255)

    # Outer orange circle
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=reddit_orange, outline=ring_highlight, width=max(2, r // 20))

    # Antenna stem + ball
    stem_top_x = cx + int(r * 0.24)
    stem_top_y = cy - int(r * 0.62)
    draw.line(
        [(cx, cy - int(r * 0.22)), (cx + int(r * 0.08), cy - int(r * 0.56)), (stem_top_x, stem_top_y)],
        fill=white,
        width=max(3, int(r * 0.09)),
    )
    ball_r = max(4, int(r * 0.13))
    draw.ellipse(
        [stem_top_x - ball_r, stem_top_y - ball_r, stem_top_x + ball_r, stem_top_y + ball_r],
        fill=white,
    )

    # Ears
    ear_r = max(4, int(r * 0.17))
    ear_y = cy + int(r * 0.04)
    for side in (-1, 1):
        ear_x = cx + side * int(r * 0.54)
        draw.ellipse([ear_x - ear_r, ear_y - ear_r, ear_x + ear_r, ear_y + ear_r], fill=white)

    # Oval head
    head_rx = int(r * 0.54)
    head_ry = int(r * 0.40)
    head_cy = cy + int(r * 0.12)
    draw.ellipse(
        [cx - head_rx, head_cy - head_ry, cx + head_rx, head_cy + head_ry],
        fill=white,
    )

    # Eyes
    eye_r = max(3, int(r * 0.11))
    eye_y = head_cy - int(r * 0.03)
    for side in (-1, 1):
        eye_x = cx + side * int(r * 0.21)
        draw.ellipse([eye_x - eye_r, eye_y - eye_r, eye_x + eye_r, eye_y + eye_r], fill=reddit_orange)

    # Smile arc
    smile_rx = int(r * 0.24)
    smile_ry = int(r * 0.14)
    smile_cy = head_cy + int(r * 0.13)
    draw.arc(
        [cx - smile_rx, smile_cy - smile_ry, cx + smile_rx, smile_cy + smile_ry],
        start=15,
        end=165,
        fill=reddit_orange,
        width=max(3, int(r * 0.08)),
    )


def _draw_verified_badge(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int) -> None:
    """Draws a crisp blue verified checkmark badge."""
    blue = (29, 155, 240, 255)
    white = (255, 255, 255, 255)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=blue)

    p1 = (cx - int(r * 0.42), cy + int(r * 0.02))
    p2 = (cx - int(r * 0.10), cy + int(r * 0.34))
    p3 = (cx + int(r * 0.45), cy - int(r * 0.30))
    draw.line([p1, p2, p3], fill=white, width=max(3, int(r * 0.22)), joint="curve")


def _draw_star_polygon(cx: float, cy: float, outer_r: float, inner_r: float, points: int = 5) -> List[Tuple[float, float]]:
    """Computes vertices for a star polygon."""
    verts: List[Tuple[float, float]] = []
    for i in range(points * 2):
        angle = math.radians(-90 + i * (180.0 / points))
        rad = outer_r if i % 2 == 0 else inner_r
        verts.append((cx + rad * math.cos(angle), cy + rad * math.sin(angle)))
    return verts


def _draw_reddit_award_badge(draw: ImageDraw.ImageDraw, kind: str, cx: int, cy: int, r: int) -> None:
    """Draws a vibrant, recognizable vector Reddit award badge centered at (cx, cy)."""
    white = (255, 255, 255, 255)
    outline_w = max(2, r // 10)

    if kind == "gold":
        # Golden Coin + White 5-point Star
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 193, 7, 255), outline=(224, 142, 0, 255), width=outline_w)
        star = _draw_star_polygon(cx, cy, r * 0.62, r * 0.27, 5)
        draw.polygon(star, fill=white)

    elif kind == "platinum":
        # Cyan/Diamond Gem Badge
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(0, 194, 255, 255), outline=(0, 140, 204, 255), width=outline_w)
        diamond = [
            (cx, cy - int(r * 0.62)),
            (cx + int(r * 0.56), cy - int(r * 0.08)),
            (cx, cy + int(r * 0.62)),
            (cx - int(r * 0.56), cy - int(r * 0.08)),
        ]
        draw.polygon(diamond, fill=white)
        inner_facet = [
            (cx, cy - int(r * 0.34)),
            (cx + int(r * 0.28), cy - int(r * 0.08)),
            (cx, cy + int(r * 0.28)),
            (cx - int(r * 0.28), cy - int(r * 0.08)),
        ]
        draw.polygon(inner_facet, fill=(180, 240, 255, 255))

    elif kind == "heart":
        # Wholesome Heart Award
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 59, 92, 255), outline=(214, 28, 65, 255), width=outline_w)
        hr = int(r * 0.28)
        hy = cy - int(r * 0.10)
        draw.ellipse([cx - hr * 2 + int(r * 0.04), hy - hr, cx + int(r * 0.04), hy + hr], fill=white)
        draw.ellipse([cx - int(r * 0.04), hy - hr, cx + hr * 2 - int(r * 0.04), hy + hr], fill=white)
        draw.polygon(
            [
                (cx - int(r * 0.50), hy + int(r * 0.08)),
                (cx + int(r * 0.50), hy + int(r * 0.08)),
                (cx, cy + int(r * 0.54)),
            ],
            fill=white,
        )

    elif kind == "fire":
        # Trending Flame Award
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 87, 0, 255), outline=(214, 58, 0, 255), width=outline_w)
        outer_flame = [
            (cx, cy - int(r * 0.62)),
            (cx + int(r * 0.42), cy + int(r * 0.06)),
            (cx + int(r * 0.30), cy + int(r * 0.48)),
            (cx, cy + int(r * 0.56)),
            (cx - int(r * 0.30), cy + int(r * 0.48)),
            (cx - int(r * 0.42), cy + int(r * 0.06)),
        ]
        draw.polygon(outer_flame, fill=(255, 232, 102, 255))
        inner_flame = [
            (cx, cy - int(r * 0.24)),
            (cx + int(r * 0.20), cy + int(r * 0.22)),
            (cx, cy + int(r * 0.46)),
            (cx - int(r * 0.20), cy + int(r * 0.22)),
        ]
        draw.polygon(inner_flame, fill=white)

    elif kind == "crown":
        # Royal Crown / Top Post Award
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(139, 92, 246, 255), outline=(109, 40, 217, 255), width=outline_w)
        crown = [
            (cx - int(r * 0.52), cy + int(r * 0.36)),
            (cx - int(r * 0.56), cy - int(r * 0.22)),
            (cx - int(r * 0.22), cy + int(r * 0.06)),
            (cx, cy - int(r * 0.44)),
            (cx + int(r * 0.22), cy + int(r * 0.06)),
            (cx + int(r * 0.56), cy - int(r * 0.22)),
            (cx + int(r * 0.52), cy + int(r * 0.36)),
        ]
        draw.polygon(crown, fill=(255, 224, 102, 255))

    else:
        # Silver Shield Award
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(148, 163, 184, 255), outline=(100, 116, 139, 255), width=outline_w)
        star = _draw_star_polygon(cx, cy, r * 0.56, r * 0.25, 5)
        draw.polygon(star, fill=white)


def _draw_up_arrow(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: Tuple[int, int, int, int]) -> None:
    """Draws a crisp thick upward Reddit upvote arrow."""
    half = size // 2
    stem_w = max(4, int(size * 0.34)) // 2
    pts = [
        (cx, cy - half),
        (cx + half, cy + int(size * 0.04)),
        (cx + stem_w, cy + int(size * 0.04)),
        (cx + stem_w, cy + half),
        (cx - stem_w, cy + half),
        (cx - stem_w, cy + int(size * 0.04)),
        (cx - half, cy + int(size * 0.04)),
    ]
    draw.polygon(pts, fill=color)


def _draw_down_arrow(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: Tuple[int, int, int, int]) -> None:
    """Draws a crisp thick downward Reddit downvote arrow."""
    half = size // 2
    stem_w = max(4, int(size * 0.34)) // 2
    pts = [
        (cx, cy + half),
        (cx + half, cy - int(size * 0.04)),
        (cx + stem_w, cy - int(size * 0.04)),
        (cx + stem_w, cy - half),
        (cx - stem_w, cy - half),
        (cx - stem_w, cy - int(size * 0.04)),
        (cx - half, cy - int(size * 0.04)),
    ]
    draw.polygon(pts, fill=color)


def _draw_comment_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: Tuple[int, int, int, int]) -> None:
    """Draws a clean vector speech bubble icon (avoids missing Linux emoji fonts)."""
    w = int(size * 1.05)
    h = int(size * 0.78)
    x0 = cx - w // 2
    y0 = cy - h // 2 - int(size * 0.06)
    x1 = x0 + w
    y1 = y0 + h
    stroke = max(3, size // 9)
    draw.rounded_rectangle([x0, y0, x1, y1], radius=max(6, size // 4), outline=color, width=stroke)
    tail = [
        (x0 + int(w * 0.22), y1 - stroke),
        (x0 + int(w * 0.16), y1 + int(size * 0.22)),
        (x0 + int(w * 0.46), y1 - stroke),
    ]
    draw.polygon(tail, fill=color)


def _draw_share_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: Tuple[int, int, int, int]) -> None:
    """Draws a clean vector forward share arrow icon."""
    half = size // 2
    pts = [
        (cx + half, cy - int(size * 0.08)),
        (cx + int(size * 0.04), cy - half),
        (cx + int(size * 0.04), cy - int(size * 0.22)),
        (cx - int(size * 0.36), cy - int(size * 0.16)),
        (cx - half, cy + int(size * 0.38)),
        (cx - int(size * 0.18), cy + int(size * 0.10)),
        (cx + int(size * 0.04), cy + int(size * 0.08)),
        (cx + int(size * 0.04), cy + int(size * 0.34)),
    ]
    draw.polygon(pts, fill=color)


def generate_reddit_card(
    title: str,
    subreddit: str = "r/AITAH",
    part_num: int = 1,
    category: str = "aitah",
    output_path: Optional[Path] = None,
    canvas_size: Tuple[int, int] = (1080, 1920),
    tiktok_handle: Optional[str] = None,
) -> Path:
    """Renders a high-visibility, studio-grade 2x-supersampled Reddit post card banner.

    - Canvas: 1080x1920 transparent PNG (rendered internally at 2x & LANCZOS downsampled)
    - Card: Large, bold crisp white card with deep drop shadow in the center-upper Safe Zone
    - Header: Vector Reddit Snoo avatar, TikTok handle (e.g. 1jevan1) + verified checkmark,
      subreddit tag, vibrant vector Reddit award badges row, and bold PART 1 / PART 2 pill
    - Footer: Vector upvote/downvote, comments, share pills, and subtle @handle watermark
    """
    handle_clean = (tiktok_handle or config.tiktok_handle or "1jevan1").strip().lstrip("@")

    # Supersample at 2x for razor-sharp anti-aliased curves, badges, and text
    S = 2
    canvas_w, canvas_h = canvas_size
    hi_w, hi_h = canvas_w * S, canvas_h * S

    img_hi = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img_hi)

    # Fonts (scaled by S)
    handle_font = _load_font(None, size=36 * S, weight="extrabold")
    sub_font = _load_font(None, size=24 * S, weight="semibold")
    part_font = _load_font(None, size=23 * S, weight="extrabold")
    award_font = _load_font(None, size=20 * S, weight="bold")
    title_font = _load_font(config.fonts_dir / "Montserrat-ExtraBold.ttf", size=46 * S, weight="extrabold")
    action_font = _load_font(None, size=26 * S, weight="bold")
    watermark_font = _load_font(None, size=23 * S, weight="semibold")

    # Clean subreddit label
    sub_clean = subreddit.strip()
    if not sub_clean.startswith("r/"):
        sub_clean = f"r/{sub_clean}"

    # Clean story title (strip redundant part tags and cap overly long titles)
    title_clean = title.strip()
    for tag in ("[Part 1]", "[part 1]", "[Part 2]", "[part 2]"):
        title_clean = title_clean.replace(tag, "").strip()
    if len(title_clean) > 155:
        title_clean = title_clean[:152].rstrip() + "..."

    # Card dimensions (at 2x) — supports both 9:16 vertical and 16:9 widescreen canvases
    is_landscape = canvas_w > canvas_h
    card_w = (min(1320, int(canvas_w * 0.72)) if is_landscape else 980) * S
    card_x = (hi_w - card_w) // 2
    pad_x = (46 if is_landscape else 38) * S
    pad_y = (38 if is_landscape else 34) * S
    max_text_w = card_w - (pad_x * 2)

    wrapped_lines = _wrap_text(title_clean, title_font, max_text_w)
    if len(wrapped_lines) > 5:
        wrapped_lines = wrapped_lines[:4] + [wrapped_lines[4].rstrip(". ") + "..."]

    line_height = 58 * S
    title_total_h = max(line_height, len(wrapped_lines) * line_height)

    header_h = 88 * S
    gap_after_header = 26 * S
    gap_before_divider = 24 * S
    gap_after_divider = 20 * S
    footer_h = 54 * S

    card_h = (
        pad_y
        + header_h
        + gap_after_header
        + title_total_h
        + gap_before_divider
        + gap_after_divider
        + footer_h
        + pad_y
    )

    # Center-upper focal placement for 9:16 vertical; true center for 16:9 widescreen
    if is_landscape:
        card_y = max(60 * S, (hi_h - card_h) // 2)
    else:
        card_y = max(420 * S, (hi_h // 2) - (card_h // 2) - (100 * S))

    # Color Palette (High-Contrast Crisp Reddit White Card)
    card_bg = (255, 255, 255, 252)
    card_border = (226, 232, 240, 255)
    ink_dark = (15, 20, 25, 255)
    ink_muted = (83, 100, 113, 255)
    reddit_orange = (255, 69, 0, 255)
    part2_blue = (37, 99, 235, 255)
    divider_color = (226, 232, 240, 255)
    pill_bg = (241, 245, 249, 255)
    pill_border = (226, 232, 240, 255)
    upvote_pill_bg = (255, 242, 236, 255)
    upvote_pill_border = (255, 214, 196, 255)
    icon_slate = (71, 85, 105, 255)

    # 1. Multi-layer soft floating drop shadow
    for expand, offset_y, alpha in ((18 * S, 16 * S, 45), (10 * S, 10 * S, 70), (4 * S, 5 * S, 95)):
        draw.rounded_rectangle(
            [
                card_x - expand // 2,
                card_y + offset_y - expand // 4,
                card_x + card_w + expand // 2,
                card_y + card_h + offset_y + expand // 3,
            ],
            radius=36 * S,
            fill=(0, 0, 0, alpha),
        )

    # 2. Main crisp white card
    draw.rounded_rectangle(
        [card_x, card_y, card_x + card_w, card_y + card_h],
        radius=32 * S,
        fill=card_bg,
        outline=card_border,
        width=2 * S,
    )

    # 3. Header row
    cur_x = card_x + pad_x
    cur_y = card_y + pad_y

    # Vector Reddit Snoo Avatar (84x84px at 1x)
    avatar_r = 42 * S
    avatar_cx = cur_x + avatar_r
    avatar_cy = cur_y + avatar_r
    _draw_snoo_avatar(draw, avatar_cx, avatar_cy, avatar_r)

    # Top-right badge pill (filled for maximum pop)
    if part_num == 1:
        badge_label = "PART 1"
        b_fill = reddit_orange
    elif part_num >= 2:
        badge_label = f"PART {part_num}"
        b_fill = part2_blue
    else:
        badge_label = "FULL STORY"
        b_fill = reddit_orange
    b_tw, b_th = _text_size(part_font, badge_label)
    b_w = b_tw + 32 * S
    b_h = 42 * S
    b_x = card_x + card_w - pad_x - b_w
    b_y = cur_y + 4 * S
    draw.rounded_rectangle(
        [b_x, b_y, b_x + b_w, b_y + b_h],
        radius=21 * S,
        fill=b_fill,
    )
    draw.text(
        (b_x + (b_w - b_tw) // 2, b_y + (b_h - b_th) // 2 - 2 * S),
        badge_label,
        fill=(255, 255, 255, 255),
        font=part_font,
    )

    # Handle row: 1jevan1 + Verified Checkmark + • r/Subreddit
    text_x = cur_x + (avatar_r * 2) + 20 * S
    handle_y = cur_y + 2 * S
    draw.text((text_x, handle_y), handle_clean, fill=ink_dark, font=handle_font)
    h_tw, h_th = _text_size(handle_font, handle_clean)

    ver_r = 15 * S
    ver_cx = text_x + h_tw + 12 * S + ver_r
    ver_cy = handle_y + h_th // 2 + 4 * S
    _draw_verified_badge(draw, ver_cx, ver_cy, ver_r)

    # Subreddit label right beside verified badge (if space allows)
    sub_x = ver_cx + ver_r + 14 * S
    sub_label = f"• {sub_clean}"
    s_tw, s_th = _text_size(sub_font, sub_label)
    if sub_x + s_tw < b_x - 16 * S:
        draw.text((sub_x, handle_y + 10 * S), sub_label, fill=ink_muted, font=sub_font)

    # Second header row: Colorful Vector Reddit Award Badges
    badge_row_y = cur_y + 52 * S
    award_r = 16 * S
    award_spacing = 10 * S
    award_types = ["gold", "platinum", "heart", "fire", "crown"]
    ax = text_x + award_r
    ay = badge_row_y + award_r
    for kind in award_types:
        _draw_reddit_award_badge(draw, kind, ax, ay, award_r)
        ax += (award_r * 2) + award_spacing

    # Subtle "+14 Awards" pill beside badges
    award_extra = f"+{random.randint(12, 29)}"
    aw_tw, aw_th = _text_size(award_font, award_extra)
    aw_pill_x = ax - award_r + 2 * S
    aw_pill_w = aw_tw + 20 * S
    aw_pill_h = 30 * S
    aw_pill_y = ay - aw_pill_h // 2
    draw.rounded_rectangle(
        [aw_pill_x, aw_pill_y, aw_pill_x + aw_pill_w, aw_pill_y + aw_pill_h],
        radius=15 * S,
        fill=pill_bg,
        outline=pill_border,
        width=1 * S,
    )
    draw.text(
        (aw_pill_x + (aw_pill_w - aw_tw) // 2, aw_pill_y + (aw_pill_h - aw_th) // 2 - 2 * S),
        award_extra,
        fill=ink_muted,
        font=award_font,
    )

    # 4. Big, bold Title Block
    title_start_y = cur_y + header_h + gap_after_header
    for i, line in enumerate(wrapped_lines):
        line_y = title_start_y + (i * line_height)
        draw.text((cur_x, line_y), line, fill=ink_dark, font=title_font)

    # 5. Subtle horizontal divider
    divider_y = title_start_y + title_total_h + gap_before_divider
    draw.line([(cur_x, divider_y), (card_x + card_w - pad_x, divider_y)], fill=divider_color, width=2 * S)

    # 6. Footer Action Bar (all crisp vector icons!)
    footer_y = divider_y + gap_after_divider
    pill_cy = footer_y + footer_h // 2

    upvote_val = f"{random.randint(15, 38)}.{random.randint(1, 9)}k"
    comment_val = f"{random.randint(1, 4)}.{random.randint(1, 9)}k"

    # Upvotes pill
    up_tw, up_th = _text_size(action_font, upvote_val)
    icon_sz = 24 * S
    up_w = 20 * S + icon_sz + 12 * S + up_tw + 14 * S + 2 * S + 14 * S + icon_sz + 20 * S
    draw.rounded_rectangle(
        [cur_x, footer_y, cur_x + up_w, footer_y + footer_h],
        radius=footer_h // 2,
        fill=upvote_pill_bg,
        outline=upvote_pill_border,
        width=2 * S,
    )
    _draw_up_arrow(draw, cur_x + 20 * S + icon_sz // 2, pill_cy, icon_sz, reddit_orange)
    up_text_x = cur_x + 20 * S + icon_sz + 12 * S
    draw.text((up_text_x, pill_cy - up_th // 2 - 3 * S), upvote_val, fill=reddit_orange, font=action_font)
    sep_x = up_text_x + up_tw + 14 * S
    draw.line([(sep_x, footer_y + 12 * S), (sep_x, footer_y + footer_h - 12 * S)], fill=upvote_pill_border, width=2 * S)
    _draw_down_arrow(draw, sep_x + 14 * S + icon_sz // 2, pill_cy, icon_sz, icon_slate)

    # Comments pill
    com_x = cur_x + up_w + 16 * S
    com_tw, com_th = _text_size(action_font, comment_val)
    com_w = 22 * S + icon_sz + 12 * S + com_tw + 24 * S
    draw.rounded_rectangle(
        [com_x, footer_y, com_x + com_w, footer_y + footer_h],
        radius=footer_h // 2,
        fill=pill_bg,
        outline=pill_border,
        width=2 * S,
    )
    _draw_comment_icon(draw, com_x + 22 * S + icon_sz // 2, pill_cy, icon_sz, icon_slate)
    draw.text(
        (com_x + 22 * S + icon_sz + 12 * S, pill_cy - com_th // 2 - 3 * S),
        comment_val,
        fill=ink_dark,
        font=action_font,
    )

    # Share pill
    sh_x = com_x + com_w + 16 * S
    sh_label = "Share"
    sh_tw, sh_th = _text_size(action_font, sh_label)
    sh_w = 22 * S + icon_sz + 10 * S + sh_tw + 24 * S
    draw.rounded_rectangle(
        [sh_x, footer_y, sh_x + sh_w, footer_y + footer_h],
        radius=footer_h // 2,
        fill=pill_bg,
        outline=pill_border,
        width=2 * S,
    )
    _draw_share_icon(draw, sh_x + 22 * S + icon_sz // 2, pill_cy, icon_sz, icon_slate)
    draw.text(
        (sh_x + 22 * S + icon_sz + 10 * S, pill_cy - sh_th // 2 - 3 * S),
        sh_label,
        fill=ink_dark,
        font=action_font,
    )

    # Right-aligned subtle TikTok handle watermark (@1jevan1)
    wm_label = f"@{handle_clean}"
    wm_tw, wm_th = _text_size(watermark_font, wm_label)
    wm_x = card_x + card_w - pad_x - wm_tw
    if wm_x > sh_x + sh_w + 14 * S:
        draw.text((wm_x, pill_cy - wm_th // 2 - 2 * S), wm_label, fill=ink_muted, font=watermark_font)

    # Downsample cleanly from 2x to 1080x1920 with LANCZOS anti-aliasing
    final_img = img_hi.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)

    if output_path is None:
        output_path = config.temp_dir / f"reddit_card_part{part_num}.png"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(str(output_path), "PNG")
    logger.info("Generated high-visibility Reddit Card graphic (%s) at: %s", wm_label, output_path)

    return output_path


def generate_tiktok_profile_cover(
    title: str,
    part_num: int = 1,
    subreddit: str = "r/AITAH",
    category: str = "aitah",
    output_path: Optional[Path] = None,
    base_frame_path: Optional[Path] = None,
    tiktok_handle: Optional[str] = None,
    canvas_size: Tuple[int, int] = (1080, 1920),
) -> Path:
    """Generates a profile-grid-only TikTok cover with a large scannable PART 1 / PART 2 badge.

    This image is ONLY uploaded as the TikTok cover (profile thumbnail) and is NOT baked into
    the video itself, preserving the clean in-video aesthetic while making Part 1 / Part 2
    instantly identifiable on the 3-column mobile profile grid.
    """
    canvas_w, canvas_h = canvas_size
    if output_path is None:
        output_path = config.output_dir / f"tiktok_profile_cover_part{part_num}.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Start from the actual opening video frame (background + normal Reddit card) if available
    if base_frame_path and Path(base_frame_path).exists():
        with Image.open(base_frame_path) as raw:
            base = raw.convert("RGBA").resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
    else:
        # Fallback: sleek dark gradient backdrop + freshly rendered Reddit card
        base = Image.new("RGBA", (canvas_w, canvas_h), (18, 24, 38, 255))
        card_tmp = output_path.parent / f"_tmp_cover_card_p{part_num}.png"
        try:
            generate_reddit_card(
                title=title,
                subreddit=subreddit,
                part_num=part_num,
                category=category,
                output_path=card_tmp,
                canvas_size=canvas_size,
                tiktok_handle=tiktok_handle,
            )
            with Image.open(card_tmp) as card_img:
                base.alpha_composite(card_img.convert("RGBA"))
        finally:
            if card_tmp.exists():
                card_tmp.unlink(missing_ok=True)

    # 2. Supersampled bold profile badge placed inside the 3:4 profile grid crop safe zone
    #    (above the Reddit card so it never covers the card title and is never cropped on mobile)
    S = 2
    overlay_hi = Image.new("RGBA", (canvas_w * S, canvas_h * S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay_hi)

    if part_num == 1:
        badge_text = "PART 1"
        badge_fill = (255, 69, 0, 255)        # Vibrant Reddit Orange-Red
        badge_glow = (255, 130, 60, 255)
    elif part_num >= 2:
        badge_text = f"PART {part_num}"
        badge_fill = (37, 99, 235, 255)       # Electric Royal Blue
        badge_glow = (96, 165, 250, 255)
    else:
        badge_text = "FULL STORY"
        badge_fill = (220, 38, 38, 255)       # Crisp Crimson
        badge_glow = (248, 113, 113, 255)

    badge_font = _load_font(
        config.fonts_dir / "Montserrat-ExtraBold.ttf",
        size=74 * S,
        weight="extrabold",
    )
    tw, th = _text_size(badge_font, badge_text)
    pill_w = max(440 * S, tw + 110 * S)
    pill_h = max(124 * S, th + 54 * S)
    pill_x = (canvas_w * S - pill_w) // 2
    # Position at y=340px (1x): safely below TikTok's 3:4 grid top crop (~240px) and above the card (~560px)
    pill_y = 335 * S
    radius = pill_h // 2

    # Deep floating shadow for legibility on any bright/busy cooking frame
    for expand, off_y, alpha in ((22 * S, 16 * S, 95), (12 * S, 10 * S, 130), (4 * S, 5 * S, 160)):
        draw.rounded_rectangle(
            [
                pill_x - expand // 2,
                pill_y + off_y - expand // 3,
                pill_x + pill_w + expand // 2,
                pill_y + pill_h + off_y + expand // 3,
            ],
            radius=radius + expand // 4,
            fill=(0, 0, 0, alpha),
        )

    # Outer crisp white stroke + vibrant filled pill
    draw.rounded_rectangle(
        [pill_x - 6 * S, pill_y - 6 * S, pill_x + pill_w + 6 * S, pill_y + pill_h + 6 * S],
        radius=radius + 6 * S,
        fill=(255, 255, 255, 255),
    )
    draw.rounded_rectangle(
        [pill_x, pill_y, pill_x + pill_w, pill_y + pill_h],
        radius=radius,
        fill=badge_fill,
        outline=badge_glow,
        width=4 * S,
    )

    # Crisp centered ExtraBold white label with subtle text shadow
    text_x = pill_x + (pill_w - tw) // 2
    text_y = pill_y + (pill_h - th) // 2 - 6 * S
    draw.text((text_x + 3 * S, text_y + 4 * S), badge_text, fill=(0, 0, 0, 120), font=badge_font)
    draw.text((text_x, text_y), badge_text, fill=(255, 255, 255, 255), font=badge_font)

    overlay = overlay_hi.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
    base.alpha_composite(overlay)

    # Save as PNG or JPEG depending on extension
    if output_path.suffix.lower() in (".jpg", ".jpeg"):
        base.convert("RGB").save(str(output_path), "JPEG", quality=94)
    else:
        base.save(str(output_path), "PNG")

    logger.info("Generated TikTok profile-only cover (%s) at: %s", badge_text, output_path)
    return output_path


def generate_chapter_card(
    story_index: int,
    total_stories: int,
    title: str,
    subreddit: str = "r/AITAH",
    output_path: Optional[Path] = None,
    canvas_size: Tuple[int, int] = (1920, 1080),
) -> Path:
    """Generates a clean 16:9 chapter transition card for YouTube long-form compilations."""
    w, h = canvas_size
    if output_path is None:
        output_path = config.temp_dir / f"chapter_card_{story_index}.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    img = Image.new("RGBA", (w, h), (13, 18, 30, 255))
    draw = ImageDraw.Draw(img)

    # Subtle layered dark studio gradient bands
    for band_y in range(0, h, 8):
        ratio = band_y / max(1, h)
        r = int(12 + 16 * ratio)
        g = int(16 + 18 * ratio)
        b = int(28 + 26 * ratio)
        draw.rectangle([0, band_y, w, band_y + 8], fill=(r, g, b, 255))

    label_font = _load_font(config.fonts_dir / "Montserrat-ExtraBold.ttf", size=44, weight="extrabold")
    sub_font = _load_font(None, size=32, weight="semibold")
    title_font = _load_font(config.fonts_dir / "Montserrat-ExtraBold.ttf", size=62, weight="extrabold")

    sub_clean = subreddit.strip()
    if not sub_clean.startswith("r/"):
        sub_clean = f"r/{sub_clean}"

    # Top chapter pill
    pill_text = f"STORY {story_index} OF {total_stories}"
    ptw, pth = _text_size(label_font, pill_text)
    pill_w = ptw + 72
    pill_h = pth + 34
    pill_x = (w - pill_w) // 2
    pill_y = 220
    draw.rounded_rectangle(
        [pill_x, pill_y, pill_x + pill_w, pill_y + pill_h],
        radius=pill_h // 2,
        fill=(255, 69, 0, 255),
    )
    draw.text((pill_x + (pill_w - ptw) // 2, pill_y + (pill_h - pth) // 2 - 4), pill_text, fill=(255, 255, 255, 255), font=label_font)

    # Subreddit tag
    stw, sth = _text_size(sub_font, sub_clean)
    draw.text(((w - stw) // 2, pill_y + pill_h + 28), sub_clean, fill=(148, 163, 184, 255), font=sub_font)

    # Centered wrapped story title
    clean_title = title.strip()
    if len(clean_title) > 130:
        clean_title = clean_title[:127].rstrip() + "..."
    lines = _wrap_text(clean_title, title_font, max_width=int(w * 0.78))[:4]
    line_h = 82
    start_y = pill_y + pill_h + 110
    for idx, line in enumerate(lines):
        ltw, _ = _text_size(title_font, line)
        draw.text(((w - ltw) // 2, start_y + idx * line_h), line, fill=(255, 255, 255, 255), font=title_font)

    img.convert("RGB").save(str(output_path), "PNG")
    return output_path


def generate_youtube_thumbnail(
    lead_title: str,
    story_count: int,
    total_minutes: int,
    subreddit: str = "r/AITAH",
    output_path: Optional[Path] = None,
    background_frame_path: Optional[Path] = None,
    tiktok_handle: Optional[str] = None,
) -> Path:
    """Generates a high-CTR 1280x720 YouTube compilation thumbnail."""
    w, h = 1280, 720
    if output_path is None:
        output_path = config.output_dir / "youtube_compilation_thumbnail.jpg"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Background canvas
    if background_frame_path and Path(background_frame_path).exists():
        with Image.open(background_frame_path) as raw:
            bg = raw.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
        # Darken slightly so the white Reddit card and bright badges pop
        dim = Image.new("RGBA", (w, h), (10, 14, 24, 150))
        bg.alpha_composite(dim)
    else:
        bg = Image.new("RGBA", (w, h), (16, 22, 36, 255))
        draw_bg = ImageDraw.Draw(bg)
        for y in range(0, h, 6):
            ratio = y / h
            draw_bg.rectangle(
                [0, y, w, y + 6],
                fill=(int(18 + 26 * ratio), int(20 + 18 * ratio), int(38 + 24 * ratio), 255),
            )

    # 2. Render crisp widescreen Reddit Card for the lead hook story
    card_tmp = output_path.parent / "_tmp_yt_thumb_card.png"
    try:
        generate_reddit_card(
            title=lead_title,
            subreddit=subreddit,
            part_num=0,
            category="aitah",
            output_path=card_tmp,
            canvas_size=(1920, 1080),
            tiktok_handle=tiktok_handle,
        )
        with Image.open(card_tmp) as card_img:
            card_resized = card_img.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
            bg.alpha_composite(card_resized)
    finally:
        if card_tmp.exists():
            card_tmp.unlink(missing_ok=True)

    draw = ImageDraw.Draw(bg)
    top_font = _load_font(config.fonts_dir / "Montserrat-ExtraBold.ttf", size=44, weight="extrabold")
    bot_font = _load_font(config.fonts_dir / "Montserrat-ExtraBold.ttf", size=34, weight="extrabold")

    # 3. Top-center bold marathon banner
    top_label = f"{max(1, total_minutes)}+ MIN REDDIT STORIES"
    ttw, tth = _text_size(top_font, top_label)
    tw_box = ttw + 70
    th_box = tth + 30
    tx = (w - tw_box) // 2
    ty = 26
    draw.rounded_rectangle([tx - 4, ty - 4, tx + tw_box + 4, ty + th_box + 4], radius=th_box // 2 + 4, fill=(255, 255, 255, 255))
    draw.rounded_rectangle([tx, ty, tx + tw_box, ty + th_box], radius=th_box // 2, fill=(239, 68, 68, 255))
    draw.text((tx + (tw_box - ttw) // 2, ty + (th_box - tth) // 2 - 4), top_label, fill=(255, 255, 255, 255), font=top_font)

    # 4. Bottom-center story count badge
    bot_label = f"{story_count} INSANE STORIES • FULL COMPILATION"
    btw, bth = _text_size(bot_font, bot_label)
    bw_box = btw + 64
    bh_box = bth + 26
    bx = (w - bw_box) // 2
    by = h - bh_box - 28
    draw.rounded_rectangle([bx, by, bx + bw_box, by + bh_box], radius=bh_box // 2, fill=(250, 204, 21, 255))
    draw.text((bx + (bw_box - btw) // 2, by + (bh_box - bth) // 2 - 3), bot_label, fill=(15, 20, 25, 255), font=bot_font)

    if output_path.suffix.lower() in (".jpg", ".jpeg"):
        bg.convert("RGB").save(str(output_path), "JPEG", quality=92)
    else:
        bg.save(str(output_path), "PNG")

    logger.info("Generated YouTube 1280x720 compilation thumbnail at: %s", output_path)
    return output_path
