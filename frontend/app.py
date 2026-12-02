"""Chainlit 入口：上传显微图 → 实跑（含环境检查）→ 轮询渲染 → 判别报告。

用法（在项目根执行）::

    chainlit run frontend/app.py -w

前端只读后端产物并调用 ``multi-view`` 命令行，不修改推理、计分与证据机制。
运行中的取消只终止前端持有的子进程进程树；case 终态由后端自行记录。
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import chainlit as cl

from frontend import artifacts, inputs, presentation
from frontend.runner import BackendRunner

try:  # 项目根即 paths 模块所在目录；导入失败也不影响只读回放。
    import paths
except Exception:  # noqa: BLE001 - 前端不依赖后端可导入性
    paths = None

PROJECT_ROOT = Path(getattr(paths, "PROJECT_ROOT", str(ROOT))).resolve()
DEFAULT_OUTPUT_ROOT = Path(getattr(paths, "RUN_RESULTS", str(PROJECT_ROOT / "运行结果"))).resolve()
# Chainlit 上传文件写入 <APP_ROOT>/.files/<session>，且只做单层 mkdir；
# 该目录被清理或首次运行时，父目录不存在会让上传接口直接报 FileNotFoundError。
APP_ROOT = Path(os.environ.get("CHAINLIT_APP_ROOT") or os.getcwd()).resolve()


def _ensure_upload_dir():
    """Chainlit 上传只做单层 mkdir；目录被清理后需在下次上传前重建父目录。"""
    (APP_ROOT / ".files").mkdir(parents=True, exist_ok=True)


_ensure_upload_dir()
UPLOAD_ROOT = PROJECT_ROOT / "frontend_runtime" / "uploads"
POLL_SECONDS = 1.0
STATUS_UPDATE_SECONDS = 4.0
MAX_FILES = 10
MAX_SIZE_MB = 25
ORPHAN_GRACE_SECONDS = 8.0
DEFAULT_RUN_TIMEOUT = 3600.0


def _detect_a_python():
    """按约定位置自动定位 A 解释器，避免要求用户手填。

    顺序：环境变量 ``TCM_A_PYTHON`` → Linux/Windows 的 vision venv。
    只有都不存在时才返回空串，由调用方提示用户。
    """
    for value in (os.environ.get("TCM_A_PYTHON", ""),
                  str(PROJECT_ROOT / ".venv/vision/bin/python"),
                  str(PROJECT_ROOT / ".venv/vision/Scripts/python.exe")):
        if not value:
            continue
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        if path.is_file():
            return str(path)
    return ""


DEFAULT_SETTINGS = {
    "a_python": _detect_a_python(),
    "agent_python": sys.executable,
    "output_root": str(DEFAULT_OUTPUT_ROOT),
    "run_timeout": str(int(DEFAULT_RUN_TIMEOUT)),
}


def _resolve(value):
    """空值返回 ``None``；相对路径按项目根解析（与后端 ``project_path`` 一致）。"""
    text = str(value or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def _settings():
    value = cl.user_session.get("settings")
    if not isinstance(value, dict):
        value = dict(DEFAULT_SETTINGS)
        cl.user_session.set("settings", value)
    return value


def _state():
    value = cl.user_session.get("state")
    if not isinstance(value, dict):
        value = {"emitted": set(), "running": False, "cancelled": False,
                 "runner": None, "case_root": None}
        cl.user_session.set("state", value)
    return value


def _output_root():
    return _resolve(_settings().get("output_root")) or DEFAULT_OUTPUT_ROOT


def _existing_cases(output_root, kind, subject):
    """记录启动前已存在的同名 case，避免把上一次的目录当成本次结果。"""
    root = Path(output_root)
    if not root.is_dir():
        return set()
    prefix = f"{kind}{subject}_"
    return {item.name for item in root.iterdir() if item.is_dir() and item.name.startswith(prefix)}


def _action(name, payload, label):
    return cl.Action(name=name, payload=payload, label=label)


def _answer(result):
    if not result:
        return ""
    if isinstance(result, dict):
        return str(result.get("output") or "").strip()
    return str(getattr(result, "output", "") or "").strip()


async def _emit_images(rows, emitted, settle):
    """按阶段/操作发送尚未展示的图片；同一操作的图片保持一组。"""
    for (stage, _operation), group in artifacts.group_images(rows, [], emitted):
        for start in range(0, len(group), 6):
            chunk = group[start:start + 6]
            elements = []
            for image in chunk:
                emitted.add(image["key"])
                if Path(image["path"]).is_file():
                    elements.append(cl.Image(path=image["path"], name=image["name"], display="inline"))
            caption = f"**{stage}**"
            label = artifacts.view_label(chunk)
            if label:
                caption += f" · {label}"
            caption += f" · {len(group)} 张"
            if len(group) > 6:
                caption += f"（第 {start // 6 + 1} 组）"
            if elements:
                await cl.Message(content=caption, elements=elements).send()
            await settle()


async def _emit_new(view, state, pause=0.0):
    """只追加尚未展示的步骤与图片，不重排既有内容。"""
    emitted = state["emitted"]

    async def settle():
        if pause:
            await asyncio.sleep(pause)

    if view["candidates"] and "candidates" not in emitted:
        async with cl.Step(name="候选提名 · A 三模型整图", type="retrieval") as step:
            step.output = presentation.candidates_markdown(view["candidates"])
        emitted.add("candidates")
        await settle()

    operation_views = artifacts.view_labels_by_operation(view["images"])

    # 按“思考 → 对应工具 → 该工具产物”的顺序渲染；工具仍在执行时只保留
    # 当前“进行中”步骤，等它结束再输出步骤和结果，避免结果排到后续思考之后。
    for event in artifacts.event_timeline(view["thoughts"], view["tools"]):
        if event["kind"] == "thought":
            thought = event["thought"]
            key = f"thought:{thought['index']}"
            if key in emitted:
                continue
            async with cl.Step(name=f"规划思考 · 第 {thought['index']} 轮", type="llm") as step:
                step.output = presentation.thought_markdown(thought)
            emitted.add(key)
            await settle()
            continue
        tool = event["tool"]
        if tool.get("status") == "pending":
            break
        key = f"tool:{tool.get('key')}"
        if key in emitted:
            continue
        operation = tool.get("operation") or artifacts.operation_id(tool.get("key"))
        classification = tool.get("classification")
        observation = tool.get("observation")
        labels = operation_views.get(operation)
        if not labels:
            crop_id = ((classification or {}).get("crop_id")
                       or (observation or {}).get("crop_id"))
            label = artifacts.view_label([{"name": crop_id}]) if crop_id else ""
            labels = {label} if label else None
        suffix = f" · {next(iter(labels))}" if labels and len(labels) == 1 else ""
        rows = artifacts.images_for_tool(tool, view["images"])
        elements, groups = [], {}
        for image in rows:
            if image["key"] in emitted or not Path(image["path"]).is_file():
                continue
            emitted.add(image["key"])
            elements.append(cl.Image(path=image["path"], name=image["name"], display="inline"))
            groups[image["stage"]] = groups.get(image["stage"], 0) + 1
        input_image = None
        if isinstance(classification, dict):
            input_image = classification.get("crop_png")
        if isinstance(observation, dict):
            input_image = observation.get("crop_png") or input_image
        input_label = ""
        if input_image and Path(input_image).is_file():
            name = ((classification or {}).get("crop_id")
                    or (observation or {}).get("crop_id") or "输入裁图")
            elements.append(cl.Image(path=input_image, name=name, display="inline"))
            input_label = "\n\n**输入裁图**"
        output = presentation.tool_markdown(tool)
        measure_rows = tool.get("measurements") or []
        if measure_rows:
            output += "\n\n" + presentation.measurements_markdown(measure_rows)
            for row in measure_rows:
                emitted.add(f"measure:{row.get('operation')}:{row.get('instance_id')}")
        if groups:
            output += "\n\n**产物**：" + "、".join(f"{stage} {count} 张"
                                                 for stage, count in groups.items())
        output += input_label
        async with cl.Step(name=f"工具执行 · {tool.get('tool') or '未知'}{suffix}", type="tool",
                           elements=elements) as step:
            step.output = output
        emitted.add(key)
        await settle()

    pending = {row.get("operation") or artifacts.operation_id(row.get("key"))
               for row in view["tools"] if row.get("status") == "pending"}
    claimed, late = set(), []
    for tool in view["tools"]:
        rows = artifacts.images_for_tool(tool, view["images"])
        claimed.update(image["key"] for image in rows)
        if f"tool:{tool.get('key')}" in emitted:
            operation = tool.get("operation") or artifacts.operation_id(tool.get("key"))
            if operation not in pending:
                late.extend(image for image in rows if image["key"] not in emitted)
    completed = view["case"].get("status") in ("completed", "failed")
    since = state.setdefault("orphan_since", {})
    now = time.time()
    ready = list(late)
    for image in view["images"]:
        if image["key"] in emitted or image["key"] in claimed:
            continue
        if completed:
            ready.append(image)
            continue
        first = since.setdefault(image["key"], now)
        if now - first >= ORPHAN_GRACE_SECONDS:
            ready.append(image)
    live_keys = {image["key"] for image in view["images"]}
    for orphan_key in list(since):
        if orphan_key in emitted or orphan_key not in live_keys:
            since.pop(orphan_key, None)
    if ready:
        await _emit_images(ready, emitted, settle)

    remaining_measure = [
        row for row in view.get("measurements") or []
        if f"measure:{row.get('operation')}:{row.get('instance_id')}" not in emitted
    ]
    if remaining_measure:
        await cl.Message(content=presentation.measurements_markdown(remaining_measure)).send()
        for row in remaining_measure:
            emitted.add(f"measure:{row.get('operation')}:{row.get('instance_id')}")
        await settle()


async def _render_case(case_root, state, pause=0.0):
    view = artifacts.build_view(case_root)
    await _emit_new(view, state, pause=pause)
    if "report" not in state["emitted"]:
        report = view.get("report")
        if isinstance(report, dict) and report.get("available"):
            await cl.Message(content=presentation.report_markdown(view)).send()
            state["emitted"].add("report")
    return view


async def _send_replay_actions():
    root = _output_root()
    cases = artifacts.list_completed_cases(root, limit=8)
    if not cases:
        await cl.Message(content=f"输出根 `{root}` 暂无已完成的历史运行，上传图片即可开始。").send()
        return
    actions = [_action("replay_case", {"path": row["path"]}, row["name"]) for row in cases]
    await cl.Message(content="选择一个历史运行进行只读回放（不调用模型、不产生费用）：",
                     actions=actions).send()


async def _start_chat_settings():
    try:
        await cl.ChatSettings([
            cl.input_widget.TextInput(id="a_python", label="A 解释器（留空自动检测 .venv/vision）",
                                      initial=DEFAULT_SETTINGS["a_python"],
                                      placeholder="默认 .venv/vision/bin/python"),
            cl.input_widget.TextInput(id="agent_python", label="后端解释器（运行 multi-view）",
                                      initial=DEFAULT_SETTINGS["agent_python"]),
            cl.input_widget.TextInput(id="output_root", label="输出根目录",
                                      initial=DEFAULT_SETTINGS["output_root"]),
            cl.input_widget.TextInput(id="run_timeout", label="单任务超时（秒）",
                                      initial=DEFAULT_SETTINGS["run_timeout"]),
        ]).send()
    except Exception:  # noqa: BLE001 - 设置面板不可用时改由提问获取
        pass


@cl.on_chat_start
async def on_chat_start():
    cl.user_session.set("settings", dict(DEFAULT_SETTINGS))
    state = _state()
    await cl.Message(content=presentation.intro_markdown()).send()
    await _start_chat_settings()
    await _send_replay_actions()
    # 进入会话即弹出上传卡片，不需要用户先发一条消息。
    await _run_flow(state)


@cl.on_settings_update
async def on_settings_update(settings):
    current = _settings()
    for key in ("a_python", "agent_python", "output_root", "run_timeout"):
        if key in settings and settings[key] is not None:
            current[key] = str(settings[key]).strip()
    cl.user_session.set("settings", current)


@cl.on_chat_end
async def on_chat_end():
    try:
        state = cl.user_session.get("state") or {}
        runner = state.get("runner") if isinstance(state, dict) else None
        if runner is not None:
            await runner.terminate()
    except Exception:  # noqa: BLE001 - 会话关闭时尽力清理
        pass


@cl.action_callback("replay_case")
async def on_replay(action):
    payload = action.payload if isinstance(action.payload, dict) else {}
    target = payload.get("path")
    root = _output_root()
    try:
        case_root = Path(str(target)).resolve()
        case_root.relative_to(root.resolve())
    except (TypeError, ValueError, OSError):
        await cl.Message(content="该路径不在输出根内，已拒绝回放。").send()
        return
    if not case_root.is_dir():
        await cl.Message(content="目录不存在，可能已被移动或删除。").send()
        return
    state = _state()
    if state.get("active"):
        ask_task = state.get("ask_task")
        if ask_task is None or ask_task.done():
            await cl.Message(content="当前流程正在等待回答或正在运行，请按页面提示操作后再回放。").send()
            return
        # 仅等待上传时允许回放：上传卡片保持有效，回放使用独立进度，避免互相覆盖。
        state = {"emitted": set()}
        await cl.Message(content="上传卡片仍然有效；以下为历史运行回放（只读，不调用模型）。").send()
    else:
        state["emitted"] = set()
    await cl.Message(content=f"回放模式：`{case_root.name}`（只读，不调用模型）").send()
    view = await _render_case(case_root, state, pause=0.02)
    if not (view.get("report") or {}).get("available"):
        await cl.Message(content="该运行尚未生成判别报告，已展示现有推理过程。").send()


@cl.on_stop
async def on_stop():
    """Chainlit 在用户点击输入框停止按钮时调用；消息 Action 在任务运行期间会被禁用。"""
    state = _state()
    state["cancelled"] = True
    runner = state.get("runner")
    if runner is not None:
        await runner.terminate()


@cl.on_message
async def on_message(message: cl.Message):
    state = _state()
    if state.get("active"):
        await cl.Message(content="当前流程正在等待上传或运行，请按页面提示操作。").send()
        return
    await _run_flow(state)


async def _run_flow(state):
    """一次完整流程：上传 → 代号 → 实跑（含环境检查）；会话开始与重新发起共用。"""
    if state.get("active"):
        return
    state["active"] = True
    state.update({"running": True, "cancelled": False, "emitted": set(),
                  "runner": None, "case_root": None})
    try:
        await _start_flow(state)
    except asyncio.CancelledError:
        # Chainlit 的停止按钮先取消当前任务；这里确保后端进程树一并终止。
        runner = state.get("runner")
        if runner is not None:
            await runner.terminate()
        raise
    except Exception as exc:  # noqa: BLE001 - 前端异常不应悬挂任务状态
        await cl.Message(content=f"前端处理异常：{type(exc).__name__}: {exc}").send()
    finally:
        state["running"] = False
        state["runner"] = None
        state["ask_task"] = None
        state["active"] = False


async def _start_flow(state):
    _ensure_upload_dir()
    # 上传等待单独成任务：回放可借此判断流程只是等待上传，而不是已在运行。
    ask_task = asyncio.create_task(cl.AskFileMessage(
        content="请上传同一样品的显微图像（可多张；上传顺序即视野顺序）",
        accept=["image/jpeg", "image/png", "image/tiff", "image/bmp"],
        max_files=MAX_FILES,
        max_size_mb=MAX_SIZE_MB,
        timeout=600,
    ).send())
    state["ask_task"] = ask_task
    try:
        files = await ask_task
    except asyncio.CancelledError:
        # 停止按钮取消的是外层任务，挂起的上传询问需一并取消，避免留下无人接收的卡片。
        ask_task.cancel()
        state["ask_task"] = None
        if state.get("cancelled"):
            await cl.Message(content="已取消上传等待。发送任意消息可重新开始。").send()
            return
        raise
    finally:
        state["ask_task"] = None
    if not files:
        await cl.Message(content="未收到图片，已取消本次任务。").send()
        return

    sources = [(item.name, Path(item.path)) for item in files]
    errors = inputs.validate_selection([name for name, _ in sources])
    if errors:
        await cl.Message(content="上传校验失败：\n" + "\n".join(f"- {item}" for item in errors)).send()
        return

    subject = await _ask_tag("请输入样品代号（1-16 位中文/字母/数字/连字符），例如 S07", "测试对象")
    if subject is None:
        return
    # 测试目的不影响鉴别，统一登记为默认用途，不再打断上传流程。
    purpose = "显微鉴别"

    config = await _resolve_config()
    if config is None:
        return

    upload_dir = UPLOAD_ROOT / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    try:
        rows = inputs.stage_uploads(sources, upload_dir)
    except inputs.InputError as exc:
        await cl.Message(content=f"上传处理失败：{exc}").send()
        return
    await cl.Message(
        content=presentation.manifest_markdown(rows, upload_dir),
        elements=[cl.Image(path=row.get("preview") or str(upload_dir / row["view"]),
                           name=row["view"], display="inline")
                  for row in rows],
    ).send()

    runner = BackendRunner(
        project_root=PROJECT_ROOT,
        agent_python=config["agent_python"],
        a_python=config["a_python"],
        output_root=config["output_root"],
        source_dir=upload_dir,
        subject=subject,
        purpose=purpose,
    )
    state["runner"] = runner

    await cl.Message(content="正在创建 case 并执行环境检查；通过后自动进入鉴别。"
                            "运行期间可点击输入框右侧的停止按钮取消。").send()
    live_started = time.time()
    code, case_root, cancelled = await _run_live(
        runner, config, subject, live_started,
        _existing_cases(config["output_root"], "实测", subject), state)
    if cancelled:
        await cl.Message(content="已取消：本次运行未完成，已渲染内容保留；case 终态由后端记录。").send()
        return
    if code is None:
        return
    if code != 0:
        doctor, _ = (artifacts.read_json_safe(Path(case_root) / "doctor.json")
                     if case_root else (None, None))
        if isinstance(doctor, dict) and doctor.get("ready") is False:
            await cl.Message(content=presentation.doctor_markdown(doctor)).send()
            return
        tail = runner.stderr_text().strip()[-1500:]
        await cl.Message(content=f"后端进程退出码 {code}。" +
                                (f"\n\n```text\n{tail}\n```" if tail else "")).send()
    view = artifacts.build_view(case_root) if case_root else None
    if view is None:
        await cl.Message(content="任务结束，但未发现本次 case 目录。").send()
    elif not (view.get("report") or {}).get("available"):
        await cl.Message(content="任务结束，但未找到判别报告；上方为已取得的过程信息。").send()


async def _ask_tag(prompt, label):
    """最多 3 次；容忍把提示语一起输入，例如“样品代号：S05”。"""
    for attempt in range(3):
        question = prompt if attempt == 0 else f"{prompt}（请只输入代号本身，例如 S07）"
        result = await cl.AskUserMessage(content=question, timeout=300).send()
        value = _answer(result)
        error = inputs.validate_tag(label, value)
        if not error:
            return inputs.normalize_tag(value)
        await cl.Message(content=f"{error}；请重试（第 {attempt + 2}/3 次）。").send()
    await cl.Message(content="未获得合法短标签，已取消本次上传。").send()
    return None


async def _resolve_config():
    settings = _settings()
    a_python = str(settings.get("a_python") or "").strip() or _detect_a_python()
    if not a_python:
        result = await cl.AskUserMessage(
            content="未自动找到 A 解释器（默认查找 .venv/vision/bin/python）。"
                    "请填写路径；相对路径按项目根解析。",
            timeout=600).send()
        a_python = _answer(result)
    a_path = _resolve(a_python)
    if a_path is None or not a_path.exists():
        await cl.Message(content=f"A 解释器不存在：`{a_python or '（空）'}`。"
                                "请在设置面板填写后重试。").send()
        return None
    agent_python = _resolve(settings.get("agent_python")) or Path(sys.executable)
    if not Path(agent_python).exists():
        await cl.Message(content=f"后端解释器不存在：`{agent_python}`").send()
        return None
    settings["a_python"] = str(a_path)
    settings["agent_python"] = str(agent_python)
    cl.user_session.set("settings", settings)
    try:
        timeout = float(str(settings.get("run_timeout") or "").strip() or DEFAULT_RUN_TIMEOUT)
    except ValueError:
        timeout = DEFAULT_RUN_TIMEOUT
    if timeout <= 0:
        timeout = DEFAULT_RUN_TIMEOUT
    return {
        "a_python": str(a_path),
        "agent_python": str(agent_python),
        "output_root": _output_root(),
        "run_timeout": timeout,
    }


def _current_activity(view):
    """从工具账本里取当前未结束的动作，返回 ``(tool, 已运行秒数)`` 或 ``None``。"""
    return artifacts.current_activity(view)


async def _update_live_step(step, view, running=True, detail=None):
    """常驻步骤：显示当前动作与已运行秒数；空闲时说明正在等待下一轮规划。"""
    activity = _current_activity(view)
    if detail:
        step.name = detail
    elif activity:
        step.name = f"进行中 · {activity[0]}"
    if activity:
        step.output = f"**{activity[0]}** 执行中，已 {activity[1]:.0f} 秒"
    elif running:
        step.output = "等待下一轮规划…"
    else:
        step.output = "调查已结束"
    await step.update()


async def _run_live(runner, config, subject, live_started, existing, state):
    """启动实跑并轮询渲染；返回 ``(退出码, case 根, 是否取消)``。"""
    status_message = await cl.Message(content="正在创建 case 并启动鉴别…").send()
    try:
        await runner.start(dry_run=False)
    except Exception as exc:  # noqa: BLE001 - 启动失败要落到界面
        status_message.content = f"无法启动后端进程：{exc}"
        await status_message.update()
        return None, None, False

    live_step = cl.Step(name="进行中", type="tool", default_open=True)
    await live_step.send()
    case_root = None
    view = None
    last_update = 0.0
    try:
        while True:
            if state.get("cancelled"):
                break
            await asyncio.sleep(POLL_SECONDS)
            if case_root is None:
                case_root = artifacts.find_case_dir(config["output_root"], "实测", subject,
                                                    since=live_started, exclude=existing)
                state["case_root"] = str(case_root) if case_root else None
            if case_root is not None:
                view = await _render_case(case_root, state)
            await _update_live_step(live_step, view, running=True)
            now = time.time()
            if now - last_update >= STATUS_UPDATE_SECONDS:
                last_update = now
                content = presentation.status_markdown(view, now - live_started, running=True)
                if content != status_message.content:
                    status_message.content = content
                    await status_message.update()
            if runner.returncode is not None:
                break
            if now - live_started > config["run_timeout"]:
                await cl.Message(content=f"超过单任务超时（{int(config['run_timeout'])} 秒），正在停止进程树…").send()
                await runner.terminate()
                state["cancelled"] = True
                break

        code = await runner.wait()
        cancelled = bool(state.get("cancelled"))
        if not cancelled:
            if case_root is None:
                case_root = artifacts.find_case_dir(config["output_root"], "实测", subject,
                                                    since=live_started, exclude=existing)
            view = artifacts.build_view(case_root) if case_root else None
            if view is not None:
                await _render_case(case_root, state)
                status_message.content = presentation.status_markdown(view, time.time() - live_started,
                                                                      running=False)
                await status_message.update()
        return code, case_root, cancelled
    except asyncio.CancelledError:
        state["cancelled"] = True
        await runner.terminate()
        raise
    finally:
        try:
            await _update_live_step(live_step, view, running=False,
                                    detail="进行中 · 已取消" if state.get("cancelled") else "进行中 · 已结束")
        except Exception:  # noqa: BLE001 - 收尾标记失败不应覆盖真实结果
            pass


if __name__ == "__main__":  # 便于直接 python frontend/app.py 自检导入
    print("请使用 chainlit run frontend/app.py -w 启动前端")
