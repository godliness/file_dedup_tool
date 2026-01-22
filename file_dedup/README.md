# Image Deduplication Tool (基于 dHash)

这是一个用于图片去重的 Python 脚本，使用 **dHash (Difference Hash)** 算法计算图片指纹，并将元数据存储在 SQLite 数据库中。它支持增量去重、多线程处理、损坏文件检测以及操作撤销。

## 功能特点

*   **dHash 算法**: 使用差异哈希算法，对缩放、亮度变化不敏感，计算速度快。
*   **SQLite 存储**: 记录图片路径、哈希值、文件大小等信息，支持海量图片管理。
*   **增量去重**: 每次扫描只处理新图片，并与数据库中已存的图片比对。
*   **自动分类**:
    *   **重复图片**: 自动移动到 `_重复` 目录。
    *   **损坏/空文件**: 自动移动到 `_损坏` 目录。
*   **多线程并发**: 并行计算哈希，充分利用多核 CPU。
*   **操作撤销**: 支持撤销最后一次去重操作（恢复文件位置、清理数据库记录）。
*   **数据集管理**: 支持多数据集隔离，不同目录的图片可以归类到同一个数据集。

## 依赖环境

需要安装 Python 3 和 Pillow 库：

```bash
pip install Pillow
```

## 使用方法

脚本路径: `dedup_images.py`

### 1. 查看帮助

```bash
python dedup_images.py --help
```

### 2. 创建数据集

在开始去重之前，建议创建一个数据集（逻辑分组）：

```bash
python dedup_images.py create-dataset --name my_photos
```

### 3. 执行去重

扫描指定目录，计算哈希并去重：

```bash
python dedup_images.py dedupe --dataset my_photos --path /path/to/images
```

**可选参数**:
*   `--threshold`: dHash 汉明距离阈值 (默认 80)。越小越严格（只有非常相似才算重复），越大越宽松。
*   `--hash-size`: dHash 尺寸 (默认 32)。决定指纹的长度。
*   `--workers`: 并发线程数 (默认 CPU 核心数)。

### 4. 其他命令

*   **列出数据集**:
    ```bash
    python dedup_images.py list-datasets
    ```

*   **删除数据集**:
    ```bash
    python dedup_images.py delete-dataset --name my_photos
    ```

*   **重命名数据集**:
    ```bash
    python dedup_images.py rename-dataset --old my_photos --new holiday_photos
    ```

*   **撤销操作**:
    如果误操作，可以撤销上一次的去重/移动操作：
    ```bash
    python dedup_images.py undo
    ```

## 核心逻辑说明

### `compute_dhash` 函数

该函数实现了 dHash 算法的核心逻辑：
1.  **缩放**: 将图片缩放为 `(hash_size + 1, hash_size)`。
2.  **灰度化**: 转为灰度图。
3.  **计算差异**: 比较每行相邻像素的亮度。如果左边像素比右边亮，记为 1，否则为 0。
4.  **生成指纹**: 将差异位组合成一个整数。

### 目录结构

执行去重后，源目录旁会自动生成：
*   `{src_dir}_重复`: 存放被判定为重复的图片。
*   `{src_dir}_损坏`: 存放无法读取或大小为 0 的文件。
*   `dedup.log`: 运行日志。
*   `file_dedup.db`: SQLite 数据库文件。

## 注意事项

*   首次运行时会创建 `file_dedup.db`。
*   请确保有对图片目录的读写权限。
*   撤销功能 (`undo`) 依赖于数据库中的操作记录 (`executions` 和 `file_moves` 表)，请勿随意修改数据库内容。
