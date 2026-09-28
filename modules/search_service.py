"""搜索服务模块 - 统一搜索接口，支持 Tavily / SearXNG / DuckDuckGo 多适配器

替换原 DuckDuckGo-only 搜索，改为适配器模式：
  - TavilyAdapter: AI 优化搜索 API（免费 1000 次/月）
  - SearXNGAdapter: 自托管元搜索引擎（免费，无限制）
  - DuckDuckGoAdapter: 原有逻辑（兜底）
"""

import logging
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional

import aiohttp

logger = logging.getLogger(__name__)

# 各平台的搜索模板
PLATFORM_SEARCH_TEMPLATES: Dict[str, List[str]] = {
    "抖音": [
        '抖音 热门 "{keyword}" 短视频文案',
        '抖音 "{keyword}" 口播文案 爆款',
        '抖音 "{keyword}" 带货文案 话术',
        '抖音 "{keyword}" 引流文案 模板',
    ],
    "小红书": [
        '小红书 "{keyword}" 种草文案 爆款',
        '小红书 "{keyword}" 好物推荐 文案',
        '小红书 "{keyword}" 测评 笔记 爆文',
        '小红书 "{keyword}" 安利 文案模板',
    ],
    "视频号": [
        '视频号 "{keyword}" 分享文案',
        '视频号 "{keyword}" 好物推荐 爆款文案',
        '视频号 "{keyword}" 生活分享 文案',
    ],
    "快手": [
        '快手 "{keyword}" 带货文案 爆款',
        '快手 "{keyword}" 短视频文案 话术',
        '快手 "{keyword}" 老铁推荐 文案',
    ],
}


class SearchResult:
    """搜索结果模型"""
    def __init__(self, title: str, snippet: str, url: str, source: str = ""):
        self.title = title
        self.snippet = snippet
        self.url = url
        self.source = source

    def to_dict(self) -> Dict[str, str]:
        return {
            "title": self.title,
            "snippet": self.snippet,
            "url": self.url,
            "source": self.source,
        }


class SearchAdapter(ABC):
    """搜索适配器抽象基类"""

    @abstractmethod
    async def search(self, query: str, count: int = 10) -> List[SearchResult]:
        ...


class TavilyAdapter(SearchAdapter):
    """Tavily Search API 适配器

    免费额度：1000 次/月，专为 AI 设计，自带正文提取。
    注册：https://tavily.com/
    """

    BASE_URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(self, query: str, count: int = 10) -> List[SearchResult]:
        if not self.api_key:
            logger.warning("Tavily API key not configured, falling back")
            return []

        payload = {
            "api_key": self.api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": count,
            "include_answer": False,
            "include_raw_content": False,
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.BASE_URL, json=payload,
                    timeout=aiohttp.ClientTimeout(total=15)
                ) as resp:
                    if resp.status != 200:
                        logger.warning(f"Tavily returned {resp.status}")
                        return []
                    data = await resp.json()
        except Exception as e:
            logger.warning(f"Tavily search error: {e}")
            return []

        results = []
        for item in data.get("results", [])[:count]:
            results.append(SearchResult(
                title=item.get("title", ""),
                snippet=item.get("content", ""),
                url=item.get("url", ""),
                source="Tavily",
            ))
        return results


class SearXNGAdapter(SearchAdapter):
    """SearXNG 自托管搜索引擎适配器

    Docker 一键部署：docker run -d -p 8080:8080 searxng/searxng
    免费，无限次，聚合多个搜索引擎（含中文源）。
    """

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    async def search(self, query: str, count: int = 10) -> List[SearchResult]:
        if not self.base_url:
            return []

        search_url = f"{self.base_url}/search"
        params = {
            "q": query,
            "format": "json",
            "categories": "general",
            "language": "zh-CN",
            "engines": "bing,duckduckgo,google",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    search_url, params=params,
                    timeout=aiohttp.ClientTimeout(total=15)
                ) as resp:
                    if resp.status != 200:
                        logger.warning(f"SearXNG returned {resp.status}")
                        return []
                    data = await resp.json()
        except Exception as e:
            logger.warning(f"SearXNG search error: {e}")
            return []

        results = []
        for item in data.get("results", [])[:count]:
            results.append(SearchResult(
                title=item.get("title", ""),
                snippet=item.get("content", item.get("snippet", "")),
                url=item.get("url", ""),
                source="SearXNG",
            ))
        return results


class DuckDuckGoAdapter(SearchAdapter):
    """DuckDuckGo HTML 搜索适配器（兜底方案）

    保留原有逻辑，作为无 API Key 时的保底。稳定性较差，易被反爬。
    """

    async def search(self, query: str, count: int = 10) -> List[SearchResult]:
        from urllib.parse import quote

        encoded = quote(query)
        search_url = f"https://html.duckduckgo.com/html/?q={encoded}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    search_url, headers=headers,
                    timeout=aiohttp.ClientTimeout(total=5)
                ) as resp:
                    if resp.status != 200:
                        return []
                    html = await resp.text()
        except Exception:
            return []

        return _parse_ddg_html(html, count)


def _parse_ddg_html(html: str, max_results: int = 10) -> List[SearchResult]:
    """解析 DuckDuckGo HTML 搜索结果"""
    import re
    results = []

    # 解析结果块：<a class="result__a"> 标题 </a> + <a class="result__snippet"> 摘要
    link_pattern = re.compile(
        r'<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>',
        re.DOTALL | re.IGNORECASE
    )
    snippet_pattern = re.compile(
        r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>',
        re.DOTALL | re.IGNORECASE
    )

    links = link_pattern.findall(html)
    snippets = snippet_pattern.findall(html)

    for i, (url, title) in enumerate(links[:max_results]):
        title = re.sub(r'<[^>]+>', '', title).strip()
        snippet = ""
        if i < len(snippets):
            snippet = re.sub(r'<[^>]+>', '', snippets[i]).strip()

        if title and url:
            results.append(SearchResult(
                title=title, snippet=snippet, url=url,
                source="DuckDuckGo",
            ))

    return results


class SearchService:
    """搜索服务路由：按配置优先级选择适配器"""

    def __init__(self, config: Dict[str, Any]):
        """
        config 应包含:
          - search_provider: "tavily" | "searxng" | "duckduckgo" (默认)
          - tavily_api_key: str
          - searxng_base_url: str
        """
        self.config = config
        self._adapters: List[SearchAdapter] = []
        self._init_adapters()

    def _init_adapters(self):
        provider = self.config.get("search_provider", "duckduckgo")
        tavily_key = self.config.get("tavily_api_key", "")
        searxng_url = self.config.get("searxng_base_url", "")

        if provider == "tavily":
            if tavily_key:
                self._adapters.append(TavilyAdapter(tavily_key))
            if searxng_url:
                self._adapters.append(SearXNGAdapter(searxng_url))
            if tavily_key or searxng_url:
                self._adapters.append(DuckDuckGoAdapter())

        elif provider == "searxng":
            if searxng_url:
                self._adapters.append(SearXNGAdapter(searxng_url))
                self._adapters.append(DuckDuckGoAdapter())

        else:  # duckduckgo or default
            if tavily_key or searxng_url:
                if searxng_url:
                    self._adapters.append(SearXNGAdapter(searxng_url))
                self._adapters.append(DuckDuckGoAdapter())

    async def search(self, query: str, count: int = 10) -> List[SearchResult]:
        """按适配器优先级依次尝试，任一成功即返回"""
        for adapter in self._adapters:
            results = await adapter.search(query, count)
            if results:
                return results
        return []

    async def search_multi_platform(
        self, keyword: str, platform: str, per_query: int = 5
    ) -> List[SearchResult]:
        """按平台模板生成多条搜索词，并发搜索去重"""
        import asyncio
        templates = PLATFORM_SEARCH_TEMPLATES.get(
            platform, PLATFORM_SEARCH_TEMPLATES["小红书"]
        )

        queries = [
            t.replace("{keyword}", keyword) for t in templates[:3]
        ]

        tasks = [self.search(q, per_query) for q in queries]
        all_results = await asyncio.gather(*tasks, return_exceptions=True)

        results = []
        seen_snippets = set()
        for batch in all_results:
            if isinstance(batch, Exception):
                continue
            for r in batch:
                if r.snippet not in seen_snippets:
                    seen_snippets.add(r.snippet)
                    results.append(r)

        return results[:15]


# ==================== 搜索兜底示例 ====================

def fallback_results(keyword: str, platform: str) -> List[Dict[str, str]]:
    """无搜索结果时返回按平台定制的示例文案模板"""
    return [{
        "title": f"{platform}「{keyword}」热门文案示例",
        "snippet": f"这是一条关于{keyword}的{platform}热门文案示例。"
                   f"完整对标文案建议通过平台搜索功能手动查找。",
        "url": "",
        "source": "示例",
        "search_query": f'{platform} "{keyword}" 热门文案',
        "platform": platform,
    }]