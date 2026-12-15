# -*- coding: utf-8 -*-
"""
智能文案工作台 · 最小冒烟测试（体检修复 A-3）
------------------------------------------------
目标：不依赖真实 API Key、不访问外网，快速验证
  1. 应用可导入、全部路由正常注册（防止重构后路由静默丢失）
  2. M1~M4 模块级模型配置可用
  3. ffmpeg 能力探测返回结构正确
  4. 【安全回归】上传文件名路径穿越被清洗
  5. 【健壮性回归】generate-copy 空产品信息返回 400 而非静默 mock

运行：
    python scripts/smoke_test.py
    或  python -m unittest scripts.smoke_test -v
"""
import os
import sys
import types
import unittest

# 把项目根目录（scripts 的上一级）加入导入路径
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class AppBootTest(unittest.TestCase):
    """应用装配与路由注册"""

    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module
        cls.app = app_module.app
        cls.spec = cls.app.openapi()["paths"]

    def test_app_importable(self):
        from fastapi import FastAPI
        self.assertIsInstance(self.app, FastAPI)

    def test_route_count_stable(self):
        # v2.4.0 基线：37 个 URL 路径、41 个 HTTP operation（含同路径多方法）
        paths = self.spec
        self.assertEqual(len(paths), 37, f"路径数变化: {len(paths)}")
        operations = 0
        for item in paths.values():
            operations += sum(1 for m in item if m in ("get", "post", "put", "delete", "patch"))
        self.assertEqual(operations, 41, f"端点数变化: {operations}")

    def test_key_endpoints_present(self):
        must_have = [
            "/api/generate-copy", "/api/analyze-image",
            "/api/analyze-video", "/api/analyze-video-url", "/api/video-ffmpeg-status",
            "/api/module-configs", "/api/module-configs/{module_id}",
            "/api/product-search", "/api/prompt-config", "/api/prompt-config/{module_id}",
            "/api/transcribe-media", "/api/transcribe-url",
        ]
        for path in must_have:
            self.assertIn(path, self.spec, f"缺少端点 {path}")


class ModuleConfigTest(unittest.TestCase):
    """M1~M4 模块级模型配置"""

    def test_list_returns_m1_to_m4(self):
        from config import list_module_configs, MODULE_IDS
        modules = list_module_configs()
        ids = [m.get("module_id") or m.get("id") for m in modules]
        for mid in MODULE_IDS:
            self.assertIn(mid, ids, f"模块配置缺少 {mid}")

    def test_get_m1_returns_config_dict(self):
        from config import get_module_config
        cfg = get_module_config("m1")
        self.assertIsInstance(cfg, dict)
        # default 模式合并全局后应能给出模型字段
        self.assertIn("model", cfg)


class FFmpegStatusTest(unittest.TestCase):
    """ffmpeg 能力探测结构"""

    def test_status_shape(self):
        from modules.video_analyzer import check_ffmpeg_available
        status = check_ffmpeg_available()
        self.assertIn("available", status)
        self.assertIsInstance(status["available"], bool)
        self.assertIn("message", status)


class UploadSecurityTest(unittest.TestCase):
    """【安全回归】上传文件名清洗，防路径穿越"""

    def test_basename_and_contained(self):
        from routers.media import safe_upload_path, UPLOAD_DIR
        evil = types.SimpleNamespace(filename="../../../../etc/evil.mp4")
        save_path, safe_name = safe_upload_path(evil, "video")
        # 文件名中不得残留目录分隔符或父级跳转
        self.assertNotIn("..", safe_name)
        self.assertNotIn("/", safe_name)
        self.assertNotIn("\\", safe_name)
        self.assertTrue(safe_name.endswith("evil.mp4"))
        # 最终绝对路径必须仍在上传目录内
        abs_save = os.path.abspath(save_path)
        abs_root = os.path.abspath(UPLOAD_DIR)
        self.assertTrue(abs_save.startswith(abs_root + os.sep))

    def test_empty_filename_safe(self):
        from routers.media import safe_upload_path
        save_path, safe_name = safe_upload_path(types.SimpleNamespace(filename=None), "media")
        self.assertTrue(os.path.abspath(save_path).startswith(
            os.path.abspath(os.path.join(ROOT, "uploads")) + os.sep))


class EmptyInputHttpTest(unittest.TestCase):
    """【HTTP 回归】空产品信息应被 400 拦截（不静默产出 mock）"""

    @classmethod
    def setUpClass(cls):
        from app import app
        from fastapi.testclient import TestClient
        from modules.security import LOCAL_API_TOKEN, LOCAL_TOKEN_HEADER
        cls.client = TestClient(app, headers={LOCAL_TOKEN_HEADER: LOCAL_API_TOKEN})

    def test_generate_copy_empty_400(self):
        resp = self.client.post("/api/generate-copy", json={})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json().get("success", True))

    def test_batch_generate_empty_400(self):
        resp = self.client.post("/api/batch-generate-v2",
                                json={"platforms": ["抖音"], "product_brief": {}})
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
