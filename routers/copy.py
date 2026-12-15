"""Module 1: 图文智能整合 + 批量生成"""
import os
import uuid
import asyncio
import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse

from config import UPLOAD_DIR, OUTPUT_DIR, SUPPORTED_PLATFORMS, load_llm_config, get_fetcher_config
from modules.image_analyzer import ImageAnalyzer, InfoIntegrator
from modules.copy_generator import CopyGenerator
from prompts import get_platform_prompt
from prompts.de_ai import DE_AI_RULES
from modules.security import UploadValidationError, save_upload_limited
from routers.common import parse_json_body, resolve_module_config
from routers.schemas import BatchGenerateRequest, GenerateCopyRequest, IntegrateInfoRequest, ProductSearchRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["文案生成"])

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
MAX_IMAGE_BYTES = int(os.environ.get("CW_MAX_IMAGE_MB", "20")) * 1024 * 1024


@router.post("/analyze-image")
async def analyze_image(file: UploadFile = File(...), user_hint: str = Form(None)):
    """上传产品图片并进行视觉分析"""
    try:
        ext = os.path.splitext(file.filename or "")[1].lower() or ".jpg"
        if ext not in ALLOWED_IMAGE_EXTS:
            return JSONResponse(
                {"success": False, "error": "不支持的图片格式，仅支持 jpg/jpeg/png/webp/gif/bmp"},
                status_code=400,
            )
        filename = f"{uuid.uuid4().hex}{ext}"
        filepath = os.path.join(UPLOAD_DIR, filename)
        try:
            await save_upload_limited(file, filepath, MAX_IMAGE_BYTES)
        except UploadValidationError as e:
            return JSONResponse({"success": False, "error": str(e)}, status_code=400)

        cfg = load_llm_config()
        result = await ImageAnalyzer.analyze_image(
            filepath,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
            vision_model=cfg.get("vision_model"),
            user_hint=user_hint,
        )
        return JSONResponse({"success": True, "filename": filename, "filepath": filepath, "analysis": result})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Image analysis error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/product-search")
async def product_search(request: Request):
    """M1 识别前的产品资料联网检索（用户未填产品信息时，用于辅助校正视觉识别）"""
    try:
        data = await parse_json_body(request, ProductSearchRequest)
        keyword = (data.get("keyword") or "").strip()
        if len(keyword) < 2:
            return JSONResponse({"success": False, "error": "请输入至少 2 个字的产品关键词"}, status_code=400)
        from modules.search_service import SearchService
        svc = SearchService(get_fetcher_config())
        items = await svc.search(keyword, count=8)
        results = [{"title": r.title, "snippet": r.snippet, "url": r.url, "source": r.source} for r in items]
        return JSONResponse({
            "success": True, "keyword": keyword, "results": results,
            "note": "" if results else "未检索到相关资料，将直接进行图片识别",
        })
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"product search error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/integrate-info")
async def integrate_info(request: Request):
    """整合图片分析结果与产品信息"""
    try:
        data = await parse_json_body(request, IntegrateInfoRequest)
        visual_info = data.get("visual_info", "")
        dimensions = data.get("dimensions", {})
        if not visual_info.strip() and not dimensions:
            return JSONResponse(
                {"success": False, "error": "请提供视觉信息（visual_info）或产品信息（dimensions）"},
                status_code=400,
            )
        cfg = resolve_module_config(data, "m1")
        result = await InfoIntegrator.integrate(
            visual_info, dimensions,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )
        return JSONResponse({"success": True, "integration": result})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Info integration error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/generate-copy")
async def generate_copy(request: Request):
    """生成原创产品文案"""
    try:
        data = await parse_json_body(request, GenerateCopyRequest)
        product_brief = data.get("product_brief", {})
        platform = data.get("platform", "小红书")
        copy_type = data.get("copy_type", "种草文案")

        if platform not in SUPPORTED_PLATFORMS:
            return JSONResponse(
                {"success": False, "error": f"不支持的平台: {platform}，支持: {SUPPORTED_PLATFORMS}"},
                status_code=400,
            )

        if not product_brief:
            return JSONResponse(
                {"success": False, "error": "请先填写产品信息（product_brief 不能为空）"},
                status_code=400,
            )

        platform_config = get_platform_prompt(platform)
        cfg = resolve_module_config(data, "m1")
        copy_text = await CopyGenerator.generate_original(
            product_brief=product_brief,
            platform=platform,
            de_ai_rules=DE_AI_RULES,
            platform_instruction=platform_config["system_prompt"],
            user_template=platform_config.get("user_template", ""),
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )

        output_file = os.path.join(OUTPUT_DIR, f"copy_{uuid.uuid4().hex[:8]}.txt")
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"平台: {platform}\n")
            f.write(f"类型: {copy_type}\n")
            f.write(f"生成时间: {datetime.now().isoformat()}\n")
            f.write("-" * 50 + "\n\n")
            f.write(copy_text)

        return JSONResponse({"success": True, "copy_text": copy_text, "output_file": output_file})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Copy generation error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/batch-generate-v2")
async def batch_generate_v2(request: Request):
    """批量生成 v2：并行调用，多平台同时生成文案"""
    try:
        data = await parse_json_body(request, BatchGenerateRequest)
        product_brief = data.get("product_brief", {})
        platforms = data.get("platforms", ["小红书", "抖音", "视频号", "快手"])
        if not platforms:
            return JSONResponse(
                {"success": False, "error": "请至少选择一个平台（platforms 不能为空）"},
                status_code=400,
            )

        if not product_brief:
            return JSONResponse(
                {"success": False, "error": "请先填写产品信息（product_brief 不能为空）"},
                status_code=400,
            )

        cfg = resolve_module_config(data, "m1")

        async def generate_for_platform(platform: str):
            try:
                platform_config = get_platform_prompt(platform)
                copy_text = await CopyGenerator.generate_original(
                    product_brief=product_brief,
                    platform=platform,
                    de_ai_rules=DE_AI_RULES,
                    platform_instruction=platform_config["system_prompt"],
                    user_template=platform_config.get("user_template", ""),
                    api_base=cfg.get("api_base"),
                    api_key=cfg.get("api_key"),
                    api_protocol=cfg.get("api_protocol"),
                    api_auth_header=cfg.get("api_auth_header", ""),
                )
                return (platform, copy_text, None)
            except Exception as e:
                return (platform, None, str(e))

        tasks = [generate_for_platform(p) for p in platforms]
        task_results = await asyncio.gather(*tasks)

        results, errors = {}, {}
        for platform, copy_text, error in task_results:
            if error:
                errors[platform] = error
                results[platform] = f"[生成失败] {error}"
            else:
                results[platform] = copy_text

        return JSONResponse({"success": True, "results": results, "errors": errors if errors else None})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Batch generate v2 error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)
