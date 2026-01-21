from pathlib import Path
import json
import os
import re
import keyword
import sys

# ====================== 辅助函数 ======================


from tools.get_long_path_fixed import get_long_path

def is_valid_variable_name(name: str) -> bool:
    """检查字符串是否是合法的变量名"""
    if not name:
        return False
    
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name):
        return False
    
    if keyword.iskeyword(name):
        return False
    
    return True




def sanitize_to_valid_name(name: str) -> str:
    """将字符串转换为合法的变量名"""
    if not name:
        return "_"
    
    # 替换空格和特殊字符为下划线
    sanitized = re.sub(r'[^a-zA-Z0-9_]', '_', name)
    
    # 移除连续的下划线
    sanitized = re.sub(r'_+', '_', sanitized)
    
    # 移除开头和结尾的下划线
    sanitized = sanitized.strip('_')
    
    # 如果以数字开头，添加下划线前缀
    if sanitized and sanitized[0].isdigit():
        sanitized = '_' + sanitized
    
    # 如果是空字符串或关键字，添加下划线后缀
    if not sanitized or keyword.iskeyword(sanitized):
        sanitized = sanitized + '_' if sanitized else '_'
    
    return sanitized


def limit_project_name_length(project_name: str, max_length: int = 20) -> str:
    """限制项目名长度，避免UE无法打开"""
    if len(project_name) <= max_length:
        return project_name
    
    truncated = project_name[:max_length]
    truncated = truncated.rstrip('._-')
    
    if not truncated:
        truncated = "Project"
    
    return truncated


def find_largest_umap_file(root: Path) -> Path | None:
    """查找目录中最大的.umap文件（用于创建.uproject文件名）"""
    umap_files = list(root.rglob("*.umap"))
    
    if not umap_files:
        return None
    
    umap_files.sort(key=lambda p: p.stat().st_size if p.exists() else 0, reverse=True)
    return umap_files[0]


def validate_and_fix_uproject(uproject_path: Path, engine_version: str = "5.6") -> bool:
    """验证并修复 .uproject 文件格式"""
    if not uproject_path.exists():
        return False
    
    try:
        with open(uproject_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        needs_update = False
        
        # 检查 FileVersion
        if data.get("FileVersion") != 3:
            data["FileVersion"] = 3
            needs_update = True
        
        # 检查并修复 EngineAssociation
        if data.get("EngineAssociation") != engine_version:
            data["EngineAssociation"] = engine_version
            needs_update = True
        
        # 确保有必要的字段
        if "Category" not in data:
            data["Category"] = ""
            needs_update = True
        
        if "Description" not in data:
            data["Description"] = ""
            needs_update = True
        
        if "Plugins" not in data:
            data["Plugins"] = []
            needs_update = True
        
        # 移除 TargetPlatforms 字段（如果存在，可能导致 UE 无法打开）
        if "TargetPlatforms" in data:
            del data["TargetPlatforms"]
            needs_update = True
        
        # 检查项目是否有 Source 目录
        project_root = uproject_path.parent
        has_source = (project_root / "Source").is_dir()
        
        # 对于纯 Content 项目（没有 Source 目录），必须确保 Modules 是空数组
        if not has_source:
            if "Modules" not in data or (isinstance(data.get("Modules"), list) and len(data.get("Modules", [])) > 0):
                data["Modules"] = []
                needs_update = True
        else:
            if "Modules" not in data:
                data["Modules"] = []
                needs_update = True
        
        if needs_update:
            with open(uproject_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            print(f"✅ 已修复 .uproject 文件: {uproject_path.name}")
        
        return True
    except Exception as e:
        print(f"❌ 验证 .uproject 文件失败: {e}")
        return False


def create_uproject_file(project_root: Path, project_name: str = None, engine_version: str = "5.6") -> Path:
    """创建.uproject文件"""
    if project_name is None:
        project_name = project_root.name
    
    # 限制项目名长度
    project_name = limit_project_name_length(project_name, max_length=20)

    assert os.path.exists(project_root)
    
    uproject_path = project_root / f"{project_name}.uproject"
    
    # 检查是否有 Source 目录
    has_source = (project_root / "Source").is_dir()
    
    # 创建标准的.uproject文件内容
    uproject_data = {
        "FileVersion": 3,
        "EngineAssociation": engine_version,
        "Category": "",
        "Description": "",
        "Plugins": []
    }
   
    # 只有存在 Source 目录时才添加 Modules 配置
    if has_source:
        module_name = sanitize_to_valid_name(project_name)
        
        if module_name and module_name[0].isdigit():
            module_name = f"Project_{module_name}"
        
        if not module_name or keyword.iskeyword(module_name):
            module_name = f"{module_name}_Project" if module_name else "UEProject"
        
        uproject_data["Modules"] = [
            {
                "Name": module_name,
                "Type": "Runtime",
                "LoadingPhase": "Default"
            }
        ]
    else:
        uproject_data["Modules"] = []
    
    # 写入.uproject文件
    # try:

        # 准备文件路径
    uproject_path_str = str(uproject_path)
    
    # 🔧 关键修复：如果路径超过 260 字符，使用长路径格式
    if len(uproject_path_str) > 260:
        uproject_path_str = get_long_path(uproject_path_str)

    if not project_root.exists():
        project_root.mkdir(parents=True, exist_ok=True)
    
    if not os.access(project_root, os.W_OK):
        raise PermissionError(f"Directory is not writable: {project_root}")
    
    print(f"the list dir {os.listdir(os.path.dirname(uproject_path))}")
    with open(uproject_path_str, 'w', encoding='utf-8') as f:
        json.dump(uproject_data, f, indent=4, ensure_ascii=False)
    print(f"✅ 已创建 .uproject 文件: {uproject_path.name}")
    
    return uproject_path
    # except Exception as e:
    #     print(f"❌ 创建 .uproject 文件失败: {e}")
    #     raise


# ====================== 主处理函数 ======================

def process_directory(work_dir: Path | str) -> None:
    """处理目录：只有两种情况
    1. 有 Content 目录但没有 .uproject 文件 -> 创建 .uproject
    2. 有 .uproject 文件但没有 Content 目录 -> 创建 Content 目录
    """
    # 确保 work_dir 是 Path 对象
    if isinstance(work_dir, str):
        work_dir = Path(work_dir)
    
    print(f"\n处理目录: {work_dir}")

    print(111111111111111111111111111111111)
    
    # 检查 Content 目录
    content_dir = work_dir / "Content"
    has_content = content_dir.exists() and content_dir.is_dir()
    
    # 检查 .uproject 文件
    uproject_files = list(work_dir.glob("*.uproject"))
    has_uproject = len(uproject_files) > 0
    
    print(f"  Content 目录: {'存在' if has_content else '不存在'}")
    print(f"  .uproject 文件: {'存在' if has_uproject else '不存在'}")
    
    # 情况1: 有 Content 但没有 .uproject -> 创建 .uproject
    if has_content and not has_uproject:
        print("\n情况1: 有 Content 目录，但没有 .uproject 文件")
        print("  正在创建 .uproject 文件...")
        
        # 查找最大的 .umap 文件作为项目名
        largest_umap = find_largest_umap_file(work_dir)
        if largest_umap:
            project_name = largest_umap.stem
            print(f"  找到最大的 .umap 文件: {largest_umap.name}")
            print(f"  使用项目名: {project_name}")
        else:
            project_name = work_dir.name
            # project_name = "ceshi222"
            print(f"  未找到 .umap 文件，使用目录名: {project_name}")
        
        # 创建 .uproject 文件
        # try:
        create_uproject_file(work_dir, project_name=project_name, engine_version="5.6")
        # print("  ✅ 完成")
        # except Exception as e:
        #     print(f"  ❌ 失败: {e}")
        #     return
    
    # 情况2: 有 .uproject 但没有 Content -> 创建 Content 目录
    elif has_uproject and not has_content:
        print("\n情况2: 有 .uproject 文件，但没有 Content 目录")
        print("  正在创建 Content 目录...")
        
        # 验证并修复 .uproject 文件
        for uproject_file in uproject_files:
            validate_and_fix_uproject(uproject_file, "5.6")
        
        # 创建 Content 目录
        content_dir.mkdir(exist_ok=True)
        print(f"  ✅ 已创建 Content 目录: {content_dir}")
        print("  ✅ 完成")
    
    # 情况3: 两者都有 -> 只验证 .uproject
    elif has_content and has_uproject:
        print("\n情况3: Content 目录和 .uproject 文件都存在")
        print("  正在验证 .uproject 文件...")
        
        for uproject_file in uproject_files:
            validate_and_fix_uproject(uproject_file, "5.6")
        
        print("  ✅ 完成")
    
    # 情况4: 两者都没有 -> 错误
    else:
        print("\n❌ 错误: 目录中既没有 Content 目录，也没有 .uproject 文件")
        print("  请确保输入目录包含 Content 目录或 .uproject 文件")


# ====================== 主程序 ======================

def file_to_line(file_path: Path):
    with open(file_path, "r", encoding="utf-8") as f:
        return f.readlines()

def build_ue_projects(content_file_path):
    will_deal_list = file_to_line(content_file_path)
    for will_deal in will_deal_list:
        process_directory(os.path.dirname(will_deal))