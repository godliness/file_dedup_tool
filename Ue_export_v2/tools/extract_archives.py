"""
递归解压压缩包脚本
第一步：解压主压缩包（第一层目录下的压缩包文件），解压目录命名为"压缩包名+extract"
第二步：递归解压子压缩包，并记录存在子压缩包的文件
使用7zip命令行工具解压所有格式

目录结构：format_path/数字目录/压缩包文件
"""
import os
import sys
import subprocess
import shutil
from pathlib import Path
from typing import List, Set
from tqdm import tqdm

# 支持的压缩包格式
ARCHIVE_EXTENSIONS = {'.zip', '.rar', '.7z', '.tar', '.gz', '.bz2'}


def _should_disable_tqdm():
    """检查是否应该禁用tqdm（GUI模式下）"""
    try:
        if sys.stdout is None or not hasattr(sys.stdout, 'write'):
            return True
        # 尝试写入测试
        sys.stdout.write('')
        return False
    except (AttributeError, OSError):
        return True


class EncryptedArchiveError(Exception):
    """加密压缩包异常"""
    pass


def find_7z_executable():
    """查找7z可执行文件路径"""
    # 常见的7zip安装路径
    possible_paths = [
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
    ]
    
    # 检查绝对路径是否存在
    for path in possible_paths:
        if Path(path).exists():
            return path
    
    # 尝试在PATH中查找
    result = shutil.which("7z.exe")
    if result and Path(result).exists():
        return result
    
    result = shutil.which("7z")
    if result and Path(result).exists():
        return result
    
    raise FileNotFoundError(
        "未找到7zip可执行文件。请确保7zip已安装并在PATH中，"
        "或安装在默认位置（C:\\Program Files\\7-Zip\\）"
    )


def is_archive_file(file_path: Path) -> bool:
    """判断文件是否为压缩包"""
    return file_path.suffix.lower() in ARCHIVE_EXTENSIONS


def extract_archive(archive_path: Path, extract_to: Path, seven_zip_exe: str, password: str = "虚幻4资源站"):
    """
    使用7zip解压压缩包
    
    Args:
        archive_path: 压缩包路径
        extract_to: 解压目标目录
        seven_zip_exe: 7zip可执行文件路径
        password: 解压密码，默认为"虚幻4资源站"
    """
    # 确保目标目录存在
    extract_to.mkdir(parents=True, exist_ok=True)
    
    # 转换为绝对路径字符串
    archive_str = str(archive_path.absolute())
    output_dir = str(extract_to.absolute())
    
    # 7zip命令格式: 7z x <压缩包路径> -o<输出目录> -p<密码> -y -bb2
    # -o参数格式特殊：-o后面直接跟路径，不能有空格
    # 如果路径包含空格，格式为：-o"路径"
    # -p参数格式：-p密码，注意-p和密码之间不能有空格
    # -bb2: 显示进度信息（0=禁用, 1=显示文件名, 2=显示文件名和百分比, 3=显示所有）
    # 使用shell=True确保引号和空格正确处理
    if ' ' in output_dir:
        cmd_str = f'"{seven_zip_exe}" x "{archive_str}" -o"{output_dir}" -p{password} -y -bb2'
    else:
        cmd_str = f'"{seven_zip_exe}" x "{archive_str}" -o{output_dir} -p{password} -y -bb2'
    
    # 使用shell=True执行命令，确保路径中的空格和特殊字符正确处理
    result = subprocess.run(
        cmd_str,
        shell=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=3600
    )
    
    if result.returncode != 0:
        # 检查是否是加密压缩包（密码错误或需要密码）
        # 7zip返回码2通常表示需要密码或密码错误
        if result.returncode == 2:
            raise EncryptedArchiveError(
                f"压缩包解压失败（密码错误或需要密码）: {archive_path}"
            )
        raise RuntimeError(
            f"7zip解压失败: {archive_path}\n"
            f"错误码: {result.returncode}"
        )


def find_archives_in_directory(directory: Path) -> List[Path]:
    """在目录中查找所有压缩包"""
    archives = []
    for item in directory.rglob('*'):
        if item.is_file() and is_archive_file(item):
            archives.append(item)
    return archives


def extract_main_archives(base_path: Path, seven_zip_exe: str) -> tuple[List[Path], List[str], List[str]]:
    """
    第一步：解压主压缩包（第一层目录下的压缩包文件）
    
    目录结构：base_path/数字目录/压缩包文件
    
    Args:
        base_path: 输入路径（format_path）
        seven_zip_exe: 7zip可执行文件路径
        
    Returns:
        (解压后的目录列表, 成功解压的主压缩包路径列表, 解压失败的压缩包列表)
    """
    extracted_dirs = []
    success_archives = []
    error_archives = []
    
    # 先收集所有主压缩包
    main_archives = []
    for level1_dir in base_path.iterdir():
        if not level1_dir.is_dir():
            continue
        
        # 在第一层目录中查找压缩包文件
        for item in level1_dir.iterdir():
            if not item.is_file():
                continue
            
            if not is_archive_file(item):
                continue
            
            main_archives.append(item)
    
    # 使用进度条解压主压缩包
    disable_tqdm = _should_disable_tqdm()
    iterator = tqdm(main_archives, desc="解压主压缩包", unit="个", disable=disable_tqdm) if not disable_tqdm else main_archives
    for item in iterator:
        # 解压主压缩包
        archive_name = item.stem  # 不带扩展名的文件名
        extract_dir_name = f"{archive_name}_extract"
        extract_dir = item.parent / extract_dir_name
        
        try:
            extract_archive(item, extract_dir, seven_zip_exe)
            extracted_dirs.append(extract_dir)
            success_archives.append(str(item))
        except Exception:
            # 记录所有解压失败的压缩包，继续处理下一个
            error_archives.append(str(item))
    
    return extracted_dirs, success_archives, error_archives


def extract_sub_archives(extracted_dirs: List[Path], base_path: Path, seven_zip_exe: str) -> tuple[Set[str], List[str]]:
    """
    第二步：递归解压子压缩包，并记录存在子压缩包的文件
    
    Args:
        extracted_dirs: 第一步解压后的目录列表
        base_path: 基础路径，用于保存结果
        seven_zip_exe: 7zip可执行文件路径
        
    Returns:
        (存在子压缩包的文件路径集合, 解压失败的子压缩包列表)
    """
    files_with_sub_archives = set()
    error_sub_archives = []
    processed_archives = set()  # 避免重复处理
    
    def process_directory(directory: Path, parent_archive: str = ""):
        """递归处理目录中的压缩包"""
        archives = find_archives_in_directory(directory)
        
        for archive_path in archives:
            # 避免重复处理
            archive_str = str(archive_path)
            if archive_str in processed_archives:
                continue
            processed_archives.add(archive_str)
            
            # 记录存在子压缩包的文件
            if parent_archive:
                files_with_sub_archives.add(parent_archive)
            
            # 解压子压缩包
            archive_name = archive_path.stem
            extract_dir = archive_path.parent / f"{archive_name}_extract"
            
            try:
                extract_archive(archive_path, extract_dir, seven_zip_exe)
                # 递归处理解压后的目录
                process_directory(extract_dir, str(archive_path))
            except Exception:
                # 记录所有解压失败的子压缩包，继续处理下一个
                error_sub_archives.append(str(archive_path))
    
    # 处理所有第一步解压的目录
    for extracted_dir in extracted_dirs:
        process_directory(extracted_dir, str(extracted_dir))
    
    return files_with_sub_archives, error_sub_archives


def save_results(files_with_sub_archives: Set[str], error_main: List[str], 
                 error_sub: List[str], base_path: Path):
    """保存结果到文件"""
    result_file = base_path / "sub_archives_record.txt"
    
    with open(result_file, 'w', encoding='utf-8') as f:
        f.write("存在子压缩包的文件列表:\n")
        f.write("=" * 80 + "\n\n")
        
        sorted_files = sorted(files_with_sub_archives)
        for i, file_path in enumerate(sorted_files, 1):
            f.write(f"{i}. {file_path}\n")
        
        f.write(f"\n总计: {len(files_with_sub_archives)} 个文件存在子压缩包\n")
    
    # 保存解压失败的文件
    error_archives = error_main + error_sub
    if error_archives:
        error_file = base_path / "error_archives.txt"
        with open(error_file, 'w', encoding='utf-8') as f:
            for file_path in error_archives:
                f.write(f"{file_path}\n")


def extract_format_archives(base_path):
    """解压格式文件"""
    try:
        base_path = os.path.join(base_path, "format")
        base_path = Path(base_path)
        
        if not base_path.exists():
            raise FileNotFoundError(f"路径不存在: {base_path}")
        
        if not base_path.is_dir():
            raise ValueError(f"路径不是目录: {base_path}")
        
        # 查找7zip可执行文件
        try:
            seven_zip_exe = find_7z_executable()
        except FileNotFoundError as e:
            raise FileNotFoundError(f"未找到7zip工具: {str(e)}")
        
        # 第一步：解压主压缩包
        try:
            extracted_dirs, success_archives, error_main = extract_main_archives(base_path, seven_zip_exe)
        except Exception as e:
            raise RuntimeError(f"解压主压缩包失败: {str(e)}")
        
        # 第二步：解压子压缩包
        try:
            files_with_sub_archives, error_sub = extract_sub_archives(extracted_dirs, base_path, seven_zip_exe)
        except Exception as e:
            raise RuntimeError(f"解压子压缩包失败: {str(e)}")
        
        # 保存结果
        try:
            save_results(files_with_sub_archives, error_main, error_sub, base_path)
        except Exception as e:
            # 保存结果失败不影响主流程，只记录警告
            import logging
            logging.warning(f"保存结果失败: {str(e)}")
        
        # 删除成功解压的主压缩包
        deleted_archives = []
        disable_tqdm = _should_disable_tqdm()
        iterator = tqdm(success_archives, desc="删除主压缩包", unit="个", disable=disable_tqdm) if not disable_tqdm else success_archives
        for archive_path_str in iterator:
            try:
                archive_path = Path(archive_path_str)
                if archive_path.exists():
                    archive_path.unlink()
                    deleted_archives.append(archive_path_str)
            except Exception as e:
                # 删除失败不影响主流程，只记录警告
                import logging
                logging.warning(f"删除文件失败 {archive_path_str}: {str(e)}")
        
        # 记录删除的主压缩包
        if deleted_archives:
            try:
                delete_file = base_path / "archives_delete.txt"
                with open(delete_file, 'w', encoding='utf-8') as f:
                    for archive_path in deleted_archives:
                        f.write(f"{archive_path}\n")
            except Exception as e:
                # 记录删除文件失败不影响主流程
                import logging
                logging.warning(f"记录删除文件失败: {str(e)}")
                
    except Exception as e:
        # 重新抛出异常，让上层处理
        raise


# if __name__ == "__main__":
#     extract_format_archives(r"D:\ue_data\pipeline_test3\format")
