"""
Module 3: 文案优化器 - 自有文案智能优化
使用统一 LLMClient
"""
import logging
from typing import Dict, Any
from config import LLM_CONFIG, load_llm_config
from prompts.de_ai import COPY_OPTIMIZATION_PROMPT, DE_AI_RULES
from .llm_client import LLMClient
from .prompt_manager import get_system_prompt

logger = logging.getLogger(__name__)


class CopyOptimizer:
    """文案优化器 - 缩减冗余、优化表达、修正偏差"""

    @staticmethod
    async def optimize(
        original_copy: str, product_info: Dict[str, Any],
        api_base: str = None, api_key: str = None,
        api_protocol: str = None,
        api_auth_header: str = None
    ) -> Dict[str, Any]:
        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return CopyOptimizer._mock_optimization(original_copy)

        info_lines = [f"- {k}: {v}" for k, v in product_info.items() if v]
        product_info_text = "\n".join(info_lines) if info_lines else "未提供"

        prompt = COPY_OPTIMIZATION_PROMPT.format(
            original_copy=original_copy, product_info=product_info_text)
        full_prompt = prompt + f"\n\n【去AI化写作规则 - 必须严格遵守】\n{DE_AI_RULES}"

        try:
            content = await LLMClient.chat(
                messages=[{"role": "user", "content": full_prompt}],
                system_prompt=get_system_prompt("m3", "optimize",
                "你是一位文案诊断医生，拥有10年新媒体文案优化经验。你的方法论不是改改措辞，而是先诊断再开方——先给文案做5维体检，再逐项优化。全程口语化，像真人写的。"),
                temperature=0.7, max_tokens=load_llm_config()["max_tokens"],
                api_base=api_base, api_key=api_key,
                api_protocol=api_protocol, api_auth_header=api_auth,
                model=load_llm_config()["model"]
            )
            return CopyOptimizer._parse_optimization_result(content, original_copy)
        except Exception as e:
            logger.error(f"Optimization failed: {e}")
            raise

    @staticmethod
    def _parse_optimization_result(content: str, original: str) -> Dict[str, Any]:
        result = {"original": original, "optimized": content,
                  "changes": {"redundancy_removed": 0, "expression_improved": 0, "logic_improved": 0}}

        # 尝试多种分隔符匹配优化后文案
        optimized_part = None
        separators = ["【优化后文案】", "[优化后文案]", "**优化后文案**", "优化后文案：", "优化后文案:"]
        for sep in separators:
            if sep in content:
                parts = content.split(sep)
                if len(parts) > 1:
                    optimized_part = parts[1]
                    break

        if optimized_part:
            # 尝试移除说明部分
            note_separators = ["【优化说明】", "[优化说明]", "**优化说明**", "优化说明：", "优化说明:"]
            for note_sep in note_separators:
                if note_sep in optimized_part:
                    optimized_part = optimized_part.split(note_sep)[0]
                    break

            # 移除 --- 分隔线
            optimized_part = optimized_part.replace("---", "").strip()
            if optimized_part:
                result["optimized"] = optimized_part

        return result

    @staticmethod
    def _mock_optimization(original: str) -> Dict[str, Any]:
        return {
            "original": original,
            "optimized": f"[模拟优化]\n{original}\n\n---\n⚠️ 请在 ⚙️ 设置中配置 API Key。",
            "changes": {"redundancy_removed": 0, "expression_improved": 0, "logic_improved": 0},
            "mock": True
        }
