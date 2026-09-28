# -*- coding: utf-8 -*-
"""
模块人设 / 系统提示词 / 技能（Skill）管理器（v2.4 新增）
--------------------------------------------------------------------
- 每个业务模块（M1~M4）下分若干"槽位"（环节），每个槽位可自定义系统提示词，
  留空则回退到内置默认人设。
- 技能（Skill）按【模块】绑定：手动编写或上传 .txt/.md 文本，运行时追加到
  该模块所有 LLM 调用的系统提示词之后，只对绑定模块生效。
- 配置持久化在 llm_config.json 同目录的 prompt_config.json（兼容桌面 AppData 模式）。

存储结构：
{
  "m1": {
    "slots": {"original": {"system_prompt": ""}, "vision": {...}, "integrate": {...}},
    "skills": [{"name": "技能名", "content": "技能正文", "created": "ISO时间"}]
  }, ...
}
"""
import os
import json
import logging
from copy import deepcopy
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


def _config_path() -> str:
    """与 llm_config.json 同目录，兼容桌面模式环境变量"""
    try:
        from config import CONFIG_FILE
        base_dir = os.path.dirname(CONFIG_FILE)
    except Exception:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, "prompt_config.json")


# ==================== 槽位注册表：模块 -> 环节槽位 -> 元信息 ====================
# default_system 为内置人设，用户清空自定义后回退到它
SLOT_REGISTRY: Dict[str, Dict[str, Dict[str, str]]] = {
    "m1": {
        "original": {
            "label": "原创文案",
            "default_system": "你是一位拥有10年实战经验的新媒体文案创作总监。你写的文案不是\"产品说明书\"，而是\"情绪触发器\"——每个字都在为目标人群的心理痛点服务。你的文字像普通人写的，不像AI生成的。你深谙AIDA模型、PAS框架和4U法则，但从不机械套用——你把它们融进了每一句话的节奏里。",
        },
        "vision": {
            "label": "图片识别",
            "default_system": "",  # 视觉识别无独立 system，自定义内容/技能会拼到视觉任务前
        },
        "integrate": {
            "label": "信息整合",
            "default_system": "你是一位拥有15年消费品行业经验的产品文案策略总监。输出严格 JSON 格式。你的分析必须基于消费心理学，每个结论都要有'为什么'。",
        },
    },
    "m2": {
        "analyze": {
            "label": "对标拆解",
            "default_system": "你是一位新媒体爆款文案逆向工程师，专门拆解月销千万级带货文案的底层逻辑。你不是看人家怎么写，而是看人家为什么能火。输出 JSON 格式。",
        },
        "rewrite": {
            "label": "对标改写",
            "default_system": "你是一位拥有10年实战经验的新媒体文案创作总监。你写的文案不是\"产品说明书\"，而是\"情绪触发器\"——每个字都在为目标人群的心理痛点服务。你的文字像普通人写的，不像AI生成的。你深谙AIDA模型、PAS框架和4U法则，但从不机械套用——你把它们融进了每一句话的节奏里。",
        },
    },
    "m3": {
        "optimize": {
            "label": "文案优化",
            "default_system": "你是一位文案诊断医生，拥有10年新媒体文案优化经验。你的方法论不是改改措辞，而是先诊断再开方——先给文案做5维体检，再逐项优化。全程口语化，像真人写的。",
        },
        "storyboard": {
            "label": "分镜脚本",
            "default_system": "你是一位拥有10年经验的短视频导演兼分镜师，曾执导300+条商业短视频。你的分镜脚本不是画面描述，而是可执行的拍摄指令——告诉摄影师怎么拍、剪辑师怎么剪。严格输出JSON格式。",
        },
    },
    "m4": {
        "adapt": {
            "label": "多平台适配",
            "default_system": "",  # 适配人设写在任务 prompt 内，技能追加到任务前
        },
    },
}

MODULE_LABELS = {"m1": "M1 图文整合", "m2": "M2 对标改写", "m3": "M3 优化分镜", "m4": "M4 多平台适配"}

VALID_MODULES = set(SLOT_REGISTRY.keys())


def _normalized_store() -> dict:
    """读取并补齐存储，保证每个模块/槽位结构完整"""
    store: dict = {}
    path = _config_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                store = json.load(f)
            if not isinstance(store, dict):
                store = {}
        except Exception as e:
            logger.warning(f"读取 prompt_config 失败，使用空配置: {e}")
            store = {}

    for mid, slots in SLOT_REGISTRY.items():
        state = store.get(mid)
        if not isinstance(state, dict):
            state = {}
        # 槽位补齐
        slot_state = state.get("slots")
        if not isinstance(slot_state, dict):
            slot_state = {}
        for slot in slots:
            if not isinstance(slot_state.get(slot), dict):
                slot_state[slot] = {"system_prompt": ""}
            slot_state[slot].setdefault("system_prompt", "")
        state["slots"] = slot_state
        # 技能补齐
        skills = state.get("skills", [])
        state["skills"] = [s for s in skills if isinstance(s, dict) and s.get("name")]
        store[mid] = state
    return store


def _write_store(store: dict) -> bool:
    try:
        path = _config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error(f"写入 prompt_config 失败: {e}")
        return False


def load_prompt_config() -> dict:
    """返回完整配置（含内置默认，供前端回显与编辑）"""
    store = _normalized_store()
    result = {}
    for mid, slots in SLOT_REGISTRY.items():
        state = store[mid]
        result[mid] = {
            "module_label": MODULE_LABELS[mid],
            "slots": {
                slot: {
                    "label": meta["label"],
                    "default_system": meta["default_system"],
                    "system_prompt": state["slots"].get(slot, {}).get("system_prompt", ""),
                }
                for slot, meta in slots.items()
            },
            "skills": state["skills"],
        }
    return result


def save_slot_system_prompt(module_id: str, slot: str, system_prompt: str) -> bool:
    """保存某模块某槽位的自定义系统提示词（空字符串=回退默认）"""
    if module_id not in SLOT_REGISTRY or slot not in SLOT_REGISTRY[module_id]:
        return False
    store = _normalized_store()
    store[module_id]["slots"][slot] = {"system_prompt": (system_prompt or "").strip()}
    return _write_store(store)


def add_skill(module_id: str, name: str, content: str) -> dict:
    """为模块新增/覆盖一个技能（同名覆盖）"""
    if module_id not in SLOT_REGISTRY:
        raise ValueError(f"无效模块: {module_id}")
    name = (name or "").strip()
    content = (content or "").strip()
    if not name:
        raise ValueError("技能名称不能为空")
    if not content:
        raise ValueError("技能内容不能为空")
    store = _normalized_store()
    skills = store[module_id]["skills"]
    # 同名覆盖
    skills = [s for s in skills if s.get("name") != name]
    entry = {"name": name, "content": content, "created": datetime.now().isoformat(timespec="seconds")}
    skills.append(entry)
    store[module_id]["skills"] = skills
    if not _write_store(store):
        raise RuntimeError("技能保存失败")
    return entry


def remove_skill(module_id: str, name: str) -> bool:
    if module_id not in SLOT_REGISTRY:
        return False
    store = _normalized_store()
    before = len(store[module_id]["skills"])
    store[module_id]["skills"] = [s for s in store[module_id]["skills"] if s.get("name") != name]
    if len(store[module_id]["skills"]) == before:
        return False
    return _write_store(store)


def reset_module(module_id: str) -> bool:
    """清空某模块全部自定义提示词与技能，恢复内置默认"""
    if module_id not in SLOT_REGISTRY:
        return False
    store = _normalized_store()
    store[module_id] = {
        "slots": {slot: {"system_prompt": ""} for slot in SLOT_REGISTRY[module_id]},
        "skills": [],
    }
    return _write_store(store)


# ==================== 运行时拼装（供各业务模块调用） ====================

def _skill_addendum(module_id: str) -> str:
    """把模块绑定的技能拼成追加文本"""
    store = _normalized_store()
    skills = store.get(module_id, {}).get("skills", [])
    if not skills:
        return ""
    blocks = []
    for s in skills:
        blocks.append(f"【技能：{s.get('name','')}】\n{s.get('content','')}")
    if not blocks:
        return ""
    return "\n\n【附加技能要求 - 必须在本次任务中遵循】\n" + "\n\n".join(blocks)


def get_system_prompt(module_id: str, slot: str, default: Optional[str] = None) -> str:
    """获取某槽位最终生效的系统提示词 = 自定义(或默认) + 模块技能追加。

    Args:
        module_id: m1/m2/m3/m4
        slot: 槽位 key（见 SLOT_REGISTRY）
        default: 调用方当前使用的内置人设；优先用它，缺省用注册表默认
    """
    meta = SLOT_REGISTRY.get(module_id, {}).get(slot, {})
    fallback = default if default is not None else meta.get("default_system", "")
    store = _normalized_store()
    custom = store.get(module_id, {}).get("slots", {}).get(slot, {}).get("system_prompt", "")
    base = custom.strip() if custom and custom.strip() else (fallback or "")
    addendum = _skill_addendum(module_id)
    if base and addendum:
        return base + addendum
    return base or addendum


def get_skill_addendum(module_id: str) -> str:
    """仅获取技能追加文本（用于没有独立 system、人设写在任务里的环节，如视觉识别/平台适配）"""
    return _skill_addendum(module_id)
