"""
URL 内容抓取模块 - 从链接中提取文案内容
支持通用网页、小红书、抖音等平台的公开内容提取
"""
import re
import logging
from typing import Dict, Any
from html.parser import HTMLParser

import aiohttp
from urllib.parse import urljoin

from modules.security import UnsafeUrlError, validate_public_url

logger = logging.getLogger(__name__)

# 平台 URL 匹配规则
PLATFORM_PATTERNS = {
    "小红书": [r"xiaohongshu\.com", r"xhslink\.com"],
    "抖音": [r"douyin\.com", r"iesdouyin\.com"],
    "视频号": [r"channels\.weixin\.qq\.com", r"weixin\.qq\.com/s/"],
    "快手": [r"kuaishou\.com", r"gifshow\.com", r"chenzhongtech\.com"],
    "微博": [r"weibo\.com", r"weibo\.cn"],
    "B站": [r"bilibili\.com", r"b23\.tv"],
}


class ContentExtractor(HTMLParser):
    """从 HTML 中提取正文内容的解析器"""

    def __init__(self):
        super().__init__()
        self.title = ""
        self.description = ""
        self.article_text = []
        self._in_title = False
        self._in_article = False
        self._in_main = False
        self._in_p = False
        self._skip_tags = {"script", "style", "nav", "header", "footer", "aside"}
        self._skip_depth = 0
        self._current_text = ""
        self._og_description = ""

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        tag_lower = tag.lower()

        if tag_lower in self._skip_tags:
            self._skip_depth += 1
            return

        if self._skip_depth > 0:
            return

        if tag_lower == "title":
            self._in_title = True
        elif tag_lower in ("article", "main", "div"):
            classes = attrs_dict.get("class", "")
            # 识别文章容器
            if any(kw in classes.lower() for kw in
                   ["article", "content", "post", "note", "detail", "main-content", "entry"]):
                self._in_article = True
        elif tag_lower == "p":
            self._in_p = True
            self._current_text = ""
        elif tag_lower == "meta":
            prop = attrs_dict.get("property", "").lower()
            name = attrs_dict.get("name", "").lower()
            content = attrs_dict.get("content", "")
            if prop == "og:description" or name == "description":
                if content and not self._og_description:
                    self._og_description = content

    def handle_endtag(self, tag):
        tag_lower = tag.lower()

        if tag_lower in self._skip_tags:
            self._skip_depth = max(0, self._skip_depth - 1)
            return

        if tag_lower == "title":
            self._in_title = False
        elif tag_lower in ("article", "main", "div"):
            self._in_article = False
        elif tag_lower == "p":
            self._in_p = False
            text = self._current_text.strip()
            if text and len(text) > 10:
                self.article_text.append(text)
            self._current_text = ""

    def handle_data(self, data):
        if self._skip_depth > 0:
            return

        text = data.strip()
        if not text:
            return

        if self._in_title:
            self.title = text
        elif self._in_p:
            self._current_text += data
        elif self._in_article:
            if len(text) > 10:
                self.article_text.append(text)

    def get_result(self) -> Dict[str, str]:
        """返回提取结果"""
        content = "\n".join(self.article_text)
        if not content and self._og_description:
            content = self._og_description
        if not self.description and self._og_description:
            self.description = self._og_description
        return {
            "title": self.title,
            "description": self.description or self._og_description,
            "content": content,
        }


def _detect_platform(url: str) -> str:
    """根据 URL 检测平台"""
    url_lower = url.lower()
    for platform, patterns in PLATFORM_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url_lower):
                return platform
    return "通用网页"


async def _direct_fetch(url: str, timeout: int = 15) -> Dict[str, Any]:
    """纯 HTTP 直抓实现（供 fetcher_adapter.DirectAdapter 复用）"""
    """
    抓取 URL 内容并提取文案文本

    Args:
        url: 目标链接
        timeout: 超时秒数

    Returns:
        {
            "success": bool,
            "url": str,
            "platform": str,
            "title": str,
            "description": str,
            "content": str,
            "error": str (仅失败时)
        }
    """
    if not url or not url.strip():
        return {"success": False, "url": url, "error": "请输入链接地址"}

    url = url.strip()
    # 补全协议
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        url = await validate_public_url(url)
    except UnsafeUrlError as e:
        return {"success": False, "url": url, "platform": _detect_platform(url), "error": str(e)}

    platform = _detect_platform(url)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    try:
        async with aiohttp.ClientSession(
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout)
        ) as session:
            current_url = url
            for redirect_count in range(6):
                # Re-validate every redirect target: a public URL must not be
                # able to bounce the fetcher into localhost/the LAN.
                current_url = await validate_public_url(current_url)
                async with session.get(current_url, allow_redirects=False) as resp:
                    if resp.status in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("Location", "")
                        if not location or redirect_count == 5:
                            return {
                                "success": False, "url": url, "platform": platform,
                                "error": "重定向次数过多或缺少 Location"
                            }
                        current_url = urljoin(current_url, location)
                        continue
                    if resp.status != 200:
                        return {
                            "success": False, "url": url, "platform": platform,
                            "error": f"页面返回状态码 {resp.status}，可能需要登录或链接已失效"
                        }

                    content_type = resp.headers.get("Content-Type", "")
                    if "text/html" not in content_type and "text/plain" not in content_type:
                        return {
                            "success": False, "url": url, "platform": platform,
                            "error": f"不支持的内容类型: {content_type}"
                        }

                    # Stream with a hard cap instead of trusting Content-Length.
                    body = bytearray()
                    async for chunk in resp.content.iter_chunked(64 * 1024):
                        body.extend(chunk)
                        if len(body) > 2_000_000:
                            return {
                                "success": False, "url": url, "platform": platform,
                                "error": "页面内容过大（超过 2 MB）"
                            }
                    html = bytes(body).decode(resp.charset or "utf-8", errors="replace")
                    break

    except UnsafeUrlError as e:
        return {"success": False, "url": url, "platform": platform, "error": str(e)}
    except aiohttp.ClientError as e:
        error_msg = str(e)
        if "timeout" in error_msg.lower() or "timed out" in error_msg.lower():
            error_msg = "请求超时，该页面可能加载较慢或需要登录"
        elif "connect" in error_msg.lower():
            error_msg = "无法连接到该网站，请检查链接是否正确"
        return {
            "success": False, "url": url, "platform": platform,
            "error": error_msg
        }
    except Exception as e:
        return {
            "success": False, "url": url, "platform": platform,
            "error": f"抓取失败: {str(e)}"
        }

    # 解析 HTML 提取内容
    try:
        extractor = ContentExtractor()
        extractor.feed(html)
        result = extractor.get_result()
    except Exception as e:
        logger.warning(f"HTML parsing failed for {url}: {e}")
        result = {"title": "", "description": "", "content": ""}

    # 检查是否有效内容
    content = result.get("content", "").strip()
    title = result.get("title", "").strip()

    # 如果有标题但内容为空，用标题和描述拼一个基本内容
    if (not content or len(content) < 10) and title:
        desc = result.get("description", "").strip()
        content = title
        if desc and desc != title:
            content += "\n" + desc

    if not content or len(content) < 10:
        # 内容太短，可能是需要登录的页面
        return {
            "success": False,
            "url": url,
            "platform": platform,
            "title": result.get("title", ""),
            "description": result.get("description", ""),
            "content": "",
            "error": "未能提取到有效文案内容。该页面可能需要登录、使用了动态加载、或设置了反爬保护。建议手动复制文案内容。"
        }

    # 平台特定的内容清洗
    content = _clean_content(content, platform)

    return {
        "success": True,
        "url": url,
        "platform": platform,
        "title": result.get("title", ""),
        "description": result.get("description", ""),
        "content": content
    }


def _clean_content(content: str, platform: str) -> str:
    """清洗提取到的内容"""
    # 移除多余空白
    content = re.sub(r'\n{3,}', '\n\n', content)
    content = content.strip()

    # 小红书内容清洗：移除常见的页面噪音
    if platform == "小红书":
        # 移除 "发布于" 等信息行
        content = re.sub(r'发布于\s*\d{4}.*$', '', content, flags=re.MULTILINE)
        content = re.sub(r'点赞.*收藏.*评论', '', content)

    # 抖音内容清洗
    elif platform == "抖音":
        content = re.sub(r'@\S+', '', content)  # 移除 @提及
        content = re.sub(r'#\S+#?', '', content)  # 移除话题标签

    # 快手内容清洗
    elif platform == "快手":
        content = re.sub(r'老铁.*$', '', content, flags=re.MULTILINE)

    return content.strip()


# ==================== 平台登录引导信息 ====================

PLATFORM_LOGIN_GUIDES = {
    "小红书": {
        "name": "小红书",
        "icon": "🍠",
        "login_url": "https://www.xiaohongshu.com",
        "search_url": "https://www.xiaohongshu.com/search_result?keyword={keyword}",
        "guide": [
            "1. 点击上方链接打开小红书网页版",
            "2. 扫码或手机号登录你的小红书账号",
            "3. 在搜索框输入关键词浏览热门笔记",
            "4. 找到感兴趣的对标文案后，复制笔记内容",
            "5. 回到本工具粘贴到「对标文案」输入框",
        ],
        "tips": "小红书反爬较严，建议登录后手动复制内容",
        "search_tips": "搜索时选择「笔记」分类，按「最热」排序查看爆款"
    },
    "抖音": {
        "name": "抖音",
        "icon": "🎵",
        "login_url": "https://www.douyin.com",
        "search_url": "https://www.douyin.com/search/{keyword}",
        "guide": [
            "1. 点击上方链接打开抖音网页版",
            "2. 扫码登录你的抖音账号",
            "3. 在搜索框输入关键词，切换到「视频」分类",
            "4. 找到爆款视频后，点击进入详情页",
            "5. 复制视频描述/口播文案内容",
            "6. 回到本工具粘贴到「对标文案」输入框",
        ],
        "tips": "抖音视频文案通常在描述区，口播文案需要听写或查看字幕",
        "search_tips": "按「最多点赞」排序，优先选择近期爆款"
    },
    "视频号": {
        "name": "视频号",
        "icon": "📱",
        "login_url": "https://channels.weixin.qq.com",
        "search_url": "",
        "guide": [
            "1. 在手机微信中进入「发现 → 视频号」",
            "2. 在搜索框输入关键词浏览热门内容",
            "3. 找到感兴趣的带货/种草视频",
            "4. 长按视频选择「复制链接」获取分享文案",
            "5. 或手动抄写/截图口播文案",
            "6. 回到本工具粘贴到「对标文案」输入框",
        ],
        "tips": "视频号目前主要在手机端使用，建议直接在微信中操作",
        "search_tips": "视频号搜索功能在微信「发现」页，选择「视频号」标签"
    },
    "快手": {
        "name": "快手",
        "icon": "⚡",
        "login_url": "https://www.kuaishou.com",
        "search_url": "https://www.kuaishou.com/search/video?searchKey={keyword}",
        "guide": [
            "1. 点击上方链接打开快手网页版",
            "2. 扫码登录你的快手账号",
            "3. 在搜索框输入关键词浏览热门视频",
            "4. 找到带货/种草视频后复制文案描述",
            "5. 回到本工具粘贴到「对标文案」输入框",
        ],
        "tips": "快手老铁风格文案通常更接地气，注意提取话术节奏",
        "search_tips": "搜索时选择「视频」分类，优先看点赞量高的内容"
    },
}


def get_platform_login_guides(keyword: str = "") -> Dict[str, Any]:
    """获取平台登录引导信息"""
    guides = {}
    for platform, info in PLATFORM_LOGIN_GUIDES.items():
        guide = dict(info)
        # 如果有关键词，生成搜索链接
        if keyword and guide.get("search_url"):
            from urllib.parse import quote
            guide["search_url"] = guide["search_url"].replace("{keyword}", quote(keyword))
        guides[platform] = guide
    return guides

async def fetch_url_content(url: str, timeout: int = 15) -> Dict[str, Any]:
    """向后兼容入口：原纯 HTTP 抓取（新代码请走 fetcher_adapter.FetcherService）"""
    return await _direct_fetch(url, timeout)