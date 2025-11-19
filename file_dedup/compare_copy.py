import os
import shutil
import re
import datetime
import argparse
import hashlib
import glob

def parse_report_line(line: str):
    m1 = re.search(r"基准=(.*?)\s+剪切源=(.*?)\s+剪切目标=(.*?)\s+距离=(\d+)", line)
    if m1:
        base = m1.group(1)
        src = m1.group(2)
        dst = m1.group(3)
        dist = int(m1.group(4))
        dup = dst if os.path.exists(dst) else src
        return base, dup, dist
    m2 = re.search(r"剪切重复图片:\s+(.*?)\s+->\s+(.*?)\s+距离=(\d+)\s+基准=(.*)", line)
    if m2:
        src = m2.group(1)
        dst = m2.group(2)
        base = m2.group(4)
        dist = int(m2.group(3))
        dup = dst if os.path.exists(dst) else src
        return base, dup, dist
    return None


def copy_pair(base_path: str, dup_path: str, target_folder: str, index: int, flat: bool = False, distance: int = None):
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_folder = target_folder
    if flat:
        pair_folder = run_folder
    else:
        pair_folder = os.path.join(run_folder, f"pair_{index:04d}")
    created = False
    copied = 0
    def _md5(p: str) -> str:
        h = hashlib.md5()
        try:
            with open(p, 'rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            return h.hexdigest()
        except Exception:
            return ""
    base_md5 = _md5(base_path)
    dup_md5 = _md5(dup_path)
    for path, prefix in [(base_path, "基准"), (dup_path, "重复")]:
        if os.path.exists(path):
            if not created:
                if flat:
                    os.makedirs(run_folder, exist_ok=True)
                else:
                    os.makedirs(pair_folder, exist_ok=True)
                created = True
            fn = os.path.basename(path)
            target = os.path.join(pair_folder, f"{prefix}_{fn}")
            shutil.copy2(path, target)
            print(f"已复制: {prefix}_{fn}")
            copied += 1
        else:
            print(f"文件不存在: {path}")
    if not flat and copied > 0:
        parts = []
        if base_md5 and dup_md5 and base_md5 != dup_md5:
            parts.append(f"md5_{base_md5[:8]}_{dup_md5[:8]}")
        if distance is not None:
            parts.append(f"distance_{distance}")
        if parts:
            prefix = "__".join(parts) + "__"
            new_folder = os.path.join(os.path.dirname(pair_folder), prefix + os.path.basename(pair_folder))
            try:
                if not os.path.exists(new_folder):
                    os.rename(pair_folder, new_folder)
                    print(f"重命名文件夹: {os.path.basename(new_folder)}")
                    if base_md5 and dup_md5 and base_md5 != dup_md5:
                        print("MD5不同，已在命名中标注")
                    if distance is not None:
                        print(f"距离={distance}，已在命名中标注")
                else:
                    print(f"目标文件夹已存在，保持原名: {os.path.basename(pair_folder)}")
            except Exception as e:
                print(f"重命名文件夹失败: {e}")
    return copied


def process_report(report_path: str, base_target_folder: str, flat: bool = False, limit: int = None):
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_folder = os.path.join(base_target_folder, f"比对样本_{ts}")
    total = 0
    success = 0
    with open(report_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parsed = parse_report_line(line)
            if not parsed:
                continue
            base, dup, dist = parsed
            total += 1
            if limit is not None and total > limit:
                break
            success += copy_pair(base, dup, run_folder, total, flat, dist)
            print("-" * 40)
    if os.path.exists(run_folder):
        print(f"完成: 记录={total} 复制文件={success} 输出目录={run_folder}")
    else:
        print(f"完成: 记录={total} 复制文件={success} 未创建输出目录（无匹配文件）")
    return run_folder


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="从重复报告复制基准与重复文件以便人工比对")
    ap.add_argument("--report", help="重复报告文件路径，不指定则自动选择最新")
    ap.add_argument("--report-dir", default=".", help="重复报告所在目录，未指定--report时在此目录选择最新")
    ap.add_argument("--out", required=True, help="输出根目录")
    ap.add_argument("--flat", action="store_true", help="不创建pair子目录，直接复制到运行目录")
    ap.add_argument("--limit", type=int, help="最多处理的记录数")
    args = ap.parse_args()
    report_path = args.report
    if not report_path:
        candidates = glob.glob(os.path.join(args.report_dir, "重复报告_*.txt"))
        if not candidates:
            print(f"在目录中未找到重复报告: {args.report_dir}")
            raise SystemExit(1)
        report_path = max(candidates, key=lambda p: os.path.getmtime(p))
        print(f"自动选择最新报告: {report_path}")
    process_report(report_path, args.out, args.flat, args.limit)