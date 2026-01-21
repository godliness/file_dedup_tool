#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
修复后的长路径处理函数
"""

import os
from pathlib import Path

def get_long_path(path):
    r"""
    将路径转换为 Windows 长路径格式（支持超过 260 字符的路径）
    
    正确的格式：
    - 本地路径：\\?\C:\path\to\file
    - UNC 路径：\\?\UNC\server\share\path
    
    注意：\\?\ 后面没有空格！
    """
    path_str = str(path).strip()
    
    # 如果已经是长路径格式，直接返回
    if path_str.startswith(r'\\?\ '):
        # 如果错误地有空格，去掉空格
        return r'\\?\\' + path_str[4:].lstrip()
    if path_str.startswith(r'\\?\\'):
        return path_str
    
    # 如果是相对路径，转换为绝对路径
    if not os.path.isabs(path_str):
        path_str = os.path.abspath(path_str)
    
    # 添加长路径前缀（注意：\\?\ 后面直接跟路径，没有空格）
    if path_str.startswith('\\\\'):
        # UNC 路径（网络路径），格式：\\?\UNC\server\share\path
        return r'\\?\UNC' + path_str[1:]
    else:
        # 本地路径，格式：\\?\C:\path（注意：\\?\ 后面直接跟盘符，没有空格）
        return r'\\?\\' + path_str

# 测试
if __name__ == "__main__":
    test_path = r'E:\测试0104_zd\zdjys\222\b33-Wild West Sky City - Town_20260104182915\b33-Wild West Sky City - Town\Wild West Sky City - Town\Wild West City - Wild West Town - Wild West Sky City - Town\Wild West City - Wild West Town - Wild West Sky City - Town\data\ceshi222.uproject'
    
    print(f"原始路径: {test_path}")
    print(f"原始路径长度: {len(test_path)}")
    
    long_path = get_long_path(test_path)
    print(f"\n长路径: {long_path}")
    print(f"长路径长度: {len(long_path)}")
    print(f"前缀: {long_path[:4]}")
    
    # 验证格式
    if long_path.startswith(r'\\?\\'):
        print("✅ 格式正确：\\?\\ 后面没有空格")
    else:
        print("❌ 格式错误")

