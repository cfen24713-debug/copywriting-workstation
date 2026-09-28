"""
Module 1+2: 文案生成器 - 原创文案生成 & 对标文案改写
使用统一 LLMClient，同时支持 OpenAI 和 Anthropic 协议
"""
import json
import logging
from typing import Dict, Any
from config import LLM_CONFIG, load_llm_config
from .llm_client import LLMClient
from .prompt_manager import get_system_prompt

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一位拥有10年实战经验的新媒体文案创作总监。你写的文案不是"产品说明书"，而是"情绪触发器"——每个字都在为目标人群的心理痛点服务。你的文字像普通人写的，不像AI生成的。你深谙AIDA模型、PAS框架和4U法则，但从不机械套用——你把它们融进了每一句话的节奏里。"""


class CopyGenerator:
    """文案生成器 - 支持原创生成和对标改写"""

    ORIGINAL_COPY_PROMPT = """{platform_instruction}

【创作方法论 - 必须内化到每个字里】
- AIDA模型：注意→兴趣→欲望→行动，但不用"首先其次最后"的方式呈现
- PAS框架：痛点→放大→解决，让你的每个卖点都从用户的问题出发
- 情感曲线：开篇抓人→中间种草→高潮打动→结尾促动，情绪要有波峰波谷

现在请按照以下【去AI化写作规则】严格创作：

{de_ai_rules}

{user_template_section}

【创作自检清单 - 输出前必须逐项确认】
1. 开头3秒有钩子吗？（信息缺口/痛点刺激/效果前置）
2. 每个卖点都有具体场景或数据支撑吗？（不能只有"好用"）
3. 有情绪递进吗？（不能从头到尾一个调）
4. 有至少一个小缺点或适用人群限制吗？（增强可信度）
5. 结尾有明确CTA吗？（告诉用户下一步做什么）
6. 全程口语化，零AI痕迹吗？

请生成完整文案，只输出文案内容，不要任何解释说明。"""

    REWRITE_PROMPT = """你是一位顶级新媒体文案改写师，擅长将爆款文案的底层逻辑"移植"到新产品上——不是生硬替换关键词，而是理解原作的心理触发链，然后用你的产品重新演绎。

【对标文案分析 - 必须理解透彻再动笔】
{reference_analysis}

【爆款公式 - 这是骨架，不是皮肉】
{viral_formula}

【你的产品素材卡 - 这是新的皮肉】
{product_brief}

【目标平台】{platform}

【改写三原则】
1. 神似而形不似——保留爆款的情绪节奏和心理触发链，但换全新的表达方式
2. 产品即主角——每个细节必须换成你的产品，不能留对标文案的任何痕迹
3. 适配平台生态——同样一个故事，抖音要炸裂、小红书要精致、视频号要真诚、快手要直给

【去AI化规则 - 必须严格遵守】
{de_ai_rules}

【改写自检清单】
1. 保留了爆款的情绪曲线吗？（不能变成平铺直叙）
2. 每个钩子都换成了你产品的具体场景吗？
3. 对标文案的"信任阶梯"有没有在你的产品上重建？
4. CTA适合目标平台吗？
5. 读起来像一个人真心分享，不像AI批量生产？

请输出完整改写文案，只输出文案，不要解释。"""

    @staticmethod
    async def generate_original(
        product_brief: Dict[str, Any],
        platform: str,
        de_ai_rules: str,
        platform_instruction: str,
        user_template: str = "",
        api_base: str = None,
        api_key: str = None,
        api_protocol: str = None,
        api_auth_header: str = None
    ) -> str:
        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth_header = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return CopyGenerator._mock_copy(platform, "原创生成")

        # 格式化平台 user_template（安全替换，缺失字段留空）
        user_template_section = CopyGenerator._format_user_template(user_template, product_brief)

        prompt = CopyGenerator.ORIGINAL_COPY_PROMPT.format(
            platform_instruction=platform_instruction,
            de_ai_rules=de_ai_rules,
            user_template_section=user_template_section
        )

        return await CopyGenerator._call_llm(prompt, api_base, api_key, api_protocol,
                                             api_auth_header=api_auth_header,
                                             module_id="m1", slot="original")

    @staticmethod
    def _format_user_template(user_template: str, product_brief: Dict[str, Any]) -> str:
        """将平台 user_template 与 product_brief 安全合并。

        user_template 含 {visual_info}/{hook}/{selling_point} 等占位符；
        product_brief 是 InfoIntegrator 产出的结构化素材卡。
        缺失的占位符替换为空字符串，避免 KeyError。
        """
        if not user_template:
            # 无 user_template 时回退为原始素材卡 JSON
            return "【产品素材卡】\n" + json.dumps(product_brief, ensure_ascii=False, indent=2)

        class _SafeDict(dict):
            def __missing__(self, key):
                return ""

        # 从 product_brief 中提取各维度字段（兼容不同结构）
        brief_json = json.dumps(product_brief, ensure_ascii=False, indent=2)
        fields = _SafeDict(
            visual_info=brief_json,
            hook=CopyGenerator._extract_field(product_brief, ("hook", "anchor_suggestion", "引流钩子")),
            selling_point=CopyGenerator._extract_field(product_brief, ("selling_point", "core_selling_point", "核心卖点")),
            pain_point=CopyGenerator._extract_field(product_brief, ("pain_point", "pain_points", "用户痛点")),
            target_user=CopyGenerator._extract_field(product_brief, ("target_user", "target_audience", "目标人群")),
            use_scene=CopyGenerator._extract_field(product_brief, ("use_scene", "usage_scenario", "使用场景")),
            experience=CopyGenerator._extract_field(product_brief, ("experience", "user_experience", "使用体验")),
            brand_backing=CopyGenerator._extract_field(product_brief, ("brand_backing", "brand_credibility", "品牌背书")),
        )

        try:
            return user_template.format_map(fields)
        except (ValueError, KeyError):
            # 格式化失败时回退
            return user_template + "\n\n【产品素材卡】\n" + brief_json

    @staticmethod
    def _extract_field(data: dict, keys: tuple) -> str:
        """从嵌套 dict 中按候选 key 列表提取字段，返回字符串。"""
        for k in keys:
            if k in data and data[k]:
                v = data[k]
                return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        # 深度搜索一层
        for v in data.values():
            if isinstance(v, dict):
                for k in keys:
                    if k in v and v[k]:
                        val = v[k]
                        return val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
        return ""

    @staticmethod
    async def rewrite_from_reference(
        reference_text: str,
        reference_analysis: str,
        viral_formula: str,
        product_brief: Dict[str, Any],
        platform: str,
        de_ai_rules: str,
        api_base: str = None,
        api_key: str = None,
        api_protocol: str = None,
        api_auth_header: str = None
    ) -> str:
        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth_header = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return CopyGenerator._mock_copy(platform, "对标改写")

        prompt = CopyGenerator.REWRITE_PROMPT.format(
            reference_analysis=reference_analysis,
            viral_formula=viral_formula,
            product_brief=json.dumps(product_brief, ensure_ascii=False, indent=2),
            platform=platform,
            de_ai_rules=de_ai_rules
        )

        return await CopyGenerator._call_llm(prompt, api_base, api_key, api_protocol,
                                             api_auth_header=api_auth_header, temperature=0.85,
                                             module_id="m2", slot="rewrite")

    @staticmethod
    async def _call_llm(prompt: str, api_base: str, api_key: str,
                        api_protocol: str = "openai", temperature: float = 0.8,
                        api_auth_header: str = None,
                        module_id: str = "m1", slot: str = "original") -> str:
        api_auth = api_auth_header or load_llm_config().get("api_auth_header", "")
        try:
            return await LLMClient.chat(
                messages=[{"role": "user", "content": prompt}],
                system_prompt=get_system_prompt(module_id, slot, SYSTEM_PROMPT),
                temperature=temperature,
                max_tokens=load_llm_config()["max_tokens"],
                api_base=api_base,
                api_key=api_key,
                api_protocol=api_protocol,
                api_auth_header=api_auth,
                model=load_llm_config()["model"]
            )
        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            raise

    @staticmethod
    def _mock_copy(platform: str, mode: str) -> str:
        return f"""[{mode} - 模拟文案]

这是一个{platform}平台的模拟产品文案。

⚠️ 请在 ⚙️ 设置中配置 API Key 以启用AI文案生成。
支持 OpenAI 兼容协议和 Anthropic 协议。"""
