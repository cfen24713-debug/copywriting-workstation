"""Module 2: 对标文案改写 + 关键词搜索"""
import os
import json
import uuid
import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from config import OUTPUT_DIR, get_fetcher_config
from modules.copy_generator import CopyGenerator
from modules.platform_adapter import PlatformAdapter
from prompts.de_ai import DE_AI_RULES
from routers.common import parse_json_body, resolve_module_config
from routers.schemas import AnalyzeReferenceRequest, RewriteCopyRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["对标改写"])


@router.post("/analyze-reference")
async def analyze_reference(request: Request):
    """深度拆解对标热门文案"""
    try:
        data = await parse_json_body(request, AnalyzeReferenceRequest)
        reference_text = data.get("reference_text", "")
        if not reference_text.strip():
            return JSONResponse({"success": False, "error": "请提供对标文案内容"}, status_code=400)

        cfg = resolve_module_config(data, "m2")
        analysis = await PlatformAdapter.analyze_reference(
            reference_text,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )
        return JSONResponse({"success": True, "analysis": analysis})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Reference analysis error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/rewrite-copy")
async def rewrite_copy(request: Request):
    """对标文案适配改写"""
    try:
        data = await parse_json_body(request, RewriteCopyRequest)
        reference_text = data.get("reference_text", "")
        reference_analysis = data.get("reference_analysis", "")
        viral_formula = data.get("viral_formula", "")
        product_brief = data.get("product_brief", {})
        platform = data.get("platform", "小红书")

        if not reference_text.strip():
            return JSONResponse({"success": False, "error": "请提供对标文案"}, status_code=400)

        cfg = resolve_module_config(data, "m2")
        rewrite = await CopyGenerator.rewrite_from_reference(
            reference_text=reference_text,
            reference_analysis=json.dumps(reference_analysis, ensure_ascii=False),
            viral_formula=viral_formula,
            product_brief=product_brief,
            platform=platform,
            de_ai_rules=DE_AI_RULES,
            api_base=cfg.get("api_base"),
            api_key=cfg.get("api_key"),
            api_protocol=cfg.get("api_protocol"),
            api_auth_header=cfg.get("api_auth_header", ""),
        )

        output_file = os.path.join(OUTPUT_DIR, f"rewrite_{uuid.uuid4().hex[:8]}.txt")
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"平台: {platform}\n")
            f.write(f"生成时间: {datetime.now().isoformat()}\n")
            f.write("-" * 50 + "\n\n")
            f.write(rewrite)

        return JSONResponse({"success": True, "copy_text": rewrite, "output_file": output_file})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Rewrite error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


# 预留 API：v2.3 前端搜索入口已移除，端点保留供未来"一键流水线"复用，前端暂无调用
@router.get("/search-reference")
async def search_reference(keyword: str, platform: str = "小红书"):
    """按关键词和平台搜索热门对标文案（Tavily / SearXNG / DuckDuckGo 多适配器）"""
    from modules.search_service import SearchService, fallback_results

    keyword = keyword.strip()
    if not keyword or len(keyword) < 2:
        return JSONResponse({"success": False, "error": "关键词至少2个字"}, status_code=400)

    try:
        svc = SearchService(get_fetcher_config())
        items = await svc.search_multi_platform(keyword, platform, per_query=5)

        results = []
        for r in items:
            results.append({
                "title": r.title,
                "snippet": r.snippet,
                "url": r.url,
                "source": r.source,
                "search_query": f'{platform} "{keyword}" 热门文案',
                "platform": platform,
            })

        note = ""
        if not results:
            results = fallback_results(keyword, platform)
            note = "未搜索到结果，显示示例文案。建议配置 Tavily API Key 或自托管 SearXNG 提升搜索质量"

        return JSONResponse({
            "success": True, "keyword": keyword, "platform": platform,
            "results": results, "total": len(results), "note": note,
        })
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Search failed: {e}")
        return JSONResponse({
            "success": True, "keyword": keyword, "platform": platform,
            "results": fallback_results(keyword, platform), "total": 1,
            "note": f"搜索服务异常，已降级为示例结果: {str(e)[:100]}",
        })
