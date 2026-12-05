"""在 APK 的源码范围内冷启动，避免开发机完整源码掩盖 Android 漏包。"""
import ast
import fnmatch
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
ENTRY = ROOT / "Android/app/src/main/python/android_task.py"


@pytest.fixture
def packaged_project(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    # 本地构建后也可直接检查 Gradle 实际生成的 project.zip。
    archive = os.environ.get("M7A_ANDROID_PROJECT_ZIP")
    if archive:
        with ZipFile(archive) as source:
            source.extractall(workspace)
        return workspace

    # 普通 Python CI 无需安装 Android SDK；直接使用构建文件的同一组打包规则。
    gradle = (ROOT / "Android/app/build.gradle").read_text(encoding="utf-8")
    block = re.search(r"    from\(repo\) \{\n(.*?)\n    }", gradle, re.S)
    assert block is not None
    rules = {"include": [], "exclude": []}
    for line in block[1].splitlines():
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        rule = re.fullmatch(r"\s*(include|exclude) (.*)", line)
        assert rule is not None, f"未支持的打包规则：{line}"
        rules[rule[1]].extend(ast.literal_eval(f"[{rule[2]}]"))
    files = set()
    for pattern in rules["include"]:
        # Gradle 的目录 /** 包含文件，Path.glob 的末尾 ** 仅返回目录。
        files.update(ROOT.glob(pattern + "/*" if pattern.endswith("/**") else pattern))
    for source in files:
        relative = source.relative_to(ROOT)
        if not source.is_file() or any(fnmatch.fnmatchcase(relative.as_posix(), p) for p in rules["exclude"]):
            continue
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return workspace


SMOKE = r'''
import importlib.util
import json
import os
from pathlib import Path
import sys

# 二进制依赖使用宿主实现；项目模块全部在切换平台后从打包目录导入。
import cv2
import numpy
from PIL import Image
import requests
from ruamel.yaml import YAML

workspace, entry, task = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
os.chdir(workspace)
sys.path.insert(0, str(workspace))
sys.platform = "android"
spec = importlib.util.spec_from_file_location("android_task", entry)
android_task = importlib.util.module_from_spec(spec)
spec.loader.exec_module(android_task)

class ImportsReady(BaseException):
    pass

class Bridge:
    def isCancelled(self):
        return False

    def ocrStarting(self):
        from module.config import cfg
        from module.overview.plan import TOUCH, select_steps
        from module.overview.readings import save_reading
        from utils import paths

        assert paths.layout().root == workspace
        assert paths.layout().mode == "legacy"
        assert Path(paths.config_path()) == workspace / "config.yaml"
        assert Path(paths.logs_dir()) == workspace / "logs"
        # 日常编排和体力进度在进入游戏后才调用这些延迟依赖。
        select_steps(TOUCH, cfg, dict.fromkeys(TOUCH, lambda: True), touch=True)
        save_reading(cfg, "overview_power", 120)
        # routine 里延迟导入的兑换码和培养目标，连同它们读取的数据文件。
        from tasks.daily.buildtarget import BuildTarget
        from tasks.daily.redemption import Redemption, load_codes
        from tasks.touch.buildtarget import TouchDefaultHandler, TouchDropHandler
        assert isinstance(load_codes("assets/config/redemption_codes.json"), list)
        assert TouchDropHandler()._instance_drops
        assert TouchDefaultHandler()._valid_instance_names
        # 培养目标读完后会走真实通知入口，关闭推送也不能依赖 APK 外的模块。
        from tasks.base.base import Base
        Base.send_notification_with_screenshot("培养目标已读取", screenshot=Image.new("RGB", (1280, 720)))
        # The Android build must import the very same S2 decision modules as Windows.
        from tasks.weekly import currency_wars_strategy as strategy, currency_wars_equipment as equipment
        from tasks.touch.activity import scan_activity_labels
        assert strategy.resolve_strategy(strategy.A820_ANAXA) == strategy.A820_ANAXA
        assert strategy.LINEUPS[strategy.A820_ANAXA].a820
        assert equipment.A820_RECIPES[frozenset((equipment.RED_DIAMOND, "生命之花"))] == equipment.DREAM_EMBLEM
        assert not scan_activity_labels(()).confirmed
        from tasks.weekly.currency_wars import CurrencyWars
        from tasks.weekly.currency_wars_touch import action_target
        from tasks.touch.currency_wars import TouchCurrencyWars
        assert TouchCurrencyWars.ui_profile == "touch_720"
        assert callable(CurrencyWars.start)
        assert action_target(None, "back") is None
        # Experimental activity and kitchen adapters must also be importable from
        # the staged project, including their shared and lazily imported dependencies.
        # Do not register or run the unverified mobile tasks.
        from tasks.touch.activity_controller import run_activity
        from tasks.touch.activity_navigation import reopen_visible_event
        from tasks.touch.activity_receipt import execute_quota_batch
        from module.automation.adb_input import AdbInput
        from tools.kitchen_adb_controls import build_adb_dispatcher
        from tools.kitchen_controls import CookingAction
        from tools.kitchen_touch_controls import DispatchResult, send_cooking_action

        assert callable(run_activity)
        assert callable(reopen_visible_event)
        assert callable(execute_quota_batch)
        # A controller with no send_input method makes any accidental dispatch fail.
        dispatcher = build_adb_dispatcher(AdbInput(object()), cancelled=lambda: True)
        assert send_cooking_action(
            dispatcher, lambda action: None, CookingAction.TAKE_PLATE
        ) is DispatchResult.CANCELLED
        for name in ("tools.kitchen_controls", "tools.kitchen_touch_controls",
                     "tools.kitchen_adb_controls"):
            assert Path(sys.modules[name].__file__).resolve() == workspace / (
                name.replace(".", "/") + ".py"
            ), name
        from module.accounts.errors import AccountError
        account_error = AccountError("account_mismatch", "测试账号不符")
        class WrongAccountConfig:
            def set_value(self, key, value):
                raise account_error
        try:
            save_reading(WrongAccountConfig(), "overview_power", 120)
        except AccountError as error:
            assert error is account_error
        else:
            raise AssertionError("账号异常必须继续传播")
        for name, module in tuple(sys.modules.items()):
            if name.split(".")[0] in {"module", "tasks", "utils"}:
                file = getattr(module, "__file__", None)
                assert file is None or Path(file).is_relative_to(workspace), (name, file)
        assert "module.accounts.runtime" not in sys.modules
        raise ImportsReady()

    def log(self, time_ms, level, category, message, heading):
        print(message)

    def reportProgress(self, payload):
        pass

    def cleaning(self):
        pass

with (workspace / "assets/config/config.example.yaml").open(encoding="utf-8") as source:
    defaults = YAML(typ="safe").load(source)
settings = json.dumps({key: defaults[key] for key in android_task.SETTING_KEYS})
try:
    result = android_task.run(str(workspace), "test", 29, "10", "test", False, task,
                              settings, False, False, "zh_CN", Bridge())
except ImportsReady:
    print("Android imports ready:", task)
else:
    raise AssertionError(f"未能完成 Python 初始化：{result}")
'''


def cold_start(workspace, task):
    env = {key: value for key, value in os.environ.items()
           if key not in {"M7A_DATA_DIR", "M7A_SESSION_LAYOUT", "MARCH7TH_CONFIG_READONLY"}}
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", SMOKE, str(workspace), str(ENTRY), task],
        cwd=workspace, env=env, capture_output=True, text=True, encoding="utf-8", timeout=45,
    )


@pytest.mark.parametrize("task", ["ROUTINE", "DAILY", "POWER", "REDEEM", "CURRENCY_WARS"])
def test_packaged_android_tasks_finish_python_initialization(packaged_project, task):
    result = cold_start(packaged_project, task)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Android imports ready: {task}" in result.stdout


def test_missing_paths_cannot_fall_back_to_the_checkout(packaged_project):
    (packaged_project / "utils/paths.py").unlink()
    result = cold_start(packaged_project, "ROUTINE")
    assert result.returncode != 0
    assert "cannot import name 'paths'" in result.stderr


@pytest.mark.parametrize("path, missing", [
    ("tasks/touch/activity_receipt.py", "tasks.touch.activity_receipt"),
    ("tools/kitchen_touch_controls.py", "tools.kitchen_touch_controls"),
])
def test_missing_parity_dependency_cannot_fall_back_to_checkout(packaged_project, path, missing):
    (packaged_project / path).unlink()
    result = cold_start(packaged_project, "ROUTINE")
    assert result.returncode != 0
    assert "ModuleNotFoundError" in result.stdout + result.stderr
    assert missing in result.stdout + result.stderr


def test_packaged_reward_dialog_can_close_when_ocr_misses_footer(packaged_project, monkeypatch):
    from PIL import Image
    from tasks.touch.currency_wars import TouchFrame
    from tasks.weekly import currency_wars_ui as ui

    image = Image.new("RGB", (1920, 1080), "#303030")
    with Image.open(ROOT / "assets/images/zh_CN/base/click_close.png") as icon:
        image.paste(icon.convert("RGB"), (815, 890))
    monkeypatch.chdir(packaged_project)
    ui.template.cache_clear()
    try:
        frame = TouchFrame(image.resize((1280, 720)), (ui.Label("获得物品", (950, 425)),))
        assert frame.page == ui.Page.REWARD_RECEIPT
        assert frame.reward_close() is not None
    finally:
        ui.template.cache_clear()
