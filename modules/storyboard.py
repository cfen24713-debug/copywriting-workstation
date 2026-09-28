"""
Module 3: 分镜生成器 - 文案拆分 + 镜头脚本适配
使用统一 LLMClient
"""
import json
import logging
from typing import Dict, Any
from config import LLM_CONFIG, load_llm_config
from prompts.de_ai import STORYBOARD_PROMPT
from .llm_client import LLMClient, extract_json_from_llm_output
from .prompt_manager import get_system_prompt

logger = logging.getLogger(__name__)


class StoryboardGenerator:
    """分镜脚本生成器 - 将文案拆分为可执行的视频分镜"""

    CAMERA_MOVEMENTS = ["固定镜头", "缓慢推近", "左右摇镜", "上下摇镜", "跟随运镜", "环绕运镜", "快速切换"]

    @staticmethod
    async def generate(
        copy_text: str, product_info: Dict[str, Any],
        platform: str, shot_count: int = 8,
        api_base: str = None, api_key: str = None,
        api_protocol: str = None,
        api_auth_header: str = None
    ) -> Dict[str, Any]:
        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return StoryboardGenerator._mock_storyboard(copy_text, platform, shot_count)

        info_lines = [f"- {k}: {v}" for k, v in product_info.items() if v]
        product_info_text = "\n".join(info_lines) if info_lines else "未提供"

        prompt = STORYBOARD_PROMPT.format(
            copy_text=copy_text, product_info=product_info_text,
            platform=platform, shot_count=shot_count)

        try:
            content = await LLMClient.chat(
                messages=[{"role": "user", "content": prompt}],
                system_prompt=get_system_prompt("m3", "storyboard",
                "你是一位拥有10年经验的短视频导演兼分镜师，曾执导300+条商业短视频。你的分镜脚本不是画面描述，而是可执行的拍摄指令——告诉摄影师怎么拍、剪辑师怎么剪。严格输出JSON格式。"),
                temperature=0.6, max_tokens=4000, response_json=True,
                api_base=api_base, api_key=api_key,
                api_protocol=api_protocol, api_auth_header=api_auth,
                model=load_llm_config()["model"]
            )
            content = extract_json_from_llm_output(content)
            storyboard = json.loads(content)
        except Exception as e:
            logger.error(f"Storyboard generation failed: {e}")
            raise

        storyboard.setdefault("total_duration", shot_count * 5)
        storyboard.setdefault("production_tips", {
            "overall_style": "自然真实", "music": "轻快节奏", "key_attention": "注意光线和画面稳定"
        })
        return storyboard

    @staticmethod
    def _mock_storyboard(copy_text: str, platform: str, shot_count: int) -> Dict[str, Any]:
        sentences = [s.strip() for s in copy_text.replace("！", "。").replace("？", "。").split("。") if s.strip()]
        sentences = sentences[:shot_count]
        shot_types = ["特写", "近景", "中景", "特写", "中景", "近景", "全景", "特写"]

        shots = []
        for i in range(min(shot_count, len(sentences) + 3)):
            narration = sentences[i] if i < len(sentences) else "(过渡画面)"
            shots.append({
                "number": i + 1, "duration": 3 if i == 0 else 5,
                "type": shot_types[i % len(shot_types)],
                "visual": f"镜头{i+1}画面描述（待AI生成）",
                "narration": narration,
                "camera": StoryboardGenerator.CAMERA_MOVEMENTS[i % len(StoryboardGenerator.CAMERA_MOVEMENTS)],
                "note": "注意光线和画面构图"
            })

        return {
            "total_duration": sum(s["duration"] for s in shots), "shots": shots,
            "production_tips": {
                "overall_style": f"{platform}平台风格 - 自然真实",
                "music": "根据内容节奏选择轻快/舒缓BGM",
                "key_attention": "① 前3秒必须有视觉钩子 ② 镜头切换与口播节奏一致 ③ 产品特写务必清晰"
            },
            "mock": True, "note": "请在 ⚙️ 设置中配置 API Key"
        }

    @staticmethod
    def format_storyboard_for_display(storyboard: Dict[str, Any]) -> str:
        lines = ["=" * 50, f"📋 分镜脚本 | 总时长: {storyboard.get('total_duration', 'N/A')}秒", "=" * 50, ""]
        for shot in storyboard.get("shots", []):
            lines.extend([
                f"━━━ 镜头 {shot['number']} ━━━",
                f"⏱ 时长: {shot.get('duration', 5)}秒",
                f"🎬 景别: {shot.get('type', '中景')}",
                f"📷 运镜: {shot.get('camera', '固定')}",
                f"🖼 画面: {shot.get('visual', '')}",
                f"🎙 口播: {shot.get('narration', '')}"
            ])
            if shot.get('note'): lines.append(f"💡 注意: {shot['note']}")
            lines.append("")

        tips = storyboard.get("production_tips", {})
        lines.extend(["=" * 50, "📌 制作建议", "=" * 50,
                       f"风格: {tips.get('overall_style', '')}",
                       f"配乐: {tips.get('music', '')}",
                       f"重点: {tips.get('key_attention', '')}"])
        if storyboard.get("mock"):
            lines.append(f"\n⚠️ {storyboard.get('note', '')}")
        return "\n".join(lines)
