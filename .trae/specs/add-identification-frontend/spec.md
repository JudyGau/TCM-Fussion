# 中药显微图像识别智能体前端 UI 方案 Spec（两阶段）

## Why

后端 Agent（`multi-view` 链路）已完成，但用户只能通过命令行上传图片、事后阅读 `report.md`/JSON 工件。需要一个网页前端：用户上传一张或多张显微图，界面实时展示 Agent 的思考文本、推理中间图片（裁图/掩码）和最终判别报告。

本方案分两阶段：**Phase 1（Chainlit，零协议改造）先跑通完整闭环**，验证展示模型；**Phase 2（AG-UI + React）产品化**，实现分栏式判别报告与证据追源交互。Phase 2 在 Phase 1 验证通过后启动。

## 方案总览

```text
Phase 1（本变更实施）
浏览器(Chainlit) ──上传──> 前端进程 ──子进程──> TCM_Fusion.cli.main multi-view
        ▲                                          │ 写 case 目录（运行结果/<case>/）
        └──────── 轮询 agent_trace/operations/ops 图片 ──┘
渲染：上传卡片 → 状态条 → 时间线 Steps（候选提名/思考/工具/图片/证据）→ 判别报告卡片

Phase 2（本变更不实施，方案先行）
浏览器(React) ──AG-UI 事件流──> 适配层(FastAPI, ag-ui-langgraph 思路) ──> 现有 react_graph 事件/工件
渲染：分栏布局（左侧过程流 / 右侧判别报告 artifact），支持证据追源交互
```

## What Changes（Phase 1）

- 新增 `frontend/` 目录：Chainlit 前端应用，与后端进程解耦，通过子进程调用 `python -X utf8 -m TCM_Fusion.cli.main multi-view` 并轮询 case 目录产物。
- 用户上传 ≥1 张图片 → 生成与后端一致的 `input_proof.json` 清单（views + SHA256）→ 自动预检（`--dry-run`）→ 实跑 → 按文件轮询实时渲染。
- 推理过程渲染：候选提名（A 先验）→ 规划思考文本 → 工具执行步骤 → 中间图片（YOLO 裁图、分割 mask/overlay）→ 最终报告（`report.md` + `output.json` 候选对比表 + 复核标记）。
- 支持只读回放历史运行（零 API 成本）与运行中取消。
- **不改动后端任何代码**；前端运行目录沿用现有命名规则（`实测<名>_M月D日HH时mm分ss秒`）。

## Impact

- Affected specs: 无既有 spec。
- Affected code: 新增 `frontend/`（app.py、解析模块、README）；新增 `requirements-frontend.txt`；根目录 `.gitignore` 增补前端运行时目录。
- 涉及读取的后端产物（只读）：`运行结果/<case>/config.json`、`doctor.json`、`input_proof.json`、`interface_status.json`、`run_location.json`、`runs/fusion_<id>/` 下的 `a_prediction.json`、`agent_trace.json`、`workflow/operations.json`、`workflow/action_timeline.json`、`workflow/ops/<op>/` 图片、`output.json`、`report.md`、`final_assessment.json`。

## ADDED Requirements（Phase 1）

### Requirement: 页面布局与阶段分组
系统 SHALL 采用单列时间线布局：顶部为上传卡片（多文件选择、样品名、测试目的）；其后为任务状态条（预检中/运行中/已完成/失败/已取消）；主区域为按阶段分组的可折叠 Steps（候选提名、规划思考、工具执行、证据更新、收尾研判）；末尾为判别报告卡片（Markdown 报告 + 候选对比表 + 状态徽章）。

#### Scenario: 运行中浏览
- **WHEN** 任务运行中且时间线较长
- **THEN** 已完成阶段可折叠，最新活动自动可见，界面不因轮询刷新而滚动跳动

### Requirement: 多图上传与样品清单
系统 SHALL 允许用户一次上传一张或多张图片（jpg/png，至少 1 张），显示缩略图预览，并生成与后端 `multi-view` 入口一致的 `input_proof.json`（按上传顺序列出 `views`，每项含文件名与 SHA256）。

#### Scenario: 上传成功
- **WHEN** 用户上传 3 张图片并确认样品名
- **THEN** 页面显示 3 张缩略图、按顺序生成的视图清单与每张图的 SHA256，且全部图片被复制到本次样品源目录（沿用中性命名 `view_01` 等，保留原扩展名）

#### Scenario: 非法输入
- **WHEN** 用户上传非图片文件或 0 张图
- **THEN** 前端拒绝并提示可接受的文件类型，不启动任务

### Requirement: 启动鉴别任务
系统 SHALL 以子进程方式启动后端 `multi-view` 命令，先自动执行 `--dry-run` 预检并展示就绪报告，预检通过后自动执行实跑。`--a-python`（Plan A 解释器）与 `--output-root` 由前端设置页提供，禁止隐式默认（遵循 AGENTS.md：A 解释器必须显式提供）。

#### Scenario: 预检失败
- **WHEN** 预检未通过（图片缺失、清单非法、环境未就绪）
- **THEN** 前端展示 `doctor.json` 的错误摘要并停止，不发起实跑

#### Scenario: 实跑启动成功
- **WHEN** 预检通过且用户已配置 A 解释器
- **THEN** 前端从命令 JSON 输出解析 case 目录路径，进入轮询渲染状态

#### Scenario: 子进程异常退出
- **WHEN** 后端进程非零退出
- **THEN** 前端显示失败状态与日志尾部，任务记录终态，不自动重发计费请求

### Requirement: 运行取消
系统 SHALL 在运行中提供"停止"按钮：终止前端持有的子进程进程树（遵循 PRESENCE-002：有界整树终止后强杀残留），前端进入已取消终态；case 目录的终态记账由后端既有机制完成，前端不伪造终态。

#### Scenario: 用户取消
- **WHEN** 用户在运行中点击停止
- **THEN** 状态条显示"已取消"，轮询停止，界面保留已渲染内容并说明该次运行未完成

### Requirement: 推理过程实时展示
系统 SHALL 在任务运行期间以时间线方式展示推理过程，内容按阶段分组：①A 候选提名（`a_prediction.json` 候选榜）；②规划思考（`agent_trace.json` events/planning_requests 中的思考文本与所选动作）；③工具执行（`workflow/operations.json` 与 `action_timeline.json` 的阶段终态、耗时）；④证据与判据状态更新（`agent_trace.json` 的 `evidence_digest`、新证据版本）。轮询周期约 2 秒，解析失败（文件半写）时跳过该轮并保持上一状态。

#### Scenario: 运行中新增思考
- **WHEN** 后端写入新的规划事件
- **THEN** 前端在下一轮轮询中追加对应步骤，展示思考文本与所选动作编号，不重排既有步骤

#### Scenario: 文件半写
- **WHEN** `agent_trace.json` 处于写入中间状态导致 JSON 解析失败
- **THEN** 该轮跳过，界面保持上次成功渲染，下一轮重试

### Requirement: 推理中间图片展示
系统 SHALL 从 `workflow/ops/<op>/` 定位并展示推理中间图片：YOLO 检测裁图（`detection/crops/*.png`）、分割掩码与叠加图（`segmentation/igm/<实例>/mask.png`、`overlay.jpg`）、测量交付图（`auto_measure/delivery/*.png`），并标注其所属阶段（检测/身份/分割/测量）与实例号。

#### Scenario: 新裁图出现
- **WHEN** 检测阶段产生新 crop 文件
- **THEN** 前端在其对应步骤中以内嵌图片展示该裁图及文件名/实例标识

### Requirement: 最终判别报告
系统 SHALL 在任务完成后渲染最终报告：①`report.md` 原文（Markdown）；②由 `output.json` 生成的候选对比表（候选 ID、A 先验分、B 规则分、融合分、支持特征数与超界/缺失项）；③交付状态徽章（`status` 映射：confirmed/probable/group_level/tentative/undetermined）与 `review_required` 复核标记。

#### Scenario: 暂定交付
- **WHEN** 任务完成且 `status=tentative`、`review_required=true`
- **THEN** 页面显示首选候选、对比表与醒目的"需复核"标记，并列出 `final_assessment.json` 中的复核原因

### Requirement: 历史运行回放
系统 SHALL 列出输出根下已完成（存在 `report.md`）的历史运行，允许用户选择其中一个并以只读方式复用同一套渲染（无任何 API 调用）。

#### Scenario: 回放历史运行
- **WHEN** 用户选择某个历史 case 目录
- **THEN** 前端一次性读取该目录全部产物并渲染完整时间线，标记为回放模式

### Requirement: 运行配置
系统 SHALL 通过 Chainlit 设置面板提供配置项：A 解释器路径（`--a-python`，必填）、输出根（默认项目内 `运行结果/`）、单任务超时上限；设置对当次会话生效，并在启动任务前校验。

## Phase 2 方案（详细设计，本变更不实施）

### 目标与触发条件

Phase 1 验证以下展示模型成立后启动：用户需要①分栏式报告（左侧过程流 + 右侧报告）②证据追源交互（点击判据回到原图/裁图）③多用户并发。任一不满足则调整方案。

### AG-UI 事件映射

在现有进程旁新增适配层（FastAPI），把 `react_graph` 运行与工件变化翻译为 AG-UI 标准事件，前端（React）只消费协议：

| AG-UI 事件 | 来源（后端现状） | 映射说明 |
| --- | --- | --- |
| `RUN_STARTED` / `RUN_FINISHED` | `interface_status.json` 状态迁移 | 任务生命周期 |
| `THINKING_TEXT_MESSAGE_*` | `agent_trace.json` planning_requests/thought 文本 | 规划思考流；轮询粒度下退化为整段追加 |
| `TOOL_CALL_START/ARGS/END` | `workflow/operations.json` 阶段终态 + `action_timeline.json` | 工具步骤（detect/classify/segment/measure…） |
| `STATE_SNAPSHOT` / `STATE_DELTA` | `evidence_digest`、`evidence/versions/<v>.json`、`agent_verdict.json` | 证据与判据状态更新 |
| `MESSAGES`（多模态附件） | `workflow/ops/<op>/` 裁图/掩码文件 | 中间图片作为附件/artifact 载荷 |
| Artifact（自定义） | `output.json` + `report.md` | 判别报告结构化数据，前端自定义组件渲染 |

约束：事件名与字段以实施时 AG-UI 协议版本为准；适配层只读产物、不重写后端；先支持单用户、单任务并发由现有 case 隔离天然保证。

### 前端底座选型（React）

| 候选 | 优势 | 风险 | 决策 |
| --- | --- | --- | --- |
| **CopilotKit（CoAgents）** | LangGraph 一等支持（Python SDK + FastAPI）、状态流式渲染、Generative UI、AG-UI 协议共创方 | 组件体系较重，报告布局需自定义 | **首选** |
| LangChain Agent Chat UI | 官方配套、Artifact 组件、多模态消息 | 默认面向 LangGraph Platform 协议，需自建服务层适配 | 备选 |
| assistant-ui | 组件级最灵活、shadcn 生态 | 全自组装，桥接工作量最大 | 备选 |

### 判别报告 artifact 设计

分栏布局：左栏过程流（沿用 Phase 1 时间线）；右栏报告面板——顶部交付状态与首选候选，中部候选对比表（A/B/融合分、支持/反证），下部判据逐项明细（required/supporting 状态、超界项），点击判据可回追对应裁图/掩码与证据版本。

### 风险与边界

- 轮询粒度 → 事件粒度是最大体验差距；Phase 1 的 2 秒轮询在 Phase 2 由事件流替代，但后端不产出流式事件，适配层只能以"文件变化"模拟事件，实际增益有限——若体验要求 token 级流式，需要后端改造（另行评估）。
- 多用户并发、鉴权、部署形态（本机/服务器）在 Phase 2 立项时单独评审，不在本文档展开。

## 非目标（两阶段均不包含）

- 不修改后端推理逻辑、计分规则与证据机制。
- 不做用户账号体系与权限控制（Phase 1 单机使用）。
- 不宣称分数为校准正确率；界面上分数口径提示与后端文档一致。
