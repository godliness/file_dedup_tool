import os
import re
import subprocess
import logging
import shutil

logger = logging.getLogger(__name__)


def total_extract(video_path, save_dir, n):
    the_video_name = os.path.basename(video_path).split(".")[0]
    command = [
        'ffmpeg',
        '-i', video_path,  # 输入视频文件
        '-f', 'image2',  # 输出图片格式
        '-vf', "showinfo=checksum=0",
        '-vsync', '0',  # 禁止视频同步
        os.path.join(save_dir, f'{the_video_name}_%d.jpg')  # 输出图片路径和格式，文件名包含视频名  
    ]

    show_info_prefix = re.compile(r"^\[Parsed_showinfo_(\d+).*n:\s*\d+")  # 匹配showinfo的正则表达式
    # 执行FFmpeg命令
    p = subprocess.Popen(command, stderr=subprocess.PIPE, universal_newlines=True)
    stderr = p.stderr
    assert stderr is not None, "Failed to fork training process"
    map_dict = {}
    output_frame = -1
    for line in stderr:
        txt_line = line.strip()
        m = show_info_prefix.match(txt_line)
        if m:
            origin_frame = txt_line.split('n:', 1)[1].split('pts_time:', 1)[0].split('p',1)[0].strip()
            output_frame += 1
            map_dict[output_frame] = origin_frame

    if p.wait() != 0:
        raise RuntimeError("Video decoding failed")

    return map_dict

from datetime import datetime
from functools import wraps

def delete_path(folder_path):
    try:
        if os.path.exists(folder_path):
            # 使用 shutil 模块的 rmtree 函数递归删除文件夹及其内容
            shutil.rmtree(folder_path)
            print(f"文件夹 {folder_path} 删除成功")
    except Exception as e:
        print(f"删除文件夹 {folder_path} 失败：{e}")


def create_paths(base_folder, *subfolders):
    # 创建指定位置的基础文件夹
    os.makedirs(base_folder, exist_ok=True)

    # 在基础文件夹下创建子文件夹
    for subfolder in subfolders:
        os.makedirs(os.path.join(base_folder, subfolder), exist_ok=True)



def timing(func):
    """简单的耗时装饰器"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = datetime.now()
        result = func(*args, **kwargs)
        elapsed = (datetime.now() - start).seconds
        print(f'{func.__name__} 耗时: {elapsed} 秒')
        return result
    return wrapper





@timing
def decord_decode_video(video_path, save_dir, n, video_frame, video_frame_second):
    if video_frame_second == 0 or video_frame == 0:
        logger.warning("video_frame_second or video_frame is 0, use total_extract")
        return total_extract(video_path, save_dir, n)
    the_video_name = os.path.basename(video_path).split(".")[0]
    command = [
        'ffmpeg',
        '-i', video_path,  # 输入视频文件
        '-f', 'image2',
        '-vf', f"showinfo=checksum=0,select='isnan(prev_selected_t * {video_frame/video_frame_second})+gt(floor(t * {video_frame/video_frame_second})\,floor(prev_selected_t * {video_frame/video_frame_second}))',showinfo=checksum=0",
        '-vsync', '0',
        os.path.join(save_dir, f'{the_video_name}_%d.jpg')  # 输出图片格式和路径，文件名包含视频名
    ]
    print(f"command: {command}")
    show_info_prefix = re.compile(r"^\[Parsed_showinfo_(\d+).*n:\s*\d+")  # 匹配showinfo的正则表达式
    origin_show_info = 0
    # 执行FFmpeg命令
    p = subprocess.Popen(command, stderr=subprocess.PIPE, universal_newlines=True)
    stderr = p.stderr
    assert stderr is not None, "Failed to fork training process"
    map_dict = {}
    origin_frame = -1
    output_frame = -1
    for line in stderr:
        txt_line = line.strip()
        m = show_info_prefix.match(txt_line)
        if m:
            if int(m.group(1)) == origin_show_info:
                origin_frame += 1
            else:
                print(f"txt_line:{txt_line}")
                output_frame += 1
                map_dict[output_frame] = origin_frame

    if p.wait() != 0:
        raise RuntimeError("Training failed")

    return map_dict



if __name__ == "__main__":
    video_path = r"C:\Users\陈士达\Desktop\2分钟\cam7_120.mp4"
    # video_path = r"D:\home\app\dataset\dataset_3746994889976777129\mjb8ezyrw7f5kgq4wu.mp4"
    save_dir = os.path.join(os.path.dirname(video_path), os.path.basename(video_path).split(".")[0])
    delete_path(save_dir)
    create_paths(save_dir)
    video_frame = 1
    video_frame_second = 1
    map_dict = decord_decode_video(video_path, save_dir, 1, video_frame, video_frame_second)
    print(map_dict)