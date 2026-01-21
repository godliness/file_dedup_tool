# 视频抽帧工具

# 版本: v1

一个简单易用的视频抽帧工具，支持提取视频中的所有帧或按指定帧率提取。

## 功能特点

- 🎬 支持多种视频格式（MP4、AVI、MOV、MKV等）
- 🖼️ 支持提取所有帧或按帧率提取
- 🖥️ 友好的图形界面，操作简单
- ⚡ 快速高效的处理速度

## 快速开始

### 对于开发者（打包EXE）

**推荐使用虚拟环境打包**（避免污染系统环境，减小EXE体积）

1. **使用虚拟环境打包（推荐）**
   ```bash
   # 一键打包（自动创建和激活虚拟环境）
   打包_使用虚拟环境.bat
   ```

2. **手动使用虚拟环境**
   ```bash
   # 创建虚拟环境
   python -m venv venv
   
   # 激活虚拟环境（Windows CMD）
   venv\Scripts\activate.bat
   
   # 安装依赖
   pip install -r requirements.txt
   
   # 准备FFmpeg（如果需要）
   python prepare_ffmpeg.py
   
   # 打包
   pyinstaller build_exe.spec
   ```

3. **使用系统Python环境打包**
   ```bash
   # 直接运行打包脚本
   打包.bat
   ```

3. **获取EXE文件**
   - 打包完成后，EXE文件位于 `dist` 目录下
   - 文件名为 `视频抽帧工具.exe`

### 对于最终用户

**✓ FFmpeg已打包进EXE文件，无需任何额外安装！**

用户可以直接使用，无需下载或安装FFmpeg：

1. **使用工具**
   - 双击运行 `视频抽帧工具.exe`
   - 选择视频文件和保存目录
   - 选择提取模式（全部帧或按帧率）
   - 点击"开始提取"

**说明：** 程序首次运行时会自动从打包资源中提取FFmpeg到EXE同目录，之后直接使用。

---

**备用方案（如果遇到问题）：**

如果程序提示找不到FFmpeg，可以手动将 `ffmpeg.exe` 放到EXE同目录下：

1. 访问：https://www.gyan.dev/ffmpeg/builds/
2. 下载 `ffmpeg-release-essentials.zip`
3. 解压后找到 `bin/ffmpeg.exe`
4. 将 `ffmpeg.exe` 复制到 `视频抽帧工具.exe` 的同目录下

## 文件说明

- `extra_frame_from_viedo_local.py` - 原始命令行脚本
- `video_frame_extractor_gui.py` - GUI图形界面版本
- `requirements.txt` - Python依赖包列表
- `build_exe.spec` - PyInstaller打包配置文件
- `打包.bat` - 一键打包脚本
- `打包说明.md` - 详细的打包和使用说明

## 使用示例

### 提取所有帧
1. 选择视频文件
2. 勾选"提取所有帧"
3. 点击"开始提取"

### 按帧率提取（例如：每秒1帧）
1. 选择视频文件
2. 取消"提取所有帧"
3. 在"每秒提取帧数"中输入 `1`
4. 点击"开始提取"

## 常见问题

**Q: 提示"未检测到FFmpeg"？**  
A: 正常情况下不会出现，因为FFmpeg已打包进EXE。如果出现，可能是打包时未包含FFmpeg，请将 `ffmpeg.exe` 放到程序同目录下作为备用方案。

**Q: 提取的图片保存在哪里？**  
A: 默认保存在视频文件同目录下的 `frame_extraction` 文件夹中。

**Q: 支持哪些视频格式？**  
A: 支持FFmpeg支持的所有格式，包括MP4、AVI、MOV、MKV、FLV、WMV等。

**Q: 提取速度慢？**  
A: 提取速度取决于视频大小和帧率设置。提取所有帧会比较慢。

## 技术栈

- Python 3.7+
- tkinter (GUI界面)
- FFmpeg (视频处理)
- PyInstaller (打包工具)

## 许可证

本项目仅供学习和个人使用。

