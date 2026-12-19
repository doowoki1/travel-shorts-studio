"""v1.6.0 단위 테스트 — 표준 라이브버리 unittest (외부 네트워크 없이 로컬 ffmpeg만 사용).

실행: python -m unittest discover -s tests -v
- TSS_DATA_DIR 를 임시 폴더로 지정하므로 사용자의 data/ 폴더는 건드리지 않습니다.
- Edge-TTS 대신 로컬 합성 오디오로 목을 씌워 비트 스냅·카라오케 ASS·다국어 음성 선택을 검증합니다.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="tss_v160_test_")
os.environ["TSS_DATA_DIR"] = _TMP

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import (  # noqa: E402
    __version__, audio_analysis, composer, config, main, overlays, script_engine, store, subtitles,
    tts_engine, video_engine,
)
from app.ffmpeg_utils import probe_media, run_ffmpeg  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


def _ffmpeg_sine_mp3(path: Path, seconds: float, freq: int = 440, sr: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(["-y", "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate={sr}:duration={seconds:.2f}",
                "-c:a", "libmp3lame", "-b:a", "64k", str(path)], timeout=60)


def _project_photos(n: int = 4) -> list[dict]:
    scene = ["야외 수영장", "실내 온수풀", "객실/침실", "오션뷰/전망", "자쿠지/스파"]
    return [{"id": f"p{i + 1}", "name": f"0{i + 1}.jpg", "file": f"source/{i + 1}.jpg", "kind": "image",
             "tag": "물" if i < 2 else "객실", "selected": True, "order": i + 1, "camera": "zoom_in",
             "effect": "none", "people": False, "excluded": False, "duration": 3.0,
             "scene_type": scene[i % len(scene)], "caption_hint": ""} for i in range(n)]


def _make_project(pid: str, photos: list[dict], *, language="ko", snap=True, beats=4, bgm="house124",
                  style="travelnote", karaoke=True, tts_voice="ko-KR-SunHiNeural") -> dict:
    p = store.new_project("테스트 프로젝트")
    p["id"] = pid
    p["photos"] = photos
    p["analysis"] = {"title": "여수 오션뷰 풀빌라", "description": "인피니티풀 오션뷰", "memo": "실내 온수풀, 평일 10만원대",
                     "region": "여수"}
    p["video"].update({"pacing": "travelnote_shortcut", "snap_to_beat": snap, "snap_beats": beats,
                       "keep_clip_audio": False, "sfx_kind": "whoosh"})
    p["script"].update({"language": language, "format_template": "curiosity_gap", "hook_style": "curiosity"})
    p["tts"].update({"voice": tts_voice, "subtitle_style": style, "karaoke": karaoke, "rate": 1.2, "max_chars": 15,
                     "bgm": {"kind": bgm, "file": "", "volume_db": -18.0, "bpm": 0.0, "bpm_auto": 0.0,
                             "bpm_source": "", "bpm_confidence": 0.0}})
    store.ensure_project_dirs(pid)
    store.save_project(p)
    return p


class TestVersionAndConfig(unittest.TestCase):
    def test_version_1_6_0_and_cache_busting(self):
        self.assertEqual(__version__, "1.6.0")
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("styles.css?v=1.6.0", html)
        self.assertIn("app.js?v=1.6.0", html)
        self.assertIn("v1.6.0", html)
        self.assertIn('id="version-badge"', html)

    def test_bgm_pack_6_with_bpm_mood(self):
        music = [p for p in config.BGM_PRESETS if p["id"] != "none"]
        self.assertEqual(len(music), 6)
        ids = {p["id"] for p in music}
        self.assertTrue({"wave", "lofi", "house124", "tropical112", "cinematic85", "acoustic96"} <= ids)
        for p in music:
            self.assertIn("bpm", p)
            self.assertIn("mood", p)
            self.assertTrue(p["mood"])
        self.assertEqual(audio_analysis.preset_bpm("house124"), 124.0)
        self.assertEqual(audio_analysis.preset_bpm("tropical112"), 112.0)
        self.assertEqual(audio_analysis.preset_bpm("cinematic85"), 85.0)
        self.assertEqual(audio_analysis.preset_bpm("acoustic96"), 96.0)

    def test_sfx_presets_and_languages(self):
        self.assertEqual(config.SFX_IDS, ["whoosh", "pop", "ding", "click", "none"])
        self.assertEqual(config.LANGUAGE_IDS, ["ko", "en", "ja"])
        voice_ids = {v["id"] for v in config.VOICES}
        self.assertTrue({"ko-KR-SunHiNeural", "en-US-AriaNeural", "ja-JP-NanamiNeural"} <= voice_ids)
        self.assertEqual([o["id"] for o in config.SNAP_BEATS_OPTIONS], [2, 4])
        self.assertEqual(config.VIDEO_CLIP_MAX_SOURCE, 8.0)
        self.assertEqual(subtitles.SUBTITLE_STYLE_IDS, ["travelnote", "neon", "glass", "minimal"])
        self.assertEqual(script_engine.FORMAT_TEMPLATE_IDS,
                         ["curiosity_gap", "guess_location_price", "three_things", "checkin_tips"])
        self.assertEqual(overlays.GRAPHIC_TEMPLATE_IDS,
                         ["price_stamp", "checklist3", "rating_badge", "location_card", "prebooking_tip"])


class TestAudioAndBgm(unittest.TestCase):
    def test_bpm_estimation_on_click_track(self):
        wav = Path(_TMP) / "click124.wav"
        beat = 60 / 124
        e = f"0.8*exp(-40*mod(t,{beat:.5f}))*sin(2*PI*1000*mod(t,{beat:.5f}))+0.3*sin(2*PI*110*t)"
        run_ffmpeg(["-y", "-f", "lavfi", "-i", f"aevalsrc='{e}|{e}':s=44100:d=8", "-c:a", "pcm_s16le", str(wav)])
        res = audio_analysis.estimate_bpm(wav)
        self.assertGreater(res["bpm"], 0)
        self.assertLessEqual(abs(res["bpm"] - 124), 3.0, res)
        self.assertGreater(res["confidence"], 0)
        # 무음 → 0 BPM (예외 없이)
        silent = audio_analysis.estimate_bpm_from_onsets([0.0] * 100)
        self.assertEqual(silent["bpm"], 0.0)

    def test_builtin_rhythmic_bgm_synthesis(self):
        for kind in ("house124", "tropical112", "cinematic85", "acoustic96"):
            path = tts_engine.ensure_builtin_bgm(kind)
            info = probe_media(path)
            self.assertTrue(path.exists() and path.stat().st_size > 100000, kind)
            self.assertGreaterEqual(info["duration"], 30.0, kind)
            self.assertTrue(info["has_audio"])
            est = audio_analysis.estimate_bpm(path)["bpm"]
            declared = audio_analysis.preset_bpm(kind)
            self.assertLessEqual(abs(est - declared), 4.0, f"{kind}: declared {declared}, est {est}")
            # 두 번째 호출은 캐시 재사용
            self.assertEqual(tts_engine.ensure_builtin_bgm(kind), path)

    def test_sfx_4kinds_synthesis(self):
        for kind in ("whoosh", "pop", "ding", "click"):
            p = tts_engine.ensure_sfx(kind)
            self.assertTrue(p.exists() and p.stat().st_size > 1000, kind)
            self.assertGreater(probe_media(p)["duration"], 0.02, kind)
        with self.assertRaises(tts_engine.TTSError):
            tts_engine.ensure_sfx("none")

    def test_bgm_effective_bpm_manual_and_auto(self):
        self.assertEqual(audio_analysis.bgm_effective_bpm({"kind": "house124"}), 124.0)
        self.assertEqual(audio_analysis.bgm_effective_bpm({"kind": "custom", "bpm": 128.0}), 128.0)
        self.assertEqual(audio_analysis.bgm_effective_bpm({"kind": "custom", "bpm": 0.0}), 0.0)
        self.assertEqual(audio_analysis.bgm_effective_bpm({"kind": "none"}), 0.0)


class TestSubtitles(unittest.TestCase):
    def test_styles_and_karaoke_ass(self):
        cues = subtitles.allocate_cues(
            [{"text": "어디게? **인피니티풀**", "start": 0.0, "end": 2.0, "type": "hook"}], 15, "ko")
        tmp = Path(_TMP) / "subs"
        tmp.mkdir(exist_ok=True)
        outputs = {}
        for style in subtitles.SUBTITLE_STYLE_IDS:
            p = tmp / f"{style}.ass"
            subtitles.write_ass(cues, p, 15, style=style, karaoke=True, language="ko")
            outputs[style] = p.read_text(encoding="utf-8")
            self.assertIn(",Kara,", outputs[style], style)
            self.assertIn("\\k", outputs[style], style)
        self.assertIn("Style: Box", outputs["travelnote"])
        self.assertIn("Style: NeonGlow", outputs["neon"])
        self.assertIn("&H5CFFFFFF", outputs["glass"])
        self.assertNotIn("Style: Box", outputs["minimal"])
        self.assertIn("&H4A6BFF", outputs["minimal"])
        # 카라오케 OFF → 강조 태그(\c) 사용, Kara 스타일 미사용
        p = tmp / "off.ass"
        subtitles.write_ass(cues, p, 15, style="travelnote", karaoke=False, language="ko")
        off = p.read_text(encoding="utf-8")
        self.assertNotIn(",Kara,", off)
        self.assertIn("\\c&H00E6FF&", off)

    def test_word_timing_and_chunking_by_language(self):
        cues = subtitles.allocate_cues(
            [{"text": "어디게? 인피니티풀", "start": 0.0, "end": 2.0, "type": "hook"}], 15, "ko")
        words = cues[0]["words"]
        self.assertEqual([w["text"] for w in words], ["어디게?", "인피니티풀"])
        self.assertAlmostEqual(words[0]["start"], 0.0, places=2)
        self.assertAlmostEqual(words[-1]["end"], 2.0, places=2)
        self.assertLessEqual(words[0]["end"], words[1]["start"] + 0.01)
        # 일본어는 공백 없이 글자 단위 청크/카라오케 토큰
        ja_chunks = subtitles.split_into_chunks("こんにちは旅行ショートです", 6, "ja")
        self.assertTrue(all(len(c) <= 6 for c in ja_chunks))
        self.assertEqual("".join(ja_chunks), "こんにちは旅行ショートです")
        ja_cues = subtitles.allocate_cues(
            [{"text": "こんにちは旅行", "start": 0.0, "end": 1.5, "type": "body"}], 10, "ja")
        self.assertEqual(len(ja_cues[0]["words"]), 7)  # 1글자 토큰 (こんにちは旅行)
        # 영어는 단어 단위
        en_cues = subtitles.allocate_cues(
            [{"text": "Where is this?? The outdoor pool", "start": 0.0, "end": 2.0, "type": "hook"}], 40, "en")
        self.assertEqual([w["text"] for w in en_cues[0]["words"]],
                         ["Where", "is", "this??", "The", "outdoor", "pool"])

    def test_estimate_audio_duration_language(self):
        lines = [{"text": "안녕하세요 반갑습니다"}]
        ko = subtitles.estimate_audio_duration(lines, 1.2, "ko")
        en = subtitles.estimate_audio_duration([{"text": "Hello and welcome to this stay"}], 1.2, "en")
        ja = subtitles.estimate_audio_duration([{"text": "こんにちは、ようこそ"}], 1.2, "ja")
        self.assertTrue(ko > 0 and en > 0 and ja > 0)
        self.assertNotAlmostEqual(ko, en, places=2)


class TestOverlays(unittest.TestCase):
    def test_five_graphic_templates_render_png(self):
        d = Path(_TMP) / "gfx_proj"
        d.mkdir(parents=True, exist_ok=True)
        for tmpl in overlays.GRAPHIC_TEMPLATES:
            info = overlays.ensure_graphic_overlay(d, tmpl["id"], {})
            p = Path(info["path"])
            self.assertTrue(p.exists(), tmpl["id"])
            with Image.open(p) as im:
                self.assertEqual(im.size[0], config.VIDEO_W)
                self.assertGreater(im.size[1], 80)
                self.assertEqual(im.mode, "RGBA")
            self.assertGreaterEqual(info["y"], 400)
            self.assertLessEqual(info["y"], 900)
            # 같은 입력이면 캐시 재사용
            self.assertEqual(overlays.ensure_graphic_overlay(d, tmpl["id"], {})["path"], str(p))
        # 필드 길이 제한
        info = overlays.ensure_graphic_overlay(d, "price_stamp", {"sale": "가" * 50})
        self.assertLessEqual(len(info["fields"]["sale"]), 14)

    def test_hook_banner_language_limits(self):
        d = Path(_TMP) / "banner_proj"
        d.mkdir(parents=True, exist_ok=True)
        info = overlays.ensure_hook_banner(d, "Hidden ocean stay", "curiosity",
                                           sub_text="Price for real?!", title_max=28, sub_max=34)
        self.assertEqual(info["text"], "Hidden ocean stay")
        self.assertTrue(Path(info["path"]).exists())


class TestScriptEngine(unittest.TestCase):
    def setUp(self):
        self.analysis = {"title": "여수 오션뷰 풀빌라", "description": "인피니티풀 오션뷰 풀빌라",
                         "memo": "고래 벽화 실내 온수풀, 평일 10만원대, 루프탑 야경", "region": "여수"}
        self.photos = _project_photos(7)

    def test_ko_format_templates(self):
        for fmt in script_engine.FORMAT_TEMPLATE_IDS:
            out = script_engine.generate_script_free(self.analysis, self.photos, "curiosity", "ko", fmt)
            self.assertEqual(out["format_template"], fmt)
            self.assertEqual(len(out["lines"]), 7)
            self.assertTrue(out["hook_title"] and out["hook_sub"])
            self.assertGreaterEqual(len(out["captions"]), 3)
        three = script_engine.generate_script_free(self.analysis, self.photos, "curiosity", "ko", "three_things")
        self.assertIn("3가지", three["hook_title"])
        self.assertTrue(three["lines"][1]["text"].startswith("①"))
        guess = script_engine.generate_script_free(self.analysis, self.photos, "curiosity", "ko", "guess_location_price")
        self.assertIn("맞혀", guess["hook_title"] + guess["lines"][0]["text"])
        tips = script_engine.generate_script_free(self.analysis, self.photos, "curiosity", "ko", "checkin_tips")
        self.assertIn("예약", tips["hook_title"])

    def test_en_ja_free_scripts(self):
        en = script_engine.generate_script_free(self.analysis, self.photos, "number", "en", "guess_location_price")
        self.assertEqual(en["language"], "en")
        self.assertFalse(any("\uac00" <= ch <= "\ud7a3" for ch in en["hook_title"] + en["hook_sub"]))
        self.assertFalse(any("\uac00" <= ch <= "\ud7a3" or "\u3040" <= ch <= "\u30ff"
                             for ln in en["lines"] for ch in ln["text"]))
        self.assertLessEqual(len(en["hook_title"]), config.hook_title_max("en"))
        self.assertIn("₩", "".join(ln["text"] for ln in en["lines"]) + en["hook_title"] + en["hook_sub"])
        self.assertGreaterEqual(len(en["hashtags"]), 6)
        self.assertTrue(all(t.startswith("#") for t in en["hashtags"]))
        ja = script_engine.generate_script_free(self.analysis, self.photos, "emotion", "ja", "three_things")
        text = "".join(ln["text"] for ln in ja["lines"])
        self.assertIn("この3つだけ見て", text + ja["hook_title"])
        self.assertTrue(any("\u3040" <= ch <= "\u30ff" for ch in text))
        self.assertLessEqual(len(ja["hook_title"]), config.hook_title_max("ja"))
        self.assertGreaterEqual(len(ja["hashtags"]), 6)
        # 헤더·프롬프트 다국어/포맷 반영
        self.assertIn("English", script_engine._system_prompt_for("en", "three_things"))
        self.assertIn("日本語", script_engine._system_prompt_for("ja", "curiosity_gap"))
        self.assertIn("three_things", script_engine._build_user_prompt(self.analysis, self.photos, "pov", "en", "three_things")
                      or "3가지" in script_engine._build_user_prompt(self.analysis, self.photos, "pov", "ko", "three_things"))
        prompt_ko = script_engine._build_user_prompt(self.analysis, self.photos, "pov", "ko", "guess_location_price")
        self.assertIn("위치/가격 맞히기", prompt_ko)
        prompt_ja = script_engine._build_user_prompt(self.analysis, self.photos, "pov", "ja", "checkin_tips")
        self.assertIn("(ja)", prompt_ja)
        self.assertIn("체크인 전후/예약 팁", prompt_ja)

    def test_llm_finalize_multilingual(self):
        out = {"hook_title": "Hidden ocean-view stay", "hook_sub": "₩100,000 a night?!",
               "lines": [{"type": "hook", "text": "Where is this??"}, {"type": "body", "text": "Look at the pool..!!"},
                         {"type": "cta", "text": "Comment STAY"}],
               "hashtags": ["#travel"], "captions": {"instagram": "Hidden gem", "tiktok": "Hidden gem", "shorts": "Hidden gem"}}
        fin = script_engine._finalize_script(out, self.analysis, self.photos[:3], "curiosity", "en", "guess_location_price")
        self.assertEqual(fin["language"], "en")
        self.assertEqual(len(fin["lines"]), 3)
        self.assertTrue(all(ln["photo_id"] for ln in fin["lines"]))
        self.assertGreaterEqual(len(fin["hashtags"]), 6)
        self.assertIn("instagram", fin["captions"])


class TestVideoEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(_TMP) / "video_proj"
        cls.dir.mkdir(parents=True, exist_ok=True)
        cls.clip = cls.dir / "source" / "clip10.mp4"
        cls.clip.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg(["-y", "-f", "lavfi", "-i", "color=c=0x2a6f97:s=1280x720:r=30:d=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=10",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", str(cls.clip)])
        cls.img = cls.dir / "source" / "photo.png"
        Image.new("RGB", (640, 960), (180, 90, 60)).save(cls.img)

    def _video_photo(self, **kw):
        ph = {"id": "v1", "file": "source/clip10.mp4", "kind": "video", "camera": "zoom_in", "effect": "none"}
        ph.update(kw)
        return ph

    def test_clip_audio_keep_and_speed_and_max8(self):
        out = self.dir / "clips" / "c.mp4"
        rec = video_engine.render_clip(self.dir, self._video_photo(speed=1.0), out, duration=3.0, index=0,
                                       project_keep_audio=True)
        self.assertTrue(rec["has_audio"] and rec["keep_audio"])
        self.assertAlmostEqual(rec["time_factor"], 1.0, places=2)
        self.assertAlmostEqual(rec["src_used"], 3.0, places=2)
        self.assertTrue(probe_media(out)["has_audio"])
        # 원음 유지 OFF → 오디오 없음
        rec_mute = video_engine.render_clip(self.dir, self._video_photo(speed=1.0, clip_audio="mute"), out,
                                            duration=3.0, index=0, project_keep_audio=True)
        self.assertFalse(rec_mute["has_audio"])
        self.assertFalse(probe_media(out)["has_audio"])
        # 컷별 keep 오버라이드 (프로젝트 OFF라도 keep)
        rec_keep = video_engine.render_clip(self.dir, self._video_photo(speed=1.0, clip_audio="keep"), out,
                                            duration=2.0, index=0, project_keep_audio=False)
        self.assertTrue(rec_keep["has_audio"])
        # 속도 0.5× → factor 2.0(슬로우), 2.0× → factor 0.5(배속)
        r05 = video_engine.render_clip(self.dir, self._video_photo(speed=0.5), out, duration=3.0, index=0,
                                       project_keep_audio=True)
        r20 = video_engine.render_clip(self.dir, self._video_photo(speed=2.0), out, duration=3.0, index=0,
                                       project_keep_audio=True)
        self.assertAlmostEqual(r05["time_factor"], 2.0, places=2)
        self.assertAlmostEqual(r05["src_used"], 1.5, places=2)
        self.assertAlmostEqual(r20["time_factor"], 0.5, places=2)
        self.assertAlmostEqual(r20["src_used"], 6.0, places=2)
        self.assertTrue(r05["has_audio"] and r20["has_audio"])
        # 최대 원본 8초(기존 3.5초 제한 완화)
        r8 = video_engine.render_clip(self.dir, self._video_photo(speed=1.0), out, duration=9.0, index=0,
                                      project_keep_audio=True)
        self.assertGreater(r8["src_used"], 3.5)
        self.assertLessEqual(r8["src_used"], 8.0)
        self.assertAlmostEqual(r8["src_used"], 8.0, places=2)
        self.assertEqual(probe_media(out)["width"], config.VIDEO_W)

    def test_clip_keep_audio_effective(self):
        self.assertTrue(video_engine.clip_keep_audio({}, True))
        self.assertFalse(video_engine.clip_keep_audio({}, False))
        self.assertTrue(video_engine.clip_keep_audio({"clip_audio": "keep"}, False))
        self.assertFalse(video_engine.clip_keep_audio({"clip_audio": "mute"}, True))

    def test_atempo_chain(self):
        self.assertIn("atempo=2.00000", video_engine._atempo_chain(2.0))
        self.assertEqual(video_engine._atempo_chain(1.0).count("atempo="), 1)
        self.assertEqual(video_engine._atempo_chain(0.25).count("atempo="), 2)
        self.assertEqual(video_engine._atempo_chain(8.0).count("atempo="), 3)

    def test_photo_enhance_filter_render(self):
        out = self.dir / "clips" / "p.mp4"
        ph = {"id": "i1", "file": "source/photo.png", "kind": "image", "camera": "zoom_in", "effect": "none",
              "enhance": True}
        rec = video_engine.render_clip(self.dir, ph, out, duration=1.5, index=0)
        self.assertTrue(rec["enhance"])
        info = probe_media(out)
        self.assertEqual((info["width"], info["height"]), (config.VIDEO_W, config.VIDEO_H))
        self.assertGreater(info["duration"], 1.0)


class TestBeatSnapAndOfflineTts(unittest.TestCase):
    def _fake_edge(self):
        async def fake(text, voice, rate_pct, out_mp3):
            dur = max(0.45, min(1.6, len(text) * 0.055))
            _ffmpeg_sine_mp3(Path(out_mp3), dur, freq={"ko": 440, "en": 550, "ja": 660}.get(
                (voice or "ko")[:2], 440))
        return fake

    def _run_tts(self, project, pid):
        d = Path(_TMP) / "projects" / pid
        with mock.patch.object(tts_engine, "_synth_edge_line", new=self._fake_edge()):
            res = asyncio.run(tts_engine.generate_voice_and_subtitles(project, d, {}))
        return res, d

    def test_beat_snap_to_4beat_grid_and_karaoke(self):
        pid = "ttsbeat01"
        photos = _project_photos(4)
        p = _make_project(pid, photos, snap=True, beats=4, bgm="house124", style="minimal", karaoke=True)
        r = script_engine.generate_script_free(p["analysis"], photos, "curiosity", "ko",
                                               format_template="three_things")
        p["script"].update(r)
        for ln, ph in zip(p["script"]["lines"], photos):
            ln["photo_id"] = ph["id"]
        p["script"]["lines"] = p["script"]["lines"][:4]
        res, d = self._run_tts(p, pid)
        bs = res["beat_snap"]
        grid = 4 * 60 / 124
        self.assertTrue(bs["applied"])
        self.assertAlmostEqual(bs["grid"], grid, places=3)
        starts = [t["start"] for t in res["cut_timeline"]]
        for s in starts[1:]:
            self.assertLess(abs(s / grid - round(s / grid)), 0.02, f"{s} not on grid {grid}")
        # 컷 타임라인 길이 = 다음 컷 시작 - 현재 시작 + 크로스페이드
        x = config.CROSSFADE
        for i in range(len(starts) - 1):
            self.assertAlmostEqual(res["cut_timeline"][i]["duration"],
                                   round(starts[i + 1] - starts[i] + x, 4), places=2)
        # 음성은 스냅된 컷 시작 + lead 이후에 배치
        for lt in res["line_times"]:
            cut = next(t for t in res["cut_timeline"] if t["index"] == lt["cut"])
            self.assertGreaterEqual(lt["start"], cut["start"] + config.AUDIO_LEAD - 0.05)
        # 카라오케 + 미니멀 스타일 ASS
        ass = (d / res["ass_file"]).read_text(encoding="utf-8")
        self.assertIn(",Kara,", ass)
        self.assertIn("Style: Kara", ass)
        self.assertIn("\\k", ass)
        self.assertTrue(all(c["words"] for c in res["cues"]))
        self.assertEqual(res["voice"], "ko-KR-SunHiNeural")

    def test_beat_snap_disabled_and_2beat(self):
        pid = "ttsbeat02"
        photos = _project_photos(3)
        p = _make_project(pid, photos, snap=True, beats=2, bgm="tropical112")
        r = script_engine.generate_script_free(p["analysis"], photos, "pov", "ko")
        p["script"].update(r)
        for ln, ph in zip(p["script"]["lines"], photos):
            ln["photo_id"] = ph["id"]
        res, _ = self._run_tts(p, pid)
        grid = 2 * 60 / 112
        starts = [t["start"] for t in res["cut_timeline"]]
        self.assertTrue(res["beat_snap"]["applied"])
        self.assertAlmostEqual(res["beat_snap"]["grid"], grid, places=3)
        for s in starts[1:]:
            self.assertLess(abs(s / grid - round(s / grid)), 0.02)
        # OFF 상태면 스냅 미적용
        p2 = _make_project("ttsbeat03", _project_photos(3), snap=False)
        r2 = script_engine.generate_script_free(p2["analysis"], p2["photos"], "pov", "ko")
        p2["script"].update(r2)
        for ln, ph in zip(p2["script"]["lines"], p2["photos"]):
            ln["photo_id"] = ph["id"]
        res2, _ = self._run_tts(p2, "ttsbeat03")
        self.assertFalse(res2["beat_snap"]["applied"])

    def test_voice_resolution_by_language(self):
        self.assertEqual(tts_engine.resolve_voice({"voice": "ko-KR-SunHiNeural"}, "en"), "en-US-AriaNeural")
        self.assertEqual(tts_engine.resolve_voice({"voice": "ko-KR-SunHiNeural"}, "ja"), "ja-JP-NanamiNeural")
        self.assertEqual(tts_engine.resolve_voice({"voice": "ko-KR-InJoonNeural"}, "ko"), "ko-KR-InJoonNeural")
        self.assertEqual(tts_engine.resolve_voice({"voice": "en-US-GuyNeural"}, "en"), "en-US-GuyNeural")
        # JA 대본으로 오프라인 TTS → JA 음성 자동 선택 + JA 카라오케 ASS
        pid = "ttsja01"
        photos = _project_photos(3)
        p = _make_project(pid, photos, language="ja", snap=False, bgm="none", karaoke=True)
        r = script_engine.generate_script_free(p["analysis"], photos, "curiosity", "ja", "guess_location_price")
        p["script"].update(r)
        for ln, ph in zip(p["script"]["lines"], photos):
            ln["photo_id"] = ph["id"]
        res, d = self._run_tts(p, pid)
        self.assertEqual(res["voice"], "ja-JP-NanamiNeural")
        self.assertEqual(res["language"], "ja")
        self.assertGreater(res["max_chars_effective"], 0)
        ass = (d / res["ass_file"]).read_text(encoding="utf-8")
        self.assertIn(",Kara,", ass)
        self.assertTrue(any("\u3040" <= ch <= "\u30ff" for c in res["cues"] for ch in c["text"]))


class TestStoreApiAndPackage(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_settings_endpoint_exposes_v160(self):
        s = self.client.get("/api/settings").json()
        for key in ("subtitle_styles", "format_templates", "graphics_templates", "sfx_presets",
                    "languages", "snap_beats_options", "bgm_presets"):
            self.assertIn(key, s)
        self.assertEqual(len([p for p in s["bgm_presets"] if p["id"] != "none"]), 6)
        self.assertEqual(len(s["subtitle_styles"]), 4)
        self.assertEqual(len(s["graphics_templates"]), 5)
        self.assertEqual(len(s["format_templates"]), 4)
        self.assertEqual(self.client.get("/api/health").json()["version"], "1.6.0")

    def test_store_defaults_and_migration(self):
        p = store.new_project("새 프로젝트")
        self.assertEqual(p["script"]["language"], "ko")
        self.assertEqual(p["script"]["format_template"], "curiosity_gap")
        self.assertFalse(p["video"]["snap_to_beat"])
        self.assertEqual(p["video"]["snap_beats"], 4)
        self.assertFalse(p["video"]["keep_clip_audio"])
        self.assertEqual(p["video"]["sfx_kind"], "whoosh")
        self.assertEqual(p["tts"]["subtitle_style"], "travelnote")
        self.assertTrue(p["tts"]["karaoke"])
        self.assertEqual(p["graphics"], {"items": []})
        # 구버전(v1.5.0) 프로젝트 json 을 불러왔을 때 새 필드 기본값 보정
        pid = p["id"]
        f = store.project_file(pid)
        raw = json.loads(f.read_text(encoding="utf-8"))
        for k in ("graphics",):
            raw.pop(k, None)
        for k in ("snap_to_beat", "snap_beats", "keep_clip_audio", "sfx_kind"):
            raw["video"].pop(k, None)
        for k in ("language", "format_template"):
            raw["script"].pop(k, None)
        for k in ("subtitle_style", "karaoke", "beat_snap"):
            raw["tts"].pop(k, None)
        raw["tts"]["bgm"].pop("bpm", None)
        raw["photos"] = [{"id": "a1", "file": "source/a.jpg", "selected": True, "order": 1}]
        f.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        loaded = store.load_project(pid)
        self.assertEqual(loaded["script"]["language"], "ko")
        self.assertEqual(loaded["video"]["snap_beats"], 4)
        self.assertEqual(loaded["graphics"]["items"], [])
        self.assertEqual(loaded["tts"]["subtitle_style"], "travelnote")
        self.assertEqual(loaded["tts"]["bgm"]["bpm"], 0.0)
        self.assertEqual(loaded["photos"][0]["speed"], 1.0)
        self.assertFalse(loaded["photos"][0]["enhance"])

    def test_api_validation_and_flow(self):
        pid = self.client.post("/api/projects", json={"title": "api test"}).json()["id"]
        # 잘못된 값 → 400
        self.assertEqual(self.client.patch(f"/api/projects/{pid}/video/options", json={"sfx_kind": "boom"}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/projects/{pid}/video/options", json={"snap_beats": 3}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/projects/{pid}/bgm", json={"kind": "nope"}).status_code, 400)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/graphics", json={"items": [{"template": "nope"}]}).status_code, 400)
        # 정상 저장
        r = self.client.patch(f"/api/projects/{pid}/video/options", json={
            "snap_to_beat": True, "snap_beats": 2, "keep_clip_audio": True, "sfx_kind": "ding"}).json()["project"]
        self.assertEqual((r["video"]["snap_to_beat"], r["video"]["snap_beats"], r["video"]["keep_clip_audio"],
                          r["video"]["sfx_kind"]), (True, 2, True, "ding"))
        r = self.client.put(f"/api/projects/{pid}/graphics", json={"items": [
            {"template": "rating_badge", "target": "all", "fields": {"score": "4.8", "label": "리뷰 1,200개"}}]}).json()["project"]
        self.assertEqual(len(r["graphics"]["items"]), 1)
        self.assertEqual(r["graphics"]["items"][0]["fields"]["score"], "4.8")
        # 사진 업로드(3장) + photos PATCH 검증(속도 clamp, enhance, clip_audio)
        files = []
        for i in range(3):
            b = Path(_TMP) / f"up{i}.png"
            Image.new("RGB", (600, 800), (40 + i * 40, 90, 150)).save(b)
            files.append(("files", (b.name, b.read_bytes(), "image/png")))
        r = self.client.post(f"/api/projects/{pid}/upload", files=files).json()["project"]
        photos = r["photos"]
        payload = [{"id": ph["id"], "selected": True, "scene_type": ph["scene_type"], "speed": 5.0,
                    "enhance": True, "clip_audio": "weird"} for ph in photos]
        r = self.client.patch(f"/api/projects/{pid}/photos", json={"photos": payload}).json()["project"]
        self.assertEqual(r["photos"][0]["speed"], 2.0)          # clamp 0.5~2.0
        self.assertTrue(r["photos"][0]["enhance"])
        self.assertEqual(r["photos"][0]["clip_audio"], "")      # 잘못된 값 → 기본
        # 대본 생성(무료·일본어·포맷) + 언어 전환 시 기본 음성/stale
        r = self.client.post(f"/api/projects/{pid}/script/generate", json={
            "provider": "free", "hook_style": "curiosity", "language": "ja", "format_template": "three_things"}).json()["project"]
        self.assertEqual(r["script"]["language"], "ja")
        self.assertEqual(r["script"]["format_template"], "three_things")
        self.assertLessEqual(len(r["script"]["hook_title"]), config.hook_title_max("ja"))
        r = self.client.post(f"/api/projects/{pid}/script/update", json={"language": "en"}).json()["project"]
        self.assertEqual(r["tts"]["voice"], "en-US-AriaNeural")
        # 완성본 없을 때 커버·패키지 404
        self.assertEqual(self.client.get(f"/api/projects/{pid}/final/cover").status_code, 404)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/final/package").status_code, 404)

    def test_upload_package_zip_and_metadata(self):
        pid = "pkgproj01"
        photos = _project_photos(3)
        p = _make_project(pid, photos, snap=False, bgm="acoustic96")
        r = script_engine.generate_script_free(p["analysis"], photos, "curiosity", "ko", "curiosity_gap")
        p["script"].update(r)
        for ln, ph in zip(p["script"]["lines"], photos):
            ln["photo_id"] = ph["id"]
        d = store.project_dir(pid)
        final = d / "output" / "final.mp4"
        final.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg(["-y", "-f", "lavfi", "-i", "color=c=0x224466:s=1080x1920:r=30:d=1.5",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1.5",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(final)])
        p["final"] = {"file": "output/final.mp4", "duration": 1.5, "width": 1080, "height": 1920,
                      "fps": 30.0, "video_codec": "h264", "audio_codec": "aac", "has_audio": True,
                      "show_ad": True, "show_hint_tags": True, "sfx_kind": "pop",
                      "graphics": [{"template": "price_stamp", "target": "all"}], "cover": ""}
        store.save_project(p)
        meta_text = composer.build_metadata_text(p)
        for token in ("[오프닝 훅]", "[대본]", "[해시태그]", "[인스타그램 릴스]", "[틱톡]", "[유튜브 쇼츠]",
                      "어쿠스틱", "가격 스탬프"):
            self.assertIn(token, meta_text)
        zpath = composer.build_upload_package(p, d)
        with zipfile.ZipFile(zpath) as zf:
            names = zf.namelist()
            self.assertTrue(any(n.endswith("_shorts.mp4") for n in names), names)
            self.assertIn("cover.png", names)
            self.assertIn("metadata.txt", names)
            self.assertIn("[대본]", zf.read("metadata.txt").decode("utf-8"))
        self.assertTrue((d / "output" / "cover.png").exists())
        with Image.open(d / "output" / "cover.png") as im:
            self.assertEqual(im.size, (1080, 1920))


if __name__ == "__main__":
    unittest.main()
