"""ASR 服务模块 - 对标视频转文字

把对标视频（本地文件或 URL 下载）转写成文字稿，
转写结果可直接送入 M2 的五层拆解管线（/api/analyze-reference）。

适配器：
  - WhisperAdapter: 本地 faster-whisper（免费，需 pip install faster-whisper）
  - TingwuAdapter: 通义听悟 API（阿里云，按量计费，中文效果好）
"""

import os
import logging
import subprocess
import tempfile
import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Any

import aiohttp

from modules.security import UnsafeUrlError, validate_public_url

logger = logging.getLogger(__name__)

# 支持的文件后缀
SUPPORTED_VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".flv", ".avi", ".mkv")
SUPPORTED_AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".flac")


class ASRAdapter(ABC):
    """语音转文字适配器抽象基类"""

    name = "base"

    @abstractmethod
    async def transcribe(self, file_path: str) -> Dict[str, Any]:
        """返回 {success, text, error}"""
        ...

    def available(self) -> bool:
        return True


class WhisperAdapter(ASRAdapter):
    """本地 faster-whisper 适配器（免费，离线）

    依赖：pip install faster-whisper
    模型按需自动下载（tiny/base/small/medium/large-v3）
    """

    name = "whisper"

    def __init__(self, model_size: str = "small", language: str = "zh"):
        self.model_size = model_size
        self.language = language

    @staticmethod
    def _model_assets(model_size: str) -> Path:
        """定位 faster-whisper 模型本地缓存目录（HF hub 约定）"""
        try:
            from huggingface_hub import constants as _hc
            hub = Path(_hc.HF_HUB_CACHE)
        except Exception:
            hub = Path(os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface"))) / "hub"
        return hub / f"models--Systran--faster-whisper-{model_size}"

    @staticmethod
    def _model_cached(model_size: str) -> bool:
        """模型是否已就绪（snapshots + blobs 均存在内容）"""
        try:
            d = WhisperAdapter._model_assets(model_size)
            snap = d / "snapshots"
            blobs = d / "blobs"
            if not snap.is_dir() or not blobs.is_dir():
                return False
            return any(blobs.iterdir())
        except Exception:
            return False

    def available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
            return True
        except ImportError:
            return False

    async def transcribe(self, file_path: str) -> Dict[str, Any]:
        import asyncio
        if not WhisperAdapter._model_cached(self.model_size):
            return {"success": False,
                    "error": "本地转写模型未缓存（首次使用需联网下载约460MB）。请在联网环境预下载，或配置通义听悟 API Key"}

        loop = asyncio.get_event_loop()
        try:
            text = await asyncio.wait_for(
                loop.run_in_executor(None, self._run_whisper, file_path),
                timeout=300,
            )
        except asyncio.TimeoutError:
            return {"success": False, "error": "本地转写超时（300s），请检查模型与音频大小"}
        except Exception as e:
            return {"success": False, "error": f"本地转写失败: {str(e)[:200]}"}

        if len(text) < 5:
            return {"success": False, "error": "未识别到语音内容"}
        return {"success": True, "text": text, "engine": self.name}

    def _run_whisper(self, file_path: str) -> str:
        from faster_whisper import WhisperModel

        model = WhisperModel(self.model_size, device="auto", compute_type="auto")
        segments, _info = model.transcribe(
            file_path,
            language=self.language,
            vad_filter=True,
            beam_size=5,
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        return "\n".join(parts)


class TingwuAdapter(ASRAdapter):
    """通义听悟 API 适配器（阿里云）

    开通：https://tingwu.aliyun.com/
    使用 DashScope 文件转写 API：
      POST https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription
    配置：config.py TINGWU_API_KEY
    """

    name = "tingwu"
    BASE_URL = "https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def available(self) -> bool:
        return bool(self.api_key)

    async def transcribe(self, file_path: str) -> Dict[str, Any]:
        # 1. 上传文件获得可访问 URL
        file_url = await self._upload_file(file_path)
        if not file_url:
            return {"success": False, "error": "文件上传失败"}

        # 2. 提交转写任务
        payload = {
            "model": "sensevoice-v1",
            "input": {"file_urls": [file_url]},
            "parameters": {
                "language_hints": ["zh", "en"],
                "format": "txt",
            },
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.BASE_URL, json=payload, headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    if resp.status not in (200, 201):
                        return {
                            "success": False,
                            "error": f"听悟提交失败: HTTP {resp.status}"
                        }
                    data = await resp.json()
        except Exception as e:
            return {"success": False, "error": f"听悟请求失败: {str(e)[:200]}"}

        task_id = (data.get("output") or {}).get("task_id", "")
        if not task_id:
            return {"success": False, "error": "未获得任务 ID"}

        # 3. 轮询任务结果
        result_url = f"{self.BASE_URL}/{task_id}"
        for _ in range(60):  # 最多等 5 分钟
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        result_url, headers=headers,
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as resp:
                        result = await resp.json()
            except Exception:
                break

            status = (result.get("output") or {}).get("task_status", "")
            if status == "SUCCEEDED":
                text = self._extract_text(result)
                if len(text) >= 5:
                    return {"success": True, "text": text, "engine": self.name}
                return {"success": False, "error": "转写结果为空"}
            if status in ("FAILED", "CANCELED"):
                return {"success": False, "error": f"听悟任务{status}"}
            await __import__("asyncio").sleep(5)

        return {"success": False, "error": "听悟任务超时，请稍后在阿里云控制台查看结果"}

    async def _upload_file(self, file_path: str) -> str:
        """上传文件到 DashScope（需要 OSS 预签名，简化版：尝试内联 base64 不可行，
        实际部署建议使用阿里云 OSS 或听悟官方 SDK 上传）"""
        # 简化实现：这里提示用户使用 OSS 上传（生产环境应使用 dashscope 官方 SDK）
        logger.warning("Tingwu file upload requires OSS; returning None")
        return ""

    @staticmethod
    def _extract_text(result: Dict[str, Any]) -> str:
        output = result.get("output") or {}
        results = output.get("results") or []
        if isinstance(results, list) and results:
            parts = []
            for r in results:
                text = (r.get("transcription") or {}).get("text", "")
                if text:
                    parts.append(text)
            if parts:
                return "\n".join(parts)
        # 备选结构
        return str(output.get("text", ""))


class ASRService:
    """ASR 服务：优先本地 whisper，失败或未安装时用听悟"""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.whisper = WhisperAdapter(
            model_size=config.get("whisper_model", "small"),
            language=config.get("whisper_language", "zh"),
        )
        self.tingwu = TingwuAdapter(config.get("tingwu_api_key", ""))

    async def transcribe_file(self, file_path: str) -> Dict[str, Any]:
        """转写本地音视频文件"""
        p = Path(file_path)
        if not p.exists():
            return {"success": False, "error": "文件不存在"}

        # 优先本地 whisper（免费）
        if self.whisper.available():
            result = await self.whisper.transcribe(file_path)
            if result.get("success"):
                return result

        # 降级听悟
        if self.tingwu.available():
            result = await self.tingwu.transcribe(file_path)
            if result.get("success"):
                return result

        return {
            "success": False,
            "error": "未配置可用的转写引擎。请安装 faster-whisper "
                     "(pip install faster-whisper) 或配置通义听悟 API Key"
        }

    async def transcribe_url(self, url: str, save_dir: str) -> Dict[str, Any]:
        """下载视频 URL 并转写"""
        try:
            url = await validate_public_url(url)
        except UnsafeUrlError as e:
            return {"success": False, "error": str(e)}
        # 尝试 yt-dlp 下载（支持抖音/快手/B站等平台）
        if not shutil.which("yt-dlp"):
            return {
                "success": False,
                "error": "未安装 yt-dlp。请先安装: pip install yt-dlp"
            }

        import asyncio
        loop = asyncio.get_event_loop()
        out_dir = Path(save_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        # 在临时目录下载
        with tempfile.TemporaryDirectory() as tmp:
            tmpl = str(Path(tmp) / "%(id)s.%(ext)s")
            cmd = [
                "yt-dlp", "-f", "bestaudio/best", "--no-playlist",
                "-o", tmpl, "--max-filesize", "200m", url,
            ]
            try:
                proc = await loop.run_in_executor(
                    None,
                    lambda: subprocess.run(
                        cmd, capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        timeout=300,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                )
            except subprocess.TimeoutExpired:
                return {"success": False, "error": "视频下载超时（>5分钟）"}
            except FileNotFoundError:
                return {"success": False, "error": "未找到 yt-dlp"}

            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "")[-200:]
                return {"success": False, "error": f"视频下载失败: {err}"}

            # 找到下载的文件
            files = [
                f for f in Path(tmp).iterdir()
                if f.suffix.lower() in SUPPORTED_VIDEO_EXTS + SUPPORTED_AUDIO_EXTS
            ]
            if not files:
                return {"success": False, "error": "下载完成但未找到音视频文件"}

            return await self.transcribe_file(str(files[0]))


def is_supported_media(filename: str) -> bool:
    """检查文件是否为支持的音视频格式"""
    return Path(filename).suffix.lower() in SUPPORTED_VIDEO_EXTS + SUPPORTED_AUDIO_EXTS