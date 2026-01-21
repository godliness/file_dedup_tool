"""
根据 success_dld.json 文件，将 zip 文件复制到目标目录并按 excel_index 组织
"""
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Dict, Any

try:
    from loguru import logger
except ImportError:
    import logging
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)


def organize_files(json_path: str, target_dir: str):
    """
    从 JSON 文件读取文件信息，复制到目标目录并按 excel_index 组织
    
    Args:
        json_path: success_dld.json 文件路径
        target_dir: 目标目录路径
    """
    json_file = Path(json_path)
    if not json_file.exists():
        raise FileNotFoundError(f"JSON 文件不存在: {json_path}")
    
    target_path = Path(target_dir)
    target_path.mkdir(parents=True, exist_ok=True)
    
    logger.info(f"读取 JSON 文件: {json_path}")
    with open(json_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    logger.info(f"共找到 {len(data)} 个文件条目")
    
    # 创建更新后的数据字典，保留原始数据并添加 format_path
    updated_data = {}
    success_count = 0
    error_count = 0
    
    for dataweave_uri, file_info in data.items():
        try:
            local_path_str = file_info.get('local_path')
            excel_index = file_info.get('excel_index')
            
            if not local_path_str:
                logger.warning(f"跳过条目（缺少 local_path）: {dataweave_uri}")
                error_count += 1
                # 即使跳过，也保留原始数据
                updated_data[dataweave_uri] = file_info.copy()
                continue
            
            if excel_index is None:
                logger.warning(f"跳过条目（缺少 excel_index）: {dataweave_uri}")
                error_count += 1
                # 即使跳过，也保留原始数据
                updated_data[dataweave_uri] = file_info.copy()
                continue
            
            # 源文件路径
            source_file = Path(local_path_str)
            if not source_file.exists():
                logger.warning(f"源文件不存在，跳过: {local_path_str}")
                error_count += 1
                # 即使跳过，也保留原始数据
                updated_data[dataweave_uri] = file_info.copy()
                continue
            
            # 目标目录：target_dir/excel_index/
            target_subdir = target_path / str(excel_index)
            target_subdir.mkdir(parents=True, exist_ok=True)
            
            # 目标文件路径
            target_file = target_subdir / source_file.name
            
            # 复制文件（cp，不是移动）
            logger.info(f"复制文件: {source_file} -> {target_file}")
            shutil.copy2(source_file, target_file)
            
            # 更新数据：保留原始数据，添加 format_path
            updated_file_info = file_info.copy()
            updated_file_info['format_path'] = str(target_subdir)
            updated_data[dataweave_uri] = updated_file_info
            
            success_count += 1
            
        except Exception as e:
            logger.error(f"处理条目时出错 {dataweave_uri}: {e}")
            error_count += 1
            # 即使出错，也保留原始数据
            updated_data[dataweave_uri] = file_info.copy()
            import traceback
            logger.debug(traceback.format_exc())
    
    # 在目标目录根目录生成一个 attribute.json
    attribute_json_path = target_path / 'attribute.json'
    logger.info(f"生成 attribute.json: {attribute_json_path}")
    with open(attribute_json_path, 'w', encoding='utf-8') as f:
        json.dump(updated_data, f, ensure_ascii=False, indent=2)
    
    logger.info(f"\n处理完成:")
    logger.info(f"  成功: {success_count} 个")
    logger.info(f"  失败: {error_count} 个")
    logger.info(f"  总计: {len(data)} 个")
    logger.info(f"  attribute.json 已保存到: {attribute_json_path}")


def organize_format_files(json_path, target_dir):
    """组织文件格式"""
    target_dir = os.path.join(target_dir, "format")
    try:
        # 验证JSON文件是否存在
        if not os.path.exists(json_path):
            raise FileNotFoundError(f"JSON文件不存在: {json_path}")
        
        organize_files(json_path, target_dir)
    except Exception as e:
        logger.error(f"组织文件失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        # 抛出异常而不是sys.exit，让GUI层处理
        raise


