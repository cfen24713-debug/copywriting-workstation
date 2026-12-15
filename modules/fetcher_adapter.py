"""抓取适配器层 - 统一 Fetcher 接口 + 多适配器路由

解决原 url_fetcher.py 纯 HTTP 抓取对 JS 渲染/登录墙平台失效的问题。

适配器优先级（按平台路由）：
  小红书/抖音/快手/视频号 → AutoGLMAdapter（云浏览器）→ MediaCrawlerAdapter（本地服务）→ DirectAdapter
  通用网页/微博/B站        → DirectAdapter → AutoGLMAdapter
"""

import re
import json
import logging
import subprocess
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from pathlib import Path

import aiohttp

from modules.security import UnsafeUrlError, validate_public_url

logger = logging.getLogger(__name__)

# 平台 URL 匹配规则（与原 url_fetcher 一致）
PLATFORM_PATTERNS = {
    "小红书": [r"xiaohongshu\.com", r"xhslink\.com"],
    "抖音": [r"douyin\.com", r"iesdouyin\.com"],
    "视频号": [r"channels\.weixin\.qq\.com", r"weixin\.qq\.com/s/"],
    "快手": [r"kuaishou\.com", r"gifshow\.com", r"chenzhongtech\.com"],
    "微博": [r"weibo\.com", r"weibo\.cn"],
    "B站": [r"bilibili\.com", r"b23\.tv"],
}


def detect_platform(url: str) -> str:
    """根据 URL 检测平台"""
    url_lower = url.lower()
    for platform, patterns in PLATFORM_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url_lower):
                return platform
    return "通用网页"


class FetcherAdapter(ABC):
    """抓取适配器抽象基类"""

    name = "base"

    @abstractmethod
    async def fetch(self, url: str, timeout: int = 60) -> Dict[str, Any]:
        """返回 {success, title, content, ...}"""
        ...

    def available(self) -> bool:
        """是否可用（已配置）"""
        return True


class DirectAdapter(FetcherAdapter):
    """纯 HTTP 直抓 + HTMLParser（原 url_fetcher 逻辑，适配通用网页）"""

    name = "direct"

    async def fetch(self, url: str, timeout: int = 60) -> Dict[str, Any]:
        # 复用原实现
        from .url_fetcher import _direct_fetch
        return await _direct_fetch(url, timeout)


class AutoGLMAdapter(FetcherAdapter):
    """AutoGLM 浏览器 Agent 适配器（云浏览器，能登录/过JS/翻页）

    通过本地 autoglm CLI 驱动云端浏览器 Agent 完成任务并提取正文。
    要求：本机已安装 autoglm-browser-service（autoglm 命令可用）。
    配置：config.py AUTOGLM_ENABLED / AUTOGLM_BROWSER / AUTOGLM_TIMEOUT
    """

    name = "autoglm"
    _WORKDIR = Path.home() / ".openclaw-autoclaw"

    def __init__(self, enabled: bool = True, browser: str = "", timeout: int = 300):
        self.enabled = enabled
        self.browser = browser
        self.timeout = timeout

    def available(self) -> bool:
        if not self.enabled:
            return False
        # 检查 autoglm 命令是否可用（PATH 或注册目录）
        reg_dir = self._WORKDIR / "bin"
        return (shutil_which("autoglm") is not None or
                (reg_dir / "autoglm.exe").exists())

    async def fetch(self, url: str, timeout: int = 60) -> Dict[str, Any]:
        task = (
            f"打开链接 {url}，提取页面中的正文文案内容"
            f"（包括标题、正文、评论中的热门文案），"
            f"用纯文本返回，不要截图，不要点评"
        )
        return await self._run_task(task, url, timeout)

    async def _run_task(self, task: str, url: str, timeout: int) -> Dict[str, Any]:
        cmd = ["autoglm", "run", "--task", task, "--start-url", url]
        if self.browser:
            cmd += ["--browser", self.browser]
        cmd += ["--timeout", str(min(self.timeout, timeout * 3))]

        # 在线程池中跑 subprocess（避免阻塞事件循环）
        import asyncio
        loop = asyncio.get_event_loop()
        try:
            proc = await loop.run_in_executor(
                None,
                lambda: subprocess.run(
                    cmd, capture_output=True, text=True,
                    encoding="utf-8", errors="replace",
                    timeout=self.timeout + 60,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            )
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "浏览器 Agent 任务超时，请稍后重试"}
        except FileNotFoundError:
            return {
                "success": False,
                "error": "未找到 autoglm 命令，请先安装 AutoGLM 浏览器服务"
            }

        output = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            return {
                "success": False,
                "error": f"浏览器 Agent 执行失败: {output[:200]}"
            }

        content = self._extract_result_text(output)
        if len(content) < 10:
            return {
                "success": False,
                "error": "浏览器 Agent 未提取到有效内容"
            }
        return {
            "success": True,
            "title": "",
            "content": content,
            "fetcher": self.name,
        }

    @staticmethod
    def _extract_result_text(output: str) -> str:
        """从 autoglm 输出中提取最终结果文本"""
        # 优先找任务结果文件路径
        m = re.search(r'task_result\.md', output)
        if m:
            # 尝试常见路径模式
            for line in output.splitlines():
                line = line.strip()
                if line.endswith("task_result.md") or "task_result.md" in line:
                    path_str = line
                    if path_str.startswith("type ") or path_str.startswith("cat "):
                        path_str = path_str.split(" ", 1)[1].strip()
                    try:
                        p = Path(path_str)
                        if p.exists():
                            return p.read_text(encoding="utf-8", errors="replace")
                    except Exception:
                        pass
        # 退回：直接截取 stdout 尾部文本
        text = output.strip()
        return text[-4000:] if len(text) > 4000 else text


class MediaCrawlerAdapter(FetcherAdapter):
    """MediaCrawler 本地服务适配器

    开源项目：https://github.com/NanmiCoder/MediaCrawler
    基于 Playwright，复用用户登录态（需本机运行 MediaCrawler 服务）。
    配置：config.py MEDIACRAWLER_BASE_URL（默认 http://127.0.0.1:8000）
    """

    name = "mediacrawler"

    def __init__(self, base_url: str = ""):
        self.base_url = (base_url or "http://127.0.0.1:8000").rstrip("/")

    def available(self) -> bool:
        return bool(self.base_url)

    async def fetch(self, url: str, timeout: int = 60) -> Dict[str, Any]:
        platform = detect_platform(url)
        api_path = _platform_api_path(platform, url)

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}{api_path}",
                    json={"url": url},
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    if resp.status != 200:
                        return {
                            "success": False,
                            "error": f"MediaCrawler 返回 {resp.status}，请确认本地服务已启动"
                        }
                    data = await resp.json()
        except aiohttp.ClientError as e:
            return {
                "success": False,
                "error": f"无法连接 MediaCrawler 服务({self.base_url}): {str(e)[:100]}"
            }

        content = _extract_text_from_mc_response(data)
        if len(content) < 10:
            return {"success": False, "error": "MediaCrawler 未返回有效内容"}
        return {
            "success": True,
            "title": str(data.get("title", "")),
            "content": content,
            "fetcher": self.name,
        }


class DataServiceAdapter(FetcherAdapter):
    """第二层数据服务适配器（蝉妈妈/新榜 CSV/JSON 导入）

    蝉妈妈/新榜等付费平台不提供公开 API，常用工作流是从平台导出
    爆款文案 CSV。此适配器解析导出的 CSV/JSON，转成结构化对标文案。

    CSV 期望列（任选其一）：文案内容/copy/content/描述/标题 title
    可选列：平台、点赞数、链接
    """

    name = "dataservice"

    def __init__(self):
        self._store: Dict[str, Dict[str, Any]] = {}

    def available(self) -> bool:
        return True

    async def fetch(self, url: str, timeout: int = 60) -> Dict[str, Any]:
        # 数据服务适配器不抓 URL，而是导入文件（见 import_file）
        return {"success": False, "error": "数据服务请使用 import_file 导入"}

    def import_file(self, file_path: str) -> Dict[str, Any]:
        """导入蝉妈妈/新榜导出的 CSV/JSON 文件，返回结构化对标文案列表"""
        p = Path(file_path)
        if not p.exists():
            return {"success": False, "error": "文件不存在"}

        try:
            if p.suffix.lower() in (".xlsx", ".xls"):
                items = self._parse_xlsx(p)
            elif p.suffix.lower() == ".json":
                items = self._parse_json(p)
            else:
                items = self._parse_csv(p)
        except Exception as e:
            return {"success": False, "error": f"文件解析失败: {str(e)[:200]}"}

        if not items:
            return {"success": False, "error": "未从文件中识别出文案列，请检查格式"}

        self._store[str(p)] = {"items": items, "count": len(items)}
        return {"success": True, "items": items, "count": len(items)}

    @staticmethod
    def _parse_csv(p: Path) -> list:
        import csv
        rows = []
        with open(p, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                return []
            content_key = _match_column(reader.fieldnames)
            if not content_key:
                return []
            for row in reader:
                text = (row.get(content_key) or "").strip()
                if text:
                    rows.append({
                        "content": text,
                        "title": (row.get("标题") or row.get("title") or "")[:100],
                        "likes": row.get("点赞数", row.get("点赞", "")),
                        "url": row.get("链接", row.get("url", "")),
                    })
        return rows

    @staticmethod
    def _parse_json(p: Path) -> list:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            data = data.get("items", data.get("list", data.get("data", [])))
        if not isinstance(data, list):
            return []
        rows = []
        for item in data:
            if not isinstance(item, dict):
                continue
            text = ""
            for _cand in ("content", "copy", "description", "文案内容", "文案", "描述", "笔记内容", "正文"):
                _v = item.get(_cand)
                if isinstance(_v, str) and _v.strip():
                    text = _v.strip()
                    break
            if text:
                rows.append({
                    "content": text,
                    "title": str(item.get("title") or item.get("标题") or "")[:100],
                    "likes": item.get("likes", item.get("点赞数", "")),
                    "url": item.get("url", item.get("链接", "")),
                })
        return rows

    @staticmethod
    def _parse_xlsx(p: Path) -> list:
        try:
            import openpyxl
        except ImportError:
            raise RuntimeError("解析 Excel 需要安装 openpyxl: pip install openpyxl")
        wb = openpyxl.load_workbook(p, read_only=True)
        ws = wb.active
        headers = [str(c.value or "") for c in next(ws.iter_rows(min_row=1, max_row=1))]
        content_key = _match_column(headers)
        if not content_key:
            return []
        col_idx = headers.index(content_key)
        rows = []
        for row in ws.iter_rows(min_row=2):
            val = row[col_idx].value if col_idx < len(row) else None
            text = str(val or "").strip()
            if text:
                rows.append({"content": text, "title": "", "likes": "", "url": ""})
        return rows


def _match_column(fieldnames) -> Optional[str]:
    """从列名中匹配文案内容列"""
    candidates = ["文案内容", "文案", "copy", "content", "描述", "笔记内容", "正文"]
    for fname in fieldnames:
        fn = str(fname or "").strip().lower()
        if fn in candidates:
            return fname
    return None


def _platform_api_path(platform: str, url: str) -> str:
    """MediaCrawler 平台 API 路径映射"""
    mapping = {
        "小红书": "/api/xhs/note",
        "抖音": "/api/douyin/aweme",
        "快手": "/api/kuaishou/video",
        "B站": "/api/bilibili/video",
        "微博": "/api/weibo/detail",
    }
    return mapping.get(platform, "/api/fetch")


def _extract_text_from_mc_response(data: Dict[str, Any]) -> str:
    """从 MediaCrawler 返回中提取文案文本"""
    candidates = [
        data.get("desc"), data.get("description"), data.get("content"),
        data.get("title"), data.get("text"),
        (data.get("note") or {}).get("desc") if isinstance(data.get("note"), dict) else None,
    ]
    parts = [str(c).strip() for c in candidates if c and str(c).strip()]
    return "\n".join(parts)


class FetcherService:
    """抓取服务：按平台路由适配器，带降级链"""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.direct = DirectAdapter()
        self.autoglm = AutoGLMAdapter(
            enabled=bool(config.get("autoglm_enabled", True)),
            browser=config.get("autoglm_browser", ""),
            timeout=int(config.get("autoglm_timeout", 300)),
        )
        self.mediacrawler = MediaCrawlerAdapter(
            config.get("mediacrawler_base_url", "")
        )
        self.dataservice = DataServiceAdapter()

    def _chain(self, platform: str):
        """按平台返回适配器链"""
        if platform in ("小红书", "抖音", "快手", "视频号"):
            return [self.autoglm, self.mediacrawler, self.direct]
        return [self.direct, self.autoglm]

    async def fetch_url(self, url: str, timeout: int = 60) -> Dict[str, Any]:
        try:
            url = await validate_public_url(url)
        except UnsafeUrlError as e:
            return {"success": False, "platform": detect_platform(url), "error": str(e)}
        platform = detect_platform(url)
        errors = []
        for adapter in self._chain(platform):
            if not adapter.available():
                continue
            try:
                result = await adapter.fetch(url, timeout)
            except Exception as e:
                errors.append(f"{adapter.name}: {str(e)[:100]}")
                logger.warning(f"Fetcher {adapter.name} failed for {url}: {e}")
                continue
            if result.get("success"):
                result["platform"] = platform
                result["fetcher"] = adapter.name
                return result
            errors.append(f"{adapter.name}: {result.get('error', 'no content')}")
        return {
            "success": False,
            "platform": platform,
            "error": "所有抓取方式均失败。建议手动复制文案，或检查 "
                     "AutoGLM/MediaCrawler 服务是否可用。"
                     + ("\n尝试记录: " + "; ".join(errors) if errors else ""),
        }

    def import_dataservice_file(self, file_path: str) -> Dict[str, Any]:
        """导入蝉妈妈/新榜导出文件"""
        return self.dataservice.import_file(file_path)


def shutil_which(cmd: str) -> Optional[str]:
    """跨平台 which 实现"""
    try:
        import shutil
        return shutil.which(cmd)
    except Exception:
        return None