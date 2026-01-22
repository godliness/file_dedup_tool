import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox
import sys
import os
import threading
import queue
import logging
import time
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

# Import the main script
import dedup_images

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

# Async Image Loader Helper
@lru_cache(maxsize=100)
def load_image_data(path, max_w, max_h):
    if not path or not os.path.exists(path):
        return None
    try:
        pil_img = Image.open(path)
        # Resize to fit reasonable area
        w, h = pil_img.size
        scale = min(max_w/w, max_h/h, 1.0)
        new_w, new_h = int(w * scale), int(h * scale)
        return pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    except Exception:
        return None

class TextHandler(logging.Handler):
    def __init__(self, log_queue):
        super().__init__()
        self.log_queue = log_queue

    def emit(self, record):
        # Only emit message part, skip levelname and asctime for cleaner UI
        msg = record.getMessage()
        self.log_queue.put(msg)

class RedirectText:
    def __init__(self, log_queue):
        self.log_queue = log_queue

    def write(self, string):
        if string.strip():
            self.log_queue.put(string)
    
    def flush(self):
        pass

class FileDedupApp:
    def __init__(self, root):
        self.root = root
        self.root.title("图片去重工具箱")
        self.root.geometry("1000x700")
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.log_queue = queue.Queue()
        self.image_executor = ThreadPoolExecutor(max_workers=2)
        
        # Setup Logging
        self.setup_logging()

        # Create Notebook (Tabs)
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Tab 1: Dataset & Deduplication
        self.tab_dedup = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_dedup, text="去重管理")
        self.create_dedup_tab()

        # Tab 2: View Duplicates (Compare)
        self.tab_compare = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_compare, text="比对查看")
        self.create_compare_tab()

        # Tab 3: Undo
        self.tab_undo = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_undo, text="撤销操作")
        self.create_undo_tab()

        # Log Window
        self.create_log_window()

        # Start polling log queue
        self.root.after(100, self.poll_log_queue)

    def setup_logging(self):
        # Configure root logger to output to our queue
        logger = logging.getLogger()
        logger.setLevel(logging.INFO)
        
        # Remove existing handlers to avoid duplicates
        for h in list(logger.handlers):
            logger.removeHandler(h)
            
        handler = TextHandler(self.log_queue)
        # Formatter is not strictly needed as we only take message, but good practice
        formatter = logging.Formatter('%(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)

        # Also redirect stdout/stderr
        sys.stdout = RedirectText(self.log_queue)
        sys.stderr = RedirectText(self.log_queue)

    def create_log_window(self):
        frame = ttk.LabelFrame(self.root, text="日志输出")
        frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.log_text = scrolledtext.ScrolledText(frame, height=10, state='disabled', wrap='none')
        
        # Add Horizontal Scrollbar
        x_scroll = ttk.Scrollbar(frame, orient='horizontal', command=self.log_text.xview)
        self.log_text.configure(xscrollcommand=x_scroll.set)
        
        self.log_text.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        x_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        
        # Context Menu for Log
        self.log_menu = tk.Menu(self.root, tearoff=0)
        self.log_menu.add_command(label="复制", command=self.copy_log_selection)
        self.log_menu.add_command(label="全选", command=self.select_all_log)
        self.log_menu.add_separator()
        self.log_menu.add_command(label="清空", command=self.clear_log)
        
        if sys.platform == "darwin":
            self.log_text.bind("<Button-2>", self.show_log_menu)
        else:
            self.log_text.bind("<Button-3>", self.show_log_menu)

    def poll_log_queue(self):
        try:
            messages = []
            # Fetch up to 1000 messages to prevent freezing
            for _ in range(1000):
                messages.append(self.log_queue.get_nowait())
        except queue.Empty:
            pass
        
        if messages:
            self.log_text.configure(state='normal')
            self.log_text.insert(tk.END, "\n".join(messages) + "\n")
            self.log_text.see(tk.END)
            self.log_text.configure(state='disabled')
            
        self.root.after(100, self.poll_log_queue)

    def run_in_thread(self, target, *args):
        t = threading.Thread(target=target, args=args)
        t.daemon = True
        t.start()

    def on_closing(self):
        # Signal stop to the worker
        dedup_images.STOP_EVENT.set()
        # Shutdown thread pool
        self.image_executor.shutdown(wait=False)
        self.root.destroy()
        # Force exit to ensure no background processes linger
        os._exit(0)

    # --- Dedup Tab ---
    def create_dedup_tab(self):
        frame = ttk.Frame(self.tab_dedup)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Dataset Operations
        ds_frame = ttk.LabelFrame(frame, text="数据集操作")
        ds_frame.pack(fill=tk.X, pady=5)

        ttk.Label(ds_frame, text="数据集名称:").grid(row=0, column=0, padx=5, pady=5)
        self.ds_name_var = tk.StringVar()
        ttk.Entry(ds_frame, textvariable=self.ds_name_var).grid(row=0, column=1, padx=5, pady=5)

        btn_frame = ttk.Frame(ds_frame)
        btn_frame.grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(btn_frame, text="创建", command=self.create_dataset).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="删除", command=self.delete_dataset).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="列出所有", command=self.list_datasets).pack(side=tk.LEFT, padx=2)

        # Dedupe Operations
        dd_frame = ttk.LabelFrame(frame, text="执行去重")
        dd_frame.pack(fill=tk.X, pady=5)

        ttk.Label(dd_frame, text="目标路径:").grid(row=0, column=0, padx=5, pady=5)
        self.dedup_path_var = tk.StringVar()
        ttk.Entry(dd_frame, textvariable=self.dedup_path_var, width=50).grid(row=0, column=1, padx=5, pady=5, columnspan=2)
        ttk.Button(dd_frame, text="浏览...", command=lambda: self.browse_dir(self.dedup_path_var)).grid(row=0, column=3, padx=5, pady=5)

        # Hash Size
        ttk.Label(dd_frame, text="哈希位数 (Hash Size):").grid(row=1, column=0, padx=5, pady=5)
        self.hash_size_var = tk.StringVar(value="8")
        self.hash_combo = ttk.Combobox(dd_frame, textvariable=self.hash_size_var, values=["4", "8", "16", "32", "64"], state="readonly", width=10)
        self.hash_combo.grid(row=1, column=1, padx=5, pady=5, sticky="w")
        self.hash_combo.bind("<<ComboboxSelected>>", self.on_hash_change)

        # Threshold Slider
        ttk.Label(dd_frame, text="阈值 (Threshold):").grid(row=2, column=0, padx=5, pady=5)
        self.threshold_var = tk.IntVar(value=5)
        
        slider_frame = ttk.Frame(dd_frame)
        slider_frame.grid(row=2, column=1, columnspan=2, sticky="ew", padx=5)
        
        self.threshold_scale = ttk.Scale(slider_frame, from_=0, to=300, orient=tk.HORIZONTAL, variable=self.threshold_var, command=lambda v: self.threshold_label.config(text=str(int(float(v)))))
        self.threshold_scale.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.threshold_label = ttk.Label(slider_frame, text="5", width=4)
        self.threshold_label.pack(side=tk.LEFT, padx=5)

        # Threshold Hint Table
        hint_text = (
            "推荐配置参考:\n"
            "Hash Size | 推荐阈值范围 | 对应比例\n"
            "4 (16位)  | 1-3          | 6%-19%\n"
            "8 (64位)  | 5-10         | 8%-16%\n"
            "16 (256位)| 10-25        | 4%-10%\n"
            "32 (1024位)| 20-80       | 2%-8%\n"
            "64 (4096位)| 80-300      | 2%-7%"
        )
        ttk.Label(dd_frame, text=hint_text, justify=tk.LEFT, font=("Courier", 9)).grid(row=3, column=0, columnspan=4, padx=10, pady=5, sticky="w")

        ttk.Button(dd_frame, text="开始去重", command=self.start_dedupe).grid(row=4, column=1, pady=10, sticky="e")
        ttk.Button(dd_frame, text="停止", command=self.stop_dedupe).grid(row=4, column=2, pady=10, sticky="w", padx=5)

    def on_hash_change(self, event):
        val = self.hash_size_var.get()
        # Recommended minimum thresholds based on hash size
        defaults = {
            "4": 1,
            "8": 5,
            "16": 10,
            "32": 20,
            "64": 80
        }
        if val in defaults:
            new_thresh = defaults[val]
            self.threshold_var.set(new_thresh)
            self.threshold_label.config(text=str(new_thresh))

    def create_dataset(self):
        name = self.ds_name_var.get()
        if not name:
            messagebox.showwarning("提示", "请输入数据集名称")
            return
        self.run_in_thread(self._run_dedup_cmd, ["create-dataset", "--name", name])

    def delete_dataset(self):
        name = self.ds_name_var.get()
        if not name:
            messagebox.showwarning("提示", "请输入数据集名称")
            return
        if messagebox.askyesno("确认", f"确定要删除数据集 '{name}' 吗？"):
            self.run_in_thread(self._run_dedup_cmd, ["delete-dataset", "--name", name])

    def list_datasets(self):
        self.run_in_thread(self._run_dedup_cmd, ["list-datasets"])

    def start_dedupe(self):
        name = self.ds_name_var.get()
        path = self.dedup_path_var.get()
        threshold = self.threshold_var.get()
        
        if not name:
            messagebox.showwarning("提示", "请输入数据集名称")
            return
        if not path:
            messagebox.showwarning("提示", "请选择目标路径")
            return
        
        args = ["dedupe", "--dataset", name, "--path", path]
        if threshold:
            args.extend(["--threshold", str(threshold)])
        
        hash_size = self.hash_size_var.get()
        if hash_size:
            args.extend(["--hash-size", hash_size])
        
        # Reset stop event before starting
        dedup_images.STOP_EVENT.clear()
        self.run_in_thread(self._run_dedup_cmd, args)

    def stop_dedupe(self):
        if messagebox.askyesno("确认", "确定要停止当前任务吗？"):
            dedup_images.STOP_EVENT.set()
            print("正在请求停止任务...")

    def _run_dedup_cmd(self, argv):
        try:
            print(f"Executing: python dedup_images.py {' '.join(argv)}")
            dedup_images.main(argv)
            print("Done.")
        except Exception as e:
            print(f"Error: {e}")

    # --- Compare Tab (Image Viewer) ---
    def create_compare_tab(self):
        frame = ttk.Frame(self.tab_compare)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Top Bar: Load Report
        top_frame = ttk.Frame(frame)
        top_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(top_frame, text="选择重复报告文件:").pack(side=tk.LEFT, padx=5)
        self.report_path_var = tk.StringVar()
        ttk.Entry(top_frame, textvariable=self.report_path_var, width=50).pack(side=tk.LEFT, padx=5)
        ttk.Button(top_frame, text="浏览...", command=lambda: self.browse_file(self.report_path_var)).pack(side=tk.LEFT, padx=5)
        ttk.Button(top_frame, text="加载报告", command=self.load_report).pack(side=tk.LEFT, padx=5)
        
        # Withdraw Button
        ttk.Button(top_frame, text="撤销选中", command=self.withdraw_selected).pack(side=tk.LEFT, padx=5)

        # Main Content: PanedWindow (Resizable)
        # Enhance Sash visibility
        style = ttk.Style()
        style.configure("Compare.TPanedwindow", sashthickness=10, sashrelief="raised", background="#d9d9d9")
        
        self.compare_paned = ttk.PanedWindow(frame, orient=tk.HORIZONTAL, style="Compare.TPanedwindow")
        self.compare_paned.pack(fill=tk.BOTH, expand=True, pady=5)

        # Left: List of pairs
        left_frame = ttk.Frame(self.compare_paned)
        self.compare_paned.add(left_frame, weight=1)
        
        columns = ("distance", "base", "src_path", "duplicate")
        self.tree = ttk.Treeview(left_frame, columns=columns, show="headings")
        
        # Add sorting command to distance column
        self.tree.heading("distance", text="距离", command=lambda: self.sort_tree_column("distance", False))
        self.tree.heading("base", text="基准图片")
        self.tree.heading("src_path", text="原重复图片 (已剪切)")
        self.tree.heading("duplicate", text="重复图片")
        
        # src_path is hidden (not showing heading) but stored
        self.tree.column("distance", width=50, stretch=False)
        self.tree.column("base", width=300, stretch=False)
        self.tree.column("src_path", width=300, stretch=False)
        self.tree.column("duplicate", width=300, stretch=False)
        
        # Scrollbars
        vsb = ttk.Scrollbar(left_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(left_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        
        # Grid layout
        self.tree.grid(row=0, column=0, sticky='nsew')
        vsb.grid(row=0, column=1, sticky='ns')
        hsb.grid(row=1, column=0, sticky='ew')
        
        left_frame.grid_rowconfigure(0, weight=1)
        left_frame.grid_columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", self.on_pair_select)
        
        # Context Menu
        self.tree_menu = tk.Menu(self.root, tearoff=0)
        self.tree_menu.add_command(label="复制基准图片路径", command=lambda: self.copy_tree_value("base"))
        self.tree_menu.add_command(label="复制原重复图片路径", command=lambda: self.copy_tree_value("src_path"))
        self.tree_menu.add_command(label="复制重复图片路径", command=lambda: self.copy_tree_value("duplicate"))
        
        if sys.platform == "darwin":
            self.tree.bind("<Button-2>", self.show_tree_menu)
        else:
            self.tree.bind("<Button-3>", self.show_tree_menu)

        # Right: Image Preview Area with Scrollbars
        right_frame = ttk.Frame(self.compare_paned)
        self.compare_paned.add(right_frame, weight=1)

        # Create canvas and scrollbars for image preview
        self.img_canvas = tk.Canvas(right_frame)
        self.img_vsb = ttk.Scrollbar(right_frame, orient="vertical", command=self.img_canvas.yview)
        self.img_hsb = ttk.Scrollbar(right_frame, orient="horizontal", command=self.img_canvas.xview)
        self.img_canvas.configure(yscrollcommand=self.img_vsb.set, xscrollcommand=self.img_hsb.set)

        # Grid layout for canvas and scrollbars
        self.img_canvas.grid(row=0, column=0, sticky="nsew")
        self.img_vsb.grid(row=0, column=1, sticky="ns")
        self.img_hsb.grid(row=1, column=0, sticky="ew")

        # Configure grid weights
        right_frame.grid_rowconfigure(0, weight=1)
        right_frame.grid_columnconfigure(0, weight=1)

        # Scrollable frame inside canvas
        self.scrollable_img_frame = ttk.Frame(self.img_canvas)
        
        # Create window in canvas
        self.canvas_window = self.img_canvas.create_window((0, 0), window=self.scrollable_img_frame, anchor="nw")

        # Configure scroll region when frame changes size
        def on_frame_configure(event):
            self.img_canvas.configure(scrollregion=self.img_canvas.bbox("all"))
        
        self.scrollable_img_frame.bind("<Configure>", on_frame_configure)

        # Mousewheel scrolling support
        def _on_mousewheel(event):
            if sys.platform == "darwin":
                self.img_canvas.yview_scroll(int(-1 * (event.delta)), "units")
            else:
                self.img_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _on_linux_scroll_up(event):
            self.img_canvas.yview_scroll(-1, "units")
            
        def _on_linux_scroll_down(event):
            self.img_canvas.yview_scroll(1, "units")

        def _bind_mousewheel(event):
            if sys.platform == "linux":
                self.img_canvas.bind_all("<Button-4>", _on_linux_scroll_up)
                self.img_canvas.bind_all("<Button-5>", _on_linux_scroll_down)
            else:
                self.img_canvas.bind_all("<MouseWheel>", _on_mousewheel)

        def _unbind_mousewheel(event):
            if sys.platform == "linux":
                self.img_canvas.unbind_all("<Button-4>")
                self.img_canvas.unbind_all("<Button-5>")
            else:
                self.img_canvas.unbind_all("<MouseWheel>")

        # Bind enter/leave events to the canvas frame to enable/disable scrolling
        self.img_canvas.bind("<Enter>", _bind_mousewheel)
        self.img_canvas.bind("<Leave>", _unbind_mousewheel)

        # Image Frames inside scrollable frame
        self.img_frame_base = ttk.LabelFrame(self.scrollable_img_frame, text="基准图片 (Base)")
        self.img_frame_base.pack(side=tk.LEFT, padx=10, pady=10, anchor="n")
        
        # Container with fixed size to prevent layout jump
        self.container_base = tk.Frame(self.img_frame_base, width=400, height=400, bg="#f0f0f0")
        self.container_base.pack_propagate(False)
        self.container_base.pack()
        
        self.lbl_img_base = ttk.Label(self.container_base, text="等待选择...\n(No Image)", anchor="center")
        self.lbl_img_base.pack(fill=tk.BOTH, expand=True)

        self.img_frame_dup = ttk.LabelFrame(self.scrollable_img_frame, text="重复图片 (Duplicate)")
        self.img_frame_dup.pack(side=tk.LEFT, padx=10, pady=10, anchor="n")
        
        # Container with fixed size
        self.container_dup = tk.Frame(self.img_frame_dup, width=400, height=400, bg="#f0f0f0")
        self.container_dup.pack_propagate(False)
        self.container_dup.pack()
        
        self.lbl_img_dup = ttk.Label(self.container_dup, text="等待选择...\n(No Image)", anchor="center")
        self.lbl_img_dup.pack(fill=tk.BOTH, expand=True)

        # Force initial 50/50 split after UI is drawn
        self._initial_sash_set = False
        def set_initial_sash(event=None):
            if self._initial_sash_set:
                return
            try:
                w = self.compare_paned.winfo_width()
                if w > 10: # Ensure valid width
                    self.compare_paned.sashpos(0, w // 2)
                    self._initial_sash_set = True
                    # If called via event, unbind to stop checking
                    if event:
                        self.compare_paned.unbind("<Configure>")
            except Exception:
                pass
        
        # Bind to Configure to catch when window is actually sized
        self.compare_paned.bind("<Configure>", set_initial_sash)
        # Fallback delay
        self.root.after(500, set_initial_sash)

    def load_report(self):
        path = self.report_path_var.get()
        if not path or not os.path.exists(path):
            messagebox.showwarning("提示", "报告文件不存在")
            return
        
        self.tree.delete(*self.tree.get_children())
        count = 0
        try:
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    # Parse line: ... 基准=A 剪切源=B 剪切目标=C 距离=D
                    # Or simple format from log
                    # Expected: "基准={base} 剪切源={file_path} 剪切目标={dst} 距离={dist}"
                    # Use regex
                    m = re.search(r"基准=(.*?) 剪切源=(.*?) 剪切目标=(.*?) 距离=(\d+)", line)
                    if m:
                        base = m.group(1)
                        src = m.group(2) # original path
                        dst = m.group(3) # current path (in _重复)
                        dist = m.group(4)
                        self.tree.insert("", tk.END, values=(dist, base, src, dst))
                        count += 1
            print(f"Loaded {count} pairs from report.")
        except Exception as e:
            messagebox.showerror("错误", f"读取报告失败: {e}")

    def on_pair_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.tree.item(sel[0])
        vals = item['values']
        if not vals:
            return
        
        # vals: (dist, base, src, dst)
        base_path = vals[1]
        dup_path = vals[3]
        
        self.show_image(self.lbl_img_base, base_path, "基准")
        self.show_image(self.lbl_img_dup, dup_path, "重复")

    def withdraw_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("提示", "请先选择一条记录")
            return
        
        item_id = sel[0]
        item = self.tree.item(item_id)
        vals = item['values'] # (dist, base, src, dst)
        if not vals or len(vals) < 4:
            return

        dst_path = vals[3]
        src_path = vals[2]
        
        if not os.path.exists(dst_path):
            messagebox.showerror("错误", f"文件不存在，无法恢复:\n{dst_path}")
            return
            
        if os.path.exists(src_path):
            if not messagebox.askyesno("覆盖确认", f"原位置已有文件，是否覆盖？\n{src_path}"):
                return
                
        try:
            # Ensure src directory exists
            os.makedirs(os.path.dirname(src_path), exist_ok=True)
            import shutil
            shutil.move(dst_path, src_path)
            
            # Remove from DB
            try:
                # Assume default DB path
                conn = dedup_images.connect_db("file_dedup.db")
                dedup_images.remove_move_record(conn, dst_path)
                conn.close()
            except Exception as e:
                print(f"Warning: Failed to update DB: {e}")

            # Remove from list
            self.tree.delete(item_id)
            # Clear image preview
            self.lbl_img_dup.config(image='', text="重复图片 (Duplicate)\n已恢复")
            
            messagebox.showinfo("成功", "文件已恢复原位")
        except Exception as e:
            messagebox.showerror("失败", f"恢复文件失败:\n{e}")

    def show_image(self, label_widget, path, title_prefix):
        if not path:
            label_widget.config(image='', text=f"{title_prefix}\n文件路径为空")
            return
        
        if Image is None:
            label_widget.config(text="Pillow库未安装，无法显示图片")
            return

        # Show loading state
        label_widget.config(image='', text=f"{title_prefix}\n加载中...")
        
        # Async load
        future = self.image_executor.submit(load_image_data, path, 400, 400)
        
        def on_done(f):
            try:
                pil_img = f.result()
                # Schedule UI update on main thread
                self.root.after(0, lambda: self.update_image_label(label_widget, pil_img, title_prefix, path))
            except Exception:
                pass
                
        future.add_done_callback(on_done)

    def update_image_label(self, label_widget, pil_img, title_prefix, path):
        if pil_img:
            try:
                tk_img = ImageTk.PhotoImage(pil_img)
                label_widget.config(image=tk_img, text=f"{title_prefix}\n{os.path.basename(path)}")
                label_widget.image = tk_img # Keep reference
            except Exception as e:
                label_widget.config(image='', text=f"{title_prefix}\n显示失败:\n{e}")
        else:
            label_widget.config(image='', text=f"{title_prefix}\n文件不存在或无法读取:\n{os.path.basename(path)}")

    # --- Undo Tab ---
    def create_undo_tab(self):
        frame = ttk.Frame(self.tab_undo)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        ttk.Label(frame, text="功能说明: 撤销最后一次去重操作，将文件恢复原位并清理数据库记录。").pack(pady=10)
        tk.Label(frame, text="注意: 仅能撤销最近一次的操作 (基于数据库记录)。", fg="red").pack(pady=5)

        # Removed file input UI as it is no longer needed
        # self.undo_file_var = tk.StringVar()
        
        ttk.Button(frame, text="执行撤销 (Undo Last)", command=self.start_undo).pack(pady=20)

    def start_undo(self):
        if messagebox.askyesno("确认撤销", "确定要撤销最后一次去重操作吗？\n这将恢复移动的文件并删除新增的数据库记录。"):
            self.run_in_thread(self._run_dedup_cmd, ["undo"])


    # --- Context Menu Helpers ---
    def sort_tree_column(self, col, reverse):
        l = [(self.tree.set(k, col), k) for k in self.tree.get_children('')]
        
        # Try to sort as integer for distance
        try:
            l.sort(key=lambda t: int(t[0]), reverse=reverse)
        except ValueError:
            l.sort(reverse=reverse)

        # Rearrange items in sorted positions
        for index, (val, k) in enumerate(l):
            self.tree.move(k, '', index)

        # Toggle sort order for next click
        self.tree.heading(col, command=lambda: self.sort_tree_column(col, not reverse))

    def show_tree_menu(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            self.tree_menu.post(event.x_root, event.y_root)

    def copy_tree_value(self, col_name):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.tree.item(sel[0])
        val = ""
        if col_name == "base":
            val = item['values'][1]
        elif col_name == "duplicate":
            val = item['values'][3]
        elif col_name == "src_path":
            val = item['values'][2]
        
        if val:
            self.root.clipboard_clear()
            self.root.clipboard_append(val)
            self.root.update()

    def show_log_menu(self, event):
        self.log_menu.post(event.x_root, event.y_root)

    def copy_log_selection(self):
        try:
            sel = self.log_text.get(tk.SEL_FIRST, tk.SEL_LAST)
            self.root.clipboard_clear()
            self.root.clipboard_append(sel)
            self.root.update()
        except tk.TclError:
            pass # No selection

    def select_all_log(self):
        self.log_text.tag_add(tk.SEL, "1.0", tk.END)
        self.log_text.mark_set(tk.INSERT, "1.0")
        self.log_text.see(tk.INSERT)

    def clear_log(self):
        self.log_text.configure(state='normal')
        self.log_text.delete(1.0, tk.END)
        self.log_text.configure(state='disabled')


    # --- Helpers ---
    def browse_dir(self, var):
        d = filedialog.askdirectory()
        if d:
            var.set(d)

    def browse_file(self, var, filetypes=None):
        if filetypes:
            f = filedialog.askopenfilename(filetypes=filetypes)
        else:
            f = filedialog.askopenfilename()
        if f:
            var.set(f)
    
if __name__ == "__main__":
    # Ensure single instance via socket
    # We bind to a specific local port. If it fails, another instance is likely running.
    instance_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Port 54321 is chosen for this application
        instance_socket.bind(('127.0.0.1', 54321))
    except socket.error:
        # Instance already running
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning("提示", "程序已经运行中！\n请勿重复启动。")
        root.destroy()
        sys.exit(0)

    root = tk.Tk()
    app = FileDedupApp(root)
    
    # Copyright Footer
    footer_frame = ttk.Frame(root)
    footer_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=2)
    ttk.Label(footer_frame, text="© 2026 渡口与远山 All Rights Reserved", font=("Arial", 8), foreground="gray").pack()
    
    root.mainloop()
