"""
统一 LLM 客户端 — 同时支持 OpenAI 和 Anthropic 协议
含性能基准与变更历史
"""
import json
import time
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime

import aiohttp

logger = logging.getLogger(__name__)


class LLMClient:
    """统一 LLM 调用客户端，根据 api_protocol 自动路由到 OpenAI 或 Anthropic 格式"""

    # 类级性能统计 & 变更历史（有界，防止长运行进程内存无限增长）
    PERF_MAX = 200
    HISTORY_MAX = 100
    perf_stats: Dict[str, List[float]] = {"vision": [], "chat": [], "connect": []}
    model_history: List[Dict] = []

    @classmethod
    def _record_stat(cls, kind: str, value: float):
        """记录一次耗时并裁剪到 PERF_MAX 条（保留最近样本）"""
        bucket = cls.perf_stats.setdefault(kind, [])
        bucket.append(value)
        if len(bucket) > cls.PERF_MAX:
            del bucket[:-cls.PERF_MAX]

    @classmethod
    def record_history(cls, entry: Dict):
        """追加一条模型变更记录并裁剪到 HISTORY_MAX 条"""
        cls.model_history.append(entry)
        if len(cls.model_history) > cls.HISTORY_MAX:
            del cls.model_history[:-cls.HISTORY_MAX]

    # 复用的 HTTP 会话（懒加载，避免每次请求新建 TCP 连接）
    _session: Optional[aiohttp.ClientSession] = None

    @classmethod
    async def _get_session(cls) -> aiohttp.ClientSession:
        """获取或创建复用的 aiohttp ClientSession"""
        if cls._session is None or cls._session.closed:
            timeout = aiohttp.ClientTimeout(total=300, connect=15)
            # 显式使用 ThreadedResolver（走系统 getaddrinfo），避免 aiohttp 在检测到
            # aiodns(pycares/c-ares) 时默认启用异步解析器——c-ares 在 Windows 多网卡环境
            # （如存在断开但残留 DNS 的网卡）会报 "Could not contact DNS servers"。
            connector = aiohttp.TCPConnector(
                limit=10, ttl_dns_cache=300,
                resolver=aiohttp.ThreadedResolver(),
            )
            cls._session = aiohttp.ClientSession(timeout=timeout, connector=connector)
        return cls._session

    @classmethod
    async def close_session(cls):
        """关闭复用的 HTTP 会话（应用退出时调用）"""
        if cls._session is not None and not cls._session.closed:
            await cls._session.close()
            cls._session = None

    @staticmethod
    async def chat(
        messages: List[Dict[str, Any]],
        system_prompt: Optional[str] = None,
        temperature: float = 0.8,
        max_tokens: int = 4096,
        response_json: bool = False,
        api_base: Optional[str] = None,
        api_key: Optional[str] = None,
        api_protocol: Optional[str] = None,
        api_auth_header: Optional[str] = None,
        model: Optional[str] = None,
        timeout: int = 180
    ) -> str:
        protocol = api_protocol or "openai"

        if protocol == "anthropic":
            return await LLMClient._anthropic_chat(
                messages=messages, system_prompt=system_prompt,
                temperature=temperature, max_tokens=max_tokens,
                api_base=api_base, api_key=api_key,
                api_auth_header=api_auth_header,
                model=model, timeout=timeout
            )
        else:
            return await LLMClient._openai_chat(
                messages=messages, system_prompt=system_prompt,
                temperature=temperature, max_tokens=max_tokens,
                response_json=response_json,
                api_base=api_base, api_key=api_key,
                api_auth_header=api_auth_header,
                model=model, timeout=timeout
            )

    @staticmethod
    async def vision(
        image_base64: str, mime_type: str, prompt: str,
        max_tokens: int = 1000, temperature: float = 0.7,
        api_base: Optional[str] = None, api_key: Optional[str] = None,
        api_protocol: Optional[str] = None,
        api_auth_header: Optional[str] = None,
        model: Optional[str] = None, timeout: int = 60
    ) -> str:
        protocol = api_protocol or "openai"

        if protocol == "anthropic":
            return await LLMClient._anthropic_vision(
                image_base64=image_base64, mime_type=mime_type, prompt=prompt,
                max_tokens=max_tokens, temperature=temperature,
                api_base=api_base, api_key=api_key,
                api_auth_header=api_auth_header,
                model=model, timeout=timeout
            )
        else:
            return await LLMClient._openai_vision(
                image_base64=image_base64, mime_type=mime_type, prompt=prompt,
                max_tokens=max_tokens, temperature=temperature,
                api_base=api_base, api_key=api_key,
                api_auth_header=api_auth_header,
                model=model, timeout=timeout
            )

    # ==================== OpenAI Protocol ====================

    @staticmethod
    async def _openai_chat(
        messages, system_prompt, temperature, max_tokens,
        response_json, api_base, api_key, api_auth_header, model, timeout
    ) -> str:
        t_start = time.time()

        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        payload = {
            "model": model or "gpt-4o",
            "messages": full_messages,
            "max_tokens": max_tokens,
            "temperature": temperature
        }
        if response_json:
            payload["response_format"] = {"type": "json_object"}

        headers = LLMClient._build_headers(api_key, api_auth_header, "openai")
        endpoint = f"{api_base.rstrip('/')}/chat/completions"

        session = await LLMClient._get_session()
        async with session.post(endpoint, headers=headers, json=payload,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    elapsed = time.time() - t_start
                    LLMClient._record_stat("chat", elapsed)
                    logger.info(f"[perf] {model} {elapsed:.1f}s")
                    return result["choices"][0]["message"]["content"]
                else:
                    error = await resp.text()
                    logger.error(f"OpenAI API error ({resp.status}): {error[:500]}")
                    raise Exception(f"OpenAI API 错误 ({resp.status}): {error[:200]}")

    @staticmethod
    async def _openai_vision(
        image_base64, mime_type, prompt, max_tokens, temperature,
        api_base, api_key, api_auth_header, model, timeout
    ) -> str:
        t_start = time.time()

        payload = {
            "model": model or "gpt-4o",
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_base64}", "detail": "high"}},
                    {"type": "text", "text": prompt}
                ]
            }],
            "max_tokens": max_tokens, "temperature": temperature
        }

        headers = LLMClient._build_headers(api_key, api_auth_header, "openai")
        endpoint = f"{api_base.rstrip('/')}/chat/completions"

        session = await LLMClient._get_session()
        async with session.post(endpoint, headers=headers, json=payload,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    elapsed = time.time() - t_start
                    LLMClient._record_stat("vision", elapsed)
                    logger.info(f"[perf] vision ({model}) {elapsed:.1f}s")
                    return result["choices"][0]["message"]["content"]
                else:
                    error = await resp.text()
                    logger.error(f"OpenAI Vision API error ({resp.status}): {error[:500]}")
                    raise Exception(f"Vision API 错误 ({resp.status}): {error[:200]}")

    # ==================== Anthropic Protocol ====================

    @staticmethod
    async def _anthropic_chat(
        messages, system_prompt, temperature, max_tokens,
        api_base, api_key, api_auth_header, model, timeout
    ) -> str:
        anthropic_messages = []
        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")
            if role == "system":
                system_prompt = (system_prompt + "\n\n" + content) if system_prompt else content
                continue
            anthropic_messages.append({"role": "user" if role != "assistant" else "assistant", "content": content})

        payload = {
            "model": model or "claude-sonnet-4-20250514",
            "max_tokens": max_tokens, "temperature": temperature,
            "messages": anthropic_messages
        }
        if system_prompt:
            payload["system"] = system_prompt

        headers = LLMClient._build_headers(api_key, api_auth_header, "anthropic")
        endpoint = f"{api_base.rstrip('/')}/messages"

        session = await LLMClient._get_session()
        async with session.post(endpoint, headers=headers, json=payload,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 200:
                result = await resp.json()
                return "\n".join(b.get("text", "") for b in result.get("content", []) if b.get("type") == "text")
            else:
                error = await resp.text()
                logger.error(f"Anthropic API error ({resp.status}): {error[:500]}")
                raise Exception(f"Anthropic API 错误 ({resp.status}): {error[:200]}")

    @staticmethod
    async def _anthropic_vision(
        image_base64, mime_type, prompt, max_tokens, temperature,
        api_base, api_key, api_auth_header, model, timeout
    ) -> str:

        payload = {
            "model": model or "claude-sonnet-4-20250514",
            "max_tokens": max_tokens, "temperature": temperature,
            "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": image_base64}},
                {"type": "text", "text": prompt}
            ]}]
        }

        headers = LLMClient._build_headers(api_key, api_auth_header, "anthropic")
        endpoint = f"{api_base.rstrip('/')}/messages"

        session = await LLMClient._get_session()
        async with session.post(endpoint, headers=headers, json=payload,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 200:
                result = await resp.json()
                return "\n".join(b.get("text", "") for b in result.get("content", []) if b.get("type") == "text")
            else:
                error = await resp.text()
                logger.error(f"Anthropic Vision API error ({resp.status}): {error[:500]}")
                raise Exception(f"Anthropic Vision API 错误 ({resp.status}): {error[:200]}")

    # ==================== 认证头构建 ====================

    @staticmethod
    def _build_headers(api_key: str, auth_header: Optional[str], protocol: str) -> dict:
        """构建认证请求头"""
        headers = {"Content-Type": "application/json"}

        if auth_header:
            # 自定义认证头，如小米 MiMo 的 "api-key"
            headers[auth_header] = api_key
        elif protocol == "anthropic":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
        else:
            headers["Authorization"] = f"Bearer {api_key}"

        return headers

    # ==================== 测试连接 ====================

    @staticmethod
    async def test_connection(
        api_base: str, api_key: str, api_protocol: str,
        model: str,
        api_auth_header: str = "",
        timeout: int = 15
    ) -> Dict[str, Any]:
        """测试 API 连接"""
        try:
            headers = LLMClient._build_headers(api_key, api_auth_header, api_protocol)
            endpoint = f"{api_base.rstrip('/')}/messages" if api_protocol == "anthropic" else f"{api_base.rstrip('/')}/chat/completions"

            session = await LLMClient._get_session()

            # 先尝试 /models（仅 OpenAI 协议）
            if api_protocol != "anthropic":
                models_endpoint = f"{api_base.rstrip('/')}/models"
                async with session.get(models_endpoint, headers=headers,
                                       timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        models = [m.get("id", "") for m in data.get("data", [])[:10]]
                        return {"success": True, "message": "连接成功", "models": models}
                    elif resp.status in (401, 403):
                        err_text = await resp.text()
                        return {"success": False, "error": f"API Key 无效 (HTTP {resp.status}): {err_text[:150]}"}

            # 发 chat 测试请求
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 5
            }

            async with session.post(endpoint, headers=headers, json=payload,
                                    timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                    if resp.status == 200:
                        return {"success": True, "message": "连接成功", "models": []}
                    else:
                        err_text = await resp.text()
                        return {"success": False, "error": f"HTTP {resp.status}: {err_text[:200]}"}

        except Exception as e:
            return {"success": False, "error": str(e)}


def extract_json_from_llm_output(text: str) -> str:
    """从 LLM 输出中提取 JSON 字符串（统一三策略解析）

    策略1: ```json ... ```
    策略2: ``` ... ```（无 json 标记）
    策略3: 括号匹配提取（精确匹配最外层 JSON 结构）
    """
    import re
    text = text.strip()

    # 策略1: ```json ... ```
    if "```json" in text:
        try:
            return text.split("```json")[1].split("```")[0].strip()
        except (IndexError, ValueError):
            pass

    # 策略2: ``` ... ```
    if text.startswith("```"):
        content = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if content.endswith("```"):
            content = content[:-3]
        return content.strip()

    # 策略3: 精确括号匹配提取最外层 JSON
    for start_char, end_char in [("{", "}"), ("[", "]")]:
        start_idx = text.find(start_char)
        if start_idx != -1:
            # 用括号栈精确匹配最外层结构
            depth = 0
            in_string = False
            escape_next = False
            for i in range(start_idx, len(text)):
                c = text[i]
                if escape_next:
                    escape_next = False
                    continue
                if c == '\\' and in_string:
                    escape_next = True
                    continue
                if c == '"' and not escape_next:
                    in_string = not in_string
                    continue
                if in_string:
                    continue
                if c == start_char:
                    depth += 1
                elif c == end_char:
                    depth -= 1
                    if depth == 0:
                        return text[start_idx:i + 1].strip()

    # 兜底：返回原文
    return text
