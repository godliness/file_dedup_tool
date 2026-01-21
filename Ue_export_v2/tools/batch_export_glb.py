import os
import time
import psutil
import subprocess
from pathlib import Path

# ---------------------- 路径配置 ----------------------

UNREAL_CMD = r"C:\Program Files\Epic Games\UE_5.6\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
EXPORT_SCRIPT = r"C:\Users\Administrator\ue_utils\export_glb.py"
TIMEOUT = 3000  # 运行中超时：30分钟=1800秒（大型项目导出可能需要很长时间）
STARTUP_TIMEOUT = 7200  # 启动超时：30分钟=1800秒（大型项目启动较慢，给足够时间）
LOG_INIT_TIMEOUT = 9600  # 日志初始化超时：40分钟=2400秒（等待日志文件生成的最长时间）
print(f"CPU核心数: {os.cpu_count()}")
print(f"超时设置: 运行超时={TIMEOUT}秒, 启动超时={STARTUP_TIMEOUT}秒, 日志初始化超时={LOG_INIT_TIMEOUT}秒")
# ----------------------------------------------------------------
def glb_exists(path):
    pass

def batch_export_glb(root_dir):
    ROOT_DIR = Path(root_dir)  # 根目录
    success_count = 0
    fail_count = 0
    skip_count = 0
    fail_list = []
    
    # 创建日志文件，记录每条项目的成功/失败信息
    log_file = Path("export_results.log")
    log_file_exists = log_file.exists()

    # 直接查找所有 .uproject 文件（不依赖版本目录结构）
    # 这样可以兼容 build_uproject.py 输出的目录结构
    print(f"🔍 在 {ROOT_DIR} 下查找所有 .uproject 文件...")
    uproject_files = [f for f in ROOT_DIR.rglob("*.uproject") if f.is_file() and not f.name.startswith(".")]
    
    if not uproject_files:
        print("⚠️ 未找到任何 .uproject 文件，请检查ROOT_DIR路径！")
        return
    
    print(f"✅ 找到 {len(uproject_files)} 个 .uproject 文件")
    
    # 按版本分组（可选，用于统计）
    version_groups = {}
    for uproject_file in uproject_files:
        try:
            import json
            with open(uproject_file, 'r', encoding='utf-8') as f:
                uproject_data = json.load(f)
                version = uproject_data.get("EngineAssociation", "Unknown")
                if version not in version_groups:
                    version_groups[version] = []
                version_groups[version].append(uproject_file)
        except:
            # 如果无法读取版本，归类到 Unknown
            if "Unknown" not in version_groups:
                version_groups["Unknown"] = []
            version_groups["Unknown"].append(uproject_file)
    
    print(f"📊 按引擎版本分组：")
    for version, files in version_groups.items():
        print(f"  {version}: {len(files)} 个项目")
    
    # 计算需要处理的项目数量（排除已存在GLB的）
    total_to_process = len(uproject_files)
    print(f"\n{'='*60}")
    print(f"开始批量导出，共 {total_to_process} 个项目需要处理")
    print(f"{'='*60}\n")
    
    start_total_time = time.time()
    for idx, uproject_file in enumerate(uproject_files, 1):
        project_folder = uproject_file.parent
        project_name = uproject_file.stem
        
        # 跳过已存在GLB的项目（保留原有逻辑）
        glb_files = [f for f in project_folder.glob("*.glb") if f.is_file() and not f.name.startswith(".")]
        if len(glb_files) > 0:
            print(f"\n[{idx}/{total_to_process}] ⏭️ 已存在GLB，跳过项目：{project_name}")
            skip_count += 1
            # 记录到日志文件
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"{str(uproject_file)},skip,已存在GLB\n")
            continue

        # 定位Logs目录（仅记录路径，启动前不查时间）
        logs_dir = project_folder / "Saved" / "Logs"
        # 初始化：导出启动时间 = 当前时间（作为日志更新的基准起点）
        export_start_time = time.time()
        # 记录最后一次检测到日志更新的时间（初始为启动时间）
        last_log_update_time = export_start_time
        
        # 显示进度信息
        elapsed_total = time.time() - start_total_time
        avg_time_per_project = elapsed_total / max(idx - skip_count - 1, 1)
        remaining_projects = total_to_process - idx + 1
        estimated_remaining_time = avg_time_per_project * remaining_projects
        
        print(f"\n{'='*60}")
        print(f"[{idx}/{total_to_process}] 🚀 开始导出项目：{project_name}")
        print(f"  已用时间: {int(elapsed_total // 60)}分{int(elapsed_total % 60)}秒")
        if idx - skip_count > 1:
            print(f"  平均耗时: {int(avg_time_per_project // 60)}分{int(avg_time_per_project % 60)}秒/项目")
            print(f"  预计剩余: {int(estimated_remaining_time // 60)}分{int(estimated_remaining_time % 60)}秒")
        print(f"{'='*60}")
        # command = [
        #     UNREAL_CMD,
        #     str(uproject_file),
        #     f"-ExecutePythonScript={EXPORT_SCRIPT}"
        # ]
        command = [
            UNREAL_CMD,
            str(uproject_file),
            f"-ExecutePythonScript={EXPORT_SCRIPT}",  # UE 5.6 正确的参数格式
            "-Unattended",  # 无交互模式，自动处理对话框
            "-NoSplash",   # 不显示启动画面
            "-NoHotReload"  # 禁用热重载，避免模块检查问题
        ]

        try:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=0,
                creationflags=subprocess.CREATE_NO_WINDOW
            )

            # ---------------------- 核心修正：仅监控运行过程中的日志更新 ----------------------
            log_initialized = False  # 标记是否已经检测到日志文件
            while True:  # UE进程仍在运行
                    # 1. 只在导出运行中检查日志更新（启动后才判定）
                    current_log_update_time = last_log_update_time
                    if logs_dir.exists():
                        # 找Logs目录下所有.log文件
                        log_files = [f for f in logs_dir.iterdir() if f.is_file() and f.suffix == ".log"]
                        if log_files:
                            # 取最新修改的日志文件的时间
                            latest_log = max(log_files, key=lambda x: x.stat().st_mtime)
                            current_log_update_time = latest_log.stat().st_mtime
                            if not log_initialized:
                                log_initialized = True
                                elapsed_to_log = time.time() - export_start_time
                                print(f"✅ 日志文件已生成: {latest_log.name} (耗时: {int(elapsed_to_log)}秒)")
                    else:
                        elapsed = time.time() - export_start_time
                        if elapsed > 60 and elapsed % 30 < 1:  # 每30秒打印一次等待信息
                            print(f"⏳ 等待日志目录生成... (已等待 {int(elapsed)}秒)")
                    
                    # 启动超时检测：只有在日志已初始化后才严格检查超时
                    # 如果日志还没生成，给更多时间（大型项目启动慢）
                    elapsed_time = time.time() - export_start_time
                    if log_initialized:
                        # 日志已生成，检查是否长时间未更新
                        if (elapsed_time > STARTUP_TIMEOUT) and (current_log_update_time == last_log_update_time):
                            error_info = f"  ❌ 项目{project_name}启动超时（日志超过{STARTUP_TIMEOUT}秒未更新）"
                            print(error_info)
                            print(f"  uproject路径: {str(uproject_file)}")
                            # 杀死UE进程（主进程+子进程）
                            for child_proc in psutil.process_iter(["name", "ppid"]):
                                try:
                                    if child_proc.info["ppid"] == proc.pid:
                                        child_proc.kill()
                                except (psutil.NoSuchProcess, psutil.AccessDenied):
                                    pass
                            try:
                                proc.kill()
                            except:
                                pass
                            fail_count += 1
                            fail_list.append(f"{project_name}：{error_info}")
                            # 记录到日志文件
                            with open(log_file, 'a', encoding='utf-8') as f:
                                f.write(f"{str(uproject_file)},failed,启动超时（日志超过{STARTUP_TIMEOUT}秒未更新）\n")
                            break
                    else:
                        # 日志还没生成，给更长的等待时间
                        if elapsed_time > LOG_INIT_TIMEOUT:
                            error_info = f"  ❌ 项目{project_name}启动超时（超过{LOG_INIT_TIMEOUT}秒未生成日志文件）"
                            print(error_info)
                            print(f"  uproject路径: {str(uproject_file)}")
                            # 杀死UE进程（主进程+子进程）
                            for child_proc in psutil.process_iter(["name", "ppid"]):
                                try:
                                    if child_proc.info["ppid"] == proc.pid:
                                        child_proc.kill()
                                except (psutil.NoSuchProcess, psutil.AccessDenied):
                                    pass
                            try:
                                proc.kill()
                            except:
                                pass
                            fail_count += 1
                            fail_list.append(f"{project_name}：{error_info}")
                            # 记录到日志文件
                            with open(log_file, 'a', encoding='utf-8') as f:
                                f.write(f"{str(uproject_file)},failed,启动超时（超过{LOG_INIT_TIMEOUT}秒未生成日志文件）\n")
                            break

                    # 2. 如果日志有更新，刷新最后更新时间
                    if current_log_update_time > last_log_update_time:
                        last_log_update_time = current_log_update_time
                        elapsed_since_start = time.time() - export_start_time
                        # 每30秒打印一次进度（减少输出频率）
                        if int(elapsed_since_start) % 30 == 0:
                            print(f"⏱️ 项目运行中... (已运行: {int(elapsed_since_start // 60)}分{int(elapsed_since_start % 60)}秒)", flush=True)
                    
                    if log_initialized:
                        elapsed_since_log = time.time() - last_log_update_time
                        # 只在超过1分钟未更新时显示警告
                        if elapsed_since_log > 60 and int(elapsed_since_log) % 60 == 0:
                            print(f"⚠️ 日志已 {int(elapsed_since_log // 60)} 分钟未更新...", flush=True)

                    # 3. 超时判定：仅在"导出运行中"，且"日志5分钟无更新"才触发
                    # 判定条件：当前时间 - 最后日志更新时间 > 5分钟，且已启动导出，且日志已初始化
                    if log_initialized and (time.time() - last_log_update_time > TIMEOUT) and (time.time() > export_start_time + 60):
                        # 只有在日志已初始化且启动超过1分钟后才检查运行超时
                        error_info = f"  ❌ 项目{project_name}超时（运行中日志超过{TIMEOUT}秒未更新）"
                        print(error_info)
                        print(f"  uproject路径: {str(uproject_file)}")
                        # 杀死UE进程（主进程+子进程）
                        for child_proc in psutil.process_iter(["name", "ppid"]):
                            try:
                                if child_proc.info["ppid"] == proc.pid:
                                    child_proc.kill()
                            except (psutil.NoSuchProcess, psutil.AccessDenied):
                                pass
                        try:
                            proc.kill()
                        except:
                            pass
                        fail_count += 1
                        fail_list.append(f"{project_name}：{error_info}")
                        # 记录到日志文件
                        with open(log_file, 'a', encoding='utf-8') as f:
                            f.write(f"{str(uproject_file)},failed,运行超时（日志超过{TIMEOUT}秒未更新）\n")
                        break

                    # # 4. 实时打印UE日志（可选）
                    # log_line = proc.stdout.readline()
                    # if log_line:
                    #     print(f"  【UE日志】{log_line.strip()}")

                    time.sleep(1)  # 每秒检查一次，降低CPU占用
                    
                    # 检查进程是否已结束
                    if proc.poll() is not None:
                        elapsed_total_export = time.time() - export_start_time
                        print(f"✅ 进程已结束 (总耗时: {int(elapsed_total_export // 60)}分{int(elapsed_total_export % 60)}秒)")
                        break
                
            # 进程结束后的状态判断
            # 等待进程结束并获取退出码
            proc.wait()
            
            if proc.returncode == 0:
                # 检查是否生成了GLB文件
                post_export_glbs = [f for f in project_folder.glob("*.glb") if f.is_file() and not f.name.startswith(".")]
                if len(post_export_glbs) > 0:
                    elapsed_export = time.time() - export_start_time
                    print(f"✅ [{idx}/{total_to_process}] 项目 {project_name} 导出成功！")
                    print(f"   GLB文件: {post_export_glbs[0].name}")
                    print(f"   耗时: {int(elapsed_export // 60)}分{int(elapsed_export % 60)}秒")
                    success_count += 1
                    # 记录到日志文件
                    with open(log_file, 'a', encoding='utf-8') as f:
                        f.write(f"{str(uproject_file)},success,GLB文件: {post_export_glbs[0].name}\n")
                else:
                    error_info = f"项目{project_name}导出完成但未生成GLB文件"
                    print(f"❌ [{idx}/{total_to_process}] {error_info}")
                    print(f"  uproject路径: {str(uproject_file)}")
                    fail_count += 1
                    fail_list.append(f"{project_name}：{error_info}")
                    # 记录到日志文件
                    with open(log_file, 'a', encoding='utf-8') as f:
                        f.write(f"{str(uproject_file)},failed,导出完成但未生成GLB文件\n")
            else:
                # 如果UE本身报错的话提示这个
                error_info = f"项目{project_name}导出失败（退出码：{proc.returncode}）"
                print(f"❌ [{idx}/{total_to_process}] {error_info}")
                print(f"  uproject路径: {str(uproject_file)}")
                fail_count += 1
                fail_list.append(f"{project_name}：{error_info}")
                # 记录到日志文件
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"{str(uproject_file)},failed,导出失败（退出码：{proc.returncode}）\n")

        except Exception as e:
            error_info = f"  ❌ 项目{project_name}导出异常：{str(e)}"
            print(error_info)
            print(f"  uproject路径: {str(uproject_file)}")
            fail_count += 1
            fail_list.append(f"{project_name}：{error_info}")
            # 记录到日志文件
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"{str(uproject_file)},failed,导出异常：{str(e)}\n")

    # 导出汇总
    total_elapsed = time.time() - start_total_time
    print(f"\n{'='*60}")
    # print(f"导出汇总")
    print(f"{'='*60}")
    print(f"项目总数：{len(uproject_files)}")
    print(f"成功导出：{success_count}个 ✅")
    print(f"已跳过：{skip_count}个（已存在GLB）⏭️")
    print(f"失败/超时：{fail_count}个 ❌")
    print(f"总耗时：{int(total_elapsed // 3600)}小时{int((total_elapsed % 3600) // 60)}分{int(total_elapsed % 60)}秒")
    if success_count > 0:
        avg_time = total_elapsed / (success_count + fail_count)
        print(f"平均耗时：{int(avg_time // 60)}分{int(avg_time % 60)}秒/项目")
    if fail_list:
        print(f"\n失败详情（共 {len(fail_list)} 个）：")
        for idx, fail in enumerate(fail_list, 1):
            print(f"  {idx}. {fail}")
    print(f"{'='*60}")
    
    # 打印日志文件位置
    if log_file.exists():
        print(f"\n📝 导出结果已记录到: {log_file.absolute()}")

if __name__ == "__main__":
    print("🔍 开始批量导出UE项目（运行中监控日志超时）...")
    batch_export_glb()
    print("\n🎉 导出流程结束！")