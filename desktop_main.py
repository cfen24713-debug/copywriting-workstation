"""
智能文案工作台 - Windows 桌面应用入口
使用 pywebview 嵌入式窗口 + subprocess 启动 FastAPI 后端
所有后端进程输出重定向到文件，绝不弹出控制台窗口
"""
import os
import sys
import json
import time
import socket
import logging
import subprocess
from pathlib import Path

# ==================== 第一道防线：重定向 stdout/stderr ====================
# 在任何其他代码运行之前，先堵死控制台输出
IS_FROZEN = getattr(sys, 'frozen', False)

if IS_FROZEN:
    # 打包模式：stdout/stderr 全部丢弃（连 uvicorn 的内部输出都不会触发控制台分配）
    _devnull = open(os.devnull, 'w', encoding='utf-8', errors='replace')
    sys.stdout = _devnull
    sys.stderr = _devnull
    # 同时设置环境变量，防止 Python 的 subprocess 模块为子进程分配控制台
    os.environ['PYTHONIOENCODING'] = 'utf-8'

# ==================== 路径配置 ====================
if IS_FROZEN:
    APP_ROOT = Path(sys._MEIPASS)
    EXE_DIR = Path(sys.executable).parent
else:
    APP_ROOT = Path(__file__).parent
    EXE_DIR = APP_ROOT

# 用户数据目录（AppData）
APP_DATA_DIR = Path(os.environ.get('APPDATA', Path.home() / 'AppData' / 'Roaming')) / 'CopywritingWorkstation'
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

UPLOAD_DIR = APP_DATA_DIR / 'uploads'
OUTPUT_DIR = APP_DATA_DIR / 'output'
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

CONFIG_FILE = APP_DATA_DIR / 'llm_config.json'

PORT = 8877

# 版本号（从 config 单点导入；打包时 config.py 已在 datas 中）
try:
    sys.path.insert(0, str(APP_ROOT))
    from config import APP_NAME, APP_VERSION
except Exception:
    APP_NAME, APP_VERSION = "智能文案工作台", "2.4.0"

# ==================== 日志 ====================
LOG_FILE = APP_DATA_DIR / 'app.log'

_log_handlers = [logging.FileHandler(str(LOG_FILE), encoding='utf-8')]
if not IS_FROZEN:
    _log_handlers.append(logging.StreamHandler(sys.stdout))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=_log_handlers
)
logger = logging.getLogger('desktop_main')


def find_free_port(start: int = 8877, max_tries: int = 10) -> int:
    """查找可用端口"""
    for port in range(start, start + max_tries):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(('127.0.0.1', port))
            s.close()
            return port
        except OSError:
            continue
    return start


def check_port(port: int) -> bool:
    """检查端口是否已被占用"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect(('127.0.0.1', port))
        s.close()
        return True
    except Exception:
        return False


def kill_port_process(port: int):
    """强制杀掉占用指定端口的进程"""
    try:
        result = subprocess.run(
            f'netstat -ano | findstr :{port} | findstr LISTENING',
            shell=True, capture_output=True, text=True,
            # 关键：不创建控制台窗口
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if result.stdout.strip():
            pid = result.stdout.strip().split()[-1]
            subprocess.run(
                f'taskkill /PID {pid} /F',
                shell=True, capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            logger.info(f"Killed process on port {port}, PID={pid}")
    except Exception as e:
        logger.warning(f"Failed to kill port {port}: {e}")


def ensure_config_exists():
    """确保配置文件存在于 AppData 目录"""
    if not CONFIG_FILE.exists():
        default_config = {
            "profiles": {
                "默认配置": {
                    "api_protocol": "openai",
                    "api_base": "https://api.openai.com/v1",
                    "api_key": "",
                    "api_auth_header": "",
                    "model": "gpt-4o",
                    "vision_model": "gpt-4o",
                    "temperature": 0.8,
                    "max_tokens": 4096
                }
            },
            "active": "默认配置"
        }
        with open(str(CONFIG_FILE), 'w', encoding='utf-8') as f:
            json.dump(default_config, f, ensure_ascii=False, indent=2)
        logger.info(f"Created default config at {CONFIG_FILE}")


class DesktopApp:
    """桌面应用控制器：用 subprocess 启动后端 + pywebview 前端窗口"""

    def __init__(self):
        self.backend_process = None
        self.port = PORT
        self.webview_window = None

    def start_backend(self):
        """用 subprocess 启动 FastAPI 后端进程（无控制台窗口）"""
        # 设置环境变量
        os.environ['CW_UPLOAD_DIR'] = str(UPLOAD_DIR)
        os.environ['CW_OUTPUT_DIR'] = str(OUTPUT_DIR)
        os.environ['CW_CONFIG_FILE'] = str(CONFIG_FILE)

        # 日志文件用于接收后端进程的输出
        backend_log = open(str(LOG_FILE), 'a', encoding='utf-8')

        if IS_FROZEN:
            # 打包模式：直接运行 exe（已经是 GUI 子系统，不会弹终端）
            exe_path = str(EXE_DIR / '智能文案工作台.exe')
            # 用 -b 标记表示"仅后端"模式
            cmd = [exe_path, '--backend-only']
        else:
            # 开发模式：用 python 启动
            python = sys.executable
            app_script = str(APP_ROOT / 'app.py')
            cmd = [python, app_script, '--backend-only']

        # CREATE_NO_WINDOW = 0x08000000 — 关键标志！
        # 这个标志告诉 Windows 不要为子进程创建控制台窗口
        creation_flags = subprocess.CREATE_NO_WINDOW

        self.backend_process = subprocess.Popen(
            cmd,
            stdout=backend_log,
            stderr=backend_log,
            stdin=subprocess.DEVNULL,  # 不需要输入
            creationflags=creation_flags,
            cwd=str(APP_ROOT),
            env=os.environ.copy(),
        )
        logger.info(f"Backend process started: PID={self.backend_process.pid}")

        # 等待后端就绪
        for _ in range(60):
            time.sleep(0.5)
            if check_port(self.port):
                logger.info(f"Backend ready at http://localhost:{self.port}")
                return True
            # 检查进程是否意外退出
            if self.backend_process.poll() is not None:
                logger.error(f"Backend process exited with code: {self.backend_process.returncode}")
                return False

        logger.error("Backend startup timeout")
        return False

    def stop_backend(self):
        """停止后端进程"""
        if self.backend_process and self.backend_process.poll() is None:
            logger.info("Stopping backend process...")
            try:
                self.backend_process.terminate()
                self.backend_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.backend_process.kill()
            logger.info("Backend stopped.")

        # 也杀掉可能残留的端口占用
        kill_port_process(self.port)

    def open_window(self):
        """打开 pywebview 桌面窗口"""
        import webview

        url = f"http://localhost:{self.port}"

        self.webview_window = webview.create_window(
            title=f'{APP_NAME} v{APP_VERSION}',
            url=url,
            width=1400,
            height=900,
            min_size=(1024, 700),
            resizable=True,
            frameless=False,
            easy_drag=False,
            text_select=True,
        )

        # 设置窗口关闭回调
        self.webview_window.events.closing += self.on_closing

        webview.start(
            debug=False,
            http_server=False,
            icon=str(APP_ROOT / 'desktop' / 'app_icon.ico') if (APP_ROOT / 'desktop' / 'app_icon.ico').exists() else None
        )

    def on_closing(self):
        """窗口关闭时停止后端服务"""
        logger.info("Window closing, stopping backend...")
        self.stop_backend()

    def run(self):
        """启动桌面应用"""
        logger.info("=" * 50)
        logger.info(f"  {APP_NAME} v{APP_VERSION} - Desktop")
        logger.info("=" * 50)
        logger.info(f"  Data Dir: {APP_DATA_DIR}")
        logger.info(f"  Uploads:  {UPLOAD_DIR}")
        logger.info(f"  Outputs:  {OUTPUT_DIR}")
        logger.info(f"  Config:   {CONFIG_FILE}")
        logger.info(f"  Log:      {LOG_FILE}")
        logger.info(f"  Frozen:   {IS_FROZEN}")

        # 确保配置文件存在
        ensure_config_exists()

        # 清理可能残留的旧进程
        if check_port(self.port):
            logger.warning(f"Port {self.port} already in use, killing old process...")
            kill_port_process(self.port)
            time.sleep(1)

        # 启动后端
        if not self.start_backend():
            self._show_error(
                "启动失败",
                f"无法启动后端服务。\n\n日志文件：{LOG_FILE}\n\n请检查日志获取详细信息。"
            )
            sys.exit(1)

        # 打开桌面窗口
        try:
            self.open_window()
        except Exception as e:
            logger.error(f"Failed to open window: {e}")
            # 回退到浏览器
            import webbrowser
            webbrowser.open(f"http://localhost:{self.port}")
        finally:
            # 确保后端停止
            self.stop_backend()

    @staticmethod
    def _show_error(title, message):
        """显示错误对话框"""
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
        except Exception:
            pass


def run_backend_only():
    """仅运行后端模式（被 subprocess 调用时使用）"""
    os.environ['CW_UPLOAD_DIR'] = str(UPLOAD_DIR)
    os.environ['CW_OUTPUT_DIR'] = str(OUTPUT_DIR)
    os.environ['CW_CONFIG_FILE'] = str(CONFIG_FILE)

    import uvicorn
    sys.path.insert(0, str(APP_ROOT))
    from app import app

    logger.info(f"Backend-only mode starting on port {PORT}")

    # 配置 uvicorn 日志：只写文件
    log_config = uvicorn.config.LOGGING_CONFIG.copy()
    file_handler = {
        "class": "logging.FileHandler",
        "formatter": "default",
        "filename": str(LOG_FILE),
        "encoding": "utf-8",
    }
    log_config["handlers"] = {"file": file_handler}
    for logger_name in ["uvicorn", "uvicorn.error", "uvicorn.access"]:
        if logger_name in log_config.get("loggers", {}):
            log_config["loggers"][logger_name]["handlers"] = ["file"]

    uvicorn.run(
        app,
        host="127.0.0.1",
        port=PORT,
        log_level="warning",
        log_config=log_config,
        access_log=False,
    )


if __name__ == '__main__':
    # 检查是否是后端模式
    if '--backend-only' in sys.argv:
        run_backend_only()
    else:
        app_instance = DesktopApp()
        app_instance.run()
