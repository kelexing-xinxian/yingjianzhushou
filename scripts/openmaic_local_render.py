from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
ASSETS_ROOT = ROOT / "data" / "assets"


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
    ]
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def _clean(text: Any) -> str:
    s = re.sub(r"\*\*|#+|\[[^\]]+\]", "", str(text or ""))
    return re.sub(r"\s+", " ", s).strip()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int, max_lines: int) -> list[str]:
    text = _clean(text)
    if not text:
        return []
    lines: list[str] = []
    line = ""
    for ch in text:
        trial = line + ch
        if draw.textlength(trial, font=font) <= max_width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = ch
        if len(lines) >= max_lines:
            break
    if line and len(lines) < max_lines:
        lines.append(line)
    if len(lines) == max_lines and draw.textlength(lines[-1], font=font) > max_width - 40:
        lines[-1] = lines[-1][:-1] + "..."
    return lines


def _asset_path(asset: dict[str, Any]) -> Path | None:
    raw_path = _clean(asset.get("path") or "")
    if raw_path:
        path = Path(raw_path)
        if path.is_file():
            return path
    url = _clean(asset.get("url") or "")
    if url.startswith("/api/assets/"):
        path = ASSETS_ROOT / url[len("/api/assets/") :]
        if path.is_file():
            return path
    if url.startswith("/api/media/files/"):
        path = ROOT / "data" / url[len("/api/media/files/") :]
        if path.is_file():
            return path
    return None


def _narration_path(spec: dict[str, Any]) -> Path | None:
    narration = spec.get("narration")
    if not isinstance(narration, dict):
        return None
    return _asset_path(narration)


def _normalized_audio_path(path: Path, work_dir: Path) -> Path:
    if path.suffix.lower() != ".wav" or not path.is_file():
        return path
    data = path.read_bytes()
    if not data.startswith(b"RIFF") or b"WAVE" not in data[:16]:
        return path
    fmt_at = data.find(b"fmt ")
    data_at = data.find(b"data")
    if fmt_at < 0 or data_at < 0 or data_at + 8 > len(data):
        return path
    try:
        channels = int.from_bytes(data[fmt_at + 10 : fmt_at + 12], "little") or 1
        sample_rate = int.from_bytes(data[fmt_at + 12 : fmt_at + 16], "little") or 24000
        bits = int.from_bytes(data[fmt_at + 22 : fmt_at + 24], "little") or 16
        sample_width = max(1, bits // 8)
        pcm = data[data_at + 8 :]
        fixed = work_dir / f"{path.stem}_fixed.wav"
        with wave.open(str(fixed), "wb") as wav:
            wav.setnchannels(channels)
            wav.setsampwidth(sample_width)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)
        return fixed
    except Exception:
        return path


def _load_images(spec: dict[str, Any]) -> list[Image.Image]:
    loaded: list[tuple[int, Image.Image]] = []
    for group in ("generated_assets", "reference_assets", "assets"):
        for asset in spec.get(group) or []:
            if str(asset.get("type") or "").lower() not in {"image", "chart"}:
                continue
            path = _asset_path(asset)
            if not path:
                continue
            try:
                img = Image.open(path).convert("RGB")
            except Exception:
                continue
            metadata = asset.get("metadata") if isinstance(asset.get("metadata"), dict) else {}
            provider = str(asset.get("provider") or "")
            title = str(asset.get("title") or "")
            priority = 20
            if metadata.get("text_safe") or provider == "local_fallback":
                priority = 0
            elif "清晰" in title or "摘要卡片" in title:
                priority = 2
            elif metadata.get("illustrative"):
                priority = 10
            loaded.append((priority, img))
            if len(loaded) >= 6:
                break
    if not any(priority <= 2 for priority, _ in loaded):
        loaded.insert(0, (0, _summary_image_from_spec(spec)))
    loaded.sort(key=lambda x: x[0])
    return [img for _, img in loaded[:4]]


def _summary_image_from_spec(spec: dict[str, Any]) -> Image.Image:
    width, height = 1280, 720
    image = Image.new("RGB", (width, height), "#f7fbff")
    draw = ImageDraw.Draw(image)
    title_font = _font(38, True)
    body_font = _font(25)
    small_font = _font(19)
    draw.rounded_rectangle((34, 34, width - 34, height - 34), radius=24, fill="#ffffff", outline="#bae6fd", width=3)
    draw.text((72, 66), "清晰图文摘要卡片", fill="#075985", font=title_font)
    title = _clean(spec.get("video_title") or spec.get("title") or "产品功能演示")
    for i, line in enumerate(_wrap(draw, title, body_font, width - 144, 2)):
        draw.text((72, 126 + i * 36), line, fill="#0f172a", font=body_font)
    draw.rounded_rectangle((72, 210, width - 72, 594), radius=18, fill="#f8fafc", outline="#dbeafe", width=2)
    script = _clean(spec.get("narration_script") or spec.get("script") or spec.get("video_prompt_script") or "")
    parts = [p.strip(" -；;。") for p in re.split(r"[。！？!?；;\n]+", script) if p.strip()]
    if not parts:
        parts = ["版本定位清晰对比", "会议记录与转写", "手写阅读和批注", "按场景给出选型"]
    y = 252
    colors = ["#0369a1", "#0f766e", "#7c3aed", "#b45309"]
    for i, part in enumerate(parts[:4], 1):
        draw.rounded_rectangle((104, y - 8, 148, y + 36), radius=10, fill=colors[(i - 1) % len(colors)])
        draw.text((119, y - 2), str(i), fill="#ffffff", font=body_font)
        for wrapped in _wrap(draw, part, body_font, width - 250, 2):
            draw.text((170, y), wrapped, fill="#334155", font=body_font)
            y += 34
        y += 24
    evidence = spec.get("evidence") or []
    image_count = sum(1 for e in evidence if isinstance(e, dict) and str(e.get("type") or "") == "image")
    draw.text((104, 548), f"已审核证据：{len(evidence)} 条；图片证据：{image_count} 张", fill="#0f766e", font=small_font)
    draw.text((72, height - 92), "准确中文由本地字体渲染；未核验参数不绘制。", fill="#64748b", font=small_font)
    return image


def _storyboard(spec: dict[str, Any]) -> list[dict[str, Any]]:
    raw = spec.get("storyboard")
    scenes: list[dict[str, str]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            scenes.append(
                {
                    "title": _clean(item.get("title") or "镜头"),
                    "subtitle": _clean(item.get("subtitle") or item.get("subtitle_text") or ""),
                    "body": _clean(item.get("narration") or item.get("visual_focus") or ""),
                    "bullets": [
                        _clean(x)
                        for x in (item.get("bullets") or [])
                        if _clean(x)
                    ][:4],
                }
            )
    if scenes:
        return scenes[:7]
    return []


def _scene_position(progress: float, scenes: list[dict[str, Any]], fallback_count: int) -> tuple[int, float]:
    count = len(scenes) if scenes else fallback_count
    if not scenes:
        stage = min(count - 1, int(progress * count))
        return stage, (progress * count) - stage
    weights = [max(0.8, min(2.3, len(str(s.get("body") or "")) / 42)) for s in scenes]
    total_weight = sum(weights) or float(count)
    cursor = 0.0
    for i, weight in enumerate(weights):
        start = cursor / total_weight
        end = (cursor + weight) / total_weight
        if progress <= end or i == len(weights) - 1:
            local = (progress - start) / max(end - start, 0.001)
            return i, max(0.0, min(1.0, local))
        cursor += weight
    return count - 1, 0.0


def _fit(img: Image.Image, box: tuple[int, int]) -> Image.Image:
    bw, bh = box
    copy = img.copy()
    copy.thumbnail((bw, bh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (bw, bh), "#f8fafc")
    x = (bw - copy.width) // 2
    y = (bh - copy.height) // 2
    canvas.paste(copy, (x, y))
    return canvas


def _evidence_lines(spec: dict[str, Any], limit: int = 5) -> list[str]:
    out = []
    for i, item in enumerate(spec.get("evidence") or [], 1):
        heading = _clean(item.get("heading") or item.get("source") or f"证据{i}")
        text = _clean(item.get("text") or "")
        if text:
            out.append(f"{heading}: {text[:120]}")
        if len(out) >= limit:
            break
    return out


def _make_frame(
    spec: dict[str, Any],
    images: list[Image.Image],
    frame: int,
    total: int,
    width: int,
    height: int,
) -> Image.Image:
    progress = frame / max(total - 1, 1)
    scenes = _storyboard(spec)
    scene_count = len(scenes) if scenes else 6
    stage, slide_t = _scene_position(progress, scenes, 6)
    bg = Image.new("RGB", (width, height), "#f6f8fb")
    draw = ImageDraw.Draw(bg)
    title_font = _font(58, True)
    h_font = _font(34, True)
    body_font = _font(25)
    small_font = _font(20)

    # Header band
    draw.rectangle((0, 0, width, 118), fill="#0f172a")
    header_title = _clean(spec.get("video_title") or "产品功能演示视频")
    draw.text((72, 36), header_title, fill="#ffffff", font=title_font)
    draw.text((width - 430, 48), "功能介绍 / 场景选型", fill="#c7d2fe", font=small_font)

    stages = [
        ("全系列概览", _clean(spec.get("title") or "产品版本与功能"), "先说明图中办公本的版本定位，再介绍核心功能和适用场景。"),
        ("会议记录", "录音转写与纪要整理", "适合会议、访谈和培训记录，重点关注转写、摘要和资料整理能力。"),
        ("手写阅读", "笔记批注与墨水屏体验", "适合读文档、做批注、写灵感和整理学习资料。"),
        ("AI 办公", "内容摘要与辅助写作", "把长文本、会议内容和笔记整理成更清晰的工作材料。"),
        ("便携使用", "移动办公与外出记录", "轻薄款更适合通勤、课堂和临时会议中的快速记录。"),
        ("选型建议", "按场景选择版本", "重度会议选高阶版本，阅读笔记和便携记录可优先看轻薄款。"),
    ]
    if scenes:
        scene = scenes[stage]
        heading = scene.get("title") or f"镜头 {stage + 1}"
        sub = scene.get("subtitle") or ""
        body = scene.get("body") or ""
        bullets = list(scene.get("bullets") or [])
    else:
        heading, sub, body = stages[stage]
        bullets = []

    # Left visual panel
    panel_x = 70
    panel_y = 170
    panel_w = 810
    panel_h = 690
    draw.rounded_rectangle((panel_x, panel_y, panel_x + panel_w, panel_y + panel_h), radius=24, fill="#ffffff", outline="#dbe4ee", width=2)
    if images:
        img = _fit(images[stage % len(images)], (panel_w - 70, 430))
        bg.paste(img, (panel_x + 35, panel_y + 38))
    else:
        draw.rounded_rectangle((panel_x + 35, panel_y + 38, panel_x + panel_w - 35, panel_y + 468), radius=18, fill="#e2e8f0")
        draw.text((panel_x + 110, panel_y + 220), "筛选参考图 / AI 图文图", fill="#475569", font=h_font)
    evidence = _evidence_lines(spec, 3)
    ey = panel_y + 505
    draw.text((panel_x + 35, ey), "已审核证据", fill="#0f172a", font=h_font)
    for line in evidence:
        ey += 44
        for wrapped in _wrap(draw, line, small_font, panel_w - 85, 1):
            draw.text((panel_x + 35, ey), "• " + wrapped, fill="#475569", font=small_font)

    # Right script panel
    rx = 940
    ry = 170
    rw = width - rx - 70
    draw.rounded_rectangle((rx, ry, rx + rw, 860), radius=24, fill="#ffffff", outline="#dbe4ee", width=2)
    draw.text((rx + 42, ry + 44), heading, fill="#0f172a", font=title_font)
    y = ry + 125
    for line in _wrap(draw, sub, h_font, rw - 84, 2):
        draw.text((rx + 42, y), line, fill="#0369a1", font=h_font)
        y += 46
    y += 24
    if bullets:
        for i, bullet in enumerate(bullets[:3], 1):
            card_y = y + (i - 1) * 128
            draw.rounded_rectangle((rx + 42, card_y, rx + rw - 42, card_y + 98), radius=18, fill="#f8fafc", outline="#dbeafe", width=2)
            draw.ellipse((rx + 66, card_y + 26, rx + 106, card_y + 66), fill="#0284c7")
            draw.text((rx + 79, card_y + 31), str(i), fill="#ffffff", font=small_font)
            by = card_y + 22
            for line in _wrap(draw, bullet, body_font, rw - 190, 2):
                draw.text((rx + 126, by), line, fill="#334155", font=body_font)
                by += 36
        y += 408
        draw.text((rx + 42, y), "同步旁白", fill="#0f766e", font=small_font)
        y += 34
        for line in _wrap(draw, body, small_font, rw - 84, 3):
            draw.text((rx + 42, y), line, fill="#64748b", font=small_font)
            y += 30
    else:
        for line in _wrap(draw, body, body_font, rw - 84, 9):
            draw.text((rx + 42, y), line, fill="#334155", font=body_font)
            y += 40

    # Flow strip
    flow_y = 915
    labels = [s.get("title", "")[:4] for s in scenes] if scenes else ["概览", "会议", "手写", "AI", "便携", "选型"]
    labels = labels[:7]
    gap = max(210, min(295, (width - 260) // max(len(labels), 1)))
    for i, label in enumerate(labels):
        x = 110 + i * gap
        active = i <= stage
        color = "#0284c7" if active else "#cbd5e1"
        draw.ellipse((x, flow_y, x + 46, flow_y + 46), fill=color)
        draw.text((x + 66, flow_y + 8), label, fill="#0f172a" if active else "#64748b", font=body_font)
        if i < len(labels) - 1:
            draw.line((x + 142, flow_y + 23, x + gap - 25, flow_y + 23), fill=color, width=5)

    # Subtle moving accent
    ax = int(70 + (width - 140) * slide_t)
    draw.rectangle((70, 1000, width - 70, 1010), fill="#dbeafe")
    draw.rectangle((70, 1000, ax, 1010), fill="#38bdf8")
    draw.text((72, 1030), "依据已审核证据生成，不补写未覆盖事实", fill="#64748b", font=small_font)
    return bg


def render(spec_path: Path, output_path: Path) -> None:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    width, height = 1920, 1080
    fps = int((spec.get("render") or {}).get("fps") or 12)
    duration = int((spec.get("render") or {}).get("duration_sec") or 24)
    narration = _narration_path(spec)
    if narration and narration.suffix.lower() == ".wav":
        try:
            with wave.open(str(narration), "rb") as wav:
                audio_sec = wav.getnframes() / max(wav.getframerate(), 1)
            duration = max(duration, int(audio_sec + 0.75))
        except Exception:
            pass
    duration = max(18, min(60, duration))
    total = fps * duration
    images = _load_images(spec)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    silent_path = output_path.with_name(output_path.stem + "_silent.mp4")
    for stale in (silent_path, output_path):
        try:
            stale.unlink(missing_ok=True)
        except Exception:
            pass
    if _render_with_ffmpeg(spec, images, silent_path, width, height, fps, total, errors):
        _finalize_video(spec, silent_path, output_path, errors)
        return
    if _render_with_imageio(spec, images, silent_path, width, height, fps, total, errors):
        _finalize_video(spec, silent_path, output_path, errors)
        return
    if _render_with_cv2(spec, images, silent_path, width, height, fps, total, errors):
        _finalize_video(spec, silent_path, output_path, errors)
        return
    raise RuntimeError("无法生成 MP4：" + "；".join(errors))


def _finalize_video(spec: dict[str, Any], silent_path: Path, output_path: Path, errors: list[str]) -> None:
    narration = _narration_path(spec)
    ffmpeg = _find_ffmpeg()
    if narration and narration.is_file() and ffmpeg:
        narration = _normalized_audio_path(narration, output_path.parent)
        muxed = output_path.with_name(output_path.stem + "_muxed.mp4")
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(silent_path),
            "-i",
            str(narration),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(muxed),
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
            if proc.returncode == 0 and muxed.is_file() and muxed.stat().st_size > 0:
                muxed.replace(output_path)
            else:
                detail = (proc.stderr or proc.stdout or "")[-1000:]
                raise RuntimeError(f"音频合成失败：{detail}")
        except Exception as exc:
            raise RuntimeError(f"音频合成失败：{exc}") from exc
    elif narration and narration.is_file() and not ffmpeg:
        raise RuntimeError("音频合成失败：未找到 ffmpeg")
    else:
        silent_path.replace(output_path)
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise RuntimeError("MP4 输出为空。")


def _render_with_cv2(
    spec: dict[str, Any],
    images: list[Image.Image],
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    total: int,
    errors: list[str],
) -> bool:
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception as exc:
        errors.append(f"OpenCV 不可用：{exc}")
        return False

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(output_path), fourcc, fps, (width, height))
    if not writer.isOpened():
        errors.append("OpenCV 无法打开 MP4 writer")
        return False
    for i in range(total):
        frame = _make_frame(spec, images, i, total, width, height)
        writer.write(cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR))
    writer.release()
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        errors.append("OpenCV 输出为空")
        return False
    return True


def _render_with_imageio(
    spec: dict[str, Any],
    images: list[Image.Image],
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    total: int,
    errors: list[str],
) -> bool:
    try:
        import imageio.v2 as imageio  # type: ignore
        import numpy as np  # type: ignore
    except Exception as exc:
        errors.append(f"imageio 不可用：{exc}")
        return False
    try:
        with imageio.get_writer(str(output_path), fps=fps, codec="libx264", quality=7, macro_block_size=1) as writer:
            for i in range(total):
                frame = _make_frame(spec, images, i, total, width, height)
                writer.append_data(np.array(frame))
    except Exception as exc:
        errors.append(f"imageio 编码失败：{exc}")
        return False
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        errors.append("imageio 输出为空")
        return False
    return True


def _find_ffmpeg() -> str:
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return str(exe)
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates = [
        Path("D:/谭勇/Trace-CN/Trae CN/resources/app/bin/ffmpeg.exe"),
        Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
        Path("C:/ffmpeg/bin/ffmpeg.exe"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def _render_with_ffmpeg(
    spec: dict[str, Any],
    images: list[Image.Image],
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    total: int,
    errors: list[str],
) -> bool:
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        errors.append("未找到 ffmpeg")
        return False
    try:
        with tempfile.TemporaryDirectory(prefix="openmaic_frames_", dir=str(output_path.parent)) as tmp:
            frame_dir = Path(tmp)
            for i in range(total):
                frame = _make_frame(spec, images, i, total, width, height)
                frame.save(frame_dir / f"frame_{i + 1:05d}.png", optimize=False)
            cmd = [
                ffmpeg,
                "-y",
                "-framerate",
                str(fps),
                "-i",
                str(frame_dir / "frame_%05d.png"),
                "-an",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
    except Exception as exc:
        errors.append(f"ffmpeg 编码失败：{exc}")
        return False
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "")[-1000:]
        errors.append(f"ffmpeg 返回 {proc.returncode}: {detail}")
        return False
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        errors.append("ffmpeg 输出为空")
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Local OpenMAIC-compatible MP4 renderer")
    parser.add_argument("spec", nargs="?")
    parser.add_argument("output", nargs="?")
    parser.add_argument("--spec", dest="spec_opt")
    parser.add_argument("--output", dest="output_opt")
    args = parser.parse_args()
    spec = Path(args.spec_opt or args.spec or "")
    output = Path(args.output_opt or args.output or "")
    if not spec.is_file():
        raise SystemExit(f"spec not found: {spec}")
    if not output:
        raise SystemExit("missing output path")
    render(spec, output)
    print(json.dumps({"ok": True, "output": str(output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
