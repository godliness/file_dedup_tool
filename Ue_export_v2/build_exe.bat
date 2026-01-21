@echo off
chcp 65001 >nul
echo ========================================
echo UE导出工具 - 打包脚本
echo ========================================
echo.

REM 检查PyInstaller是否安装
python -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo [错误] 未找到PyInstaller，正在安装...
    pip install pyinstaller
    if errorlevel 1 (
        echo [错误] PyInstaller安装失败，请手动安装: pip install pyinstaller
        pause
        exit /b 1
    )
)

echo [信息] 开始打包...
echo.

REM 清理之前的构建文件
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist __pycache__ rmdir /s /q __pycache__
if exist tools\__pycache__ rmdir /s /q tools\__pycache__

REM 使用spec文件打包
pyinstaller ue_main.spec --clean

if errorlevel 1 (
    echo.
    echo [错误] 打包失败！
    pause
    exit /b 1
)

echo.
echo ========================================
echo 打包完成！
echo ========================================
echo.
echo 可执行文件位置: dist\ue_main.exe
echo.
echo 使用方法:
echo   ue_main.exe ^<save_path^> ^<deal_file_path^>
echo.
echo 示例:
echo   ue_main.exe "D:\ue_data\output" "input.txt"
echo.
pause




