# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import requests
import pyperclip
import pygame
import threading
import json
import os
import re
import io
import logging
from datetime import datetime
import time as time_module
import queue

# --- 配置和常量 ---
CONFIG_FILE = 'config.json'
LOG_FILE = 'tts_app.log'
API_VOICES_URL = 'https://tts.fahu.workers.dev/voices'
API_TTS_URL = 'https://tts.fahu.workers.dev/tts'
MAX_RETRIES = 3  # 最大重试次数
RETRY_DELAY = 1  # 重试延迟（秒）

# 配置日志系统
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# 默认配置
DEFAULT_CONFIG = {
    "api_key": "",
    "api_url": "https://tts.fahu.workers.dev/tts",
    "api_voices_url": "https://tts.fahu.workers.dev/voices",
    "voice": "zh-CN-XiaoxiaoMultilingualNeural",
    "style": "general",
    "rate": 0,
    "pitch": 0,
    "auto_monitor": False,
    "custom_replacements": [],  # 自定义替换规则列表
    "segment_length": 500,  # 分段长度（字符数）
    "show_subtitle": True  # 是否显示桌面字幕
}

class SubtitleWindow:
    """桌面字幕窗口类 - 带完整操作控制"""
    def __init__(self, parent, app):
        self.window = tk.Toplevel(parent)
        self.window.title("字幕控制台")
        self.app = app  # 保存主应用引用

        # 设置窗口属性：置顶、无边框、半透明
        self.window.attributes('-topmost', True)
        self.window.overrideredirect(True)  # 无边框
        self.alpha = 0.90  # 初始透明度
        self.window.attributes('-alpha', self.alpha)

        # 字体大小
        self.font_size = 16

        # 设置窗口大小和位置（屏幕底部中央）
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        self.window_width = int(screen_width * 0.7)  # 窗口宽度为屏幕的70%
        window_height = 200  # 增加高度以容纳更多控制
        x = (screen_width - self.window_width) // 2
        y = screen_height - window_height - 80  # 距离底部80像素

        self.window.geometry("{}x{}+{}+{}".format(self.window_width, window_height, x, y))

        # 主容器
        main_frame = tk.Frame(self.window, bg='black')
        main_frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        # 拖动相关变量
        self.drag_start_x = 0
        self.drag_start_y = 0

        # ===== 顶部标题栏 =====
        title_bar = tk.Frame(main_frame, bg='#2b2b2b', height=25)
        title_bar.pack(fill=tk.X, side=tk.TOP)
        title_bar.pack_propagate(False)
        title_bar.bind("<Button-1>", self._start_drag)
        title_bar.bind("<B1-Motion>", self._on_drag)

        # 标题
        title_label = tk.Label(
            title_bar,
            text="≡ 字幕控制台",
            fg='#ffffff',
            bg='#2b2b2b',
            font=("Microsoft YaHei UI", 9, "bold")
        )
        title_label.pack(side=tk.LEFT, padx=10)
        title_label.bind("<Button-1>", self._start_drag)
        title_label.bind("<B1-Motion>", self._on_drag)

        # 右上角按钮
        title_btn_frame = tk.Frame(title_bar, bg='#2b2b2b')
        title_btn_frame.pack(side=tk.RIGHT, padx=5)

        # 窗口控制按钮
        for text, cmd, color in [
            ("透-", self._decrease_alpha, '#3a3a3a'),
            ("透+", self._increase_alpha, '#3a3a3a'),
            ("A-", self._decrease_font, '#3a3a3a'),
            ("A+", self._increase_font, '#3a3a3a'),
            ("✕", self.hide, '#d32f2f')
        ]:
            tk.Button(
                title_btn_frame, text=text, command=cmd,
                bg=color, fg='white', relief=tk.FLAT,
                font=("Microsoft YaHei UI", 8 if text != "✕" else 10),
                padx=3, pady=1
            ).pack(side=tk.LEFT, padx=1)

        # ===== 字幕内容区域 =====
        content_frame = tk.Frame(main_frame, bg='black', height=80)
        content_frame.pack(fill=tk.BOTH, expand=True, side=tk.TOP)

        # 使用Text控件而不是Label，以支持文本选择和复制
        self.text_widget = tk.Text(
            content_frame,
            font=("Microsoft YaHei UI", self.font_size, "bold"),
            fg="white",
            bg="black",
            wrap=tk.WORD,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            cursor="arrow"
        )
        self.text_widget.pack(expand=True, fill=tk.BOTH, padx=10, pady=5)

        # 配置文本居中显示
        self.text_widget.tag_configure("center", justify='center')

        # 禁止编辑（但允许选择和复制）
        self.text_widget.bind("<Key>", lambda e: "break")  # 禁止键盘输入

        # 添加右键复制菜单
        self.copy_menu = tk.Menu(self.text_widget, tearoff=0)
        self.copy_menu.add_command(label="复制", command=self._copy_subtitle)
        self.copy_menu.add_command(label="全选", command=self._select_all)
        self.text_widget.bind("<Button-3>", self._show_copy_menu)

        # ===== 第一行控制按钮 =====
        control_row1 = tk.Frame(main_frame, bg='#1a1a1a', height=35)
        control_row1.pack(fill=tk.X, side=tk.TOP)
        control_row1.pack_propagate(False)

        # 播放控制按钮
        btn_style = {'bg': '#3a3a3a', 'fg': 'white', 'relief': tk.FLAT,
                     'font': ("Microsoft YaHei UI", 8), 'padx': 8, 'pady': 4}

        tk.Button(control_row1, text="📋 读取剪切板",
                 command=lambda: self.app.get_from_clipboard(), **btn_style).pack(side=tk.LEFT, padx=2, pady=3)

        tk.Button(control_row1, text="▶ 朗读文本",
                 command=lambda: self.app.play_tts(), **btn_style).pack(side=tk.LEFT, padx=2, pady=3)

        self.pause_btn = tk.Button(control_row1, text="⏸ 暂停",
                                   command=lambda: self.app.toggle_pause(), **btn_style)
        self.pause_btn.pack(side=tk.LEFT, padx=2, pady=3)

        tk.Button(control_row1, text="⏹ 停止",
                 command=lambda: self.app.stop_playback(),
                 bg='#c62828', fg='white', relief=tk.FLAT,
                 font=("Microsoft YaHei UI", 8), padx=8, pady=4).pack(side=tk.LEFT, padx=2, pady=3)

        # 分隔符
        tk.Label(control_row1, text="|", bg='#1a1a1a', fg='#555555',
                font=("Microsoft YaHei UI", 10)).pack(side=tk.LEFT, padx=5)

        # 句子导航
        tk.Button(control_row1, text="⏮ 上一句",
                 command=lambda: self.app.navigate_segment("prev"),
                 bg='#3a3a3a', fg='white', relief=tk.FLAT,
                 font=("Microsoft YaHei UI", 8), padx=8, pady=4).pack(side=tk.LEFT, padx=2, pady=3)

        tk.Button(control_row1, text="下一句 ⏭",
                 command=lambda: self.app.navigate_segment("next"),
                 bg='#3a3a3a', fg='white', relief=tk.FLAT,
                 font=("Microsoft YaHei UI", 8), padx=8, pady=4).pack(side=tk.LEFT, padx=2, pady=3)

        # ===== 第二行控制按钮 =====
        control_row2 = tk.Frame(main_frame, bg='#1a1a1a', height=35)
        control_row2.pack(fill=tk.X, side=tk.TOP)
        control_row2.pack_propagate(False)

        # 开关选项
        self.monitor_var = getattr(self.app, 'auto_monitor_var', tk.BooleanVar(value=False))
        self.subtitle_var = getattr(self.app, 'show_subtitle_var', tk.BooleanVar(value=True))

        tk.Checkbutton(
            control_row2, text="自动监听", variable=self.monitor_var,
            command=self._toggle_monitor,
            bg='#1a1a1a', fg='white', selectcolor='#3a3a3a',
            font=("Microsoft YaHei UI", 8), relief=tk.FLAT
        ).pack(side=tk.LEFT, padx=5, pady=3)

        tk.Checkbutton(
            control_row2, text="显示字幕", variable=self.subtitle_var,
            command=self._toggle_subtitle,
            bg='#1a1a1a', fg='white', selectcolor='#3a3a3a',
            font=("Microsoft YaHei UI", 8), relief=tk.FLAT
        ).pack(side=tk.LEFT, padx=5, pady=3)

        # 模式切换
        tk.Label(control_row2, text="模式:", bg='#1a1a1a', fg='#888888',
                font=("Microsoft YaHei UI", 8)).pack(side=tk.LEFT, padx=(10, 2))

        self.mode_var = getattr(self.app, 'clipboard_mode_var', tk.StringVar(value="replace"))
        tk.Radiobutton(
            control_row2, text="替换", value="replace", variable=self.mode_var,
            command=self._change_mode,
            bg='#1a1a1a', fg='white', selectcolor='#3a3a3a',
            font=("Microsoft YaHei UI", 8)
        ).pack(side=tk.LEFT, padx=2)

        tk.Radiobutton(
            control_row2, text="追加", value="append", variable=self.mode_var,
            command=self._change_mode,
            bg='#1a1a1a', fg='white', selectcolor='#3a3a3a',
            font=("Microsoft YaHei UI", 8)
        ).pack(side=tk.LEFT, padx=2)

        # 历史导航
        tk.Label(control_row2, text="|", bg='#1a1a1a', fg='#555555',
                font=("Microsoft YaHei UI", 10)).pack(side=tk.LEFT, padx=5)

        tk.Button(control_row2, text="◀ 上一段",
                 command=lambda: self.app.navigate_clipboard_history("prev"),
                 bg='#3a3a3a', fg='white', relief=tk.FLAT,
                 font=("Microsoft YaHei UI", 8), padx=5, pady=2).pack(side=tk.LEFT, padx=2)

        tk.Button(control_row2, text="下一段 ▶",
                 command=lambda: self.app.navigate_clipboard_history("next"),
                 bg='#3a3a3a', fg='white', relief=tk.FLAT,
                 font=("Microsoft YaHei UI", 8), padx=5, pady=2).pack(side=tk.LEFT, padx=2)

        # ===== 常用操作按钮 =====
        control_row3 = tk.Frame(main_frame, bg='#1a1a1a', height=35)
        control_row3.pack(fill=tk.X, side=tk.TOP)
        control_row3.pack_propagate(False)

        self.manage_replacements_btn = tk.Button(
            control_row3,
            text="管理替换规则",
            command=self.app.open_replacements_window,
            **btn_style
        )
        self.manage_replacements_btn.pack(side=tk.LEFT, padx=2, pady=3)

        self.view_log_btn = tk.Button(
            control_row3,
            text="查看日志",
            command=self.app.open_log_window,
            **btn_style
        )
        self.view_log_btn.pack(side=tk.LEFT, padx=2, pady=3)

        self.copy_subtitle_btn = tk.Button(
            control_row3,
            text="复制字幕",
            command=self._copy_subtitle,
            **btn_style
        )
        self.copy_subtitle_btn.pack(side=tk.LEFT, padx=2, pady=3)

        # 初始隐藏窗口
        self.window.withdraw()

    def _start_drag(self, event):
        """开始拖动"""
        self.drag_start_x = event.x
        self.drag_start_y = event.y

    def _on_drag(self, event):
        """拖动窗口"""
        x = self.window.winfo_x() + event.x - self.drag_start_x
        y = self.window.winfo_y() + event.y - self.drag_start_y
        self.window.geometry("+{}+{}".format(x, y))

    def _increase_font(self):
        """增大字体"""
        if self.font_size < 32:
            self.font_size += 2
            self.text_widget.config(font=("Microsoft YaHei UI", self.font_size, "bold"))

    def _decrease_font(self):
        """减小字体"""
        if self.font_size > 10:
            self.font_size -= 2
            self.text_widget.config(font=("Microsoft YaHei UI", self.font_size, "bold"))

    def _copy_subtitle(self):
        """复制选中的字幕文本"""
        try:
            selected_text = self.text_widget.get(tk.SEL_FIRST, tk.SEL_LAST)
            if selected_text:
                pyperclip.copy(selected_text)
        except tk.TclError:
            # 没有选中文本，复制全部
            all_text = self.text_widget.get("1.0", tk.END).strip()
            if all_text:
                pyperclip.copy(all_text)

    def _select_all(self):
        """全选字幕文本"""
        self.text_widget.tag_add(tk.SEL, "1.0", tk.END)
        self.text_widget.mark_set(tk.INSERT, "1.0")
        self.text_widget.see(tk.INSERT)

    def _show_copy_menu(self, event):
        """显示右键复制菜单"""
        try:
            self.copy_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.copy_menu.grab_release()

    def _increase_alpha(self):
        """增加透明度（更不透明）"""
        if self.alpha < 1.0:
            self.alpha = min(1.0, self.alpha + 0.1)
            self.window.attributes('-alpha', self.alpha)

    def _decrease_alpha(self):
        """减少透明度（更透明）"""
        if self.alpha > 0.3:
            self.alpha = max(0.3, self.alpha - 0.1)
            self.window.attributes('-alpha', self.alpha)

    def _toggle_monitor(self):
        """切换自动监听"""
        self.app.toggle_monitor()

    def _toggle_subtitle(self):
        """切换字幕显示"""
        self.app.toggle_subtitle()

    def _change_mode(self):
        """切换模式"""
        self.app.on_mode_change()

    def sync_state(self):
        """同步主窗口的状态到字幕窗口"""
        try:
            if self.monitor_var is not self.app.auto_monitor_var:
                self.monitor_var.set(self.app.auto_monitor_var.get())
            if self.subtitle_var is not self.app.show_subtitle_var:
                self.subtitle_var.set(self.app.show_subtitle_var.get())
            if self.mode_var is not self.app.clipboard_mode_var:
                self.mode_var.set(self.app.clipboard_mode_var.get())
        except Exception:
            pass

    def update_pause_button(self, is_paused):
        """更新暂停按钮文本"""
        if is_paused:
            self.pause_btn.config(text="▶ 继续")
        else:
            self.pause_btn.config(text="⏸ 暂停")

    def show(self, text):
        """显示字幕"""
        # 清空并插入新文本
        self.text_widget.config(state='normal')
        self.text_widget.delete("1.0", tk.END)
        self.text_widget.insert("1.0", text, "center")
        self.text_widget.config(state='normal')  # 保持可选择状态，但不可编辑

        self.window.deiconify()
        self.window.lift()
        self.sync_state()  # 每次显示时同步状态

    def hide(self):
        """隐藏字幕"""
        self.window.withdraw()

    def destroy(self):
        """销毁窗口"""
        self.window.destroy()

    def set_action_buttons_state(self, enabled):
        """启用或禁用字幕常用操作按钮"""
        state = 'normal' if enabled else 'disabled'
        for btn in getattr(self, 'manage_replacements_btn', None), getattr(self, 'view_log_btn', None), getattr(self, 'copy_subtitle_btn', None):
            if btn is not None:
                try:
                    btn.config(state=state)
                except Exception:
                    pass

class TTSApp:
    def __init__(self, root):
        logger.info("========== TTS应用启动 ==========")
        self.root = root
        self.root.title("剪切板 TTS 阅读器")
        self.root.geometry("550x700") # 调整窗口大小以容纳所有控件

        # 初始化音频播放器
        try:
            pygame.mixer.init()
            logger.info("音频播放器初始化成功")
        except Exception as e:
            logger.error("音频播放器初始化失败: {}".format(e))

        # 加载配置
        self.config = self.load_config()
        logger.info("配置加载成功")
        self.all_voices = []
        self.voice_map = {}  # 初始化语音映射表
        self.voices_loaded = False  # 标记语音列表是否加载成功

        # 剪贴板监听相关
        self.monitoring = False
        self.last_clipboard = ""
        self.monitor_thread = None

        # 剪贴板历史和模式管理
        self.clipboard_history = []  # 剪贴板历史记录
        self.current_history_index = -1  # 当前历史索引
        self.clipboard_mode = "replace"  # 模式：replace(替换) 或 append(追加)

        # 播放状态管理
        self.is_playing = False
        self.is_paused = False  # 暂停状态
        self.stop_requested = False
        self.play_queue = queue.Queue()  # 播放队列
        self.queue_worker_running = False  # 队列工作线程是否运行
        self.playback_idle_event = threading.Event()  # 播放空闲标志
        self.playback_idle_event.set()

        # 字幕相关
        self.subtitle_window = None  # 将在create_widgets之后初始化
        self.current_segment_text = ""  # 当前播放的文本段落

        # 段落导航
        self.current_segments = []  # 当前播放的所有段落
        self.current_segment_index = -1  # 当前播放的段落索引
        self.segment_jump_requested = False  # 是否请求跳转段落
        self.target_segment_index = -1  # 目标段落索引

        # 创建UI界面
        self.create_widgets()

        # 初始化字幕窗口（添加错误处理，传入app实例）
        try:
            self.subtitle_window = SubtitleWindow(self.root, self)
            logger.info("字幕窗口初始化成功")
        except Exception as e:
            logger.error("字幕窗口初始化失败: {}".format(e))
            self.subtitle_window = None  # 初始化失败时设为None，避免后续调用出错

        # 异步加载语音列表
        self.update_status("正在加载语音列表...")
        threading.Thread(target=self.load_voices, daemon=True).start()

        # 恢复自动监听状态
        if self.config.get('auto_monitor', False):
            self.auto_monitor_var.set(True)
            self.toggle_monitor()

    # --- 文件和配置处理 ---
    def load_config(self):
        """从 JSON 文件加载配置"""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    # 合并默认配置，以防配置文件中缺少某些键
                    config = DEFAULT_CONFIG.copy()
                    config.update(json.load(f))
                    return config
            except (json.JSONDecodeError, TypeError):
                return DEFAULT_CONFIG.copy()
        return DEFAULT_CONFIG.copy()

    def save_config(self):
        """保存当前配置到 JSON 文件"""
        # 获取当前选中的语音的ShortName
        voice_display = self.voice_var.get()
        # 如果voice_map还未初始化（语音列表未加载），使用显示名称
        voice_shortname = getattr(self, 'voice_map', {}).get(voice_display, voice_display)

        current_config = {
            "api_key": self.api_key_var.get(),
            "api_url": self.api_url_var.get() if hasattr(self, 'api_url_var') else self.config.get('api_url', DEFAULT_CONFIG['api_url']),
            "api_voices_url": self.api_voices_url_var.get() if hasattr(self, 'api_voices_url_var') else self.config.get('api_voices_url', DEFAULT_CONFIG['api_voices_url']),
            "voice": voice_shortname,  # 保存ShortName而不是显示名称
            "style": self.style_var.get(),
            "rate": int(self.rate_scale.get()),
            "pitch": int(self.pitch_scale.get()),
            "auto_monitor": self.auto_monitor_var.get(),
            "custom_replacements": self.config.get('custom_replacements', []),
            "segment_length": int(self.segment_length_var.get()) if hasattr(self, 'segment_length_var') else 500,
            "show_subtitle": self.show_subtitle_var.get() if hasattr(self, 'show_subtitle_var') else True
        }
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(current_config, f, indent=4)

    # --- 核心功能 ---
    def split_text(self, text, max_length=None):
        """将长文本按标点符号分段，每段不超过max_length个字符

        优先按句号、问号、感叹号、分号分段
        如果句子仍然太长，则按逗号分段
        如果还是太长，则按空格分段
        """
        if max_length is None:
            max_length = self.config.get('segment_length', 500)

        if len(text) <= max_length:
            return [text]

        segments = []

        # 定义分隔符优先级：句子结束符 > 逗号 > 空格
        delimiter_patterns = [
            r'([。！？；\.\!\?;])',  # 句子结束符
            r'([,，、])',  # 逗号
            r'(\s+)'  # 空格
        ]

        def split_by_delimiters(text_to_split, pattern_index=0):
            """递归按不同级别的分隔符分段"""
            if len(text_to_split) <= max_length:
                return [text_to_split]

            if pattern_index >= len(delimiter_patterns):
                # 如果所有分隔符都试过了，强制按长度切分
                result = []
                for i in range(0, len(text_to_split), max_length):
                    result.append(text_to_split[i:i+max_length])
                return result

            pattern = delimiter_patterns[pattern_index]
            parts = re.split(pattern, text_to_split)

            result = []
            current = ""

            for i in range(0, len(parts), 2):
                part = parts[i]
                delimiter = parts[i+1] if i+1 < len(parts) else ""

                if not part and not delimiter:
                    continue

                # 如果当前部分加上新内容不超过限制
                if len(current) + len(part) + len(delimiter) <= max_length:
                    current += part + delimiter
                else:
                    # 保存当前段
                    if current:
                        result.append(current.strip())

                    # 如果单个部分就超过限制，用更细的分隔符
                    if len(part + delimiter) > max_length:
                        result.extend(split_by_delimiters(part + delimiter, pattern_index + 1))
                        current = ""
                    else:
                        current = part + delimiter

            if current.strip():
                result.append(current.strip())

            return result

        return split_by_delimiters(text) or [text]

    def clean_text(self, text):
        """清理文本，去除不需要朗读的符号"""
        # 去除所有XML/HTML标签（如<speak>、<break>、<prosody>等）
        text = re.sub(r'<[^>]+>', '', text)

        # 应用自定义替换规则
        custom_replacements = self.config.get('custom_replacements', [])
        for replacement in custom_replacements:
            if 'find' in replacement and 'replace' in replacement:
                find_text = replacement['find']
                replace_text = replacement['replace']
                text = text.replace(find_text, replace_text)

        # 去除URL
        text = re.sub(r'https?://\S+', '', text)

        # 去除所有符号，只保留中文字符、英文字母、数字、基本标点和空格
        # 保留：中文字符(\u4e00-\u9fff)、英文字母(a-zA-Z)、数字(0-9)、基本标点(。！？，、；：)、空格(\s)
        text = re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9。！？，、；：\s]', '', text)

        # 去除连续的空格或换行，替换为单个空格
        text = re.sub(r'\s+', ' ', text)
        return text.strip()

    def get_from_clipboard(self):
        """从剪切板获取并清理文本"""
        try:
            clipboard_text = pyperclip.paste()
            if clipboard_text:
                cleaned_text = self.clean_text(clipboard_text)
                self.text_area.delete('1.0', tk.END)
                self.text_area.insert(tk.END, cleaned_text)
                self.update_status("已从剪切板读取并清理文本。")
                # 自动触发播放
                self.play_tts()
            else:
                self.update_status("剪切板为空。")
        except Exception as e:
            messagebox.showerror("错误", "无法读取剪切板: {}".format(e))

    def toggle_monitor(self):
        """切换自动监听状态"""
        if self.auto_monitor_var.get():
            # 启动监听
            self.monitoring = True
            # 清空last_clipboard，让监听线程处理当前剪贴板内容
            self.last_clipboard = ""
            self.monitor_thread = threading.Thread(target=self.monitor_clipboard, daemon=True)
            self.monitor_thread.start()
            self.update_status("已启动自动监听剪贴板。")

            # 立即检查并播放当前剪贴板内容
            try:
                current_clipboard = pyperclip.paste()
                if current_clipboard:
                    logger.info("启动监听时检测到剪贴板内容，立即播放")
                    self.last_clipboard = current_clipboard
                    self.process_new_clipboard(current_clipboard)
            except Exception as e:
                logger.error("立即检查剪贴板失败: {}".format(e))
        else:
            # 停止监听
            self.monitoring = False
            self.update_status("已停止自动监听剪贴板。")
        # 保存配置
        self.save_config()

    def toggle_subtitle(self):
        """切换字幕显示状态"""
        show_subtitle = self.show_subtitle_var.get()
        self.config['show_subtitle'] = show_subtitle

        if show_subtitle:
            self.update_status("已启用桌面字幕显示。")
            logger.info("桌面字幕已启用")
        else:
            self.update_status("已禁用桌面字幕显示。")
            logger.info("桌面字幕已禁用")
            # 如果当前正在显示字幕，隐藏它
            if self.subtitle_window:
                self.subtitle_window.hide()

        # 保存配置
        self.save_config()

    def monitor_clipboard(self):
        """后台监听剪贴板变化"""
        import time
        logger.info("剪贴板监听线程已启动")
        while self.monitoring:
            try:
                current_clipboard = pyperclip.paste()
                if current_clipboard and current_clipboard != self.last_clipboard:
                    logger.info("检测到剪贴板变化，内容长度: {} 字符".format(len(current_clipboard)))
                    self.last_clipboard = current_clipboard
                    # 在主线程中执行UI操作
                    self.root.after(0, self.process_new_clipboard, current_clipboard)
                time.sleep(0.05)  # 每0.05秒检查一次（50毫秒），极速响应
            except Exception as e:
                error_msg = "监听剪贴板错误: {}".format(e)
                logger.error(error_msg)
                print(error_msg)
                time.sleep(1)
        logger.info("剪贴板监听线程已停止")

    def add_to_clipboard_history(self, text):
        """添加到剪贴板历史"""
        cleaned_text = self.clean_text(text)
        if cleaned_text and (not self.clipboard_history or self.clipboard_history[-1] != cleaned_text):
            self.clipboard_history.append(cleaned_text)
            self.current_history_index = len(self.clipboard_history) - 1
            logger.info("添加到剪贴板历史: {} 字符 (总共 {} 条)".format(len(cleaned_text), len(self.clipboard_history)))
            self.update_navigation_buttons()

    def navigate_clipboard_history(self, direction):
        """在剪贴板历史中导航"""
        if not self.clipboard_history:
            return

        if direction == "prev" and self.current_history_index > 0:
            self.current_history_index -= 1
        elif direction == "next" and self.current_history_index < len(self.clipboard_history) - 1:
            self.current_history_index += 1
        else:
            return  # 已经在边界

        # 显示历史内容
        text = self.clipboard_history[self.current_history_index]
        self.text_area.delete('1.0', tk.END)
        self.text_area.insert(tk.END, text)
        logger.info("导航到历史记录 {}/{}".format(self.current_history_index + 1, len(self.clipboard_history)))
        self.update_status("历史记录 {}/{}".format(self.current_history_index + 1, len(self.clipboard_history)))
        self.update_navigation_buttons()

        # 自动播放
        self.play_tts()

    def update_navigation_buttons(self):
        """更新导航按钮状态"""
        if hasattr(self, 'prev_button'):
            self.prev_button.config(state='normal' if self.current_history_index > 0 else 'disabled')
        if hasattr(self, 'next_button'):
            self.next_button.config(state='normal' if self.current_history_index < len(self.clipboard_history) - 1 else 'disabled')

    def on_mode_change(self):
        """当剪贴板模式改变时更新模式"""
        self.clipboard_mode = self.clipboard_mode_var.get()
        logger.info("剪贴板模式切换为: {}".format(self.clipboard_mode))
        self.update_status("模式: {}".format("追加" if self.clipboard_mode == "append" else "替换"))

    def process_new_clipboard(self, text):
        """处理新的剪贴板内容"""
        cleaned_text = self.clean_text(text)
        if cleaned_text:
            # 添加到历史记录
            self.add_to_clipboard_history(text)

            # 根据模式处理
            if self.clipboard_mode == "append":
                # 追加模式：将新内容追加到文本区域
                current_text = self.text_area.get("1.0", tk.END).strip()
                if current_text:
                    self.text_area.insert(tk.END, "\n" + cleaned_text)
                    logger.info("追加模式: 追加 {} 字符到现有文本".format(len(cleaned_text)))
                else:
                    self.text_area.delete('1.0', tk.END)
                    self.text_area.insert(tk.END, cleaned_text)

                # 追加模式：如果当前正在播放，将新内容加入队列；否则立即播放
                if self.is_playing:
                    # 正在播放，加入队列等待播放
                    self.play_queue.put(cleaned_text)
                    logger.info("追加模式: 正在播放中，新内容已加入播放队列")
                    self.update_status("检测到新内容，已加入播放队列...")

                    # 启动队列工作线程（如果未运行）
                    if not self.queue_worker_running:
                        self.start_queue_worker()
                else:
                    # 当前没有播放，立即播放新内容
                    logger.info("追加模式: 当前空闲，立即播放新内容")
                    self.update_status("检测到新内容，正在朗读...")
                    self.play_tts(text_to_read=cleaned_text)
            else:
                # 替换模式：停止当前播放，清空队列
                if self.is_playing:
                    logger.info("替换模式: 检测到新内容，停止当前播放")
                    self.stop_playback()

                # 清空队列
                while not self.play_queue.empty():
                    try:
                        self.play_queue.get_nowait()
                    except queue.Empty:
                        break

                # 替换文本区域内容
                self.text_area.delete('1.0', tk.END)
                self.text_area.insert(tk.END, cleaned_text)
                logger.info("替换模式: 替换为新内容 {} 字符".format(len(cleaned_text)))
                self.update_status("检测到新内容，正在朗读...")

                # 延迟播放，等待当前播放完全停止
                def delayed_play():
                    if hasattr(self, 'playback_idle_event'):
                        # 等待当前播放线程完全释放资源
                        self.playback_idle_event.wait()
                    self.root.after(0, self.play_tts)

                # 在新线程中延迟播放
                threading.Thread(target=delayed_play, daemon=True).start()

    def start_queue_worker(self):
        """启动队列工作线程，处理播放队列中的内容"""
        if self.queue_worker_running:
            logger.info("队列工作线程已在运行")
            return

        def queue_worker():
            """队列工作线程：从队列中取出内容并依次播放"""
            self.queue_worker_running = True
            logger.info("队列工作线程已启动")

            while self.queue_worker_running:
                try:
                    text_to_play = self.play_queue.get(timeout=1)

                    if text_to_play is None:
                        logger.info("队列工作线程收到停止信号")
                        break

                    if not text_to_play.strip():
                        continue

                    logger.info(
                        "队列工作线程: 等待当前播放完成以播放队列内容，长度 {} 字符".format(len(text_to_play))
                    )

                    if hasattr(self, 'playback_idle_event'):
                        while self.queue_worker_running:
                            if self.playback_idle_event.wait(timeout=1):
                                break
                        if not self.queue_worker_running:
                            break
                        if self.stop_requested:
                            continue

                    def start_playback(pending_text=text_to_play):
                        try:
                            self.play_tts(text_to_read=pending_text)
                        except Exception as exc:
                            logger.error("队列工作线程启动播放失败: {}".format(exc))

                    if hasattr(self, 'playback_idle_event'):
                        self.playback_idle_event.clear()

                    self.root.after(0, start_playback)

                except queue.Empty:
                    # 队列为空，继续等待
                    continue
                except Exception as e:
                    logger.error("队列工作线程错误: {}".format(e))
                    import time
                    time.sleep(1)
                    continue

            self.queue_worker_running = False
            logger.info("队列工作线程已停止")

        # 启动队列工作线程
        threading.Thread(target=queue_worker, daemon=True).start()

    def play_tts(self, text_to_read=None):
        """核心函数：调用API并播放音频

        参数:
            text_to_read: 要朗读的文本。如果为None，则朗读文本区域的全部内容
        """
        # 检查语音列表是否加载成功
        if not self.voices_loaded:
            error_msg = "语音列表未加载，无法播放。请检查API地址设置和网络连接。"
            logger.error(error_msg)
            self.update_status(error_msg, is_error=True)
            messagebox.showerror("错误", error_msg)
            return

        api_key = self.api_key_var.get()
        # 如果指定了要朗读的文本，使用指定的；否则读取文本区域的内容
        if text_to_read is None:
            text = self.text_area.get("1.0", tk.END).strip()
        else:
            text = text_to_read

        voice_display = self.voice_var.get()
        voice = self.voice_map.get(voice_display, voice_display)  # 转换为ShortName
        style = self.style_var.get()
        rate = int(self.rate_scale.get())
        pitch = int(self.pitch_scale.get())

        if not api_key:
            messagebox.showerror("错误", "API Key 不能为空！")
            return

        if not text:
            messagebox.showerror("错误", "文本内容不能为空！")
            return

        # 更新配置中的分段长度
        self.config['segment_length'] = int(self.segment_length_var.get())

        # 保存当前设置
        self.save_config()

        # 在新线程中执行网络请求和播放，防止UI冻结
        threading.Thread(target=self._execute_tts, args=(api_key, text, voice, style, rate, pitch), daemon=True).start()

    def _execute_tts(self, api_key, text, voice, style, rate, pitch):
        """执行 TTS 请求的后台任务，支持流式播放和预加载"""
        try:
            # 设置播放状态
            self.is_playing = True
            self.stop_requested = False
            if hasattr(self, 'playback_idle_event'):
                self.playback_idle_event.clear()
            self.toggle_buttons(False)  # 禁用按钮

            # 停止当前可能正在播放的音乐
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()

            # 分段处理长文本（首段20字快速播放，其余按配置分段）
            segments = []
            FIRST_SEGMENT_LENGTH = 20  # 首段长度

            if len(text) > FIRST_SEGMENT_LENGTH:
                # 取前20个字符作为第一段
                first_segment = text[:FIRST_SEGMENT_LENGTH]
                segments.append(first_segment)

                # 剩余部分按正常配置分割
                remaining_text = text[FIRST_SEGMENT_LENGTH:]
                remaining_segments = self.split_text(remaining_text)
                segments.extend(remaining_segments)

                logger.info("智能分段: 首段{}字快速播放，剩余{}段按配置分段".format(FIRST_SEGMENT_LENGTH, len(remaining_segments)))
            else:
                # 文本较短，直接分段
                segments = self.split_text(text)

            total_segments = len(segments)

            # 保存当前段落列表以供导航使用
            self.current_segments = segments
            self.current_segment_index = -1

            # 创建音频队列，用于生产者-消费者模式
            audio_queue = queue.Queue(maxsize=3)  # 最多预加载3个音频
            request_error = {'error': None}  # 用于传递错误信息

            # 生产者线程：持续请求音频数据
            def request_audio():
                for idx, segment in enumerate(segments):
                    if self.stop_requested:
                        break

                    if not segment.strip():
                        continue

                    self.update_status("正在请求音频... ({}/{})".format(idx + 1, total_segments))

                    params = {
                        'api_key': api_key,
                        't': segment,
                        'v': voice,
                        'r': rate,
                        'p': pitch,
                        's': style
                    }

                    # 重试逻辑
                    response = None
                    last_error = None
                    for retry in range(MAX_RETRIES):
                        try:
                            if retry > 0:
                                wait_time = RETRY_DELAY * retry
                                logger.warning("第{}次重试，等待{}秒...".format(retry, wait_time))
                                self.update_status("请求失败，第{}次重试... ({}/{})".format(retry, idx + 1, total_segments))
                                time_module.sleep(wait_time)

                            logger.info("请求TTS API: 段落 {}/{}".format(idx + 1, total_segments))
                            api_tts_url = self.config.get('api_url', DEFAULT_CONFIG['api_url'])
                            response = requests.get(api_tts_url, params=params, stream=True, timeout=10)

                            if response.status_code == 200:
                                logger.info("API请求成功: 段落 {}/{}".format(idx + 1, total_segments))
                                break
                            else:
                                last_error = "HTTP {}".format(response.status_code)
                                logger.warning("API返回错误状态码: {} (段落 {}/{})".format(response.status_code, idx + 1, total_segments))
                                if retry == MAX_RETRIES - 1:
                                    break
                        except requests.exceptions.Timeout:
                            last_error = "请求超时"
                            logger.error("请求超时 (段落 {}/{}, 重试 {}/{})".format(idx + 1, total_segments, retry + 1, MAX_RETRIES))
                        except requests.exceptions.RequestException as e:
                            last_error = str(e)
                            logger.error("网络请求异常: {} (段落 {}/{}, 重试 {}/{})".format(e, idx + 1, total_segments, retry + 1, MAX_RETRIES))

                    if response and response.status_code == 200:
                        # 将音频数据放入队列
                        audio_data = io.BytesIO(response.content)
                        audio_queue.put({
                            'index': idx + 1,
                            'data': audio_data
                        })
                        logger.info("音频加入队列: 段落 {}/{}".format(idx + 1, total_segments))
                    else:
                        # 所有重试都失败
                        error_message = last_error if last_error else "未知错误"
                        if response:
                            try:
                                error_data = response.json()
                                error_message = error_data.get('message', error_message)
                            except Exception:
                                # JSON解析失败，使用默认错误消息
                                pass

                        error_msg = "段落 {}/{} 请求失败: {}".format(idx + 1, total_segments, error_message)
                        logger.error(error_msg)
                        self.update_status(error_msg, is_error=True)
                        # 跳过失败的段落，继续请求
                        continue

                # 发送结束信号
                audio_queue.put(None)

            # 启动生产者线程
            producer_thread = threading.Thread(target=request_audio, daemon=True)
            producer_thread.start()

            # 消费者：播放队列中的音频
            played_count = 0
            while not self.stop_requested:
                try:
                    # 从队列获取音频，超时5秒
                    audio_item = audio_queue.get(timeout=5)

                    # 检查结束信号
                    if audio_item is None:
                        break

                    idx = audio_item['index']
                    audio_stream = audio_item['data']
                    segment_text = segments[idx - 1]  # 获取当前段落的文本

                    # 更新当前段落索引
                    self.current_segment_index = idx - 1

                    self.update_status("正在播放... ({}/{})".format(idx, total_segments))

                    # 显示字幕
                    if self.config.get('show_subtitle', True) and self.subtitle_window:
                        self.root.after(0, self.subtitle_window.show, segment_text)

                    try:
                        pygame.mixer.music.load(audio_stream)
                        pygame.mixer.music.play()
                        logger.info("开始播放音频: 段落 {}/{}".format(idx, total_segments))
                        played_count += 1

                        # 等待播放结束，同时检查停止请求和跳转请求
                        while pygame.mixer.music.get_busy() and not self.stop_requested and not self.segment_jump_requested:
                            pygame.time.Clock().tick(10)

                        # 检查是否请求跳转段落
                        if self.segment_jump_requested:
                            pygame.mixer.music.stop()
                            self.segment_jump_requested = False
                            logger.info("跳转到段落 {}".format(self.target_segment_index))

                            # 清空队列，重新从目标段落开始请求
                            while not audio_queue.empty():
                                try:
                                    audio_queue.get_nowait()
                                except:
                                    break

                            # 停止生产者线程（通过设置stop_requested）
                            # 然后重新开始播放目标段落
                            # 为了简化，我们先跳过当前段落，让用户点击播放按钮
                            break

                        # 如果请求停止，立即停止播放
                        if self.stop_requested:
                            pygame.mixer.music.stop()
                            logger.info("用户停止播放")
                            # 隐藏字幕
                            if self.subtitle_window:
                                self.root.after(0, self.subtitle_window.hide)
                            break
                    except Exception as e:
                        error_msg = "音频播放错误: {}".format(e)
                        logger.error(error_msg)
                        self.update_status(error_msg, is_error=True)
                        continue

                except queue.Empty:
                    # 队列为空且超时，检查是否还有数据
                    if not producer_thread.is_alive():
                        break
                    continue

            if not self.stop_requested and played_count > 0:
                self.update_status("全部播放完毕。")
                # 播放完毕不自动隐藏字幕，让用户手动关闭
                # if self.subtitle_window:
                #     self.root.after(0, self.subtitle_window.hide)

        except requests.exceptions.Timeout:
            self.update_status("网络请求超时", is_error=True)
            self.root.after(0, lambda: messagebox.showerror("超时错误", "网络请求超时，请检查网络连接"))
        except requests.exceptions.RequestException as e:
            self.update_status("网络错误: {}".format(e), is_error=True)
            self.root.after(0, lambda: messagebox.showerror("网络错误", "无法连接到API服务器: {}".format(e)))
        except Exception as e:
            self.update_status("未知错误: {}".format(e), is_error=True)
            self.root.after(0, lambda: messagebox.showerror("错误", "发生未知错误: {}".format(e)))
        finally:
            # 恢复播放状态
            self.is_playing = False
            self.is_paused = False
            self.stop_requested = False
            if hasattr(self, 'playback_idle_event'):
                self.playback_idle_event.set()
            self.toggle_buttons(True)  # 恢复按钮（包括禁用暂停按钮）
            # 重置暂停按钮文本（防止异常退出时状态不一致）
            if hasattr(self, 'pause_button'):
                self.root.after(0, lambda: self.pause_button.config(text="暂停", state='disabled'))
            # 重置字幕窗口的暂停按钮
            if self.subtitle_window:
                self.root.after(0, lambda: self.subtitle_window.update_pause_button(False))
            # 播放结束不自动隐藏字幕，让用户手动关闭
            # if self.subtitle_window:
            #     self.root.after(0, self.subtitle_window.hide)

    def _on_space_key(self, event):
        """处理空格键事件，避免与文本框输入冲突"""
        # 检查焦点是否在文本框上
        focused_widget = self.root.focus_get()
        if focused_widget == self.text_area:
            # 如果焦点在文本框，不处理，让文本框正常接收空格
            return
        # 否则执行暂停/继续
        self.toggle_pause()

    def toggle_pause(self):
        """暂停或继续播放"""
        if not self.is_playing:
            return

        if self.is_paused:
            # 继续播放
            pygame.mixer.music.unpause()
            self.is_paused = False
            self.pause_button.config(text="暂停")
            # 更新字幕窗口的暂停按钮
            if self.subtitle_window:
                self.subtitle_window.update_pause_button(False)
            self.update_status("继续播放...")
            logger.info("继续播放")
        else:
            # 暂停播放
            pygame.mixer.music.pause()
            self.is_paused = True
            self.pause_button.config(text="继续")
            # 更新字幕窗口的暂停按钮
            if self.subtitle_window:
                self.subtitle_window.update_pause_button(True)
            self.update_status("已暂停")
            logger.info("暂停播放")

    def navigate_segment(self, direction):
        """导航到上一句或下一句

        Args:
            direction: 'prev' 上一句, 'next' 下一句
        """
        if not self.current_segments or self.current_segment_index < 0:
            self.update_status("没有可导航的段落")
            return

        total = len(self.current_segments)

        if direction == 'prev':
            if self.current_segment_index > 0:
                self.target_segment_index = self.current_segment_index - 1
            else:
                self.update_status("已经是第一句")
                return
        elif direction == 'next':
            if self.current_segment_index < total - 1:
                self.target_segment_index = self.current_segment_index + 1
            else:
                self.update_status("已经是最后一句")
                return
        else:
            return

        # 停止当前播放并播放目标段落
        if self.is_playing:
            # 请求跳转
            self.segment_jump_requested = True
            logger.info("请求跳转到段落 {}".format(self.target_segment_index))

            # 等待当前播放停止
            def delayed_jump():
                import time
                time.sleep(0.3)  # 等待当前停止
                # 播放目标段落
                target_text = self.current_segments[self.target_segment_index]
                logger.info("开始播放目标段落: {}".format(target_text[:30]))
                self.play_tts(text_to_read=target_text)

            threading.Thread(target=delayed_jump, daemon=True).start()
        else:
            # 没有播放，直接显示并播放
            target_text = self.current_segments[self.target_segment_index]
            self.current_segment_index = self.target_segment_index
            self.play_tts(text_to_read=target_text)

    def stop_playback(self):
        """停止音频播放"""
        self.stop_requested = True
        self.segment_jump_requested = False  # 取消跳转请求

        # 如果正在暂停，先恢复播放再停止，避免某些平台的停止延迟
        if self.is_paused:
            try:
                pygame.mixer.music.unpause()
            except Exception as e:
                logger.warning("恢复播放失败: {}".format(e))

        self.is_paused = False

        if pygame.mixer.music.get_busy():
            pygame.mixer.music.stop()

        # 清空播放队列
        while not self.play_queue.empty():
            try:
                self.play_queue.get_nowait()
            except queue.Empty:
                break

        # 立即重置暂停按钮状态和文本
        if hasattr(self, 'pause_button'):
            self.pause_button.config(text="暂停", state='disabled')

        # 重置字幕窗口的暂停按钮
        if self.subtitle_window:
            self.subtitle_window.update_pause_button(False)

        logger.info("停止播放并清空队列")
        self.update_status("正在停止播放...")
        if hasattr(self, 'playback_idle_event'):
            self.playback_idle_event.set()

    def toggle_buttons(self, enabled):
        """控制按钮启用/禁用状态"""
        state = 'normal' if enabled else 'disabled'
        try:
            if hasattr(self, 'read_clipboard_button'):
                self.read_clipboard_button.config(state=state)
            if hasattr(self, 'play_button'):
                self.play_button.config(state=state)
            # 暂停按钮：播放时启用，停止时禁用
            if hasattr(self, 'pause_button'):
                self.pause_button.config(state='disabled' if enabled else 'normal')
            # 停止按钮始终可用
            if self.subtitle_window:
                self.subtitle_window.set_action_buttons_state(enabled)
        except Exception as e:
            logger.warning("更新按钮状态失败: {}".format(e))

    # --- UI 辅助函数 ---
    def update_status(self, message, is_error=False):
        """安全地更新状态栏文本 (线程安全)"""
        color = "red" if is_error else "black"
        self.status_var.set(message)
        self.status_label.config(foreground=color)

    def reload_voices(self):
        """重新加载语音列表"""
        # 保存当前API设置
        self.config['api_voices_url'] = self.api_voices_url_var.get()
        self.save_config()

        # 更新状态并重新加载
        self.update_status("正在重新加载语音列表...")
        threading.Thread(target=self.load_voices, daemon=True).start()

    def load_voices(self):
        """从API加载语音列表并更新UI"""
        try:
            api_voices_url = self.config.get('api_voices_url', DEFAULT_CONFIG['api_voices_url'])
            logger.info("正在从 {} 加载语音列表".format(api_voices_url))
            response = requests.get(api_voices_url, timeout=10)

            if response.status_code == 200:
                self.all_voices = response.json()
                logger.info("成功获取 {} 个语音".format(len(self.all_voices)))

                # 按语言分组
                grouped_voices = {}
                for voice in self.all_voices:
                    lang = voice.get('Locale', 'Unknown')
                    if lang not in grouped_voices:
                        grouped_voices[lang] = []
                    grouped_voices[lang].append(voice)

                # 填充下拉列表，中文语音优先
                voice_names = []
                # 定义语言排序：中文语言放前面
                def lang_sort_key(lang):
                    if lang.startswith('zh-'):
                        return ('0', lang)  # 中文排最前
                    else:
                        return ('1', lang)  # 其他语言按字母排序

                for lang in sorted(grouped_voices.keys(), key=lang_sort_key):
                    for voice in sorted(grouped_voices[lang], key=lambda x: x.get('LocalName')):
                        gender = '女' if voice.get('Gender') == 'Female' else '男'
                        display_name = "{} ({}) - {}".format(voice.get('LocalName'), gender, lang)
                        voice_names.append((display_name, voice.get('ShortName')))

                self.voice_map = {name: shortname for name, shortname in voice_names}
                self.voice_combo['values'] = [name for name, _ in voice_names]

                # 恢复上次选择的语音
                saved_shortname = self.config.get('voice')
                for display, shortname in self.voice_map.items():
                    if shortname == saved_shortname:
                        self.voice_combo.set(display)
                        break
                else: # 如果没找到，设置第一个
                    if self.voice_combo['values']:
                        self.voice_combo.current(0)

                self.on_voice_change() # 更新风格
                self.voices_loaded = True  # 标记加载成功
                self.update_status("语音列表加载成功。")
                logger.info("语音列表加载成功")

            else:
                error_msg = "加载语音列表失败: HTTP {}".format(response.status_code)
                logger.error(error_msg)
                self.update_status(error_msg, is_error=True)
                self.voices_loaded = False

        except requests.exceptions.Timeout:
            error_msg = "加载语音列表超时，请检查API地址和网络连接"
            logger.error(error_msg)
            self.update_status(error_msg, is_error=True)
            self.voices_loaded = False

        except requests.exceptions.RequestException as e:
            error_msg = "网络错误，无法加载语音: {}".format(e)
            logger.error(error_msg)
            self.update_status(error_msg, is_error=True)
            self.voices_loaded = False

        except Exception as e:
            error_msg = "加载语音列表时发生错误: {}".format(e)
            logger.error(error_msg)
            self.update_status(error_msg, is_error=True)
            self.voices_loaded = False

    def on_voice_change(self, event=None):
        """当语音选择变化时，更新风格列表"""
        selected_display_name = self.voice_var.get()
        selected_short_name = self.voice_map.get(selected_display_name)
        
        if not selected_short_name:
            return

        self.voice_var.set(selected_display_name) # 确保变量更新

        # 找到对应的语音对象
        selected_voice_obj = next((v for v in self.all_voices if v['ShortName'] == selected_short_name), None)
        
        style_list = ['general']
        if selected_voice_obj and 'StyleList' in selected_voice_obj:
            style_list.extend(sorted(s for s in selected_voice_obj['StyleList'] if s != 'general'))
            
        self.style_combo['values'] = style_list
        
        # 恢复上次选择的风格，否则设为 'general'
        saved_style = self.config.get('style')
        if saved_style in style_list:
            self.style_combo.set(saved_style)
        else:
            self.style_combo.set('general')

    # --- UI 控件创建 ---
    def create_widgets(self):
        # 主框架
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # API Key
        api_frame = ttk.LabelFrame(main_frame, text="API 设置", padding="10")
        api_frame.pack(fill=tk.X, pady=5)

        ttk.Label(api_frame, text="API Key:").grid(row=0, column=0, sticky="w", padx=5)
        self.api_key_var = tk.StringVar(value=self.config.get('api_key'))
        api_key_entry = ttk.Entry(api_frame, textvariable=self.api_key_var, width=50, show="*")
        api_key_entry.grid(row=0, column=1, sticky="ew", padx=5)

        ttk.Label(api_frame, text="TTS API:").grid(row=1, column=0, sticky="w", padx=5, pady=(5,0))
        self.api_url_var = tk.StringVar(value=self.config.get('api_url', DEFAULT_CONFIG['api_url']))
        api_url_entry = ttk.Entry(api_frame, textvariable=self.api_url_var, width=50)
        api_url_entry.grid(row=1, column=1, sticky="ew", padx=5, pady=(5,0))

        ttk.Label(api_frame, text="Voices API:").grid(row=2, column=0, sticky="w", padx=5, pady=(5,0))
        self.api_voices_url_var = tk.StringVar(value=self.config.get('api_voices_url', DEFAULT_CONFIG['api_voices_url']))
        api_voices_url_entry = ttk.Entry(api_frame, textvariable=self.api_voices_url_var, width=50)
        api_voices_url_entry.grid(row=2, column=1, sticky="ew", padx=5, pady=(5,0))

        # 重新加载语音列表按钮
        reload_voices_btn = ttk.Button(api_frame, text="重新加载语音列表", command=self.reload_voices)
        reload_voices_btn.grid(row=3, column=1, sticky="e", padx=5, pady=(5,0))

        api_frame.grid_columnconfigure(1, weight=1)

        # 文本区域
        text_frame = ttk.LabelFrame(main_frame, text="阅读文本", padding="10")
        text_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        self.text_area = scrolledtext.ScrolledText(text_frame, wrap=tk.WORD, height=10, font=("Segoe UI", 10))
        self.text_area.pack(fill=tk.BOTH, expand=True)

        # 控制按钮
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(fill=tk.X, pady=5)

        self.read_clipboard_button = ttk.Button(button_frame, text="读取剪切板并朗读", command=self.get_from_clipboard)
        self.read_clipboard_button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 5))

        self.play_button = ttk.Button(button_frame, text="朗读上方文本", command=self.play_tts)
        self.play_button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)

        self.pause_button = ttk.Button(button_frame, text="暂停", command=self.toggle_pause)
        self.pause_button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)
        self.pause_button.config(state='disabled')  # 初始禁用

        self.stop_button = ttk.Button(button_frame, text="停止", command=self.stop_playback)
        self.stop_button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(5, 0))

        # 自动监听选项和替换规则管理
        monitor_frame = ttk.Frame(main_frame)
        monitor_frame.pack(fill=tk.X, pady=5)

        self.auto_monitor_var = tk.BooleanVar(value=self.config.get('auto_monitor', False))
        auto_monitor_check = ttk.Checkbutton(
            monitor_frame,
            text="自动监听剪贴板",
            variable=self.auto_monitor_var,
            command=self.toggle_monitor
        )
        auto_monitor_check.pack(side=tk.LEFT, padx=5)

        # 字幕显示开关
        self.show_subtitle_var = tk.BooleanVar(value=self.config.get('show_subtitle', True))
        subtitle_check = ttk.Checkbutton(
            monitor_frame,
            text="显示桌面字幕",
            variable=self.show_subtitle_var,
            command=self.toggle_subtitle
        )
        subtitle_check.pack(side=tk.LEFT, padx=5)

        # 剪贴板模式选择（替换/追加）
        self.clipboard_mode_var = tk.StringVar(value="replace")
        mode_label = ttk.Label(monitor_frame, text="模式:")
        mode_label.pack(side=tk.LEFT, padx=(10, 2))

        replace_radio = ttk.Radiobutton(
            monitor_frame,
            text="替换",
            value="replace",
            variable=self.clipboard_mode_var,
            command=self.on_mode_change
        )
        replace_radio.pack(side=tk.LEFT, padx=2)

        append_radio = ttk.Radiobutton(
            monitor_frame,
            text="追加",
            value="append",
            variable=self.clipboard_mode_var,
            command=self.on_mode_change
        )
        append_radio.pack(side=tk.LEFT, padx=2)

        # 剪贴板历史导航
        nav_label = ttk.Label(monitor_frame, text="|")
        nav_label.pack(side=tk.LEFT, padx=5)

        self.prev_button = ttk.Button(
            monitor_frame,
            text="◀ 上一段",
            command=lambda: self.navigate_clipboard_history("prev"),
            state='disabled'
        )
        self.prev_button.pack(side=tk.LEFT, padx=2)

        self.next_button = ttk.Button(
            monitor_frame,
            text="下一段 ▶",
            command=lambda: self.navigate_clipboard_history("next"),
            state='disabled'
        )
        self.next_button.pack(side=tk.LEFT, padx=2)

        # 第二行：其他按钮
        monitor_frame2 = ttk.Frame(main_frame)
        monitor_frame2.pack(fill=tk.X, pady=(0, 5))

        # 添加管理替换规则按钮
        manage_replacements_btn = ttk.Button(
            monitor_frame2,
            text="管理替换规则",
            command=self.open_replacements_window
        )
        manage_replacements_btn.pack(side=tk.LEFT, padx=5)

        # 添加查看日志按钮
        view_log_btn = ttk.Button(
            monitor_frame2,
            text="查看日志",
            command=self.open_log_window
        )
        view_log_btn.pack(side=tk.LEFT, padx=5)

        # 语音和风格设置
        voice_style_frame = ttk.Frame(main_frame)
        voice_style_frame.pack(fill=tk.X, pady=5)
        voice_style_frame.columnconfigure(1, weight=1)
        voice_style_frame.columnconfigure(3, weight=1)

        ttk.Label(voice_style_frame, text="语音:").grid(row=0, column=0, padx=5, sticky="w")
        self.voice_var = tk.StringVar()
        self.voice_combo = ttk.Combobox(voice_style_frame, textvariable=self.voice_var, state="readonly")
        self.voice_combo.grid(row=0, column=1, sticky="ew")
        self.voice_combo.bind("<<ComboboxSelected>>", self.on_voice_change)
        
        ttk.Label(voice_style_frame, text="风格:").grid(row=0, column=2, padx=(10, 5), sticky="w")
        self.style_var = tk.StringVar()
        self.style_combo = ttk.Combobox(voice_style_frame, textvariable=self.style_var, state="readonly")
        self.style_combo.grid(row=0, column=3, sticky="ew")

        # 语速和音调
        rate_pitch_frame = ttk.Frame(main_frame)
        rate_pitch_frame.pack(fill=tk.X, pady=10)
        rate_pitch_frame.columnconfigure(1, weight=1)

        # 语速
        ttk.Label(rate_pitch_frame, text="语速:").grid(row=0, column=0, sticky="w")
        self.rate_label = ttk.Label(rate_pitch_frame, text="{}%".format(self.config.get('rate')), width=5)
        self.rate_label.grid(row=0, column=2)
        self.rate_scale = ttk.Scale(rate_pitch_frame, from_=-100, to=100, orient=tk.HORIZONTAL,
                                     command=lambda v: self.rate_label.config(text="{}%".format(int(float(v)))))
        self.rate_scale.set(self.config.get('rate'))
        self.rate_scale.grid(row=0, column=1, sticky="ew", padx=5)

        # 音调
        ttk.Label(rate_pitch_frame, text="音调:").grid(row=1, column=0, sticky="w", pady=(10,0))
        self.pitch_label = ttk.Label(rate_pitch_frame, text="{}%".format(self.config.get('pitch')), width=5)
        self.pitch_label.grid(row=1, column=2, pady=(10,0))
        self.pitch_scale = ttk.Scale(rate_pitch_frame, from_=-100, to=100, orient=tk.HORIZONTAL,
                                      command=lambda v: self.pitch_label.config(text="{}%".format(int(float(v)))))
        self.pitch_scale.set(self.config.get('pitch'))
        self.pitch_scale.grid(row=1, column=1, sticky="ew", padx=5, pady=(10,0))

        # 分段长度设置
        segment_frame = ttk.Frame(main_frame)
        segment_frame.pack(fill=tk.X, pady=5)
        segment_frame.columnconfigure(1, weight=1)

        ttk.Label(segment_frame, text="分段长度:").grid(row=0, column=0, sticky="w")
        self.segment_length_var = tk.StringVar(value=str(self.config.get('segment_length', 500)))
        self.segment_length_label = ttk.Label(segment_frame, text="{}字符".format(self.config.get('segment_length', 500)), width=10)
        self.segment_length_label.grid(row=0, column=2)

        def update_segment_label(v):
            val = int(float(v))
            self.segment_length_label.config(text="{}字符".format(val))
            self.segment_length_var.set(str(val))

        self.segment_length_scale = ttk.Scale(segment_frame, from_=100, to=2000, orient=tk.HORIZONTAL,
                                             command=update_segment_label)
        self.segment_length_scale.set(self.config.get('segment_length', 500))
        self.segment_length_scale.grid(row=0, column=1, sticky="ew", padx=5)

        info_label = ttk.Label(segment_frame, text="(按句号>逗号>空格优先分段)", font=("", 8))
        info_label.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2,0))

        # 状态栏
        self.status_var = tk.StringVar(value="准备就绪")
        self.status_label = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=5)
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X)

        # 绑定窗口关闭事件
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # 绑定键盘快捷键
        self.root.bind('<Control-p>', lambda e: self.play_tts())  # Ctrl+P 播放
        self.root.bind('<Control-s>', lambda e: self.stop_playback())  # Ctrl+S 停止
        self.root.bind('<Control-v>', lambda e: self.get_from_clipboard())  # Ctrl+V 读取剪贴板
        self.root.bind('<space>', self._on_space_key)  # 空格键 暂停/继续（避免文本框冲突）
        self.root.bind('<Escape>', lambda e: self.stop_playback())  # Esc 停止

    def open_replacements_window(self):
        """打开管理替换规则的窗口"""
        # 创建新窗口
        replace_window = tk.Toplevel(self.root)
        replace_window.title("管理文本替换规则")
        replace_window.geometry("500x400")

        # 说明标签
        info_label = ttk.Label(replace_window, text="添加自定义替换规则（查找内容 -> 替换为）")
        info_label.pack(pady=10)

        # 列表框显示现有规则
        list_frame = ttk.Frame(replace_window)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.replacements_listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set)
        self.replacements_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.replacements_listbox.yview)

        # 加载现有规则
        self.refresh_replacements_list()

        # 添加新规则的输入框
        input_frame = ttk.Frame(replace_window)
        input_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(input_frame, text="查找:").grid(row=0, column=0, sticky="w", padx=5)
        self.find_entry = ttk.Entry(input_frame, width=20)
        self.find_entry.grid(row=0, column=1, padx=5, sticky="ew")

        ttk.Label(input_frame, text="替换为:").grid(row=0, column=2, sticky="w", padx=5)
        self.replace_entry = ttk.Entry(input_frame, width=20)
        self.replace_entry.grid(row=0, column=3, padx=5, sticky="ew")

        input_frame.columnconfigure(1, weight=1)
        input_frame.columnconfigure(3, weight=1)

        # 按钮框
        button_frame = ttk.Frame(replace_window)
        button_frame.pack(fill=tk.X, padx=10, pady=10)

        ttk.Button(button_frame, text="添加规则", command=self.add_replacement_rule).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="删除选中", command=self.delete_replacement_rule).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="关闭", command=replace_window.destroy).pack(side=tk.RIGHT, padx=5)

    def refresh_replacements_list(self):
        """刷新替换规则列表显示"""
        self.replacements_listbox.delete(0, tk.END)
        replacements = self.config.get('custom_replacements', [])
        for replacement in replacements:
            find_text = replacement.get('find', '')
            replace_text = replacement.get('replace', '')
            display_text = '"{}" -> "{}"'.format(find_text, replace_text)
            self.replacements_listbox.insert(tk.END, display_text)

    def add_replacement_rule(self):
        """添加新的替换规则"""
        find_text = self.find_entry.get().strip()
        replace_text = self.replace_entry.get()

        if not find_text:
            messagebox.showwarning("警告", "查找内容不能为空！")
            return

        # 添加到配置
        if 'custom_replacements' not in self.config:
            self.config['custom_replacements'] = []

        self.config['custom_replacements'].append({
            'find': find_text,
            'replace': replace_text
        })

        # 保存配置
        self.save_config()

        # 刷新列表
        self.refresh_replacements_list()

        # 清空输入框
        self.find_entry.delete(0, tk.END)
        self.replace_entry.delete(0, tk.END)

        self.update_status("已添加替换规则: '{}' -> '{}'".format(find_text, replace_text))

    def delete_replacement_rule(self):
        """删除选中的替换规则"""
        selection = self.replacements_listbox.curselection()
        if not selection:
            messagebox.showwarning("警告", "请先选择要删除的规则！")
            return

        index = selection[0]
        replacements = self.config.get('custom_replacements', [])

        if 0 <= index < len(replacements):
            deleted = replacements.pop(index)
            self.save_config()
            self.refresh_replacements_list()
            self.update_status("已删除替换规则")

    def open_log_window(self):
        """打开日志查看窗口"""
        log_window = tk.Toplevel(self.root)
        log_window.title("日志查看器")
        log_window.geometry("800x600")

        # 创建工具栏
        toolbar = ttk.Frame(log_window)
        toolbar.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(toolbar, text="刷新日志", command=lambda: self.refresh_log(log_text)).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="清空日志", command=lambda: self.clear_log(log_text)).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="保存日志", command=self.save_log_to_file).pack(side=tk.LEFT, padx=2)

        # 日志显示区域
        log_frame = ttk.Frame(log_window)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        scrollbar = ttk.Scrollbar(log_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        log_text = tk.Text(log_frame, wrap=tk.WORD, yscrollcommand=scrollbar.set, font=("Consolas", 9))
        log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=log_text.yview)

        # 加载日志内容
        self.refresh_log(log_text)

    def refresh_log(self, log_text):
        """刷新日志内容"""
        try:
            log_text.delete('1.0', tk.END)
            if os.path.exists(LOG_FILE):
                with open(LOG_FILE, 'r', encoding='utf-8') as f:
                    content = f.read()
                    log_text.insert(tk.END, content)
                    # 滚动到底部
                    log_text.see(tk.END)
            else:
                log_text.insert(tk.END, "日志文件不存在")
        except Exception as e:
            log_text.insert(tk.END, "读取日志失败: {}".format(e))

    def clear_log(self, log_text):
        """清空日志"""
        try:
            if messagebox.askyesno("确认", "确定要清空日志文件吗？"):
                with open(LOG_FILE, 'w', encoding='utf-8') as f:
                    f.write("")
                logger.info("========== 日志已清空 ==========")
                self.refresh_log(log_text)
        except Exception as e:
            messagebox.showerror("错误", "清空日志失败: {}".format(e))

    def save_log_to_file(self):
        """保存日志到文件"""
        from tkinter import filedialog
        try:
            filename = filedialog.asksaveasfilename(
                defaultextension=".log",
                filetypes=[("日志文件", "*.log"), ("文本文件", "*.txt"), ("所有文件", "*.*")]
            )
            if filename:
                with open(LOG_FILE, 'r', encoding='utf-8') as src:
                    content = src.read()
                with open(filename, 'w', encoding='utf-8') as dst:
                    dst.write(content)
                messagebox.showinfo("成功", "日志已保存到: {}".format(filename))
        except Exception as e:
            messagebox.showerror("错误", "保存日志失败: {}".format(e))

    def on_closing(self):
        """窗口关闭时保存配置并退出"""
        try:
            self.save_config()
        except Exception as e:
            print("保存配置失败: {}".format(e))
        finally:
            # 销毁字幕窗口
            if self.subtitle_window:
                try:
                    self.subtitle_window.destroy()
                except Exception as e:
                    logger.warning("销毁字幕窗口失败: {}".format(e))
            pygame.quit()
            self.root.destroy()

if __name__ == "__main__":
    app_root = tk.Tk()
    app = TTSApp(app_root)
    app_root.mainloop()
