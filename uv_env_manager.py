from __future__ import annotations

import os
import locale
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
import winreg

import tkinter as tk
from tkinter import messagebox, ttk


DEFAULT_ENV_ROOT = Path.home() / ".venvs"
DEFAULT_WORKDIR = Path.home() / "Desktop"
TARGET_WINDOW_WIDTH = 1024
TARGET_WINDOW_HEIGHT = 576
WINDOWS_POWERSHELL_EXE = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
DEFAULT_TABBY_EXE = Path(r"C:\Program Files\Tabby\Tabby.exe")
UV_EXE_CANDIDATES = (
    Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "uv.exe",
    Path.home() / ".cargo" / "bin" / "uv.exe",
)
DEFAULT_CREATE_VERSIONS = ["3.14", "3.13", "3.12", "3.11", "3.10", "3.9", "3.8"]
APP_BRAND_TEXT = "UV 管理器"
APP_WINDOW_TITLE = "UV 管理器"
UI_FONT_SIZE = 11
SHOW_APP_TITLE = False
CONTAINER_PADDING = 10
CARD_PADDING = 10
COMMAND_TEXT_HEIGHT = 3
SIDEBAR_WIDTH = 360
CREATE_PANEL_WIDTH = 0
CREATE_PANEL_IN_SIDEBAR = True
DELETE_ENV_BUTTON_COUNT = 1
SHOW_CANCEL_BUTTON = False
SHOW_MANAGE_PYTHON_BUTTON = False
SHOW_DETAIL_COPY_OPEN_BUTTONS = False
SHOW_COMMAND_COPY_BUTTON = True
SHOW_FILE_ACTION_BUTTONS = False
SHOW_EXIT_BUTTON = False
REFRESH_BUTTON_NEXT_TO_TERMINAL = True
SHELL_COMBO_WIDTH = 22
SHELL_COMBO_IPADY = 3
SHELL_COMBO_DROPDOWN_FONT_SIZE = UI_FONT_SIZE + 3
SHOW_CREATE_ROOT_SELECTOR = False
PYTHON_VERSION_LABEL = "Python 版本（可输入）"
PYTHON_VERSION_COMBO_EDITABLE = True
ENV_ORDER_FILENAME = ".uv-env-manager-order"
TREE_CHAR_PIXEL_WIDTH = 8
TREE_COLUMN_CHARS = {"name": 10, "version": 10, "path": 80}
TREE_COLUMN_WIDTHS = {key: value * TREE_CHAR_PIXEL_WIDTH for key, value in TREE_COLUMN_CHARS.items()}
TREE_ROW_HEIGHT = 38
TREE_VISIBLE_ROWS = 4
ENV_LIST_COLUMNS = ("version", "status")
DETAIL_FIELD_LABELS = ("Python 版本", "存储路径", "创建日期")
ENV_ACTION_LABELS = ("打开终端", "删除环境")
SHELL_OPTIONS = {
    "pwsh": "PowerShell 7 (pwsh)",
    "powershell": "Windows PowerShell 5.1",
    "cmd": "Command Prompt",
    "tabby-clink": "Tabby / Clink",
}
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


@dataclass(frozen=True)
class EnvInfo:
    name: str
    path: Path
    python_path: Path
    python_version: str


@dataclass(frozen=True)
class ShellLaunch:
    executable: str
    args: list[str] | str
    cwd: Path
    display_command: str
    follow_up_args: tuple[tuple[str, ...], ...] = field(default_factory=tuple)
    follow_up_delay_seconds: float = 0.8


@dataclass(frozen=True)
class WindowGeometry:
    width: int
    height: int
    x: int
    y: int

    def to_tk(self) -> str:
        return f"{self.width}x{self.height}+{self.x}+{self.y}"


def hidden_subprocess_kwargs() -> dict[str, int]:
    if CREATE_NO_WINDOW:
        return {"creationflags": CREATE_NO_WINDOW}
    return {}


def compute_initial_geometry(screen_width: int, screen_height: int) -> WindowGeometry:
    width = min(TARGET_WINDOW_WIDTH, max(760, screen_width - 80))
    height = min(TARGET_WINDOW_HEIGHT, max(520, screen_height - 80))
    x = max(0, (screen_width - width) // 2)
    y = max(0, (screen_height - height) // 2)
    return WindowGeometry(width=width, height=height, x=x, y=y)


def validate_env_name(name: str) -> str:
    value = name.strip()
    if not value:
        raise ValueError("环境名不能为空。")
    if value in {".", ".."}:
        raise ValueError("环境名不能是 . 或 ..。")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value):
        raise ValueError("环境名只能包含字母、数字、点、下划线和短横线，并且必须以字母或数字开头。")
    return value


def discover_envs(root: Path = DEFAULT_ENV_ROOT) -> list[EnvInfo]:
    if not root.exists():
        return []

    envs: list[EnvInfo] = []
    for item in sorted(root.iterdir(), key=lambda path: path.name.lower()):
        if not item.is_dir():
            continue

        python_path = item / "Scripts" / "python.exe"
        pyvenv_cfg = item / "pyvenv.cfg"
        if not pyvenv_cfg.exists():
            continue

        envs.append(
            EnvInfo(
                name=item.name,
                path=item,
                python_path=python_path,
                python_version=read_python_version(python_path, pyvenv_cfg),
            )
        )
    return envs


def env_order_path(root: Path = DEFAULT_ENV_ROOT) -> Path:
    return root / ENV_ORDER_FILENAME


def read_env_order(root: Path = DEFAULT_ENV_ROOT) -> list[str]:
    try:
        return [line.strip() for line in env_order_path(root).read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError:
        return []


def write_env_order(root: Path, names: list[str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    env_order_path(root).write_text("\n".join(names) + ("\n" if names else ""), encoding="utf-8")


def apply_env_order(envs: list[EnvInfo], order: list[str]) -> list[EnvInfo]:
    by_name = {env.name: env for env in envs}
    result: list[EnvInfo] = []
    seen: set[str] = set()
    for name in order:
        env = by_name.get(name)
        if env is None or name in seen:
            continue
        result.append(env)
        seen.add(name)
    result.extend(env for env in envs if env.name not in seen)
    return result


def move_env_order(order: list[str], selected_name: str, direction: int) -> list[str]:
    names = order.copy()
    if selected_name not in names:
        return names
    old_index = names.index(selected_name)
    new_index = min(max(old_index + direction, 0), len(names) - 1)
    if new_index == old_index:
        return names
    names.insert(new_index, names.pop(old_index))
    return names


def selected_iid_for_envs(envs: list[EnvInfo], current_name: str | None) -> str | None:
    if not envs:
        return None
    if current_name:
        for index, env in enumerate(envs):
            if env.name == current_name:
                return str(index)
    return "0"


def format_env_created_date(env_path: Path) -> str:
    try:
        return time.strftime("%Y-%m-%d", time.localtime(env_path.stat().st_ctime))
    except OSError:
        return "unknown"


def read_python_version(python_path: Path, pyvenv_cfg: Path) -> str:
    if python_path.exists() and python_path.stat().st_size > 0:
        try:
            result = subprocess.run(
                [str(python_path), "--version"],
                text=True,
                capture_output=True,
                timeout=5,
                check=False,
                **hidden_subprocess_kwargs(),
            )
            output = (result.stdout or result.stderr).strip()
            if output.startswith("Python "):
                return output.removeprefix("Python ").strip()
        except Exception:
            pass

    return read_pyvenv_cfg_version(pyvenv_cfg)


def read_pyvenv_cfg_version(pyvenv_cfg: Path) -> str:
    try:
        for line in pyvenv_cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip().lower() == "version":
                return value.strip()
    except OSError:
        pass
    return "unknown"


def uv_executable() -> str:
    for candidate in UV_EXE_CANDIDATES:
        if candidate.exists():
            return str(candidate)
    return shutil.which("uv") or "uv"


def build_create_command(root: Path, name: str, python_version: str) -> list[str]:
    env_name = validate_env_name(name)
    return [uv_executable(), "venv", str(root / env_name), "--python", python_version.strip()]


def decode_process_output(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    encodings = ["utf-8", locale.getpreferredencoding(False), "mbcs"]
    for encoding in dict.fromkeys(encodings):
        try:
            return value.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return value.decode("utf-8", errors="replace")


def should_retry_uv_create(stderr: str) -> bool:
    retry_markers = (
        "Failed to update Windows PE resources",
        "os error -2147024891",
        "Access is denied",
        "拒绝访问",
    )
    return any(marker in stderr for marker in retry_markers)


def ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def ps_double_quote(value: str) -> str:
    return '"' + value.replace('`', '``').replace('"', '`"') + '"'


def cmd_quote(value: str) -> str:
    return '"' + value.replace('"', '\\"') + '"'


def format_command_for_display(args: list[str]) -> str:
    return " ".join(ps_quote(arg) if re.search(r"\s", arg) else arg for arg in args)


def build_activation_command(env_path: Path, env_name: str) -> str:
    activate = env_path / "Scripts" / "Activate.ps1"
    return (
        f"& {ps_quote(str(activate))}; "
        f"Write-Host {ps_quote('已激活环境: ' + env_name)} -ForegroundColor Green; "
        f"Write-Host {ps_quote('输入 deactivate 或关闭窗口退出环境。')} -ForegroundColor DarkGray"
    )


def build_cmd_activation_command(env_path: Path, workdir: Path) -> str:
    activate = env_path / "Scripts" / "activate.bat"
    return f"cd /d {cmd_quote(str(workdir))} && {cmd_quote(str(activate))}"


def build_delete_command(env_path: Path) -> str:
    return f"Remove-Item -LiteralPath {ps_quote(str(env_path))} -Recurse -Force"


def build_open_directory_command(env_path: Path) -> list[str]:
    return ["explorer.exe", str(env_path)]


def resolve_env_path(root: Path, env_path: Path) -> Path:
    resolved_root = root.resolve()
    resolved_env = env_path.resolve()
    try:
        resolved_env.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("环境路径必须位于环境根目录内。") from exc
    if resolved_env == resolved_root:
        raise ValueError("不能把环境根目录当作虚拟环境删除。")
    if resolved_env.parent != resolved_root:
        raise ValueError("只允许删除环境根目录下的一级虚拟环境。")
    return resolved_env


def delete_env(root: Path, env: EnvInfo) -> None:
    target = resolve_env_path(root, env.path)
    if not (target / "pyvenv.cfg").exists():
        raise ValueError("目标目录不是可识别的虚拟环境。")
    shutil.rmtree(target)


def read_tabby_context_command() -> str | None:
    registry_paths = [
        r"Software\Classes\Directory\Background\shell\Tabby\command",
        r"Software\Classes\Directory\shell\Tabby\command",
    ]
    for registry_path in registry_paths:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_path) as key:
                value, _kind = winreg.QueryValueEx(key, "")
                if value:
                    return str(value)
        except OSError:
            continue
    return None


def parse_tabby_executable(command: str | None) -> Path:
    if command:
        match = re.match(r'^"?(.+?Tabby\.exe)"?\s+open\s+', command, flags=re.IGNORECASE)
        if match:
            return Path(match.group(1))
    return DEFAULT_TABBY_EXE


def tabby_executable() -> Path:
    exe = parse_tabby_executable(read_tabby_context_command())
    if exe.exists():
        return exe
    return DEFAULT_TABBY_EXE


def build_shell_launch_command(
    env: EnvInfo,
    shell_id: str,
    workdir: Path = DEFAULT_WORKDIR,
    tabby_exe: Path | None = None,
) -> ShellLaunch:
    shell = shell_id if shell_id in SHELL_OPTIONS or shell_id == "cmd-clink" else "pwsh"
    if shell in {"pwsh", "powershell"}:
        executable = "pwsh.exe" if shell == "pwsh" else str(WINDOWS_POWERSHELL_EXE)
        command = build_activation_command(env.path, env.name) + f"; Set-Location -LiteralPath {ps_quote(str(workdir))}"
        args = [executable, "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", command]
        display = " ".join([executable, "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", ps_quote(command)])
        return ShellLaunch(executable=executable, args=args, cwd=workdir, display_command=display)

    activate = env.path / "Scripts" / "activate.bat"
    if shell == "tabby-clink":
        exe = str(tabby_exe or tabby_executable())
        command = build_cmd_activation_command(env.path, workdir)
        args = f"{cmd_quote(exe)} run cmd.exe /d /k {command}"
        display = f"& {ps_quote(exe)} run cmd.exe /d /k {ps_quote(command)}"
        return ShellLaunch(
            executable=exe,
            args=args,
            cwd=workdir,
            display_command=display,
        )

    if shell == "cmd-clink":
        command = f"cd /d {cmd_quote(str(workdir))} && where clink >nul 2>nul && clink inject & {cmd_quote(str(activate))}"
    else:
        command = build_cmd_activation_command(env.path, workdir)
    args = f"cmd.exe /d /k {command}"
    display = f"cmd.exe /k {ps_quote(command)}"
    return ShellLaunch(executable="cmd.exe", args=args, cwd=workdir, display_command=display)


def create_env(root: Path, name: str, python_version: str) -> subprocess.CompletedProcess[str]:
    env_name = validate_env_name(name)
    target = root / env_name
    if target.exists():
        raise FileExistsError(f"环境已存在: {target}")

    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".uv-env-manager-", dir=root, ignore_cleanup_errors=True) as tmp:
        env = os.environ.copy()
        env.pop("UV_NO_MANAGED_PYTHON", None)
        env.pop("UV_PYTHON_DOWNLOADS", None)
        env["TEMP"] = tmp
        env["TMP"] = tmp

        command = build_create_command(root, env_name, python_version)
        last_result: subprocess.CompletedProcess[str] | None = None
        for attempt in range(2):
            raw_result = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                env=env,
                **hidden_subprocess_kwargs(),
            )
            result = subprocess.CompletedProcess(
                raw_result.args,
                raw_result.returncode,
                stdout=decode_process_output(raw_result.stdout),
                stderr=decode_process_output(raw_result.stderr),
            )
            last_result = result
            if result.returncode == 0:
                return result
            if attempt == 0 and should_retry_uv_create(result.stderr):
                if target.exists() and not (target / "pyvenv.cfg").exists():
                    shutil.rmtree(target, ignore_errors=True)
                time.sleep(0.8)
                continue
            return result
    assert last_result is not None
    return last_result


def open_activated_shell(env: EnvInfo) -> None:
    command = build_activation_command(env.path, env.name)
    subprocess.Popen(
        ["powershell.exe", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", command],
        cwd=str(env.path),
    )


def run_shell_launch(launch: ShellLaunch) -> None:
    subprocess.Popen(launch.args, cwd=str(launch.cwd))
    for follow_up in launch.follow_up_args:
        time.sleep(launch.follow_up_delay_seconds)
        subprocess.Popen(list(follow_up), cwd=str(launch.cwd), **hidden_subprocess_kwargs())


def list_uv_python_versions() -> list[str]:
    try:
        result = subprocess.run(
            ["uv", "python", "list"],
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
            **hidden_subprocess_kwargs(),
        )
    except OSError:
        return DEFAULT_CREATE_VERSIONS.copy()

    versions: set[str] = set()
    for line in result.stdout.splitlines():
        if "+freethreaded" in line:
            continue
        match = re.search(r"cpython-(\d+)\.(\d+)\.(\d+)-", line)
        if not match:
            continue
        major, minor, patch = (int(part) for part in match.groups())
        if "b" in line or "a" in line or "rc" in line:
            continue
        versions.add(f"{major}.{minor}")

    if not versions:
        return DEFAULT_CREATE_VERSIONS.copy()
    return sorted(versions, key=lambda value: tuple(int(part) for part in value.split(".")), reverse=True)


class EnvManagerApp:
    def __init__(self, root: tk.Tk, env_root: Path = DEFAULT_ENV_ROOT, workdir: Path = DEFAULT_WORKDIR) -> None:
        self.root = root
        self.env_root = env_root
        self.workdir = workdir
        self.envs: list[EnvInfo] = []

        root.title(APP_WINDOW_TITLE)
        geometry = compute_initial_geometry(root.winfo_screenwidth(), root.winfo_screenheight())
        root.geometry(geometry.to_tk())
        root.minsize(min(1000, geometry.width), min(650, geometry.height))

        self.status_var = tk.StringVar(value="就绪")
        self.name_var = tk.StringVar()
        self.python_var = tk.StringVar(value="3.14")
        self.create_root_var = tk.StringVar(value=str(self.env_root))
        self.shell_var = tk.StringVar(value="pwsh")
        self.detail_var = tk.StringVar(value="选择一个环境查看详情。")
        self.hero_env_var = tk.StringVar(value="环境：-")
        self.detail_python_var = tk.StringVar(value="-")
        self.detail_path_var = tk.StringVar(value="-")
        self.detail_created_var = tk.StringVar(value="-")

        self._configure_style()
        self._build_ui()
        self._wire_events()
        self.refresh()

    def _configure_style(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.root.configure(bg="#eef5f9")
        self.root.option_add("*TCombobox*Listbox.font", f"{{Segoe UI}} {SHELL_COMBO_DROPDOWN_FONT_SIZE}")
        style.configure("App.TFrame", background="#eef5f9")
        style.configure("Sidebar.TFrame", background="#e6f1f7")
        style.configure("Card.TFrame", background="#ffffff", relief="flat")
        style.configure("Title.TLabel", background="#eef5f9", foreground="#111827", font=("Segoe UI", UI_FONT_SIZE + 10, "bold"))
        style.configure("Brand.TLabel", background="#e6f1f7", foreground="#111827", font=("Segoe UI", UI_FONT_SIZE + 5, "bold"))
        style.configure("Logo.TLabel", background="#e6f1f7", foreground="#2f6f9f", font=("Segoe UI", UI_FONT_SIZE + 16, "bold"))
        style.configure("Subtitle.TLabel", background="#eef5f9", foreground="#607089", font=("Segoe UI", UI_FONT_SIZE))
        style.configure("SidebarText.TLabel", background="#e6f1f7", foreground="#111827", font=("Segoe UI", UI_FONT_SIZE, "bold"))
        style.configure("CardTitle.TLabel", background="#ffffff", foreground="#172033", font=("Segoe UI", UI_FONT_SIZE + 1, "bold"))
        style.configure("Body.TLabel", background="#ffffff", foreground="#334155", font=("Segoe UI", UI_FONT_SIZE))
        style.configure("Muted.TLabel", background="#ffffff", foreground="#64748b", font=("Segoe UI", UI_FONT_SIZE - 1))
        style.configure("Status.TLabel", background="#eef5f9", foreground="#334155", font=("Segoe UI", UI_FONT_SIZE - 1))
        style.configure("Ready.TLabel", background="#e6f1f7", foreground="#22a447", font=("Segoe UI", UI_FONT_SIZE - 1))
        style.configure("TButton", font=("Segoe UI", UI_FONT_SIZE), padding=(10, 7))
        style.configure("TCombobox", font=("Segoe UI", UI_FONT_SIZE), padding=(10, 7))
        style.configure("Primary.TButton", font=("Segoe UI", UI_FONT_SIZE, "bold"), padding=(12, 8), background="#0f7ec2", foreground="#ffffff")
        style.configure("Accent.TButton", font=("Segoe UI", UI_FONT_SIZE, "bold"), padding=(12, 8), background="#1976b9", foreground="#ffffff")
        style.configure("Danger.TButton", font=("Segoe UI", UI_FONT_SIZE, "bold"), padding=(12, 8), background="#cf2e2e", foreground="#ffffff")
        style.configure("SoftDanger.TButton", font=("Segoe UI", UI_FONT_SIZE), padding=(10, 7), background="#fff1f2", foreground="#9f1239")
        style.configure("Treeview", rowheight=TREE_ROW_HEIGHT, font=("Segoe UI", UI_FONT_SIZE), background="#f8fbfd", fieldbackground="#f8fbfd")
        style.configure("Treeview.Heading", font=("Segoe UI", UI_FONT_SIZE - 1, "bold"))

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, style="App.TFrame")
        container.pack(fill=tk.BOTH, expand=True)

        sidebar = ttk.Frame(container, style="Sidebar.TFrame", width=SIDEBAR_WIDTH, padding=(16, 14))
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)

        brand = ttk.Frame(sidebar, style="Sidebar.TFrame")
        brand.pack(fill=tk.X)
        ttk.Label(brand, text="UV", style="Logo.TLabel").pack(side=tk.LEFT)
        ttk.Label(brand, text=APP_BRAND_TEXT, style="Brand.TLabel").pack(side=tk.LEFT, padx=(8, 0))

        list_header = ttk.Frame(sidebar, style="Sidebar.TFrame")
        list_header.pack(fill=tk.X)
        ttk.Label(list_header, text="所有虚拟环境", style="SidebarText.TLabel").pack(side=tk.LEFT)
        ttk.Button(list_header, text="↑ 上移", command=lambda: self.move_selected_env(-1)).pack(side=tk.RIGHT)
        ttk.Button(list_header, text="↓ 下移", command=lambda: self.move_selected_env(1)).pack(side=tk.RIGHT, padx=(0, 6))

        self.tree = ttk.Treeview(sidebar, columns=ENV_LIST_COLUMNS, show="tree headings", selectmode="browse", height=TREE_VISIBLE_ROWS)
        self.tree.heading("#0", text="环境")
        self.tree.heading("version", text="Python")
        self.tree.heading("status", text="状态")
        self.tree.column("#0", width=132, minwidth=110, anchor=tk.W, stretch=False)
        self.tree.column("version", width=62, minwidth=56, anchor=tk.W, stretch=False)
        self.tree.column("status", width=58, minwidth=54, anchor=tk.CENTER, stretch=True)
        self.tree.pack(fill=tk.X, pady=(10, 0))

        create_panel = ttk.Frame(sidebar, style="Card.TFrame", padding=(12, 12))
        create_panel.pack(fill=tk.X, pady=(14, 0))
        ttk.Label(create_panel, text="创建新环境", style="CardTitle.TLabel").pack(anchor=tk.W)
        ttk.Label(create_panel, text="环境名称", style="Body.TLabel").pack(anchor=tk.W, pady=(10, 0))
        self.name_entry = ttk.Entry(create_panel, textvariable=self.name_var)
        self.name_entry.pack(fill=tk.X, pady=(4, 10))
        ttk.Label(create_panel, text=PYTHON_VERSION_LABEL, style="Body.TLabel").pack(anchor=tk.W)
        self.python_combo = ttk.Combobox(
            create_panel,
            textvariable=self.python_var,
            values=list_uv_python_versions(),
            state="normal" if PYTHON_VERSION_COMBO_EDITABLE else "readonly",
        )
        self.python_combo.pack(fill=tk.X, pady=(4, 10))
        buttons = ttk.Frame(create_panel, style="Card.TFrame")
        buttons.pack(fill=tk.X)
        ttk.Button(buttons, text="创建", style="Accent.TButton", command=self.create_selected).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(buttons, text="删除环境", style="Danger.TButton", command=self.delete_selected).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 0))

        ttk.Label(sidebar, text="● 就绪", style="Ready.TLabel").pack(side=tk.BOTTOM, anchor=tk.W)

        work = ttk.Frame(container, style="App.TFrame", padding=(14, 18, 14, 10))
        work.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        content = ttk.Frame(work, style="App.TFrame")
        content.pack(fill=tk.BOTH, expand=True)

        main = ttk.Frame(content, style="App.TFrame")
        main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ttk.Label(main, textvariable=self.hero_env_var, style="Title.TLabel").pack(anchor=tk.W, pady=(4, 16))

        detail_card = ttk.Frame(main, style="Card.TFrame", padding=(14, 12))
        detail_card.pack(fill=tk.X)
        ttk.Label(detail_card, text="环境详情", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=3, sticky=tk.W, pady=(0, 12))
        for row, (label, value_var) in enumerate(
            (
                ("Python 版本", self.detail_python_var),
                ("存储路径", self.detail_path_var),
                ("创建日期", self.detail_created_var),
            ),
            start=1,
        ):
            ttk.Label(detail_card, text=label, style="Body.TLabel").grid(row=row, column=0, sticky=tk.W, pady=4)
            ttk.Label(detail_card, textvariable=value_var, style="Body.TLabel").grid(row=row, column=1, sticky=tk.W, padx=(28, 0), pady=4)
        detail_card.columnconfigure(1, weight=1)

        actions = ttk.Frame(main, style="App.TFrame")
        actions.pack(fill=tk.X, pady=(10, 0))
        terminal_group = ttk.Frame(actions, style="Card.TFrame", padding=10)
        terminal_group.pack(side=tk.LEFT, fill=tk.X, expand=True)
        terminal_row = ttk.Frame(terminal_group, style="Card.TFrame")
        terminal_row.pack(fill=tk.X)
        ttk.Button(terminal_row, text="▸ 打开终端", style="Accent.TButton", command=self.activate_selected).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(terminal_row, text="⟳ 刷新", command=self.refresh).pack(side=tk.LEFT, padx=(8, 0))
        self.shell_combo = ttk.Combobox(
            terminal_row,
            textvariable=self.shell_var,
            values=list(SHELL_OPTIONS.keys()),
            width=SHELL_COMBO_WIDTH,
            state="readonly",
        )
        self.shell_combo.pack(side=tk.LEFT, padx=(6, 0), ipady=SHELL_COMBO_IPADY)

        command_card = ttk.Frame(main, style="Card.TFrame", padding=(14, 12))
        command_card.pack(fill=tk.X, pady=(56, 0))
        command_header = ttk.Frame(command_card, style="Card.TFrame")
        command_header.pack(fill=tk.X)
        ttk.Label(command_header, text="▸  快速 Shell 命令", style="CardTitle.TLabel").pack(side=tk.LEFT)
        ttk.Button(command_header, text="复制命令", command=self.copy_command).pack(side=tk.RIGHT)
        self.command_text = tk.Text(
            command_card, height=COMMAND_TEXT_HEIGHT, wrap=tk.WORD, font=("Cascadia Mono", UI_FONT_SIZE), relief=tk.FLAT, bg="#f7f8fb"
        )
        self.command_text.pack(fill=tk.X, pady=(10, 0))
        self.command_text.configure(state=tk.DISABLED)

        footer = ttk.Frame(work, style="App.TFrame")
        footer.pack(fill=tk.X, pady=(10, 0))
        ttk.Label(footer, textvariable=self.status_var, style="Status.TLabel").pack(side=tk.LEFT)

    def _wire_events(self) -> None:
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.update_selection_detail())
        self.tree.bind("<Double-1>", lambda _event: self.open_selected_directory())
        self.name_var.trace_add("write", lambda *_args: self.update_create_preview())
        self.python_var.trace_add("write", lambda *_args: self.update_create_preview())
        self.shell_var.trace_add("write", lambda *_args: self.update_selection_detail())

    def refresh(self) -> None:
        current_name = self.current_selected_name()
        self.envs = apply_env_order(discover_envs(self.env_root), read_env_order(self.env_root))
        self.tree.delete(*self.tree.get_children())
        for index, env in enumerate(self.envs):
            iid = str(index)
            self.tree.insert("", tk.END, iid=iid, text=f"🐍 {env.name}", values=(env.python_version, "● Ready"))
        selected_iid = selected_iid_for_envs(self.envs, current_name)
        if selected_iid is not None:
            self.tree.selection_set(selected_iid)
            self.tree.focus(selected_iid)
        self.status_var.set(f"发现 {len(self.envs)} 个环境。")
        self.update_selection_detail()

    def current_selected_name(self) -> str | None:
        selection = self.tree.selection() if hasattr(self, "tree") else ()
        if not selection:
            return None
        index = int(selection[0])
        if index >= len(self.envs):
            return None
        return self.envs[index].name

    def selected_env(self) -> EnvInfo | None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("未选择环境", "请先选择一个环境。")
            return None
        return self.envs[int(selection[0])]

    def set_command_preview(self, command: str) -> None:
        self.command_text.configure(state=tk.NORMAL)
        self.command_text.delete("1.0", tk.END)
        self.command_text.insert("1.0", command)
        self.command_text.configure(state=tk.DISABLED)

    def get_command_preview(self) -> str:
        return self.command_text.get("1.0", tk.END).strip()

    def copy_command(self) -> None:
        command = self.get_command_preview()
        if not command:
            self.status_var.set("没有可复制的命令。")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(command)
        self.status_var.set("命令已复制到剪贴板。")

    def copy_selected_path(self) -> None:
        env = self.selected_env()
        if env is None:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(str(env.path))
        self.status_var.set("环境路径已复制到剪贴板。")

    def focus_create_form(self) -> None:
        self.name_entry.focus_set()
        self.tree.selection_remove(*self.tree.selection())
        self.update_create_preview()

    def reset_create_form(self) -> None:
        self.name_var.set("")
        self.python_var.set("3.14")
        self.create_root_var.set(str(self.env_root))
        self.status_var.set("已清空创建表单。")

    def open_create_root_directory(self) -> None:
        path = Path(self.create_root_var.get().strip() or self.env_root)
        path.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(build_open_directory_command(path), **hidden_subprocess_kwargs())
        self.status_var.set(f"已打开存储路径: {path}")

    def show_python_versions_command(self) -> None:
        self.set_command_preview("uv python list")
        self.status_var.set("可复制命令查看 uv 管理的 Python 版本。")

    def open_selected_directory(self) -> None:
        env = self.selected_env()
        if env is None:
            return
        command = build_open_directory_command(env.path)
        subprocess.Popen(command, **hidden_subprocess_kwargs())
        self.set_command_preview(format_command_for_display(command))
        self.status_var.set(f"已打开目录: {env.path}")

    def move_selected_env(self, direction: int) -> None:
        env = self.selected_env()
        if env is None:
            return
        order = [item.name for item in self.envs]
        new_order = move_env_order(order, env.name, direction)
        if new_order == order:
            self.status_var.set("顺序未改变。")
            return
        write_env_order(self.env_root, new_order)
        self.refresh()
        self.status_var.set(f"已调整顺序: {env.name}")

    def update_selection_detail(self) -> None:
        selection = self.tree.selection()
        if not selection:
            self.detail_var.set("选择一个环境查看详情。")
            self.hero_env_var.set("环境：-")
            self.detail_python_var.set("-")
            self.detail_path_var.set("-")
            self.detail_created_var.set("-")
            self.update_create_preview()
            return
        env = self.envs[int(selection[0])]
        self.hero_env_var.set(f"🐍  环境： {env.name}")
        self.detail_python_var.set(env.python_version)
        self.detail_path_var.set(str(env.path))
        self.detail_created_var.set(format_env_created_date(env.path))
        self.detail_var.set(f"名称: {env.name}\nPython: {env.python_version}\n路径: {env.path}")
        launch = build_shell_launch_command(env, self.shell_var.get(), self.workdir)
        self.set_command_preview(launch.display_command)

    def update_create_preview(self) -> None:
        if self.tree.selection():
            return
        name = self.name_var.get().strip()
        python_version = self.python_var.get().strip()
        if not name or not python_version:
            self.set_command_preview("选择环境可查看激活命令；输入名称和 Python 版本可查看创建命令。")
            return
        try:
            command = build_create_command(self.env_root, name, python_version)
        except ValueError as exc:
            self.set_command_preview(str(exc))
            return
        self.set_command_preview(format_command_for_display(command))

    def create_selected(self) -> None:
        name = self.name_var.get()
        python_version = self.python_var.get().strip()
        create_root = Path(self.create_root_var.get().strip() or self.env_root)
        try:
            validate_env_name(name)
            if not python_version:
                raise ValueError("请选择或输入 Python 版本。")
        except ValueError as exc:
            messagebox.showerror("创建失败", str(exc))
            return

        self.status_var.set("正在创建环境...")
        self.root.update_idletasks()
        try:
            result = create_env(create_root, name, python_version)
        except Exception as exc:
            messagebox.showerror("创建失败", str(exc))
            self.status_var.set("创建失败。")
            return

        if result.returncode != 0:
            message = (result.stderr or result.stdout or "uv venv 执行失败。").strip()
            messagebox.showerror("创建失败", message)
            self.status_var.set("创建失败。")
            return

        self.name_var.set("")
        self.refresh()
        self.status_var.set(f"环境已创建: {name.strip()}")

    def activate_selected(self) -> None:
        env = self.selected_env()
        if env is None:
            return
        launch = build_shell_launch_command(env, self.shell_var.get(), self.workdir)
        if self.shell_var.get() in {"pwsh", "powershell"} and not (env.path / "Scripts" / "Activate.ps1").exists():
            messagebox.showerror("切换失败", f"找不到激活脚本: {env.path / 'Scripts' / 'Activate.ps1'}")
            return
        if self.shell_var.get() in {"cmd", "cmd-clink", "tabby-clink"} and not (env.path / "Scripts" / "activate.bat").exists():
            messagebox.showerror("切换失败", f"找不到激活脚本: {env.path / 'Scripts' / 'activate.bat'}")
            return
        run_shell_launch(launch)
        self.set_command_preview(launch.display_command)
        self.status_var.set(f"已用 {SHELL_OPTIONS.get(self.shell_var.get(), 'pwsh')} 打开并激活: {env.name}")

    def delete_selected(self) -> None:
        env = self.selected_env()
        if env is None:
            return
        command = build_delete_command(env.path)
        self.set_command_preview(command)
        confirmed = messagebox.askyesno(
            "确认删除虚拟环境",
            f"将永久删除环境：{env.name}\n\n路径：{env.path}\n\n此操作不可恢复。是否继续？",
            icon=messagebox.WARNING,
        )
        if not confirmed:
            self.status_var.set("已取消删除。")
            return
        try:
            delete_env(self.env_root, env)
        except Exception as exc:
            messagebox.showerror("删除失败", str(exc))
            self.status_var.set("删除失败。")
            return
        write_env_order(self.env_root, [item.name for item in self.envs if item.name != env.name])
        self.refresh()
        self.status_var.set(f"已删除环境: {env.name}")


def self_check() -> int:
    print(f"env root: {DEFAULT_ENV_ROOT}")
    print(f"uv versions: {', '.join(list_uv_python_versions())}")
    envs = discover_envs(DEFAULT_ENV_ROOT)
    print(f"env count: {len(envs)}")
    for env in envs:
        print(f"- {env.name}: Python {env.python_version} -> {env.path}")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--self-check"]:
        return self_check()

    root = tk.Tk()
    EnvManagerApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
