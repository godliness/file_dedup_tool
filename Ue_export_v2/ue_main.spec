# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['ue_main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('taotal_total_with_content.xlsx', '.'),
        ('tools', 'tools'),
    ],
    hiddenimports=[
        'tools.download',
        'tools.organize_files',
        'tools.extract_archives',
        'pandas',
        'openpyxl',
        'aiofiles',
        'aiohttp',
        'loguru',
        'tenacity',
        'tqdm',
        'dataweave_tool',
        'dataweave_tool.client',
        'requests',
    ],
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
    name='ue_main_da',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

