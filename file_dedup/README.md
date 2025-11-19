# 图片去重脚本（Python + SQLite + dhash）

本项目提供一个基于 Python 的图片去重脚本，使用 SQLite 存储数据集与图片索引，采用 dhash 进行相似度判断，并将判定为重复的图片剪切到同级目录的 `_重复` 文件夹。

## 环境要求
- Python 3.8+
- Pillow（图像处理库）

安装依赖：

```bash
pip install Pillow
```

## 支持的图片格式
- .jpg, .jpeg, .png, .bmp, .gif, .tiff, .webp

## 快速开始
1. 进入项目目录：
   ```bash
   cd c:\Users\EDY\Desktop\file_dedup
   ```
2. 创建数据集（按名称隔离去重范围）：
   ```bash
   python dedup_images.py create-dataset --name 相册2024
   ```
3. 指定目录进行去重：
   ```bash
   python dedup_images.py dedupe --dataset 相册2024 --path "C:\\Users\\EDY\\Pictures" 
   ```
   - 完成后，重复图片会被剪切到与 `--path` 同级、同名加后缀 `_重复` 的目录中，例如：`C:\\Users\\EDY\\Pictures_重复`。

## 命令与参数
### create-dataset
创建或准备一个数据集（若已存在则复用）。

```bash
python dedup_images.py create-dataset --name <数据集名称> [--db <数据库文件路径>]
```
- `--name`：数据集名称（必填）。
- `--db`：可选，SQLite 数据库文件路径，默认 `file_dedup.db`。

### delete-dataset
删除数据集及其索引（不会删除实际图片文件）。

```bash
python dedup_images.py delete-dataset --name <数据集名称> [--db <数据库文件路径>]
```
- `--name`：数据集名称（必填）。
- `--db`：可选，SQLite 数据库文件路径，默认 `file_dedup.db`。

### list-datasets
列出所有数据集并统计各自图片数量，便于定位与删除。

```bash
python dedup_images.py list-datasets [--db <数据库文件路径>]
```
- `--db`：可选，SQLite 数据库文件路径，默认 `file_dedup.db`。

### rename-dataset
修改数据集名称（仅变更名称，不影响内部图片索引）。

```bash
python dedup_images.py rename-dataset --old <原名称> --new <新名称> [--db <数据库文件路径>]
```
- `--old`：原数据集名称（必填）。
- `--new`：新数据集名称（必填）。
- `--db`：可选，SQLite 数据库文件路径，默认 `file_dedup.db`。

### dedupe
在指定数据集内对某个目录（含子目录）进行图片去重。

```bash
python dedup_images.py dedupe --dataset <数据集名称> --path <目录路径> [--threshold <阈值>] [--hash-size <尺寸>] [--workers <并发数>] [--db <数据库文件路径>]
```
- `--dataset`：数据集名称（必填）。
- `--path`：需要去重的文件夹路径（必填，建议使用引号包裹）。
- `--threshold`：dhash 汉明距离阈值，默认 `0`。值越小判定越严格。
- `--hash-size`：dhash 的尺寸，默认 `8`（生成 64 位哈希）。
- `--workers`：并发线程数，默认未指定时为 `CPU × 2`。
- `--db`：可选，SQLite 数据库文件路径，默认 `file_dedup.db`。


## 运行效果与目录结构
- 脚本会递归扫描 `--path` 下的图片文件。
- 非重复图片会登记到数据库，并作为后续判重的基准。
- 判定为重复的图片会被剪切到同级目录的 `_重复` 文件夹中，保留原有子目录结构。
  - 例如：`D:\\images\\event` 的重复文件会被剪切到 `D:\\images\\event_重复`。
- 仅在存在重复时生成 `_重复` 目录下的 `重复报告_YYYYMMDD_HHMMSS.txt`，记录每一对重复的全路径与距离；若无重复则不生成报告。

## 判重策略说明
- 使用 `dhash` 对图片生成哈希，随后用汉明距离衡量相似度：
  - 汉明距离 ≤ 阈值：判定为重复并剪切。
  - 汉明距离 > 阈值：登记为唯一图片。
- 阈值建议：
  - 5–10：适合尺寸缩放、轻度压缩造成的小差异。
  - 更严格可降低到 3–5；更宽松可提高到 10–15。

## 数据库文件
- 默认位于项目根目录：`file_dedup.db`，可通过 `--db` 覆盖。
- 表结构在脚本启动时自动创建：
  - `datasets`：数据集表，按名称隔离。
  - `images`：图片表，记录图片路径与 dhash。

## 常见问题
- 报错 `Pillow未安装`：请先运行 `pip install Pillow`。
- Windows 路径建议使用引号：`"C:\\路径\\到\\目录"`。
- 若目录或文件名包含中文，脚本会正常处理。

## 示例
```bash
# 指定数据库位置
python dedup_images.py dedupe --dataset 旅行 --path "D:\\photos" --db "D:\\db\\file_dedup.db"

# 调整阈值与哈希尺寸
python dedup_images.py dedupe --dataset 相册2024 --path "C:\\Users\\EDY\\Pictures" --threshold 2
```

## compare_copy.py（重复报告复制比对样本）
- 作用：解析 `_重复` 目录下的 `重复报告_YYYYMMDD_HHMMSS.txt`，将“基准文件”和“剪切后的重复文件”复制到一个时间戳目录，便于人工比对。
- 用法：
  ```bash
  # 自动选择最新的重复报告（从指定目录中匹配 重复报告_*.txt）
  python compare_copy.py --report-dir "E:\\华擘\\玄戒1114_重复" --out "E:\\华擘\\比对样本集合"

  # 或明确指定报告文件
  python compare_copy.py --report "E:\\华擘\\玄戒1114_重复\\重复报告_20251117_173838.txt" --out "E:\\华擘\\比对样本集合"
  ```
- 参数：
  - `--report`：重复报告文件路径；不指定则从 `--report-dir` 中选择最新。
  - `--report-dir`：当未指定 `--report` 时生效，默认当前目录。
  - `--out`：复制输出根目录（必填），脚本会在其下创建 `比对样本_YYYYMMDD_HHMMSS`。
  - `--flat`：不创建 `pair_XXXX` 子目录，所有文件直接复制到运行目录。
  - `--limit`：最多处理的记录数。
- 细节：
  - 每条记录复制成一对文件：`基准_<文件名>` 与 `重复_<文件名>`。
  - 文件夹命名包含距离；若 MD5 不一致则同时包含 MD5 前缀：
    - MD5 不一致：`md5_<基准MD5前8>_<重复MD5前8>__distance_<距离>__pair_XXXX`
    - MD5 一致：`distance_<距离>__pair_XXXX`

## restore.py（从 _重复/_损坏 回流到目标目录）
- 作用：将 `_重复` 和 `_损坏` 目录中的文件按原相对结构移动回到指定目标目录，用于恢复。
- 用法：
  ```bash
  # 将多个源目录中的文件移动回目标目录（默认跳过已存在）
  python restore.py --target "E:\\华擘\\玄戒1114" --sources "E:\\华擘\\玄戒1114_重复" "E:\\华擘\\玄戒1114_损坏" --mode skip

  # 覆盖已存在的同名文件
  python restore.py --target "E:\\华擘\\玄戒1114" --sources "E:\\华擘\\玄戒1114_重复" --mode overwrite
  ```
- 参数：
  - `--target`：目标根目录（默认 `玄戒1114`）。
  - `--sources`：一个或多个源目录（默认 `玄戒1114_重复`、`玄戒1114_损坏`）。
  - `--mode`：冲突处理策略，`skip`（跳过）或 `overwrite`（覆盖），默认 `skip`。
  - `--workers`：并发线程数，默认未指定时为 `CPU × 2`。
- 日志：脚本会生成时间戳日志文件，并在控制台与文件记录创建子目录、移动成功/跳过/失败等信息。
- 仅在存在损坏文件时生成 `_损坏` 目录下的 `损坏报告_YYYYMMDD_HHMMSS.txt`，记录剪切原因与目标路径；若无损坏则不生成报告。