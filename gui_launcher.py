"""
智能文案工作台 - GUI 启动器
双击运行即可启动服务并打开界面
"""
import os
import sys
import time
import socket
import subprocess
import webbrowser
from pathlib import Path

# ---------- tkinter 界面 ----------
import tkinter as tk
from tkinter import messagebox

BASE_DIR = Path(__file__).parent
PORT = 8877
APP_URL = f"http://localhost:{PORT}"

# 版本号（从 config 单点导入）
try:
    import sys as _sys
    _sys.path.insert(0, str(BASE_DIR))
    from config import APP_NAME as _APP_NAME, APP_VERSION as _APP_VERSION
except Exception:
    _APP_NAME, _APP_VERSION = "智能文案工作台", "2.4.0"


def check_port(port: int) -> bool:
    """检查端口是否已被占用（服务是否已在运行）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect(("127.0.0.1", port))
        s.close()
        return True
    except Exception:
        return False


class AppLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title("智能文案工作台 - 启动器")
        self.root.geometry("480x380")
        self.root.resizable(False, False)

        # 居中显示
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - 480) // 2
        y = (sh - 380) // 2
        self.root.geometry(f"+{x}+{y}")

        # 配色
        self.bg = "#f8fafc"
        self.primary = "#6366f1"
        self.success = "#10b981"
        self.danger = "#ef4444"
        self.text = "#1e293b"
        self.text_sec = "#64748b"

        self.root.configure(bg=self.bg)

        # ---------- 标题区 ----------
        title_frame = tk.Frame(self.root, bg=self.bg)
        title_frame.pack(pady=(30, 10))

        tk.Label(title_frame, text="✨", font=("Segoe UI", 28),
                 bg=self.bg).pack()
        tk.Label(title_frame, text="智能文案工作台",
                 font=("Microsoft YaHei", 18, "bold"),
                 fg=self.primary, bg=self.bg).pack()
        tk.Label(title_frame, text=f"全场景智能产品文案创作工作流 v{_APP_VERSION}",
                 font=("Microsoft YaHei", 10), fg=self.text_sec,
                 bg=self.bg).pack(pady=(4, 0))

        # ---------- 状态区 ----------
        status_frame = tk.Frame(self.root, bg="white", relief="solid",
                                bd=1)
        status_frame.pack(pady=20, padx=40, fill="x")

        self.status_label = tk.Label(status_frame, text="● 检查中...",
                                      font=("Microsoft YaHei", 12, "bold"),
                                      fg=self.text_sec, bg="white")
        self.status_label.pack(pady=(16, 6))

        self.url_label = tk.Label(status_frame,
                                   text=APP_URL,
                                   font=("Consolas", 11),
                                   fg=self.primary, bg="white",
                                   cursor="hand2")
        self.url_label.pack(pady=(0, 2))
        self.url_label.bind("<Button-1>", lambda e: self.open_browser())

        self.port_label = tk.Label(status_frame,
                                    text=f"端口: {PORT}  |  Python {sys.version_info.major}.{sys.version_info.minor}",
                                    font=("Microsoft YaHei", 9),
                                    fg=self.text_sec, bg="white")
        self.port_label.pack(pady=(0, 16))

        # ---------- 按钮区 ----------
        btn_frame = tk.Frame(self.root, bg=self.bg)
        btn_frame.pack(pady=(0, 10))

        self.launch_btn = tk.Button(btn_frame,
                                     text="🚀 启动服务并打开界面",
                                     font=("Microsoft YaHei", 11, "bold"),
                                     bg=self.primary, fg="white",
                                     activebackground="#4f46e5",
                                     activeforeground="white",
                                     relief="flat", padx=24, pady=10,
                                     cursor="hand2",
                                     command=self.launch)
        self.launch_btn.pack(pady=4)

        self.browser_btn = tk.Button(btn_frame,
                                      text="🔗 仅打开浏览器界面",
                                      font=("Microsoft YaHei", 10),
                                      bg="white", fg=self.text,
                                      relief="solid", bd=1, padx=24, pady=8,
                                      cursor="hand2",
                                      command=self.open_browser)
        self.browser_btn.pack(pady=4)

        # ---------- 退出区 ----------
        bottom_frame = tk.Frame(self.root, bg=self.bg)
        bottom_frame.pack(side="bottom", pady=16)

        tk.Label(bottom_frame,
                 text="退出本窗口不会停止后台服务",
                 font=("Microsoft YaHei", 9), fg=self.text_sec,
                 bg=self.bg).pack(side="left", padx=(0, 12))

        self.stop_btn = tk.Button(bottom_frame,
                                   text="⏹ 停止服务并退出",
                                   font=("Microsoft YaHei", 9),
                                   bg="white", fg=self.danger,
                                   relief="solid", bd=1, padx=12, pady=4,
                                   cursor="hand2",
                                   command=self.stop_server)
        self.stop_btn.pack(side="left")

        # ---------- 初始化检查 ----------
        self.server_process = None
        self.after(500, self.auto_detect)

    def after(self, ms, func):
        self.root.after(ms, func)

    def auto_detect(self):
        """自动检测服务是否已运行"""
        if check_port(PORT):
            self.status_label.config(text="✅ 服务已运行", fg=self.success)
            self.launch_btn.config(text="✅ 服务运行中 — 打开界面",
                                    bg=self.success)
            self.stop_btn.config(state="normal")
            # 自动打开浏览器
            self.after(300, self.open_browser)
        else:
            self.status_label.config(text="⏸ 服务未启动", fg=self.text_sec)
            self.launch_btn.config(text="🚀 启动服务并打开界面",
                                    bg=self.primary)
            self.stop_btn.config(state="disabled")

    def launch(self):
        """启动服务并打开浏览器"""
        if check_port(PORT):
            # 已在运行，直接打开
            self.status_label.config(text="✅ 服务已运行", fg=self.success)
            self.launch_btn.config(text="✅ 服务运行中 — 打开界面",
                                    bg=self.success)
            self.open_browser()
            return

        # 启动服务
        self.status_label.config(text="⏳ 正在启动服务...", fg="#f59e0b")
        self.launch_btn.config(text="⏳ 启动中...", bg="#f59e0b",
                                state="disabled")
        self.root.update()

        try:
            app_py = BASE_DIR / "app.py"
            self.server_process = subprocess.Popen(
                [sys.executable, str(app_py)],
                cwd=str(BASE_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # 等待服务就绪（最多20秒）
            for i in range(40):
                time.sleep(0.5)
                if check_port(PORT):
                    self.status_label.config(text="✅ 服务已启动",
                                              fg=self.success)
                    self.launch_btn.config(
                        text="✅ 服务运行中 — 打开界面",
                        bg=self.success, state="normal")
                    self.stop_btn.config(state="normal")
                    self.after(500, self.open_browser)
                    return
                self.root.update()

            # 超时
            self.status_label.config(text="⚠️ 启动超时", fg=self.danger)
            self.launch_btn.config(text="🔄 重试启动", bg=self.primary,
                                    state="normal")

        except Exception as e:
            self.status_label.config(text=f"❌ 启动失败: {e}",
                                      fg=self.danger)
            self.launch_btn.config(text="🔄 重试启动", bg=self.primary,
                                    state="normal")

    def open_browser(self):
        """打开浏览器"""
        if not check_port(PORT):
            messagebox.showwarning("服务未启动",
                                    "请先点击「启动服务」按钮，等待服务就绪后再打开界面。")
            return
        webbrowser.open(APP_URL)
        self.status_label.config(text="✅ 界面已打开", fg=self.success)

    def stop_server(self):
        """停止服务"""
        if self.server_process and self.server_process.poll() is None:
            self.server_process.terminate()
            self.server_process.wait(timeout=5)
            self.status_label.config(text="⏸ 服务已停止", fg=self.text_sec)
            self.launch_btn.config(text="🚀 启动服务并打开界面",
                                    bg=self.primary, state="normal")
            self.stop_btn.config(state="disabled")
            self.server_process = None
            messagebox.showinfo("已停止", "后台服务已停止。")
        else:
            # 可能是外部启动的进程，找出来杀掉
            import subprocess as sp
            result = sp.run(
                f'netstat -ano | findstr :{PORT} | findstr LISTENING',
                shell=True, capture_output=True, text=True)
            if result.stdout.strip():
                try:
                    pid = result.stdout.strip().split()[-1]
                    sp.run(f'taskkill /PID {pid} /F', shell=True,
                           capture_output=True)
                    self.status_label.config(text="⏸ 服务已停止",
                                              fg=self.text_sec)
                    self.launch_btn.config(text="🚀 启动服务并打开界面",
                                            bg=self.primary,
                                            state="normal")
                    self.stop_btn.config(state="disabled")
                    messagebox.showinfo("已停止",
                                        f"已停止外部进程 (PID={pid})。")
                except Exception as e:
                    messagebox.showerror("停止失败", str(e))

    def on_close(self):
        """关闭窗口（不停止服务）"""
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = AppLauncher(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
