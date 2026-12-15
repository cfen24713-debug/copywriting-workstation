"""页面路由"""
import os

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from config import BASE_DIR, APP_VERSION
from modules.security import LOCAL_API_TOKEN

router = APIRouter()
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")


@router.get("/", response_class=HTMLResponse)
async def index():
    """主页面"""
    index_path = os.path.join(TEMPLATES_DIR, "index.html")
    with open(index_path, "r", encoding="utf-8") as f:
        html_content = f.read()
    html_content = html_content.replace("<!--APP_VERSION-->", f"v{APP_VERSION}")
    html_content = html_content.replace("<!--CW_LOCAL_TOKEN-->", LOCAL_API_TOKEN)
    return HTMLResponse(content=html_content)
