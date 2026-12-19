"""4단계 대본실 — @travel___note 벤치마킹 '바이럴 궁금증 후킹형' 대본 생성 (v1.5.0).

무료 기본 엔진은 템플릿 규칙 기반, OpenAI/Gemini API 키가 있으면 LLM 으로 전환한다.

@travel___note 고조회수 숙소 릴스 벤치마킹:
- "숙소 소개문" 폐기 → 비유·반전 가격('6명에 1박 10만원..??')·단정('여기가면 됨!!')·체감 구어체
- 2단 대비 훅 배너: hook_title(15자 이내 메인) + hook_sub(18자 이내 서브 알약 박스)
- 숙소명·정확한 위치는 끝까지 숨김 (댓글 '숙소' 유도 → 궁금증 유지)
- 1컷당 10~18자 임팩트 구어체 + 핵심 숫자/키워드 **강조** 마크업(노란색 자막 하이라이트)
- 엔딩은 댓글·저장 유도 CTA 프리셋
- 5가지 바이럴 훅 스타일 프리셋(호기심 갭 · POV 시점 · 숫자·가성비 · 공감·감성 · 반전·주의)
"""
from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageOps

from . import config


class ScriptError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# 5가지 바이럴 훅 스타일 프리셋 (단순 질문형보다 호기심 갭·공감·POV·숫자·반전이 고조회수)
# --------------------------------------------------------------------------- #
HOOK_STYLES: list[dict[str, Any]] = [
    {
        "id": "curiosity",
        "label": "호기심 갭",
        "icon": "🤫",
        "desc": "'한국의 삿포로'·'여기 어디게?' 같은 비유와 궁금증으로 숙소명·위치를 끝까지 숨깁니다",
        "examples": ["한국의 삿포로 여기!", "객실마다 가족탕이..??"],
    },
    {
        "id": "pov",
        "label": "POV 시점",
        "icon": "👀",
        "desc": "'문 열면 바로 바다'처럼 보는 사람을 그 순간에 데려다 놓는 1인칭 체감 훅",
        "examples": ["POV: 문 열자마자 바다가 펼쳐질 때"],
    },
    {
        "id": "number",
        "label": "숫자·가성비",
        "icon": "💰",
        "desc": "'6명에 1박 10만원..??' 반전 가격 숫자로 '어디지?!' 궁금증을 만듭니다",
        "examples": ["6명에 1박 10만원..??", "서울 숲캉스 숙소가 1박에 5만원..??"],
    },
    {
        "id": "emotion",
        "label": "공감·감성",
        "icon": "🌊",
        "desc": "'아무도 몰랐으면 하는 곳' 같은 감정·공감 구어체로 저장과 공유를 부릅니다",
        "examples": ["아무도 몰랐으면 하는 곳"],
    },
    {
        "id": "twist",
        "label": "반전·주의",
        "icon": "⚠️",
        "desc": "'이 조건 모르면 손해..!!' 반전·주의 문구로 예약 전 확인 욕구를 자극합니다",
        "examples": ["예약 전에 꼭 보세요", "이 조건 모르면 손해..!!"],
    },
]
HOOK_STYLE_IDS: list[str] = [h["id"] for h in HOOK_STYLES]

# v1.5.0 엔딩 댓글·저장 유도 CTA 프리셋 (숙소명·위치는 끝까지 숨김)
ENDING_CTAS: list[dict[str, str]] = [
    {"id": "comment", "label": "💬 댓글 유도", "text": "어디인지 궁금하면 댓글에 '숙소' 남겨주세요"},
    {"id": "save", "label": "📌 저장 유도", "text": "저장해두고 다음 여행 때 바로 가기"},
    {"id": "both", "label": "💬📌 댓글+저장", "text": "댓글에 '숙소' 남기고 저장해두고 주말에 바로 가기"},
]
CTA_IDS: list[str] = [c["id"] for c in ENDING_CTAS]

# v1.6.0 포맷 템플릿 4종 — 대본 구조·화법을 바꾼다
FORMAT_TEMPLATES: list[dict[str, Any]] = [
    {"id": "curiosity_gap", "icon": "🤫", "label": "호기심 갭",
     "desc": "숙소명·위치를 끝까지 숨기고 '어디게?' 궁금증으로 댓글을 유도합니다 (기본)",
     "examples": ["한국의 삿포로 여기!", "여기 어디게?"]},
    {"id": "guess_location_price", "icon": "🎯", "label": "위치/가격 맞히기",
     "desc": "'여기 어디일까?'·'1박 얼마일까?' 퀴즈처럼 맞히게 해 댓글을 부릅니다",
     "examples": ["여기 어디게? 맞혀봐", "1박 얼마일까..??"]},
    {"id": "three_things", "icon": "3️⃣", "label": "이 3가지만 보세요",
     "desc": "핵심 포인트를 ① ② ③ 리스트로 정리해 저장·공유를 부릅니다",
     "examples": ["이 3가지만 보세요", "① 온수풀 ② 조식 ③ 오션뷰"]},
    {"id": "checkin_tips", "icon": "🧾", "label": "체크인 전후/예약 팁",
     "desc": "체크인 전 꼭 알아야 할 예약·이용 팁 중심으로 안내합니다",
     "examples": ["예약 전에 꼭 보세요", "체크인 전에 저장!"]},
]
FORMAT_TEMPLATE_IDS: list[str] = [f["id"] for f in FORMAT_TEMPLATES]
DEFAULT_FORMAT_TEMPLATE = "curiosity_gap"


def format_template_meta(fmt_id: str | None) -> dict[str, Any]:
    for f in FORMAT_TEMPLATES:
        if f["id"] == fmt_id:
            return f
    return FORMAT_TEMPLATES[0]


def _norm_language(language: str | None) -> str:
    return language if language in config.LANGUAGE_IDS else config.DEFAULT_LANGUAGE


def _norm_format(format_template: str | None) -> str:
    return format_template if format_template in FORMAT_TEMPLATE_IDS else DEFAULT_FORMAT_TEMPLATE


# v1.6.0 다국어(EN/JA) 무료 템플릿 문구
_SCENE_I18N: dict[str, dict[str, str]] = {
    "야외 수영장": {"en": "the outdoor pool", "ja": "屋外プール"},
    "실내 온수풀": {"en": "the indoor heated pool", "ja": "屋内温水プール"},
    "객실/침실": {"en": "the room", "ja": "客室"},
    "오션뷰/전망": {"en": "the ocean view", "ja": "オーシャンビュー"},
    "자쿠지/스파": {"en": "the jacuzzi", "ja": "ジャグジー"},
    "테라스/조식": {"en": "the terrace breakfast", "ja": "テラス朝食"},
    "외관/야경": {"en": "the night view", "ja": "夜景"},
    "기타": {"en": "this spot", "ja": "ここ"},
}
_CTA_I18N: dict[str, dict[str, str]] = {
    "en": {
        "comment": "Comment 'STAY' and I'll tell you where 👇",
        "save": "Save this for your next trip 📌",
        "guess": "Drop your guess in the comments 👇",
        "three": "Save this — 3 things to check before booking",
        "checkin": "Save before check-in! More booking tips in comments",
    },
    "ja": {
        "comment": "場所が知りたい人はコメントに「宿」と書いてね👇",
        "save": "次の旅行のために保存してね📌",
        "guess": "場所と価格、コメントで当ててみて👇",
        "three": "保存必須！予約前に見る3ポイント",
        "checkin": "チェックイン前に保存！予約のコツはコメントで",
    },
}


def _price_number(price: str | None) -> int | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*만\s*원", str(price or ""))
    if m:
        return int(float(m.group(1)) * 10000)
    m = re.search(r"(\d[\d,]*)\s*원", str(price or ""))
    if m:
        try:
            return int(m.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def _price_i18n(price: str | None, lang: str) -> str:
    n = _price_number(price)
    if n is None:
        return (price or "").strip() or ("this price" if lang == "en" else "この価格")
    if lang == "en":
        return f"₩{n:,}"
    if n % 10000 == 0:
        return f"{n // 10000}万ウォン"
    return f"₩{n:,}"


def _scene_i18n(cut: dict[str, Any] | None, lang: str) -> str:
    cut = cut or {}
    st = str(cut.get("scene_type") or "기타").strip()
    row = _SCENE_I18N.get(st) or _SCENE_I18N["기타"]
    return row.get(lang) or row["en"]


def _feature_phrases_i18n(f: dict[str, Any], lang: str) -> list[str]:
    out: list[str] = []
    if lang == "en":
        if f.get("infinity"):
            out.append("Infinity pool with this view")
        elif f.get("pool"):
            out.append("The pool is steps away")
        if f.get("ocean"):
            out.append("Ocean view straight from bed")
        if f.get("jacuzzi"):
            out.append("Private jacuzzi at night")
        if f.get("breakfast"):
            out.append("Breakfast is included too")
        if f.get("private"):
            out.append("It's completely private")
        if f.get("bbq"):
            out.append("BBQ on the terrace")
        if f.get("terrace"):
            out.append("Sunset from the terrace")
        if f.get("price"):
            out.append(f"From {_price_i18n(f.get('price'), 'en')} a night")
    else:
        if f.get("infinity"):
            out.append("インフィニティプール付き")
        elif f.get("pool"):
            out.append("プールがすぐそこ")
        if f.get("ocean"):
            out.append("ベッドからオーシャンビュー")
        if f.get("jacuzzi"):
            out.append("夜はジャグジー")
        if f.get("breakfast"):
            out.append("朝食付き")
        if f.get("private"):
            out.append("完全プライベート")
        if f.get("bbq"):
            out.append("テラスでBBQ")
        if f.get("terrace"):
            out.append("テラスからの夕日")
        if f.get("price"):
            out.append(f"1泊{_price_i18n(f.get('price'), 'ja')}〜")
    return out


def _hook_title_i18n(f: dict[str, Any], style: str, lang: str, fmt: str) -> str:
    price = _price_i18n(f.get("price"), lang) if f.get("price") else ""
    if lang == "en":
        if fmt == "three_things":
            cand = ["Only look at these 3"]
        elif fmt == "checkin_tips":
            cand = ["Read this before booking"]
        elif fmt == "guess_location_price":
            cand = [f"Guess the price: {price}?"] if price else ["Guess where this is"]
        elif style == "pov":
            if f.get("ocean"):
                cand = ["POV: ocean outside the door"]
            elif f.get("infinity"):
                cand = ["POV: wake up to infinity pool"]
            elif f.get("pool"):
                cand = ["POV: pool steps away"]
            elif f.get("jacuzzi"):
                cand = ["POV: night in the jacuzzi"]
            else:
                cand = ["POV: a secret stay"]
        elif style == "number":
            if price and f.get("ocean"):
                cand = [f"{price} a night, ocean view?"]
            elif price:
                cand = [f"{price} a night.. for real?"]
            elif f.get("infinity"):
                cand = ["Infinity pool at this price?"]
            elif f.get("ocean"):
                cand = ["Ocean view at this price?"]
            else:
                cand = ["This quality at this price?"]
        elif style == "emotion":
            cand = ["The place I'd keep secret"] if (f.get("ocean") or f.get("pool")) else ["A day to do nothing"]
        elif style == "twist":
            cand = ["Know this before booking"]
        else:
            if f.get("ocean") and f.get("infinity"):
                cand = ["Wait — ocean + infinity pool?"]
            elif f.get("ocean"):
                cand = ["The stay you can't find"]
            elif f.get("infinity"):
                cand = ["Hidden infinity pool stay"]
            elif f.get("jacuzzi"):
                cand = ["A private hot tub in every room?"]
            elif f.get("pool"):
                cand = ["The hidden stay nobody knows"]
            else:
                cand = ["Guess where this is"]
    else:  # ja
        if fmt == "three_things":
            cand = ["この3つだけ見て"]
        elif fmt == "checkin_tips":
            cand = ["予約前に必ず見て"]
        elif fmt == "guess_location_price":
            cand = [f"1泊{price}？当ててみて"] if price else ["ここどこ？当ててみて"]
        elif style == "pov":
            if f.get("ocean"):
                cand = ["POV: ドア開けたら海"]
            elif f.get("infinity"):
                cand = ["POV: 目覚めたらインフィニティ"]
            elif f.get("pool"):
                cand = ["POV: すぐそこにプール"]
            elif f.get("jacuzzi"):
                cand = ["POV: 夜はジャグジー"]
            else:
                cand = ["POV: 誰も知らない宿"]
        elif style == "number":
            if price and f.get("ocean"):
                cand = [f"1泊{price}でオーシャンビュー"]
            elif price:
                cand = [f"1泊{price}..本気？"]
            elif f.get("infinity"):
                cand = ["この値段でインフィニティ？"]
            elif f.get("ocean"):
                cand = ["この値段でオーシャンビュー？"]
            else:
                cand = ["この価格でこのクオリティ..？"]
        elif style == "emotion":
            cand = ["誰にも教えたくない場所"] if (f.get("ocean") or f.get("pool")) else ["何もしない日にしたい"]
        elif style == "twist":
            cand = ["予約前に必ず見て"]
        else:
            if f.get("ocean") and f.get("infinity"):
                cand = ["海×インフィニティプール"]
            elif f.get("ocean"):
                cand = ["隠れ家オーシャンビュー宿"]
            elif f.get("infinity"):
                cand = ["インフィニティプールの宿"]
            elif f.get("jacuzzi"):
                cand = ["部屋に温泉..？"]
            elif f.get("pool"):
                cand = ["誰も知らない隠れ家"]
            else:
                cand = ["ここどこ？隠れ家宿"]
    lim = config.hook_title_max(lang)
    for c in cand:
        out = fit_hook_title(c, lim)
        if out:
            return out
    return cand[0]


def _hook_sub_i18n(f: dict[str, Any], style: str, lang: str, fmt: str) -> str:
    price = _price_i18n(f.get("price"), lang) if f.get("price") else ""
    if lang == "en":
        if fmt == "guess_location_price":
            cand = ["Location + price — guess below!"]
        elif fmt == "three_things":
            cand = ["Save these 3 points"]
        elif fmt == "checkin_tips":
            cand = ["Booking tips inside"]
        elif style == "number":
            cand = [f"{price} a night?!" if price else "This price for real?!"]
        elif style == "pov":
            cand = ["Ocean the second you walk in!"] if (f.get("ocean") or f.get("pool")) else ["You have to go here!!"]
        elif style == "emotion":
            cand = ["I wish nobody knew this place"]
        elif style == "twist":
            cand = ["Know this before booking!!"]
        else:
            cand = [f"{price} a night?!" if price else ("This price for real?!" if (f.get("ocean") or f.get("pool")) else "Guess where this is!!")]
    else:
        if fmt == "guess_location_price":
            cand = ["場所も価格も当ててみて"]
        elif fmt == "three_things":
            cand = ["保存必須の3ポイント"]
        elif fmt == "checkin_tips":
            cand = ["予約のコツ教えます"]
        elif style == "number":
            cand = [f"1泊{price}って本気？" if price else "この価格、本気？"]
        elif style == "pov":
            cand = ["ドア開けたら海..!!"] if (f.get("ocean") or f.get("pool")) else ["ここ行くべき!!"]
        elif style == "emotion":
            cand = ["誰にも教えたくない場所"]
        elif style == "twist":
            cand = ["知らないと損..!!"]
        else:
            cand = [f"1泊{price}って本気？" if price else ("この価格、本気？" if (f.get("ocean") or f.get("pool")) else "ここどこか分かる？")]
    lim = config.hook_sub_max(lang)
    for c in cand:
        out = fit_hook_sub(c, lim)
        if out:
            return out
    return cand[0]


def _hook_line_i18n(f: dict[str, Any], style: str, lang: str, fmt: str, cut: dict[str, Any] | None) -> str:
    scene = _scene_i18n(cut, lang)
    price = _price_i18n(f.get("price"), lang) if f.get("price") else ""
    scene_cap = scene[:1].upper() + scene[1:]
    if lang == "en":
        if fmt == "guess_location_price":
            return f"{price} a night — guess where?" if price else "Where is this? Take a guess"
        if fmt == "three_things":
            return "Only look at these 3 things"
        if fmt == "checkin_tips":
            return "Hold on — read this before booking"
        if style == "pov":
            return f"POV: {scene} right in front of you"
        if style == "number":
            return f"{price} a night.. for real?" if price else f"{scene_cap} at this price?"
        if style == "emotion":
            return "I wish nobody knew this place"
        if style == "twist":
            return "Stop! Read this before booking"
        return f"Where is this?? {scene_cap}"
    if fmt == "guess_location_price":
        return f"ここどこ？{scene}、分かる？"
    if fmt == "three_things":
        return "この3つだけ見て"
    if fmt == "checkin_tips":
        return "ちょっと待って、予約前に見て"
    if style == "pov":
        return f"POV: {scene}が目の前に"
    if style == "number":
        return f"1泊{price}..本気？" if price else f"{scene}がこの値段？"
    if style == "emotion":
        return "誰にも教えたくない場所"
    if style == "twist":
        return "待って！予約前に見て"
    return f"ここどこ？{scene}"


def _cta_line_i18n(style: str, lang: str, fmt: str) -> str:
    t = _CTA_I18N[lang]
    if fmt == "guess_location_price":
        return t["guess"]
    if fmt == "three_things":
        return t["three"]
    if fmt == "checkin_tips":
        return t["checkin"]
    if style == "emotion":
        return t["save"]
    if style == "twist":
        return t["checkin"]
    return t["comment"]


def _build_hashtags_i18n(f: dict[str, Any], lang: str) -> list[str]:
    if lang == "en":
        tags = ["#travelshorts", "#hiddengem"]
        if f.get("pool"):
            tags.append("#poolvilla")
        if f.get("infinity"):
            tags.append("#infinitypool")
        if f.get("ocean"):
            tags.append("#oceanview")
        if f.get("jacuzzi"):
            tags.append("#jacuzzi")
        if f.get("breakfast"):
            tags.append("#breakfastincluded")
        tags += ["#staycation", "#travelreels", "#traveltok", "#bucketlist", "#hotelreview"]
    else:
        tags = ["#旅行ショート", "#宿紹介"]
        if f.get("pool"):
            tags.append("#プールヴィラ")
        if f.get("infinity"):
            tags.append("#インフィニティプール")
        if f.get("ocean"):
            tags.append("#オーシャンビュー")
        if f.get("jacuzzi"):
            tags.append("#ジャグジー")
        if f.get("breakfast"):
            tags.append("#朝食付き")
        tags += ["#国内旅行", "#隠れ家ホテル", "#旅行好き", "#週末旅行", "#ホテルステイ"]
    return _pad_hashtags(tags, f)[:8]


def build_captions_i18n(f: dict[str, Any], title: str, hashtags: list[str], style: str,
                        sub: str, lang: str, fmt: str) -> dict[str, dict[str, Any]]:
    core = _pad_hashtags(list(hashtags or []) or _build_hashtags_i18n(f, lang), f)
    cta = _cta_line_i18n(style, lang, fmt)
    if lang == "en":
        lead = f"{title} {sub}\n\n{cta}"
        ig_caption = f"{lead}\nSave this for your next trip 📌"
        ig_tags = _pad_hashtags(core + ["#reels", "#travelreels"], f)[:8]
        tt_caption = f"{title} {sub} 👀 {cta}"
        tt_tags = _pad_hashtags(core[:6] + ["#traveltok", "#fyp"], f)[:8]
        yt_caption = f"{title} | {sub} #Shorts"
        yt_tags = _pad_hashtags(core[:6] + ["#Shorts"], f)[:8]
    else:
        lead = f"{title} {sub}\n\n{cta}"
        ig_caption = f"{lead}\n次の旅行のために保存してね📌"
        ig_tags = _pad_hashtags(core + ["#リール", "#旅行リール"], f)[:8]
        tt_caption = f"{title} {sub} 👀 {cta}"
        tt_tags = _pad_hashtags(core[:6] + ["#TikTok旅行", "#おすすめ旅行"], f)[:8]
        yt_caption = f"{title} | {sub} #Shorts"
        yt_tags = _pad_hashtags(core[:6] + ["#Shorts"], f)[:8]
    return {
        "instagram": {"label": "인스타그램 릴스", "caption": ig_caption, "hashtags": ig_tags},
        "tiktok": {"label": "틱톡", "caption": tt_caption, "hashtags": tt_tags},
        "shorts": {"label": "유튜브 쇼츠", "caption": yt_caption, "hashtags": yt_tags},
    }


def _generate_script_free_i18n(analysis: dict[str, Any], photos: list[dict[str, Any]] | None,
                               hook_style: str | None, lang: str, fmt: str) -> dict[str, Any]:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    f = detect_features(analysis, photos)
    cuts = _selected_photos(photos)
    title = _hook_title_i18n(f, style, lang, fmt)
    sub = _hook_sub_i18n(f, style, lang, fmt)
    if sub == title:
        sub = "You have to go here!!" if lang == "en" else "ここ行くべき!!"
    hashtags = _build_hashtags_i18n(f, lang)
    captions = build_captions_i18n(f, title, hashtags, style, sub, lang, fmt)
    n = len(cuts)
    feats = _feature_phrases_i18n(f, lang)
    lines: list[dict[str, Any]] = []
    if n == 0:
        lines = [
            {"type": "hook", "text": _hook_line_i18n(f, style, lang, fmt, None), "photo_id": None},
            {"type": "body", "text": (feats[0] if feats else ("Look at this place..!!" if lang == "en" else "ここ、見て..!!")), "photo_id": None},
            {"type": "cta", "text": _cta_line_i18n(style, lang, fmt), "photo_id": None},
        ]
    elif n == 1:
        body = feats[0] if feats else ("Look at this place..!!" if lang == "en" else "ここ、見て..!!")
        lines = [{"type": "cta", "text": f"{body} {_cta_line_i18n(style, lang, fmt)}", "photo_id": cuts[0]["id"]}]
    else:
        lines.append({"type": "hook", "text": _hook_line_i18n(f, style, lang, fmt, cuts[0]), "photo_id": cuts[0]["id"]})
        mid = list(range(1, n - 1))
        for k, i in enumerate(mid):
            scene = _scene_i18n(cuts[i], lang)
            feat = feats[k] if k < len(feats) else ""
            if fmt == "three_things":
                prefix = f"{k + 1}. " if k < 3 else ""
                if lang == "en":
                    txt = feat or f"{scene[:1].upper() + scene[1:]} — don't miss it"
                else:
                    txt = feat or f"{scene}が目の前に..!!"
                lines.append({"type": "body", "text": f"{prefix}{txt}", "photo_id": cuts[i]["id"]})
            elif fmt == "checkin_tips":
                if lang == "en":
                    txt = f"Tip: check {scene} first" if not feat else f"Tip: {feat}"
                else:
                    txt = f"{scene}を先にチェック" if not feat else f"予約前に{feat}チェック"
                lines.append({"type": "body", "text": txt, "photo_id": cuts[i]["id"]})
            else:
                if lang == "en":
                    variants = [f"Look at {scene}..!!", f"Right next to {scene}", f"Wait for {scene}.. unreal",
                                f"This {scene} though..!!", f"You have to see {scene}"]
                    txt = (f"{feat}..!!" if feat and k % 2 == 1 else variants[k % len(variants)])
                else:
                    variants = [f"{scene}が目の前に..!!", f"{scene}、ヤバすぎない？", f"ここは{scene}が最高",
                                f"{scene}だけでも価値あり"]
                    txt = (f"{feat}..!!" if feat and k % 2 == 1 else variants[k % len(variants)])
                lines.append({"type": "body", "text": txt, "photo_id": cuts[i]["id"]})
        lines.append({"type": "cta", "text": _cta_line_i18n(style, lang, fmt), "photo_id": cuts[-1]["id"]})
    return {
        "lines": lines,
        "hashtags": hashtags,
        "hook_title": title,
        "hook_sub": sub,
        "hook_style": style,
        "captions": captions,
        "language": lang,
        "format_template": fmt,
    }

# 자막 노란색 강조 대상 키워드 / 숫자 패턴 (subtitles.py 와 동일 규칙 공유)
HIGHLIGHT_KEYWORDS: list[str] = [
    "인피니티풀", "인피니티", "온수풀", "오션뷰", "프라이빗", "자쿠지", "가족탕", "온천", "독채", "조식",
    "수영장", "바베큐", "테라스", "루프탑", "노을", "실화", "무료", "반값", "역대급", "숨은", "한정", "미쳤다", "대박",
]
HIGHLIGHT_NUM_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:만|천)?\s*원(?:대)?"
    r"|\d+\s*(?:명|박|시간|분|초|평|개|가지|층)"
    r"|\d+\s*%"
    r"|1박"
)


def emphasize(text: str) -> str:
    """숫자·강조 키워드를 **...** 로 감싼다 (ASS 노란색 하이라이트용 · TTS 는 마크업을 벗겨 읽는다)."""
    s = str(text or "")
    if not s or "**" in s:
        return s
    spans: list[tuple[int, int]] = []
    for m in HIGHLIGHT_NUM_RE.finditer(s):
        spans.append((m.start(), m.end()))
    for kw in HIGHLIGHT_KEYWORDS:
        start = 0
        while True:
            idx = s.find(kw, start)
            if idx < 0:
                break
            spans.append((idx, idx + len(kw)))
            start = idx + len(kw)
    if not spans:
        return s
    # 겹치는 구간은 더 긴 구간 우선으로 병합
    spans.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    merged: list[tuple[int, int]] = []
    for a, b in spans:
        if merged and a < merged[-1][1]:
            if b > merged[-1][1]:
                merged[-1] = (merged[-1][0], b)
            continue
        merged.append((a, b))
    out: list[str] = []
    pos = 0
    for a, b in merged:
        out.append(s[pos:a])
        out.append(f"**{s[a:b]}**")
        pos = b
    out.append(s[pos:])
    return "".join(out)


def strip_emphasis(text: str) -> str:
    return str(text or "").replace("**", "")


def cta_text(cta_id: str | None = None) -> str:
    for c in ENDING_CTAS:
        if c["id"] == cta_id:
            return c["text"]
    return ENDING_CTAS[0]["text"]


def fit_hook_sub(text: str, limit: int = config.HOOK_SUB_MAX) -> str:
    """오프닝 서브 훅(알약 박스)을 18자 이내로 다듬는다(단어 경계 우선 · 중간 단어가 잘리면 그 단어는 뺴다)."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    words = text.split(" ")
    kept: list[str] = []
    for w in words:
        cand = w if not kept else f"{' '.join(kept)} {w}"
        if len(cand) <= limit:
            kept.append(w)
        else:
            break
    out = " ".join(kept)
    if out and len(out) < len(text) and not out.rstrip().endswith(("!", "?", ".", "~")) and len(kept) > 1:
        out = " ".join(kept[:-1])
    return (out or text[:limit]).strip(" ,·-")


def hook_style_meta(style: str | None) -> dict[str, Any]:
    for h in HOOK_STYLES:
        if h["id"] == style:
            return h
    return HOOK_STYLES[0]


REGION_NAMES = [
    "여수", "부산", "제주", "서귀포", "강릉", "속초", "양양", "경주", "통영", "거제", "포항", "울산", "태안",
    "보령", "인천", "가평", "춘천", "원주", "단양", "전주", "군산", "목포", "순천", "남해", "완도", "신안",
    "후쿠오카", "오사카", "도쿄", "교토", "오키나와", "다낭", "푸꾸옥", "호이안", "나트랑", "발리", "세부",
    "보라카이", "방콕", "치앙마이", "푸켓", "싱가포르", "파리", "로마", "바르셀로나", "하와이", "괌", "사이판",
]

ACCOM_TYPES = ["오션뷰 풀빌라", "풀빌라", "프라이빗 풀빌라", "펜션", "리조트", "호텔", "스테이", "독채", "콘도"]


def detect_region(analysis: dict[str, Any]) -> str:
    explicit = (analysis.get("region") or "").strip()
    if explicit:
        return explicit
    blob = " ".join(str(analysis.get(k) or "") for k in ("title", "description", "memo"))
    for name in REGION_NAMES:
        if name in blob:
            return name
    return ""


def detect_accom_type(analysis: dict[str, Any]) -> str:
    blob = " ".join(str(analysis.get(k) or "") for k in ("title", "description", "memo"))
    for t in ACCOM_TYPES:
        if t in blob:
            return t
    if "풀빌라" in blob:
        return "풀빌라"
    if "숙소" in blob:
        return "숙소"
    return "숙소"


def detect_features(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    blob = " ".join(str(analysis.get(k) or "") for k in ("title", "description", "memo")).lower()
    tags = [p.get("tag") for p in (photos or [])]
    has = lambda *kws: any(k in blob for k in kws)  # noqa: E731
    price_m = re.search(r"(\d+(?:\.\d+)?)\s*만\s*원", blob)
    return {
        "region": detect_region(analysis),
        "accom_type": detect_accom_type(analysis),
        "pool": has("수영장", "인피니티", "풀 ") or "pool" in blob or has("풀빌라"),
        "infinity": has("인피니티", "infinity"),
        "ocean": has("오션뷰", "바다뷰", "바다가", "바다 전망", "해변", "오션", "ocean") or "물" in tags,
        "jacuzzi": has("자쿠지", "스파", "온천", "사우나", "jacuzzi", "spa"),
        "breakfast": has("조식", "브런치", "breakfast", "brunch"),
        "private": has("독채", "프라이빗", "private"),
        "bbq": has("바베큐", "바비큐", "bbq", "그릴"),
        "terrace": has("테라스", "terrace"),
        "price": price_m.group(0).replace(" ", "") if price_m else "",
    }


def _clean_title(s: str) -> str:
    s = re.sub(r"\(샘플\)|샘플|\[.*?\]", "", s or "")
    return re.sub(r"\s+", " ", s).strip()


# --------------------------------------------------------------------------- #
# 오프닝 후킹 타이틀 (15자 이내) · 해시태그(6~8개) · 플랫폼별 캡션
# --------------------------------------------------------------------------- #
def fit_hook_title(text: str, limit: int = config.HOOK_TITLE_MAX) -> str:
    """오프닝 훅 타이틀을 15자 이내로 다듬는다(공백 포함). 단어 경계에서 자른다."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    words = text.split(" ")
    out = ""
    for w in words:
        cand = w if not out else f"{out} {w}"
        if len(cand) <= limit:
            out = cand
        else:
            break
    if not out:
        out = text[:limit]
    return out.strip(" ,·-")


def build_hook_title(f: dict[str, Any], style: str | None = None) -> str:
    """@travel___note 스타일 메인 훅 타이틀(15자 이내) — 비유·반전·단정으로 궁금증 유발."""
    style = style if style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    ocean, pool, infinity = f["ocean"], f["pool"], f["infinity"]
    jacuzzi, price = f["jacuzzi"], f["price"]
    if style == "pov":
        if infinity:
            cand = ["POV: 눈 뜨니 인피니티풀", "POV: 문 열자마자 오션뷰"]
        elif ocean:
            cand = ["POV: 문 열자마자 오션뷰", "POV: 침대에서 바다 직행"]
        elif pool:
            cand = ["POV: 문 열면 바로 풀장", "POV: 여기서 하루만"]
        elif jacuzzi:
            cand = ["POV: 밤에 자쿠지 직행", "POV: 여기서 하루만"]
        else:
            cand = ["POV: 아무도 모르는 숙소", "POV: 여기서 하루만"]
    elif style == "number":
        if price and infinity:
            cand = [f"1박 {price}에 인피니티풀?"]
        elif price and ocean:
            cand = [f"1박 {price}에 오션뷰..??"]
        elif price:
            cand = [f"1박 {price} 숙소", "1박 이 가격 실화..??"]
        elif infinity:
            cand = ["1박 이 가격에 인피니티풀?"]
        elif ocean:
            cand = ["1박 이 가격에 오션뷰..??"]
        else:
            cand = ["이 가격에 이 퀄리티..??"]
    elif style == "emotion":
        if ocean:
            cand = ["아무 생각 없이 물멍", "아무도 몰랐으면 하는 곳"]
        elif pool:
            cand = ["물에 푹 빠지고 싶은 날"]
        elif jacuzzi:
            cand = ["온천에 몸을 맡기고 싶은 밤"]
        else:
            cand = ["아무것도 안 하고 싶은 날"]
    elif style == "twist":
        if price:
            cand = ["예약 전에 꼭 보세요", "이 조건 모르면 손해..!!"]
        else:
            cand = ["예약 전에 꼭 보세요", "알고 가야 안 손해..!!"]
    else:  # curiosity
        if ocean and infinity:
            cand = ["한국 맞나 싶은 오션뷰", "눈앞에 인피니티풀 숙소"]
        elif ocean:
            cand = ["바다 통째로 보이는 숙소", "한국 맞나 싶은 오션뷰"]
        elif infinity:
            cand = ["눈앞에 인피니티풀 숙소"]
        elif jacuzzi:
            cand = ["객실마다 온천이..??", "프라이빗 온천 숙소"]
        elif pool:
            cand = ["아무도 모르는 숨은 숙소", "산속 세모난 숙소"]
        else:
            cand = ["여기 어디인지 맞혀봐", "아무도 모르는 숨은 숙소"]
    for c in cand:
        out = fit_hook_title(c)
        if out:
            return out
    return "여기 어디인지 맞혀봐"


def build_hook_sub(f: dict[str, Any], style: str | None = None) -> str:
    """2단 훅 배너의 서브 카피(알약 박스, 18자 이내) — 반전 가격·단정·공감 문구."""
    style = style if style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    price = f.get("price") or ""
    if style == "number":
        cand = [f"1박 {price} 실화..??" if price else "1박 이 가격 실화..??"]
    elif style == "pov":
        cand = ["문 열면 바로 바다..!!" if (f.get("ocean") or f.get("pool")) else "여기 가면 됨!!"]
    elif style == "emotion":
        cand = ["아무도 몰랐으면 하는 곳"]
    elif style == "twist":
        cand = ["이 조건 모르면 손해..!!"]
    else:
        if price:
            cand = [f"1박 {price} 실화..??", "여기가면 됨!!"]
        elif f.get("jacuzzi"):
            cand = ["대중탕 갈 필요 없음!!", "여기가면 됨!!"]
        elif f.get("ocean") or f.get("pool"):
            cand = ["이 가격 실화..??", "여기가면 됨!!"]
        else:
            cand = ["여기 어디인지 궁금..??", "아무도 몰랐으면 하는 곳"]
    for c in cand:
        out = fit_hook_sub(c)
        if out:
            return out
    return "이 가격 실화..??"


def _pad_hashtags(tags: list[str], f: dict[str, Any] | None = None) -> list[str]:
    """핵심 해시태그를 6~8개로 맞춘다."""
    seen: set[str] = set()
    out: list[str] = []
    for t in tags or []:
        t = str(t).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.replace(" ", "")
        if t not in seen:
            seen.add(t)
            out.append(t)
    pads = ["#여행쇼츠", "#숙소추천", "#국내여행", "#힐링여행", "#커플여행", "#여행스타그램", "#가성비숙소", "#가족여행"]
    for p in pads:
        if len(out) >= 6:
            break
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out[:8]


def _build_hashtags(f: dict[str, Any]) -> list[str]:
    # v1.5.0: 정확한 위치가 드러나는 지역명 해시태그는 쓰지 않는다 (궁금증 유지)
    tags: list[str] = ["#여행쇼츠", "#숙소추천"]
    if f["pool"]:
        tags.append("#풀빌라추천" if "풀빌라" in f["accom_type"] else "#수영장숙소")
    if f["infinity"]:
        tags.append("#인피니티풀")
    if f["ocean"]:
        tags.append("#오션뷰숙소")
    if f["jacuzzi"]:
        tags.append("#자쿠지" if not f.get("private") else "#프라이빗온천")
    if f["breakfast"]:
        tags.append("#조식포함")
    tags += ["#국내여행", "#힐링여행", "#커플여행", "#가성비숙소", "#숨은숙소"]
    return _pad_hashtags(tags, f)


def build_captions(f: dict[str, Any], hook_title: str, hashtags: list[str],
                   style: str | None = None, hook_sub: str = "") -> dict[str, dict[str, Any]]:
    """플랫폼별 업로드 캡션 — 궁금증 유지 + 댓글 '숙소' 유도 (숙소명·위치 미노출)."""
    style = style if style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    title = hook_title or build_hook_title(f, style)
    sub = hook_sub or build_hook_sub(f, style)
    core = _pad_hashtags(list(hashtags or []) or _build_hashtags(f), f)
    comment_cta = "어디인지 궁금하면 댓글에 '숙소' 남겨주세요!"
    save_cta = "저장해두고 다음 여행 때 바로 가기 📌"
    if style == "twist":
        lead = f"{title} {sub}\n\n예약 전에 꼭 확인해야 할 포인트, 끝까지 봐주세요 ⚠️"
    elif style == "number":
        lead = f"{title} {sub}\n\n이 가격에 이 구성이면, 안 가보면 손해예요 💰"
    elif style == "emotion":
        lead = f"{title} {sub}\n\n아무도 몰랐으면 하는 숙소를 찾았어요 🌊"
    elif style == "pov":
        lead = f"{title} {sub}\n\n문 열자마자 이 장면, 저장각이에요 👀"
    else:
        lead = f"{title} {sub}\n\n끝까지 보면 어디인지 더 궁금해져요 👀"
    ig_caption = f"{lead}\n{comment_cta}\n{save_cta}"
    ig_tags = _pad_hashtags(core + ["#릴스", "#여행릴스"], f)[:8]
    tt_caption = f"{title} {sub} 👀 {comment_cta}"
    tt_tags = _pad_hashtags(core[:6] + ["#틱톡추천", "#여행추천"], f)[:8]
    yt_caption = f"{title} | {sub} #Shorts"
    yt_tags = _pad_hashtags(core[:6] + ["#Shorts"], f)[:8]
    return {
        "instagram": {"label": "인스타그램 릴스", "caption": ig_caption, "hashtags": ig_tags},
        "tiktok": {"label": "틱톡", "caption": tt_caption, "hashtags": tt_tags},
        "shorts": {"label": "유튜브 쇼츠", "caption": yt_caption, "hashtags": yt_tags},
    }


# --------------------------------------------------------------------------- #
# v1.2.0 화면-자막 1:1 동기화 — 컷(사진/동영상)별 대본 줄 생성
# --------------------------------------------------------------------------- #
def _selected_photos(photos: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    sel = [p for p in (photos or []) if p.get("selected") and not p.get("excluded")]
    return sorted(sel, key=lambda p: (p.get("order") or 0, p.get("name") or ""))


def _has_batchim(word: str) -> bool:
    s = (word or "").strip()
    if not s:
        return False
    ch = s[-1]
    code = ord(ch)
    if 0xAC00 <= code <= 0xD7A3:
        return (code - 0xAC00) % 28 != 0
    if ch.isdigit():
        return ch in "013678"   # 영·일·삼·육·칠·팔
    return False


def josa(word: str, with_batchim: str, without_batchim: str) -> str:
    return with_batchim if _has_batchim(word) else without_batchim


def parse_memo_clauses(memo: str | None) -> list[str]:
    """숙소 특징 메모를 짧은 문구들로 쪼갠다 — 모든 문구가 본문 대본에 그대로 포함된다."""
    text = re.sub(r"\s+", " ", str(memo or "").strip())
    if not text:
        return []
    parts = re.split(r"(?:[\n\r]+|[•/;|]|\s[·•]\s|(?<=[.!?])\s+|,\s*|\s+-\s+)", text)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        c = p.strip(" -·•.,!?~")
        c = re.sub(r"^\d+[).]\s*", "", c).strip()
        if not c or len(re.sub(r"\s+", "", c)) < 2:
            continue
        key = re.sub(r"\s+", "", c)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def cut_phrase(cut: dict[str, Any] | None) -> str:
    """그 컷 화면을 가장 잘 설명하는 한 마디 — 컷 한 줄 메모 → 장면 태그 순."""
    cut = cut or {}
    hint = re.sub(r"\s+", " ", str(cut.get("caption_hint") or "")).strip()
    st = str(cut.get("scene_type") or "").strip()
    if hint:
        return hint
    if st and st != "기타":
        return st
    return ""


def _compact_clause(clause: str, limit: int = 12, region: str = "") -> str:
    """숙소 특징 메모 문구를 10~18자 임팩트 구어체에 넣도록 압축한다(핵심 명사는 유지)."""
    c = re.sub(r"\s+", " ", str(clause or "").strip(" -·•.,!?~"))
    if not c:
        return ""
    if region and c.startswith(region + " "):
        c = c[len(region) + 1:].strip()
    for a, b in (("정면으로 보이는", "정면"), ("정면으로", "정면"), ("구조에 ", ""), (" 구조에", ""),
                 ("진짜 ", ""), ("완전 ", ""), ("매우 ", ""), ("아주 ", "")):
        c = c.replace(a, b)
    c = re.sub(r"\s+", " ", c).strip()
    if len(c) > limit:
        words = c.split(" ")
        kept: list[str] = []
        for w in reversed(words):
            cand = (w + " " + " ".join(kept)).strip()
            if len(cand) <= limit:
                kept.insert(0, w)
            else:
                break
        c = " ".join(kept) if kept else c[:limit].strip()
    return c


def _hook_line_for_cut(f: dict[str, Any], style: str, cut: dict[str, Any] | None) -> str:
    """1번 컷 화면에 맞는 10~18자 임팩트 훅 한 줄 (브로셔 문체 금지)."""
    s = _compact_clause(cut_phrase(cut), 5) if cut_phrase(cut) else ""
    price = f.get("price") or ""
    if style == "pov":
        if s:
            return emphasize(f"POV: 눈뜨니 {s}")
        return emphasize("POV: 아무도 모르는 숙소")
    if style == "number":
        if price:
            return emphasize(f"1박 {price}.. 실화?")
        if s:
            return emphasize(f"{s} 이 가격?")
        return emphasize("이 가격에 이 퀄리티..!!")
    if style == "emotion":
        if s:
            return emphasize(f"{s}에서 물멍")
        return emphasize("아무것도 안 하고 싶은 날")
    if style == "twist":
        return emphasize("잠깐! 예약 전에 꼭 봐")
    # curiosity (기본)
    if s:
        return emphasize(f"어디게? {s}")
    return emphasize("여기 어디게? 숨은 숙소")


def _clause_line(c: str, idx: int) -> str:
    """압축된 특징 메모 문구 하나를 10~18자 구어체 리액션 한 줄로 만든다(문구는 그대로 유지)."""
    c = _compact_clause(c, 8)
    if not c:
        return ""
    if any(k in c for k in ("실화", "된다고", "미쳤", "어디게")):
        return emphasize(c)
    if "포함" in c:
        return emphasize(f"{c}.. 실화?" if len(c) <= 5 else f"{c}..!!")
    if "만원" in c or "원대" in c or re.search(r"\d\s*원", c):
        return emphasize(f"{c}.. 실화?" if len(c) <= 5 else f"{c}..!!")
    if "추천" in c:
        return emphasize(f"{c}.. 저장각" if len(c) <= 7 else f"{c}..!!")
    if "시간" in c and "KTX" in c.upper():
        return emphasize(f"{c}이면 갈 만함")
    if len(c) <= 5:
        return emphasize(f"{c}.. 실화?")
    return emphasize(f"{c}..!!")


def _clause_line_multi(clauses: list[str], idx: int) -> str:
    """컷 하나에 메모 문구가 여러 개면 18자 안으로 합쳐 한 줄로 만든다(컷 길이 유지)."""
    cs = [c for c in (_compact_clause(x, 8) for x in clauses) if c]
    if not cs:
        return ""
    if len(cs) == 1:
        return _clause_line(cs[0], idx)
    joined = ", ".join(cs[:2])
    if len(joined) > 15:
        short = [_compact_clause(x, 7) for x in clauses]
        joined = ", ".join(c for c in short if c)
        if len(joined) > 18:
            joined = joined[:18].rsplit(" ", 1)[0] if " " in joined[:18] else joined[:18]
    return emphasize(f"{joined}..!!")


def _group_clauses(clauses: list[str], m: int) -> list[list[str]]:
    """메모 문구를 컷 수(m)에 맞춰 순서대로 배분. 문구가 더 많으면 가운데를 2개씩 묶는다."""
    if m <= 0:
        return []
    if not clauses:
        return [[] for _ in range(m)]
    if len(clauses) <= m:
        alloc: list[list[str]] = [[] for _ in range(m)]
        for j, c in enumerate(clauses):
            gi = j if len(clauses) == m else min(j * m // len(clauses), m - 1)
            alloc[gi].append(c)
        return alloc
    alloc = [[] for _ in range(m)]
    if m >= 3:
        alloc[0] = [clauses[0]]
        alloc[-1] = [clauses[-1]]
        middle, slots = clauses[1:-1], m - 2
    else:
        middle, slots = clauses, m
    base, rem = divmod(len(middle), slots)
    pos = 0
    for s in range(slots):
        k = base + (1 if s < rem else 0)
        if k > 0:
            gi = s + 1 if m >= 3 else s
            alloc[gi] = middle[pos:pos + k]
            pos += k
    return alloc


def _body_line_for_cut(cut: dict[str, Any], clauses: list[str], idx: int) -> str:
    """가운데 컷 하나당 본문 한 줄 — 그 컷의 화면 설명 + 배정된 숙소 특징 메모 문구(구어체)."""
    s = _compact_clause(cut_phrase(cut), 6) if cut_phrase(cut) else ""
    cs = [c for c in (_compact_clause(x, 8) for x in clauses) if c]
    if cs:
        return _clause_line_multi(cs, idx)
    if s:
        if idx % 3 == 0:
            return emphasize(f"{s}.. 실화?")
        if idx % 3 == 1:
            return emphasize(f"바로 {s}..!!")
        return emphasize(f"여기 진짜 {s}")
    return emphasize("이 공간 그대로 담았어")


def _legacy_lines(f: dict[str, Any], style: str) -> list[dict[str, Any]]:
    """사진 목록 없이 호출된 구버전 호환 템플릿 — 바이럴 구어체."""
    lines: list[dict[str, Any]] = []
    for h in _hook_lines(f, style):
        lines.append({"type": "hook", "text": emphasize(h), "photo_id": None})
    if f["pool"]:
        pool_name = "인피니티풀" if f["infinity"] else "수영장"
        lines.append({"type": "body", "text": emphasize(f"문 열면 바로 {pool_name}"), "photo_id": None})
    if f["ocean"]:
        lines.append({"type": "body", "text": emphasize("침대에서 오션뷰 직행"), "photo_id": None})
    if f["jacuzzi"]:
        lines.append({"type": "body", "text": emphasize("밤에 자쿠지.. 실화?"), "photo_id": None})
    lines.append({"type": "body",
                  "text": emphasize("이 가격에 이 구성.. 실화?" if f.get("price") else "아무도 몰랐으면 하는 곳"),
                  "photo_id": None})
    lines.append({"type": "cta", "text": _cta_line(f, style), "photo_id": None})
    return lines


def _apply_format_ko(out: dict[str, Any], f: dict[str, Any], fmt: str, style: str) -> dict[str, Any]:
    """v1.6.0 포맷 템플릿 4종 — 한국어 무료 대본을 구조·화법에 맞게 다듬는다."""
    if fmt == "curiosity_gap":
        return out
    lines = out.get("lines") or []
    if fmt == "guess_location_price":
        title, sub = "여기 어디게? 맞혀봐", "위치·가격 댓글로 맞히기"
        if lines:
            lines[0]["text"] = (emphasize(f"1박 {f['price']}.. 얼마일까?") if f.get("price")
                               else emphasize("어디게? 위치 맞혀봐"))
            if lines[-1].get("type") == "cta":
                lines[-1]["text"] = "정답은 댓글로! 위치·가격 맞혀줘"
    elif fmt == "three_things":
        title, sub = "이 3가지만 보세요", "저장각 3가지"
        nums = "①②③④⑤"
        if lines:
            lines[0]["text"] = emphasize("이 3가지만 보세요")
            k = 0
            for ln in lines[1:-1]:
                if k < 3:
                    t = strip_emphasis(str(ln.get("text") or ""))
                    ln["text"] = f"{nums[k]} " + emphasize(t)
                    k += 1
            if lines[-1].get("type") == "cta":
                lines[-1]["text"] = "저장해두고 예약 전에 다시 보기"
    elif fmt == "checkin_tips":
        title, sub = "예약 전에 꼭 보세요", "이 조건 모르면 손해..!!"
        if lines:
            lines[0]["text"] = emphasize("예약 전에 꼭 봐")
            if lines[-1].get("type") == "cta":
                lines[-1]["text"] = "체크인 전에 저장! 예약 팁 더 궁금하면 댓글"
    title = fit_hook_title(title)
    sub = fit_hook_sub(sub)
    if sub == title:
        sub = fit_hook_sub("여기가면 됨!!")
    out["hook_title"] = title
    out["hook_sub"] = sub
    out["captions"] = build_captions(f, title, out.get("hashtags") or [], style, sub)
    return out


def _generate_script_free_ko(analysis: dict[str, Any], photos: list[dict[str, Any]] | None,
                             hook_style: str | None, fmt: str) -> dict[str, Any]:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    f = detect_features(analysis, photos)
    region = f.get("region") or ""
    cuts = _selected_photos(photos)
    clauses = [_compact_clause(c, 8, region=region) for c in parse_memo_clauses(analysis.get("memo") or "")]
    clauses = [c for c in clauses if c]
    title = build_hook_title(f, style)
    sub = build_hook_sub(f, style)
    if sub == title:
        sub = "여기가면 됨!!"
    hashtags = _build_hashtags(f)
    captions = build_captions(f, title, hashtags, style, sub)
    lines: list[dict[str, Any]] = []
    n = len(cuts)
    if n == 0:
        lines = _legacy_lines(f, style)
    else:
        alloc: dict[int, list[str]] = {i: [] for i in range(n)}
        mid = list(range(1, n - 1)) if n >= 3 else []
        if clauses and mid:
            grouped = _group_clauses(clauses, len(mid))
            for k, gi in enumerate(mid):
                alloc[gi] = grouped[k]
        elif clauses:
            alloc[0] = list(clauses)
        if n == 1:
            memo_t = " ".join(_clause_line(c, 0) for c in alloc[0])
            text = " ".join(x for x in (memo_t, _cta_line(f, style)) if x)
            lines.append({"type": "cta", "text": text, "photo_id": cuts[0]["id"]})
        else:
            hook_t = _hook_line_for_cut(f, style, cuts[0])
            if n == 2 and alloc[0]:
                hook_t = hook_t + " " + " ".join(_clause_line(c, 1 + j) for j, c in enumerate(alloc[0]))
            lines.append({"type": "hook", "text": hook_t, "photo_id": cuts[0]["id"]})
            for i in mid:
                # 한 컷 = 한 줄 유지 → 트래블노트 숏컷 템포 (컷 길이 1.4~2.0초)
                lines.append({"type": "body", "text": _body_line_for_cut(cuts[i], alloc[i], i),
                              "photo_id": cuts[i]["id"]})
            lines.append({"type": "cta", "text": _cta_line(f, style), "photo_id": cuts[-1]["id"]})
    out = {
        "lines": lines,
        "hashtags": hashtags,
        "hook_title": title,
        "hook_sub": sub,
        "hook_style": style,
        "captions": captions,
        "language": "ko",
        "format_template": fmt,
    }
    return _apply_format_ko(out, f, fmt, style)


def generate_script_free(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None,
                         hook_style: str | None = None, language: str | None = None,
                         format_template: str | None = None) -> dict[str, Any]:
    """선택한 컷 수·순서에 1:1 로 맞춘 바이럴 대본 + 2단 훅 배너 + 플랫폼 캡션.

    - 1번 컷 = 훅(오프닝), 2~N-1번 컷 = 각 컷의 scene_type·caption_hint + 숙소 특징 메모 문구(순서대로),
      마지막 컷 = 댓글·저장 유도 CTA. 모든 대본 줄에는 해당 컷 photo_id 가 연결된다.
    - 숙소명·정확한 위치는 끝까지 숨긴다.
    - v1.6.0: 언어(ko/en/ja) · 포맷 템플릿(4종) 지원.
    """
    lang = _norm_language(language)
    fmt = _norm_format(format_template)
    if lang == "ko":
        return _generate_script_free_ko(analysis, photos, hook_style, fmt)
    return _generate_script_free_i18n(analysis, photos, hook_style, lang, fmt)


def _hook_lines(f: dict[str, Any], style: str) -> list[str]:
    """사진 목록 없이 호출된 구버전 호환 훅 문장."""
    ocean, pool, infinity, price = f["ocean"], f["pool"], f["infinity"], f["price"]
    if style == "pov":
        if ocean:
            first = "POV: 문 열자마자 바다가 펼쳐질 때"
        elif pool:
            first = "POV: 방에서 한 걸음, 바로 수영장"
        else:
            first = "POV: 아무도 모르는 숙소에서"
        return [first, "그 순간을 그대로 담았어"]
    if style == "number":
        if price and infinity:
            first = f"1박 {price}에 인피니티풀.. 실화?"
        elif infinity:
            first = "1박 이 가격에 인피니티풀.. 실화?"
        elif price:
            first = f"1박 {price}.. 이 가격 실화?"
        elif ocean:
            first = "1박 이 가격에 오션뷰.. 실화?"
        else:
            first = "이 가격에 이 퀄리티.. 실화?"
        return [first, "숫자로 보면 더 놀라워"]
    if style == "emotion":
        if ocean:
            first = "아무 생각 없이 물멍하고 싶은 날"
        elif pool:
            first = "그냥 물에 푹 빠지고 싶은 날"
        else:
            first = "아무것도 안 하고 싶은 날"
        return [first, "아무도 몰랐으면 하는 곳"]
    if style == "twist":
        return ["잠깐! 예약 전에 꼭 봐", "이 조건 모르면 손해..!!"]
    # curiosity (기본)
    if ocean:
        first = "여기 어디게? 바다 통째로 보임"
    else:
        first = "여기 어디게? 아무도 모르는 숙소"
    return [first, "숙소 이름은 아직 비밀이야"]


def _cta_line(f: dict[str, Any], style: str) -> str:
    """엔딩 댓글·저장 유도 CTA — 숙소명·지역은 공개하지 않는다."""
    if style == "twist":
        return "예약 전에 저장! 궁금하면 댓글에 '숙소'"
    if style == "number":
        return "가성비 확인은 저장! 댓글에 '숙소' 남겨줘"
    if style == "pov":
        return "저장해두고 댓글에 '숙소' 남겨주세요"
    if style == "emotion":
        return "저장해두고 다음 여행 때 바로 가기"
    return "어디인지 궁금하면 댓글에 '숙소' 남겨주세요"


_SYSTEM_PROMPT = (
    "너는 @travel___note 스타일의 한국어 여행 숙소 숏폼(릴스/틱톡/쇼츠) 바이럴 카피라이터다. "
    "조회수 잘 나오는 릴스의 '궁금증 후킹형' 대본을 쓴다. \"숙소 소개문\"은 절대 쓰지 마라.\n"
    "[벤치마킹 예시 — 이런 톤으로 써라]\n"
    "· \"한국의 삿포로 여기! / 산속 세모난 숙소 / 6명에 1박 10만원..??\"\n"
    "· \"서울 숲캉스 숙소가 / 1박에 5만원..??\"\n"
    "· \"객실 마다 가족탕이..?? / 프라이빗 온천 숙소 / 대중탕 갈 필요 없음!! 여기 가면 됨!!\"\n"
    "· 본문 컷 예: \"문 열면 바로 바다\", \"이 가격에 온수풀까지 실화?\", \"아무도 몰랐으면 하는 곳\"\n"
    "[절대 금지 — 하나라도 나오면 실패]\n"
    "1) 브로셔 설명문: '~가 있습니다', '~를 즐길 수 있습니다', '~이 제공됩니다', '~에 위치한', '~을 자랑합니다', "
    "'~으로 유명합니다', '~추천합니다', '~편리합니다' 같은 안내·설명 투 금지.\n"
    "2) 시설 나열식 나열('수영장, 자쿠지, 조식이 있고…') 금지.\n"
    "3) 숙소명·브랜드명·정확한 주소·지역명을 대본·훅·CTA·캡션에 노출 금지 — 숙소명과 위치는 끝까지 숨긴다.\n"
    "[필수 규칙]\n"
    "- 반드시 한국어 구어체 반말/친구 말투. 비유('한국의 삿포로'), 반전 숫자('6명에 1박 10만원..??'), "
    "단정('여기가면 됨!!'), 체감·이득·리액션('문 열면 바로 바다', '이 가격에 온수풀까지 실화?', '아무도 몰랐으면 하는 곳')을 써라.\n"
    "- lines 배열 길이는 선택한 컷 수와 정확히 같아야 하고, i번째 줄은 첨부된 i번째 컷 이미지와 1:1 대응한다. "
    "각 컷 이미지를 실제로 보고, 그 화면에 보이는 것과 그 컷의 장면 태그·컷 한 줄 메모만 묘사하라. 보이지 않는 시설·풍경을 지어내지 말라.\n"
    "- 1번째 줄(type=hook): 1번째 컷에 맞는 1초 후킹 한 줄. 2~N-1번째 줄(type=body): 각 컷의 체감·이득·구어체 리액션. "
    "마지막 줄(type=cta): 댓글·저장 유도 CTA (예: \"어디인지 궁금하면 댓글에 '숙소' 남겨주세요\", \"저장해두고 다음 여행 때 바로 가기\"). "
    "CTA에서도 숙소명·위치를 공개하지 마라.\n"
    "- 한 줄은 공백 포함 10~18자 임팩트 구어체 한 문장(최대 24자). 이모지·해시태그·따옴표 강조 금지.\n"
    "- 핵심 숫자와 강조어는 자막에서 노란색으로 강조되도록 **...** 마크업으로 감싸라. "
    "예: \"1박 **35만원** 실화?\", \"**온수풀**까지 실화?\", \"**프라이빗** 온천 숙소\". 한 줄에 1~2개만.\n"
    "- '특징 메모 핵심 문구'의 소구점은 빠짐없이 살리되, 문구를 그대로 나열하지 말고 10~18자 구어체 리액션으로 녹여라.\n"
    "- hook_title: 화면 위에 크게 띄울 2단 훅 배너의 메인 카피(공백 포함 15자 이내, 노란/흰 대비 타이포). "
    "hook_sub: 그 아래 흰색 알약 박스에 들어갈 서브 카피(18자 이내, 예: \"1박 이 가격 실화..??\", \"여기가면 됨!!\").\n"
    "- 훅 스타일을 반드시 따르라 — curiosity: 비유·궁금증으로 위치를 숨김 / pov: 'POV:' 1인칭 시점 / "
    "number: 반전 가격·숫자 강조 / emotion: 공감·감성 구어체 / twist: '예약 전에 꼭 보세요' 반전·주의.\n"
    "- hashtags: 핵심 해시태그 6~8개(지역명 해시태그 금지). captions: 인스타그램 릴스·틱톡·유튜브 쇼츠에 그대로 붙여넣을 "
    "업로드 캡션으로, 궁금증을 유지하고 댓글에 '숙소'를 유도하라. 숙소명·정확한 위치는 캡션에도 쓰지 마라.\n"
    "반드시 아래 JSON 형식만 출력한다.\n"
    '{"hook_title":"15자 이내 메인 훅","hook_sub":"18자 이내 서브 훅",'
    '"lines":[{"type":"hook","text":"..."},{"type":"body","text":"..."},{"type":"cta","text":"..."}],'
    '"hashtags":["#여행쇼츠","#숙소추천"],'
    '"captions":{"instagram":"캡션 문장","tiktok":"캡션 문장","shorts":"캡션 문장"}}'
)


def _system_prompt_for(language: str | None = None, format_template: str | None = None) -> str:
    lang = _norm_language(language)
    fmt = _norm_format(format_template)
    fmt_meta = format_template_meta(fmt)
    if lang == "ko":
        extra = (f"\n[포맷 템플릿 — {fmt_meta['label']}] {fmt_meta['desc']} "
                 f"이 구조·화법을 반드시 따르라(예: {', '.join(fmt_meta.get('examples') or [])}).")
        if fmt == "guess_location_price":
            extra += (" 훅과 CTA는 위치·가격을 맞히게 하는 퀴즈형으로 쓰고, 정답(숙소명·정확한 위치)은 끝까지 공개하지 마라.")
        elif fmt == "three_things":
            extra += (" 본문 줄은 ① ② ③ 번호를 붙인 리스트형으로 쓰고 CTA는 저장 유도를 우선하라.")
        elif fmt == "checkin_tips":
            extra += (" 훅과 본문은 체크인 전·예약 전에 꼭 알아야 할 팁 화법으로 쓰고, 확인하지 않은 시설·정책을 지어내지 마라.")
        return _SYSTEM_PROMPT + extra
    lang_meta = config.language_meta(lang)
    if lang == "en":
        base = (
            "You are a viral short-form travel-stay copywriter. Write punchy, conversational English copy for "
            "Reels/TikTok/Shorts in the style of high-view hidden-stay reels. Never write brochure descriptions. "
            "Never reveal the hotel name or exact location in lines, hook, CTA, captions or hashtags.\n"
            "- lines length must equal the number of attached cuts; line i describes cut i (look at the image; do not invent).\n"
            "- One short punchy line per cut (about 3~7 words, max ~48 chars). Wrap key numbers/words in **...** for highlight.\n"
            "- hook_title max 26 chars, hook_sub max 34 chars.\n"
            "- hashtags 6~8 English tags. captions: instagram/tiktok/shorts strings.\n"
            "Output ONLY JSON: {\"hook_title\":\"...\",\"hook_sub\":\"...\",\"lines\":[{\"type\":\"hook\",\"text\":\"...\"},...],\"hashtags\":[...],\"captions\":{\"instagram\":\"...\",\"tiktok\":\"...\",\"shorts\":\"...\"}}"
        )
    else:
        base = (
            "あなたはショート動画(リール・TikTok・Shorts)のバイラル旅宿コピーライターです。"
            "日本語の自然な口語で、隠れ家宿の人気リール風のキャッチーな台本を書いてください。紹介文調は禁止。"
            "宿名・正確な場所は台本・フック・CTA・キャプション・ハッシュタグに絶対に出さないでください。\n"
            "- lines の長さは添付されたカット数と同じ。i番目の行はi番目のカット画像を見て書く（見えないものは書かない）。\n"
            "- 1行は短くインパクトのある口語（約8~16文字、最大24文字）。重要な数字・語は **...** で囲む。\n"
            "- hook_title は16文字以内、hook_sub は20文字以内。\n"
            "- hashtags は日本語6~8個。captions は instagram/tiktok/shorts の文字列。\n"
            "JSONのみ出力: {\"hook_title\":\"...\",\"hook_sub\":\"...\",\"lines\":[{\"type\":\"hook\",\"text\":\"...\"},...],\"hashtags\":[...],\"captions\":{\"instagram\":\"...\",\"tiktok\":\"...\",\"shorts\":\"...\"}}"
        )
    return base + f"\n[FORMAT TEMPLATE — {fmt_meta['label']}] {fmt_meta['desc']} Follow this angle and structure."


def _build_user_prompt(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None,
                       hook_style: str | None = None, language: str | None = None,
                       format_template: str | None = None) -> str:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    lang = _norm_language(language)
    fmt = _norm_format(format_template)
    fmt_meta = format_template_meta(fmt)
    meta = hook_style_meta(style)
    f = detect_features(analysis, photos)
    cuts = _selected_photos(photos)
    clauses = parse_memo_clauses(analysis.get("memo") or "")
    cut_info = []
    for i, c in enumerate(cuts, 1):
        flow_on = bool(str(c.get("flow_video_path") or "").strip())
        attached = f"컷 {i} 이미지"
        if flow_on:
            attached += " + Flow 영상 앞/중간 프레임 2장"
        elif c.get("kind") == "video":
            attached += " + 동영상 앞/중간 프레임 2장"
        cut_info.append({
            "컷": i,
            "종류": ("동영상 클립" if c.get("kind") == "video" else "사진") + (" (Flow 영상 연결됨)" if flow_on else ""),
            "장면 태그": c.get("scene_type") or "기타",
            "컷 한 줄 메모": c.get("caption_hint") or "",
            "첨부": attached,
        })
    info = {
        "숙소명(참고용 — 대본·훅·CTA·캡션 어디에도 쓰지 말 것)": _clean_title(analysis.get("title") or ""),
        "지역(대본·훅·CTA·캡션에 노출 금지)": f["region"] or "미상",
        "소개(참고용 — 설명문 그대로 베끼지 말 것)": analysis.get("description") or "",
        "숙소 특징 메모": analysis.get("memo") or "",
        "특징 메모 핵심 문구(소구점을 빠짐없이 구어체로 녹일 것)": clauses,
        "선택한 컷 구성(화면 순서 = 대본 줄 순서, 1:1)": cut_info,
        "선택한 훅 스타일": {"id": style, "label": meta["label"], "설명": meta["desc"], "예시": meta["examples"]},
        "선택한 포맷 템플릿": {"id": fmt, "label": fmt_meta["label"], "설명": fmt_meta["desc"], "예시": fmt_meta.get("examples") or []},
        "출력 언어": config.language_meta(lang)["label"] + f" ({lang})",
        "참고 벤치마킹 카피(@travel___note)": [
            "한국의 삿포로 여기! / 산속 세모난 숙소 / 6명에 1박 10만원..??",
            "서울 숲캉스 숙소가 / 1박에 5만원..??",
            "객실 마다 가족탕이..?? / 프라이빗 온천 숙소 / 대중탕 갈 필요 없음!! 여기 가면 됨!!",
        ],
    }
    n = len(cuts)
    if lang != "ko":
        lang_meta = config.language_meta(lang)
        return (
            f"Create a viral short-form travel-stay script JSON in {lang_meta['label']} ({lang}). "
            f"There are exactly {n} selected cuts; the lines array must have exactly {n} lines, line i matching attached cut image i (1:1).\n"
            f"- line 1 (type=hook): a 1-second hook matching cut 1.\n"
            f"- lines 2..{max(n - 1, 1)} (type=body): describe only what is actually visible in that cut image. Never invent facilities.\n"
            f"- last line (type=cta): comment/save call-to-action, never reveal the hotel name or location.\n"
            f"- Follow the selected hook style and format template: {fmt_meta['label']} — {fmt_meta['desc']}\n"
            f"- hook_title max {lang_meta['title_max']} chars, hook_sub max {lang_meta['sub_max']} chars, written in {lang_meta['label']}.\n"
            "- Write every line, hook, caption and hashtag in the target language only.\n"
            + json.dumps(info, ensure_ascii=False, indent=2)
        )
    return (
        f"아래 숙소 정보로 @travel___note 스타일 '바이럴 궁금증 후킹형' 쇼츠 대본 JSON을 만들어라.\n"
        f"매우 중요: 선택한 컷은 총 {n}개이고, lines 배열은 정확히 {n}줄이어야 한다. i번째 줄은 첨부된 i번째 컷 이미지와 1:1 로 대응한다.\n"
        f"- 1번째 줄(type=hook): 1번째 컷 이미지에 맞는 1초 후킹 한 줄. 비유·반전·단정으로 '어디지?!' 궁금증을 만들어라.\n"
        f"- 2번째~{max(n - 1, 1)}번째 줄(type=body): 해당 컷 이미지에 실제로 보이는 것만 묘사하고, 장면 태그·컷 한 줄 메모를 구어체 리액션으로 살려라. "
        "브로셔 설명문('~가 있습니다', '~를 즐길 수 있습니다', '~에 위치한' 등) 절대 금지.\n"
        "- 동영상 클립이나 Flow 영상이 연결된 컷은 첨부된 '앞/중간 프레임'의 실제 장면(움직임·배치·분위기)까지 보고 자막을 써라.\n"
        "- 마지막 줄(type=cta): 댓글·저장 유도 CTA. 예: \"어디인지 궁금하면 댓글에 '숙소' 남겨주세요\", \"저장해두고 다음 여행 때 바로 가기\". "
        "숙소명·지역은 CTA에서도 공개하지 마라.\n"
        "- 한 줄은 공백 포함 10~18자 임팩트 구어체(최대 24자). 핵심 숫자·강조어는 **...** 로 감싸라(예: **35만원**, **온수풀**).\n"
        "- '특징 메모 핵심 문구'의 소구점은 빠짐없이 구어체로 녹여라.\n"
        "- hook_title(15자 이내 메인) + hook_sub(18자 이내 서브 알약 박스)를 함께 써라. "
        "captions 는 플랫폼별 업로드용 캡션으로, 궁금증 유지 + 댓글 '숙소' 유도, 숙소명·위치 미노출.\n"
        f"- 포맷 템플릿 '{fmt_meta['label']}' 을 반드시 따라라: {fmt_meta['desc']}\n"
        + json.dumps(info, ensure_ascii=False, indent=2)
    )


def _is_video_cut(cut: dict[str, Any]) -> bool:
    """동영상 클립이거나 Google Flow 결과 동영상이 연결된 컷인지."""
    return cut.get("kind") == "video" or bool(str(cut.get("flow_video_path") or "").strip())


def _image_file_part(p: Path) -> tuple[str, str] | None:
    try:
        if not p.exists():
            return None
        im = Image.open(p)
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((768, 768), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=78)
        return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


def _cut_image_part(project_dir: Path | str | None, cut: dict[str, Any]) -> tuple[str, str] | None:
    """선택한 컷의 실제 이미지(동영상이면 추출 썸네일)를 멀티모달 입력용 JPEG base64 로 만든다."""
    if not project_dir:
        return None
    rel = cut.get("thumb") if cut.get("kind") == "video" and cut.get("thumb") else cut.get("file")
    if not rel:
        return None
    try:
        root = Path(project_dir).resolve()
        p = (Path(project_dir) / rel).resolve()
        if root not in p.parents or not p.exists():
            return None
        return _image_file_part(p)
    except Exception:  # noqa: BLE001
        return None


def _video_frame_parts(project_dir: Path | str | None, video_rel: str,
                       cut_id: str) -> list[tuple[str, str]]:
    """동영상(또는 Flow 결과 영상)에서 앞/중간 프레임 2장을 ffmpeg 로 추출해 비전 입력으로 만든다."""
    if not project_dir or not video_rel:
        return []
    try:
        root = Path(project_dir).resolve()
        src = (Path(project_dir) / video_rel).resolve()
        if root not in src.parents or not src.exists():
            return []
    except Exception:  # noqa: BLE001
        return []
    from .ffmpeg_utils import probe_media, run_ffmpeg
    try:
        dur = float(probe_media(src).get("duration") or 0.0)
    except Exception:  # noqa: BLE001
        dur = 0.0
    times = [max(dur * 0.20, 0.05), max(dur * 0.55, 0.15)] if dur > 0.5 else [0.05]
    work = Path(project_dir) / "work"
    work.mkdir(parents=True, exist_ok=True)
    parts: list[tuple[str, str]] = []
    for j, t in enumerate(times, 1):
        out = work / f"cutframe_{cut_id}_{j}.jpg"
        try:
            run_ffmpeg(["-y", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                        "-vf", "scale='min(768,iw)':-2", "-q:v", "3", str(out)], timeout=60)
            part = _image_file_part(out)
            if part:
                parts.append(part)
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                out.unlink(missing_ok=True)
            except OSError:
                pass
    return parts


def _cut_image_parts(project_dir: Path | str | None, cut: dict[str, Any]) -> list[tuple[str, str, str]]:
    """컷 하나의 비전 입력 목록: [(라벨, mime, base64)] — 동영상/Flow 컷은 추가로 앞·중간 프레임 2장."""
    out: list[tuple[str, str, str]] = []
    part = _cut_image_part(project_dir, cut)
    if part:
        out.append(("대표 이미지", part[0], part[1]))
    flow_rel = str(cut.get("flow_video_path") or "").strip()
    if flow_rel:
        labels = ["Flow 영상 앞 프레임", "Flow 영상 중간 프레임"]
        frames = _video_frame_parts(project_dir, flow_rel, str(cut.get("id") or "cut"))
        for k, fp in enumerate(frames):
            out.append((labels[k] if k < len(labels) else f"Flow 영상 프레임 {k + 1}", fp[0], fp[1]))
    elif cut.get("kind") == "video" and cut.get("file"):
        labels = ["동영상 앞 프레임", "동영상 중간 프레임"]
        frames = _video_frame_parts(project_dir, str(cut["file"]), str(cut.get("id") or "cut"))
        for k, fp in enumerate(frames):
            out.append((labels[k] if k < len(labels) else f"동영상 프레임 {k + 1}", fp[0], fp[1]))
    return out


def _parse_llm_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ScriptError("LLM 응답에서 JSON을 찾지 못했습니다.")
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            raise ScriptError(f"LLM 응답 JSON 파싱 실패: {exc}") from exc
    raw_lines = data.get("lines") or []
    lines: list[dict[str, str]] = []
    for i, ln in enumerate(raw_lines[:15]):
        if isinstance(ln, str):
            t, txt = ("hook" if i == 0 else "cta" if i == len(raw_lines) - 1 else "body"), ln
        elif isinstance(ln, dict):
            t = ln.get("type") if ln.get("type") in ("hook", "body", "cta") else "body"
            txt = str(ln.get("text") or "").strip()
        else:
            continue
        txt = re.sub(r"\s+", " ", txt).strip()
        if txt:
            lines.append({"type": t, "text": txt})
    if not lines:
        raise ScriptError("LLM이 빈 대본을 반환했습니다.")
    tags = data.get("hashtags") or []
    hashtags = []
    for t in tags:
        t = str(t).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.replace(" ", "")
        hashtags.append(t)
    caps = data.get("captions") if isinstance(data.get("captions"), dict) else {}
    return {
        "lines": lines,
        "hashtags": hashtags[:8],
        "hook_title": str(data.get("hook_title") or "").strip(),
        "hook_sub": str(data.get("hook_sub") or "").strip(),
        "captions": caps,
    }


def _align_lines_to_cuts(llm_lines: list[dict[str, Any]], analysis: dict[str, Any],
                         photos: list[dict[str, Any]] | None, style: str,
                         language: str | None = None, format_template: str | None = None) -> list[dict[str, Any]]:
    """LLM 대본 줄을 선택한 컷 수·순서에 1:1 로 맞춘다(photo_id 연결 · 부족분 보충)."""
    cuts = _selected_photos(photos)
    n = len(cuts)
    if n == 0:
        return llm_lines
    backup = generate_script_free(analysis, photos, style, language=language,
                                  format_template=format_template)["lines"]
    lines = [dict(ln) for ln in llm_lines if (ln.get("text") or "").strip()]
    if len(lines) > n:
        head = lines[:n - 1]
        tail = lines[n - 1:]
        last = dict(tail[-1])
        extra = " ".join(str(l.get("text") or "").strip() for l in tail[:-1] if l.get("text"))
        if extra and len(head) >= 2:
            head[-1] = dict(head[-1])
            head[-1]["text"] = (str(head[-1].get("text") or "").rstrip(" .") + " " + extra).strip()[:200]
        lines = head + [last]
    elif len(lines) < n:
        for i in range(len(lines), n):
            lines.append(dict(backup[i]))
    out: list[dict[str, Any]] = []
    for i, ln in enumerate(lines[:n]):
        t = "hook" if i == 0 else ("cta" if i == n - 1 else "body")
        out.append({"type": t, "text": re.sub(r"\s+", " ", str(ln.get("text") or "")).strip(),
                    "photo_id": cuts[i]["id"]})
    return out


def _ensure_memo_in_lines(lines: list[dict[str, Any]], clauses: list[str], region: str = "") -> None:
    """특징 메모 소구점이 빠짐없이 본문 줄에 들어가게 보장한다(**강조** 마크업은 벗겨 비교)."""
    if not clauses or not lines:
        return
    mids = lines[1:-1] if len(lines) >= 3 else lines
    if not mids:
        mids = lines
    for cl in clauses:
        short = _compact_clause(cl, region=region)
        if not short:
            continue
        norm_cl = re.sub(r"\s+", "", strip_emphasis(short))
        joined = re.sub(r"\s+", "", " ".join(strip_emphasis(str(l.get("text") or "")) for l in mids))
        if norm_cl in joined:
            continue
        tgt = min(mids, key=lambda l: len(str(l.get("text") or "")))
        txt = strip_emphasis(str(tgt.get("text") or "")).rstrip(" .!")
        tgt["text"] = re.sub(r"\s+", " ", f"{txt}, {short}").strip()[:200]


_BROCHURE_SUBS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"즐길 수 있습니다\.?"), " 즐길 수 있어요"),
    (re.compile(r"이용할 수 있습니다\.?"), " 이용할 수 있어요"),
    (re.compile(r"제공(?:합니다|됩니다|해 드립니다)\.?"), " 나와요"),
    (re.compile(r"자랑합니다\.?"), " 좋아"),
    (re.compile(r"위치한"), "있는"),
    (re.compile(r"추천합니다\.?"), " 추천해요"),
    (re.compile(r"있습니다\.?"), " 있어요"),
    (re.compile(r"입니다\.?"), "이야"),
]


def _hide_secrets(text: str, analysis: dict[str, Any], f: dict[str, Any]) -> str:
    """숙소명·지역명이 대본·캡션에 새어 나오지 않게 '이 숙소'/'여기'로 바꾼다."""
    s = str(text or "")
    name = _clean_title(analysis.get("title") or "")
    for token in sorted({name, name.split(" ")[0] if name else "", f.get("region") or ""}, key=len, reverse=True):
        if not token or len(token) < 2:
            continue
        if token in s:
            s = s.replace(token, "이 숙소" if token == name and name else "여기")
    return re.sub(r"\s+", " ", s).strip()


def _viralize_line(text: str, analysis: dict[str, Any], f: dict[str, Any]) -> str:
    """LLM 대본 줄에서 브로셔 문체·숙소명/지역 노출을 걷어내고 구어체로 다듬는다."""
    s = strip_emphasis(str(text or ""))
    # **강조** 마크업은 유지하고 싶으므로 분리 후 처리
    marks: list[str] = []

    def _hold(m: re.Match[str]) -> str:
        marks.append(m.group(1))
        return f"\x00{len(marks) - 1}\x00"

    s = re.sub(r"\*\*(.+?)\*\*", _hold, s)
    s = _hide_secrets(s, analysis, f)
    for pat, rep in _BROCHURE_SUBS:
        s = pat.sub(rep, s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\x00(\d+)\x00", lambda m: f"**{marks[int(m.group(1))]}**", s)
    return s


def _finalize_script(out: dict[str, Any], analysis: dict[str, Any], photos: list[dict[str, Any]] | None,
                     hook_style: str | None, language: str | None = None,
                     format_template: str | None = None) -> dict[str, Any]:
    """LLM/무료 결과 모두 1:1 컷 정렬 · hook_title · hook_sub · hashtags(6~8개) 구조를 보장한다."""
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    lang = _norm_language(language)
    fmt = _norm_format(format_template)
    f = detect_features(analysis, photos)
    region = f.get("region") or ""
    if out.get("lines") and _selected_photos(photos):
        out["lines"] = _align_lines_to_cuts(out.get("lines") or [], analysis, photos, style, lang, fmt)
        if lang == "ko":
            _ensure_memo_in_lines(out["lines"], parse_memo_clauses(analysis.get("memo") or ""), region)
    for ln in out.get("lines") or []:
        if lang == "ko":
            ln["text"] = _viralize_line(ln.get("text") or "", analysis, f)
        else:
            ln["text"] = _hide_secrets(re.sub(r"\s+", " ", str(ln.get("text") or "")).strip(), analysis, f)
    if lang != "ko":
        return _finalize_script_i18n(out, analysis, f, style, lang, fmt, region)
    raw_title = out.get("hook_title") or ""
    raw_sub = out.get("hook_sub") or ""
    title = fit_hook_title(raw_title) if raw_title else ""
    if not title or _hide_secrets(title, analysis, f) != title:
        title = build_hook_title(f, style)
    if f.get("region") and f["region"] in title:
        title = build_hook_title(f, style)
    sub = fit_hook_sub(raw_sub) if raw_sub else ""
    if not sub or _hide_secrets(sub, analysis, f) != sub:
        sub = build_hook_sub(f, style)
    if sub == title:
        sub = fit_hook_sub("여기가면 됨!!")
    hashtags = [t for t in _pad_hashtags(out.get("hashtags") or _build_hashtags(f), f)
                if not (region and region in t)]
    if len(hashtags) < 6:
        hashtags = _pad_hashtags(hashtags, f)
    raw_caps = out.get("captions") if isinstance(out.get("captions"), dict) else {}
    free_caps = build_captions(f, title, hashtags, style, sub)
    caps: dict[str, dict[str, Any]] = {}
    for key in ("instagram", "tiktok", "shorts"):
        base = free_caps[key]
        rc = raw_caps.get(key)
        cap_text, extra_tags = "", []
        if isinstance(rc, dict):
            cap_text = str(rc.get("caption") or "").strip()
            extra_tags = [str(t) for t in (rc.get("hashtags") or []) if str(t).strip()]
        elif isinstance(rc, str):
            cap_text = rc.strip()
        if not cap_text:
            cap_text = base["caption"]
        else:
            cap_text = _hide_secrets(cap_text, analysis, f)
            for pat, rep in _BROCHURE_SUBS:
                cap_text = pat.sub(rep, cap_text)
            cap_text = re.sub(r"\s+", " ", cap_text).strip()
        tags = extra_tags or base["hashtags"]
        tags = [t if t.startswith("#") else "#" + t.replace(" ", "") for t in tags if t][:8]
        tags = [t for t in _pad_hashtags(tags, f) if not (region and region in t)]
        if len(tags) < 6:
            tags = _pad_hashtags(tags, f)
        tags = [t for t in tags if not (region and region in t)]
        caps[key] = {"label": base["label"], "caption": cap_text, "hashtags": tags}
    out["hashtags"] = hashtags
    out["hook_title"] = title
    out["hook_sub"] = sub
    out["hook_style"] = style
    out["language"] = lang
    out["format_template"] = fmt
    out["captions"] = caps
    return out


def _finalize_script_i18n(out: dict[str, Any], analysis: dict[str, Any], f: dict[str, Any],
                          style: str, lang: str, fmt: str, region: str) -> dict[str, Any]:
    """EN/JA LLM·무료 대본 마무리 — 언어별 길이 제한·기본 문구·캡션·해시태그 보장."""
    tmax, smax = config.hook_title_max(lang), config.hook_sub_max(lang)
    default_sub = "You have to go here!!" if lang == "en" else "ここ行くべき!!"
    title = fit_hook_title(out.get("hook_title") or "", tmax) if out.get("hook_title") else ""
    if not title or _hide_secrets(title, analysis, f) != title or (region and region in title):
        title = _hook_title_i18n(f, style, lang, fmt)
    sub = fit_hook_sub(out.get("hook_sub") or "", smax) if out.get("hook_sub") else ""
    if not sub or _hide_secrets(sub, analysis, f) != sub:
        sub = _hook_sub_i18n(f, style, lang, fmt)
    if sub == title:
        sub = fit_hook_sub(default_sub, smax)
    raw_tags = out.get("hashtags") or _build_hashtags_i18n(f, lang)
    tags0 = [str(t).strip() for t in raw_tags if str(t).strip()]
    tags0 = [t if t.startswith("#") else "#" + t.replace(" ", "") for t in tags0]
    hashtags = _pad_hashtags(tags0, f)
    if len(hashtags) < 6:
        hashtags = _pad_hashtags(hashtags + [t for t in _build_hashtags_i18n(f, lang) if t not in hashtags], f)
    hashtags = [t for t in hashtags if not (region and region in t)][:8]
    raw_caps = out.get("captions") if isinstance(out.get("captions"), dict) else {}
    free_caps = build_captions_i18n(f, title, hashtags, style, sub, lang, fmt)
    caps: dict[str, dict[str, Any]] = {}
    for key in ("instagram", "tiktok", "shorts"):
        base = free_caps[key]
        rc = raw_caps.get(key)
        cap_text, extra_tags = "", []
        if isinstance(rc, dict):
            cap_text = str(rc.get("caption") or "").strip()
            extra_tags = [str(t) for t in (rc.get("hashtags") or []) if str(t).strip()]
        elif isinstance(rc, str):
            cap_text = rc.strip()
        if not cap_text:
            cap_text = base["caption"]
        else:
            cap_text = _hide_secrets(re.sub(r"\s+", " ", cap_text).strip(), analysis, f)
        tags = extra_tags or base["hashtags"]
        tags = [t if t.startswith("#") else "#" + t.replace(" ", "") for t in tags if t][:8]
        tags = _pad_hashtags(tags, f)
        if len(tags) < 6:
            tags = _pad_hashtags(tags + [t for t in base["hashtags"] if t not in tags], f)
        caps[key] = {"label": base["label"], "caption": cap_text, "hashtags": tags}
    out["hashtags"] = hashtags
    out["hook_title"] = title
    out["hook_sub"] = sub
    out["hook_style"] = style
    out["language"] = lang
    out["format_template"] = fmt
    out["captions"] = caps
    return out


def gemini_model_candidates(configured: str | None) -> list[str]:
    """설정에 입력된 모델을 우선으로 하고, 404 폴백 후보를 중복 없이 뒤에 붙인다."""
    first = (configured or "").strip() or config.GEMINI_MODEL_FALLBACKS[0]
    out = [first]
    for m in config.GEMINI_MODEL_FALLBACKS:
        if m not in out:
            out.append(m)
    return out


def _is_gemini_model_unavailable(status_code: int, text: str) -> bool:
    """Google AI Studio 신규 키에서 폐기된 모델을 요청했을 때 오는 오류인지 판별한다."""
    if status_code == 404:
        return True
    low = (text or "").lower()
    if status_code == 400:
        return any(k in low for k in ("is no longer available", "no longer available to new users",
                                      "not found", "not exist", "not supported"))
    return False


async def _gemini_post_json(url: str, key: str, body: dict[str, Any]) -> httpx.Response:
    """Gemini generateContent POST (테스트에서 monkeypatch 할 수 있게 분리)."""
    async with httpx.AsyncClient(timeout=120) as client:
        return await client.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=body)


async def _gemini_generate_with_fallback(key: str, models: list[str], body: dict[str, Any]) -> tuple[httpx.Response, str]:
    """models 순서대로 호출하고, 모델이 없을 때(HTTP 404)만 다음 후보로 폴백 재시도한다."""
    last_resp: httpx.Response | None = None
    last_model = models[0]
    for i, model in enumerate(models):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            r = await _gemini_post_json(url, key, body)
        except httpx.HTTPError as exc:
            raise ScriptError(f"Gemini 요청 실패: {exc}") from exc
        last_resp, last_model = r, model
        if r.status_code < 400:
            return r, model
        if _is_gemini_model_unavailable(r.status_code, r.text) and i < len(models) - 1:
            continue
        raise ScriptError(f"Gemini 오류 (HTTP {r.status_code}, 모델 {model}): {r.text[:300]}")
    if last_resp is None:
        raise ScriptError("Gemini 요청을 보내지 못했습니다.")
    raise ScriptError(f"Gemini 오류 (HTTP {last_resp.status_code}, 모델 {last_model}): {last_resp.text[:300]}")


async def generate_script_llm(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                              settings: dict[str, Any], hook_style: str | None = None,
                              project_dir: Path | str | None = None,
                              language: str | None = None,
                              format_template: str | None = None) -> dict[str, Any]:
    lang = _norm_language(language)
    fmt = _norm_format(format_template)
    user_prompt = _build_user_prompt(analysis, photos, hook_style, lang, fmt)
    system_prompt = _system_prompt_for(lang, fmt)
    cuts = _selected_photos(photos)
    images: list[tuple[int, str, str, str]] = []
    for i, cut in enumerate(cuts, 1):
        for label, mime, b64 in _cut_image_parts(project_dir, cut):
            images.append((i, label, mime, b64))
    if provider == "openai":
        key = config.get_api_key("openai", settings)
        if not key:
            raise ScriptError("OpenAI API 키가 설정되어 있지 않습니다. 설정 화면에서 입력하거나 무료 백코치 공식을 선택해 주세요.")
        model = settings.get("openai_model") or "gpt-4o-mini"
        if images:
            blocks: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            for ci, label, mime, b64 in images:
                blocks.append({"type": "text", "text": f"컷 {ci} {label}"})
                blocks.append({"type": "image_url",
                               "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "low"}})
            user_content: Any = blocks
        else:
            user_content = user_prompt
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "temperature": 0.85,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_content},
                        ],
                    },
                )
        except httpx.HTTPError as exc:
            raise ScriptError(f"OpenAI 요청 실패: {exc}") from exc
        if r.status_code >= 400:
            raise ScriptError(f"OpenAI 오류 (HTTP {r.status_code}): {r.text[:300]}")
        content = (((r.json().get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        out = _finalize_script(_parse_llm_json(content), analysis, photos, hook_style, lang, fmt)
        out["provider"] = "openai"
        return out
    if provider == "gemini":
        key = config.get_api_key("gemini", settings)
        if not key:
            raise ScriptError("Gemini API 키가 설정되어 있지 않습니다. 설정 화면에서 입력하거나 무료 백코치 공식을 선택해 주세요.")
        models = gemini_model_candidates(settings.get("gemini_model"))
        parts: list[dict[str, Any]] = [{"text": user_prompt}]
        for ci, label, mime, b64 in images:
            parts.append({"text": f"컷 {ci} {label}"})
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})
        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
        }
        r, used_model = await _gemini_generate_with_fallback(key, models, body)
        data = r.json()
        try:
            rparts = data["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in rparts)
        except (KeyError, IndexError) as exc:
            raise ScriptError(f"Gemini 응답 형식이 예상과 다릅니다: {str(data)[:200]}") from exc
        out = _finalize_script(_parse_llm_json(content), analysis, photos, hook_style, lang, fmt)
        out["provider"] = "gemini"
        out["model"] = used_model
        return out
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


async def generate_script(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                          settings: dict[str, Any], hook_style: str | None = None,
                          project_dir: Path | str | None = None, language: str | None = None,
                          format_template: str | None = None) -> dict[str, Any]:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    lang = _norm_language(language)
    fmt = _norm_format(format_template)
    if provider == "free":
        out = generate_script_free(analysis, photos, style, language=lang, format_template=fmt)
        out["provider"] = "free"
        return out
    if provider in ("openai", "gemini"):
        return await generate_script_llm(provider, analysis, photos, settings, style, project_dir=project_dir,
                                         language=lang, format_template=fmt)
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


def script_full_text(lines: list[dict[str, Any]], hashtags: list[str] | None = None) -> str:
    body = "\n".join(strip_emphasis((ln.get("text") or "").strip()) for ln in lines
                     if strip_emphasis((ln.get("text") or "").strip()))
    if hashtags:
        body += "\n\n" + " ".join(hashtags)
    return body.strip()
