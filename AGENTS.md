# AGENTS.md

本文件给后续 AI 代理使用。修改本项目时优先遵守这里的约定。

## 项目定位

- 这是 Windows 桌面工具 `UV 管理器`。
- 目标是管理 `C:\Users\Administrator\.venvs` 下的 uv 虚拟环境。
- 交付物是桌面单文件 exe：`C:\Users\Administrator\Desktop\UV 管理器.exe`。
- 项目目录：`E:\Pro_PY\uv-env-manager`。
- 当前目录不是 git 仓库，不要尝试 commit，除非用户明确要求。

## 关键文件

- `uv_env_manager.py`：主程序，包含 Tkinter UI、核心逻辑、命令构造、打包入口。
- `tests/test_uv_env_manager.py`：回归测试。修改行为前先加测试。
- `assets/uv-env-manager.ico`：exe 图标。
- `tools/make_icon.py`：图标生成脚本。
- `docs/plan.md`：早期实现计划，可能落后于当前实现，不能作为唯一事实来源。
- `UV 管理器.spec`：PyInstaller spec，由打包命令生成。
- `UV 环境管理器.spec`：旧 spec，避免误用。

## 当前行为约束

- 窗口标题和应用名是 `UV 管理器`。
- 初始窗口尺寸是 `1024x576`。
- 环境根目录固定为 `C:\Users\Administrator\.venvs`。
- 新 shell 默认工作目录是 `C:\Users\Administrator\Desktop`。
- 默认 shell 是 `pwsh`。
- Shell 选项包括：`pwsh`、`Windows PowerShell 5.1`、`cmd`、`Tabby / Clink`。
- `Windows PowerShell 5.1` 必须使用 `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`，不要依赖 PATH 中的 `powershell.exe`。
- `cmd` 和 `Tabby / Clink` 使用 `Scripts\activate.bat`。
- 不要把 `cmd` / `Tabby` 的启动参数改回 list 形式；它们使用 raw command line 是为了避免 `cmd.exe` 对带引号命令的特殊解析导致 “文件名、目录名或卷标语法不正确”。
- `cmd` / `Tabby` 激活命令不要使用 `paste`。
- 普通 `cmd` 激活当前保持不使用 `call`；不要无验证改动。
- 创建环境优先使用绝对路径 `uv.exe`，并对 Windows PE resource lock / access denied 错误自动重试一次。
- `create_env()` 不应留下固定 `root\tmp` 或 `.uv-env-manager-*` 临时目录。

## UI 约束

- 左侧列表显示环境、Python、状态三列。
- `状态` 列必须 `stretch=True`，右侧贴到列表边界。
- 左侧列表当前 4 行，行高 38，确保 `1024x576` 下创建/删除按钮可见。
- 创建区只显示环境名称、Python 版本、`创建`、`删除环境`。
- 可见按钮中不应出现：`取消`、`管理 Python 版本`、`复制`、`打开`、`浏览文件`、`打开目录`、`退出`、`📂`。
- `快速 Shell 命令` 区可以有 `复制命令` 按钮。
- `刷新` 放在 `打开终端` 旁边。
- Shell 下拉框宽度至少 22。
- Shell 下拉框本体高度应与按钮一致，当前实测约 41px。
- Shell 下拉弹出列表字体应更大，当前 `SHELL_COMBO_DROPDOWN_FONT_SIZE = UI_FONT_SIZE + 3`，实测 `{Segoe UI} 14`。

## 开发纪律

- 行为改动先写回归测试，再改实现。
- 保持小改动，不做无关重构。
- 不要恢复旧 UI 按钮或旧 `UV 环境管理器.exe` 命名。
- 不要引入新的 GUI 依赖；当前实现使用 Python 标准库 Tkinter。
- 修改命令构造时要同时检查 `display_command`，确保 UI 中展示的等价命令同步更新。
- 修改打包或路径相关逻辑时，注意 PowerShell 中文路径和空格路径都必须正确引用。

## 常用验证命令

在项目根目录运行：

```powershell
python -m unittest discover -s tests -v
```

自检：

```powershell
python .\uv_env_manager.py --self-check
```

验证 `cmd` raw command line 不再触发引号解析错误：

```powershell
$env:PYTHONPATH='E:\Pro_PY\uv-env-manager'
python -c "from pathlib import Path; import subprocess; import uv_env_manager as app; env=app.EnvInfo('pyexe', Path(r'C:\Users\Administrator\.venvs\pyexe'), Path(r'C:\Users\Administrator\.venvs\pyexe\Scripts\python.exe'), '3.11.15'); launch=app.build_shell_launch_command(env, 'cmd', Path(r'C:\Users\Administrator\Desktop')); r=subprocess.run(launch.args.replace(' /k ', ' /c ') + ' && python --version', capture_output=True, text=True, timeout=20); print(r.returncode); print(r.stdout); print(r.stderr); raise SystemExit(r.returncode)"
```

## 打包命令

打包前先确认 `UV 管理器.exe` 没在运行，否则 PyInstaller 可能因为文件占用失败：

```powershell
$exe='C:\Users\Administrator\Desktop\UV 管理器.exe'
Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq $exe }
```

打包：

```powershell
& 'C:\Users\Administrator\.venvs\pyexe\Scripts\pyinstaller.exe' --noconfirm --onefile --windowed --icon 'E:\Pro_PY\uv-env-manager\assets\uv-env-manager.ico' --name 'UV 管理器' --distpath 'C:\Users\Administrator\Desktop' --workpath 'E:\Pro_PY\uv-env-manager\build' --specpath 'E:\Pro_PY\uv-env-manager' 'E:\Pro_PY\uv-env-manager\uv_env_manager.py'
```

打包后至少验证：

- `python -m unittest discover -s tests -v` 通过。
- `python .\uv_env_manager.py --self-check` 通过。
- `C:\Users\Administrator\Desktop\UV 管理器.exe` 能启动，标题为 `UV 管理器`。
- 验证结束后没有残留 `UV 管理器.exe` 进程。
