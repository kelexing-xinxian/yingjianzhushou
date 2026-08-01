from __future__ import annotations

import base64
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

import config


def _post_json(
    url: str,
    payload: dict[str, Any],
    api_key: str,
    timeout: int = 90,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_json(
    url: str,
    api_key: str = "",
    timeout: int = 30,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class VisionProvider:
    """OpenAI-compatible Qwen-VL adapter. OCR remains the offline fallback."""

    def analyze(self, image_path: str, prompt: str) -> str:
        key = getattr(config, "VISION_API_KEY", "")
        base = getattr(config, "VISION_API_BASE", "")
        model = getattr(config, "VISION_MODEL", "")
        if not key or not base or not model:
            return ""
        data = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
        suffix = Path(image_path).suffix.lower().lstrip(".") or "png"
        mime = "image/jpeg" if suffix in ("jpg", "jpeg") else f"image/{suffix}"
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}},
                    ],
                }
            ],
            "temperature": 0.1,
            "max_tokens": 700,
        }
        obj = _post_json(base.rstrip("/") + "/chat/completions", payload, key)
        return str((((obj.get("choices") or [{}])[0].get("message") or {}).get("content") or "")).strip()


class ImageGenerationProvider:
    """ModelScope/OpenAI-compatible Z-Image-Turbo image endpoint."""

    def generate(self, prompt: str, output_dir: Path, reference_images: list[str] | None = None) -> dict[str, Any]:
        key = getattr(config, "IMAGE_GEN_API_KEY", "")
        base = getattr(config, "IMAGE_GEN_API_BASE", "")
        model = getattr(config, "IMAGE_GEN_MODEL", "Tongyi-MAI/Z-Image-Turbo")
        if not key or not base:
            return {"ok": False, "reason": "未配置 IMAGE_GEN_API_KEY/IMAGE_GEN_API_BASE"}
        prompt = self._limit_prompt(prompt)
        payload = self._build_payload(base, model, prompt, reference_images)
        if not payload:
            return {"ok": False, "reason": "图片生成请求为空"}
        refs_for_fallback = [str(x).strip() for x in (reference_images or []) if str(x).strip()]
        if (
            refs_for_fallback
            and not payload.get("reference_images")
            and "modelscope.cn" in str(base).lower()
        ):
            prompt = self._limit_prompt(
                prompt
                + "\n\n参考图已通过证据审计保留为回答附件；当前 ModelScope Z-Image-Turbo 文本生图接口不直接接收参考图字段，请依据上文图像标题、OCR 与筛选证据生成新的图文说明图。"
            )
            payload["prompt"] = prompt
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f"generated_{int(time.time() * 1000)}.png"
        try:
            obj, used_base, used_key = self._submit_image_generation(base, key, payload)
        except Exception as primary_exc:  # noqa: BLE001
            dash_key = str(getattr(config, "DASHSCOPE_API_KEY", "") or "").strip()
            dash_base = str(getattr(config, "DASHSCOPE_IMAGE_API_BASE", "") or "").strip()
            if dash_key and dash_base and "dashscope" not in base.lower():
                try:
                    fallback_payload = self._build_payload(dash_base, model, prompt, reference_images)
                    obj, used_base, used_key = self._submit_image_generation(dash_base, dash_key, fallback_payload)
                except Exception as fallback_exc:  # noqa: BLE001
                    return {
                        "ok": False,
                        "reason": f"ModelScope 图片生成失败：{primary_exc}; 百炼图片生成失败：{fallback_exc}",
                    }
            else:
                return {"ok": False, "reason": f"图片生成请求失败：{primary_exc}"}
        image = self._extract_image(obj)
        if not image:
            task_id = self._extract_task_id(obj)
            if task_id:
                image = self._poll_modelscope_task(used_base, used_key, task_id)
        if image and self._write_image(image, target):
            return {"ok": True, "path": str(target), "provider": model, "source_url": image if image.startswith("http") else ""}
        detail = obj.get("message") or obj.get("error") or obj.get("code") or "图片生成响应中没有 url/b64_json"
        return {"ok": False, "reason": str(detail)}

    @staticmethod
    def _submit_image_generation(base: str, key: str, payload: dict[str, Any]) -> tuple[dict[str, Any], str, str]:
        native_dashscope = ImageGenerationProvider._is_native_dashscope(base)
        url = (
            base.rstrip("/") + "/services/aigc/multimodal-generation/generation"
            if native_dashscope
            else base.rstrip("/") + "/images/generations"
        )
        headers = {}
        if "modelscope.cn" in base:
            headers = {"X-ModelScope-Async-Mode": "true"}
        try:
            obj = _post_json(url, payload, key, timeout=180, extra_headers=headers)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:800]
            raise RuntimeError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
        return obj, base, key

    def _build_payload(
        self,
        base: str,
        model: str,
        prompt: str,
        reference_images: list[str] | None,
    ) -> dict[str, Any]:
        if "modelscope.cn" in str(base).lower():
            # ModelScope Z-Image-Turbo is exposed as a text-to-image task here.
            return {"model": model, "prompt": prompt}

        refs = []
        if getattr(config, "IMAGE_GEN_SEND_REFERENCE_IMAGES", False):
            refs = [self._reference_image_payload(str(x).strip()) for x in (reference_images or []) if str(x).strip()]
            refs = [x for x in refs if x][:3]

        if self._is_native_dashscope(base):
            content: list[dict[str, str]] = []
            for ref in refs:
                content.append({"image": ref})
            content.append({"text": prompt})
            return {
                "model": model,
                "input": {"messages": [{"role": "user", "content": content}]},
                "parameters": {
                    "n": 1,
                    "size": self._dashscope_size(getattr(config, "IMAGE_GEN_SIZE", "1280x720")),
                    "watermark": False,
                },
            }

        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "size": getattr(config, "IMAGE_GEN_SIZE", "1280x720"),
            "n": 1,
        }
        if refs:
            field = str(getattr(config, "IMAGE_GEN_REFERENCE_FIELD", "image") or "image")
            payload[field] = refs[0] if field == "image" and len(refs) == 1 else refs
        return payload

    @staticmethod
    def _is_native_dashscope(base: str) -> bool:
        base_l = str(base or "").lower()
        return "dashscope" in base_l and "compatible-mode" not in base_l

    @staticmethod
    def _dashscope_size(size: str) -> str:
        raw = str(size or "1280x720").strip()
        return raw.replace("x", "*").replace("X", "*")

    @staticmethod
    def _limit_prompt(prompt: str) -> str:
        text = str(prompt or "").strip()
        limit = int(getattr(config, "IMAGE_GEN_PROMPT_MAX_CHARS", 1200) or 1200)
        if limit <= 0 or len(text) <= limit:
            return text
        head = max(200, int(limit * 0.68))
        tail = max(120, limit - head - 32)
        return text[:head].rstrip() + "\n\n……\n\n" + text[-tail:].lstrip()

    @staticmethod
    def _extract_task_id(obj: dict[str, Any]) -> str:
        output = obj.get("output") if isinstance(obj.get("output"), dict) else {}
        return str(
            obj.get("task_id")
            or obj.get("taskId")
            or obj.get("id")
            or output.get("task_id")
            or output.get("taskId")
            or ""
        )

    @staticmethod
    def _extract_image(obj: dict[str, Any]) -> str:
        data = obj.get("data") or []
        if isinstance(data, list) and data:
            item = data[0] or {}
            if isinstance(item, dict):
                found = item.get("b64_json") or item.get("url") or item.get("image_url")
                if found:
                    return str(found)
        output = obj.get("output") if isinstance(obj.get("output"), dict) else {}
        choices = output.get("choices") or obj.get("choices") or []
        if isinstance(choices, list):
            for choice in choices:
                message = choice.get("message") if isinstance(choice, dict) else {}
                content = message.get("content") if isinstance(message, dict) else []
                if isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict):
                            found = part.get("image") or part.get("url") or part.get("image_url")
                            if found:
                                return str(found)
        for key in ("b64_json", "image_base64", "image", "url", "image_url"):
            if output.get(key):
                return str(output[key])
        images = output.get("images") or output.get("output_images") or obj.get("images") or obj.get("output_images") or []
        if isinstance(images, list) and images:
            first = images[0]
            if isinstance(first, dict):
                return str(first.get("url") or first.get("image_url") or first.get("b64_json") or "")
            return str(first or "")
        return ""

    def _poll_modelscope_task(self, base: str, key: str, task_id: str) -> str:
        task_url = base.rstrip("/") + f"/tasks/{task_id}"
        last_status = ""
        for _ in range(60):
            time.sleep(2)
            headers = {"X-ModelScope-Task-Type": "image_generation"} if "modelscope.cn" in base else {}
            try:
                obj = get_json(task_url, key, timeout=60, extra_headers=headers)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="ignore")[:800]
                raise RuntimeError(f"ModelScope 图片任务查询失败 HTTP {exc.code}: {detail or exc.reason}") from exc
            output = obj.get("output") if isinstance(obj.get("output"), dict) else {}
            status = str(obj.get("task_status") or obj.get("status") or output.get("task_status") or "")
            last_status = status or last_status
            image = self._extract_image(obj)
            if image:
                return image
            if status.lower() in {"failed", "error", "canceled", "cancelled"}:
                detail = (
                    obj.get("message")
                    or obj.get("error")
                    or output.get("message")
                    or output.get("error")
                    or output.get("code")
                    or f"ModelScope 图片任务失败：{status}"
                )
                raise RuntimeError(str(detail))
        raise TimeoutError(f"ModelScope 图片任务超时：{last_status or task_id}")

    @staticmethod
    def _write_image(image: str, target: Path) -> bool:
        if not image:
            return False
        if image.startswith("http://") or image.startswith("https://"):
            with urllib.request.urlopen(image, timeout=120) as resp:
                target.write_bytes(resp.read())
            return True
        raw = image.split(",", 1)[1] if image.startswith("data:") and "," in image else image
        target.write_bytes(base64.b64decode(raw))
        return True

    @staticmethod
    def _reference_image_payload(value: str) -> str:
        if value.startswith(("http://", "https://", "data:image/")):
            return value
        path = Path(value)
        if not path.is_file():
            return ""
        suffix = path.suffix.lower().lstrip(".") or "png"
        mime = "image/jpeg" if suffix in {"jpg", "jpeg"} else f"image/{suffix}"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{data}"


class TTSProvider:
    """ModelScope Qwen3-TTS adapter for text playback."""

    def _synthesize_local_windows(self, text: str, output_dir: Path, cloud_reason: str = "") -> dict[str, Any]:
        """Offline Windows SAPI fallback so MP4 rendering still has narration."""
        if os.name != "nt":
            return {"ok": False, "reason": cloud_reason or "云端 TTS 不可用，且当前系统不支持 Windows 本地语音兜底"}
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = int(time.time() * 1000)
        target = output_dir / f"narration_local_{stamp}.wav"
        text_path = output_dir / f"narration_local_{stamp}.txt"
        ps_path = output_dir / f"narration_local_{stamp}.ps1"
        clean_text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not clean_text:
            clean_text = "当前没有可播报的旁白内容。"
        text_path.write_text(clean_text[:3000], encoding="utf-8")
        ps_path.write_text(
            "\n".join(
                [
                    "$ErrorActionPreference = 'Stop'",
                    "$text = Get-Content -LiteralPath $args[0] -Raw -Encoding UTF8",
                    "$out = $args[1]",
                    "$voice = New-Object -ComObject SAPI.SpVoice",
                    "$stream = New-Object -ComObject SAPI.SpFileStream",
                    "$stream.Open($out, 3, $false)",
                    "$voice.AudioOutputStream = $stream",
                    "$voice.Rate = 0",
                    "$voice.Volume = 100",
                    "[void]$voice.Speak($text)",
                    "$stream.Close()",
                ]
            ),
            encoding="utf-8",
        )
        powershell = (
            Path(os.environ.get("SystemRoot", "C:/Windows"))
            / "System32"
            / "WindowsPowerShell"
            / "v1.0"
            / "powershell.exe"
        )
        cmd = [
            str(powershell if powershell.is_file() else "powershell"),
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps_path),
            str(text_path),
            str(target),
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=int(getattr(config, "TTS_LOCAL_TIMEOUT_SEC", 120)),
                check=False,
            )
            if proc.returncode == 0 and target.is_file() and target.stat().st_size > 44:
                return {
                    "ok": True,
                    "path": str(target),
                    "provider": "Windows SAPI local TTS",
                    "cloud_reason": cloud_reason,
                }
            detail = (proc.stderr or proc.stdout or "本地 TTS 未生成音频")[-800:]
            reason = f"{cloud_reason}; Windows 本地 TTS 失败：{detail}".strip("; ")
            return {"ok": False, "reason": reason}
        except Exception as exc:  # noqa: BLE001
            reason = f"{cloud_reason}; Windows 本地 TTS 异常：{exc}".strip("; ")
            return {"ok": False, "reason": reason}

    def synthesize(self, text: str, output_dir: Path) -> dict[str, Any]:
        endpoint = getattr(config, "TTS_API_ENDPOINT", "")
        key = getattr(config, "TTS_API_KEY", "")
        model = getattr(config, "TTS_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
        if not key:
            return self._synthesize_local_windows(text, output_dir, "未配置 TTS_API_KEY/MODELSCOPE_API_TOKEN")
        if not endpoint:
            endpoint = "https://api-inference.modelscope.cn/v1/audio/speech"
        response_format = str(getattr(config, "TTS_RESPONSE_FORMAT", "wav") or "wav").lower()
        payload = {
            "model": model,
            "input": text[:8000],
            "response_format": response_format,
        }
        voice = str(getattr(config, "TTS_VOICE", "") or "").strip()
        ref_audio = str(getattr(config, "TTS_REFERENCE_AUDIO", "") or "").strip()
        ref_text = str(getattr(config, "TTS_REFERENCE_TEXT", "") or "").strip()
        model_name = model.lower()

        # Base is a voice-cloning/custom-voice model. Do not send VoiceDesign-only
        # instructions unless a compatible voice/reference has been configured.
        if "base" in model_name:
            if ref_audio:
                ref_path = Path(ref_audio)
                if not ref_path.is_file():
                    return {"ok": False, "reason": "TTS_REFERENCE_AUDIO 指向的参考音频不存在"}
                suffix = ref_path.suffix.lower().lstrip(".") or "wav"
                mime = "audio/mpeg" if suffix == "mp3" else f"audio/{suffix}"
                payload["reference_audio"] = (
                    f"data:{mime};base64,{base64.b64encode(ref_path.read_bytes()).decode('ascii')}"
                )
                if ref_text:
                    payload["reference_text"] = ref_text[:1200]
            elif voice:
                payload["voice"] = voice
            else:
                # A zero-config Base request is rejected by the inference service.
                # VoiceDesign remains cloud TTS and honors the configured voice prompt.
                payload["model"] = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
                payload["instructions"] = getattr(
                    config, "TTS_VOICE_PROMPT", "中性、自然、清晰的中文培训讲解声音"
                )
        else:
            if voice:
                payload["voice"] = voice
            payload["instructions"] = getattr(
                config, "TTS_VOICE_PROMPT", "中性、自然、清晰的中文培训讲解声音"
            )
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f"narration_{int(time.time() * 1000)}.{response_format}"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=int(getattr(config, "TTS_CLOUD_TIMEOUT_SEC", 25))) as resp:
                body = resp.read()
                content_type = str(resp.headers.get("Content-Type") or "")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:500]
            if exc.code in {400, 404, 422}:
                fallback = self._synthesize_dashscope(text, output_dir)
                if fallback.get("ok"):
                    fallback["provider"] = f"{fallback.get('provider')} (DashScope fallback)"
                    return fallback
                fallback_reason = fallback.get("reason") or "DashScope TTS 兜底未返回音频"
                return self._synthesize_local_windows(
                    text,
                    output_dir,
                    f"ModelScope TTS HTTP {exc.code}: {detail or exc.reason}; {fallback_reason}",
                )
            return self._synthesize_local_windows(
                text,
                output_dir,
                f"ModelScope TTS HTTP {exc.code}: {detail or exc.reason}",
            )
        except Exception as exc:  # noqa: BLE001
            fallback = self._synthesize_dashscope(text, output_dir)
            if fallback.get("ok"):
                fallback["provider"] = f"{fallback.get('provider')} (DashScope fallback)"
                return fallback
            return self._synthesize_local_windows(
                text,
                output_dir,
                f"ModelScope TTS 请求失败：{exc}; {fallback.get('reason') or ''}",
            )

        if body and not content_type.lower().startswith("application/json"):
            target.write_bytes(body)
            return {"ok": True, "path": str(target), "provider": str(payload["model"])}

        try:
            obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            obj = {}
        output = obj.get("output") if isinstance(obj.get("output"), dict) else obj
        data = obj.get("data") or []
        first = data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else {}
        output_audio = output.get("audio") if isinstance(output.get("audio"), dict) else {}
        first_audio = first.get("audio") if isinstance(first.get("audio"), dict) else {}
        audio_url = str(
            output_audio.get("url")
            or output_audio.get("audio_url")
            or first_audio.get("url")
            or first_audio.get("audio_url")
            or output.get("audio_url")
            or output.get("url")
            or first.get("url")
            or first.get("audio_url")
            or ""
        )
        audio_b64 = str(
            output_audio.get("data")
            or output_audio.get("base64")
            or first_audio.get("data")
            or first_audio.get("base64")
            or (output.get("audio") if isinstance(output.get("audio"), str) else "")
            or output.get("audio_base64")
            or output.get("b64_json")
            or (first.get("audio") if isinstance(first.get("audio"), str) else "")
            or first.get("audio_base64")
            or first.get("b64_json")
            or ""
        )
        if audio_b64:
            target.write_bytes(base64.b64decode(audio_b64))
            self._normalize_wav_header(target)
            return {"ok": True, "path": str(target), "provider": str(payload["model"])}
        if audio_url:
            with urllib.request.urlopen(audio_url, timeout=int(getattr(config, "TTS_AUDIO_DOWNLOAD_TIMEOUT_SEC", 45))) as resp:
                target.write_bytes(resp.read())
            self._normalize_wav_header(target)
            return {"ok": True, "path": str(target), "provider": str(payload["model"])}
        return self._synthesize_local_windows(text, output_dir, "TTS 响应中没有音频数据")

    def _synthesize_dashscope(self, text: str, output_dir: Path) -> dict[str, Any]:
        key = str(getattr(config, "DASHSCOPE_API_KEY", "") or "").strip()
        if not key:
            key = str(getattr(config, "TTS_API_KEY", "") or "").strip()
        if not key:
            return {"ok": False, "reason": "未配置 DASHSCOPE_API_KEY，无法使用百炼 Qwen-TTS 兜底"}
        base = str(getattr(config, "TTS_DASHSCOPE_API_BASE", "") or "").strip()
        model = str(getattr(config, "TTS_DASHSCOPE_MODEL", "qwen3-tts-flash") or "qwen3-tts-flash").strip()
        voice = str(getattr(config, "TTS_DASHSCOPE_VOICE", "") or "").strip() or "Cherry"
        response_format = str(getattr(config, "TTS_RESPONSE_FORMAT", "wav") or "wav").lower()
        url = base.rstrip("/") + "/services/aigc/multimodal-generation/generation"
        payload: dict[str, Any] = {
            "model": model,
            "input": {
                "text": text[:8000],
                "voice": voice,
            },
            "parameters": {
                "sample_rate": 24000,
                "response_format": response_format,
            },
        }
        instructions = str(getattr(config, "TTS_VOICE_PROMPT", "") or "").strip()
        if "instruct" in model.lower() and instructions:
            payload["input"]["instructions"] = instructions[:1600]
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f"narration_{int(time.time() * 1000)}.{response_format}"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=int(getattr(config, "TTS_DASHSCOPE_TIMEOUT_SEC", 25))) as resp:
                obj = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:500]
            return {"ok": False, "reason": f"DashScope TTS HTTP {exc.code}: {detail or exc.reason}"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": f"DashScope TTS 请求失败：{exc}"}

        output = obj.get("output") if isinstance(obj.get("output"), dict) else {}
        audio = output.get("audio") if isinstance(output.get("audio"), dict) else {}
        audio_url = str(audio.get("url") or output.get("audio_url") or output.get("url") or "")
        raw_audio_data = audio.get("data") or output.get("audio_base64") or ""
        audio_b64 = raw_audio_data if isinstance(raw_audio_data, str) else ""
        try:
            if audio_b64:
                target.write_bytes(base64.b64decode(audio_b64.split(",", 1)[-1], validate=True))
                self._normalize_wav_header(target)
                return {"ok": True, "path": str(target), "provider": model}
            if audio_url:
                with urllib.request.urlopen(audio_url, timeout=int(getattr(config, "TTS_AUDIO_DOWNLOAD_TIMEOUT_SEC", 45))) as resp:
                    target.write_bytes(resp.read())
                self._normalize_wav_header(target)
                return {"ok": True, "path": str(target), "provider": model}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": f"DashScope 音频下载失败：{exc}"}
        return {"ok": False, "reason": f"DashScope TTS 响应中没有音频数据：{str(obj)[:300]}"}

    @staticmethod
    def _normalize_wav_header(path: Path) -> None:
        if path.suffix.lower() != ".wav" or not path.is_file():
            return
        data = path.read_bytes()
        if not data.startswith(b"RIFF") or b"WAVE" not in data[:16]:
            return
        fmt_at = data.find(b"fmt ")
        data_at = data.find(b"data")
        if fmt_at < 0 or data_at < 0 or data_at + 8 > len(data):
            return
        try:
            channels = int.from_bytes(data[fmt_at + 10 : fmt_at + 12], "little") or 1
            sample_rate = int.from_bytes(data[fmt_at + 12 : fmt_at + 16], "little") or 24000
            bits = int.from_bytes(data[fmt_at + 22 : fmt_at + 24], "little") or 16
            sample_width = max(1, bits // 8)
            pcm = data[data_at + 8 :]
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(channels)
                wav.setsampwidth(sample_width)
                wav.setframerate(sample_rate)
                wav.writeframes(pcm)
        except Exception:
            return


class OpenMAICAdapter:
    """OpenMAIC integration boundary: remote service or pinned local checkout."""

    def render(self, spec_path: Path, output_path: Path) -> dict[str, Any]:
        api_base = getattr(config, "OPENMAIC_API_BASE", "").strip()
        api_key = getattr(config, "OPENMAIC_API_KEY", "").strip()
        if api_base:
            payload = json.loads(spec_path.read_text(encoding="utf-8"))
            obj = _post_json(api_base.rstrip("/") + "/jobs", payload, api_key, timeout=60)
            return {
                "ok": True,
                "remote": True,
                "remote_job_id": str(obj.get("job_id") or obj.get("id") or ""),
                "status_url": str(obj.get("status_url") or ""),
                "output_url": str(obj.get("output_url") or ""),
            }

        command = getattr(config, "OPENMAIC_COMMAND", "").strip()
        auto_args: list[str] | None = None
        if not command:
            local_renderer = Path(getattr(config, "ROOT", Path.cwd())) / "scripts" / "openmaic_local_render.py"
            openmaic_dir = Path(getattr(config, "OPENMAIC_DIR", Path.cwd()))
            if local_renderer.is_file() and openmaic_dir.exists():
                project_python = Path(getattr(config, "ROOT", Path.cwd())) / ".venv_runtime" / "Scripts" / "python.exe"
                python_exe = str(project_python if project_python.is_file() else Path(sys.executable))
                auto_args = [python_exe, str(local_renderer), str(spec_path), str(output_path)]
        if not command and not auto_args:
            return {"ok": False, "reason": "未配置 OPENMAIC_API_BASE 或 OPENMAIC_COMMAND"}
        if auto_args:
            args = auto_args
        else:
            args = [x.replace("{spec}", str(spec_path)).replace("{output}", str(output_path)) for x in shlex.split(command)]
            if not any("{spec}" in x or str(spec_path) == x for x in shlex.split(command)):
                args.extend(["--spec", str(spec_path), "--output", str(output_path)])
        proc = subprocess.run(
            args,
            cwd=str(getattr(config, "ROOT", getattr(config, "OPENMAIC_DIR", Path.cwd()))),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=int(getattr(config, "OPENMAIC_TIMEOUT_SEC", 1800)),
            check=False,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        if proc.returncode != 0:
            return {"ok": False, "reason": (proc.stderr or proc.stdout or "")[-1200:]}
        return {"ok": output_path.is_file(), "path": str(output_path), "log": (proc.stdout or "")[-1200:]}
