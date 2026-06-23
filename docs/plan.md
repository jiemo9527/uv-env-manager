# UV 环境管理器实现计划

> 面向当前会话执行。此目录不是 git 仓库，不进行 commit；每个任务用测试和手动运行验证替代。

**目标：** 创建一个桌面上的简易 GUI，用于管理 `C:\Users\Administrator\.venvs` 下的 uv 虚拟环境。

**架构：** 单文件 Python/Tkinter GUI，核心逻辑拆成可测试函数。GUI 只调用这些函数，不直接拼命令。

**技术栈：** Python 3.12 标准库、tkinter、unittest、uv CLI。

---

## 文件结构

- `uv_env_manager.py`：GUI 和核心逻辑。
- `tests/test_uv_env_manager.py`：核心逻辑单元测试。
- `启动 UV 环境管理器.ps1`：桌面/目录内启动脚本。

## 任务 1：核心逻辑

- [ ] 编写失败测试：发现虚拟环境、校验名称、生成创建命令、生成激活命令。
- [ ] 运行 `python -m unittest discover -s tests -v`，确认失败原因是模块/函数缺失。
- [ ] 实现核心函数。
- [ ] 运行测试确认通过。

## 任务 2：Tkinter GUI

- [ ] 实现列表、创建、刷新、切换、退出按钮。
- [ ] 创建环境时调用 `uv venv <env> --python <version>`。
- [ ] 切换环境时启动新的 PowerShell 窗口并激活环境。
- [ ] 手动运行 GUI，确认窗口可打开。

## 任务 3：启动脚本和验证

- [ ] 添加 PowerShell 启动脚本。
- [ ] 运行单元测试。
- [ ] 运行 `python uv_env_manager.py --self-check` 验证 uv、目录、环境发现可用。
