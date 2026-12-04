# 自主B工具与A融合

- 裁决：insufficient_evidence
- 交付输出：tentative / 厚朴
- 内部复核标记：True；交付层 review_required=True
- 强观察：0 条；备选：4 个
- 停止原因：planner_request_review
- 证据版本：cbdaf2ce00bf341c4b7be336f222c30c376d4f49ceb6651e1779284bf61b49b1
- 执行终止原因：planner_request_review；类型：model
- 交付复核原因：['FORMAL_REQUIRES_REVIEW', 'CANDIDATE_AUDIT_INCOMPLETE', 'INSUFFICIENT_FEATURE_TYPES', 'CANDIDATE_NOT_FORMAL_CONCLUSION', 'FORMAL_VERDICT_NOT_AUTHORIZED']（与执行中断原因分开记录）
- 原图及原B目录未覆盖；阶段失败/资源明细见agent_trace.json。

## 裁决与两路排序

正式结论未确认（insufficient_evidence）
融合首位 厚朴（排序分 0.370628）
  - 支持：stone_cell required，median 47.4μm ∈ [11, 65]μm [criterion:482b728a1efb184a511b976f]
  - 反证：暂无可引用判据
B 证据首位 厚朴（排序分 0.68）
  - 支持：stone_cell required，median 47.4μm ∈ [11, 65]μm [criterion:482b728a1efb184a511b976f]
  - 反证：暂无可引用判据

## 收尾综合研判

现有证据暂倾向：厚朴；尚不能确认，需要复核。

依据已采信判据分析当前候选，未通过的身份、质量及尺寸仍保留不确定性。判据状态：stone_cell=IN_RANGE；fiber=NOT_DETECTED；secretory_tissue=UNCAL。

厚朴：B规则排序分=0.68；融合排序分=0.370628；已验证独立特征类数=1；B规则计分特征类数=1；B规则最低计分类数=2。上述分数不是校准正确率；交付复核要求见 review_reasons。

- 解释来源：deterministic_numeric_guard；文本警告：['MODEL_NUMERIC_CLAIM_UNVERIFIED']
- 研判来源：model；模型失败原因：None
- 研判引用的合格判据：['criterion:482b728a1efb184a511b976f']
- 模型原提案逐条引用及剔除原因见 [收尾引用审计](final_assessment.json) 的 model_citation_audit。
- 局部存在性观察（仅说明该视野）：[]
- 局部未见（仅说明该视野）：[]
- 判据反证：[]
- 未解决：['criterion:2788680df2a1f46fa8979742', 'criterion:5bc7157307a889d96ca2c500', 'criterion:c39e152475ef51d2c13377b9', 'criterion:765de7679c2fbe0fa9058fa4', 'criterion:1a5e22eea2531192b90c81bc', 'criterion:00d937fe60b1e630fca79528', 'criterion:ae214e8a9d211e7239a0bb08', 'criterion:927246c38c82da5317e3f0a2', 'criterion:cb92593c64c45c701a44bcc0', 'criterion:261cba14f42462e3e841a43d']
- 候选组审查完成：False；未完成候选：['党参', '厚朴', 'G4', '龙胆', '桔梗', 'G3', '秦皮', '白芍', '板蓝根', '麻黄']；未映射：[]
- 各候选必需判据的实际调查情况　已有合格支持（党参/stone_cell、党参/secretory_tissue、山楂/stone_cell、厚朴/stone_cell、桂枝/stone_cell）。未查（G4/needle_crystal、龙胆/needle_crystal、G3/single_crystal、秦皮/sand_crystal、白芍/cluster_crystal、板蓝根/fiber、麻黄/stoma）。已见结构、判据待核验（桔梗/secretory_tissue）
- 判定充分性影子结果：{'schema': 'decision-readiness/shadow-v1', 'mode': 'shadow', 'selected_candidate_id': '厚朴', 'audit_complete': False, 'formal_authorized': False, 'selected_required_gaps': [], 'competing_required_gaps': {'G4': ['needle_crystal'], '龙胆': ['needle_crystal'], '桔梗': ['secretory_tissue'], 'G3': ['single_crystal'], '秦皮': ['sand_crystal'], '白芍': ['cluster_crystal'], '板蓝根': ['fiber'], '麻黄': ['stoma']}, 'supporting_gaps': {'党参': ['inulin'], '厚朴': ['fiber', 'secretory_tissue'], 'G4': ['fiber', 'inulin'], '龙胆': ['epidermis_cell'], 'G3': ['stoma'], '白芍': ['starch_grain', 'vessel', 'fiber']}, 'unmapped': [], 'would_be_ready': False, 'production_authorization_changed': False, 'limit': '未查supporting不单独判否；required观察完成不等于排除竞争候选，仍需独立风险验证'}（不提升生产确认资格）
- 上述未解决引用不等于全部候选缺口清零；完整required/supporting状态见candidate_audit。
- 全部证据及采信边界：final_evidence.json；结论与依据：final_assessment.json。

B 规则分为 required 基础分加 supporting 佐证分，再扣分离区间反证。逐项反证见 agent_verdict.json 的 score_components。

| 候选 | B规则分 | required 基础分 | supporting 加分 | 分离区间反证扣分 | 融合排序分（非正确率） | 支持判据数 | 必需判据缺口数 |
|---|---|---|---|---|---|---|---|
| 厚朴 | 0.68 | 0.68 | 0.0 | 0.0 | 0.370628 | 1 | 0 |
| 肉桂 | 0.68 | 0.68 | 0.0 | 0.0 | 0.345256 | 1 | 0 |
| 桂枝 | 0.68 | 0.68 | 0.0 | 0.0 | 0.345064 | 1 | 0 |
| 玄参 | 0.68 | 0.68 | 0.0 | 0.0 | 0.342469 | 1 | 0 |
| 党参 | 0.432 | 0.432 | 0.0 | 0.0 | 0.284075 | 2 | 0 |
| 山楂 | 0.48 | 0.48 | 0.0 | 0.0 | 0.273214 | 1 | 0 |
| 五味子 | 0.48 | 0.48 | 0.0 | 0.0 | 0.246323 | 1 | 0 |
| 桔梗 | 0.0 | 0.0 | 0 | 0.0 | 0.078122 | 0 | 1 |
| 白术 / 苍术 | 0.0 | 0.0 | 0 | 0.0 | 0.013619 | 1 | 1 |
| 枳壳 / 陈皮 | 0.0 | 0.0 | 0 | 0.0 | 0.012285 | 0 | 1 |
| 龙胆 | 0.0 | 0.0 | 0 | 0.0 | 0.011313 | 0 | 1 |
| 秦皮 | 0.0 | 0.0 | 0 | 0.0 | 0.008242 | 0 | 1 |
| 板蓝根 | 0.0 | 0.0 | 0 | 0.0 | 0.006981 | 0 | 1 |
| 麻黄 | 0.0 | 0.0 | 0 | 0.0 | 0.005937 | 0 | 1 |
| 白芍 | 0.0 | 0.0 | 0 | 0.0 | 0.004643 | 0 | 1 |
