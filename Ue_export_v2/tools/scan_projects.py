"""
扫描目录，查找 .uproject 文件或 content 目录
"""
import os
from pathlib import Path
from loguru import logger


def scan_projects(base_dir: str, output_file: str = "all_project.txt"):
    """
    扫描指定目录下的数字子目录（输入目录的下一级），然后在数字目录的下一级（处理目录）查找 .uproject 文件或 content 目录
    
    Args:
        base_dir: 基础目录路径，该目录的直接子目录应该是数字命名的目录（如 507, 508 等）
        output_file: 输出文件路径，默认为 "all_project.txt"
    
    Returns:
        list: 包含所有找到的 .uproject 文件路径或 content 目录路径的列表
    """
    base_path = Path(base_dir)
    not_output_file = os.path.join(base_dir, "not_found_dirs.txt")
    if not base_path.exists():
        raise FileNotFoundError(f"目录不存在: {base_dir}")
    
    if not base_path.is_dir():
        raise ValueError(f"路径不是目录: {base_dir}")
    
    project_paths = []
    not_found_dirs = []  # 记录没有找到 content 或 uproject 的处理目录
    
    logger.info(f"开始扫描目录: {base_dir}")
    
    # 第一步：遍历输入目录的下一级子目录，找到数字目录
    for digit_dir in base_path.iterdir():
        if not digit_dir.is_dir():
            continue
        
        # 检查目录名是否为纯数字（数字目录）
        if not digit_dir.name.isdigit():
            logger.debug(f"跳过非数字目录: {digit_dir.name}")
            continue
        
        logger.info(f"找到数字目录: {digit_dir}")
        
        # 第二步：检查数字目录下是否只有一个文件夹（处理目录）
        subdirs = [item for item in digit_dir.iterdir() if item.is_dir()]
        
        if len(subdirs) == 0:
            raise ValueError(f"数字目录 {digit_dir} 下没有子目录，必须有一个处理目录")
        
        if len(subdirs) > 1:
            subdir_names = [d.name for d in subdirs]
            raise ValueError(f"数字目录 {digit_dir} 下有 {len(subdirs)} 个子目录: {subdir_names}，必须只有一个处理目录")
        
        # 只有一个处理目录，继续处理
        process_dir = subdirs[0]
        logger.info(f"  找到处理目录: {process_dir}")
        
        # 1. 首先查找 .uproject 文件（在处理目录下递归查找）
        uproject_files = list(process_dir.rglob("*.uproject"))
        
        found_project = False
        
        if uproject_files:
            # 如果找到多个 .uproject 文件，记录所有找到的
            for uproject_file in uproject_files:
                if uproject_file.is_file():
                    project_paths.append(str(uproject_file))
                    logger.info(f"    找到 .uproject 文件: {uproject_file}")
                    found_project = True
        else:
            # 2. 如果没有找到 .uproject 文件，查找 content 目录
            # 在处理目录下查找 content 目录
            content_dirs = []
            
            # 查找所有 content 目录（递归）
            for content_dir in process_dir.rglob("content"):
                if content_dir.is_dir():
                    content_dirs.append(content_dir)
            
            if content_dirs:
                # 如果有多个 content 目录，选择最外层的（路径最短的）
                # 最外层的意味着层级最浅，即路径组件最少
                content_dir = min(content_dirs, key=lambda p: len(p.parts))
                project_paths.append(str(content_dir))
                logger.info(f"    找到 content 目录: {content_dir}")
                found_project = True
                
                if len(content_dirs) > 1:
                    logger.warning(f"    处理目录 {process_dir.name} 下有 {len(content_dirs)} 个 content 目录，选择最外层: {content_dir}")
            else:
                logger.warning(f"    处理目录 {process_dir.name} 下既没有找到 .uproject 文件，也没有找到 content 目录")
        
        # 如果没有找到任何项目，记录该处理目录
        if not found_project:
            not_found_dirs.append(str(process_dir))
    
    # 按路径排序
    project_paths.sort()
    
    # 写入文件
    output_path = Path(output_file)
    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            for path in project_paths:
                f.write(f"{path}\n")
        logger.info(f"共找到 {len(project_paths)} 个项目路径，已写入: {output_path}")
    except Exception as e:
        logger.error(f"写入文件失败: {e}")
        raise
    
    # 打印没有找到 content 或 uproject 的目录
    with open(not_output_file, 'w', encoding='utf-8') as f:
        for dir_path in not_found_dirs:
            f.write(f"{dir_path}\n")
    logger.info(f"没有找到 content 或 uproject 的目录已写入: {not_output_file}")
    if not_found_dirs:
        logger.warning(f"\n{'='*80}")
        logger.warning(f"以下 {len(not_found_dirs)} 个处理目录没有找到 content 或 uproject:")
        for dir_path in not_found_dirs:
            logger.warning(f"  {dir_path}")
        logger.warning(f"{'='*80}")
    else:
        logger.info(f"\n所有处理目录都找到了 content 或 uproject")
    
    return project_paths


def format_ue_projects(deal_path):
    # deal_path = r"D:\ue_data\test_other_3\format"
    deal_path = os.path.join(deal_path, "format")
    output_file = os.path.join(deal_path, "all_content.txt")
    scan_projects(deal_path, output_file)
    return output_file


# if __name__ == "__main__":
#     deal_path = r"D:\ue_data\test_other_3\format"
#     output_file = format_ue_projects(deal_path)
#     print(output_file)