"""系统 API：配置管理、多 Profile、连接测试、性能基准、输出文件列表"""
import os
import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from config import (
    OUTPUT_DIR, LLM_CONFIG, LLM_DEFAULTS,
    load_llm_config, save_llm_config,
    list_profiles, get_active_profile_name, switch_profile, delete_profile,
    SUPPORTED_PLATFORMS, PLATFORM_FEATURES, PRODUCT_DIMENSIONS,
    APP_VERSION, get_fetcher_config,
    get_module_config, save_module_config, list_module_configs, MODULE_IDS,
)
from modules.llm_client import LLMClient
from modules import prompt_manager
from routers.common import parse_json_body, reload_llm_config, has_tool, has_module
from routers.schemas import LlmConfigRequest, ModelHistoryRequest, ModuleConfigRequest, PromptSkillRequest, PromptSlotRequest, SwitchProfileRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["系统管理"])

_CONFIG_FIELDS = ["api_base", "api_protocol", "api_auth_header",
                  "model", "vision_model", "temperature", "max_tokens"]


@router.get("/config")
async def get_config():
    """获取当前配置状态（前端初始化用）"""
    cfg = load_llm_config()
    fc = get_fetcher_config()
    return JSONResponse({
        "api_configured": bool(cfg.get("api_key")),
        "model": cfg["model"],
        "version": APP_VERSION,
        "platforms": {
            p: {
                "tone": PLATFORM_FEATURES[p]["tone"],
                "style": PLATFORM_FEATURES[p]["style"],
                "structure": PLATFORM_FEATURES[p]["structure"],
            }
            for p in SUPPORTED_PLATFORMS
        },
        "dimensions": PRODUCT_DIMENSIONS,
        "fetcher": {
            "search_provider": fc.get("search_provider"),
            "autoglm": has_tool("autoglm"),
            "mediacrawler": bool(fc.get("mediacrawler_base_url")),
            "whisper": has_module("faster_whisper"),
            "yt_dlp": has_tool("yt-dlp"),
            "tingwu": bool(fc.get("tingwu_api_key")),
        },
    })


@router.get("/llm-config")
async def get_llm_config():
    """读取当前 LLM 配置（脱敏显示 API Key）"""
    cfg = load_llm_config()
    display = dict(cfg)
    key = cfg.get("api_key", "")
    if key:
        display["api_key"] = key[:4] + "****" + key[-4:] if len(key) > 8 else "****"
    else:
        display["api_key"] = ""
    display["has_env_key"] = bool(os.getenv("LLM_API_KEY"))
    return JSONResponse({
        "success": True,
        "config": display,
        "defaults": LLM_DEFAULTS,
        "profile_name": get_active_profile_name(),
        "profiles": list_profiles(),
    })


@router.post("/llm-config")
async def save_llm_config_api(request: Request):
    """保存 LLM 配置并重新加载"""
    try:
        data = await parse_json_body(request, LlmConfigRequest)
        updates = {}
        for field in _CONFIG_FIELDS:
            if field in data and data[field] is not None:
                updates[field] = data[field]
        if data.get("api_key") and data["api_key"].strip() != "****":
            updates["api_key"] = data["api_key"].strip()
        if not updates:
            return JSONResponse({"success": False, "error": "没有需要保存的配置"}, status_code=400)

        ok = save_llm_config(updates)
        if not ok:
            return JSONResponse({"success": False, "error": "配置保存失败"}, status_code=500)

        new_config = reload_llm_config()
        LLMClient.record_history({
            "time": datetime.now().isoformat(),
            "profile": get_active_profile_name(),
            "action": "save",
            "model": new_config.get("model", ""),
            "vision_model": new_config.get("vision_model", ""),
            "api_base": new_config.get("api_base", "")[:60],
        })
        logger.info(
            f"LLM config updated: model={new_config['model']}, "
            f"api_key={'***' if new_config.get('api_key') else 'not set'}"
        )
        return JSONResponse({
            "success": True,
            "message": "配置已保存并生效",
            "configured": bool(new_config.get("api_key")),
        })
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Save LLM config error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.get("/llm-profiles")
async def list_llm_profiles():
    """列出所有配置"""
    return JSONResponse({
        "success": True,
        "profiles": list_profiles(),
        "active": get_active_profile_name(),
    })


@router.post("/llm-config/save-as")
async def save_as_profile(request: Request):
    """另存为新配置"""
    try:
        data = await parse_json_body(request, LlmConfigRequest)
        profile_name = data.get("profile_name", "").strip()
        if not profile_name:
            return JSONResponse({"success": False, "error": "请输入配置名称"}, status_code=400)

        updates = {}
        for field in _CONFIG_FIELDS:
            if field in data and data[field] is not None:
                updates[field] = data[field]
        if data.get("api_key") and data["api_key"].strip() != "****":
            updates["api_key"] = data["api_key"].strip()

        ok = save_llm_config(updates, profile_name=profile_name)
        if not ok:
            return JSONResponse({"success": False, "error": "保存失败"}, status_code=500)

        reload_llm_config()
        return JSONResponse({"success": True, "message": f"已保存为「{profile_name}」"})
    except HTTPException:
        raise
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/llm-config/switch")
async def switch_active_profile(request: Request):
    """切换配置"""
    try:
        data = await parse_json_body(request, SwitchProfileRequest)
        name = data.get("profile_name", "").strip()
        if not name:
            return JSONResponse({"success": False, "error": "请指定配置名称"}, status_code=400)

        ok = switch_profile(name)
        if not ok:
            return JSONResponse({"success": False, "error": f"配置「{name}」不存在"}, status_code=404)

        reload_llm_config()
        return JSONResponse({"success": True, "message": f"已切换到「{name}」"})
    except HTTPException:
        raise
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.delete("/llm-config/profiles/{profile_name}")
async def remove_profile(profile_name: str):
    """删除配置"""
    ok = delete_profile(profile_name)
    if not ok:
        return JSONResponse(
            {"success": False, "error": "无法删除（可能是当前激活的配置或仅剩一个）"},
            status_code=400,
        )
    reload_llm_config()
    return JSONResponse({"success": True, "message": f"已删除「{profile_name}」"})


@router.get("/llm-test")
async def test_llm():
    """测试【已保存】的 LLM API 连接（GET，向后兼容）"""
    cfg = load_llm_config()
    return await _run_llm_test(cfg)


@router.post("/llm-test")
async def test_llm_with_params(request: Request):
    """测试设置弹窗【当前界面输入】的配置，无需先保存即可验证。

    Body 任一字段缺省时回退到已保存配置，保证只填部分也能测。
    """
    try:
        saved = load_llm_config()
        try:
            body = await parse_json_body(request, LlmConfigRequest)
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        cfg = dict(saved)
        for field in ("api_base", "api_key", "api_protocol", "api_auth_header", "model"):
            val = body.get(field)
            if val is not None and str(val).strip() != "":
                # 脱敏占位符视为未修改，回退已保存值
                if field == "api_key" and "****" in str(val):
                    continue
                cfg[field] = val
        return await _run_llm_test(cfg)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"LLM test(params) error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


async def _run_llm_test(cfg: dict):
    """实际执行连接测试，统一成功/失败返回结构"""
    api_base = cfg.get("api_base", "")
    api_key = cfg.get("api_key", "")
    api_protocol = cfg.get("api_protocol", "openai")
    model = cfg.get("model", "gpt-4o")

    if not api_base:
        return JSONResponse({"success": False, "error": "请先填写 API 地址", "stage": "no_base"}, status_code=400)
    if not api_key:
        return JSONResponse({"success": False, "error": "请先配置 API Key", "stage": "no_key"}, status_code=400)

    result = await LLMClient.test_connection(
        api_base=api_base, api_key=api_key,
        api_protocol=api_protocol, model=model,
        api_auth_header=cfg.get("api_auth_header", ""),
    )
    return JSONResponse(result)


@router.get("/llm-perf")
async def llm_perf():
    """获取 LLM 调用性能基准数据"""
    stats = {}
    for key, times in LLMClient.perf_stats.items():
        if times:
            sorted_times = sorted(times)
            stats[key] = {
                "count": len(times),
                "avg": round(sum(times) / len(times), 2),
                "min": round(min(times), 2),
                "max": round(max(times), 2),
                "p50": round(sorted_times[len(sorted_times) // 2], 2),
                "p95": round(sorted_times[int(len(sorted_times) * 0.95)], 2)
                if len(sorted_times) > 5 else round(max(times), 2),
            }
    return JSONResponse({"success": True, "stats": stats})


@router.get("/model-history")
async def get_model_history():
    """获取模型变更历史"""
    return JSONResponse({
        "success": True,
        "history": LLMClient.model_history[-50:],
        "current_profile": get_active_profile_name(),
        "current_model": LLM_CONFIG.get("model", ""),
    })


@router.post("/model-history")
async def record_model_change(request: Request):
    """记录模型变更"""
    try:
        data = await parse_json_body(request, ModelHistoryRequest)
        entry = {
            "time": datetime.now().isoformat(),
            "profile": get_active_profile_name(),
            "action": data.get("action", "update"),
            "changed_fields": data.get("changed_fields", {}),
            "previous": data.get("previous", {}),
        }
        LLMClient.record_history(entry)
        return JSONResponse({"success": True})
    except HTTPException:
        raise
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)})


@router.get("/outputs")
async def list_outputs():
    """列出已生成的输出文件（按修改时间倒序）"""
    outputs = []
    if os.path.exists(OUTPUT_DIR):
        files = sorted(
            os.listdir(OUTPUT_DIR),
            key=lambda f: os.path.getmtime(os.path.join(OUTPUT_DIR, f)),
            reverse=True,
        )
        for f in files:
            filepath = os.path.join(OUTPUT_DIR, f)
            if os.path.isfile(filepath):
                outputs.append({
                    "filename": f,
                    "size": os.path.getsize(filepath),
                    "modified": datetime.fromtimestamp(os.path.getmtime(filepath)).isoformat(),
                })
    return JSONResponse({"outputs": outputs[:50]})


# ==================== 模块级 LLM 配置（v2.3 新增） ====================

@router.get("/module-configs")
async def list_module_configs_api():
    """列出所有模块的 LLM 配置摘要"""
    return JSONResponse({
        "success": True,
        "modules": list_module_configs(),
        "profiles": list_profiles(),
    })


@router.get("/module-configs/{module_id}")
async def get_module_config_api(module_id: str):
    """获取指定模块的有效 LLM 配置"""
    if module_id not in MODULE_IDS:
        return JSONResponse({"success": False, "error": f"无效模块 ID: {module_id}"}, status_code=400)
    cfg = get_module_config(module_id)
    display = dict(cfg)
    key = cfg.get("api_key", "")
    if key:
        display["api_key"] = key[:4] + "****" + key[-4:] if len(key) > 8 else "****"
    return JSONResponse({"success": True, "module_id": module_id, "config": display})


@router.post("/module-configs/{module_id}")
async def save_module_config_api(module_id: str, request: Request):
    """保存指定模块的 LLM 配置

    Body: {"mode": "default"|"profile"|"custom", "profile": "配置名", "custom": {...}}
    """
    if module_id not in MODULE_IDS:
        return JSONResponse({"success": False, "error": f"无效模块 ID: {module_id}"}, status_code=400)
    try:
        data = await parse_json_body(request, ModuleConfigRequest)
        mode = data.get("mode", "default")
        if mode not in ("default", "profile", "custom"):
            return JSONResponse({"success": False, "error": "mode 必须是 default/profile/custom"}, status_code=400)
        ok = save_module_config(module_id, data)
        if not ok:
            return JSONResponse({"success": False, "error": "保存失败"}, status_code=500)
        return JSONResponse({"success": True, "message": f"模块 {module_id} 配置已保存", "mode": mode})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Save module config error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)

# ==================== 模块人设 / 系统提示词 / 技能 ====================

@router.get("/prompt-config")
async def get_prompt_config():
    """获取全部模块的人设/系统提示词/技能配置（含内置默认用于回显）"""
    return {"success": True, "config": prompt_manager.load_prompt_config()}


@router.put("/prompt-config/{module_id}")
async def save_prompt_slot(module_id: str, request: Request):
    """保存某模块某槽位的自定义系统提示词。Body: {"slot","system_prompt"}"""
    try:
        data = await parse_json_body(request, PromptSlotRequest)
        slot = data.get("slot", "")
        system_prompt = data.get("system_prompt", "")
        if module_id not in prompt_manager.SLOT_REGISTRY:
            return JSONResponse({"success": False, "error": f"无效模块: {module_id}"}, status_code=400)
        if slot not in prompt_manager.SLOT_REGISTRY[module_id]:
            return JSONResponse({"success": False, "error": f"无效槽位: {slot}"}, status_code=400)
        ok = prompt_manager.save_slot_system_prompt(module_id, slot, system_prompt)
        return {"success": ok}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"save prompt slot error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.post("/prompt-config/{module_id}/skills")
async def add_module_skill(module_id: str, request: Request):
    """为模块新增/更新一个技能。Body: {"name","content"}（同名覆盖）"""
    try:
        data = await parse_json_body(request, PromptSkillRequest)
        entry = prompt_manager.add_skill(module_id, data.get("name", ""), data.get("content", ""))
        return {"success": True, "skill": entry}
    except (ValueError, RuntimeError) as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=400)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"add skill error: {e}")
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@router.delete("/prompt-config/{module_id}/skills/{skill_name}")
async def delete_module_skill(module_id: str, skill_name: str):
    """删除模块下指定名称的技能"""
    from urllib.parse import unquote
    ok = prompt_manager.remove_skill(module_id, unquote(skill_name))
    return {"success": ok}


@router.post("/prompt-config/{module_id}/reset")
async def reset_module_prompt(module_id: str):
    """清空模块自定义提示词与技能，恢复内置默认"""
    ok = prompt_manager.reset_module(module_id)
    if not ok:
        return JSONResponse({"success": False, "error": f"无效模块: {module_id}"}, status_code=400)
    return {"success": True}
