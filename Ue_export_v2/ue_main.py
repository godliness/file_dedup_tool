import os
import sys
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from pathlib import Path
from tools.download import download_from_file
from tools.organize_files import organize_format_files
from tools.extract_archives import extract_format_archives


class UEExportApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🎮 UE项目数据工具")
        self.root.geometry("900x750")
        self.root.configure(bg="#F8F9FA")  # 更柔和的浅灰色背景
        
        # 变量
        self.save_path = tk.StringVar()
        self.deal_file_path = tk.StringVar()
        self.is_running = False
        
        # 设置样式
        self.setup_styles()
        self.create_widgets()
        
    def setup_styles(self):
        """设置样式"""
        style = ttk.Style()
        style.theme_use('clam')
        
        # 配置进度条样式 - 使用渐变色
        style.configure("TProgressbar",
                       background="#FF6B9D",  # 粉红色
                       troughcolor="#F0F0F0",  # 浅灰色
                       borderwidth=0,
                       lightcolor="#FF6B9D",
                       darkcolor="#FF6B9D",
                       thickness=8)
        
    def create_widgets(self):
        # 顶部装饰区域 - 使用渐变效果
        header_frame = tk.Frame(self.root, bg="#FF6B9D", height=110)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)
        
        # 标题和图标
        title_frame = tk.Frame(header_frame, bg="#FF6B9D")
        title_frame.pack(expand=True, pady=15)
        
        title_label = tk.Label(title_frame, 
                              text="🎮 UE项目数据工具", 
                              font=("Microsoft YaHei UI", 26, "bold"),
                              bg="#FF6B9D",
                              fg="#FFFFFF")
        title_label.pack(pady=(5, 3))
        
        subtitle_label = tk.Label(title_frame,
                                 text="🔥 热热数据组工具 🔥",
                                 font=("Microsoft YaHei UI", 11, "bold"),
                                 bg="#FF6B9D",
                                 fg="#FFF0F5")
        subtitle_label.pack()
        
        # 主内容区域
        content_frame = tk.Frame(self.root, bg="#F8F9FA")
        content_frame.pack(fill=tk.BOTH, expand=True, padx=25, pady=20)
        
        # 保存目录选择卡片
        dir_card = self.create_card(content_frame, "📁 保存目录")
        
        dir_inner = tk.Frame(dir_card, bg="white")
        dir_inner.pack(fill=tk.X, padx=18, pady=15)
        
        dir_entry = tk.Entry(dir_inner, 
                            textvariable=self.save_path, 
                            font=("Microsoft YaHei UI", 11),
                            state="readonly",
                            bg="#FAFAFA",
                            relief=tk.FLAT,
                            bd=1,
                            highlightthickness=1,
                            highlightbackground="#E0E0E0",
                            highlightcolor="#FF6B9D")
        dir_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12), ipady=8)
        
        dir_button = self.create_modern_button(dir_inner,
                              text="📂 选择目录", 
                              command=self.select_directory,
                              bg_color="#FF6B9D",
                              hover_color="#FF5A8A")
        dir_button.pack(side=tk.LEFT)
        
        # 处理文件选择卡片
        file_card = self.create_card(content_frame, "📄 处理文件")
        
        file_inner = tk.Frame(file_card, bg="white")
        file_inner.pack(fill=tk.X, padx=18, pady=15)
        
        file_entry = tk.Entry(file_inner,
                             textvariable=self.deal_file_path,
                             font=("Microsoft YaHei UI", 11),
                             state="readonly",
                             bg="#FAFAFA",
                             relief=tk.FLAT,
                             bd=1,
                             highlightthickness=1,
                             highlightbackground="#E0E0E0",
                             highlightcolor="#FF6B9D")
        file_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12), ipady=8)
        
        file_button = self.create_modern_button(file_inner,
                               text="📎 选择文件",
                               command=self.select_file,
                               bg_color="#FF6B9D",
                               hover_color="#FF5A8A")
        file_button.pack(side=tk.LEFT)
        
        # 执行按钮区域
        button_frame = tk.Frame(content_frame, bg="#F8F9FA")
        button_frame.pack(pady=25)
        
        self.execute_button = self.create_modern_button(button_frame,
                                        text="🚀 开始处理",
                                        command=self.execute,
                                        bg_color="#FF6B9D",
                                        hover_color="#FF5A8A",
                                        size="large")
        self.execute_button.pack()
        
        # 进度条
        progress_frame = tk.Frame(content_frame, bg="#F8F9FA")
        progress_frame.pack(fill=tk.X, pady=(0, 15))
        
        self.progress = ttk.Progressbar(progress_frame,
                                        mode='indeterminate',
                                        style="TProgressbar",
                                        length=500)
        self.progress.pack()
        
        # 日志输出区域卡片 - 增大尺寸
        log_card = self.create_card(content_frame, "📋 运行日志", fill_mode=tk.BOTH)
        
        log_inner = tk.Frame(log_card, bg="white")
        log_inner.pack(fill=tk.BOTH, expand=True, padx=18, pady=(5, 18))
        
        self.log_text = scrolledtext.ScrolledText(log_inner,
                                                  height=18,  # 从12增加到18
                                                  font=("Consolas", 10),  # 字体稍大
                                                  bg="#FAFAFA",
                                                  fg="#2C3E50",
                                                  relief=tk.FLAT,
                                                  bd=1,
                                                  highlightthickness=1,
                                                  highlightbackground="#E0E0E0",
                                                  wrap=tk.WORD,
                                                  state="disabled",
                                                  padx=10,
                                                  pady=10)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
    def create_modern_button(self, parent, text, command, bg_color="#FF6B9D", hover_color="#FF5A8A", size="normal"):
        """创建现代化的按钮"""
        if size == "large":
            font_size = 18
            width = 22
            height = 2
            padx_val = 40
            pady_val = 12
        else:
            font_size = 11
            width = None
            height = 1
            padx_val = 24
            pady_val = 10
        
        button = tk.Button(parent,
                          text=text,
                          command=command,
                          font=("Microsoft YaHei UI", font_size, "bold"),
                          bg=bg_color,
                          fg="white",
                          relief=tk.FLAT,
                          bd=0,
                          width=width,
                          height=height,
                          padx=padx_val,
                          pady=pady_val,
                          cursor="hand2",
                          activebackground=hover_color,
                          activeforeground="white",
                          highlightthickness=0)
        
        # 添加悬停效果
        def on_enter(e):
            button.config(bg=hover_color)
        def on_leave(e):
            if button['state'] != 'disabled':
                button.config(bg=bg_color)
        
        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        
        return button
        
    def create_card(self, parent, title, fill_mode=tk.X):
        """创建卡片样式的容器"""
        # 创建外层容器用于阴影效果
        card_container = tk.Frame(parent, bg="#E8E8E8")
        if fill_mode == tk.BOTH:
            card_container.pack(fill=tk.BOTH, expand=True, pady=3)
        else:
            card_container.pack(fill=tk.X, pady=3)
        
        # 创建卡片主体 - 白色背景，圆角效果通过边框实现
        card = tk.Frame(card_container, bg="white", relief=tk.FLAT, bd=0)
        card.pack(fill=tk.BOTH, expand=True, padx=3, pady=3)
        
        # 标题区域 - 添加底部边框线
        title_frame = tk.Frame(card, bg="white", height=40)
        title_frame.pack(fill=tk.X)
        title_frame.pack_propagate(False)
        
        title_label = tk.Label(title_frame,
                              text=title,
                              font=("Microsoft YaHei UI", 13, "bold"),
                              bg="white",
                              fg="#2C3E50",
                              anchor=tk.W)
        title_label.pack(side=tk.LEFT, padx=18, pady=10)
        
        # 添加装饰线
        decor_line = tk.Frame(title_frame, bg="#FF6B9D", height=3, width=50)
        decor_line.pack(side=tk.LEFT, padx=(0, 18), pady=0)
        
        return card
        
    def log(self, message):
        """添加日志信息"""
        self.log_text.config(state="normal")
        # 根据消息类型添加不同的emoji
        if "✓" in message or "完成" in message or "成功" in message:
            emoji = "✅"
        elif "✗" in message or "错误" in message or "失败" in message:
            emoji = "❌"
        elif "步骤" in message or "开始" in message:
            emoji = "🔄"
        elif "警告" in message or "⚠" in message:
            emoji = "⚠️"
        else:
            emoji = "ℹ️"
        
        formatted_message = f"{emoji} {message}\n"
        self.log_text.insert(tk.END, formatted_message)
        self.log_text.see(tk.END)
        self.log_text.config(state="disabled")
        self.root.update()
        
    def select_directory(self):
        """选择保存目录"""
        directory = filedialog.askdirectory(title="📂 选择保存目录")
        if directory:
            self.save_path.set(directory)
            # 检查目录是否为空
            if not self.is_directory_empty(directory):
                messagebox.showerror(
                    "❌ 目录不为空",
                    f"选择的目录不为空，无法使用！\n\n"
                    f"目录路径: {directory}\n\n"
                    f"💡 提示: 请选择一个空目录。"
                )
                self.save_path.set("")
            else:
                self.log(f"已选择保存目录: {directory}")
            
    def select_file(self):
        """选择处理文件"""
        filename = filedialog.askopenfilename(
            title="📎 选择处理文件",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")]
        )
        if filename:
            self.deal_file_path.set(filename)
            self.log(f"已选择处理文件: {filename}")
    
    def is_directory_empty(self, path):
        """检查目录是否为空"""
        if not os.path.exists(path):
            return True
        if not os.path.isdir(path):
            return False
        try:
            return len(os.listdir(path)) == 0
        except PermissionError:
            return False
    
    def validate_inputs(self):
        """验证输入"""
        if not self.save_path.get():
            messagebox.showerror("❌ 错误", "请先选择保存目录！\n\n💡 点击「📂 选择目录」按钮选择保存位置。")
            return False
            
        if not self.deal_file_path.get():
            messagebox.showerror("❌ 错误", "请先选择处理文件！\n\n💡 点击「📎 选择文件」按钮选择要处理的文件。")
            return False
            
        # 验证保存目录是否为空（不允许非空目录）
        save_dir = self.save_path.get()
        if not self.is_directory_empty(save_dir):
            messagebox.showerror(
                "❌ 目录不为空", 
                f"保存目录不为空，无法继续操作！\n\n"
                f"📁 目录路径:\n{save_dir}\n\n"
                f"💡 提示: 请选择一个空目录作为保存位置。"
            )
            return False
        
        # 验证处理文件是否存在
        if not os.path.exists(self.deal_file_path.get()):
            messagebox.showerror("❌ 错误", f"处理文件不存在！\n\n📄 文件路径:\n{self.deal_file_path.get()}\n\n💡 请检查文件是否存在。")
            return False
            
        return True
    
    def execute(self):
        """执行处理"""
        if self.is_running:
            messagebox.showwarning("警告", "程序正在运行中，请稍候...")
            return
            
        if not self.validate_inputs():
            return
        
        # 确认执行
        result = messagebox.askyesno(
            "🚀 确认开始",
            f"准备开始处理！\n\n"
            f"📁 保存目录:\n{self.save_path.get()}\n\n"
            f"📄 处理文件:\n{self.deal_file_path.get()}\n\n"
            f"✨ 确认开始处理吗？"
        )
        if not result:
            return
        
        # 禁用按钮，开始处理
        self.is_running = True
        self.execute_button.config(state="disabled", text="⏳ 处理中...", bg="#CCCCCC", cursor="wait")
        self.progress.start()
        self.log_text.config(state="normal")
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state="disabled")
        
        # 在新线程中执行（避免阻塞GUI）
        import threading
        thread = threading.Thread(target=self.run_process, daemon=True)
        thread.start()
    
    def run_process(self):
        """执行处理过程"""
        try:
            save_path = self.save_path.get()
            deal_file_path = self.deal_file_path.get()
            
            self.log("=" * 60)
            self.log("🎉 开始处理...")
            self.log(f"📁 保存路径: {save_path}")
            self.log(f"📄 处理文件: {deal_file_path}")
            self.log("=" * 60)
            
            # 步骤1: 下载文件
            try:
                self.log("\n🔄 步骤1: 下载文件...")
                success_json_file = download_from_file(deal_file_path, save_path)
                if not success_json_file:
                    raise ValueError("下载函数返回空值")
                self.log(f"✅ 下载完成，JSON文件: {success_json_file}")
            except Exception as e:
                error_msg = f"下载文件失败: {str(e)}"
                self.log(f"❌ {error_msg}")
                raise RuntimeError(error_msg) from e

            # 步骤2: 组织文件format
            try:
                self.log("\n🔄 步骤2: 组织文件...")
                organize_format_files(success_json_file, save_path)
                self.log("✅ 文件组织完成")
            except Exception as e:
                error_msg = f"组织文件失败: {str(e)}"
                self.log(f"❌ {error_msg}")
                raise RuntimeError(error_msg) from e

            # 步骤3: 解压文件
            try:
                self.log("\n🔄 步骤3: 解压文件...")
                extract_format_archives(save_path)
                self.log("✅ 解压完成")
            except Exception as e:
                error_msg = f"解压文件失败: {str(e)}"
                self.log(f"❌ {error_msg}")
                raise RuntimeError(error_msg) from e
            
            self.log("\n" + "=" * 60)
            self.log("🎊 所有步骤完成！")
            self.log("=" * 60)
            
            messagebox.showinfo("🎉 成功", "✨ 处理完成！\n\n所有文件已成功处理！")
            
        except KeyboardInterrupt:
            self.log("\n\n⚠️ 用户中断操作")
            messagebox.showwarning("⚠️ 中断", "操作已被用户中断")
        except Exception as e:
            error_msg = f"发生错误: {str(e)}"
            error_detail = traceback.format_exc()
            self.log(f"\n❌ {error_msg}")
            self.log(f"\n📋 详细错误信息:\n{error_detail}")
            # 显示简化的错误信息给用户
            messagebox.showerror("❌ 错误", f"处理失败！\n\n{str(e)}")
        finally:
            # 确保恢复按钮状态，即使发生异常也能正常退出
            try:
                self.is_running = False
                self.execute_button.config(state="normal", text="🚀 开始处理", bg="#FF6B9D", cursor="hand2")
                self.progress.stop()
            except Exception:
                # 如果恢复状态时出错，至少记录日志
                pass


def main():
    """主函数，带异常处理确保程序能正常退出"""
    try:
        root = tk.Tk()
        app = UEExportApp(root)
        root.mainloop()
    except KeyboardInterrupt:
        # 用户中断
        pass
    except Exception as e:
        # 显示错误并退出
        try:
            import tkinter.messagebox as mb
            mb.showerror("严重错误", f"程序启动失败:\n{str(e)}")
        except:
            print(f"程序启动失败: {str(e)}")
        finally:
            sys.exit(1)


if __name__ == "__main__":
    main()










