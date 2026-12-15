"""路由共享工具：请求体解析、配置热重载、环境检测"""
import shutil
import importlib.util
import logging

from fastapi import Request, HTTPException
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


async def read_json_body(request: Request) -> dict:
    """读取 JSON 请求体；格式非法或顶层不是对象时抛出 400"""
    try:
        data = await request.json()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"请求体不是合法的 JSON: {str(e)[:120]}")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    return data


async def parse_json_body(request: Request, model: type[BaseModel]) -> dict:
    """Parse and validate a JSON body with a Pydantic model.

    Returns a plain dict (including allowed extra fields) so existing route
    handlers can migrate incrementally without changing their internals.
    """
    data = await read_json_body(request)
    try:
        parsed = model.model_validate(data)
    except ValidationError as e:
        first = e.errors()[0] if e.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", ()))
        message = first.get("msg", "参数校验失败")
        detail = f"参数校验失败: {location} {message}".strip()
        raise HTTPException(status_code=400, detail=detail)
    return parsed.model_dump()


def reload_llm_config():
    """重新加载 LLM 配置并同步到各模块的全局引用"""
    import config
    from config import load_llm_config
    new_cfg = load_llm_config()
    config.LLM_CONFIG = new_cfg
    import modules.image_analyzer as ia
    import modules.copy_generator as cg
    import modules.platform_adapter as pa
    import modules.optimizer as op
    import modules.storyboard as sb
    ia.LLM_CONFIG = new_cfg
    cg.LLM_CONFIG = new_cfg
    pa.LLM_CONFIG = new_cfg
    op.LLM_CONFIG = new_cfg
    sb.LLM_CONFIG = new_cfg
    return new_cfg


def has_tool(name: str) -> bool:
    """检测系统 PATH 中是否存在指定命令行工具"""
    return shutil.which(name) is not None


def has_module(name: str) -> bool:
    """检测 Python 模块是否可导入"""
    return importlib.util.find_spec(name) is not None


def resolve_module_config(data: dict = None, module_id: str = None) -> dict:
    """解析模块级 LLM 配置

    优先级：请求中指定的 module_id 且该模块有自定义配置 > 全局默认配置

    Args:
        data: 请求体字典，可能包含 module_id 字段
        module_id: 调用方模块 ID（m1/m2/m3/m4），当 data 中未指定时使用

    Returns:
        完整的 LLM 配置字典
    """
    from config import get_module_config, load_llm_config
    mid = None
    if data and isinstance(data, dict):
        mid = data.get("module_id")
    if not mid:
        mid = module_id
    if mid:
        try:
            cfg = get_module_config(mid)
            if cfg.get("_source") and cfg["_source"] != "default":
                return cfg
        except Exception:
            pass
    return load_llm_config()
