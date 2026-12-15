"""
全场景智能产品文案创作工作流 - 配置文件
支持多套 API 配置记忆与切换
支持桌面模式（AppData 数据目录）
"""
import os
import logging
import threading
from functools import wraps
from pathlib import Path

from modules.atomic_json import read_json_with_backup, write_json_atomically

logger = logging.getLogger(__name__)

# ==================== 版本信息（单点维护，所有模块从此导入） ====================
APP_NAME = "智能文案工作台"
APP_VERSION = "1.0.0"

# ==================== 路径配置（兼容桌面模式） ====================
# 桌面模式下，环境变量 CW_CONFIG_FILE / CW_UPLOAD_DIR / CW_OUTPUT_DIR 由 desktop_main.py 设置
# 普通模式下，使用项目目录下的相对路径

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 数据目录：优先使用环境变量（桌面模式），否则使用项目目录
_APP_DATA_DIR = Path(os.environ.get('APPDATA', Path.home() / 'AppData' / 'Roaming')) / 'CopywritingWorkstation'

def _is_desktop_mode() -> bool:
    """判断是否在桌面应用模式下运行"""
    return bool(os.environ.get('CW_CONFIG_FILE'))

UPLOAD_DIR = os.environ.get('CW_UPLOAD_DIR', os.path.join(BASE_DIR, "uploads"))
OUTPUT_DIR = os.environ.get('CW_OUTPUT_DIR', os.path.join(BASE_DIR, "output"))
CONFIG_FILE = os.environ.get('CW_CONFIG_FILE', os.path.join(BASE_DIR, "llm_config.json"))

# 确保目录存在
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# 默认配置模板
LLM_DEFAULTS = {
    "api_protocol": "openai",
    "api_base": "https://api.openai.com/v1",
    "api_key": "",
    "api_auth_header": "",
    "model": "gpt-4o",
    "vision_model": "gpt-4o",
    "temperature": 0.8,
    "max_tokens": 4096,
    "anthropic_version": "2023-06-01",
}

# 默认配置名称
DEFAULT_PROFILE_NAME = "默认配置"

# Serializes read-modify-write cycles so concurrent profile/module saves
# cannot overwrite each other.
_STORE_LOCK = threading.RLock()


def _locked(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        with _STORE_LOCK:
            return func(*args, **kwargs)
    return wrapper


def _read_store() -> dict:
    """读取持久化存储"""
    # Falls back to llm_config.json.bak if the primary file is corrupt.
    data = read_json_with_backup(CONFIG_FILE)

    # 兼容旧格式：扁平配置自动升级为 profiles 格式
    if "profiles" not in data and "active" not in data:
        old_config = {k: v for k, v in data.items() if k not in ("profiles", "active")}
        if old_config:
            # 旧格式有配置 → 转为 profiles
            data = {
                "profiles": {DEFAULT_PROFILE_NAME: old_config},
                "active": DEFAULT_PROFILE_NAME
            }
        else:
            data = {"profiles": {}, "active": DEFAULT_PROFILE_NAME}
    elif "profiles" not in data:
        data["profiles"] = {DEFAULT_PROFILE_NAME: dict(LLM_DEFAULTS)}
        data["active"] = data.get("active", DEFAULT_PROFILE_NAME)
    elif "active" not in data:
        data["active"] = list(data["profiles"].keys())[0] if data["profiles"] else DEFAULT_PROFILE_NAME

    # 确保默认配置存在
    if DEFAULT_PROFILE_NAME not in data["profiles"]:
        data["profiles"][DEFAULT_PROFILE_NAME] = dict(LLM_DEFAULTS)

    return data


def _write_store(data: dict) -> bool:
    """写入持久化存储"""
    try:
        data["profiles"] = data.get("profiles", {})
        data["active"] = data.get("active", DEFAULT_PROFILE_NAME)
        write_json_atomically(CONFIG_FILE, data)
        return True
    except Exception as e:
        logger.error(f"Failed to write config: {e}")
        return False


def load_llm_config() -> dict:
    """加载当前激活的配置（合并环境变量）"""
    store = _read_store()
    active_name = store.get("active", DEFAULT_PROFILE_NAME)
    profiles = store.get("profiles", {})

    config = dict(LLM_DEFAULTS)
    if active_name in profiles:
        config.update(profiles[active_name])

    # 环境变量优先级最高
    config["api_key"] = os.getenv("LLM_API_KEY", config.get("api_key", ""))
    config["api_base"] = os.getenv("LLM_API_BASE", config.get("api_base", ""))
    config["api_protocol"] = os.getenv("LLM_API_PROTOCOL", config.get("api_protocol", "openai"))
    config["api_auth_header"] = os.getenv("LLM_AUTH_HEADER", config.get("api_auth_header", ""))
    config["model"] = os.getenv("LLM_MODEL", config.get("model", ""))
    config["vision_model"] = os.getenv("VISION_MODEL", config.get("vision_model", ""))
    return config


@_locked
def save_llm_config(config: dict, profile_name: str = None, set_active: bool = False) -> bool:
    """保存配置到指定 profile。

    - profile_name=None：保存到当前激活档（全局默认），active 保持不变；
    - 显式另存为一个新的自定义档时只建档、不抢占 active，
      保证自定义档独立存在，不会被之后的“保存全局默认”覆盖。
    set_active=True 可在保存的同时把该档切为全局激活档。
    """
    try:
        store = _read_store()
        prev_active = store.get("active", DEFAULT_PROFILE_NAME)
        if profile_name is None:
            profile_name = prev_active
            set_active = True

        profiles = store.get("profiles", {})
        if profile_name in profiles:
            current = profiles[profile_name]
        else:
            # 新档：继承当前激活档完整配置（另存应保留 api_base/model/key，而非默认值打底）
            current = dict(profiles.get(prev_active, dict(LLM_DEFAULTS)))
        current.update(config)
        profiles[profile_name] = current
        store["profiles"] = profiles
        # 仅保存当前激活档、或显式要求时才切换 active；另存新档不影响全局默认
        if set_active or profile_name == prev_active:
            store["active"] = profile_name
        return _write_store(store)
    except Exception as e:
        logger.error(f"Failed to save config: {e}")
        return False


def list_profiles() -> list:
    """列出所有配置名称"""
    store = _read_store()
    profiles = store.get("profiles", {})
    active = store.get("active", DEFAULT_PROFILE_NAME)
    result = []
    for name, cfg in profiles.items():
        result.append({
            "name": name,
            "active": name == active,
            "model": cfg.get("model", ""),
            "api_base": cfg.get("api_base", "")[:50],
        })
    return sorted(result, key=lambda x: (not x["active"], x["name"]))


def get_active_profile_name() -> str:
    store = _read_store()
    return store.get("active", DEFAULT_PROFILE_NAME)


@_locked
def switch_profile(name: str) -> bool:
    """切换到指定配置"""
    store = _read_store()
    if name not in store.get("profiles", {}):
        return False
    store["active"] = name
    return _write_store(store)


@_locked
def rename_profile(old_name: str, new_name: str) -> bool:
    """重命名配置"""
    store = _read_store()
    profiles = store.get("profiles", {})
    if old_name not in profiles or new_name in profiles:
        return False
    profiles[new_name] = profiles.pop(old_name)
    if store.get("active") == old_name:
        store["active"] = new_name
    store["profiles"] = profiles
    return _write_store(store)


@_locked
def delete_profile(name: str) -> bool:
    """删除配置（不能删除当前激活的，且至少保留一个）"""
    store = _read_store()
    profiles = store.get("profiles", {})
    if name not in profiles:
        return False
    if store.get("active") == name:
        return False  # 不允许删除当前激活的
    if len(profiles) <= 1:
        return False  # 至少保留一个
    del profiles[name]
    store["profiles"] = profiles
    return _write_store(store)


# ==================== 模块级 LLM 配置（v2.3 新增） ====================
# 每个业务模块（M1-M4）可独立选择大模型，覆盖全局默认配置
MODULE_IDS = ["m1", "m2", "m3", "m4"]
MODULE_NAMES = {"m1": "图文整合", "m2": "对标改写", "m3": "优化分镜", "m4": "多平台适配"}


def _ensure_module_configs(store: dict) -> dict:
    """确保 store 中存在 module_configs 字段，缺失则初始化为 default 模式"""
    if "module_configs" not in store or not isinstance(store["module_configs"], dict):
        store["module_configs"] = {}
    for mid in MODULE_IDS:
        if mid not in store["module_configs"]:
            store["module_configs"][mid] = {"mode": "default", "profile": None, "custom": None}
    return store


def get_module_config(module_id: str) -> dict:
    """获取指定模块的有效 LLM 配置（合并模块覆盖 + 全局默认）

    返回完整的 LLM 配置字典，可直接传给 LLMClient.chat()
    """
    store = _read_store()
    store = _ensure_module_configs(store)
    module_cfg = store.get("module_configs", {}).get(module_id, {"mode": "default"})
    mode = module_cfg.get("mode", "default")

    if mode == "profile" and module_cfg.get("profile"):
        # 使用指定的命名 profile
        profile_name = module_cfg["profile"]
        profiles = store.get("profiles", {})
        if profile_name in profiles:
            config = dict(LLM_DEFAULTS)
            config.update(profiles[profile_name])
            config["_source"] = f"profile:{profile_name}"
            return config
        # profile 不存在则回退到默认

    if mode == "custom" and module_cfg.get("custom"):
        # 使用模块内联自定义配置
        config = dict(LLM_DEFAULTS)
        config.update(module_cfg["custom"])
        config["_source"] = "custom"
        return config

    # default：使用全局激活的 profile
    config = load_llm_config()
    config["_source"] = "default"
    return config


@_locked
def save_module_config(module_id: str, config: dict) -> bool:
    """保存模块级 LLM 配置

    config 格式：{"mode": "default"|"profile"|"custom", "profile": str|None, "custom": dict|None}
    """
    if module_id not in MODULE_IDS:
        return False
    try:
        store = _read_store()
        store = _ensure_module_configs(store)
        mode = config.get("mode", "default")
        entry = {"mode": mode, "profile": None, "custom": None}
        if mode == "profile":
            entry["profile"] = config.get("profile")
        elif mode == "custom":
            custom = config.get("custom", {})
            # 只保留有效的配置字段
            entry["custom"] = {k: v for k, v in custom.items()
                                if k in LLM_DEFAULTS or k in ("api_key", "api_base", "model", "temperature", "max_tokens")}
        store["module_configs"][module_id] = entry
        return _write_store(store)
    except Exception as e:
        logger.error(f"Failed to save module config {module_id}: {e}")
        return False


def list_module_configs() -> list:
    """列出所有模块的配置摘要（不含 api_key 明文）"""
    store = _read_store()
    store = _ensure_module_configs(store)
    result = []
    for mid in MODULE_IDS:
        cfg = store["module_configs"].get(mid, {"mode": "default"})
        mode = cfg.get("mode", "default")
        entry = {
            "module_id": mid,
            "module_name": MODULE_NAMES.get(mid, mid),
            "mode": mode,
            "profile": cfg.get("profile"),
        }
        if mode == "custom" and cfg.get("custom"):
            custom = cfg["custom"]
            entry["custom_model"] = custom.get("model", "")
            entry["custom_api_base"] = custom.get("api_base", "")[:50]
            entry["has_api_key"] = bool(custom.get("api_key"))
        result.append(entry)
    return result


# 全局 LLM 配置
LLM_CONFIG = load_llm_config()

# 支持的平台
SUPPORTED_PLATFORMS = ["抖音", "小红书", "视频号", "快手"]

# 平台内容特征
PLATFORM_FEATURES = {
    "抖音": {"max_length": 500, "tone": "短平快、强节奏、前3秒钩子", "style": "口语化、节奏感强、带反转",
             "hashtag_style": "2-3个精准标签", "structure": "钩子开头 → 痛点放大 → 产品解决 → 效果展示 → 行动号召"},
    "小红书": {"max_length": 1000, "tone": "细腻种草、真实分享、闺蜜感", "style": "精致生活化、emoji适当点缀、分点种草",
               "hashtag_style": "5-8个话题标签", "structure": "封面吸引 → 个人体验 → 细节拆解 → 对比效果 → 购买引导"},
    "视频号": {"max_length": 600, "tone": "生活化、真实接地气、信任感", "style": "娓娓道来、不紧不慢、真诚推荐",
               "hashtag_style": "少而精，1-3个", "structure": "场景引入 → 真实体验 → 产品亮点 → 走心推荐 → 社交分享引导"},
    "快手": {"max_length": 400, "tone": "接地气、老铁文化、直给式", "style": "直白有力、家人感、性价比突出",
              "hashtag_style": "热门话题2-4个", "structure": "直击痛点 → 产品亮相 → 效果炸裂 → 价格优势 → 老铁上车"}
}

PRODUCT_DIMENSIONS = ["引流钩子", "核心卖点", "用户痛点", "目标人群", "使用场景", "使用体验", "品牌背书"]

STORYBOARD_TEMPLATE = """
【分镜脚本】
总时长：约{total_duration}秒 | 建议镜头数：{shot_count}个
{shots}
【拍摄建议】
- 运镜：{camera_movement}
- 重点：{key_points}
- 配音风格：{voice_style}
"""

# ==================== 抓取/搜索能力配置（v2.2 新增） ====================
# 搜索服务：tavily | searxng | duckduckgo（默认，兜底）
SEARCH_PROVIDER = os.getenv("CW_SEARCH_PROVIDER", "duckduckgo")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")          # https://tavily.com 免费1000次/月
SEARXNG_BASE_URL = os.getenv("SEARXNG_BASE_URL", "")      # 自托管，如 http://127.0.0.1:8080

# MediaCrawler 本地服务（Playwright 采集，需自行部署开源项目）
MEDIACRAWLER_BASE_URL = os.getenv("MEDIACRAWLER_BASE_URL", "")

# AutoGLM 浏览器 Agent（云浏览器，能登录/过JS，需本机安装 autoglm 命令）
AUTOGLM_ENABLED = os.getenv("AUTOGLM_ENABLED", "1") == "1"
AUTOGLM_BROWSER = os.getenv("AUTOGLM_BROWSER", "")        # chrome | edge
AUTOGLM_TIMEOUT = int(os.getenv("AUTOGLM_TIMEOUT", "300"))

# ASR 视频转文字
TINGWU_API_KEY = os.getenv("TINGWU_API_KEY", "")          # 通义听悟（阿里云）
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")       # faster-whisper 本地模型
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "zh")


def get_fetcher_config() -> dict:
    """返回抓取/搜索服务的完整配置（供各适配器初始化）"""
    return {
        "search_provider": SEARCH_PROVIDER,
        "tavily_api_key": TAVILY_API_KEY,
        "searxng_base_url": SEARXNG_BASE_URL,
        "mediacrawler_base_url": MEDIACRAWLER_BASE_URL,
        "autoglm_enabled": AUTOGLM_ENABLED,
        "autoglm_browser": AUTOGLM_BROWSER,
        "autoglm_timeout": AUTOGLM_TIMEOUT,
        "tingwu_api_key": TINGWU_API_KEY,
        "whisper_model": WHISPER_MODEL,
        "whisper_language": WHISPER_LANGUAGE,
    }