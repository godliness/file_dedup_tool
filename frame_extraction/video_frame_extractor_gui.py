"""
视频抽帧工具 - GUI版本
为计算机小白用户设计的简单易用的视频抽帧工具
"""
import os
import sys
import re
import subprocess
import logging
import shutil
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime
from functools import wraps

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 软件授权配置（打包时设置）
# 注意：BUILD_TIME 在打包时会被记录为打包时刻的时间戳，打包后这个值会被"冻结"在exe中
# 运行时，程序会使用系统时间（datetime.now()）来计算剩余授权时间
BUILD_TIME = datetime(2025, 12, 24, 17, 39, 0)  # 打包时间（固定为2025-12-23 17:48:00，作为授权基础时间）
EXPIRY_SECONDS = 90 * 24 * 60 * 60  # 授权有效期（秒），15天 = 1296000秒

# FFmpeg路径（优先使用同目录下的ffmpeg.exe）
FFMPEG_PATH = None


def get_resource_path(relative_path):
    """获取资源文件的绝对路径（支持打包后的exe）"""
    try:
        # PyInstaller创建的临时文件夹路径
        base_path = sys._MEIPASS
    except AttributeError:
        # 开发环境
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


def extract_ffmpeg_from_bundle():
    """从打包的资源中提取FFmpeg到exe同目录"""
    if getattr(sys, 'frozen', False):
        # 打包后的exe文件
        exe_dir = os.path.dirname(sys.executable)
    else:
        # 开发环境
        exe_dir = os.path.dirname(os.path.abspath(__file__))
    
    target_ffmpeg = os.path.join(exe_dir, 'ffmpeg.exe')
    
    # 如果已经存在，直接返回
    if os.path.exists(target_ffmpeg):
        return target_ffmpeg
    
    # 尝试从打包的资源中提取
    try:
        # 尝试从打包的资源中读取ffmpeg.exe
        bundled_ffmpeg = get_resource_path('ffmpeg.exe')
        if os.path.exists(bundled_ffmpeg):
            # 复制到exe同目录
            shutil.copy2(bundled_ffmpeg, target_ffmpeg)
            logger.info(f"已从打包资源中提取FFmpeg到: {target_ffmpeg}")
            return target_ffmpeg
    except Exception as e:
        logger.warning(f"从打包资源提取FFmpeg失败: {e}")
    
    return None


def find_ffmpeg():
    """查找FFmpeg可执行文件路径"""
    global FFMPEG_PATH
    
    if getattr(sys, 'frozen', False):
        # 打包后的exe文件
        exe_dir = os.path.dirname(sys.executable)
    else:
        # 开发环境
        exe_dir = os.path.dirname(os.path.abspath(__file__))
    
    # 1. 检查同目录下的ffmpeg.exe
    local_ffmpeg = os.path.join(exe_dir, 'ffmpeg.exe')
    if os.path.exists(local_ffmpeg):
        FFMPEG_PATH = local_ffmpeg
        return True
    
    # 2. 尝试从打包的资源中提取FFmpeg
    extracted_ffmpeg = extract_ffmpeg_from_bundle()
    if extracted_ffmpeg and os.path.exists(extracted_ffmpeg):
        FFMPEG_PATH = extracted_ffmpeg
        return True
    
    # 3. 检查同目录下的ffmpeg文件夹
    ffmpeg_bin = os.path.join(exe_dir, 'ffmpeg', 'bin', 'ffmpeg.exe')
    if os.path.exists(ffmpeg_bin):
        FFMPEG_PATH = ffmpeg_bin
        return True
    
    # 4. 检查系统PATH中的ffmpeg
    try:
        subprocess.run(['ffmpeg', '-version'], 
                      stdout=subprocess.PIPE, 
                      stderr=subprocess.PIPE, 
                      check=True,
                      timeout=5)
        FFMPEG_PATH = 'ffmpeg'
        return True
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        pass
    
    FFMPEG_PATH = None
    return False


def check_ffmpeg():
    """检查ffmpeg是否可用"""
    return find_ffmpeg()


def timing(func):
    """简单的耗时装饰器"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = datetime.now()
        result = func(*args, **kwargs)
        elapsed = (datetime.now() - start).seconds
        return result, elapsed
    return wrapper


def total_extract(video_path, save_dir, n):
    """提取所有帧"""
    if FFMPEG_PATH is None:
        raise RuntimeError("FFmpeg未找到，请确保FFmpeg已安装")
    the_video_name = os.path.basename(video_path).split(".")[0]
    command = [
        FFMPEG_PATH,
        '-i', video_path,
        '-f', 'image2',
        '-vf', "showinfo=checksum=0",
        '-vsync', '0',
        os.path.join(save_dir, f'{the_video_name}_%d.jpg')
    ]

    show_info_prefix = re.compile(r"^\[Parsed_showinfo_(\d+).*n:\s*\d+")
    p = subprocess.Popen(command, stderr=subprocess.PIPE, encoding='utf-8', errors='ignore')
    stderr = p.stderr
    assert stderr is not None, "Failed to fork training process"
    map_dict = {}
    output_frame = -1
    for line in stderr:
        txt_line = line.strip()
        m = show_info_prefix.match(txt_line)
        if m:
            origin_frame = txt_line.split('n:', 1)[1].split('pts_time:', 1)[0].split('p',1)[0].strip()
            output_frame += 1
            map_dict[output_frame] = origin_frame

    if p.wait() != 0:
        raise RuntimeError("视频解码失败")

    return map_dict


@timing
def decord_decode_video(video_path, save_dir, n, video_frame, video_frame_second):
    """按指定帧率提取视频帧"""
    if video_frame_second == 0 or video_frame == 0:
        logger.warning("video_frame_second or video_frame is 0, use total_extract")
        return total_extract(video_path, save_dir, n)
    
    if FFMPEG_PATH is None:
        raise RuntimeError("FFmpeg未找到，请确保FFmpeg已安装")
    the_video_name = os.path.basename(video_path).split(".")[0]
    command = [
        FFMPEG_PATH,
        '-i', video_path,
        '-f', 'image2',
        '-vf', f"showinfo=checksum=0,select='isnan(prev_selected_t * {video_frame/video_frame_second})+gt(floor(t * {video_frame/video_frame_second})\,floor(prev_selected_t * {video_frame/video_frame_second}))',showinfo=checksum=0",
        '-vsync', '0',
        os.path.join(save_dir, f'{the_video_name}_%d.jpg')
    ]
    
    show_info_prefix = re.compile(r"^\[Parsed_showinfo_(\d+).*n:\s*\d+")
    origin_show_info = 0
    p = subprocess.Popen(command, stderr=subprocess.PIPE, encoding='utf-8', errors='ignore')
    stderr = p.stderr
    assert stderr is not None, "Failed to fork training process"
    map_dict = {}
    origin_frame = -1
    output_frame = -1
    for line in stderr:
        txt_line = line.strip()
        m = show_info_prefix.match(txt_line)
        if m:
            if int(m.group(1)) == origin_show_info:
                origin_frame += 1
            else:
                output_frame += 1
                map_dict[output_frame] = origin_frame

    if p.wait() != 0:
        raise RuntimeError("视频处理失败")

    return map_dict



def create_paths(base_folder, *subfolders):
    """创建文件夹"""
    os.makedirs(base_folder, exist_ok=True)
    for subfolder in subfolders:
        os.makedirs(os.path.join(base_folder, subfolder), exist_ok=True)


class VideoFrameExtractorGUI:
    """视频抽帧工具GUI界面"""
    
    def __init__(self, root):
        self.root = root
        self.root.title("视频抽帧工具")
        self.root.geometry("650x540")
        self.root.resizable(False, False)
        
        # 卡通风格配色方案
        self.colors = {
            'bg': '#FFF8E1',           # 背景色（温暖的米黄色）
            'primary': '#FF6B9D',      # 主色调（粉红色）
            'success': '#4ECDC4',      # 成功色（青绿色）
            'warning': '#FFB347',      # 警告色（橙黄色）
            'error': '#FF6B6B',        # 错误色（珊瑚红）
            'text': '#5D4E75',          # 文本色（紫灰色）
            'text_light': '#8B7FA8',    # 浅文本色
            'border': '#FFD4A3',        # 边框色（浅橙色）
            'entry_bg': '#FFFFFF',      # 输入框背景
            'button_hover': '#FF8FB3',  # 按钮悬停色（浅粉色）
            'button_active': '#FF4D7A', # 按钮激活色（深粉色）
            'title_bg': '#FFB6C1'       # 标题背景（浅粉色）
        }
        
        # 设置窗口背景色
        self.root.configure(bg=self.colors['bg'])
        
        # 配置ttk样式
        style = ttk.Style()
        style.theme_use('clam')
        # 自定义进度条样式
        style.configure("TProgressbar",
                       background=self.colors['primary'],
                       troughcolor=self.colors['border'],
                       borderwidth=0,
                       lightcolor=self.colors['primary'],
                       darkcolor=self.colors['primary'])
        
        # 变量
        self.video_path = tk.StringVar()
        self.save_dir = tk.StringVar()
        self.video_frame = tk.StringVar(value="1帧")
        self.video_frame_second = tk.StringVar(value="1秒")
        self.extract_all = tk.BooleanVar(value=False)
        self.input_mode = tk.StringVar(value="文件")  # "文件" 或 "文件夹"
        
        # 软件授权相关（基于打包时间和系统时间）
        self.build_time = BUILD_TIME  # 打包时间（授权基础时间）
        self.expiry_seconds = EXPIRY_SECONDS  # 授权有效期（秒）
        self.expiry_time = self.build_time.timestamp() + self.expiry_seconds  # 过期时间戳
        self.is_expired = False  # 授权是否过期
        self.countdown_label = None  # 倒计时显示标签
        
        # 检查ffmpeg（会自动尝试从打包资源中提取）
        if not check_ffmpeg():
            ffmpeg_help = (
                "未检测到FFmpeg！\n\n"
                "如果这是打包版本，请确保ffmpeg.exe已正确打包。\n\n"
                "否则，请选择以下方式之一：\n\n"
                "方式1（推荐）：\n"
                "1. 下载FFmpeg：https://www.gyan.dev/ffmpeg/builds/\n"
                "2. 解压后，将ffmpeg.exe放到本程序同目录下\n"
                "   或创建ffmpeg\\bin文件夹，将ffmpeg.exe放入其中\n\n"
                "方式2：\n"
                "1. 下载并安装FFmpeg\n"
                "2. 添加到系统PATH环境变量\n"
                "3. 重启本程序\n\n"
                "详细说明请查看README.md"
            )
            messagebox.showerror("错误", ffmpeg_help)
        
        self.create_widgets()
    
    def check_expiry(self):
        """检查软件授权是否已过期
        
        授权机制说明：
        - BUILD_TIME：在打包时记录，打包后值被"冻结"在exe中
        - 运行时：使用系统时间（datetime.now()）与打包时间对比，计算剩余授权时间
        - 过期判断：系统时间 >= (打包时间 + 授权有效期) 则过期
        """
        # 使用系统当前时间（不是打包时间）来计算剩余授权时间
        current_time = datetime.now().timestamp()
        if current_time >= self.expiry_time:
            self.is_expired = True
            messagebox.showerror(
                "软件许可已过期",
                "软件许可已过期，请联系管理员。"
            )
            # 禁用开始提取按钮
            if hasattr(self, 'start_button'):
                self.start_button.config(state=tk.DISABLED)
    
    def update_countdown(self):
        """更新授权倒计时显示
        
        使用系统时间（datetime.now()）与打包时记录的BUILD_TIME对比，
        计算并显示剩余授权时间
        """
        if not self.countdown_label:
            return
        
        # 使用系统当前时间（运行时获取）计算剩余授权时间
        # self.expiry_time 是基于打包时记录的 BUILD_TIME 计算的
        current_time = datetime.now().timestamp()
        remaining_seconds = int(self.expiry_time - current_time)
        
        if remaining_seconds <= 0:
            self.countdown_label.config(
                text="⏰ 授权已过期",
                fg=self.colors['error']
            )
            self.is_expired = True
            # 禁用开始提取按钮
            if hasattr(self, 'start_button'):
                self.start_button.config(state=tk.DISABLED)
        else:
            # 计算剩余时间
            days = remaining_seconds // (24 * 60 * 60)
            hours = (remaining_seconds % (24 * 60 * 60)) // (60 * 60)
            minutes = (remaining_seconds % (60 * 60)) // 60
            seconds = remaining_seconds % 60
            
            if days > 0:
                countdown_text = f"⏰ 授权剩余 {days}天 {hours:02d}:{minutes:02d}:{seconds:02d}"
            else:
                countdown_text = f"⏰ 授权剩余 {hours:02d}:{minutes:02d}:{seconds:02d}"
            
            # 根据剩余时间设置颜色
            if remaining_seconds < 24 * 60 * 60:  # 少于1天
                color = self.colors['error']
            elif remaining_seconds < 3 * 24 * 60 * 60:  # 少于3天
                color = self.colors['warning']
            else:
                color = self.colors['text']
            
            self.countdown_label.config(
                text=countdown_text,
                fg=color
            )
        
        # 每秒更新一次
        self.root.after(1000, self.update_countdown)
    
    def create_styled_button(self, parent, text, command, width=10, height=1, 
                            font_size=10, bg_color=None, hover_color=None, active_color=None):
        """创建带悬停效果的样式化按钮"""
        if bg_color is None:
            bg_color = self.colors['primary']
        if hover_color is None:
            hover_color = self.colors['button_hover']
        if active_color is None:
            active_color = self.colors['button_active']
        
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            font=("微软雅黑", font_size),
            bg=bg_color,
            fg="white",
            width=width,
            height=height,
            relief=tk.FLAT,
            cursor="hand2",
            activebackground=active_color,
            activeforeground="white",
            borderwidth=0,
            padx=16,
            pady=8
        )
        
        # 添加悬停效果
        def on_enter(e):
            btn['bg'] = hover_color
        
        def on_leave(e):
            btn['bg'] = bg_color
        
        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)
        
        return btn
    
    def create_widgets(self):
        """创建界面组件"""
        # 标题区域（带背景色，卡通风格）
        title_frame = tk.Frame(self.root, bg=self.colors['title_bg'], height=85)
        title_frame.pack(fill=tk.X)
        title_frame.pack_propagate(False)
        
        # 标题左侧
        title_label = tk.Label(
            title_frame, 
            text="🎬 视频抽帧工具 🎬", 
            font=("微软雅黑", 22, "bold"),
            bg=self.colors['title_bg'],
            fg=self.colors['text']
        )
        title_label.pack(side=tk.LEFT, padx=24, pady=20)
        
        # 倒计时显示（右上角）
        countdown_frame = tk.Frame(title_frame, bg=self.colors['title_bg'])
        countdown_frame.pack(side=tk.RIGHT, padx=24, pady=12)
        
        self.countdown_label = tk.Label(
            countdown_frame,
            text="",
            font=("微软雅黑", 10, "bold"),
            bg=self.colors['title_bg'],
            fg=self.colors['text']
        )
        self.countdown_label.pack()
        
        # 检查是否过期并启动倒计时更新
        self.check_expiry()
        self.update_countdown()
        
        # 主容器
        main_container = tk.Frame(self.root, bg=self.colors['bg'])
        main_container.pack(fill=tk.BOTH, expand=True, padx=28, pady=(24, 16))
        
        # 视频文件选择
        frame1 = tk.Frame(main_container, bg=self.colors['bg'])
        frame1.pack(fill=tk.X, pady=(0, 18))
        
        label1 = tk.Label(
            frame1, 
            text="📹 视频文件:", 
            font=("微软雅黑", 11, "bold"),
            bg=self.colors['bg'],
            fg=self.colors['text'],
            width=12,
            anchor='w'
        )
        label1.pack(side=tk.LEFT)
        
        entry1 = tk.Entry(
            frame1, 
            textvariable=self.video_path, 
            width=35,
            font=("微软雅黑", 10),
            bg=self.colors['entry_bg'],
            fg=self.colors['text'],
            relief=tk.SOLID,
            borderwidth=1,
            highlightthickness=2,
            highlightbackground=self.colors['border'],
            highlightcolor=self.colors['primary']
        )
        entry1.pack(side=tk.LEFT, padx=(0, 10))
        
        self.browse_video_btn = self.create_styled_button(
            frame1,
            text="浏览",
            command=self.browse_video,
            width=8
        )
        self.browse_video_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        # 选择模式下拉框（放在浏览按钮右侧）
        self.mode_combo = ttk.Combobox(
            frame1,
            textvariable=self.input_mode,
            width=8,
            state="readonly",
            font=("微软雅黑", 9),
            values=("文件", "文件夹")
        )
        self.mode_combo.current(0)  # 默认选择"文件"
        self.mode_combo.bind("<<ComboboxSelected>>", lambda e: self.on_mode_change())
        self.mode_combo.pack(side=tk.LEFT)
        
        # 保存目录选择
        frame2 = tk.Frame(main_container, bg=self.colors['bg'])
        frame2.pack(fill=tk.X, pady=(0, 20))
        
        label2 = tk.Label(
            frame2, 
            text="📁 保存目录:", 
            font=("微软雅黑", 11, "bold"),
            bg=self.colors['bg'],
            fg=self.colors['text'],
            width=12,
            anchor='w'
        )
        label2.pack(side=tk.LEFT)
        
        entry2 = tk.Entry(
            frame2, 
            textvariable=self.save_dir, 
            width=35,
            font=("微软雅黑", 10),
            bg=self.colors['entry_bg'],
            fg=self.colors['text'],
            relief=tk.SOLID,
            borderwidth=1,
            highlightthickness=2,
            highlightbackground=self.colors['border'],
            highlightcolor=self.colors['primary']
        )
        entry2.pack(side=tk.LEFT, padx=(0, 10))
        
        self.browse_save_btn = self.create_styled_button(
            frame2,
            text="浏览",
            command=self.browse_save_dir,
            width=8
        )
        self.browse_save_btn.pack(side=tk.LEFT)
        
        # 保存按钮引用，用于控制启用/禁用
        self.save_dir_entry = entry2
        
        # 抽帧设置区域
        settings_frame = tk.Frame(main_container, bg=self.colors['bg'])
        settings_frame.pack(fill=tk.X, pady=(0, 18))
        
        # 设置标题
        settings_label = tk.Label(
            settings_frame,
            text="⚙️ 抽帧设置",
            font=("微软雅黑", 11, "bold"),
            bg=self.colors['bg'],
            fg=self.colors['text'],
            anchor='w'
        )
        settings_label.pack(fill=tk.X, pady=(0, 12))
        
        frame3 = tk.Frame(settings_frame, bg=self.colors['bg'])
        frame3.pack(fill=tk.X)
        
        self.extract_all_check = tk.Checkbutton(
            frame3,
            text="🎞️ 提取所有帧",
            variable=self.extract_all,
            command=self.toggle_extract_mode,
            font=("微软雅黑", 10),
            bg=self.colors['bg'],
            fg=self.colors['text'],
            activebackground=self.colors['bg'],
            activeforeground=self.colors['text'],
            selectcolor=self.colors['bg']
        )
        self.extract_all_check.pack(side=tk.LEFT)
        
        # 下拉框设置（当不提取所有帧时显示，放在同一行）
        self.frame_rate_frame = tk.Frame(frame3, bg=self.colors['bg'])
        # 根据extract_all的初始状态决定是否显示
        if not self.extract_all.get():
            self.frame_rate_frame.pack(side=tk.LEFT, padx=(20, 0))
        
        # 框1：帧 (video_frame)
        tk.Label(
            self.frame_rate_frame, 
            text="帧:", 
            font=("微软雅黑", 10),
            bg=self.colors['bg'],
            fg=self.colors['text']
        ).pack(side=tk.LEFT, padx=(0, 6))
        
        self.video_frame_combo = ttk.Combobox(
            self.frame_rate_frame,
            textvariable=self.video_frame,
            width=8,
            state="readonly",
            font=("微软雅黑", 10)
        )
        # 生成1到60帧的选项，带单位
        frame_values = [f'{i}帧' for i in range(1, 61)]
        self.video_frame_combo['values'] = tuple(frame_values)
        self.video_frame_combo.current(0)  # 默认选择 '1帧'
        self.video_frame_combo.pack(side=tk.LEFT, padx=(0, 12))
        
        # 框2：s (video_frame_second)
        tk.Label(
            self.frame_rate_frame, 
            text="秒:", 
            font=("微软雅黑", 10),
            bg=self.colors['bg'],
            fg=self.colors['text']
        ).pack(side=tk.LEFT, padx=(0, 6))
        
        self.video_frame_second_combo = ttk.Combobox(
            self.frame_rate_frame,
            textvariable=self.video_frame_second,
            width=8,
            state="readonly",
            font=("微软雅黑", 10)
        )
        # 生成1到60秒的选项，带单位
        second_values = [f'{i}秒' for i in range(1, 61)]
        self.video_frame_second_combo['values'] = tuple(second_values)
        self.video_frame_second_combo.current(0)  # 默认选择 '1秒'
        self.video_frame_second_combo.pack(side=tk.LEFT)
        
        # 进度条区域
        progress_frame = tk.Frame(main_container, bg=self.colors['bg'])
        progress_frame.pack(fill=tk.X, pady=(0, 12))
        
        self.progress = ttk.Progressbar(
            progress_frame, 
            mode='indeterminate', 
            length=580,
            style="TProgressbar"
        )
        self.progress.pack()
        
        # 状态标签
        self.status_label = tk.Label(
            main_container, 
            text="✨ 准备就绪 ✨", 
            font=("微软雅黑", 10),
            fg=self.colors['text_light'],
            bg=self.colors['bg']
        )
        self.status_label.pack(pady=(0, 12))
        
        # 保存目录信息标签（提取完成后显示，使用Frame包含多个Label以支持部分加粗）
        self.save_dir_frame = tk.Frame(main_container, bg=self.colors['bg'])
        self.save_dir_frame.pack(pady=(0, 14))
        
        self.save_dir_label_prefix = tk.Label(
            self.save_dir_frame,
            text="",
            font=("微软雅黑", 9),
            fg=self.colors['success'],
            bg=self.colors['bg']
        )
        self.save_dir_label_prefix.pack(side=tk.LEFT)
        
        self.save_dir_label_path = tk.Label(
            self.save_dir_frame,
            text="",
            font=("微软雅黑", 9, "bold"),
            fg=self.colors['success'],
            bg=self.colors['bg']
        )
        self.save_dir_label_path.pack(side=tk.LEFT)
        
        self.save_dir_label_suffix = tk.Label(
            self.save_dir_frame,
            text="",
            font=("微软雅黑", 9),
            fg=self.colors['success'],
            bg=self.colors['bg']
        )
        self.save_dir_label_suffix.pack(side=tk.LEFT)
        
        # 开始按钮
        button_frame = tk.Frame(main_container, bg=self.colors['bg'])
        button_frame.pack(fill=tk.X, pady=(8, 0))
        
        self.start_button = self.create_styled_button(
            button_frame,
            text="✨ 开始提取 ✨",
            command=self.start_extraction,
            width=20,
            height=1,
            font_size=12,
            bg_color=self.colors['success'],
            hover_color='#3AB5AD',
            active_color='#2A9D95'
        )
        self.start_button.pack()
        
        # 初始化模式状态（设置保存目录的启用状态）
        self.on_mode_change()
    
    def toggle_extract_mode(self):
        """切换提取模式"""
        if self.extract_all.get():
            # 隐藏下拉框
            try:
                self.frame_rate_frame.pack_forget()
            except:
                pass
        else:
            # 显示下拉框（与复选框同一行）
            # 检查是否已经packed
            try:
                self.frame_rate_frame.pack_info()
                # 如果已经packed，先forget再重新pack以确保正确显示
                self.frame_rate_frame.pack_forget()
            except tk.TclError:
                # 如果没有packed，直接pack
                pass
            # 重新pack显示在同一行（复选框后面）
            self.frame_rate_frame.pack(side=tk.LEFT, padx=(20, 0))
            # 强制更新界面
            self.root.update_idletasks()
    
    def on_mode_change(self):
        """选择模式改变时的回调"""
        # 清空当前选择
        self.video_path.set("")
        self.save_dir.set("")
        
        # 根据模式启用/禁用保存目录选择
        if self.input_mode.get() == "文件夹":
            # 文件夹模式：禁用保存目录输入和浏览按钮
            self.save_dir_entry.config(state=tk.DISABLED)
            self.browse_save_btn.config(state=tk.DISABLED)
        else:
            # 文件模式：启用保存目录输入和浏览按钮
            self.save_dir_entry.config(state=tk.NORMAL)
            self.browse_save_btn.config(state=tk.NORMAL)
    
    def find_video_files(self, folder_path):
        """递归搜索文件夹中的所有视频文件"""
        video_extensions = ['.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.m4v', '.3gp', '.webm']
        video_files = []
        
        for root, dirs, files in os.walk(folder_path):
            for file in files:
                file_ext = os.path.splitext(file)[1].lower()
                if file_ext in video_extensions:
                    video_files.append(os.path.join(root, file))
        
        return sorted(video_files)
    
    def browse_video(self):
        """浏览视频文件或文件夹"""
        if self.input_mode.get() == "文件夹":
            # 选择文件夹
            folder_path = filedialog.askdirectory(title="选择视频文件夹")
            if folder_path:
                self.video_path.set(folder_path)
                # 文件夹模式下，保存目录为空（由程序自动处理）
                self.save_dir.set("")
        else:
            # 选择文件
            filename = filedialog.askopenfilename(
                title="选择视频文件",
                filetypes=[
                    ("视频文件", "*.mp4 *.avi *.mov *.mkv *.flv *.wmv"),
                    ("所有文件", "*.*")
                ]
            )
            if filename:
                self.video_path.set(filename)
                # 自动设置保存目录（直接使用视频文件名作为文件夹名）
                default_dir = os.path.join(
                    os.path.dirname(filename),
                    os.path.basename(filename).split(".")[0]
                )
                self.save_dir.set(default_dir)
    
    def browse_save_dir(self):
        """浏览保存目录"""
        # 文件夹模式下不支持手动指定目录
        if self.input_mode.get() == "文件夹":
            messagebox.showwarning(
                "提示", 
                "文件夹模式视频抽帧不支持手动指定目录，请切换到单文件抽帧模式"
            )
            return
        
        dirname = filedialog.askdirectory(title="选择保存目录")
        if dirname:
            self.save_dir.set(dirname)
    
    def validate_inputs(self):
        """验证输入"""
        if not self.video_path.get():
            if self.input_mode.get() == "文件夹":
                messagebox.showerror("错误", "请选择视频文件夹！")
            else:
                messagebox.showerror("错误", "请选择视频文件！")
            return False
        
        path = self.video_path.get()
        if self.input_mode.get() == "文件夹":
            if not os.path.exists(path) or not os.path.isdir(path):
                messagebox.showerror("错误", "视频文件夹不存在！")
                return False
            # 检查文件夹中是否有视频文件
            video_files = self.find_video_files(path)
            if not video_files:
                messagebox.showerror("错误", "所选文件夹中没有找到视频文件！")
                return False
        else:
            if not os.path.exists(path) or not os.path.isfile(path):
                messagebox.showerror("错误", "视频文件不存在！")
                return False
        
        # 文件模式下需要检查保存目录
        if self.input_mode.get() == "文件":
            if not self.save_dir.get():
                messagebox.showerror("错误", "请选择保存目录！")
                return False
        
        if not self.extract_all.get():
            try:
                # 从带单位的文本中提取数字（如"1帧" -> 1）
                frame_str = self.video_frame.get().replace('帧', '')
                frame = int(frame_str)
                if frame <= 0:
                    messagebox.showerror("错误", "帧数必须大于0！")
                    return False
                frame_second_str = self.video_frame_second.get().replace('秒', '')
                frame_second = int(frame_second_str)
                if frame_second <= 0:
                    messagebox.showerror("错误", "秒数必须大于0！")
                    return False
            except ValueError:
                messagebox.showerror("错误", "帧数和秒数必须是整数！")
                return False
        
        if not check_ffmpeg():
            messagebox.showerror(
                "错误", 
                "未检测到FFmpeg！\n\n"
                "请将ffmpeg.exe放到本程序同目录下，或添加到系统PATH环境变量中。"
            )
            return False
        
        return True
    
    def start_extraction(self):
        """开始提取"""
        # 检查软件授权是否过期
        # 授权机制：BUILD_TIME在打包时记录，运行时使用系统时间计算剩余时间
        # 如果系统时间 >= (打包时间 + 授权有效期)，则授权已过期
        current_time = datetime.now().timestamp()  # 使用系统当前时间
        if current_time >= self.expiry_time:  # self.expiry_time基于打包时记录的BUILD_TIME
            self.is_expired = True
            messagebox.showerror(
                "软件许可已过期",
                "软件许可已过期，请联系管理员。"
            )
            # 禁用开始提取按钮
            self.start_button.config(state=tk.DISABLED)
            return
        
        if self.is_expired:
            messagebox.showerror(
                "软件许可已过期",
                "软件许可已过期，请联系管理员。"
            )
            return
        
        if not self.validate_inputs():
            return
        
        # 禁用按钮
        self.start_button.config(state=tk.DISABLED, bg='#D4C5E8', cursor='arrow')
        self.progress.start()
        self.status_label.config(
            text="正在提取帧，请稍候...", 
            fg=self.colors['primary'],
            bg=self.colors['bg']
        )
        # 清空保存目录信息标签
        self.save_dir_label_prefix.config(text="", bg=self.colors['bg'])
        self.save_dir_label_path.config(text="", bg=self.colors['bg'])
        self.save_dir_label_suffix.config(text="", bg=self.colors['bg'])
        self.root.update()
        
        try:
            input_path = self.video_path.get()
            
            # 判断是文件模式还是文件夹模式
            if self.input_mode.get() == "文件夹":
                # 文件夹模式：批量处理
                video_files = self.find_video_files(input_path)
                
                # 检查所有视频对应的保存目录是否存在
                for video_file in video_files:
                    # 为每个视频生成默认保存目录
                    default_dir = os.path.join(
                        os.path.dirname(video_file),
                        os.path.basename(video_file).split(".")[0]
                    )
                    # 检查目录是否已存在且不为空
                    if os.path.exists(default_dir) and os.path.isdir(default_dir):
                        if os.listdir(default_dir):
                            messagebox.showwarning(
                                "目录已存在",
                                f"该抽帧目录已存在：\n{default_dir}\n\n请更换目录，以防数据混乱。"
                            )
                            self.progress.stop()
                            self.status_label.config(
                                text="操作已取消：目录已存在", 
                                fg=self.colors['warning'],
                                bg=self.colors['bg']
                            )
                            self.start_button.config(state=tk.NORMAL, bg=self.colors['success'], cursor='hand2')
                            return
                
                # 批量处理所有视频
                total_frames = 0
                total_elapsed = 0
                start_time = time.time()
                
                for idx, video_file in enumerate(video_files, 1):
                    # 更新状态
                    self.status_label.config(
                        text=f"正在处理 ({idx}/{len(video_files)}): {os.path.basename(video_file)}",
                        fg=self.colors['primary'],
                        bg=self.colors['bg']
                    )
                    self.root.update()
                    
                    # 为每个视频生成默认保存目录
                    save_dir = os.path.join(
                        os.path.dirname(video_file),
                        os.path.basename(video_file).split(".")[0]
                    )
                    
                    # 创建保存目录
                    create_paths(save_dir)
                    
                    # 提取帧
                    if self.extract_all.get():
                        map_dict = total_extract(video_file, save_dir, 1)
                    else:
                        # 从带单位的文本中提取数字（如"1帧" -> 1）
                        video_frame = int(self.video_frame.get().replace('帧', ''))
                        video_frame_second = int(self.video_frame_second.get().replace('秒', ''))
                        # 转换为float传递给函数（函数内部需要浮点数计算）
                        map_dict, _ = decord_decode_video(
                            video_file, save_dir, 1, float(video_frame), float(video_frame_second)
                        )
                    
                    total_frames += len(map_dict)
                
                # 计算总耗时
                total_elapsed = round(time.time() - start_time, 2)
                
                # 显示结果
                self.progress.stop()
                self.status_label.config(
                    text=f"已处理完毕，请查看",
                    fg=self.colors['success'],
                    bg=self.colors['bg']
                )
                
                # 清空保存目录信息标签（文件夹模式不显示具体目录）
                self.save_dir_label_prefix.config(text="", bg=self.colors['bg'])
                self.save_dir_label_path.config(text="", bg=self.colors['bg'])
                self.save_dir_label_suffix.config(text="", bg=self.colors['bg'])
                
                messagebox.showinfo(
                    "成功",
                    f"批量处理完成！\n\n"
                    f"共处理 {len(video_files)} 个视频文件\n"
                    f"共提取 {total_frames} 帧\n"
                    f"耗时：{total_elapsed} 秒"
                )
            else:
                # 文件模式：单个处理
                video_path = input_path
                save_dir = self.save_dir.get()
                
                # 检查保存目录是否已存在且不为空
                if os.path.exists(save_dir) and os.path.isdir(save_dir):
                    # 检查目录是否为空（如果为空，可以继续使用）
                    if os.listdir(save_dir):
                        messagebox.showwarning(
                            "目录已存在",
                            f"该抽帧目录已存在：\n{save_dir}\n\n请更换目录，以防数据混乱。"
                        )
                        self.progress.stop()
                        self.status_label.config(
                            text="操作已取消：目录已存在", 
                            fg=self.colors['warning'],
                            bg=self.colors['bg']
                        )
                        self.start_button.config(state=tk.NORMAL, bg=self.colors['success'], cursor='hand2')
                        return
                
                # 创建保存目录
                create_paths(save_dir)
                
                # 记录开始时间
                start_time = time.time()
                
                # 提取帧
                if self.extract_all.get():
                    map_dict = total_extract(video_path, save_dir, 1)
                    # 计算耗时
                    elapsed = round(time.time() - start_time, 2)
                else:
                    # 从带单位的文本中提取数字（如"1帧" -> 1）
                    video_frame = int(self.video_frame.get().replace('帧', ''))
                    video_frame_second = int(self.video_frame_second.get().replace('秒', ''))
                    # 转换为float传递给函数（函数内部需要浮点数计算）
                    map_dict, elapsed = decord_decode_video(
                        video_path, save_dir, 1, float(video_frame), float(video_frame_second)
                    )
                
                # 显示结果
                frame_count = len(map_dict)
                self.progress.stop()
                self.status_label.config(
                    text=f"提取完成！共提取 {frame_count} 帧，耗时 {elapsed} 秒",
                    fg=self.colors['success'],
                    bg=self.colors['bg']
                )
                
                # 显示保存目录信息（路径部分加粗）
                self.save_dir_label_prefix.config(
                    text="解压图像已经保存在",
                    fg=self.colors['success'],
                    bg=self.colors['bg']
                )
                self.save_dir_label_path.config(
                    text=save_dir,
                    fg=self.colors['success'],
                    bg=self.colors['bg']
                )
                self.save_dir_label_suffix.config(
                    text="了。",
                    fg=self.colors['success'],
                    bg=self.colors['bg']
                )
                
                messagebox.showinfo(
                    "成功",
                    f"视频帧提取完成！\n\n"
                    f"共提取 {frame_count} 帧\n"
                    f"保存位置：{save_dir}\n"
                    f"耗时：{elapsed} 秒"
                )
            
        except Exception as e:
            self.progress.stop()
            self.status_label.config(
                text=f"提取失败：{str(e)}", 
                fg=self.colors['error'],
                bg=self.colors['bg']
            )
            messagebox.showerror("错误", f"提取失败：\n{str(e)}")
        
        finally:
            # 恢复按钮
            self.start_button.config(state=tk.NORMAL, bg=self.colors['success'], cursor='hand2')


def main():
    """主函数"""
    root = tk.Tk()
    app = VideoFrameExtractorGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()

