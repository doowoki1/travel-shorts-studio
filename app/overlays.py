"""Pillow 로 만드는 합성 소재: 사람 실루엣(무료 데모), 안개/김 텍스처, 반짝임 스프라이트,
`광고` 배지, 한 줄 자막 PNG 오버레이."""
from __future__ import annotations

import math
import random
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config

_FONT_CANDIDATES = [
    config.FONTS_DIR / "NotoSansKR-Bold.otf",
    Path("C:/Windows/Fonts/malgunbd.ttf"),
    Path("C:/Windows/Fonts/malgun.ttf"),
    Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
    Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def find_font_path() -> Path | None:
    env = config.env_value("TSS_FONT")
    if env and Path(env).exists():
        return Path(env)
    for p in _FONT_CANDIDATES:
        try:
            if p.exists():
                return p
        except OSError:
            continue
    return None


def load_font(size: int) -> ImageFont.FreeTypeFont:
    path = find_font_path()
    if path:
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            pass
    return ImageFont.load_default()


def _cache_file(name: str) -> Path:
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return config.CACHE_DIR / name


# --------------------------------------------------------------------------- #
# 사람 넣기 (무료 데모: 자연스러운 실루엣 오버레이)
# --------------------------------------------------------------------------- #
def _draw_figure(draw: ImageDraw.ImageDraw, cx: int, bottom: int, height: int,
                 color: tuple[int, int, int, int], *, hair: str = "short", lean: int = 0) -> None:
    """뒷모습 서 있는 사람 실루엣 (머리·목·어깨·몸통·팔·다리)."""
    U = float(height)
    top = bottom - U
    hx = cx + lean
    # 머리
    head_w, head_h = 0.092 * U, 0.112 * U
    head_cy = top + head_h * 0.60
    draw.ellipse([hx - head_w / 2, head_cy - head_h / 2, hx + head_w / 2, head_cy + head_h / 2], fill=color)
    if hair == "long":
        draw.rounded_rectangle(
            [hx - head_w * 0.60, head_cy - head_h * 0.28, hx + head_w * 0.60, head_cy + head_h * 0.86],
            radius=head_w * 0.30, fill=color,
        )
    # 목
    neck_w = 0.044 * U
    sh_y = top + 0.155 * U
    draw.rectangle([cx + lean * 0.5 - neck_w / 2, head_cy + head_h * 0.25, cx + lean * 0.5 + neck_w / 2, sh_y + 0.012 * U], fill=color)
    # 어깨 (둥근 윗선)
    sh_w = 0.225 * U
    draw.ellipse([cx - sh_w * 0.5, sh_y - 0.004 * U, cx + sh_w * 0.5, sh_y + 0.115 * U], fill=color)
    # 몸통 (어깨 → 허리 → 엉덩이)
    waist_w, hip_w = 0.150 * U, 0.192 * U
    torso = [
        (cx - sh_w * 0.47, sh_y + 0.05 * U),
        (cx - waist_w * 0.5, top + 0.40 * U),
        (cx - hip_w * 0.5, top + 0.54 * U),
        (cx + hip_w * 0.5, top + 0.54 * U),
        (cx + waist_w * 0.5, top + 0.40 * U),
        (cx + sh_w * 0.47, sh_y + 0.05 * U),
    ]
    draw.polygon(torso, fill=color)
    # 팔 (양옆으로 살짝 벌어진 자연스러운 라인)
    arm_w = int(0.046 * U)
    for sgn in (-1, 1):
        shoulder_pt = (cx + sgn * sh_w * 0.44, sh_y + 0.07 * U)
        hand_pt = (cx + sgn * (hip_w * 0.5 + 0.035 * U), top + 0.50 * U)
        draw.line([shoulder_pt, hand_pt], fill=color, width=arm_w)
        r = arm_w / 2
        draw.ellipse([hand_pt[0] - r, hand_pt[1] - r, hand_pt[0] + r, hand_pt[1] + r], fill=color)
    # 다리 (엉덩이에서 프레임 아래까지, 다리 사이 틈이 보이게)
    gap = 0.012 * U
    leg_top_w = 0.084 * U
    leg_bot_w = 0.056 * U
    draw.polygon([
        (cx - hip_w * 0.47, top + 0.50 * U), (cx - gap, top + 0.50 * U),
        (cx - gap - 0.004 * U, bottom + 30), (cx - hip_w * 0.47 - 0.022 * U + leg_top_w * 0.2, bottom + 30),
    ], fill=color)
    draw.polygon([
        (cx + hip_w * 0.47, top + 0.50 * U), (cx + gap, top + 0.50 * U),
        (cx + gap + 0.004 * U, bottom + 30), (cx + hip_w * 0.47 + 0.022 * U - leg_top_w * 0.2, bottom + 30),
    ], fill=color)


def ensure_people_overlay() -> Path:
    """1080x1920 RGBA — 화면 오른쪽 아래에 바다를 바라보는 커플 실루엣 + 옅은 하단 그라데이션."""
    out = _cache_file("people_silhouette.png")
    if out.exists():
        return out
    w, h = config.VIDEO_W, config.VIDEO_H
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    col = (7, 10, 18, 238)
    axis = 742
    # 왼쪽: 키 큰 남성(짧은 머리) / 오른쪽: 여성(긴 머리)이 어깨에 기댐
    _draw_figure(d, axis, 1912, 418, col, hair="short")
    _draw_figure(d, axis + 132, 1912, 372, (7, 10, 18, 232), hair="long", lean=-26)
    # 남성의 팔이 여성 어깨 뒤로 감싸는 라인
    d.line([(axis + 46, 1652), (axis + 150, 1682)], fill=(7, 10, 18, 225), width=26)
    layer = layer.filter(ImageFilter.GaussianBlur(1.3))
    img = Image.alpha_composite(img, layer)

    # 아래쪽 옅은 그라데이션 (자막/배지 가독성 보조)
    grad = Image.new("L", (w, h), 0)
    start = int(h * 0.80)
    for y in range(start, h):
        a = int(70 * ((y - start) / (h - start)) ** 1.5)
        ImageDraw.Draw(grad).line([(0, y), (w, y)], fill=a)
    g_rgba = Image.merge("RGBA", (
        Image.new("L", (w, h), 5), Image.new("L", (w, h), 8), Image.new("L", (w, h), 16), grad))
    img = Image.alpha_composite(img, g_rgba)
    img.save(out)
    return out


# --------------------------------------------------------------------------- #
# 온천 김 / 안개 텍스처
# --------------------------------------------------------------------------- #
def ensure_fog_texture() -> Path:
    out = _cache_file("fog_texture.png")
    if out.exists():
        return out
    w, h = config.VIDEO_W, config.VIDEO_H
    rng = random.Random(20261218)
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    # 아래쪽(수면/온천)에서 피어오르는 김 — 길쭉한 물결 + 뭉게구름
    for _ in range(20):
        cx = rng.randint(-160, w + 160)
        cy = rng.randint(int(h * 0.50), int(h * 1.02))
        rx = rng.randint(260, 470)
        ry = rng.randint(70, 150)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=rng.randint(40, 82))
    for _ in range(18):
        cx = rng.randint(-60, w + 60)
        cy = rng.randint(int(h * 0.58), h + 120)
        rx = rng.randint(170, 330)
        ry = rng.randint(110, 210)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=rng.randint(34, 72))
    for _ in range(6):
        cx = rng.randint(0, w)
        cy = rng.randint(int(h * 0.30), int(h * 0.52))
        rx = rng.randint(150, 280)
        ry = rng.randint(70, 130)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=rng.randint(18, 34))
    mask = mask.filter(ImageFilter.GaussianBlur(40))
    # 가장자리 페이드 (오버레이 이동 시 테두리 보이지 않게)
    edge = Image.new("L", (w, h), 0)
    ImageDraw.Draw(edge).rectangle([80, 80, w - 80, h - 80], fill=255)
    edge = edge.filter(ImageFilter.GaussianBlur(60))
    from PIL import ImageChops

    mask = ImageChops.multiply(mask, edge)
    mask = mask.point(lambda v: min(255, int(v * 2.1)))
    rgba = Image.merge("RGBA", (
        Image.new("L", (w, h), 244), Image.new("L", (w, h), 248), Image.new("L", (w, h), 255), mask))
    rgba.save(out)
    return out


# --------------------------------------------------------------------------- #
# 반짝임 스프라이트
# --------------------------------------------------------------------------- #
def ensure_sparkle_sprite() -> Path:
    out = _cache_file("sparkle.png")
    if out.exists():
        return out
    size = 96
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2

    def star(r_out: float, r_in: float, color):
        pts = []
        for i in range(8):
            ang = -math.pi / 2 + i * math.pi / 4
            r = r_out if i % 2 == 0 else r_in
            pts.append((c + r * math.cos(ang), c + r * math.sin(ang)))
        d.polygon(pts, fill=color)

    # 글로우
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([c - 16, c - 16, c + 16, c + 16], fill=(255, 236, 190, 210))
    glow = glow.filter(ImageFilter.GaussianBlur(9))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)
    star(45, 5.5, (255, 240, 205, 150))
    star(40, 4.2, (255, 255, 255, 245))
    star(24, 3.0, (255, 255, 255, 235))
    img.save(out)
    return out


# --------------------------------------------------------------------------- #
# `광고` 배지 (우측 상단)
# --------------------------------------------------------------------------- #
def ensure_ad_badge(project_dir: Path, text: str = "광고") -> Path:
    out = project_dir / "output" / "badge_ad.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    font = load_font(30)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = probe.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 18, 10
    w, h = tw + pad_x * 2, th + pad_y * 2 + 2
    scale = 2  # 고해상도로 그린 뒤 축소해 둥근 모서리를 매끄럽게
    img = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        [1 * scale, 1 * scale, (w - 1) * scale, (h - 1) * scale],
        radius=11 * scale, fill=(12, 16, 26, 150), outline=(255, 255, 255, 115), width=2 * scale,
    )
    f2 = load_font(30 * scale)
    bb = d.textbbox((0, 0), text, font=f2)
    tx = (w * scale - (bb[2] - bb[0])) / 2 - bb[0]
    ty = (h * scale - (bb[3] - bb[1])) / 2 - bb[1]
    d.text((tx, ty), text, font=f2, fill=(255, 255, 255, 245))
    img = img.resize((w, h), Image.LANCZOS)
    img.save(out)
    return out


# --------------------------------------------------------------------------- #
# 오프닝 후킹 타이틀 배너 (0.0~2.6초 · 화면 상단~중상단 세이프존)
# --------------------------------------------------------------------------- #
HOOK_BANNER_STYLES: dict[str, dict[str, Any]] = {
    "curiosity": {"text": (255, 228, 70, 255), "border": (255, 214, 64, 245), "bg": (10, 14, 26, 216)},
    "pov": {"text": (255, 255, 255, 255), "border": (91, 231, 255, 240), "bg": (8, 16, 30, 216)},
    "number": {"text": (255, 228, 70, 255), "border": (255, 138, 91, 245), "bg": (18, 12, 22, 218)},
    "emotion": {"text": (255, 255, 255, 255), "border": (255, 179, 199, 240), "bg": (18, 12, 24, 218)},
    "twist": {"text": (255, 228, 70, 255), "border": (255, 92, 92, 245), "bg": (22, 10, 16, 222)},
}


def _hook_lines(text: str, font: ImageFont.FreeTypeFont, probe: ImageDraw.ImageDraw, max_w: int, scale: int) -> list[str]:
    """한 줄에 안 들어가면 두 줄로 균형 있게 나눈다."""
    bb = probe.textbbox((0, 0), text, font=font, stroke_width=4 * scale)
    if (bb[2] - bb[0]) / scale <= max_w:
        return [text]
    spaces = [i for i, ch in enumerate(text) if ch == " "]
    if spaces:
        cut = min(spaces, key=lambda k: abs(k - len(text) / 2))
        left, right = text[:cut].strip(), text[cut + 1:].strip()
        if left and right:
            return [left, right]
    mid = (len(text) + 1) // 2
    return [text[:mid].strip(), text[mid:].strip()]


def ensure_hook_banner(project_dir: Path, text: str, style: str = "curiosity") -> dict[str, Any]:
    """오프닝 훅 타이틀 배너 PNG(라운드 반투명 다크/포인트 박스 + 선명한 노란색/흰색 글씨).

    반환값의 y 는 1080×1920 프레임에서 배너 상단 y 좌표(상단~중상단 세이프존, 250~380px).
    """
    text = re.sub(r"\s+", " ", (text or "").strip())[:config.HOOK_TITLE_MAX]
    out = project_dir / "output" / "hook_banner.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pal = HOOK_BANNER_STYLES.get(style) or HOOK_BANNER_STYLES["curiosity"]
    s = 2  # 고해상도로 그린 뒤 축소 (둥근 모서리·글자 매끄럽게)
    max_text_w = 900
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    font_px = 76
    font = load_font(font_px * s)
    lines = [text] if text else []
    for size in (88, 82, 76, 70, 64, 58):
        f = load_font(size * s)
        bb = probe.textbbox((0, 0), text, font=f, stroke_width=4 * s)
        if (bb[2] - bb[0]) / s <= max_text_w:
            font_px, font, lines = size, f, [text]
            break
    else:
        font_px = 82
        font = load_font(font_px * s)
        lines = _hook_lines(text, font, probe, max_text_w, s) if text else []

    pad_x, pad_y = 46, 30
    line_h = int(font_px * s * 1.16)
    widths = []
    for ln in lines:
        bb = probe.textbbox((0, 0), ln, font=font, stroke_width=4 * s)
        widths.append(bb[2] - bb[0])
    tw = max(widths) if widths else 0
    bw = int(tw + pad_x * 2 * s)
    bh = int(line_h * max(len(lines), 1) + pad_y * 2 * s - (len(lines) - 1) * font_px * s * 0.08)
    layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=34 * s, fill=pal["bg"],
                        outline=pal["border"], width=5 * s)
    # 안쪽 얇은 포인트 라인 (배너 깊이감)
    d.rounded_rectangle([9 * s, 9 * s, bw - 9 * s, bh - 9 * s], radius=26 * s,
                        outline=(255, 255, 255, 46), width=2 * s)
    for i, ln in enumerate(lines):
        bb = d.textbbox((0, 0), ln, font=font, stroke_width=4 * s)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        tx = (bw - lw) / 2 - bb[0]
        ty = pad_y * s + i * line_h + (line_h - lh) / 2 - bb[1]
        d.text((tx, ty), ln, font=font, fill=pal["text"], stroke_width=4 * s, stroke_fill=(0, 0, 0, 200))
    img = layer.resize((max(bw // s, 1), max(bh // s, 1)), Image.LANCZOS)
    img.save(out)
    w, h = img.size
    y = int(min(max(330 - h // 2, 250), 380))
    return {"path": str(out), "width": w, "height": h, "y": y, "text": text, "style": style}


# --------------------------------------------------------------------------- #
# 한 줄 자막 PNG (반투명 박스 + 굵은 흰 글씨 + 검은 테두리)
# --------------------------------------------------------------------------- #
def subtitle_font_size(max_chars: int) -> int:
    usable = config.VIDEO_W - 110  # 좌우 여백
    size = int(usable / max(6, max_chars))
    return max(44, min(76, size))


def render_subtitle_png(text: str, out_path: Path, max_chars: int = 15, center_y: int | None = None) -> Path:
    w, h = config.VIDEO_W, config.VIDEO_H
    size = subtitle_font_size(max_chars)
    font = load_font(size)
    stroke = max(4, size // 11)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tb = probe.textbbox((0, 0), text, font=font, stroke_width=0)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad_x, pad_y = 30, 18
    bw, bh = tw + pad_x * 2, th + pad_y * 2
    yc = center_y if center_y is not None else int(h * 0.745)
    x0 = (w - bw) // 2
    y0 = yc - bh // 2

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    # 2배 해상도로 그려 축소 (둥근 박스/테두리 매끄럽게)
    s = 2
    layer = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(
        [x0 * s, y0 * s, (x0 + bw) * s, (y0 + bh) * s],
        radius=24 * s, fill=(8, 12, 22, 140), outline=(255, 255, 255, 38), width=2 * s,
    )
    f2 = load_font(size * s)
    tb2 = d.textbbox((0, 0), text, font=f2, stroke_width=stroke * s)
    tx = x0 * s + pad_x * s - tb2[0] + (bw * s - 2 * pad_x * s - (tb2[2] - tb2[0])) // 2
    ty = y0 * s + pad_y * s - tb2[1] + (bh * s - 2 * pad_y * s - (tb2[3] - tb2[1])) // 2
    d.text((tx, ty), text, font=f2, fill=(255, 255, 255, 255),
           stroke_width=stroke * s, stroke_fill=(0, 0, 0, 255))
    layer = layer.resize((w, h), Image.LANCZOS)
    img = Image.alpha_composite(img, layer)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path
