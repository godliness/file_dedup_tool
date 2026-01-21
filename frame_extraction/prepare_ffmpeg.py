"""
自动下载并准备FFmpeg.exe文件用于打包
"""
import os
import sys
import urllib.request
import zipfile
import shutil
import tempfile

FFMPEG_DOWNLOAD_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
FFMPEG_EXE_NAME = "ffmpeg.exe"


def download_file(url, dest_path):
    """下载文件"""
    print(f"正在下载: {url}")
    print(f"保存到: {dest_path}")
    
    def show_progress(block_num, block_size, total_size):
        downloaded = block_num * block_size
        percent = min(downloaded * 100 / total_size, 100)
        print(f"\r进度: {percent:.1f}% ({downloaded}/{total_size} 字节)", end='', flush=True)
    
    try:
        urllib.request.urlretrieve(url, dest_path, show_progress)
        print("\n下载完成！")
        return True
    except Exception as e:
        print(f"\n下载失败: {e}")
        return False


def extract_ffmpeg_from_zip(zip_path, output_dir):
    """从zip文件中提取ffmpeg.exe"""
    print(f"正在解压: {zip_path}")
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            # 查找ffmpeg.exe
            for file_info in zip_ref.filelist:
                if file_info.filename.endswith('bin/ffmpeg.exe') or file_info.filename.endswith('bin\\ffmpeg.exe'):
                    print(f"找到: {file_info.filename}")
                    # 提取到输出目录
                    zip_ref.extract(file_info, output_dir)
                    # 重命名并移动到当前目录
                    extracted_path = os.path.join(output_dir, file_info.filename)
                    if os.path.exists(extracted_path):
                        target_path = os.path.join(os.getcwd(), FFMPEG_EXE_NAME)
                        shutil.move(extracted_path, target_path)
                        print(f"FFmpeg已提取到: {target_path}")
                        return True
        print("错误：在zip文件中未找到ffmpeg.exe")
        return False
    except Exception as e:
        print(f"解压失败: {e}")
        return False


def main():
    """主函数"""
    print("=" * 50)
    print("FFmpeg 自动下载和准备工具")
    print("=" * 50)
    print()
    
    # 检查是否已存在
    if os.path.exists(FFMPEG_EXE_NAME):
        print(f"已找到 {FFMPEG_EXE_NAME}，跳过下载。")
        response = input("是否重新下载？(y/n): ")
        if response.lower() != 'y':
            print("已取消。")
            return
        os.remove(FFMPEG_EXE_NAME)
        print()
    
    # 创建临时目录
    temp_dir = tempfile.mkdtemp()
    zip_path = os.path.join(temp_dir, "ffmpeg.zip")
    
    try:
        # 下载
        if not download_file(FFMPEG_DOWNLOAD_URL, zip_path):
            print("\n下载失败，请手动下载FFmpeg：")
            print("1. 访问: https://www.gyan.dev/ffmpeg/builds/")
            print("2. 下载: ffmpeg-release-essentials.zip")
            print("3. 解压后找到 bin/ffmpeg.exe")
            print("4. 将 ffmpeg.exe 复制到当前目录")
            return
        
        # 解压
        if not extract_ffmpeg_from_zip(zip_path, temp_dir):
            print("\n提取失败，请手动操作：")
            print("1. 解压下载的zip文件")
            print("2. 找到 bin/ffmpeg.exe")
            print("3. 将 ffmpeg.exe 复制到当前目录")
            return
        
        # 验证
        if os.path.exists(FFMPEG_EXE_NAME):
            print(f"\n✓ 成功！{FFMPEG_EXE_NAME} 已准备就绪。")
            print("现在可以运行打包命令了。")
        else:
            print("\n✗ 错误：文件提取后未找到。")
    
    finally:
        # 清理临时文件
        try:
            shutil.rmtree(temp_dir)
        except:
            pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n操作已取消。")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n发生错误: {e}")
        sys.exit(1)

