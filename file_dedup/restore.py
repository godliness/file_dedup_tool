import os
import shutil
import logging
import logging.handlers
import argparse
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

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
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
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

def setup_logging():
    base_name = "file_restore.log"
    max_mb = 50
    try:
        max_mb = int(os.environ.get("LOG_MAX_MB", str(max_mb)))
    except Exception:
        pass
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            DateSizeRotatingFileHandler(base_name, maxBytes=max_mb * 1024 * 1024, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )

def move_files(source_parent_dir, target_dir, conflict_mode="skip", workers=None):
    if not os.path.exists(source_parent_dir):
        logging.warning(f"源目录 {source_parent_dir} 不存在，跳过。")
        return 0, 0, 0
    if not os.path.exists(target_dir):
        os.makedirs(target_dir)
        logging.info(f"创建目标目录: {target_dir}")

    tasks = []
    for root, _, files in os.walk(source_parent_dir):
        relative_path = os.path.relpath(root, source_parent_dir)
        target_subdir = os.path.join(target_dir, relative_path)
        for file in files:
            source_file_path = os.path.join(root, file)
            target_file_path = os.path.join(target_subdir, file)
            tasks.append((source_file_path, target_subdir, target_file_path))

    if workers is None:
        cpu = os.cpu_count() or 1
        workers = max(1, cpu * 2)

    def process_one(source_file_path, target_subdir, target_file_path):
        try:
            if not os.path.exists(target_subdir):
                os.makedirs(target_subdir, exist_ok=True)
                logging.info(f"创建子目录: {target_subdir}")

            if os.path.exists(target_file_path):
                if conflict_mode == "skip":
                    logging.info(f"已存在，跳过: {target_file_path}")
                    return 0, 1, 0
                elif conflict_mode == "overwrite":
                    try:
                        os.remove(target_file_path)
                    except Exception as e:
                        logging.error(f"删除失败: {target_file_path}。错误: {e}")
                        return 0, 0, 1

            shutil.move(source_file_path, target_file_path)
            logging.info(f"移动成功: {source_file_path} -> {target_file_path}")
            return 1, 0, 0
        except Exception as e:
            logging.error(f"移动失败: {source_file_path} -> {target_file_path}。错误: {e}")
            return 0, 0, 1

    moved_count = 0
    skipped_count = 0
    failed_count = 0
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for m, s, f in executor.map(lambda t: process_one(*t), tasks):
            moved_count += m
            skipped_count += s
            failed_count += f

    return moved_count, skipped_count, failed_count

def main():
    print("=== 开始执行文件恢复脚本 ===\n")
    setup_logging()
    logging.info("脚本开始执行")

    parser = argparse.ArgumentParser()
    parser.add_argument('--target', default='玄戒1114')
    parser.add_argument('--sources', nargs='+', default=['玄戒1114_重复', '玄戒1114_损坏'])
    parser.add_argument('--mode', choices=['skip', 'overwrite'], default='skip')
    parser.add_argument('--workers', type=int, default=None)
    args = parser.parse_args()

    source_dirs = args.sources
    target_dir = args.target
    conflict_mode = args.mode
    workers = args.workers

    total_moved = 0
    total_skipped = 0
    for source_dir in source_dirs:
        logging.info(f"正在处理源目录: {source_dir}")
        print(f"\n正在处理目录 '{source_dir}'...")
        moved_count, skipped_count, failed_count = move_files(source_dir, target_dir, conflict_mode, workers)
        total_moved += moved_count
        total_skipped += skipped_count
        print(f"从 '{source_dir}' 移动了 {moved_count} 个文件，跳过 {skipped_count} 个，失败 {failed_count} 个。")

    logging.info(f"脚本执行完成。总共移动了 {total_moved} 个文件，跳过 {total_skipped} 个。")
    print(f"\n=== 操作完成！ ===")
    print(f"总共移动了 {total_moved} 个文件回到 '{target_dir}' 目录，跳过 {total_skipped} 个。")
    print("详细信息请查看日志文件。")

if __name__ == "__main__":
    main()