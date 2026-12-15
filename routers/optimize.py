"""Module 3: 文案优化 + AI 分镜生成"""
import os
import json
import uuid
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from config import OUTPUT_DIR
from modules.optimizer import CopyOptimizer
from modules.storyboard import StoryboardGenerator
from routers.common import parse_json_body, resolve_module_config
from routers.schemas import OptimizeCopyRequest, StoryboardRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["优化分镜"])


@router.post("/optimize-copy")
async def optimize_copy(request: Request):
    """自有文案智能优化"""
    try:
        data = await parse_json_body(request, OptimizeCopyRequest)
        original_copy = data.get("original_copy", "")
        product_info = data.get("product_info", {})
        if not original_copy.strip():
            return JSONResponse({"success": False, "error": "请提供需要优化的文案"}, status_code=400)

        cfg = resolve_module_config(data, "m3")
        result = await CopyOptimizer.optimize(
            original_copy, product_info,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )
        return JSONResponse({"success": True, "result": result})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Copy optimization error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/generate-storyboard")
async def generate_storyboard(request: Request):
    """生成分镜脚本"""
    try:
        data = await parse_json_body(request, StoryboardRequest)
        copy_text = data.get("copy_text", "")
        product_info = data.get("product_info", {})
        platform = data.get("platform", "抖音")
        shot_count = data.get("shot_count", 8)

        if not copy_text.strip():
            return JSONResponse({"success": False, "error": "请提供文案内容"}, status_code=400)
        if not isinstance(shot_count, int) or isinstance(shot_count, bool) or not (1 <= shot_count <= 20):
            return JSONResponse({"success": False, "error": "shot_count 需为 1~20 的整数"}, status_code=400)

        cfg = resolve_module_config(data, "m3")
        storyboard = await StoryboardGenerator.generate(
            copy_text=copy_text,
            product_info=product_info,
            platform=platform,
            shot_count=shot_count,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )

        formatted = StoryboardGenerator.format_storyboard_for_display(storyboard)

        output_file = os.path.join(OUTPUT_DIR, f"storyboard_{uuid.uuid4().hex[:8]}.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(storyboard, f, ensure_ascii=False, indent=2)

        formatted_file = os.path.join(OUTPUT_DIR, f"storyboard_{uuid.uuid4().hex[:8]}.txt")
        with open(formatted_file, "w", encoding="utf-8") as f:
            f.write(formatted)

        return JSONResponse({
            "success": True,
            "storyboard": storyboard,
            "formatted": formatted,
            "output_file": output_file,
        })
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Storyboard error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)
