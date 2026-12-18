"""영상 생성 어댑터: 무료 FFmpeg 엔진 + Google Veo / Kling / Runway (Image-to-Video).

설정 화면 또는 `.env` 에 API 키를 넣으면 `video_provider` 를 바꿔 실제 API 를 호출한다.
무료 엔진은 항상 사용 가능하며, 유료 어댑터가 실패하면 명확한 오류를 돌려준다.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Any

import httpx

from . import config
from .ffmpeg_utils import probe_media


class VideoProviderError(RuntimeError):
    pass


def _mime_of(path: Path) -> str:
    ext = path.suffix.lower()
    return {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(ext, "image/jpeg")


def _b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


async def _download(url: str, out_path: Path, headers: dict[str, str] | None = None) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(follow_redirects=True, timeout=300) as client:
        async with client.stream("GET", url, headers=headers or {}) as r:
            if r.status_code != 200:
                raise VideoProviderError(f"생성된 영상 다운로드 실패 (HTTP {r.status_code})")
            with out_path.open("wb") as f:
                async for chunk in r.aiter_bytes():
                    f.write(chunk)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _kling_jwt(access_key: str, secret_key: str) -> str:
    """Kling API 요구사항: HS256 JWT (iss=access key, exp=+30분)."""
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    payload = {"iss": access_key, "exp": now + 1800, "nbf": now - 5}
    signing_input = _b64url(json.dumps(header, separators=(",", ":")).encode()) + "." + \
        _b64url(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(secret_key.encode(), signing_input.encode(), hashlib.sha256).digest()
    return signing_input + "." + _b64url(sig)


class BaseVideoAdapter:
    provider = "base"
    label = "Base"
    required_keys: tuple[str, ...] = ()

    def __init__(self, settings: dict[str, Any]):
        self.settings = settings

    def key(self, name: str) -> str:
        return config.get_api_key(name, self.settings)

    def check(self) -> None:
        missing = [config.API_KEY_FIELDS[k]["label"] for k in self.required_keys if not self.key(k)]
        if missing:
            raise VideoProviderError(f"{self.label} 사용에는 API 키가 필요합니다: {', '.join(missing)}. 설정 화면에서 입력해 주세요.")

    async def generate(self, image_path: Path, prompt: str, duration: float, out_path: Path) -> dict[str, Any]:
        raise NotImplementedError


class VeoAdapter(BaseVideoAdapter):
    """Google Gemini API (Veo) predictLongRunning."""
    provider = "veo"
    label = "Google Veo"
    required_keys = ("google_veo",)

    async def generate(self, image_path: Path, prompt: str, duration: float, out_path: Path) -> dict[str, Any]:
        self.check()
        key = self.key("google_veo")
        model = self.settings.get("veo_model") or "veo-3.0-generate-preview"
        base = "https://generativelanguage.googleapis.com/v1beta"
        headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
        body = {
            "instances": [{
                "prompt": prompt,
                "image": {"bytesBase64Encoded": _b64(image_path), "mimeType": _mime_of(image_path)},
            }],
            "parameters": {"aspectRatio": "9:16", "durationSeconds": 8 if duration > 5 else 4},
        }
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(f"{base}/models/{model}:predictLongRunning", headers=headers, json=body)
            if r.status_code >= 400:
                raise VideoProviderError(f"Veo 요청 실패 (HTTP {r.status_code}): {r.text[:300]}")
            op = r.json()
            op_name = op.get("name")
            if not op_name:
                raise VideoProviderError(f"Veo 응답에 작업 이름이 없습니다: {r.text[:300]}")
            deadline = time.time() + 900
            while time.time() < deadline:
                await asyncio.sleep(8)
                pr = await client.get(f"{base}/{op_name}", headers=headers)
                if pr.status_code >= 400:
                    raise VideoProviderError(f"Veo 상태 조회 실패 (HTTP {pr.status_code}): {pr.text[:300]}")
                data = pr.json()
                if data.get("done"):
                    if "error" in data:
                        raise VideoProviderError(f"Veo 생성 오류: {data['error']}")
                    resp = data.get("response") or {}
                    samples = ((resp.get("generateVideoResponse") or {}).get("generatedSamples")
                               or resp.get("generatedSamples") or [])
                    uri = None
                    if samples:
                        uri = (samples[0].get("video") or {}).get("uri")
                    if not uri:
                        raise VideoProviderError("Veo 응답에서 영상 URI를 찾지 못했습니다.")
                    dl_headers = {} if "key=" in uri else {"x-goog-api-key": key}
                    await _download(uri if "key=" in uri else f"{uri}?key={key}", out_path, dl_headers)
                    info = probe_media(out_path)
                    return {"file": out_path, "duration": float(info.get("duration") or duration), "provider": "veo"}
            raise VideoProviderError("Veo 생성이 15분 안에 끝나지 않았습니다.")


class KlingAdapter(BaseVideoAdapter):
    """Kling AI Image-to-Video."""
    provider = "kling"
    label = "Kling AI"
    required_keys = ("kling_access_key", "kling_secret_key")

    async def generate(self, image_path: Path, prompt: str, duration: float, out_path: Path) -> dict[str, Any]:
        self.check()
        token = _kling_jwt(self.key("kling_access_key"), self.key("kling_secret_key"))
        base = "https://api.klingai.com"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        body = {
            "model_name": "kling-v1-6",
            "image": _b64(image_path),
            "prompt": prompt,
            "negative_prompt": "blurry, distorted, text, watermark",
            "cfg_scale": 0.5,
            "aspect_ratio": "9:16",
            "duration": "5",
        }
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(f"{base}/v1/videos/image2video", headers=headers, json=body)
            if r.status_code >= 400:
                raise VideoProviderError(f"Kling 요청 실패 (HTTP {r.status_code}): {r.text[:300]}")
            task_id = (r.json().get("data") or {}).get("task_id")
            if not task_id:
                raise VideoProviderError(f"Kling 응답에 task_id가 없습니다: {r.text[:300]}")
            deadline = time.time() + 900
            while time.time() < deadline:
                await asyncio.sleep(8)
                pr = await client.get(f"{base}/v1/videos/image2video/{task_id}", headers=headers)
                if pr.status_code >= 400:
                    raise VideoProviderError(f"Kling 상태 조회 실패 (HTTP {pr.status_code}): {pr.text[:300]}")
                data = pr.json().get("data") or {}
                status = data.get("task_status")
                if status == "succeed":
                    videos = (data.get("task_result") or {}).get("videos") or []
                    if not videos or not videos[0].get("url"):
                        raise VideoProviderError("Kling 응답에서 영상 URL을 찾지 못했습니다.")
                    await _download(videos[0]["url"], out_path)
                    info = probe_media(out_path)
                    return {"file": out_path, "duration": float(info.get("duration") or duration), "provider": "kling"}
                if status == "failed":
                    raise VideoProviderError(f"Kling 생성 실패: {data.get('task_status_msg', '')}")
            raise VideoProviderError("Kling 생성이 15분 안에 끝나지 않았습니다.")


class RunwayAdapter(BaseVideoAdapter):
    """Runway Gen-4 Image-to-Video."""
    provider = "runway"
    label = "Runway"
    required_keys = ("runway",)

    async def generate(self, image_path: Path, prompt: str, duration: float, out_path: Path) -> dict[str, Any]:
        self.check()
        key = self.key("runway")
        base = "https://api.dev.runwayml.com/v1"
        headers = {
            "Authorization": f"Bearer {key}",
            "X-Runway-Version": "2024-11-06",
            "Content-Type": "application/json",
        }
        data_uri = f"data:{_mime_of(image_path)};base64,{_b64(image_path)}"
        body = {
            "model": "gen4_turbo",
            "promptImage": data_uri,
            "promptText": prompt,
            "ratio": "720:1280",
            "duration": 5,
        }
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(f"{base}/image_to_video", headers=headers, json=body)
            if r.status_code >= 400:
                raise VideoProviderError(f"Runway 요청 실패 (HTTP {r.status_code}): {r.text[:300]}")
            task_id = r.json().get("id")
            if not task_id:
                raise VideoProviderError(f"Runway 응답에 작업 id가 없습니다: {r.text[:300]}")
            deadline = time.time() + 900
            while time.time() < deadline:
                await asyncio.sleep(8)
                pr = await client.get(f"{base}/tasks/{task_id}", headers=headers)
                if pr.status_code >= 400:
                    raise VideoProviderError(f"Runway 상태 조회 실패 (HTTP {pr.status_code}): {pr.text[:300]}")
                data = pr.json()
                status = data.get("status")
                if status == "SUCCEEDED":
                    outputs = data.get("output") or []
                    if not outputs:
                        raise VideoProviderError("Runway 응답에서 영상 URL을 찾지 못했습니다.")
                    await _download(outputs[0], out_path)
                    info = probe_media(out_path)
                    return {"file": out_path, "duration": float(info.get("duration") or duration), "provider": "runway"}
                if status in ("FAILED", "CANCELLED"):
                    raise VideoProviderError(f"Runway 생성 실패: {data.get('failure', status)}")
            raise VideoProviderError("Runway 생성이 15분 안에 끝나지 않았습니다.")


ADAPTERS: dict[str, type[BaseVideoAdapter]] = {
    "veo": VeoAdapter,
    "kling": KlingAdapter,
    "runway": RunwayAdapter,
}


def get_adapter(provider: str, settings: dict[str, Any]) -> BaseVideoAdapter:
    if provider not in ADAPTERS:
        raise VideoProviderError(f"알 수 없는 영상 제공자입니다: {provider}")
    return ADAPTERS[provider](settings)
