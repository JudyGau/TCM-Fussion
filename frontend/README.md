# frontend｜中药显微鉴别前端（Chainlit）

## 用途

用户上传一张或多张显微图，前端调用后端 `multi-view` 入口创建独立 case，并在页面
按时间线展示：A 三模型候选提名、规划思考文本、工具执行步骤、推理中间图片
（YOLO 裁图、分割掩码/叠加图、测量结果叠加图）和最终判别报告。支持运行中取消与历史
运行只读回放。

前端**只读**后端产物，不修改推理逻辑、计分规则、证据版本与候选审查机制。

## 数据来源

只读 `运行结果/<case>/` 与 `runs/fusion_<id>/` 下的：

| 文件 | 用途 |
| --- | --- |
| `interface_status.json` | 任务状态、阶段、视野数与错误码 |
| `a_prediction.json` | 每视野候选榜，前端按标签跨视野等权平均 |
| `agent_trace.json` | `phase=thought` 的思考文本、所选动作、停止原因、证据版本 |
| `workflow/operations.json` + `workflow/action_timeline.json` | 工具执行终态与耗时 |
| `workflow/ops/<op>/…` | 检测裁图、补扫裁图、分割掩码/叠加图、分类判别、观察文本、测量结果叠加图与数值 |
| `output.json` / `final_assessment.json` / `report.md` | 交付状态、候选对比、复核原因与报告正文 |

上传阶段由前端写出与后端入口一致的 `input_proof.json`（`views` 顺序 + SHA256），
后端会再次校验路径、哈希与重复性。TIFF 输入会额外生成 PNG 预览用于界面展示，
后端仍使用原始 TIFF。

## 运行

在本目录（项目根）下执行：

```bash
# 1) 安装前端依赖（与后端共用同一解释器环境；pip 镜像按本机配置）
python -m pip install -r frontend/requirements-frontend.txt

# 2) 启动
chainlit run frontend/app.py -w
```

本工作区（Linux）已建立三套环境，可直接使用脚本启动：

```bash
./frontend/start.sh          # 默认 8000 端口
./frontend/start.sh 8123     # 指定端口
```

脚本固定使用 `.venv/bin/python`（Python 3.12），默认 `--headless`，并把 `TCM_A_PYTHON`
预置为 `.venv/vision/bin/python`；其余参数原样传给 `chainlit run`（如 `--watch`）。

也可手工启动：

```bash
.venv/bin/python -m chainlit run frontend/app.py
```

设置面板中的 A 解释器默认自动检测（`TCM_A_PYTHON` → `.venv/vision/bin/python` →
`.venv/vision/Scripts/python.exe`），通常无需填写；如检测失败或需临时覆盖，再在面板中指定。

启动后：

1. A 解释器默认自动检测 `.venv/vision`，可在设置面板覆盖；后端解释器、输出根与超时也在设置面板；
2. 进入会话即显示上传卡片，上传图片并填写样品代号（测试目的默认“显微鉴别”）；
3. 实跑入口先创建 case 并执行环境检查，未通过时不进入模型推理；通过后轮询渲染；
4. 运行中可点击输入框右侧的停止按钮，前端有界终止子进程进程树；
5. 首页下方列出已完成的历史运行，可一键只读回放（零 API 调用）。

页面标题等界面配置位于项目根 `.chainlit/config.toml`（Chainlit 以工作目录为应用根）。
首次启动还会在项目根生成 `chainlit.md` 欢迎页，两者均属 Chainlit 运行时产物；`chainlit.md`
已加入 `.gitignore`，`config.toml` 纳入版本管理。

## 边界

- 不伪造终止状态：取消只终止前端持有的子进程，case 的终态由后端记录。
- 不自动重试计费请求：子进程失败只展示退出码与日志尾部。
- 分数口径与后端一致：`rule_score` 是正式证据分，`fused_score` 是 A/B 加权融合分，
  均不是校准正确率；界面保留复核标记与原报告正文。
- 历史运行记录的绝对路径可能来自其他机器，前端只按 case 根相对定位产物。

## 模块分工

| 文件 | 职责 |
| --- | --- |
| `app.py` | Chainlit 入口：上传、设置、实跑（含环境检查）、轮询、回放、取消 |
| `artifacts.py` | 只读解析 case 产物；半写 JSON 容忍 |
| `inputs.py` | 图像校验、短标签校验、`input_proof.json` 清单生成 |
| `runner.py` | 后端 `multi-view` 子进程、输出收集、有界终止 |
| `presentation.py` | 无框架依赖的 Markdown 渲染（可单测） |
