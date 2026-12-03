"""中药显微鉴别前端。

只读解析 ``multi-view`` 运行产物并交给 Chainlit 渲染；不改动后端推理、
计分与证据机制。目录职责：

- ``artifacts``：case 目录产物解析（候选、思考、工具、图片、报告）。
- ``inputs``：上传校验与 ``input_proof.json`` 清单生成。
- ``runner``：以子进程启动后端 ``multi-view``，支持取消与输出收集。
- ``presentation``：无框架依赖的 Markdown 文本渲染。
- ``app``：Chainlit 入口（上传、轮询、时间线、报告、历史回放）。
"""
