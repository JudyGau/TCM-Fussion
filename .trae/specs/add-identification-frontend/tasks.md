# Tasks

## Phase 1（本变更实施）

- [x] Task 1: 前端脚手架与依赖
  - [x] 创建 `frontend/` 目录：`app.py`（Chainlit 入口）、`requirements-frontend.txt`（chainlit==2.12.0）、项目根 `.chainlit/config.toml`（标题、关闭 HTML 渲染）、`frontend/README.md`（模块用途、边界与运行说明）
  - [x] 根目录 `.gitignore` 增补前端运行时文件（`/frontend_runtime/`、Chainlit 缓存与欢迎页）
  - [x] 使用项目 `paths.py` 定位项目根与输出根，不硬编码绝对路径（导入失败时回退到 `frontend` 上级目录）

- [x] Task 2: 上传与样品清单生成
  - [x] 上传处理器：`AskFileMessage` 接收 ≥1 张图片，校验扩展名与大小，页面回显图像清单
  - [x] 清单生成器：复制图片为 `view_01` 等中性名（保留扩展名），计算 SHA256，写 `input_proof.json`；重复内容在复制前拒绝
  - [x] 样品代号（`--subject`）与测试目的（`--purpose`）输入，按后端 `_validate_case_tag` 规则校验

- [x] Task 3: 后端启动、状态轮询与取消
  - [x] 子进程运行器：`-c` 引导片段先登记 `paths` 再调用 `TCM_Fusion.cli.main multi-view`，含 `--source-dir/--output-root/--a-python/--subject/--purpose/--json`，先 `--dry-run`，通过后实跑
  - [x] case 目录解析：预检取 CLI JSON 的 `directory`；实跑按 `实测<subject>_*` 命名规则发现（后端结束时才输出路径）
  - [x] 轮询器：2 秒周期读取 `interface_status.json` 与 run 目录，状态条每 4 秒更新；子进程非零退出展示日志尾部
  - [x] 取消：停止按钮有界终止进程树（SIGTERM → 超时 SIGKILL；Windows `taskkill /T`），界面进入已取消终态
  - [x] 运行配置面板：`--a-python`（必填，启动前校验存在）、后端解释器、输出根、超时上限；面板不可用时改由提问获取

- [x] Task 4: 时间线解析模块（纯函数，含单元测试）
  - [x] `a_prediction.json` → 跨视野按标签等权平均的候选榜（Top 8）
  - [x] `agent_trace.json` → 规划思考文本、所选动作、停止建议、`stop_reason`、计数与 `evidence_digest`（容忍半写 JSON）
  - [x] `workflow/operations.json` + `action_timeline.json` → 工具执行步骤（终态、接纳、耗时；按工具 + 最近结束时间容差回退匹配）
  - [x] 组装为按阶段分组的事件集合（候选提名/规划/工具/图片/报告），见 `artifacts.build_view`

- [x] Task 5: 中间图片定位与渲染
  - [x] 扫描 `workflow/ops/<op>/`：`detection/crops/*.png`、`crops/*.png`、`segmentation/masks/crops/*.png`、`segmentation/igm/<实例>/{mask.png,overlay.jpg}`、`auto_measure/delivery/*.png`
  - [x] 按阶段分组、每组最多 6 张，用 `cl.Image`（inline）展示并标注阶段、文件名与实例号
  - [x] 与时间线合并渲染：步骤为可折叠 `cl.Step`，已展示事件按 key 去重、不重排

- [x] Task 6: 最终报告渲染
  - [x] `report.md` 原文以 Markdown 消息渲染
  - [x] `output.json` → 候选对比表（首选/备选/在榜、A 先验、B 规则分、融合分、支持特征数）与状态徽章文案（confirmed/probable/group_level/tentative/undetermined）
  - [x] `review_required=true` 时显示“需要复核”并列出 `final_assessment.json` 的 `review_reasons`

- [x] Task 7: 历史运行回放
  - [x] 列出输出根下含 `runs/*/report.md` 的历史 case（按修改时间倒序，最多 8 个按钮）
  - [x] 选定后一次性读取全部产物并复用渲染，界面标记“回放模式（只读，不调用模型）”，路径限制在输出根内

- [ ] Task 8: 验证与登记
  - [x] 单元测试：`tests/frontend/test_frontend_artifacts.py` 12 项通过（清单生成、解析、报告映射、命令构造、CLI 载荷解析）
  - [x] 零 API 回放验证：用 `运行结果/实测S02_11月22日23时03分05秒` 驱动真实 `_render_case`，得到 13 个步骤、6 组图片消息与含候选表的报告，重复渲染 0 新增；Chainlit 2.12 服务启动返回 HTTP 200；内置浏览器点击回放后页面出现“回放模式”、规划思考/工具执行步骤、候选表与内嵌图片
  - [x] 真实链路验证：`实测S04_12月2日10时54分15秒` 单图白芍，14 轮规划、13 次工具全部完成，交付 tentative/白芍 + 复核；UI 回放可见完整过程与报告。取消按钮未在真实付费运行中触发
  - [x] 按 AGENTS.md 在 `修改记录.md` 登记本次改动、测试结果与范围

## Phase 2（方案已定，任务待 Phase 1 验证后另立变更，本变更不实施）

- [ ] AG-UI 适配层（FastAPI）：按 spec 事件映射表翻译 `interface_status`/`agent_trace`/`operations` 变化为 AG-UI 事件
- [ ] React 前端（CopilotKit 首选）：分栏布局 + 判别报告 artifact 组件 + 证据追源交互
- [ ] 多用户/鉴权/部署形态评审（另行立项）

# Task Dependencies

- [Task 2] depends on [Task 1]
- [Task 3] depends on [Task 1]
- [Task 4] depends on [Task 3]（需要真实 case 目录作为解析输入样本）
- [Task 5] depends on [Task 4]
- [Task 6] depends on [Task 4]
- [Task 7] depends on [Task 4, Task 5, Task 6]
- [Task 8] depends on [Task 2..7]
