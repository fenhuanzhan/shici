# 拾词（Shici）P0-10 决策及 P1 / P2 全量改版验收报告

> 范围：P0-10 焦点决策 + 共用设计层收敛 + **P1（生词本、温故页、桌面温故浮窗与悬浮球）** + **P2（主窗口壳、今日页、设置页）**。
> 结合此前的 [P0_REPORT.md](P0_REPORT.md)，拾词全量界面均已统一到 [DESIGN.md](../../DESIGN.md) 规范。

---

## 1. P0-10 焦点决策

- **决定**：采用 **方案 A**（保持现状：加载态 `WA_ShowWithoutActivating=True` 不抢阅读焦点；结果就绪后激活浮窗以直接响应 `Esc` / `Ctrl+Enter` 和失焦自动关闭，关闭后由控制器恢复原前台窗口）。
- **原因**：`Esc` / `Ctrl+Enter` 是高频查词刚需，且现有回归 `tests/test_optimizations.py` 已锁定该契约（`assert not popup._passive`）。

---

## 2. 改动摘要

### 共用基础层
- **`ui/animation.py`**：引入 `ui/theme.py` 时长 token，`Motion.FAST=120`、`BASE=160`、`PAGE=180`、`SLOW=200`（全部 ≤ 200ms 上限）。
- **`ui/particles.py`**：`AmbientParticles` 去掉十字星芒与 3.2× 大光晕，调色板改为柔和纸墨色，透明度降至 `0.04–0.09`；保留区域脏矩形更新兼容 `test_motion.py`。
- **`ui/theme.py`**：新增 `FONT_PAGE_TITLE=24`、`SectionKicker`、`StatInlineValue`、`NavBadge`、`SaveStatusPill[dirty="true"]`；圆角全站收敛到 `8 / 10 / 12px`；消除全站 `9–11px` 过小字号（最低 `12px`）；`Phonetic` 统一为次要灰绿；进度条改用墨绿 `MOSS`；提升 `creamGhost` 对比度；为 `QComboBox` / `QSpinBox` 右侧预留矢量箭头绘制空间。
- **`ui/widgets.py`**：新增 `StyledComboBox`（右侧矢量下拉箭头）与 `StyledSpinBox`（分隔线 + 上下矢量步进箭头）；`EntryRow` 徽章统一为 `单词` / `短语` / `句子`；`Sparkline` 重绘为 7 日墨绿圆角柱状图（含数值标签、虚线参考线与零值占位）；`EmptyState` 默认图标改为 `MOSS`。
- **`ui/dialog.py`**：移除 `QGraphicsDropShadowEffect`，改用手绘 4 层轻柔阴影（alpha ≤ 16，圆角 `12px`），非危险图标改为 `MOSS`。

### P1：生词本、温故与桌面浮窗
- **`ui/library.py`**：排序框改 `StyledComboBox`；列表头增加 `· N 待温故`；详情区多词性支持 `RichText` 表格排版；`我的笔记` / `原文语境` 提升为 `SectionKicker` 并置入柔和 `ContextBox`；元数据拆为清晰两行；底栏上方加 `Hairline` 并将 `删除` 与 `编辑` 拉开间距。
- **`ui/review.py`**：新增 `_preview_items` 按词边界截断防中途劈词；待温故数超过单组上限时明确写出 `每组 N 个（共 M 个待温故）`；`落词悬浮复习` 降为 `ghost` 次按钮；第 1 题进度条直接显示 `1 / total`；移除题干与按钮间的巨大留白，改用发丝线分隔；释义支持词性表格；侧栏说明卡片由重深绿改回轻浅纸卡。
- **`ui/floating.py`**：保持 CRLF（`CRLF=2344, LF_ONLY=0`）；`ReviewPopup` 4 层柔影、第 1 题进度条可见、词性表格、`显示释义` 改 `primary`、移除重复快捷键提示、3 个评分按钮等宽 `1:1:1`；`ReviewBubble` 下落收敛至 `420–620ms` 并支持减少动效瞬间落位；`FloatingOrb` 重绘为 30px 居中图标 + 4 层柔影 + 18px 墨绿角标（不遮挡图标边角）。

### P2：主窗口壳、今日页与设置页
- **`ui/mainwindow.py`**：`TitleBar` 高度收紧至 `38px` 并隐藏重复副标题；`NavButton` 新增独立右侧 `NavBadge` 角标；`BrandSub` 精简为 `READING COMPANION`；快捷键卡片改为 3 行 `翻译 / 润色 / OCR` 结构；`AmbientParticles` 减至 `count=12`；`NavIndicator` 圆角与时长对齐规范。
- **`ui/dashboard.py`**：KPI 副标题统一中文（`累计收录`）；`翻译选中文字` 改墨绿 `primary`；深绿卡 `6 个词等你` 底部基线对齐。
- **`ui/settings.py`**：重排为 `翻译源`（合入离线词典与扩展词典）、`模型与润色`、`快捷键与取词`、`温故与界面`（合入减少界面动效）、`隐私与数据`（合并数据与关于、弱化路径为 `%APPDATA%\Shici`、分离危险操作区）；全部 6 个下拉框与 2 个步进框换用矢量箭头组件；修复滚动高亮同步；新增 `_mark_dirty()` 未保存状态提示；新增 `_BottomFade` 22px 暖纸底部渐隐遮罩防止行文字硬裁切。

---

## 3. 截图对比与视觉审查

请打开交互式并排对比页：[compare.html](compare.html)（支持切换 **P0 翻译浮窗** / **P1 生词本与温故** / **P2 主窗口与设置**，以及 P0 的 100% / 125% / 150% 缩放）。

| 页面 / 组件 | 改版前 | 改版后 | 视觉审查 |
| :--- | :--- | :--- | :--- |
| 今日页 | `before/main/01_today.png` | `after/main/01_today.png` | PASS（中文 KPI、柱状图、墨绿主按钮、基线对齐、无光斑粒子） |
| 生词本 | `before/main/02_library.png` | `after/main/02_library.png` | PASS（矢量箭头、统一徽章、两行元数据、柔和语境盒、底栏分隔） |
| 温故空闲页 | `before/main/03_review_idle.png` | `after/main/03_review_idle.png` | PASS（说明每组上限、预览不劈词、单一主按钮、浅色说明卡） |
| 温故翻卡页 | `before/main/04_review_active.png` | `after/main/04_review_active.png` | PASS（墨绿进度条可见、无巨大空白、评分按钮等宽） |
| 设置页顶部 | `before/main/05_settings.png` | `after/main/05_settings.png` | PASS（5 分区对齐、离线词典归位、矢量箭头、22px 底部渐隐遮罩） |
| 设置页底部 | `before/main/05_settings_bottom.png` | `after/main/05_settings_bottom.png` | PASS（步进箭头、`%APPDATA%\Shici`、危险操作区隔离） |
| 翻译浮窗 | `before/main/06_translation_popup.png` | `after/main/06_translation_popup.png` | PASS（无盒中盒、底栏无截断、墨绿收藏按钮） |
| 温故浮窗（正面/背面） | `before/main/07_review_popup.png` / `08` | `after/main/07_review_popup.png` / `08` | PASS（进度条可见、顶栏间距、等宽评分按钮、去除重复快捷键文案） |
| 桌面悬浮球 | `before/main/09_orb.png` | `after/main/09_orb.png` | PASS（居中图标、轻柔圆影、角标不遮挡圆角） |

---

## 4. 全量测试结果（串行执行）

| 测试脚本 | 结果 | 覆盖重点 |
| :--- | :--- | :--- |
| `tests/test_p1_p2_redesign.py`（100% / 125% / 150%） | **PASS** (`P1_P2_REDESIGN_OK`) | 动效 ≤ 200ms、侧栏角标与 3 行快捷键、粒子 ≤ 16、统一徽章、多词性表格、进度条可见、等宽评分、设置 5 分区与未保存提示 |
| `tests/test_popup_redesign.py`（100% / 125% / 150%） | **PASS** (`POPUP_REDESIGN_OK`) | P0 浮窗全部专项（含多词性 3 行、长句、OCR、离线错误、latest-wins、快捷键、边缘、减少动效） |
| `tests/test_optimizations.py` | **PASS** (`ALL_OPTIMIZATIONS_OK`) | 批量删除、平滑过渡、钉住失焦、鼠标热键、双模式温故、落词边角、Aero Snap、托盘菜单、翻译源直切 |
| `tests/test_regressions.py` | **PASS** (`ALL_REGRESSIONS_OK`) | 前台检测、替换延迟与恢复、钩子回滚、单实例、润色策略 |
| `tests/test_polish_routing.py` | **PASS** (`POLISH_ROUTING_OK`) | 润色路由 |
| `tests/test_motion.py` | **PASS** (`MOTION_OK`) | 页面快照切换、侧栏指示块、减少动效、粒子区域刷新、对话框、批量删除、设置页交互 |
| `tests/test_settings_save.py` | **PASS** (`SETTINGS_OK`) | 设置加载、保存、重复热键拦截 |
| `tests/test_settings_cloud_test.py` | **PASS** (`CLOUD_TEST_BUTTON_OK`) | 云端/本地测试连接按钮 |
| `tests/test_batch_ui.py` | **PASS** (`BATCH_UI_OK`) | 生词本批量选择与删除 |
| `tests/test_hotkey_message.py` | **PASS** (`HOTKEY_DONE`) | 热键消息通道 |
| `tests/test_screen_capture.py` | **PASS** (`SCREEN_CAPTURE_OK`) | 截图区域采集 |
| `tests/test_translation_flow.py` | **PASS** (`SHUTDOWN_END`) | 翻译全链路 |
| `tests/capture_redesign.py --all-scales` | **PASS** (`edge_ok=True`, `screens=2`) | 100% / 125% / 150% 三档 P0 截图与双屏边界无回归 |

注：依赖真实外部窗口或全局热键环境的 3 个基线脚本（`test_hotkey_filter.py`、`test_hotkey_pair.py`、`test_ocr_flow.py`）保持改版前已知状态，未出现新失败。

---

## 5. 修改与新增文件清单

- **共用层修改**：`ui/animation.py`、`ui/particles.py`、`ui/theme.py`、`ui/widgets.py`、`ui/dialog.py`
- **P1/P2 界面修改**：`ui/library.py`、`ui/review.py`、`ui/floating.py`（CRLF=2344, LF_ONLY=0）、`ui/mainwindow.py`、`ui/dashboard.py`、`ui/settings.py`
- **新增测试**：`tests/test_p1_p2_redesign.py`
- **更新文档与对比页**：`DESIGN.md`、`docs/redesign/ISSUES.md`、`docs/redesign/P1_P2_REPORT.md`、`docs/redesign/compare.html`
- **未触碰**：`core/*`、`app/controller.py`、数据库结构、翻译逻辑、快捷键/自动收藏/托盘/本地模型默认值、全局用户配置。
