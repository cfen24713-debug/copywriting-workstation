"""
全场景智能产品文案创作工作流 - 主应用
FastAPI 后端，路由按业务模块拆分到 routers/ 包
"""
import os
import sys
import logging
from contextlib import asynccontextmanager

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
from modules.security import (
    LOCAL_TOKEN_HEADER,
    cleanup_old_uploads,
    has_valid_local_token,
    is_allowed_host,
    is_allowed_origin,
)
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
@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup/shutdown hooks (replaces deprecated on_event handlers)."""
    removed = cleanup_old_uploads(UPLOAD_DIR)
    if removed:
        logger.info("已清理 %s 个过期上传文件", removed)
    try:
        yield
    finally:
        await LLMClient.close_session()


app = FastAPI(
    title=APP_NAME,
    description="支持产品图文自主生成、热门文案对标改写、自有文案优化迭代、多平台差异化适配",
    version=APP_VERSION,
    lifespan=lifespan,
)


@app.middleware("http")
async def local_service_guard(request: Request, call_next):
    """Protect the loopback service from cross-site and rebinding attacks.

    - Host must be a loopback name (blocks DNS rebinding to 127.0.0.1).
    - Browser Origin, when present, must also be loopback.
    - /api and /uploads additionally require the per-process local token
      injected into the index page; a malicious website cannot read it.
    """
    if not is_allowed_host(request.headers.get("host")):
        return JSONResponse({"success": False, "error": "非法 Host"}, status_code=403)
    if not is_allowed_origin(request.headers.get("origin")):
        return JSONResponse({"success": False, "error": "非法 Origin"}, status_code=403)
    if request.url.path.startswith(("/api/", "/uploads/")):
        if not has_valid_local_token(request.headers.get(LOCAL_TOKEN_HEADER)):
            return JSONResponse(
                {"success": False, "error": "缺少或无效的本地访问令牌"},
                status_code=403,
            )
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response

# 静态资源
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


# ==================== 全局异常处理 ====================

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """统一 HTTPException 响应结构，与系统 {success, error} 约定一致"""
    return JSONResponse({"success": False, "error": str(exc.detail)}, status_code=exc.status_code)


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
    print("\n  访问地址: http://127.0.0.1:8877")
    print(f"  上传目录: {UPLOAD_DIR}")
    print(f"  输出目录: {OUTPUT_DIR}")
    print(f"  LLM配置: {'已配置' if LLM_CONFIG.get('api_key') else '未配置（使用模拟模式）'}")
    print("\n  四大核心能力:")
    print("    1. 图文信息智能整合 → 自动生成原创文案")
    print("    2. 对标热门文案适配 → 二次创作爆款文案")
    print("    3. 自有文案智能优化 → 文案+分镜一体化")
    print("    4. 多平台差异化适配 → 全程去除AI痕迹")
    print("\n" + "=" * 60)

    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=8877,
        reload=False,
        log_level="info",
    )
