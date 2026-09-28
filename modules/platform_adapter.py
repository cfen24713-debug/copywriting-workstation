"""
Module 2+4: 平台适配器 - 对标分析 & 多平台差异化适配
使用统一 LLMClient
"""
import json
import logging
from typing import Dict, Any
from config import LLM_CONFIG, PLATFORM_FEATURES, load_llm_config
from prompts.de_ai import REFERENCE_ANALYSIS_PROMPT, DE_AI_RULES
from .llm_client import LLMClient, extract_json_from_llm_output
from .prompt_manager import get_system_prompt

logger = logging.getLogger(__name__)


class PlatformAdapter:
    """平台适配器 - 对标文案分析与跨平台适配"""

    @staticmethod
    async def analyze_reference(reference_text: str,
                                api_base: str = None, api_key: str = None,
                                api_protocol: str = None,
                                api_auth_header: str = None) -> Dict[str, Any]:
        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return PlatformAdapter._mock_analysis(reference_text)

        prompt = REFERENCE_ANALYSIS_PROMPT.format(reference_text=reference_text)

        try:
            content = await LLMClient.chat(
                messages=[{"role": "user", "content": prompt}],
                system_prompt=get_system_prompt("m2", "analyze",
                "你是一位新媒体爆款文案逆向工程师，专门拆解月销千万级带货文案的底层逻辑。你不是看人家怎么写，而是看人家为什么能火。输出 JSON 格式。"),
                temperature=0.4,
                max_tokens=3000,
                response_json=True,
                api_base=api_base, api_key=api_key,
                api_protocol=api_protocol, api_auth_header=api_auth,
                model=load_llm_config()["model"]
            )
            content = extract_json_from_llm_output(content)
            return json.loads(content)
        except Exception as e:
            logger.error(f"Reference analysis failed: {e}")
            raise

    @staticmethod
    def _mock_analysis(text: str) -> Dict[str, Any]:
        return {
            "surface_structure": {
                "narrative_arc": "叙事弧线分析（待AI生成）",
                "rhythm_pattern": "话术节奏分析（待AI生成）",
                "punctuation_strategy": "标点策略分析（待AI生成）"
            },
            "psychology_chain": {
                "attention_hook": "注意力钩子机制（待AI生成）",
                "trust_ladder": ["信任递进步骤（待AI生成）"],
                "emotion_curve": "情绪曲线（待AI生成）",
                "social_currency": "社交货币类型（待AI生成）"
            },
            "conversion_funnel": {
                "stop_design": "停留设计（待AI生成）",
                "read_push": "阅读推进（待AI生成）",
                "decision_push": "决策推动（待AI生成）",
                "action_trigger": "行动触发（待AI生成）"
            },
            "viral_formula": {
                "template": "爆款公式模板（待AI生成）",
                "must_have": ["必要条件（待AI生成）"],
                "nice_to_have": ["加分项（待AI生成）"],
                "best_for": "适用产品/人群（待AI生成）"
            },
            "risk_warning": ["风险预警（待AI生成）"],
            "replicable_elements": ["可复刻要素（待AI生成）"]
        }

    @staticmethod
    def get_platform_style_guide(platform: str) -> Dict[str, Any]:
        return PLATFORM_FEATURES.get(platform, PLATFORM_FEATURES["小红书"])

    @staticmethod
    async def adapt_for_platform(
        copy_text: str, source_platform: str, target_platform: str,
        api_base: str = None, api_key: str = None,
        api_protocol: str = None,
        api_auth_header: str = None
    ) -> str:
        if source_platform == target_platform:
            return copy_text

        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return f"[跨平台适配]\n原文案({source_platform}) → ({target_platform})\n请在 ⚙️ 设置中配置 API Key。"

        source_style = PLATFORM_FEATURES.get(source_platform, {})
        target_style = PLATFORM_FEATURES.get(target_platform, {})

        _m4_extra = get_system_prompt("m4", "adapt", "")
        _m4_prefix = (_m4_extra + "\n\n") if _m4_extra else ""
        prompt = _m4_prefix + f"""你是一位跨平台文案适配专家，精通抖音、小红书、视频号、快手四大平台的内容生态差异。你不是简单换词汇，而是理解每个平台的用户心理和内容消费习惯，重新组织叙事方式。

请将以下{source_platform}风格的文案，改写为{target_platform}风格的文案。

【原文案】
{copy_text}

【源平台风格】{source_platform}
- 节奏：{source_style.get('tone', '')}
- 结构：{source_style.get('structure', '')}
- 风格：{source_style.get('style', '')}

【目标平台风格】{target_platform}
- 节奏：{target_style.get('tone', '')}
- 结构：{target_style.get('structure', '')}
- 风格：{target_style.get('style', '')}

【适配原则 - 必须逐条遵循】
1. 保留核心信息和卖点——但表达方式必须换成本地化话术
2. 适配目标平台的叙事节奏——不是减速/加速，而是换一种节奏类型
3. 调整信任构建方式——抖音靠数据冲击，小红书靠真实细节，视频号靠时间验证，快手靠效果直给
4. 改写CTA——每个平台的行动指令习惯不同
5. 口语化、接地气、无AI痕迹
6. 只输出改写后的文案，不要解释

【去AI化规则 - 必须严格遵守】
{DE_AI_RULES}"""

        try:
            return await LLMClient.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.8, max_tokens=3000,
                api_base=api_base, api_key=api_key,
                api_protocol=api_protocol, api_auth_header=api_auth,
                model=load_llm_config()["model"]
            )
        except Exception as e:
            raise
