"""链接抓取、音视频转写、数据服务导入、平台登录引导、视频识别理解"""
import os
import uuid
import shutil
import logging
import tempfile

from fastapi import APIRouter, HTTPException, File, Request, UploadFile
from fastapi.responses import JSONResponse

from config import UPLOAD_DIR, get_fetcher_config
from modules.url_fetcher import get_platform_login_guides
from modules.security import UploadValidationError, save_upload_limited
from routers.common import parse_json_body
from routers.schemas import AnalyzeVideoUrlRequest, FetchUrlRequest, ImportDataServiceRequest, TranscribeUrlRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["媒体与抓取"])

# 允许导入数据文件的扩展名白名单
ALLOWED_DATA_EXTS = {".csv", ".json", ".xlsx", ".xls", ".txt"}

# 允许上传的音视频扩展名白名单（防止任意类型文件借上传通道落盘）
ALLOWED_MEDIA_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".m4v",
                      ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".wma"}

# 500 MB default; override with CW_MAX_MEDIA_MB for smaller disks.
MAX_MEDIA_BYTES = int(os.environ.get("CW_MAX_MEDIA_MB", "500")) * 1024 * 1024


def safe_upload_path(upload_file, prefix: str) -> tuple:
    """生成安全的上传落盘路径，防御文件名路径穿越。

    - 用 uuid 前缀 + os.path.basename 清洗客户端提供的 filename（剥离任何目录成分）；
    - 规范化后断言最终路径仍位于 UPLOAD_DIR 内，否则抛 ValueError。

    Returns:
        (save_path, safe_name)
    """
    raw_name = os.path.basename(upload_file.filename or "").replace("\x00", "")
    safe_name = f"{prefix}_{uuid.uuid4().hex[:12]}_{raw_name}".strip("_")
    save_path = os.path.join(UPLOAD_DIR, safe_name)
    upload_root = os.path.abspath(UPLOAD_DIR)
    if not os.path.abspath(save_path).startswith(upload_root + os.sep):
        raise ValueError("非法的上传文件名")
    return save_path, safe_name


# 预留 API：v2.3 前端链接抓取入口已移除，端点保留备用，前端暂无调用
@router.post("/fetch-url")
async def fetch_url(request: Request):
    """从 URL 抓取文案内容（多适配器降级链）"""
    try:
        from modules.fetcher_adapter import FetcherService

        data = await parse_json_body(request, FetchUrlRequest)
        url = data.get("url", "").strip()
        try:
            timeout = int(data.get("timeout", 60))
        except (TypeError, ValueError):
            return JSONResponse({"success": False, "error": "timeout 需为整数秒"}, status_code=400)
        if timeout < 1 or timeout > 300:
            return JSONResponse({"success": False, "error": "timeout 需为 1~300 的整数（秒）"}, status_code=400)
        if not url:
            return JSONResponse({"success": False, "error": "请输入链接地址"}, status_code=400)

        svc = FetcherService(get_fetcher_config())
        result = await svc.fetch_url(url, timeout=timeout)
        return JSONResponse(result)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"URL fetch error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/transcribe-media")
async def transcribe_media(request: Request, file: UploadFile = File(...)):
    """上传本地音视频文件 -> 转写为文字稿"""
    try:
        from modules.asr_service import ASRService, is_supported_media

        if not is_supported_media(file.filename or ""):
            return JSONResponse(
                {"success": False, "error": "不支持的格式，仅支持 mp4/mov/mp3/wav 等"},
                status_code=400,
            )

        try:
            save_path, fname = safe_upload_path(file, "media")
            await save_upload_limited(file, save_path, MAX_MEDIA_BYTES)
        except (ValueError, UploadValidationError) as e:
            return JSONResponse({"success": False, "error": str(e) or "非法的文件名"}, status_code=400)

        try:
            svc = ASRService(get_fetcher_config())
            result = await svc.transcribe_file(save_path)
            return JSONResponse(result)
        finally:
            # The transcript is the product; do not retain the uploaded media.
            try:
                os.unlink(save_path)
            except OSError:
                pass
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Transcribe error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/transcribe-url")
async def transcribe_url(request: Request):
    """对标视频链接 -> 下载 -> 转写为文字稿"""
    try:
        from modules.asr_service import ASRService

        data = await parse_json_body(request, TranscribeUrlRequest)
        url = data.get("url", "").strip()
        if not url:
            return JSONResponse({"success": False, "error": "请输入视频链接"}, status_code=400)

        svc = ASRService(get_fetcher_config())
        result = await svc.transcribe_url(url, UPLOAD_DIR)
        return JSONResponse(result)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Transcribe URL error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/import-dataservice")
async def import_dataservice(request: Request):
    """导入蝉妈妈/新榜导出的 CSV/JSON/Excel 爆款文案文件（路径白名单校验）"""
    try:
        from modules.fetcher_adapter import FetcherService

        data = await parse_json_body(request, ImportDataServiceRequest)
        file_path = data.get("file_path", "").strip()
        if not file_path or not os.path.exists(file_path):
            return JSONResponse({"success": False, "error": "文件不存在"}, status_code=400)

        # 安全校验：仅允许数据文件扩展名，防止任意文件读取
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in ALLOWED_DATA_EXTS:
            return JSONResponse(
                {"success": False, "error": f"仅支持 {sorted(ALLOWED_DATA_EXTS)} 格式的数据文件"},
                status_code=400,
            )

        svc = FetcherService(get_fetcher_config())
        result = svc.import_dataservice_file(file_path)
        return JSONResponse(result)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Import dataservice error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.get("/platform-login-guides")
async def platform_login_guides(keyword: str = ""):
    """获取各平台登录引导信息"""
    guides = get_platform_login_guides(keyword)
    return JSONResponse({"success": True, "guides": guides})


# ==================== 视频识别与理解（v2.3 新增） ====================

@router.get("/video-ffmpeg-status")
async def video_ffmpeg_status():
    """检查 ffmpeg 是否可用（视频抽帧依赖）"""
    from modules.video_analyzer import check_ffmpeg_available
    return JSONResponse(check_ffmpeg_available())


@router.post("/analyze-video")
async def analyze_video(
    request: Request,
    file: UploadFile = File(...),
):
    """上传视频文件 -> 抽帧 -> 视觉大模型分析理解

    Form-data 字段：
    - file: 视频文件（mp4/mov/avi等）
    - api_key: 视觉模型 API Key
    - api_base: API 地址（默认 https://api.openai.com/v1）
    - model: 视觉模型名称（默认 gpt-4o）
    - api_protocol: openai / anthropic（默认 openai）
    - max_frames: 抽帧数（默认 8）
    """
    try:
        from modules.video_analyzer import extract_frames, analyze_video_with_vision

        # 从 form-data 读取参数
        form = await request.form()
        api_key = form.get("api_key", "").strip()
        api_base = form.get("api_base", "https://api.openai.com/v1").strip()
        model = form.get("model", "gpt-4o").strip()
        api_protocol = form.get("api_protocol", "openai").strip()
        try:
            max_frames = int(form.get("max_frames", 8))
        except (TypeError, ValueError):
            max_frames = 8
        max_frames = max(2, min(max_frames, 16))

        if not api_key:
            return JSONResponse({"success": False, "error": "请输入视觉模型 API Key"}, status_code=400)

        # 视频扩展白名单校验
        video_ext = os.path.splitext(file.filename or "")[1].lower()
        if video_ext not in ALLOWED_MEDIA_EXTS:
            return JSONResponse(
                {"success": False, "error": f"不支持的视频格式，仅支持 {sorted(ALLOWED_MEDIA_EXTS)}"},
                status_code=400,
            )

        # 保存上传的视频（文件名清洗，防路径穿越）
        try:
            save_path, fname = safe_upload_path(file, "video")
            await save_upload_limited(file, save_path, MAX_MEDIA_BYTES)
        except (ValueError, UploadValidationError) as e:
            return JSONResponse({"success": False, "error": str(e) or "非法的文件名"}, status_code=400)

        frame_dir = None
        try:
            # 抽帧
            frame_dir = tempfile.mkdtemp(prefix="video_frames_")
            try:
                frame_paths = extract_frames(save_path, max_frames=max_frames, output_dir=frame_dir)
            except RuntimeError as e:
                return JSONResponse({"success": False, "error": str(e)}, status_code=400)

            if not frame_paths:
                return JSONResponse({"success": False, "error": "未能从视频中提取关键帧"}, status_code=400)

            # 视觉模型分析
            result = await analyze_video_with_vision(
                frame_paths=frame_paths,
                api_base=api_base,
                api_key=api_key,
                model=model,
                api_protocol=api_protocol,
            )

            result["video_file"] = fname
            result["frames_extracted"] = len(frame_paths)
            return JSONResponse(result)
        finally:
            # 无论成功或异常都清理临时帧目录和上传视频，避免磁盘泄漏
            if frame_dir:
                shutil.rmtree(frame_dir, ignore_errors=True)
            try:
                os.unlink(save_path)
            except OSError:
                pass
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Analyze video error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/analyze-video-url")
async def analyze_video_url(request: Request):
    """视频链接 -> 下载 -> 抽帧 -> 视觉大模型分析理解

    Body: {
        "url": "视频链接",
        "api_key": "视觉模型API Key",
        "api_base": "API地址",
        "model": "模型名称",
        "api_protocol": "openai/anthropic",
        "max_frames": 8
    }
    """
    try:
        from modules.video_analyzer import (
            download_video_from_url, extract_frames, analyze_video_with_vision,
        )

        data = await parse_json_body(request, AnalyzeVideoUrlRequest)
        url = data.get("url", "").strip()
        api_key = data.get("api_key", "").strip()
        api_base = data.get("api_base", "https://api.openai.com/v1").strip()
        model = data.get("model", "gpt-4o").strip()
        api_protocol = data.get("api_protocol", "openai").strip()
        try:
            max_frames = int(data.get("max_frames", 8))
        except (TypeError, ValueError):
            max_frames = 8
        max_frames = max(2, min(max_frames, 16))

        if not url:
            return JSONResponse({"success": False, "error": "请输入视频链接"}, status_code=400)
        if not api_key:
            return JSONResponse({"success": False, "error": "请输入视觉模型 API Key"}, status_code=400)

        # 下载视频
        video_path = await download_video_from_url(url, UPLOAD_DIR)
        if not video_path or not os.path.exists(video_path):
            return JSONResponse(
                {"success": False, "error": "视频下载失败，请检查链接是否可访问，或安装 yt-dlp 支持平台视频下载"},
                status_code=400,
            )

        frame_dir = None
        try:
            # 抽帧
            frame_dir = tempfile.mkdtemp(prefix="video_frames_")
            try:
                frame_paths = extract_frames(video_path, max_frames=max_frames, output_dir=frame_dir)
            except RuntimeError as e:
                return JSONResponse({"success": False, "error": str(e)}, status_code=400)

            if not frame_paths:
                return JSONResponse({"success": False, "error": "未能从视频中提取关键帧"}, status_code=400)

            # 视觉模型分析
            result = await analyze_video_with_vision(
                frame_paths=frame_paths,
                api_base=api_base,
                api_key=api_key,
                model=model,
                api_protocol=api_protocol,
            )

            result["video_url"] = url
            result["frames_extracted"] = len(frame_paths)
            return JSONResponse(result)
        finally:
            if frame_dir:
                shutil.rmtree(frame_dir, ignore_errors=True)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Analyze video URL error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)
