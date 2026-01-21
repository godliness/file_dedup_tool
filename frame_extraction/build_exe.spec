# -*- mode: python ; coding: utf-8 -*-
import os
import sys

block_cipher = None

# 检查ffmpeg.exe是否存在
ffmpeg_path = 'ffmpeg.exe'
if not os.path.exists(ffmpeg_path):
    print("警告：未找到ffmpeg.exe文件！")
    print("请确保ffmpeg.exe文件在当前目录下，或运行 prepare_ffmpeg.py 脚本自动下载。")
    datas = []
else:
    # 将ffmpeg.exe作为数据文件打包
    datas = [('ffmpeg.exe', '.')]
    print(f"找到ffmpeg.exe，将打包进exe文件")

# Tcl/Tk 数据文件由 PyInstaller 的 hook 自动处理，无需手动添加

a = Analysis(
    ['video_frame_extractor_gui.py'],
    pathex=[],
    binaries=[],
    datas=datas,  # 包含ffmpeg.exe
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='视频抽帧工具',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # 不显示控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # 可以添加图标文件路径，例如: 'icon.ico'
)

