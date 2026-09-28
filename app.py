"""
全场景智能产品文案创作工作流 - 主应用
FastAPI 后端，路由按业务模块拆分到 routers/ 包
"""
import os
import sys
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
import uvicorn

from config import (
    BASE_DIR, UPLOAD_DIR, OUTPUT_DIR, LLM_CONFIG,
    APP_NAME, APP_VERSION,
)
from modules.llm_client import LLMClient
from routers import pages, copy, rewrite, optimize, adapt, media, system

# ==================== 日志配置 ====================
# 桌面/打包模式：只写文件（避免弹出黑色终端窗口）；普通控制台模式：同时输出到屏幕和文件，
# 保证任何模式下出问题都可回溯。桌面模式日志在数据目录，普通模式在项目 logs/ 目录。
from logging.handlers import RotatingFileHandler

if sys.stdout is None or getattr(sys, 'frozen', False) or os.environ.get('CW_CONFIG_FILE'):
    _LOG_DIR = os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), 'CopywritingWorkstation')
    _LOG_HANDLERS = []  # 桌面模式无控制台
else:
    _LOG_DIR = os.path.join(BASE_DIR, 'logs')
    _LOG_HANDLERS = [logging.StreamHandler()]  # 普通模式保留屏幕输出
os.makedirs(_LOG_DIR, exist_ok=True)
_LOG_FILE = os.path.join(_LOG_DIR, 'backend.log')
_LOG_HANDLERS.append(RotatingFileHandler(
    _LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=3, encoding='utf-8'))
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=_LOG_HANDLERS,
    force=True,
)
logger = logging.getLogger(__name__)
logger.info('日志文件: %s', _LOG_FILE)

# ==================== 目录初始化 ====================
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==================== FastAPI 应用 ====================
app = FastAPI(
    title=APP_NAME,
    description="支持产品图文自主生成、热门文案对标改写、自有文案优化迭代、多平台差异化适配",
    version=APP_VERSION,
)

# 静态资源
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


# ==================== 全局异常处理 ====================

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """统一 HTTPException 响应结构，与系统 {success, error} 约定一致"""
    return JSONResponse({"success": False, "error": str(exc.detail)}, status_code=exc.status_code)


@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时清理复用的 HTTP 连接池"""
    await LLMClient.close_session()


# ==================== 注册路由 ====================
app.include_router(pages.router)
app.include_router(copy.router)
app.include_router(rewrite.router)
app.include_router(optimize.router)
app.include_router(adapt.router)
app.include_router(media.router)
app.include_router(system.router)


# ==================== 启动 ====================
if __name__ == "__main__" and not os.environ.get('CW_CONFIG_FILE'):
    print("=" * 60)
    print(f"  {APP_NAME} v{APP_VERSION}")
    print("=" * 60)
    print(f"\n  访问地址: http://127.0.0.1:8877")
    print(f"  上传目录: {UPLOAD_DIR}")
    print(f"  输出目录: {OUTPUT_DIR}")
    print(f"  LLM配置: {'已配置' if LLM_CONFIG.get('api_key') else '未配置（使用模拟模式）'}")
    print(f"\n  四大核心能力:")
    print(f"    1. 图文信息智能整合 → 自动生成原创文案")
    print(f"    2. 对标热门文案适配 → 二次创作爆款文案")
    print(f"    3. 自有文案智能优化 → 文案+分镜一体化")
    print(f"    4. 多平台差异化适配 → 全程去除AI痕迹")
    print(f"\n" + "=" * 60)

    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=8877,
        reload=False,
        log_level="info",
    )
