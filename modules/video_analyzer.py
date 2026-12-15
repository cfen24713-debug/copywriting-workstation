"""
视频识别与理解模块（v2.3 新增）
通过视觉大模型分析视频内容，提取关键场景、口播要点、文案可借鉴点
支持：本地视频文件 / 视频URL / 用户自定义视觉模型API
"""
import os
import re
import json
import base64
import shutil
import logging
import tempfile
import subprocess
from typing import Optional, Dict, Any, List

import aiohttp

from config import UPLOAD_DIR
from modules.security import UnsafeUrlError, validate_public_url

logger = logging.getLogger(__name__)

# 视频分析提示词
VIDEO_ANALYSIS_PROMPT = """你是一位资深短视频电商内容分析师。请仔细观看这些视频关键帧，完成以下分析：

1. **视频主题**：一句话概括这个视频在讲什么
2. **内容概述**：100字以内描述视频的完整内容脉络
3. **关键场景**：按时间顺序列出3-5个关键画面场景（每个场景一句话）
4. **口播/文案要点**：从画面中推断视频的核心话术和卖点（如果画面中有文字请提取）
5. **文案可借鉴点**：这个视频的爆款逻辑是什么？结构、钩子、节奏、情绪调动方面有哪些值得借鉴的？
6. **适配建议**：如果要复刻这个视频的逻辑，产品文案应该怎么调整？

请以JSON格式返回，字段：theme, summary, key_scenes(数组), script_points, takeaways, adaptation_suggestion
"""


def _find_ffmpeg() -> Optional[str]:
    """查找 ffmpeg 可执行文件"""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    # 常见安装路径
    candidates = [
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg\bin\ffmpeg.exe"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def get_video_duration(video_path: str) -> float:
    """获取视频时长（秒），使用 ffprobe"""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        # 尝试 ffmpeg 同目录
        ffmpeg = _find_ffmpeg()
        if ffmpeg:
            ffprobe = os.path.join(os.path.dirname(ffmpeg), "ffprobe.exe")
            if not os.path.exists(ffprobe):
                ffprobe = None
    if not ffprobe:
        return 0
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", video_path],
            capture_output=True, text=True, timeout=30
        )
        return float(result.stdout.strip())
    except Exception:
        return 0


def extract_frames(video_path: str, max_frames: int = 8, output_dir: Optional[str] = None) -> List[str]:
    """从视频中提取关键帧

    Args:
        video_path: 视频文件路径
        max_frames: 最大提取帧数
        output_dir: 输出目录，默认临时目录

    Returns:
        提取的帧图片路径列表
    """
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("未找到 ffmpeg，请先安装 ffmpeg 并添加到 PATH")

    if output_dir is None:
        output_dir = tempfile.mkdtemp(prefix="video_frames_")

    duration = get_video_duration(video_path)
    if duration <= 0:
        duration = 30  # 默认30秒

    # 计算抽帧间隔：均匀分布，跳过开头结尾各5%
    interval = max(1, int(duration / (max_frames + 1)))

    frame_paths = []
    for i in range(1, max_frames + 1):
        timestamp = i * interval
        if timestamp >= duration:
            break
        output_path = os.path.join(output_dir, f"frame_{i:03d}.jpg")
        try:
            subprocess.run(
                [ffmpeg, "-y", "-ss", str(timestamp), "-i", video_path,
                 "-vframes", "1", "-q:v", "2", "-vf", "scale=640:-1",
                 output_path],
                capture_output=True, timeout=30
            )
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                frame_paths.append(output_path)
        except Exception as e:
            logger.warning(f"提取帧 {i} 失败: {e}")
            continue

    return frame_paths


def encode_image_to_base64(image_path: str) -> str:
    """将图片编码为 base64 data URL"""
    with open(image_path, "rb") as f:
        data = base64.b64encode(f.read()).decode("utf-8")
    return f"data:image/jpeg;base64,{data}"


async def analyze_video_with_vision(
    frame_paths: List[str],
    api_base: str,
    api_key: str,
    model: str,
    prompt: str = VIDEO_ANALYSIS_PROMPT,
    api_protocol: str = "openai",
    max_tokens: int = 2000,
    temperature: float = 0.3,
) -> Dict[str, Any]:
    """使用视觉大模型分析视频帧

    Args:
        frame_paths: 关键帧图片路径列表
        api_base: API 地址
        api_key: API Key
        model: 视觉模型名称
        prompt: 分析提示词
        api_protocol: 协议（openai/anthropic）
        max_tokens: 最大输出 token
        temperature: 温度

    Returns:
        分析结果字典
    """
    if not frame_paths:
        return {"success": False, "error": "未提取到视频帧"}

    if not api_key:
        return {"success": False, "error": "请输入视觉模型 API Key"}

    # 构建多模态消息
    content = [{"type": "text", "text": prompt}]
    for fp in frame_paths:
        try:
            data_url = encode_image_to_base64(fp)
            content.append({"type": "image_url", "image_url": {"url": data_url}})
        except Exception as e:
            logger.warning(f"编码帧失败: {e}")

    messages = [{"role": "user", "content": content}]

    try:
        timeout = aiohttp.ClientTimeout(total=120, connect=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if api_protocol == "anthropic":
                # Anthropic 格式
                headers = {
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                }
                payload = {
                    "model": model,
                    "max_tokens": max_tokens,
                    "messages": messages,
                }
                url = api_base.rstrip("/") + "/v1/messages" if "/v1" not in api_base else api_base.rstrip("/") + "/messages"
                async with session.post(url, headers=headers, json=payload) as resp:
                    resp_text = await resp.text()
                    if resp.status != 200:
                        return {"success": False, "error": f"API 返回 {resp.status}: {resp_text[:200]}"}
                    data = json.loads(resp_text)
                    result_text = data.get("content", [{}])[0].get("text", "")
            else:
                # OpenAI 兼容格式
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "content-type": "application/json",
                }
                payload = {
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                }
                url = api_base.rstrip("/") + "/chat/completions"
                async with session.post(url, headers=headers, json=payload) as resp:
                    resp_text = await resp.text()
                    if resp.status != 200:
                        return {"success": False, "error": f"API 返回 {resp.status}: {resp_text[:200]}"}
                    data = json.loads(resp_text)
                    result_text = data.get("choices", [{}])[0].get("message", {}).get("content", "")

        # 尝试解析 JSON
        result_text = result_text.strip()
        # 去除 markdown 代码块标记
        result_text = re.sub(r"^```(?:json)?\s*", "", result_text)
        result_text = re.sub(r"\s*```$", "", result_text)

        try:
            analysis = json.loads(result_text)
        except json.JSONDecodeError:
            # 非 JSON 格式，直接返回文本
            analysis = {"raw_analysis": result_text}

        return {
            "success": True,
            "analysis": analysis,
            "frames_analyzed": len(frame_paths),
            "model": model,
        }
    except aiohttp.ClientTimeoutError:
        return {"success": False, "error": "视觉模型请求超时（视频分析可能需要较长时间）"}
    except Exception as e:
        logger.error(f"视频分析失败: {e}")
        return {"success": False, "error": str(e)}


async def download_video_from_url(url: str, save_dir: Optional[str] = None) -> Optional[str]:
    """从 URL 下载视频文件

    优先使用 yt-dlp（支持抖音/快手/B站等平台），回退到直接下载
    """
    if save_dir is None:
        save_dir = UPLOAD_DIR
    os.makedirs(save_dir, exist_ok=True)
    try:
        url = await validate_public_url(url)
    except UnsafeUrlError as e:
        logger.warning(f"拒绝不安全的视频 URL: {e}")
        return None

    # 尝试 yt-dlp
    yt_dlp = shutil.which("yt-dlp")
    if yt_dlp:
        try:
            output_template = os.path.join(save_dir, "video_%(id)s.%(ext)s")
            result = subprocess.run(
                [yt_dlp, "-f", "best[height<=720]/best", "--no-playlist",
                 "-o", output_template, "--max-filesize", "500m",
                 "--print", "after_move:filepath", url],
                capture_output=True, text=True, timeout=120
            )
            filepath = result.stdout.strip().split("\n")[-1].strip()
            if filepath and os.path.exists(filepath):
                return filepath
        except Exception as e:
            logger.warning(f"yt-dlp 下载失败: {e}")

    # 回退：直接 HTTP 下载（手动重定向 + SSRF 复检 + 500 MB 上限）
    try:
        from urllib.parse import urljoin
        filename = "video_" + str(int(__import__("time").time())) + ".mp4"
        filepath = os.path.join(save_dir, filename)
        max_bytes = 500 * 1024 * 1024
        async with aiohttp.ClientSession() as session:
            current_url = url
            for redirect_count in range(6):
                current_url = await validate_public_url(current_url)
                async with session.get(
                    current_url,
                    timeout=aiohttp.ClientTimeout(total=120),
                    allow_redirects=False,
                ) as resp:
                    if resp.status in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("Location", "")
                        if not location or redirect_count == 5:
                            return None
                        current_url = urljoin(current_url, location)
                        continue
                    if resp.status != 200:
                        return None
                    total = 0
                    with open(filepath, "wb") as f:
                        async for chunk in resp.content.iter_chunked(64 * 1024):
                            total += len(chunk)
                            if total > max_bytes:
                                f.close()
                                os.unlink(filepath)
                                logger.warning("直接下载视频超过 500 MB 上限，已中止")
                                return None
                            f.write(chunk)
                    return filepath
    except Exception as e:
        logger.error(f"直接下载视频失败: {e}")

    return None

def check_ffmpeg_available() -> Dict[str, Any]:
    """检查 ffmpeg 是否可用"""
    ffmpeg = _find_ffmpeg()
    return {
        "available": ffmpeg is not None,
        "path": ffmpeg,
        "message": "ffmpeg 可用" if ffmpeg else "未找到 ffmpeg，视频抽帧功能需要安装 ffmpeg",
    }
