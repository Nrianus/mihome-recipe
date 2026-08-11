#!/usr/bin/env python3
"""Analyze a local or remote video with a configured vision model."""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlparse

import cv2
import httpx
from openai import OpenAI


ROOT = Path(__file__).resolve().parent.parent
MODEL_CATALOG = Path(__file__).with_name("models.json")
VIDEO_SUFFIXES = {
    ".avi", ".flv", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".ts", ".webm", ".wmv"
}


def fail(message: str) -> "None":
    raise SystemExit(f"错误: {message}")


def load_settings() -> dict:
    candidates = [
        Path.cwd() / "agent_config.toml",
        ROOT / "agent_config.toml",
        Path.home() / ".agents" / "agent_config.toml",
    ]
    for path in candidates:
        if path.is_file():
            with path.open("rb") as handle:
                section = tomllib.load(handle).get("video-analyzer")
            if section:
                return section

    if not MODEL_CATALOG.is_file():
        fail("缺少 models.json；请配置 agent_config.toml")
    with MODEL_CATALOG.open(encoding="utf-8") as handle:
        return json.load(handle)


def choose_model(settings: dict, name: str | None) -> dict:
    selected = name or settings.get("default_model")
    models = settings.get("models", {})
    if not selected or selected not in models:
        fail(f"模型不可用：{selected or '未指定'}；可选：{', '.join(models) or '无'}")
    return models[selected]


def api_key_for(model: dict, override: str | None) -> str:
    if override:
        return override
    if model.get("api_key"):
        return str(model["api_key"])
    variable = str(model.get("api_key_env", ""))
    if variable and os.getenv(variable):
        return os.environ[variable]
    fail(f"请设置 {variable or 'API Key'}")


def is_web_source(value: str) -> bool:
    return urlparse(value).scheme in {"http", "https"}


def direct_video_url(value: str) -> bool:
    return Path(urlparse(value).path).suffix.lower() in VIDEO_SUFFIXES


def fetch_direct(url: str, destination: Path) -> None:
    print(f"下载视频：{url}", file=sys.stderr)
    with httpx.stream("GET", url, follow_redirects=True, timeout=300) as response:
        response.raise_for_status()
        with destination.open("wb") as output:
            for block in response.iter_bytes(chunk_size=1024 * 1024):
                output.write(block)


def fetch_with_ytdlp(url: str, destination: Path) -> None:
    print(f"使用 yt-dlp 下载：{url}", file=sys.stderr)
    command = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "-f",
        "best[ext=mp4]/best",
        "-o",
        str(destination),
        url,
    ]
    result = subprocess.run(command, text=True, capture_output=True)
    if result.returncode:
        fail(result.stderr.strip() or "yt-dlp 下载失败")


def local_video(source: str, scratch: Path) -> Path:
    if not is_web_source(source):
        path = Path(source).expanduser().resolve()
        if not path.is_file():
            fail(f"视频不存在：{path}")
        return path

    if direct_video_url(source):
        suffix = Path(urlparse(source).path).suffix or ".mp4"
        destination = scratch / f"download{suffix}"
        fetch_direct(source, destination)
    else:
        destination = scratch / "download.mp4"
        fetch_with_ytdlp(source, destination)
    return destination


def video_facts(path: Path) -> tuple[int, float, float]:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        fail(f"无法打开视频：{path}")
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    capture.release()
    return total, fps, total / fps if fps > 0 else 0.0


def sample_images(path: Path, requested: int, max_edge: int) -> list[str]:
    total, fps, duration = video_facts(path)
    if total <= 0:
        fail("无法读取视频帧数")

    count = min(requested, total)
    if count == 1:
        frame_numbers = [total // 2]
    else:
        frame_numbers = [round(i * (total - 1) / (count - 1)) for i in range(count)]

    capture = cv2.VideoCapture(str(path))
    encoded: list[str] = []
    for frame_number in frame_numbers:
        capture.set(cv2.CAP_PROP_POS_FRAMES, frame_number)
        ok, frame = capture.read()
        if not ok:
            continue
        height, width = frame.shape[:2]
        scale = min(1.0, max_edge / max(height, width))
        if scale < 1.0:
            frame = cv2.resize(frame, (round(width * scale), round(height * scale)))
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if ok:
            encoded.append(base64.b64encode(jpeg).decode("ascii"))
    capture.release()

    print(
        f"视频：{total} 帧，{fps:.1f} FPS，{duration:.1f} 秒；提取 {len(encoded)} 帧",
        file=sys.stderr,
    )
    if not encoded:
        fail("未提取到可用画面")
    return encoded


def data_url(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".") or "mp4"
    mime_suffix = "quicktime" if suffix == "mov" else suffix
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:video/{mime_suffix};base64,{payload}"


def request_content(path: Path, prompt: str, model: dict, frames: int, max_size: int) -> list[dict]:
    api_type = model.get("api_type", "responses")
    if model.get("supports_video"):
        video = data_url(path)
        if api_type == "chat_completions":
            return [
                {"type": "video_url", "video_url": {"url": video}},
                {"type": "text", "text": prompt},
            ]
        return [
            {"type": "input_video", "video_url": video},
            {"type": "input_text", "text": prompt},
        ]

    images = sample_images(path, frames, max_size)
    if api_type == "chat_completions":
        content = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{item}"}}
            for item in images
        ]
        content.append({"type": "text", "text": prompt})
        return content

    content = [
        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{item}"}
        for item in images
    ]
    content.append({"type": "input_text", "text": prompt})
    return content


def analyze(model: dict, content: list[dict], key: str) -> str:
    client = OpenAI(base_url=model["base_url"], api_key=key)
    model_id = model["model"]
    if model.get("api_type", "responses") == "chat_completions":
        response = client.chat.completions.create(
            model=model_id,
            messages=[{"role": "user", "content": content}],
        )
        return response.choices[0].message.content or ""
    response = client.responses.create(
        model=model_id,
        input=[{"role": "user", "content": content}],
    )
    return response.output_text


def parse_json_object(text: str) -> dict:
    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    fail("模型输出中没有合法 JSON 对象")


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用视觉模型分析做菜视频")
    parser.add_argument("--video", required=True, help="本地视频路径或视频 URL")
    parser.add_argument("--prompt", required=True, help="分析提示词")
    parser.add_argument("--model", help="models.json 中的模型名称")
    parser.add_argument("--frames", type=int, default=10, help="抽帧数量")
    parser.add_argument("--max-size", type=int, default=720, help="画面最长边像素")
    parser.add_argument("--json", action="store_true", help="要求并输出 JSON 对象")
    parser.add_argument("--base-url", help="直接指定 API 地址")
    parser.add_argument("--api-key", help="直接指定 API Key")
    parser.add_argument("--model-id", help="直接指定模型 ID")
    parser.add_argument(
        "--api-type",
        choices=["responses", "chat_completions"],
        default="responses",
    )
    parser.add_argument("--supports-video", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = arguments()
    if args.frames < 1 or args.max_size < 1:
        fail("--frames 和 --max-size 必须大于 0")

    if args.base_url or args.model_id:
        if not (args.base_url and args.model_id):
            fail("--base-url 与 --model-id 必须同时提供")
        model = {
            "base_url": args.base_url,
            "model": args.model_id,
            "api_type": args.api_type,
            "supports_video": args.supports_video,
        }
        override_key = args.api_key
    else:
        model = choose_model(load_settings(), args.model)
        override_key = None

    with tempfile.TemporaryDirectory(prefix="mihome-video-") as directory:
        path = local_video(args.video, Path(directory))
        prompt = args.prompt
        if args.json:
            total, fps, duration = video_facts(path)
            prompt = (
                f"视频元数据：{total} 帧，{fps:.1f} FPS，{duration:.1f} 秒。\n"
                f"{prompt}\n只返回一个合法 JSON 对象，不要 Markdown。"
            )
        content = request_content(path, prompt, model, args.frames, args.max_size)
        result = analyze(model, content, api_key_for(model, override_key))

    if args.json:
        print(json.dumps(parse_json_object(result), ensure_ascii=False, indent=2))
    else:
        print(result)


if __name__ == "__main__":
    main()
