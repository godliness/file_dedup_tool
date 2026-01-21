"""
Dataweave 客户端模块
用于从 Dataweave 分享链接下载数据到本地缓存，以及上传文件到 Dataweave
"""
import json
import os
import sys
import re
import asyncio
import urllib.parse
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any

import aiofiles
import aiohttp
from dataweave_tool.client import DataweaveClient
from loguru import logger
from tenacity import retry, stop_after_attempt, wait_exponential
from tqdm import tqdm

try:
    import pandas as pd
except ImportError:
    pd = None


class DataweaveClientError(Exception):
    """Dataweave 客户端异常"""
    pass


class DataweaveDownloader:
    """Dataweave 数据下载器和上传器"""

    def __init__(self, email: Optional[str] = None, password: Optional[str] = None,
                 base_url: Optional[str] = "https://dataweave.enableai.cn/", verbose: bool = False):
        """
        初始化 Dataweave 下载器
        
        Args:
            email: 登录邮箱，默认从环境变量读取
            password: 登录密码，默认从环境变量读取
             base_url: Dataweave 服务地址，默认从环境变量读取
        """
        self.base_url = base_url
        self.email = email or os.getenv("DATAWEAVE_EMAIL", "lidejie@reredata.com")
        self.password = password or os.getenv("DATAWEAVE_PASSWORD", "reredata@2025")

        if not self.email or not self.password:
            raise DataweaveClientError(
                "DATAWEAVE_EMAIL and DATAWEAVE_PASSWORD must be set in environment variables or passed as parameters"
            )

        self.client = DataweaveClient(
            base_url=self.base_url,
            email=self.email,
            password=self.password,
            timeout=3600,
            verbose=verbose
        )
        self.output_dir = Path("data")
        self.output_dir.mkdir(exist_ok=True)

    @staticmethod
    def extract_share_id(share_link: str) -> Optional[str]:
        """
        从分享链接中提取分享 ID
        
        Args:
            share_link: Dataweave 分享链接，例如 https://dataweave.enableai.cn/s/vBa0afA
            
        Returns:
            分享 ID，例如 vBa0afA，如果无法提取则返回 None
        """
        if not share_link:
            return None

        # 匹配分享链接格式：https://dataweave.enableai.cn/s/{share_id}
        pattern = r'/s/([a-zA-Z0-9_-]+)'
        match = re.search(pattern, share_link)
        if match:
            return match.group(1)

        # 如果已经是 dataweave:// 格式，尝试提取
        if share_link.startswith("dataweave://"):
            # dataweave://vBa0afA@share/ 格式
            pattern = r'dataweave://([a-zA-Z0-9_-]+)@share'
            match = re.search(pattern, share_link)
            if match:
                return match.group(1)

        return None

    @staticmethod
    def build_dataweave_uri(share_id: str) -> str:
        """
        构建 dataweave URI
        
        Args:
            share_id: 分享 ID
            
        Returns:
            dataweave URI，例如 dataweave://vBa0afA@share/
        """
        return f"dataweave://{share_id}@share/"

    def validate_share_link(self, share_link: str, max_files: int = 20) -> Tuple[
        bool, Optional[str], Optional[List[str]]]:
        """
        验证分享链接是否有效
        
        Args:
            share_link: Dataweave 分享链接
            max_files: 返回的最大文件数量，默认 20
            
        Returns:
            (是否有效, 错误信息, 文件路径列表)
        """
        if not share_link:
            return False, "分享链接不能为空", None

        # 检查链接格式
        share_id = self.extract_share_id(share_link)
        if not share_id:
            return False, f"无效的分享链接格式: {share_link}", None

        # 尝试访问分享路径
        uri = self.build_dataweave_uri(share_id)
        # 尝试列出文件，如果路径不存在会抛出异常
        files = self.get_file_list(uri, page_size=1000)
        files = [f["path"] for f in files[:max_files]]
        return True, None, files

    def validate_path_exists(self, uri: str) -> Tuple[bool, Optional[str]]:
        """
        验证 dataweave 路径是否存在
        
        Args:
            uri: dataweave URI
            
        Returns:
            (是否存在, 错误信息)
        """
        result = self.client.list_files(uri=uri, page=0, page_size=1)
        return True, None

    def get_file_list(self, uri: str, page_size: int = 200) -> List[Dict]:
        """
        获取文件列表（递归获取所有文件）
        
        Args:
            uri: dataweave URI
            page_size: 分页大小
            
        Returns:
            文件信息列表，每个文件包含 path, name, type 等信息
        """
        all_files = []
        page = 0
        while True:
            result = self.client.list_files(uri=uri, page=page, page_size=page_size)
            files = result.get("data", {}).get("files", [])
            if not files:
                break
            for file_info in files:
                file_type = file_info.get("type", 0)  # 0: 文件, 1: 目录
                file_path = file_info.get("path", "")

                if file_type == 1:  # 目录，递归获取
                    sub_files = self.get_file_list(file_path)
                    all_files.extend(sub_files)
                else:  # 文件
                    all_files.append(file_info)

            # 如果返回的文件数少于 page_size，说明已经是最后一页
            if len(files) < page_size:
                break

            page += 1

        return all_files

    @staticmethod
    def _should_retry(exception: Exception) -> bool:
        """
        判断是否应该重试
        
        Args:
            exception: 异常对象
            
        Returns:
            是否应该重试
        """
        # 对于网络连接错误和超时错误，应该重试
        if isinstance(exception, (aiohttp.ClientConnectorError, aiohttp.ServerConnectionError,
                                  asyncio.TimeoutError, OSError)):
            return True

        # 对于 HTTP 响应错误，只对 5xx 服务器错误重试（4xx 客户端错误不重试）
        if isinstance(exception, aiohttp.ClientResponseError):
            return 500 <= exception.status < 600

        # 其他错误不重试
        return False

    async def download_file(self, session: aiohttp.ClientSession, file_uri: str,
                            download_link: str, local_path: Path) -> Tuple[bool, Optional[str]]:
        """
        异步下载单个文件
        
        Args:
            session: aiohttp 会话
            file_uri: 文件 URI
            download_link: 下载链接
            local_path: 本地保存路径
            
        Returns:
            (是否成功, 错误信息)
        """
        # 确保目录存在
        local_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 断点续传：如果文件已存在，跳过下载
        if local_path.exists() and local_path.stat().st_size > 0:
            # 减少日志输出
            # logger.info(f"文件已存在，跳过下载: {file_uri}")
            return True, None

        # 下载文件：禁用自动解压缩，使用流式下载
        async with session.get(download_link, allow_redirects=True) as response:
            if response.status != 200:
                raise aiohttp.ClientResponseError(
                    request_info=response.request_info,
                    history=response.history,
                    status=response.status,
                    message=f"下载失败，HTTP状态码: {response.status}"
                )

            # 写入文件：使用更大的块大小（4MB）减少IO次数，适合超大文件
            async with aiofiles.open(local_path, 'wb') as f:
                async for chunk in response.content.iter_chunked(4194304):  # 4MB块大小
                    await f.write(chunk)

        # logger.info(f"文件下载成功: {file_uri} -> {local_path}")
        return True, None

    async def download_files_async(self, file_uris: List[str], output_dir: Path | str,
                                   base_uri: str, max_concurrent: int = 5) -> Any:
        """
        使用协程并发下载多个文件（带 Semaphore 限流）
        
        Args:
            file_uris: 文件 URI 列表
            output_dir: 输出目录
            base_uri: 基础 URI，用于保持目录结构
            max_concurrent: 最大并发下载数，默认 5（适合1GB+超大文件下载）
            
        Returns:
            (是否成功, 错误信息)
        """
        # 获取下载链接
        output_dir = Path(output_dir)
        sources = []
        # 分批获取直链
        for index in range(0, len(file_uris), 1500):
            uri_batch = file_uris[index:index + 1500]
            sources_result = self.client.get_file_sources(uris=uri_batch)
            sources.extend(sources_result.get("data", []))
        if len(sources) != len(file_uris):
            raise ValueError(
                f"获取到的下载链接数量 ({len(sources)}) 与文件数量 ({len(file_uris)}) 不匹配，"
                f"可能导致某些文件无法下载"
            )

        # 构建下载任务
        download_tasks = []
        uri_to_source = {item.get("file_url"): item.get("link") for item in sources}

        for file_uri in file_uris:
            download_link = uri_to_source.get(file_uri)
            if not download_link:
                raise ValueError(f"文件 {file_uri} 没有对应的下载链接，无法下载")

            # 计算本地路径：保持原始目录结构
            # 例如：dataweave://vBa0afA@share/Docs/report.pdf -> data/user_id/Docs/report.pdf
            file_uri = urllib.parse.unquote(file_uri)
            relative_path = file_uri.replace(base_uri, "").lstrip("/")
            local_path = output_dir / relative_path
            download_tasks.append((file_uri, download_link, local_path))

        # 使用 Semaphore 限制并发数
        semaphore = asyncio.Semaphore(max_concurrent)
        results = {}
        
        # 创建进度条
        # 在GUI模式下禁用tqdm（检查stdout是否可用）
        try:
            # 尝试检查stdout是否可用
            if sys.stdout is None or not hasattr(sys.stdout, 'write'):
                disable_tqdm = True
            else:
                # 尝试写入测试
                try:
                    sys.stdout.write('')
                    disable_tqdm = False
                except (AttributeError, OSError):
                    disable_tqdm = True
        except:
            disable_tqdm = True
        
        total_tasks = len(download_tasks)
        if disable_tqdm:
            # 创建一个假的进度条对象，有update和close方法
            class FakeTqdm:
                def update(self, n=1): pass
                def close(self): pass
            pbar = FakeTqdm()
        else:
            pbar = tqdm(total=total_tasks, desc="下载进度", unit="文件")

        # 记录文件路径
        record_file = Path(os.path.join(os.path.dirname(output_dir), "record.txt"))
        
        async def download_with_semaphore(session: aiohttp.ClientSession, file_uri: str,
                                          download_link: str, local_path: Path):
            """带 Semaphore 限流的下载包装函数"""
            async with semaphore:
                result = await self.download_file(session, file_uri, download_link, local_path)
                pbar.update(1)
                
                # 异步写入记录文件，避免阻塞
                decoded_uri = urllib.parse.unquote(file_uri)
                success, error_msg = result
                status = "success" if success else "failed"
                async with aiofiles.open(record_file, 'a', encoding='utf-8') as f:
                    await f.write(f"{decoded_uri},{status}\n")
                
                return result

        # 并发下载
        # 设置超时：连接超时30秒，总超时2小时（大文件下载需要更长时间）
        # 增加连接池大小以提高并发性能
        # 禁用SSL验证（因为下载链接使用自签名证书）
        timeout = aiohttp.ClientTimeout(total=7200, connect=30)
        connector = aiohttp.TCPConnector(limit=100, limit_per_host=20, ssl=False)  # 禁用SSL验证
        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            tasks = [
                download_with_semaphore(session, file_uri, download_link, local_path)
                for file_uri, download_link, local_path in download_tasks
            ]
            download_results = await asyncio.gather(*tasks, return_exceptions=False)

            for (file_uri, _, local_path), result in zip(download_tasks, download_results):
                # 结果格式：(success, error_msg, local_path)
                success, error_msg = result
                results[file_uri] = (success, error_msg, local_path)
        
        pbar.close()

        return results

    def download_share_data(self, share_link, output_dir, excel_data, ysbm):
        """
        下载分享数据到本地缓存
        
        Args:
            share_link: Dataweave 分享链接
            output_dir: 输出目录
            
        Returns:
            (是否成功, 错误信息)
        """
        # 提取分享 ID
        share_id = self.extract_share_id(share_link)
        if not share_id:
            return False, "无法从分享链接中提取分享 ID"

        # 构建 URI
        base_uri = self.build_dataweave_uri(share_id)

        # 验证路径是否存在
        is_valid, error_msg = self.validate_path_exists(base_uri)
        if not is_valid:
            return False, error_msg
        # 获取所有文件列表
        logger.info(f"开始获取文件列表: {urllib.parse.unquote(base_uri)}")
        all_files = self.get_file_list(base_uri)
        
        # all_files = all_files[:2]
        if not all_files:
            return False, "分享路径中没有文件"
        logger.info(f"找到 {len(all_files)} 个文件")

        # 获取文件 URI 列表
        file_uris = [file_info.get("path") for file_info in all_files if file_info.get("type") == 0]

        # 筛选文件：只保留文件名和上一级目录都匹配的文件
        # 构建文件名和上一级目录的映射（从完整路径列）
        
        # 验证 Excel 中必要的列是否存在
        if 'archive_name' not in excel_data.columns:
            raise ValueError("Excel 文件中缺少 'archive_name' 列")
        if 'index_id' not in excel_data.columns:
            raise ValueError("Excel 文件中缺少 'index_id' 列")
        if 'file_size_bytes' not in excel_data.columns:
            raise ValueError("Excel 文件中缺少 'file_size_bytes' 列")
        
        path_col = None
        for col_name in ['full_path']:
            if col_name in excel_data.columns:
                path_col = col_name
                break
        
        if not path_col:
            raise ValueError("Excel 文件中缺少路径列（'完整路径'、'full_path'、'路径'、'path' 或 'file_path'）")
        
        # 构建映射：文件名 -> 上一级目录集合
        name_to_parent = {}
        # 构建映射：文件名+上一级目录 -> Excel index 列表（包含 index_id 和 size）
        name_parent_to_index = {}
        
        if path_col:
            for idx, row in excel_data.iterrows():
                # 验证必要字段
                if pd is not None:
                    if pd.isna(row['archive_name']):
                        raise ValueError(f"Excel 第 {idx} 行的 'archive_name' 为空")
                    if pd.isna(row['index_id']):
                        raise ValueError(f"Excel 第 {idx} 行的 'index_id' 为空")
                    if pd.isna(row['file_size_bytes']):
                        raise ValueError(f"Excel 第 {idx} 行的 'file_size_bytes' 为空")
                    if pd.isna(row[path_col]):
                        raise ValueError(f"Excel 第 {idx} 行的 '{path_col}' 为空")
                else:
                    # 如果没有 pandas，使用简单的 None 检查
                    if row['archive_name'] is None or str(row['archive_name']).strip() == '':
                        raise ValueError(f"Excel 第 {idx} 行的 'archive_name' 为空")
                    if row['index_id'] is None:
                        raise ValueError(f"Excel 第 {idx} 行的 'index_id' 为空")
                    if row['file_size_bytes'] is None:
                        raise ValueError(f"Excel 第 {idx} 行的 'file_size_bytes' 为空")
                    if row[path_col] is None or str(row[path_col]).strip() == '':
                        raise ValueError(f"Excel 第 {idx} 行的 '{path_col}' 为空")
                
                file_name = str(row['archive_name']).strip()
                full_path = str(row[path_col]).strip()
                index_id = int(row['index_id'])
                file_size = int(row['file_size_bytes'])
                
                if not file_name:
                    raise ValueError(f"Excel 第 {idx} 行的 'archive_name' 为空字符串")
                if not full_path:
                    raise ValueError(f"Excel 第 {idx} 行的 '{path_col}' 为空字符串")
                
                # 提取上一级目录
                parent_dir = os.path.basename(os.path.dirname(full_path))
                if file_name not in name_to_parent:
                    name_to_parent[file_name] = set()
                name_to_parent[file_name].add(parent_dir)
                
                # 建立文件名+上一级目录到 Excel index_id 和 size 的映射
                key = (file_name, parent_dir)
                if key not in name_parent_to_index:
                    name_parent_to_index[key] = []
                name_parent_to_index[key].append({
                    'index_id': index_id,
                    'size': file_size
                })
        else:
            # 如果没有找到完整路径列，只按文件名筛选
            for idx, name in enumerate(ysbm):
                name_to_parent[name] = None
                key = (name, None)
                if key not in name_parent_to_index:
                    name_parent_to_index[key] = []
                name_parent_to_index[key].append({
                    'index_id': int(excel_data.iloc[idx]['index_id']),
                    'size': int(excel_data.iloc[idx]['file_size_bytes'])
                })
        
        filtered_file_uris = []
        for file_uri in file_uris:
            # URL 解码文件 URI
            decoded_uri = urllib.parse.unquote(file_uri)
            # 提取文件名和上一级目录（使用与 Excel 相同的提取方式）
            file_name = os.path.basename(decoded_uri)
            parent_dir = os.path.basename(os.path.dirname(decoded_uri))
            
            # 验证文件名不为空
            if not file_name:
                raise ValueError(f"文件 URI 无法提取文件名: {file_uri}")
            
            # 检查文件名是否在筛选列表中
            if file_name in name_to_parent:
                # 如果 name_to_parent[file_name] 是 None，说明没有完整路径列，只匹配文件名
                # 如果是集合，需要检查上一级目录是否匹配
                if name_to_parent[file_name] is None or parent_dir in name_to_parent[file_name]:
                    filtered_file_uris.append(file_uri)
        
        file_uris = filtered_file_uris
        logger.info(f"筛选后剩余 {len(file_uris)} 个文件（共 {len(all_files)} 个文件）")
        print(f"筛选后剩余 {len(file_uris)} 个文件")
        if not file_uris:
            return False, "没有找到可下载的文件"

        # 使用协程下载文件
        logger.info(f"开始下载 {len(file_uris)} 个文件")
        # 没有运行中的事件循环，可以直接使用 asyncio.run()
        results = asyncio.run(self.download_files_async(file_uris, output_dir, base_uri))

        # 统计下载结果并保存成功记录到 JSON
        success_records = {}
        success_count = 0
        failed_count = 0
        
        for file_uri, result in results.items():
            if len(result) == 3:
                success, error_msg, local_path = result
            else:
                # 兼容旧格式
                success, error_msg = result
                local_path = None
            
            if success:
                success_count += 1
                # file_uri 在构建下载任务时已经解码，直接使用
                # 将本地路径转换为字符串（使用正斜杠，跨平台兼容）
                local_path_str = str(local_path).replace('\\', '/') if local_path else None
                
                # 查找对应的 Excel index
                # file_uri 在构建下载任务时已经解码（第278行），所以这里直接使用
                file_name = os.path.basename(file_uri)
                parent_dir = os.path.basename(os.path.dirname(file_uri))
                
                # 验证提取的文件名和目录不为空
                if not file_name:
                    raise ValueError(f"无法从 file_uri 提取文件名: {file_uri}")
                if not parent_dir:
                    raise ValueError(f"无法从 file_uri 提取上一级目录: {file_uri}")
                
                # 获取实际文件大小
                actual_size = None
                if local_path and local_path.exists():
                    actual_size = local_path.stat().st_size
                
                # 查找对应的 Excel index_id（根据文件大小匹配）
                excel_index = None
                expected_size = None
                matches = None
                
                # 尝试匹配：只匹配文件名+目录，不尝试仅文件名（避免错误关联）
                if (file_name, parent_dir) in name_parent_to_index:
                    matches = name_parent_to_index[(file_name, parent_dir)]
                else:
                    matches = None
                
                if not matches:
                    # 如果找不到匹配，直接报错
                    available_keys = list(name_parent_to_index.keys())
                    similar_keys = [k for k in available_keys if k[0] == file_name]
                    raise ValueError(
                        f"文件 {file_name} 在目录 '{parent_dir}' 下找不到匹配的 Excel 记录。\n"
                        f"  文件 URI: {file_uri}\n"
                        f"  同名的其他目录匹配: {similar_keys[:5] if similar_keys else '无'}\n"
                        f"  总共有 {len(available_keys)} 个可用的匹配键"
                    )
                
                if matches:
                    if len(matches) > 1:
                        # 多个匹配，直接报错
                        matched_indices = [m['index_id'] for m in matches]
                        matched_sizes = [m['size'] for m in matches]
                        raise ValueError(
                            f"文件 {file_name} 在目录 '{parent_dir}' 下有 {len(matches)} 个匹配的 Excel 记录: "
                            f"index_ids={matched_indices}, sizes={matched_sizes}"
                        )
                    
                    # 只有一个匹配
                    excel_index = matches[0]['index_id']
                    expected_size = matches[0]['size']
                    
                    # 验证文件是否存在
                    if actual_size is None:
                        raise ValueError(
                            f"文件 {file_name} 下载后不存在或无法读取大小: "
                            f"local_path={local_path}, index_id={excel_index}"
                        )
                    
                    # 验证文件大小是否匹配
                    if actual_size != expected_size:
                        raise ValueError(
                            f"文件 {file_name} 的大小不匹配: "
                            f"Excel 中的大小={expected_size} bytes, 实际大小={actual_size} bytes, "
                            f"差异={abs(actual_size - expected_size)} bytes, index_id={excel_index}"
                        )
                
                # 文件大小验证已在上面完成，这里只设置 size_match 标志
                size_match = None
                if actual_size is not None and expected_size is not None:
                    size_match = (actual_size == expected_size)
                    if size_match:
                        print(f"文件大小匹配: {file_name} ({actual_size} bytes)")
                
                # 保存记录：包含 file_uri, local_path, excel_index 和大小信息
                # 此时 excel_index 和 expected_size 一定不为 None（因为找不到匹配会报错）
                if excel_index is None or expected_size is None:
                    raise ValueError(
                        f"文件 {file_name} 关联失败: excel_index={excel_index}, expected_size={expected_size}"
                    )
                
                success_records[file_uri] = {
                    "local_path": local_path_str,
                    "excel_index": excel_index,
                    "expected_size_bytes": expected_size,
                    "actual_size_bytes": actual_size,
                    "size_match": size_match
                }
            else:
                failed_count += 1

        if failed_count > 0:
            failed_files = [uri for uri, result in results.items() 
                           if (len(result) == 3 and not result[0]) or (len(result) == 2 and not result[0])]
            logger.warning(f"有 {failed_count} 个文件下载失败: {failed_files[:5]}...")  # 只显示前5个

        if success_count == 0:
            return False, "所有文件下载失败"

        # 保存成功的下载记录到 JSON 文件
        success_json_file = Path(os.path.join(os.path.dirname(output_dir), "success_dld.json"))
        try:
            with open(success_json_file, 'w', encoding='utf-8') as f:
                json.dump(success_records, f, ensure_ascii=False, indent=2)
            logger.info(f"成功下载记录已保存到: {success_json_file}")
        except Exception as e:
            logger.error(f"保存成功下载记录失败: {e}")

        logger.info(f"下载完成: 成功 {success_count}/{len(file_uris)}, 缓存目录: {output_dir}")

        return True, None, success_json_file

    def upload_file(self, target_uri: str, file_path: str,
                    metadata: Optional[Dict[str, Any]] = None,
                    overwrite: bool = True) -> Tuple[bool, Optional[str]]:
        """
        上传单个文件到 dataweave 指定路径
        
        Args:
            target_uri: 目标路径（不含协议），如 /Docs/report.pdf
            file_path: 本地文件路径
            metadata: 元数据字典，键会自动加 dataweave: 前缀
            overwrite: 是否覆盖已存在的文件，默认 True
            
        Returns:
            (是否成功, 错误信息)
        """
        if not file_path:
            return False, "必须提供 file_path"

        try:
            # 确保 target_uri 以 / 开头
            if not target_uri.startswith("/"):
                target_uri = "/" + target_uri

            # 验证文件是否存在
            local_path = Path(file_path)
            if not local_path.exists():
                return False, f"本地文件不存在: {file_path}"
            if not local_path.is_file():
                return False, f"路径不是文件: {file_path}"

            # 调用 SDK 上传文件
            success = self.client.upload_file(
                target_uri=target_uri,
                file_path=file_path,
                metadata=metadata,
                overwrite=overwrite
            )

            if success:
                logger.info(f"文件上传成功: {target_uri}")
                return True, None
            else:
                error_msg = f"文件上传失败: {target_uri}"
                logger.error(error_msg)
                return False, error_msg

        except Exception as e:
            error_msg = f"上传文件时发生异常 {target_uri}: {str(e)}"
            logger.error(error_msg)
            return False, error_msg

    def upload_bytes(self, target_uri: str, file_data: bytes,
                     metadata: Optional[Dict[str, Any]] = None,
                     overwrite: bool = True) -> Tuple[bool, Optional[str]]:
        """
        将字节数据上传到 dataweave 指定路径
        
        Args:
            target_uri: 目标路径（不含协议），如 /Docs/report.txt
            file_data: 字节数据
            metadata: 元数据字典，键会自动加 dataweave: 前缀
            overwrite: 是否覆盖已存在的文件，默认 True
            
        Returns:
            (是否成功, 错误信息)
        """
        if not isinstance(file_data, bytes):
            return False, "file_data 必须是 bytes 类型"

        try:
            # 确保 target_uri 以 / 开头
            if not target_uri.startswith("/"):
                target_uri = "/" + target_uri

            # 调用 SDK 上传字节数据
            success = self.client.upload_file(
                target_uri=target_uri,
                file_data=file_data,
                metadata=metadata,
                overwrite=overwrite
            )

            if success:
                logger.info(f"字节数据上传成功: {target_uri}")
                return True, None
            else:
                error_msg = f"字节数据上传失败: {target_uri}"
                logger.error(error_msg)
                return False, error_msg

        except Exception as e:
            error_msg = f"上传字节数据时发生异常 {target_uri}: {str(e)}"
            logger.error(error_msg)
            return False, error_msg

    async def upload_file_async(self, target_uri: str, file_path: str,
                                metadata: Optional[Dict[str, Any]] = None,
                                overwrite: bool = True) -> Tuple[bool, Optional[str]]:
        """
        异步上传单个文件（在线程池中执行同步上传）
        
        Args:
            target_uri: 目标路径（不含协议）
            file_path: 本地文件路径
            metadata: 元数据字典
            overwrite: 是否覆盖已存在的文件，默认 True
            
        Returns:
            (是否成功, 错误信息)
        """
        # 使用 run_in_executor 在线程池中执行同步上传
        return await asyncio.get_running_loop().run_in_executor(
            None,
            self.upload_file, target_uri, file_path, metadata, overwrite
        )

    async def upload_directory_async(self, local_dir: str, target_dir: str,
                                     max_concurrent: int = 10,
                                     metadata: Optional[Dict[str, Any]] = None,
                                     overwrite: bool = True) -> Dict[str, Tuple[bool, Optional[str]]]:
        """
        并发上传本地目录的所有文件到 dataweave 指定目录
        
        Args:
            local_dir: 本地目录路径
            target_dir: 目标目录路径（不含协议），如 /Docs/reports
            max_concurrent: 最大并发上传数，默认 10
            metadata: 元数据字典，会应用到所有文件
            overwrite: 是否覆盖已存在的文件，默认 True
            
        Returns:
            字典，键为文件相对路径，值为 (是否成功, 错误信息)
        """
        local_path = Path(local_dir)
        if not local_path.exists():
            raise ValueError(f"本地目录不存在: {local_dir}")
        if not local_path.is_dir():
            raise ValueError(f"路径不是目录: {local_dir}")

        # 确保 target_dir 以 / 开头，不以 / 结尾
        if not target_dir.startswith("/"):
            target_dir = "/" + target_dir
        target_dir = target_dir.rstrip("/")

        # 收集所有文件
        all_files = []
        for file_path in local_path.rglob("*"):
            if file_path.is_file():
                # 计算相对路径
                relative_path = file_path.relative_to(local_path)
                # 构建目标 URI
                target_uri = f"{target_dir}/{str(relative_path).replace(os.sep, '/')}"
                all_files.append((target_uri, str(file_path)))

        if not all_files:
            logger.warning(f"目录中没有找到文件: {local_dir}")
            return {}

        logger.info(f"找到 {len(all_files)} 个文件，开始并发上传到 {target_dir}")

        # 使用 Semaphore 限制并发数
        semaphore = asyncio.Semaphore(max_concurrent)
        results = {}

        async def upload_with_semaphore(target_uri: str, file_path: str):
            """带 Semaphore 限流的上传包装函数"""
            async with semaphore:
                try:
                    return await self.upload_file_async(
                        target_uri=target_uri,
                        file_path=file_path,
                        metadata=metadata,
                        overwrite=overwrite
                    )
                except Exception as e:
                    return False, str(e)

        # 并发上传
        tasks = [
            upload_with_semaphore(target_uri, file_path)
            for target_uri, file_path in all_files
        ]
        upload_results = await asyncio.gather(*tasks, return_exceptions=True)

        for (target_uri, _), result in zip(all_files, upload_results):
            if isinstance(result, Exception):
                results[target_uri] = (False, str(result))
            else:
                results[target_uri] = result

        # 统计结果
        success_count = sum(1 for success, _ in results.values() if success)
        failed_count = len(results) - success_count

        if failed_count > 0:
            failed_files = [uri for uri, (success, _) in results.items() if not success]
            logger.warning(f"有 {failed_count} 个文件上传失败: {failed_files[:5]}...")

        logger.info(f"上传完成: 成功 {success_count}/{len(all_files)}")

        return results

    def upload_directory(self, local_dir: str, target_dir: str,
                         max_concurrent: int = 10,
                         metadata: Optional[Dict[str, Any]] = None,
                         overwrite: bool = True) -> Tuple[bool, Optional[str], Dict[str, Tuple[bool, Optional[str]]]]:
        """
        上传本地目录的所有文件到 dataweave 指定目录（支持并发上传）
        
        Args:
            local_dir: 本地目录路径
            target_dir: 目标目录路径（不含协议），如 /Docs/reports
            max_concurrent: 最大并发上传数，默认 10
            metadata: 元数据字典，会应用到所有文件
            overwrite: 是否覆盖已存在的文件，默认 True
            
        Returns:
            (整体是否成功, 错误信息, 详细结果字典)
        """
        try:
            # 检查是否有运行中的事件循环
            try:
                asyncio.get_running_loop()
                # 如果有运行中的事件循环，提示使用异步版本
                error_msg = "检测到运行中的事件循环，请使用 upload_directory_async 方法"
                logger.error(error_msg)
                return False, error_msg, {}
            except RuntimeError:
                # 没有运行中的事件循环，可以直接使用 asyncio.run()
                pass

            # 执行异步上传
            results = asyncio.run(
                self.upload_directory_async(local_dir, target_dir, max_concurrent, metadata, overwrite)
            )

            # 判断整体是否成功
            success_count = sum(1 for success, _ in results.values() if success)
            total_count = len(results)

            if success_count == 0:
                return False, "所有文件上传失败", results
            elif success_count < total_count:
                return False, f"部分文件上传失败 ({success_count}/{total_count})", results
            else:
                return True, None, results

        except Exception as e:
            error_msg = f"上传目录时发生异常: {str(e)}"
            logger.error(error_msg)
            return False, error_msg, {}


def file_to_list(file_path):
    """读取文件内容为列表"""
    try:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        with open(file_path, 'r', encoding='utf-8') as file:
            lines = file.readlines()
            # 过滤空行和空白行
            lines = [line.strip() for line in lines if line.strip()]
            if not lines:
                raise ValueError(f"文件为空或只包含空行: {file_path}")
            return lines
    except UnicodeDecodeError:
        # 尝试其他编码
        try:
            with open(file_path, 'r', encoding='gbk') as file:
                lines = file.readlines()
                lines = [line.strip() for line in lines if line.strip()]
                if not lines:
                    raise ValueError(f"文件为空或只包含空行: {file_path}")
                return lines
        except Exception as e:
            raise ValueError(f"无法读取文件 {file_path}: {str(e)}")
    except Exception as e:
        raise ValueError(f"读取文件失败 {file_path}: {str(e)}")


def download_from_file(file_path, save_path):
    """从文件下载数据"""
    try:
        save_path = os.path.join(save_path, "source")
        
        # 获取脚本所在目录，用于定位Excel文件
        script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        excel_path = os.path.join(script_dir, "taotal_total_with_content.xlsx")
        
        # 检查Excel文件是否存在
        if not os.path.exists(excel_path):
            raise FileNotFoundError(f"Excel文件不存在: {excel_path}")
        
        # 读取Excel文件
        try:
            excel_data = pd.read_excel(excel_path)
        except Exception as e:
            raise ValueError(f"读取Excel文件失败 {excel_path}: {str(e)}")
        
        # 验证必要的列
        required_columns = ['index_id', 'archive_name']
        missing_columns = [col for col in required_columns if col not in excel_data.columns]
        if missing_columns:
            raise ValueError(f"Excel文件缺少必要的列: {missing_columns}")
        
        # 转换index_id为整数
        try:
            excel_data['index_id'] = excel_data['index_id'].astype(int)
        except Exception as e:
            raise ValueError(f"Excel文件中的index_id列格式错误: {str(e)}")
        
        # 读取处理文件列表
        try:
            will_deal_list = file_to_list(file_path)
            will_deal_list = [int(_.strip()) for _ in will_deal_list if _.strip()]
        except ValueError as e:
            raise ValueError(f"处理文件格式错误: {str(e)}")
        except Exception as e:
            raise ValueError(f"读取处理文件失败: {str(e)}")
        
        if not will_deal_list:
            raise ValueError("处理文件列表为空")
        
        # 筛选Excel数据
        excel_data = excel_data[excel_data['index_id'].isin(will_deal_list)]
        
        if excel_data.empty:
            raise ValueError(f"在Excel中未找到匹配的index_id: {will_deal_list}")
        
        ysbm = excel_data['archive_name'].values
        ysbm = list(ysbm)
        ysbm.sort()
        
        # 创建下载客户端并下载
        try:
            dataweave_client = DataweaveDownloader(email="16692865329@reredata.com", password="16692865329", verbose=False)
            res = dataweave_client.download_share_data("https://dataweave.enableai.cn/s/EKedrCR", save_path, excel_data, ysbm)
            
            if not res or len(res) < 3:
                raise ValueError("下载函数返回结果格式错误")
            
            if not res[0]:  # res[0]是成功标志
                error_msg = res[1] if len(res) > 1 else "未知错误"
                raise RuntimeError(f"下载失败: {error_msg}")
            
            return res[2]  # 返回JSON文件路径
            
        except Exception as e:
            raise RuntimeError(f"下载过程出错: {str(e)}")
            
    except Exception as e:
        # 重新抛出异常，让上层处理
        raise



if __name__ == "__main__":
    pass
    # download_from_file("aa.txt", r"D:\ue_data\pipeline_test3")