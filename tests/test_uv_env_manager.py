import tempfile
import tkinter as tk
import unittest
from unittest import mock
from pathlib import Path

import uv_env_manager as app


class EnvManagerTests(unittest.TestCase):
    def env(self, name: str, version: str = "3.11.15") -> app.EnvInfo:
        return app.EnvInfo(
            name=name,
            path=Path(rf"C:\Users\Administrator\.venvs\{name}"),
            python_path=Path(rf"C:\Users\Administrator\.venvs\{name}\Scripts\python.exe"),
            python_version=version,
        )

    def test_discover_envs_reads_pyvenv_cfg_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = root / "pyexe"
            scripts = env / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "python.exe").write_text("", encoding="utf-8")
            (env / "pyvenv.cfg").write_text("version = 3.11.15\n", encoding="utf-8")

            result = app.discover_envs(root)

            self.assertEqual(len(result), 1)
            self.assertEqual(result[0].name, "pyexe")
            self.assertEqual(result[0].python_version, "3.11.15")
            self.assertEqual(result[0].path, env)

    def test_validate_env_name_rejects_path_traversal(self):
        for name in ("..", "../bad", "bad/name", "bad\\name", "", " "):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    app.validate_env_name(name)

    def test_build_create_command_uses_uv_and_target_path(self):
        command = app.build_create_command(Path(r"C:\Users\Administrator\.venvs"), "demo", "3.14")

        self.assertEqual(command[1:], ["venv", r"C:\Users\Administrator\.venvs\demo", "--python", "3.14"])
        self.assertTrue(command[0].endswith("uv.exe") or command[0] == "uv")

    def test_decode_process_output_handles_non_default_console_bytes(self):
        self.assertIn("Using CPython", app.decode_process_output(b"Using CPython 3.14.6\n"))
        self.assertIsInstance(app.decode_process_output(b"\xff\xfe\xfd"), str)

    def test_create_env_retries_windows_pe_resource_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []

            def fake_run(*args, **kwargs):
                calls.append((args, kwargs))
                if len(calls) == 1:
                    return app.subprocess.CompletedProcess(
                        args[0],
                        2,
                        stdout=b"",
                        stderr=b"error: Failed to update Windows PE resources: uv-trampoline.exe\nCaused by: os error -2147024891",
                    )
                return app.subprocess.CompletedProcess(args[0], 0, stdout=b"", stderr=b"created")

            with mock.patch.object(app.subprocess, "run", side_effect=fake_run):
                result = app.create_env(Path(tmp), "retrydemo", "3.14")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][1]["stdout"], app.subprocess.PIPE)
        self.assertEqual(calls[0][1]["stderr"], app.subprocess.PIPE)
        self.assertNotIn("text", calls[0][1])

    def test_create_env_does_not_leave_fixed_temp_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def fake_run(*args, **kwargs):
                return app.subprocess.CompletedProcess(args[0], 0, stdout=b"created", stderr=b"")

            with mock.patch.object(app.subprocess, "run", side_effect=fake_run):
                result = app.create_env(root, "tmpcheck", "3.11")

            self.assertEqual(result.returncode, 0)
            self.assertFalse((root / "tmp").exists())
            self.assertEqual(list(root.glob(".uv-env-manager-*")), [])

    def test_build_activation_command_activates_selected_env(self):
        command = app.build_activation_command(Path(r"C:\Users\Administrator\.venvs\pyexe"), "pyexe")

        self.assertIn(r"C:\Users\Administrator\.venvs\pyexe\Scripts\Activate.ps1", command)
        self.assertIn("pyexe", command)

    def test_build_shell_launch_command_defaults_to_desktop_for_pwsh(self):
        env = app.EnvInfo(
            name="pyexe",
            path=Path(r"C:\Users\Administrator\.venvs\pyexe"),
            python_path=Path(r"C:\Users\Administrator\.venvs\pyexe\Scripts\python.exe"),
            python_version="3.11.15",
        )

        launch = app.build_shell_launch_command(env, "pwsh", Path(r"C:\Users\Administrator\Desktop"))

        self.assertEqual(launch.executable, "pwsh.exe")
        self.assertIn("-NoExit", launch.args)
        self.assertEqual(launch.cwd, Path(r"C:\Users\Administrator\Desktop"))
        self.assertIn(r"C:\Users\Administrator\.venvs\pyexe\Scripts\Activate.ps1", launch.display_command)

    def test_build_shell_launch_command_supports_cmd_clink(self):
        env = app.EnvInfo(
            name="pyexe",
            path=Path(r"C:\Users\Administrator\.venvs\pyexe"),
            python_path=Path(r"C:\Users\Administrator\.venvs\pyexe\Scripts\python.exe"),
            python_version="3.11.15",
        )

        launch = app.build_shell_launch_command(env, "cmd-clink", Path(r"C:\Users\Administrator\Desktop"))

        self.assertEqual(launch.executable, "cmd.exe")
        self.assertIn("clink inject", launch.display_command)
        self.assertIn(r"C:\Users\Administrator\.venvs\pyexe\Scripts\activate.bat", launch.display_command)

    def test_windows_powershell_uses_builtin_51_not_path_shim(self):
        env = app.EnvInfo(
            name="pyexe",
            path=Path(r"C:\Users\Administrator\.venvs\pyexe"),
            python_path=Path(r"C:\Users\Administrator\.venvs\pyexe\Scripts\python.exe"),
            python_version="3.11.15",
        )

        launch = app.build_shell_launch_command(env, "powershell", Path(r"C:\Users\Administrator\Desktop"))

        self.assertEqual(launch.executable, r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")

    def test_cmd_activation_starts_from_desktop_before_calling_activate(self):
        env = app.EnvInfo(
            name="pyexe",
            path=Path(r"C:\Users\Administrator\.venvs\pyexe"),
            python_path=Path(r"C:\Users\Administrator\.venvs\pyexe\Scripts\python.exe"),
            python_version="3.11.15",
        )

        launch = app.build_shell_launch_command(env, "cmd", Path(r"C:\Users\Administrator\Desktop"))

        expected_command = r'cd /d "C:\Users\Administrator\Desktop" && "C:\Users\Administrator\.venvs\pyexe\Scripts\activate.bat"'
        self.assertIsInstance(launch.args, str)
        self.assertEqual(launch.args, "cmd.exe /d /k " + expected_command)
        self.assertEqual(launch.display_command, "cmd.exe /k '" + expected_command + "'")

    def test_cmd_launch_command_runs_from_python_subprocess_without_quote_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / "probe"
            scripts = env_path / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "activate.bat").write_text('@set "UV_MANAGER_CMD_PROBE=1"\n', encoding="utf-8")

            env = app.EnvInfo("probe", env_path, scripts / "python.exe", "3.11")
            launch = app.build_shell_launch_command(env, "cmd", root)
            result = app.subprocess.run(
                launch.args.replace(" /k ", " /c ") + ' && if "%UV_MANAGER_CMD_PROBE%"=="1" exit /b 0 else exit /b 7',
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_tabby_clink_uses_open_here_then_runs_activation_script(self):
        env = app.EnvInfo(
            name="pyexe",
            path=Path(r"C:\Users\Administrator\.venvs\pyexe"),
            python_path=Path(r"C:\Users\Administrator\.venvs\pyexe\Scripts\python.exe"),
            python_version="3.11.15",
        )

        launch = app.build_shell_launch_command(
            env,
            "tabby-clink",
            Path(r"C:\Users\Administrator\Desktop"),
            tabby_exe=Path(r"C:\Program Files\Tabby\Tabby.exe"),
        )

        expected_command = r'cd /d "C:\Users\Administrator\Desktop" && "C:\Users\Administrator\.venvs\pyexe\Scripts\activate.bat"'
        self.assertEqual(launch.executable, r"C:\Program Files\Tabby\Tabby.exe")
        self.assertIsInstance(launch.args, str)
        self.assertEqual(
            launch.args,
            r'"C:\Program Files\Tabby\Tabby.exe" run cmd.exe /d /k ' + expected_command,
        )
        self.assertEqual(launch.follow_up_args, ())
        self.assertEqual(
            launch.display_command,
            r"& 'C:\Program Files\Tabby\Tabby.exe' run cmd.exe /d /k '" + expected_command + "'",
        )
        self.assertNotIn("paste", launch.display_command)

    def test_compute_initial_geometry_keeps_window_inside_screen(self):
        geometry = app.compute_initial_geometry(1366, 768)

        self.assertEqual(geometry.width, 1024)
        self.assertEqual(geometry.height, 576)

    def test_compute_initial_geometry_uses_more_vertical_space_on_1080p(self):
        geometry = app.compute_initial_geometry(1920, 1080)

        self.assertEqual(geometry.width, 1024)
        self.assertEqual(geometry.height, 576)

    def test_compute_initial_geometry_leaves_room_for_taskbar_on_960p(self):
        geometry = app.compute_initial_geometry(1707, 960)

        self.assertEqual(geometry.width, 1024)
        self.assertEqual(geometry.height, 576)

    def test_reference_layout_constants_match_three_panel_design(self):
        self.assertEqual(app.APP_BRAND_TEXT, "UV 管理器")
        self.assertEqual(app.APP_WINDOW_TITLE, "UV 管理器")
        self.assertEqual(app.SIDEBAR_WIDTH, 360)
        self.assertTrue(app.CREATE_PANEL_IN_SIDEBAR)
        self.assertEqual(app.DELETE_ENV_BUTTON_COUNT, 1)
        self.assertFalse(app.SHOW_CANCEL_BUTTON)
        self.assertFalse(app.SHOW_MANAGE_PYTHON_BUTTON)
        self.assertFalse(app.SHOW_DETAIL_COPY_OPEN_BUTTONS)
        self.assertTrue(app.SHOW_COMMAND_COPY_BUTTON)
        self.assertFalse(app.SHOW_FILE_ACTION_BUTTONS)
        self.assertFalse(app.SHOW_EXIT_BUTTON)
        self.assertTrue(app.REFRESH_BUTTON_NEXT_TO_TERMINAL)
        self.assertGreaterEqual(app.SHELL_COMBO_WIDTH, 22)
        self.assertGreaterEqual(app.SHELL_COMBO_DROPDOWN_FONT_SIZE, app.UI_FONT_SIZE + 3)
        self.assertFalse(app.SHOW_CREATE_ROOT_SELECTOR)
        self.assertLessEqual(app.TREE_ROW_HEIGHT, 38)
        self.assertEqual(app.TREE_VISIBLE_ROWS, 4)
        self.assertEqual(app.ENV_LIST_COLUMNS, ("version", "status"))
        self.assertEqual(app.DETAIL_FIELD_LABELS, ("Python 版本", "存储路径", "创建日期"))
        self.assertIn("打开终端", app.ENV_ACTION_LABELS)
        self.assertIn("删除环境", app.ENV_ACTION_LABELS)
        self.assertNotIn("浏览文件", app.ENV_ACTION_LABELS)
        self.assertNotIn("打开目录", app.ENV_ACTION_LABELS)
        self.assertGreaterEqual(app.UI_FONT_SIZE, 11)

    def test_compact_window_keeps_required_buttons_visible(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(app, "list_uv_python_versions", return_value=["3.11"]):
            root = tk.Tk()
            try:
                manager = app.EnvManagerApp(root, env_root=Path(tmp), workdir=Path(tmp))
                root.update()

                buttons = []

                def collect(widget):
                    if widget.winfo_class() == "TButton":
                        buttons.append((widget.cget("text"), bool(widget.winfo_ismapped())))
                    for child in widget.winfo_children():
                        collect(child)

                collect(root)
                status_stretch = bool(manager.tree.column("status", "stretch"))
            finally:
                root.destroy()

        visible = {text for text, is_visible in buttons if is_visible}
        removed = {"取消", "管理 Python 版本", "复制", "打开", "浏览文件", "打开目录", "退出", "📂"}

        self.assertTrue({"创建", "删除环境", "▸ 打开终端", "⟳ 刷新", "复制命令"}.issubset(visible))
        self.assertFalse(removed.intersection(visible))
        self.assertTrue(status_stretch)

    def test_shell_combobox_height_matches_action_buttons(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(app, "list_uv_python_versions", return_value=["3.11"]):
            root = tk.Tk()
            try:
                manager = app.EnvManagerApp(root, env_root=Path(tmp), workdir=Path(tmp))
                root.update()

                button_heights = []

                def collect(widget):
                    if widget.winfo_class() == "TButton" and widget.cget("text") in {"▸ 打开终端", "⟳ 刷新"}:
                        button_heights.append(widget.winfo_height())
                    for child in widget.winfo_children():
                        collect(child)

                collect(root)
                combo_height = manager.shell_combo.winfo_height()
            finally:
                root.destroy()

        self.assertGreaterEqual(combo_height, min(button_heights) - 4)
        self.assertLessEqual(combo_height, max(button_heights) + 4)

    def test_shell_combobox_dropdown_items_use_larger_font(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(app, "list_uv_python_versions", return_value=["3.11"]):
            root = tk.Tk()
            try:
                manager = app.EnvManagerApp(root, env_root=Path(tmp), workdir=Path(tmp))
                root.update()
                popdown = root.tk.call("ttk::combobox::PopdownWindow", str(manager.shell_combo))
                font_option = root.tk.call(f"{popdown}.f.l", "cget", "-font")
            finally:
                root.destroy()

        self.assertIn(str(app.SHELL_COMBO_DROPDOWN_FONT_SIZE), font_option)

    def test_layout_removes_large_title_and_uses_compact_spacing(self):
        self.assertFalse(app.SHOW_APP_TITLE)
        self.assertLessEqual(app.CONTAINER_PADDING, 10)
        self.assertLessEqual(app.CARD_PADDING, 10)
        self.assertLessEqual(app.COMMAND_TEXT_HEIGHT, 3)

    def test_default_selection_uses_first_env_when_previous_selection_missing(self):
        envs = [self.env("pyexe"), self.env("demo")]

        self.assertEqual(app.selected_iid_for_envs(envs, None), "0")
        self.assertEqual(app.selected_iid_for_envs(envs, "demo"), "1")
        self.assertIsNone(app.selected_iid_for_envs([], None))

    def test_move_env_order_changes_selected_item_position(self):
        order = ["alpha", "pyexe", "demo"]

        self.assertEqual(app.move_env_order(order, "demo", -1), ["alpha", "demo", "pyexe"])
        self.assertEqual(app.move_env_order(order, "alpha", 1), ["pyexe", "alpha", "demo"])
        self.assertEqual(app.move_env_order(order, "alpha", -1), order)

    def test_apply_env_order_keeps_custom_order_and_appends_new_envs(self):
        envs = [self.env("alpha"), self.env("demo"), self.env("pyexe")]

        result = app.apply_env_order(envs, ["pyexe", "missing"])

        self.assertEqual([env.name for env in result], ["pyexe", "alpha", "demo"])

    def test_build_open_directory_command_uses_explorer(self):
        command = app.build_open_directory_command(Path(r"C:\Users\Administrator\.venvs\pyexe"))

        self.assertEqual(command, ["explorer.exe", r"C:\Users\Administrator\.venvs\pyexe"])

    def test_create_version_combo_is_editable_and_not_limited_to_311_to_314(self):
        self.assertTrue(app.PYTHON_VERSION_COMBO_EDITABLE)
        self.assertIn("3.10", app.DEFAULT_CREATE_VERSIONS)
        self.assertIn("可输入", app.PYTHON_VERSION_LABEL)

    def test_build_delete_command_is_copyable_shell_command(self):
        command = app.build_delete_command(Path(r"C:\Users\Administrator\.venvs\demo"))

        self.assertEqual(command, r"Remove-Item -LiteralPath 'C:\Users\Administrator\.venvs\demo' -Recurse -Force")

    def test_resolve_env_path_rejects_paths_outside_env_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "envs"
            outside = Path(tmp) / "outside"
            root.mkdir()
            outside.mkdir()

            with self.assertRaises(ValueError):
                app.resolve_env_path(root, outside)


if __name__ == "__main__":
    unittest.main()
