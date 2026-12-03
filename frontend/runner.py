"""以子进程启动后端 ``multi-view``，收集输出并支持取消。

后端入口按 ``TCM_Fusion`` 包名导入，而项目目录名可能不是合法包名，因此通过
``-c`` 引导片段先登记 ``paths`` 再调用 ``cli.main``；子进程解释器、A 解释器由
前端设置显式指定，不隐式复用或猜测。
"""
from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess


def bootstrap_code(project_root):
    """在子进程内登记项目路径后调用 CLI。"""
    return (
        "import sys;"
        f"sys.path.insert(0, {str(project_root)!r});"
        "import paths;paths.activate();"
        "from TCM_Fusion.cli.main import main;"
        "sys.exit(main(sys.argv[1:]))"
    )


async def _drain(stream, sink):
    while True:
        chunk = await stream.readline()
        if not chunk:
            break
        sink.append(chunk.decode("utf-8", errors="replace"))


def parse_cli_payload(text):
    """从 CLI 标准输出里取出最后一个带 ``directory`` 的 JSON 对象。"""
    for line in reversed([row.strip() for row in (text or "").splitlines() if row.strip()]):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("directory"):
            return data
    return None


class BackendRunner:
    """一次鉴别任务对应的后端子进程。"""

    def __init__(self, *, project_root, agent_python, a_python, output_root, source_dir,
                 subject, purpose, manifest=None, config_template=None):
        self.project_root = str(project_root)
        self.agent_python = str(agent_python)
        self.a_python = str(a_python)
        self.output_root = str(output_root)
        self.source_dir = str(source_dir)
        self.subject = subject
        self.purpose = purpose
        self.manifest = str(manifest) if manifest else None
        self.config_template = str(config_template) if config_template else None
        self._proc = None
        self._stdout = []
        self._stderr = []
        self._tasks = []

    @property
    def returncode(self):
        return None if self._proc is None else self._proc.returncode

    def build_env(self):
        env = dict(os.environ)
        env["TCM_FUSION_ROOT"] = self.project_root
        env["PYTHONIOENCODING"] = "utf-8"
        inherited = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(
            part for part in (self.project_root, inherited) if part)
        return env

    def build_command(self, dry_run):
        command = [
            self.agent_python, "-X", "utf8", "-c", bootstrap_code(self.project_root),
            "multi-view",
            "--source-dir", self.source_dir,
            "--output-root", self.output_root,
            "--a-python", self.a_python,
            "--subject", self.subject,
            "--purpose", self.purpose,
            "--json",
        ]
        if self.manifest:
            command.extend(["--manifest", self.manifest])
        if self.config_template:
            command.extend(["--config-template", self.config_template])
        if dry_run:
            command.append("--dry-run")
        return command

    def _ensure_idle(self):
        """同一 runner 可在预检结束后继续启动实跑，但不得并发启动两个进程。"""
        if self._proc is not None and self._proc.returncode is None:
            raise RuntimeError("该 runner 仍有进程在运行，重试请新建任务")

    async def start(self, dry_run):
        self._ensure_idle()
        self._proc = await asyncio.create_subprocess_exec(
            *self.build_command(dry_run),
            cwd=self.project_root,
            env=self.build_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=(os.name != "nt"),
        )
        self._stdout, self._stderr = [], []
        self._tasks = [
            asyncio.create_task(_drain(self._proc.stdout, self._stdout)),
            asyncio.create_task(_drain(self._proc.stderr, self._stderr)),
        ]
        return self._proc

    async def _collect(self):
        code = await self._proc.wait()
        tasks, self._tasks = self._tasks, []
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        return code

    async def wait(self):
        return await self._collect()

    async def run(self, dry_run, timeout):
        """完整执行一次子进程；超时后先终止进程树再返回终态。"""
        await self.start(dry_run)
        try:
            return await asyncio.wait_for(self._collect(), timeout)
        except asyncio.TimeoutError:
            await self.terminate()
            try:
                await asyncio.wait_for(self._collect(), 10)
            except asyncio.TimeoutError:
                pass
            return self.returncode

    async def terminate(self, timeout=5.0):
        """有界终止：先整树温和终止，超时后强杀，避免留下孤儿 worker。"""
        proc = self._proc
        if proc is None or proc.returncode is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, timeout=10)
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout)
        except asyncio.TimeoutError:
            try:
                if os.name == "nt":
                    proc.kill()
                else:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass

    def stdout_text(self):
        return "".join(self._stdout)

    def stderr_text(self):
        return "".join(self._stderr)
