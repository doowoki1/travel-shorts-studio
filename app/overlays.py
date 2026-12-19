"""Pillow 로 만드는 합성 소재: 사람 실루엣(무료 데모), 안개/김 텍스처, 반짝임 스프라이트,
`광고` 배지, 한 줄 자막 PNG 오버레이."""
from __future__ import annotations

import hashlib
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
# v1.5.0 @travel___note 스타일 2단 대비 오프닝 훅 배너 (0.0~2.8초 · 상단 세이프존)
#   노란색/흰색 굵은 메인 카피(2줄 대비) + 흰색 알약 박스 서브 카피 + 굵은 검정 외곽선
# --------------------------------------------------------------------------- #
HOOK_BANNER_STYLES: dict[str, dict[str, Any]] = {
    "curiosity": {"main1": (255, 230, 0, 255), "main2": (255, 255, 255, 255),
                  "pill_bg": (255, 255, 255, 246), "pill_text": (14, 14, 20, 255)},
    "pov": {"main1": (255, 230, 0, 255), "main2": (255, 255, 255, 255),
            "pill_bg": (255, 255, 255, 246), "pill_text": (14, 14, 20, 255)},
    "number": {"main1": (255, 230, 0, 255), "main2": (255, 255, 255, 255),
               "pill_bg": (255, 255, 255, 246), "pill_text": (14, 14, 20, 255)},
    "emotion": {"main1": (255, 230, 0, 255), "main2": (255, 255, 255, 255),
                "pill_bg": (255, 255, 255, 246), "pill_text": (14, 14, 20, 255)},
    "twist": {"main1": (255, 230, 0, 255), "main2": (255, 255, 255, 255),
              "pill_bg": (255, 255, 255, 246), "pill_text": (14, 14, 20, 255)},
}


def _banner_wrap(text: str, font: ImageFont.FreeTypeFont, probe: ImageDraw.ImageDraw,
                 max_w: int, scale: int, stroke_w: int) -> list[str]:
    """메인 카피를 최대 2줄로 균형 있게 나눈다."""
    bb = probe.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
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


def _fit_font_size(lines: list[str], probe: ImageDraw.ImageDraw, max_w: int, scale: int,
                   candidates: tuple[int, ...]) -> int:
    for size in candidates:
        f = load_font(size * scale)
        sw = max(8, int(size * 0.15)) * scale
        if all((probe.textbbox((0, 0), ln, font=f, stroke_width=sw)[2]
                - probe.textbbox((0, 0), ln, font=f, stroke_width=sw)[0]) / scale <= max_w for ln in lines):
            return size
    return candidates[-1]


def ensure_hook_banner(project_dir: Path, text: str, style: str = "curiosity",
                       sub_text: str = "", title_max: int | None = None,
                       sub_max: int | None = None) -> dict[str, Any]:
    """2단 대비 오프닝 훅 배너 PNG — 노랑/흰 굵은 메인 + 흰색 알약 박스 서브 + 굵은 검정 외곽선.

    반환값의 y 는 1080×1920 프레임에서 배너 상단 y 좌표(상단 세이프존, 220~420px).
    """
    tmax = int(title_max or config.HOOK_TITLE_MAX)
    smax = int(sub_max or config.HOOK_SUB_MAX)
    text = re.sub(r"\s+", " ", (text or "").strip())[:tmax]
    sub_text = re.sub(r"\s+", " ", (sub_text or "").strip())[:smax]
    out = project_dir / "output" / "hook_banner.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pal = HOOK_BANNER_STYLES.get(style) or HOOK_BANNER_STYLES["curiosity"]
    s = 2  # 2배 해상도로 그린 뒤 축소 (외곽선·둥근 알약 매끄럽게)
    W = config.VIDEO_W
    max_text_w = 940
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))

    # --- 메인 카피: 15자 이내를 최대 2줄로 나눠 큰 굵은 글씨로 ---
    if text:
        first_size = 104
        f_probe = load_font(first_size * s)
        main_lines = _banner_wrap(text, f_probe, probe, max_text_w, s, int(first_size * 0.15) * s)
        main_px = _fit_font_size(main_lines, probe, max_text_w, s, (104, 98, 92, 86, 80, 74, 68, 62))
    else:
        main_lines, main_px = [], 92
    main_font = load_font(main_px * s)
    main_stroke = max(8, int(main_px * 0.15))
    line_h = int(main_px * 1.12)
    main_h = line_h * len(main_lines)

    # --- 서브 카피: 흰색 알약 박스 + 검정 굵은 글씨 ---
    pill_px = 52
    pill_font = load_font(pill_px * s)
    pill_pad_x, pill_pad_y = 34, 16
    pill_w = pill_h = 0
    if sub_text:
        for size in (54, 50, 46, 42, 38, 34):
            f = load_font(size * s)
            bb = probe.textbbox((0, 0), sub_text, font=f)
            if (bb[2] - bb[0]) / s <= max_text_w - 80:
                pill_px, pill_font = size, f
                break
        bb = probe.textbbox((0, 0), sub_text, font=pill_font)
        pill_w = int((bb[2] - bb[0]) / s) + pill_pad_x * 2
        pill_h = int(pill_px * 1.28) + pill_pad_y * 2

    gap = 22 if (main_lines and sub_text) else 0
    top_pad, bottom_pad = 8, 12
    H = max(main_h + gap + pill_h + top_pad + bottom_pad, 60)

    canvas = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)

    # 메인 카피 (그림자 → 굵은 검정 외곽선 → 노랑/흰 채움)
    y = top_pad * s
    for i, ln in enumerate(main_lines):
        bb = d.textbbox((0, 0), ln, font=main_font, stroke_width=main_stroke * s)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        tx = (W * s - lw) / 2 - bb[0]
        ty = y + (line_h * s - lh) / 2 - bb[1]
        d.text((tx, ty + 10 * s), ln, font=main_font, fill=(0, 0, 0, 150),
               stroke_width=main_stroke * s, stroke_fill=(0, 0, 0, 120))
        fill = pal["main1"] if i == 0 else pal["main2"]
        d.text((tx, ty), ln, font=main_font, fill=fill,
               stroke_width=main_stroke * s, stroke_fill=(0, 0, 0, 255))
        y += line_h * s

    # 서브 카피 알약 박스
    if sub_text:
        py = top_pad * s + main_h * s + gap * s
        px = (W * s - pill_w * s) / 2
        radius = int(pill_h * s / 2)
        d.rounded_rectangle([px, py + 7 * s, px + pill_w * s, py + pill_h * s + 7 * s],
                            radius=radius, fill=(0, 0, 0, 110))
        d.rounded_rectangle([px, py, px + pill_w * s, py + pill_h * s], radius=radius,
                            fill=pal["pill_bg"])
        bb = d.textbbox((0, 0), sub_text, font=pill_font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = px + (pill_w * s - tw) / 2 - bb[0]
        ty = py + (pill_h * s - th) / 2 - bb[1]
        d.text((tx, ty), sub_text, font=pill_font, fill=pal["pill_text"])

    img = canvas.resize((W, H), Image.LANCZOS)
    img.save(out)
    y_pos = int(min(max(340 - H // 2, 220), 420))
    return {"path": str(out), "width": W, "height": H, "y": y_pos, "text": text,
            "sub_text": sub_text, "style": style, "main_lines": main_lines}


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


# --------------------------------------------------------------------------- #
# v1.6.0 정보 그래픽 오버레이 템플릿 5종 (영상실/대본실에서 선택 · 특정 컷 또는 전체)
# --------------------------------------------------------------------------- #
GRAPHIC_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "price_stamp", "icon": "💸", "label": "가격 스탬프",
        "desc": "정가에 취소선 → 특가 스탬프로 반전 가격을 강조",
        "fields": [
            {"key": "original", "label": "정가", "default": "25만원", "placeholder": "예) 25만원", "max": 14},
            {"key": "sale", "label": "특가", "default": "12만원", "placeholder": "예) 12만원", "max": 14},
            {"key": "note", "label": "보조 문구 (선택)", "default": "", "placeholder": "예) 평일 기준 · 2인 1박", "max": 24},
        ],
    },
    {
        "id": "checklist3", "icon": "✅", "label": "3가지 체크리스트",
        "desc": "체크 포인트 3가지를 카드로 정리",
        "fields": [
            {"key": "title", "label": "제목", "default": "체크포인트 3", "placeholder": "예) 예약 전 체크 3", "max": 22},
            {"key": "item1", "label": "항목 1", "default": "실내 온수풀", "placeholder": "예) 실내 온수풀", "max": 24},
            {"key": "item2", "label": "항목 2", "default": "조식 포함", "placeholder": "예) 조식 포함", "max": 24},
            {"key": "item3", "label": "항목 3", "default": "오션뷰 테라스", "placeholder": "예) 오션뷰 테라스", "max": 24},
        ],
    },
    {
        "id": "rating_badge", "icon": "⭐", "label": "별점 배지",
        "desc": "★ 별점과 리뷰 수를 배지로 표시",
        "fields": [
            {"key": "score", "label": "별점 (0~5)", "default": "4.9", "placeholder": "예) 4.9", "max": 4},
            {"key": "label", "label": "라벨", "default": "리뷰 2,300개", "placeholder": "예) 리뷰 2,300개", "max": 24},
        ],
    },
    {
        "id": "location_card", "icon": "📍", "label": "위치 공개 카드",
        "desc": "위치를 공개하는 밝은 카드",
        "fields": [
            {"key": "place", "label": "위치", "default": "여수 돌산", "placeholder": "예) 여수 돌산", "max": 20},
            {"key": "detail", "label": "상세 (선택)", "default": "차로 5분 · 오션뷰", "placeholder": "예) 차로 5분 · 오션뷰", "max": 28},
        ],
    },
    {
        "id": "prebooking_tip", "icon": "⚠️", "label": "예약 전 팁 배지",
        "desc": "예약 전에 꼭 확인할 팁을 경고 배지로",
        "fields": [
            {"key": "title", "label": "라벨", "default": "예약 전 팁", "placeholder": "예) 예약 전 팁", "max": 14},
            {"key": "text", "label": "내용", "default": "주말엔 조기 마감!", "placeholder": "예) 주말엔 조기 마감!", "max": 28},
        ],
    },
]
GRAPHIC_TEMPLATE_IDS: list[str] = [g["id"] for g in GRAPHIC_TEMPLATES]
GRAPHIC_POS_Y: dict[str, int] = {
    "price_stamp": 500, "checklist3": 460, "rating_badge": 490,
    "location_card": 490, "prebooking_tip": 470,
}


def graphic_template(tid: str | None) -> dict[str, Any]:
    for g in GRAPHIC_TEMPLATES:
        if g["id"] == tid:
            return g
    return GRAPHIC_TEMPLATES[0]


def graphic_defaults(tid: str | None) -> dict[str, str]:
    t = graphic_template(tid)
    return {f["key"]: str(f.get("default") or "") for f in t["fields"]}


def _wrap_to_width(text: str, draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont,
                   max_w: int, stroke: int = 0) -> list[str]:
    text = re.sub(r"\s+", " ", str(text or "").strip())
    if not text:
        return []
    if draw.textlength(text, font=font) + stroke * 2 <= max_w:
        return [text]
    words = text.split(" ")
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = w if not cur else f"{cur} {w}"
        if draw.textlength(cand, font=font) + stroke * 2 <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            # 단어 하나가 너무 길면 글자 단위로 쪼갠다
            while draw.textlength(w, font=font) + stroke * 2 > max_w and len(w) > 1:
                cut = len(w)
                while cut > 1 and draw.textlength(w[:cut], font=font) + stroke * 2 > max_w:
                    cut -= 1
                lines.append(w[:cut])
                w = w[cut:]
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit_font(text: str, draw: ImageDraw.ImageDraw, max_w: int, sizes: list[int], scale: int = 1,
              stroke: int = 0) -> tuple[ImageFont.FreeTypeFont, int]:
    for sz in sizes:
        f = load_font(sz * scale)
        if draw.textlength(text, font=f) + stroke * 2 * scale <= max_w * scale:
            return f, sz
    return load_font(sizes[-1] * scale), sizes[-1]


def _draw_centered(draw: ImageDraw.ImageDraw, box: tuple[float, float, float, float], text: str,
                   font: ImageFont.FreeTypeFont, fill: tuple[int, int, int, int], stroke: int = 0,
                   stroke_fill: tuple[int, int, int, int] | None = None) -> None:
    x0, y0, x1, y1 = box
    bb = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (x0 + x1 - tw) / 2 - bb[0]
    ty = (y0 + y1 - th) / 2 - bb[1]
    draw.text((tx, ty), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)


def _render_price_stamp(fields: dict[str, str]) -> Image.Image:
    W, s = config.VIDEO_W, 2
    H = 250
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 카드 본체
    d.rounded_rectangle([64 * s, 18 * s, (W - 64) * s, (H - 18) * s], radius=34 * s,
                        fill=(12, 14, 24, 228), outline=(255, 255, 255, 70), width=2 * s)
    original = fields.get("original") or "25만원"
    sale = fields.get("sale") or "12만원"
    note = fields.get("note") or ""
    # 왼쪽: 정가 + 취소선
    lx0, lx1 = 96 * s, 450 * s
    d.text((lx0, 44 * s), "정가", font=load_font(34 * s), fill=(190, 196, 208, 255))
    f_orig, _ = _fit_font(original, d, 340, [58, 52, 46, 40, 34], scale=s)
    oy = 104 * s
    d.text((lx0, oy), original, font=f_orig, fill=(198, 204, 216, 255))
    ow = d.textlength(original, font=f_orig)
    d.line([(lx0 - 6 * s, oy + int(58 * s * 0.60)), (lx0 + ow + 6 * s, oy + int(58 * s * 0.60))],
           fill=(255, 107, 74, 255), width=6 * s)
    if note:
        f_note, _ = _fit_font(note, d, 360, [30, 27, 24], scale=s)
        d.text((lx0, 188 * s), note, font=f_note, fill=(255, 230, 0, 255))
    # 화살표
    _draw_centered(d, (lx1 - 20 * s, 70 * s, lx1 + 86 * s, 170 * s), "→", load_font(72 * s),
                   (255, 230, 0, 255), stroke=2 * s, stroke_fill=(0, 0, 0, 255))
    # 오른쪽: 특가 스탬프
    sx0, sx1 = 560 * s, (W - 92) * s
    d.rounded_rectangle([sx0, 42 * s, sx1, 208 * s], radius=26 * s, fill=(255, 77, 79, 255),
                        outline=(255, 255, 255, 255), width=4 * s)
    d.rounded_rectangle([sx0 + 12 * s, 54 * s, sx1 - 12 * s, 196 * s], radius=18 * s,
                        outline=(255, 255, 255, 170), width=2 * s)
    f_lab = load_font(32 * s)
    d.text((sx0 + 28 * s, 60 * s), "특가", font=f_lab, fill=(255, 255, 255, 255))
    f_sale, _ = _fit_font(sale, d, 320, [78, 70, 62, 54, 46], scale=s)
    _draw_centered(d, (sx0 + 10 * s, 92 * s, sx1 - 10 * s, 184 * s), sale, f_sale, (255, 255, 255, 255),
                   stroke=2 * s, stroke_fill=(120, 20, 20, 255))
    return img.resize((W, H), Image.LANCZOS)


def _render_checklist3(fields: dict[str, str]) -> Image.Image:
    W, s = config.VIDEO_W, 2
    title = fields.get("title") or "체크포인트 3"
    items = [fields.get("item1") or "", fields.get("item2") or "", fields.get("item3") or ""]
    row_h, head_h, pad = 78, 106, 28
    H = head_h + row_h * 3 + pad * 2 + 18
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([70 * s, 12 * s, (W - 70) * s, (H - 12) * s], radius=34 * s,
                        fill=(10, 14, 24, 228), outline=(255, 255, 255, 65), width=2 * s)
    f_title, _ = _fit_font(title, d, 820, [46, 42, 38, 34], scale=s)
    d.rounded_rectangle([104 * s, 44 * s, 148 * s, 88 * s], radius=10 * s, fill=(255, 107, 74, 255))
    _draw_centered(d, (104 * s, 44 * s, 148 * s, 88 * s), "✓", load_font(34 * s), (255, 255, 255, 255))
    d.text((168 * s, 42 * s), title, font=f_title, fill=(255, 230, 0, 255),
           stroke_width=2 * s, stroke_fill=(0, 0, 0, 255))
    y = head_h + pad - 8
    for i, it in enumerate(items):
        if not it:
            continue
        cy = y + i * row_h
        d.ellipse([112 * s, (cy + 10) * s, 156 * s, (cy + 54) * s], fill=(255, 230, 0, 255))
        _draw_centered(d, (112 * s, (cy + 10) * s, 156 * s, (cy + 54) * s), str(i + 1),
                       load_font(30 * s), (16, 16, 22, 255))
        f_it, _ = _fit_font(it, d, 780, [44, 40, 36, 32], scale=s)
        d.text((182 * s, (cy + 8) * s), it, font=f_it, fill=(255, 255, 255, 255),
               stroke_width=2 * s, stroke_fill=(0, 0, 0, 255))
    return img.resize((W, H), Image.LANCZOS)


def _render_rating_badge(fields: dict[str, str]) -> Image.Image:
    W, s = config.VIDEO_W, 2
    H = 184
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([120 * s, 16 * s, (W - 120) * s, (H - 16) * s], radius=66 * s,
                        fill=(12, 14, 24, 232), outline=(255, 213, 74, 220), width=3 * s)
    try:
        score = float(str(fields.get("score") or "4.9").replace(",", "."))
    except ValueError:
        score = 4.9
    score = min(max(score, 0.0), 5.0)
    score_txt = f"{score:.1f}"
    f_score = load_font(82 * s)
    d.text((166 * s, 40 * s), score_txt, font=f_score, fill=(255, 230, 0, 255),
           stroke_width=3 * s, stroke_fill=(0, 0, 0, 255))
    # 별 5개 (채워진 비율만큼 금색)
    star_x = 356 * s
    star_y = 28 * s
    for i in range(5):
        cx = star_x + i * 62 * s
        full = score >= i + 0.75
        half = (not full) and score >= i + 0.25
        col = (255, 213, 74, 255) if full else ((255, 213, 74, 140) if half else (95, 100, 112, 255))
        _draw_centered(d, (cx, star_y, cx + 58 * s, star_y + 58 * s), "★", load_font(54 * s), col)
    label = fields.get("label") or ""
    if label:
        f_lab, _ = _fit_font(label, d, 760, [34, 30, 27], scale=s)
        bb = d.textbbox((0, 0), label, font=f_lab)
        d.text(((W * s - (bb[2] - bb[0])) / 2 - bb[0], 104 * s), label, font=f_lab, fill=(240, 244, 250, 255))
    return img.resize((W, H), Image.LANCZOS)


def _render_location_card(fields: dict[str, str]) -> Image.Image:
    W, s = config.VIDEO_W, 2
    H = 220
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([90 * s, 16 * s, (W - 90) * s, (H - 16) * s], radius=32 * s,
                        fill=(250, 252, 255, 240), outline=(255, 107, 74, 255), width=4 * s)
    d.rounded_rectangle([112 * s, 48 * s, 126 * s, (H - 48) * s], radius=7 * s, fill=(255, 107, 74, 255))
    # 핀 아이콘 (이모지 대신 벡터로 그려 폰트 누락 방지)
    px, py = 186 * s, 60 * s
    d.ellipse([px - 15 * s, py - 15 * s, px + 15 * s, py + 15 * s], fill=(232, 76, 52, 255))
    d.polygon([(px - 9 * s, py + 8 * s), (px + 9 * s, py + 8 * s), (px, py + 24 * s)], fill=(232, 76, 52, 255))
    d.ellipse([px - 6 * s, py - 6 * s, px + 6 * s, py + 6 * s], fill=(250, 252, 255, 255))
    d.text((214 * s, 42 * s), "위치 공개", font=load_font(32 * s), fill=(232, 76, 52, 255))
    place = fields.get("place") or "여수 돌산"
    f_place, _ = _fit_font(place, d, 740, [68, 60, 52, 46], scale=s)
    d.text((152 * s, 86 * s), place, font=f_place, fill=(14, 23, 38, 255))
    detail = fields.get("detail") or ""
    if detail:
        f_det, _ = _fit_font(detail, d, 740, [34, 30, 27], scale=s)
        d.text((152 * s, 162 * s), detail, font=f_det, fill=(66, 78, 96, 255))
    return img.resize((W, H), Image.LANCZOS)


def _render_prebooking_tip(fields: dict[str, str]) -> Image.Image:
    W, s = config.VIDEO_W, 2
    H = 164
    img = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([80 * s, 16 * s, (W - 80) * s, (H - 16) * s], radius=30 * s,
                        fill=(16, 14, 10, 235), outline=(255, 213, 74, 255), width=4 * s)
    d.ellipse([108 * s, 42 * s, 186 * s, 120 * s], fill=(255, 213, 74, 255))
    _draw_centered(d, (108 * s, 42 * s, 186 * s, 120 * s), "!", load_font(64 * s), (20, 16, 8, 255))
    title = fields.get("title") or "예약 전 팁"
    f_t = load_font(30 * s)
    tw = d.textlength(title, font=f_t)
    d.rounded_rectangle([210 * s, 28 * s, 210 * s + tw + 36 * s, 72 * s], radius=22 * s, fill=(255, 213, 74, 255))
    d.text((228 * s, 32 * s), title, font=f_t, fill=(20, 16, 8, 255))
    text = fields.get("text") or "주말엔 조기 마감!"
    f_tx, _ = _fit_font(text, d, 760, [48, 42, 36, 32], scale=s)
    d.text((212 * s, 86 * s), text, font=f_tx, fill=(255, 255, 255, 255),
           stroke_width=2 * s, stroke_fill=(0, 0, 0, 255))
    return img.resize((W, H), Image.LANCZOS)


def ensure_graphic_overlay(project_dir: Path, template: str, fields: dict[str, str] | None = None) -> dict[str, Any]:
    """정보 그래픽 오버레이 PNG를 생성·캐시한다. 반환: {path, width, height, y, template, fields}."""
    tid = template if template in GRAPHIC_TEMPLATE_IDS else GRAPHIC_TEMPLATE_IDS[0]
    tmpl = graphic_template(tid)
    merged = graphic_defaults(tid)
    for f in tmpl["fields"]:
        k = f["key"]
        v = str((fields or {}).get(k, merged.get(k, "")) or "").strip()
        merged[k] = re.sub(r"\s+", " ", v)[: int(f.get("max") or 30)]
    key = hashlib.md5(("v160|" + tid + "|" + repr(sorted(merged.items()))).encode("utf-8")).hexdigest()[:10]
    out = project_dir / "output" / f"graphic_{tid}_{key}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        renderer = {
            "price_stamp": _render_price_stamp,
            "checklist3": _render_checklist3,
            "rating_badge": _render_rating_badge,
            "location_card": _render_location_card,
            "prebooking_tip": _render_prebooking_tip,
        }[tid]
        img = renderer(merged)
        img.save(out)
    with Image.open(out) as im:
        w, h = im.size
    return {"path": str(out), "width": w, "height": h, "y": int(GRAPHIC_POS_Y.get(tid, 480)),
            "template": tid, "fields": merged}
