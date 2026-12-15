"""Module 4: 多平台差异化适配"""
import os
import uuid
import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from config import OUTPUT_DIR, SUPPORTED_PLATFORMS
from modules.platform_adapter import PlatformAdapter
from routers.common import parse_json_body, resolve_module_config
from routers.schemas import AdaptPlatformRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["平台适配"])


@router.post("/adapt-platform")
async def adapt_platform(request: Request):
    """跨平台文案适配"""
    try:
        data = await parse_json_body(request, AdaptPlatformRequest)
        copy_text = data.get("copy_text", "")
        source_platform = data.get("source_platform", "小红书")
        target_platform = data.get("target_platform", "抖音")

        if not copy_text.strip():
            return JSONResponse({"success": False, "error": "请提供需要适配的文案"}, status_code=400)

        for _p in (source_platform, target_platform):
            if _p not in SUPPORTED_PLATFORMS:
                return JSONResponse(
                    {"success": False, "error": f"不支持的平台: {_p}，支持: {SUPPORTED_PLATFORMS}"},
                    status_code=400,
                )

        cfg = resolve_module_config(data, "m4")
        adapted = await PlatformAdapter.adapt_for_platform(
            copy_text=copy_text,
            source_platform=source_platform,
            target_platform=target_platform,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )

        output_file = os.path.join(OUTPUT_DIR, f"adapt_{uuid.uuid4().hex[:8]}.txt")
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"源平台: {source_platform}\n")
            f.write(f"目标平台: {target_platform}\n")
            f.write(f"生成时间: {datetime.now().isoformat()}\n")
            f.write("-" * 50 + "\n\n")
            f.write(adapted)

        return JSONResponse({"success": True, "copy_text": adapted, "output_file": output_file})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Platform adaptation error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)
