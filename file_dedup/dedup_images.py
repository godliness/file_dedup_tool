import argparse
import os
import sqlite3
import time
import shutil
import logging
import logging.handlers
import signal
import warnings
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import List, Tuple, Optional

try:
    from PIL import Image
except Exception:
    Image = None

logger = logging.getLogger("dedup")
STOP_EVENT = threading.Event()
RUN_TS: Optional[str] = None


def connect_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS datasets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            created_at INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dataset_id INTEGER NOT NULL,
            path TEXT NOT NULL,
            hash TEXT NOT NULL,
            size INTEGER,
            modified_at INTEGER,
            execution_id TEXT,
            UNIQUE(dataset_id, path),
            FOREIGN KEY(dataset_id) REFERENCES datasets(id) ON DELETE CASCADE
        )
        """
    )
    # Attempt to add execution_id column if it doesn't exist (for migration)
    try:
        conn.execute("ALTER TABLE images ADD COLUMN execution_id TEXT")
    except Exception:
        pass

    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_images_dataset_hash ON images(dataset_id, hash)
        """
    )
    
    # Attempt to add hash_size column to datasets if not exists
    try:
        conn.execute("ALTER TABLE datasets ADD COLUMN hash_size INTEGER")
    except Exception:
        pass
    
    # New tables for Undo
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS executions (
            id TEXT PRIMARY KEY,
            dataset_id INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            FOREIGN KEY(dataset_id) REFERENCES datasets(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS file_moves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL,
            src_path TEXT NOT NULL,
            dst_path TEXT NOT NULL,
            move_type TEXT NOT NULL,
            FOREIGN KEY(execution_id) REFERENCES executions(id) ON DELETE CASCADE
        )
        """
    )
    
    conn.commit()
    logger.debug("数据库结构已确保")


def get_or_create_dataset(conn: sqlite3.Connection, name: str, hash_size: Optional[int] = None) -> int:
    cur = conn.execute("SELECT id, hash_size FROM datasets WHERE name = ?", (name,))
    row = cur.fetchone()
    if row:
        did, stored_size = row
        if hash_size is not None:
            if stored_size is not None:
                if stored_size != hash_size:
                    raise ValueError(f"数据集 '{name}' 已绑定 Hash Size = {stored_size}，当前请求为 {hash_size}。不允许混合使用不同 Hash Size。")
            else:
                # First time binding hash size to an existing dataset (migration scenario)
                conn.execute("UPDATE datasets SET hash_size = ? WHERE id = ?", (hash_size, did))
                conn.commit()
                logger.info(f"更新数据集 '{name}' 绑定 Hash Size = {hash_size}")
                stored_size = hash_size
        
        logger.info(f"使用已存在数据集: {name} (Hash Size: {stored_size})")
        return did
    
    ts = int(time.time())
    conn.execute("INSERT INTO datasets(name, created_at, hash_size) VALUES(?, ?, ?)", (name, ts, hash_size))
    conn.commit()
    did = conn.execute("SELECT id FROM datasets WHERE name = ?", (name,)).fetchone()[0]
    logger.info(f"创建数据集: {name} (Hash Size: {hash_size})")
    return did


def is_image_file(path: str) -> bool:
    base = os.path.basename(path)
    if base.startswith("._"):
        return False
    bl = base.lower()
    if bl in {"thumbs.db", "desktop.ini", ".ds_store"}:
        return False
    ext = os.path.splitext(path)[1].lower()
    return ext in {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".webp"}


import gc  # 显式导入gc模块

def compute_dhash(image_path: str, hash_size: int = 8) -> Optional[int]:
    try:
        # 使用上下文管理器确保尽早释放
        with Image.open(image_path) as img:
            # 1. Resize (LANCZOS for better quality downsampling)
            # Use a slightly larger intermediate size if needed, but here direct resize is fine for hash
            img = img.resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
            
            # 2. Grayscale
            img = img.convert("L")
            
            pixels = list(img.getdata())
        
        # Image对象在此处已关闭并可被回收
        
        diff = []
        for row in range(hash_size):
            for col in range(hash_size):
                pixel_left = pixels[row * (hash_size + 1) + col]
                pixel_right = pixels[row * (hash_size + 1) + col + 1]
                diff.append(pixel_left > pixel_right)
        
        decimal_value = 0
        for index, value in enumerate(diff):
            if value:
                decimal_value += 2**index
                
        return decimal_value
    except Exception:
        # logger.warning(f"无法计算哈希: {image_path} - {e}")
        return None



def list_image_files(root: str) -> List[str]:
    items = []
    for base, _, files in os.walk(root):
        for f in files:
            p = os.path.join(base, f)
            if is_image_file(p):
                logger.debug(f"图片文件: {p}")
                items.append(p)
            else:
                logger.debug(f"非图片文件，已跳过: {p}")
    return sorted(items)


def insert_image(conn: sqlite3.Connection, dataset_id: int, path: str, hash_val: int) -> None:
    try:
        stat = os.stat(path)
        conn.execute(
            "INSERT OR IGNORE INTO images(dataset_id, path, hash, size, modified_at) VALUES(?, ?, ?, ?, ?)",
            (dataset_id, path, format(hash_val, "x"), stat.st_size, int(stat.st_mtime)),
        )
    except Exception:
        conn.execute(
            "INSERT OR IGNORE INTO images(dataset_id, path, hash) VALUES(?, ?, ?)",
            (dataset_id, path, format(hash_val, "x")),
        )
    logger.debug(f"登记唯一图片: {path}")


def delete_image_record(conn: sqlite3.Connection, dataset_id: int, path: str) -> None:
    conn.execute("DELETE FROM images WHERE dataset_id = ? AND path = ?", (dataset_id, path))
    conn.commit()


def fetch_existing_hashes(conn: sqlite3.Connection, dataset_id: int) -> List[Tuple[str, int]]:
    cur = conn.execute("SELECT path, hash FROM images WHERE dataset_id = ?", (dataset_id,))
    rows = []
    for row in cur.fetchall():
        p = row[0]
        hv_raw = row[1]
        if isinstance(hv_raw, int):
            hv = hv_raw
        else:
            try:
                hv = int(str(hv_raw), 16)
            except Exception:
                hv = None
        if hv is not None:
            rows.append((p, hv))
    return rows




def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _is_zero_size(path: str) -> bool:
    try:
        return os.path.getsize(path) == 0
    except Exception:
        return False


def move_duplicate(src_root: str, dup_root: str, file_path: str, dist: Optional[int] = None, base: Optional[str] = None) -> str:
    rel = os.path.relpath(file_path, src_root)
    dst = os.path.join(dup_root, rel)
    ensure_dir(os.path.dirname(dst))
    shutil.move(file_path, dst)
    if dist is not None:
        if base is not None:
            logger.info(f"剪切重复图片: {file_path} -> {dst} 距离={dist} 基准={base}")
        else:
            logger.info(f"剪切重复图片: {file_path} -> {dst} 距离={dist}")
        rep_logger = logging.getLogger("dedup.report")
        if rep_logger.handlers:
            try:
                rep_logger.info(f"基准={base or ''} 剪切源={file_path} 剪切目标={dst} 距离={dist}")
            except Exception:
                pass
    else:
        logger.info(f"剪切重复图片: {file_path} -> {dst}")
    return dst


def move_damaged(src_root: str, bad_root: str, file_path: str, reason: str) -> str:
    rel = os.path.relpath(file_path, src_root)
    dst = os.path.join(bad_root, rel)
    ensure_dir(os.path.dirname(dst))
    shutil.move(file_path, dst)
    logger.warning(f"剪切损坏图片: {file_path} -> {dst} 原因={reason}")
    dam_logger = logging.getLogger("dedup.damage")
    if dam_logger.handlers:
        try:
            dam_logger.info(f"源文件={file_path} 剪切目标={dst} 原因={reason}")
        except Exception:
            pass
    return dst




def remove_move_record(conn: sqlite3.Connection, dst_path: str) -> None:
    try:
        conn.execute("DELETE FROM file_moves WHERE dst_path = ?", (dst_path,))
        conn.commit()
    except Exception as e:
        logger.error(f"删除移动记录失败: {e}")


def undo_last_operation(conn: sqlite3.Connection) -> None:
    # 1. Find last execution
    try:
        cur = conn.execute("SELECT id, created_at FROM executions ORDER BY created_at DESC LIMIT 1")
        row = cur.fetchone()
        if not row:
            logger.warning("未找到可撤销的操作记录")
            return
        last_exec_id = row[0]
        logger.info(f"开始撤销最后一次操作: ID={last_exec_id}")
    except Exception as e:
        logger.error(f"查询操作记录失败: {e}")
        return

    # 2. Restore files from file_moves
    try:
        cur = conn.execute("SELECT src_path, dst_path FROM file_moves WHERE execution_id = ?", (last_exec_id,))
        moves = cur.fetchall()
        restored_count = 0
        for src, dst in moves:
            if os.path.exists(dst):
                try:
                    ensure_dir(os.path.dirname(src))
                    if os.path.exists(src):
                        logger.warning(f"原位置已有文件，跳过恢复: {src}")
                    else:
                        shutil.move(dst, src)
                        logger.info(f"已恢复文件: {dst} -> {src}")
                        restored_count += 1
                except Exception as e:
                    logger.error(f"恢复文件失败: {dst} -> {src} 错误: {e}")
            else:
                logger.warning(f"备份文件不存在，无法恢复: {dst}")
    except Exception as e:
        logger.error(f"查询移动记录失败: {e}")

    # 3. Delete inserted images
    try:
        cur = conn.execute("DELETE FROM images WHERE execution_id = ?", (last_exec_id,))
        deleted_count = cur.rowcount
        logger.info(f"已从数据库清理 {deleted_count} 条新增记录")
    except Exception as e:
        logger.error(f"清理数据库记录失败: {e}")

    # 4. Cleanup execution record and file_moves
    try:
        conn.execute("DELETE FROM file_moves WHERE execution_id = ?", (last_exec_id,))
        conn.execute("DELETE FROM executions WHERE id = ?", (last_exec_id,))
        conn.commit()
    except Exception as e:
        logger.error(f"清理操作日志失败: {e}")
    
    logger.info(f"撤销完成: 恢复文件 {restored_count} 个，清理记录 {deleted_count} 条")


def dedupe_dataset(conn: sqlite3.Connection, dataset_name: str, src_root: str, threshold: int, hash_size: int, workers: Optional[int] = None) -> Tuple[int, int, List[Tuple[str, str, int]]]:
    dataset_id = get_or_create_dataset(conn, dataset_name, hash_size)
    ensure_schema(conn)
    if workers is None:
        workers = os.cpu_count() or 1
    logger.info(f"开始去重 数据集={dataset_name} 目录={src_root} 阈值={threshold} 尺寸={hash_size} 并发={workers}")
    files = list_image_files(src_root)
    logger.info(f"发现图片文件: {len(files)}")
    existing_data = fetch_existing_hashes(conn, dataset_id)
    existing_paths = {p for p, _ in existing_data}
    existing_paths_list = [p for p, _ in existing_data]
    existing_hashes = [h for _, h in existing_data]
    dup_root = src_root.rstrip("\\/") + "_重复"
    bad_root = src_root.rstrip("\\/") + "_损坏"
    ensure_dir(dup_root)
    ensure_dir(bad_root)
    rep_logger = logging.getLogger("dedup.report")
    dam_logger = logging.getLogger("dedup.damage")
    dup_report_path = os.path.join(dup_root, f"重复报告_{RUN_TS}.txt")
    bad_report_path = os.path.join(bad_root, f"损坏报告_{RUN_TS}.txt")
    

    
    # Record Execution
    try:
        conn.execute("INSERT INTO executions(id, dataset_id, created_at) VALUES(?, ?, ?)", (RUN_TS, dataset_id, int(time.time())))
        conn.commit()
    except Exception as e:
        logger.warning(f"记录执行批次失败: {e}")

    rep_handler_added = False
    dam_handler_added = False
    
    # Initialize Report Logger early
    if not rep_handler_added:
        fh1 = logging.FileHandler(dup_report_path, mode="a", encoding="utf-8")
        fh1.setLevel(logging.INFO)
        fh1.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        rep_logger.addHandler(fh1)
        rep_logger.propagate = False
        rep_logger.info(f"数据集={dataset_name} 扫描目录={src_root} 阈值={threshold} dhash尺寸={hash_size} 总文件数={len(files)}")
        rep_handler_added = True

    inserted = 0
    moved = 0
    damaged = 0
    details: List[Tuple[str, str, int]] = []
    to_process = [f for f in files if f not in existing_paths]
    total_files = len(files)
    processed = total_files - len(to_process)
    step = max(1, total_files // 100) if total_files > 0 else 1
    last_print = time.time()
    logger.info(f"处理进度: {processed}/{total_files} ({int(processed * 100 / total_files) if total_files else 100}%)")
    
    # Helper to insert and get ID
    def _insert_and_get_id(dataset_id, path, hash_val):
        try:
            stat = os.stat(path)
            cur = conn.execute(
                "INSERT INTO images(dataset_id, path, hash, size, modified_at, execution_id) VALUES(?, ?, ?, ?, ?, ?)",
                (dataset_id, path, format(hash_val, "x"), stat.st_size, int(stat.st_mtime), RUN_TS),
            )
            return cur.lastrowid
        except sqlite3.IntegrityError:
             # Already exists (should be rare given logic)
            return None
        except Exception:
            try:
                cur = conn.execute(
                    "INSERT INTO images(dataset_id, path, hash, execution_id) VALUES(?, ?, ?, ?)",
                    (dataset_id, path, format(hash_val, "x"), RUN_TS),
                )
                return cur.lastrowid
            except Exception:
                return None

    if to_process:
        zero_files: List[str] = []
        to_hash: List[str] = []
        
        # Check stop before starting expensive operations
        if STOP_EVENT.is_set():
            logger.info("任务启动前检测到停止信号，已取消")
            return inserted, moved, details

        # --- [多线程并行区域] ---
        # 并行检查文件大小 (IO操作)
        with ThreadPoolExecutor(max_workers=workers) as cex:
            flags = list(cex.map(_is_zero_size, to_process))
        for f, is_zero in zip(to_process, flags):
            if is_zero:
                zero_files.append(f)
            else:
                to_hash.append(f)
        
        if zero_files:
            if STOP_EVENT.is_set():
                logger.info("检测到中断，停止处理空文件")
            else:
                if not dam_handler_added:
                    fh2 = logging.FileHandler(bad_report_path, mode="a", encoding="utf-8")
                    fh2.setLevel(logging.INFO)
                    fh2.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
                    dam_logger.addHandler(fh2)
                    dam_logger.propagate = False
                    dam_logger.info(f"数据集={dataset_name} 扫描目录={src_root} 总文件数={len(files)}")
                    dam_handler_added = True
                with ThreadPoolExecutor(max_workers=workers) as mex:
                    results = list(mex.map(lambda p: (p, move_damaged(src_root, bad_root, p, "空文件")), zero_files))
                for f0, dst_bad0 in results:
                    if STOP_EVENT.is_set():
                         break
                    damaged += 1
                    processed += 1
                    # Log damage move to DB
                    try:
                        conn.execute("INSERT INTO file_moves(execution_id, src_path, dst_path, move_type) VALUES(?, ?, ?, ?)", (RUN_TS, f0, dst_bad0, "damaged"))
                    except Exception:
                        pass
                    dam_logger.info(f"[OP_LOG] {{'type': 'move', 'src': '{f0}', 'dst': '{dst_bad0}'}}")

                    if processed % step == 0 or processed == total_files or (time.time() - last_print) >= 5:
                        last_print = time.time()
                        logger.info(f"处理进度: {processed}/{total_files} ({int(processed * 100 / total_files)}%)")
                        if processed % 1000 == 0:
                            gc.collect()
        
        if to_hash and not STOP_EVENT.is_set():
            with ThreadPoolExecutor(max_workers=workers) as ex:
                # --- [多线程并行区域] ---
                # compute_dhash 函数在后台线程池中并行运行
                # 包含：图片读取(IO)、解码、缩放、灰度转换(CPU密集)
                # ex.map 保证返回结果的顺序与输入列表 to_hash 严格一致
                iterator = ex.map(lambda p: compute_dhash(p, hash_size), to_hash)
                
                bad_hash_files: List[str] = []
                
                # --- [主线程串行区域] ---
                # 主线程在此处阻塞，等待 iterator 按顺序吐出结果
                # 以下所有逻辑（比对、数据库写入、文件移动）均在主线程串行执行
                # 因此不需要锁，也没有并发竞争问题
                for f, hv in zip(to_hash, iterator):
                    if STOP_EVENT.is_set():
                        try:
                            ex.shutdown(wait=False, cancel_futures=True)
                        except Exception:
                            pass
                        logger.info("检测到中断，停止去重任务")
                        break
                    if hv is None:
                        bad_hash_files.append(f)
                        processed += 1
                        if processed % step == 0 or processed == total_files or (time.time() - last_print) >= 5:
                            last_print = time.time()
                            logger.info(f"处理进度: {processed}/{total_files} ({int(processed * 100 / total_files)}%)")
                        continue
                    best_dist = None
                    best_path = None
                    if existing_hashes:
                        for i, eh in enumerate(existing_hashes):
                            d = (hv ^ eh).bit_count()
                            if d <= threshold:
                                best_dist = d
                                best_path = existing_paths_list[i]
                                break
                            
                            if best_dist is None or d < best_dist:
                                best_dist = d
                                best_path = existing_paths_list[i]
                    is_dup = best_dist is not None and best_dist <= threshold
                    if is_dup:
                        dst = move_duplicate(src_root, dup_root, f, best_dist if best_dist is not None else -1, best_path)
                        moved += 1
                        details.append((f, dst, best_dist if best_dist is not None else -1))
                        # Log move to DB
                        try:
                            conn.execute("INSERT INTO file_moves(execution_id, src_path, dst_path, move_type) VALUES(?, ?, ?, ?)", (RUN_TS, f, dst, "duplicate"))
                        except Exception:
                            pass
                        # Log move to report
                        rep_logger.info(f"[OP_LOG] {{'type': 'move', 'src': '{f}', 'dst': '{dst}'}}")
                    else:
                        new_id = _insert_and_get_id(dataset_id, f, hv)
                        if new_id:
                            # Log insert to report
                            rep_logger.info(f"[OP_LOG] {{'type': 'insert', 'id': {new_id}}}")
                        existing_paths.add(f)
                        existing_hashes.append(hv)
                        existing_paths_list.append(f)
                        inserted += 1
                    processed += 1
                    if processed % step == 0 or processed == total_files or (time.time() - last_print) >= 5:
                        last_print = time.time()
                        logger.info(f"处理进度: {processed}/{total_files} ({int(processed * 100 / total_files)}%)")
                        try:
                            conn.commit()
                        except Exception:
                            pass
                if bad_hash_files:
                    if not dam_handler_added:
                        fh2 = logging.FileHandler(bad_report_path, mode="a", encoding="utf-8")
                        fh2.setLevel(logging.INFO)
                        fh2.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
                        dam_logger.addHandler(fh2)
                        dam_logger.propagate = False
                        dam_logger.info(f"数据集={dataset_name} 扫描目录={src_root} 总文件数={len(files)}")
                        dam_handler_added = True
                    with ThreadPoolExecutor(max_workers=workers) as mex2:
                        results2 = list(mex2.map(lambda p: (p, move_damaged(src_root, bad_root, p, "无法识别图片")), bad_hash_files))
                    for f2, dst_bad2 in results2:
                        damaged += 1
                        # Log damage move to DB
                        try:
                            conn.execute("INSERT INTO file_moves(execution_id, src_path, dst_path, move_type) VALUES(?, ?, ?, ?)", (RUN_TS, f2, dst_bad2, "damaged"))
                        except Exception:
                            pass
                        # Log damage move
                        dam_logger.info(f"[OP_LOG] {{'type': 'move', 'src': '{f2}', 'dst': '{dst_bad2}'}}")
                        
    conn.commit()
    
    if total_files:
        logger.info(f"处理进度: {total_files}/{total_files} (100%)")
    logger.info(f"去重完成 新增唯一={inserted} 剪切重复={moved} 损坏剪切={damaged}")
    if rep_handler_added:
        try:
            rep_logger.info(f"统计: 唯一文件数={inserted} 重复文件数={moved}")
        except Exception as e:
            logger.warning(f"重复报告记录失败: {e}")
    if dam_handler_added:
        try:
            dam_logger.info(f"统计: 损坏文件数={damaged}")
        except Exception as e:
            logger.warning(f"损坏报告记录失败: {e}")
    return inserted, moved, details


def cmd_create_dataset(conn: sqlite3.Connection, name: str) -> None:
    ensure_schema(conn)
    get_or_create_dataset(conn, name)
    logger.info(f"数据集已准备: {name}")


def delete_dataset(conn: sqlite3.Connection, name: str) -> Tuple[bool, int]:
    ensure_schema(conn)
    cur = conn.execute("SELECT id FROM datasets WHERE name = ?", (name,))
    row = cur.fetchone()
    if not row:
        logger.info(f"数据集不存在: {name}")
        return False, 0
    did = row[0]
    cnt = conn.execute("SELECT COUNT(*) FROM images WHERE dataset_id = ?", (did,)).fetchone()[0]
    conn.execute("DELETE FROM datasets WHERE id = ?", (did,))
    conn.commit()
    logger.info(f"已删除数据集: {name} 关联图片: {cnt}")
    return True, int(cnt)


def list_datasets(conn: sqlite3.Connection) -> List[Tuple[int, str, int, int]]:
    ensure_schema(conn)
    cur = conn.execute(
        """
        SELECT d.id, d.name, d.created_at, COUNT(i.id) as cnt
        FROM datasets d
        LEFT JOIN images i ON i.dataset_id = d.id
        GROUP BY d.id, d.name, d.created_at
        ORDER BY d.created_at ASC
        """
    )
    rows = cur.fetchall()
    return [(int(r[0]), str(r[1]), int(r[2]), int(r[3])) for r in rows]




def rename_dataset(conn: sqlite3.Connection, old: str, new: str) -> Tuple[bool, str]:
    ensure_schema(conn)
    if old == new:
        return False, "新旧名称相同"
    cur = conn.execute("SELECT id FROM datasets WHERE name = ?", (old,))
    row = cur.fetchone()
    if not row:
        return False, "原名称不存在"
    cur2 = conn.execute("SELECT id FROM datasets WHERE name = ?", (new,))
    row2 = cur2.fetchone()
    if row2:
        return False, "新名称已存在"
    conn.execute("UPDATE datasets SET name = ? WHERE name = ?", (new, old))
    conn.commit()
    logger.info(f"重命名数据集: {old} -> {new}")
    return True, "OK"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="图片去重脚本，SQLite存储，dhash阈值可配置")
    p.add_argument("--db", default="file_dedup.db", help="数据库文件路径")
    p.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"], help="日志级别")
    p.add_argument("--log-file", default="dedup.log", help="日志文件路径")
    p.add_argument("--allow-large", action="store_true", help="允许处理超大图片，关闭Pillow的像素限制")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-dataset", help="创建数据集")
    c.add_argument("--name", required=True, help="数据集名称")
    r = sub.add_parser("delete-dataset", help="删除数据集及其索引")
    r.add_argument("--name", required=True, help="数据集名称")
    l = sub.add_parser("list-datasets", help="列出数据集及图片数")
    rn = sub.add_parser("rename-dataset", help="修改数据集名称")
    rn.add_argument("--old", required=True, help="原数据集名称")
    rn.add_argument("--new", required=True, help="新数据集名称")
    d = sub.add_parser("dedupe", help="在数据集内对目录进行去重")
    d.add_argument("--dataset", required=True, help="数据集名称")
    d.add_argument("--path", required=True, help="需要去重的目录路径")
    d.add_argument("--threshold", type=int, default=80, help="dhash汉明距离阈值")
    d.add_argument("--hash-size", type=int, default=32, help="dhash尺寸")
    d.add_argument("--workers", type=int, help="并发线程数，不指定则为CPU×2")
    u = sub.add_parser("undo", help="撤销上一步去重操作 (基于数据库记录)")
    # u.add_argument("--undo-file", required=True, help="撤销依据文件（去重报告或损坏报告.txt）") # No longer needed
    return p


class DateSizeRotatingFileHandler(logging.handlers.RotatingFileHandler):
    def __init__(self, filename: str, maxBytes: int, encoding: str = "utf-8"):
        super().__init__(filename, mode="a", maxBytes=maxBytes, backupCount=0, encoding=encoding)
    def doRollover(self):
        if self.stream:
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        try:
            base = self.baseFilename
            dirn = os.path.dirname(base)
            name_root, ext = os.path.splitext(os.path.basename(base))
            if not ext:
                ext = ".log"
            ts = time.strftime("%Y%m%d_%H%M%S")
            dst = os.path.join(dirn, f"{name_root}_{ts}{ext}")
            if os.path.exists(base):
                try:
                    os.replace(base, dst)
                except Exception:
                    pass
        except Exception:
            pass
        try:
            self.stream = self._open()
        except Exception:
            self.stream = None


def main(argv: Optional[List[str]] = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    global RUN_TS
    RUN_TS = time.strftime("%Y%m%d_%H%M%S")
    try:
        root = logging.getLogger()
        for h in list(root.handlers):
            root.removeHandler(h)
        root.setLevel(logging.DEBUG)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        ch = logging.StreamHandler()
        ch.setLevel(getattr(logging, args.log_level.upper()))
        ch.setFormatter(fmt)
        root.addHandler(ch)
        base_dir = os.path.dirname(args.log_file)
        base_name = os.path.basename(args.log_file)
        log_dir = base_dir
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir if log_dir else "", base_name)
        max_mb = 50
        try:
            max_mb = int(os.environ.get("LOG_MAX_MB", str(max_mb)))
        except Exception:
            pass
        fh = DateSizeRotatingFileHandler(log_path, maxBytes=max_mb * 1024 * 1024, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt)
        root.addHandler(fh)
        logging.captureWarnings(True)
        logger.info(f"日志输出到文件: {log_path}")
    except Exception as e:
        logger.warning(f"日志文件配置失败: {e}")
    if Image is not None:
        try:
            Image.MAX_IMAGE_PIXELS = None
            warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)
            logger.info("已允许处理超大图片")
        except Exception as e:
            logger.warning(f"大图限制或警告配置失败: {e}")
    def _on_sigint(signum, frame):
        STOP_EVENT.set()
        logger.warning("收到中断信号，正在尝试停止...")
    try:
        signal.signal(signal.SIGINT, _on_sigint)
    except Exception:
        pass
    conn = connect_db(args.db)
    ensure_schema(conn)
    try:
        if args.cmd == "create-dataset":
            cmd_create_dataset(conn, args.name)
            print(f"数据集已准备：{args.name}")
            return
        if args.cmd == "delete-dataset":
            ok, cnt = delete_dataset(conn, args.name)
            if ok:
                print(f"已删除数据集：{args.name}，关联图片：{cnt}")
            else:
                print(f"数据集不存在：{args.name}")
            return
        if args.cmd == "list-datasets":
            items = list_datasets(conn)
            print("数据集列表：")
            for did, name, ts, cnt in items:
                dt = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
                print(f"id={did} name={name} created={dt} count={cnt}")
            return
        if args.cmd == "rename-dataset":
            ok, msg = rename_dataset(conn, args.old, args.new)
            if ok:
                print(f"已重命名数据集：{args.old} -> {args.new}")
            else:
                print(f"重命名失败：{msg}")
            return
        if args.cmd == "dedupe":
            inserted, moved, details = dedupe_dataset(conn, args.dataset, args.path, args.threshold, args.hash_size, args.workers)
            print(f"新增唯一图片: {inserted}")
            print(f"剪切重复图片: {moved}")
            for src, dst, dist in details[:50]:
                print(f"重复: {src} -> {dst} 距离={dist}")
            return
        if args.cmd == "undo":
            undo_last_operation(conn)
            print("撤销操作已执行")
            return
    except KeyboardInterrupt:
        STOP_EVENT.set()
        logger.warning("用户中断，已停止当前任务")


if __name__ == "__main__":
    main()
