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
                       sub_text: str = "") -> dict[str, Any]:
    """2단 대비 오프닝 훅 배너 PNG — 노랑/흰 굵은 메인 + 흰색 알약 박스 서브 + 굵은 검정 외곽선.

    반환값의 y 는 1080×1920 프레임에서 배너 상단 y 좌표(상단 세이프존, 220~420px).
    """
    text = re.sub(r"\s+", " ", (text or "").strip())[:config.HOOK_TITLE_MAX]
    sub_text = re.sub(r"\s+", " ", (sub_text or "").strip())[:config.HOOK_SUB_MAX]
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
