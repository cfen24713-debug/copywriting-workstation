"""
Module 1: 图文信息智能整合 - 产品图片分析与信息结构化
使用统一 LLMClient，同时支持 OpenAI 和 Anthropic 协议
"""
import os
import base64
import json
import logging
from io import BytesIO
from typing import Optional, Dict, Any, List
from PIL import Image
from config import LLM_CONFIG, load_llm_config
from .llm_client import LLMClient, extract_json_from_llm_output
from .prompt_manager import get_system_prompt

logger = logging.getLogger(__name__)


class ImageAnalyzer:
    """产品图片分析器 - 多模态视觉识别与信息提取"""

    VISION_PROMPT = None  # 运行时从 de_ai 加载

    @staticmethod
    def _get_vision_prompt():
        if ImageAnalyzer.VISION_PROMPT is None:
            from prompts.de_ai import VISION_ANALYSIS_EXPERT_PROMPT
            ImageAnalyzer.VISION_PROMPT = VISION_ANALYSIS_EXPERT_PROMPT
        return ImageAnalyzer.VISION_PROMPT

    @staticmethod
    def _build_vision_prompt() -> str:
        """视觉任务 prompt = 用户自定义/技能(前置校正) + 内置视觉分析任务"""
        base = ImageAnalyzer._get_vision_prompt()
        extra = get_system_prompt("m1", "vision", "")
        return (extra + "\n\n" + base) if extra else base

    # 超大图压缩阈值：长边像素上限、触发压缩的字节、压缩后目标字节
    MAX_LONG_EDGE = 2048
    COMPRESS_TRIGGER_BYTES = 2 * 1024 * 1024
    MAX_COMPRESSED_BYTES = 2 * 1024 * 1024

    @staticmethod
    def _load_image_for_vision(image_path: str):
        """读取图片并在送视觉模型前压缩，返回 (bytes, mime, info)。
        小图原样返回；超大图等比缩放到长边 <=2048 并转 JPEG，逐级降质量到 <=2MB。
        任何处理失败都安全回退原图，绝不阻断识别。"""
        with open(image_path, "rb") as f:
            raw_bytes = f.read()
        ext = os.path.splitext(image_path)[1].lower()
        mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                    ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp"}
        orig_mime = mime_map.get(ext, "image/jpeg")
        info = {"orig_bytes": len(raw_bytes), "orig_mime": orig_mime}
        try:
            im = Image.open(BytesIO(raw_bytes))
            im.load()
            w, h = im.size
            info["orig_size"] = [w, h]
            if len(raw_bytes) <= ImageAnalyzer.COMPRESS_TRIGGER_BYTES and max(w, h) <= ImageAnalyzer.MAX_LONG_EDGE:
                return raw_bytes, orig_mime, info
            # 等比缩放
            scale = min(1.0, ImageAnalyzer.MAX_LONG_EDGE / float(max(w, h)))
            if scale < 1.0:
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
            # 扁平化到 RGB（透明通道铺白底，兼容调色板/CMYK/GIF 首帧）
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                rgba = im.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            data = raw_bytes
            for quality in (88, 80, 72, 64, 56):
                buf = BytesIO()
                im.save(buf, "JPEG", quality=quality, optimize=True)
                data = buf.getvalue()
                if len(data) <= ImageAnalyzer.MAX_COMPRESSED_BYTES:
                    break
            info.update(compressed=True, new_bytes=len(data), new_size=list(im.size))
            return data, "image/jpeg", info
        except Exception as e:
            logger.warning(f"图片压缩失败，回退原图: {e}")
            return raw_bytes, orig_mime, info

    @staticmethod
    async def analyze_image(image_path: str, api_base: str = None, api_key: str = None,
                            api_protocol: str = None, api_auth_header: str = None,
                            vision_model: str = None, user_hint: str = None) -> Dict[str, Any]:
        if not os.path.exists(image_path):
            return {"error": "图片文件不存在", "visual_description": ""}

        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth_header = api_auth_header or load_llm_config().get("api_auth_header", "")
        model = vision_model or load_llm_config()["vision_model"]

        if not api_key:
            return ImageAnalyzer._mock_analysis(image_path)

        # 送视觉模型前压缩超大图，避免 base64 payload 过大触发 413 / 超时
        image_bytes, mime_type, img_info = ImageAnalyzer._load_image_for_vision(image_path)
        image_data = base64.b64encode(image_bytes).decode("utf-8")
        if img_info.get("compressed"):
            logger.info("图片压缩 %s%s %dKB -> %s %dKB",
                        img_info.get("orig_size"), img_info.get("orig_mime", ""),
                        img_info.get("orig_bytes", 0) // 1024,
                        img_info.get("new_size"), img_info.get("new_bytes", 0) // 1024)

        try:
            _base_prompt = ImageAnalyzer._build_vision_prompt()
            if user_hint and user_hint.strip():
                vision_prompt = (f"【已掌握的产品参考信息，请优先据此校正识别结论、避免认错产品；若与图片明显冲突则以图片为准】\n{user_hint.strip()}\n\n" + _base_prompt)
            else:
                vision_prompt = _base_prompt
            description = await LLMClient.vision(
                image_base64=image_data,
                mime_type=mime_type,
                prompt=vision_prompt,
                api_base=api_base,
                api_key=api_key,
                api_protocol=api_protocol,
                api_auth_header=api_auth_header,
                model=model
            )
            return {"success": True, "visual_description": description, "model_used": model}
        except Exception as e:
            logger.error(f"Image analysis failed: {e}")
            raise

    @staticmethod
    def _mock_analysis(image_path: str) -> Dict[str, Any]:
        filename = os.path.basename(image_path)
        return {
            "success": True,
            "visual_description": f"[模拟视觉分析] 已加载产品图片: {filename}\n请配置LLM API Key以启用AI视觉识别功能。",
            "model_used": "mock",
            "note": "请在 ⚙️ 设置中配置 API Key"
        }


class InfoIntegrator:
    """信息整合器 - 将图片分析结果与用户输入的产品信息结构化整合"""

    INTEGRATION_PROMPT = None  # 运行时从 de_ai 加载

    @staticmethod
    def _get_integration_prompt():
        if InfoIntegrator.INTEGRATION_PROMPT is None:
            from prompts.de_ai import INFO_INTEGRATION_EXPERT_PROMPT
            InfoIntegrator.INTEGRATION_PROMPT = INFO_INTEGRATION_EXPERT_PROMPT
        return InfoIntegrator.INTEGRATION_PROMPT

    @staticmethod
    async def integrate(visual_info: str, product_dimensions: dict,
                        api_base: str = None, api_key: str = None,
                        api_protocol: str = None, api_auth_header: str = None) -> Dict[str, Any]:
        api_base = api_base or load_llm_config()["api_base"]
        api_key = api_key or load_llm_config()["api_key"]
        api_protocol = api_protocol or load_llm_config().get("api_protocol", "openai")
        api_auth_header = api_auth_header or load_llm_config().get("api_auth_header", "")

        if not api_key:
            return InfoIntegrator._mock_integration(visual_info, product_dimensions)

        dims_text = "\n".join([f"- {k}: {v}" for k, v in product_dimensions.items() if v])
        prompt = InfoIntegrator._get_integration_prompt().format(
            visual_info=visual_info, product_dimensions=dims_text)

        try:
            content = await LLMClient.chat(
                messages=[{"role": "user", "content": prompt}],
                system_prompt=get_system_prompt("m1", "integrate",
                "你是一位拥有15年消费品行业经验的产品文案策略总监。输出严格 JSON 格式。你的分析必须基于消费心理学，每个结论都要有'为什么'。"),
                temperature=0.7,
                max_tokens=2000,
                response_json=True,
                api_base=api_base,
                api_key=api_key,
                api_protocol=api_protocol,
                api_auth_header=api_auth_header,
                model=load_llm_config()["model"]
            )
            # 尝试解析 JSON（统一解析逻辑）
            content = extract_json_from_llm_output(content)
            return json.loads(content)
        except Exception as e:
            logger.error(f"Integration failed: {e}")
            raise

    @staticmethod
    def _mock_integration(visual_info: str, product_dimensions: dict) -> Dict[str, Any]:
        return {
            "product_profile": {"one_liner": "产品定位（待AI生成）", "core_advantage": "核心优势（待AI生成）"},
            "copy_angles": [{"angle_name": "切入点（待AI生成）", "hook_line": "钩子话术（待AI生成）",
                            "target_emotion": "惊喜", "narrative_brief": "叙事脉络（待AI生成）"}],
            "key_messages": ["请配置LLM API Key启用智能整合"],
            "tone_guide": "自然真实分享感",
            "risk_points": ["避免过度营销"],
            "differentiation": "请配置LLM API Key"
        }
