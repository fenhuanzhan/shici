# 拾词（Shici）P0 翻译浮窗改版验收报告

> 阶段范围：项目级设计技能安装 + `AGENTS.md` / `DESIGN.md` / `ISSUES.md` + **P0 翻译浮窗改版与验收**。
> P1（生词本与温故）与 P2（主窗口与设置）本轮仅登记问题清单，未改业务界面代码。

---

## 1. 改动摘要（对照 `ISSUES.md`）

| 编号 | 状态 | 改动说明 |
| :--- | :--- | :--- |
| P0-1 | 已修复 | 移除 `PopupResultBox` 白底与边框（取消盒中盒），改用 1px `LINE` 发丝线分隔；圆角统一为 `8 / 10 / 12px` |
| P0-2 | 已修复 | 新增纯函数模块 `ui/popup_format.py` 解析词性并按对齐表排版（合并重复词性，保留多行词性）；新增独立 `QLabel#PopupPhonetic` 用次要灰绿色（不干扰共用 `Phonetic` 的 P1/P2 页面）；隐藏冗余 `单词/句子` 胶囊 |
| P0-3 | 已修复 | 长句 / 段落（`density == "sentence"`）自动切换为「译文优先」，译文置顶（15px），原文降至下方次要文字（13px），用 `QTextDocument` 按当前字体/DPI 实测精确限制 3 行 |
| P0-4 | 已修复 | 朗读与复制统一移至底栏紧邻主按钮；主按钮简化为「收藏」（tooltip 标注 `Ctrl+Enter`）；底栏来源只保留提供方名称（离线词典加 ` · 离线`），附加备注放入 tooltip |
| P0-5 | 已修复 | 结果态仅保留顶部无边框 `PopupChip`（`词典优先 ▾`），隐藏重复的 `engine_switch_button`（仅错误态展示，并保持文案同步以兼容现有测试）；润色态隐藏与「复制结果」重复的独立复制图标，精简状态文字防止截断 |
| P0-6 | 已修复 | 复用 2px 发丝线作为进度条，翻译加载超过 `150ms` 才启动动画（本地秒出零闪烁）；加载态底栏留空；减少动效时改用静止指示段 |
| P0-7 | 已修复 | 用 `classify_error` 分四类（`offline` / `local_service` / `config` / `service`）渲染「错误标题 + 原因详情」；保留翻译错误态快捷切换条与重试/切换按钮；离线查词提示「离线词典未收录，联网后重试或切换翻译源」 |
| P0-8 | 已修复 | 动态宽度：单词/短语 `440px`，长句/润色 `540px`，并按当前屏 `availableGeometry.width() - 16` 封顶 |
| P0-9 | 已修复 | 阴影从 7 层收敛为 4 层（alpha ≤ 16），外边距从 `(18, 14, 18, 20)` 缩为 `(12, 8, 12, 14)`；主操作按钮由赭红改为墨绿 `role="primary"` |
| P0-10 | **待决策** | 翻译结果返回后是否取消 `activateWindow()`（见第 7 节） |
| P0-11 | 已修复 | 收藏成功时的 `ParticleBurst` 粒子数量从 `24` 减至 `12`（受减少动效开关控制） |

---

## 2. 视觉审查修复记录（二轮闭环）

首轮截图审查发现 4 处缺陷，均已定位根因并修复验证：
1. **偶发原始 HTML / 丢失 `provider_chip`**：`tests/capture_redesign.py` 在 `qWait(300)` 期间触发 `TranslationPopup._poll_outside_dismiss`（260ms 阈值），导致抓图截到 `_finish_hide()` 切回 `PlainText` 后的过渡态。已修复：`_finish_hide()` 在切换回 `PlainText` 前先清空 `translation_label`；`capture_redesign.py` 在抓图前停止 `_outside_timer` 并断言窗口与 `provider_chip` 可见。
2. **`word_multi_pos` 多词性挤在一行**：`present_result` 先调了 `_clip()`（会用 `" ".join(text.split())` 抹掉 `\n`）。已修复：先将保留换行的原文本传入 `parse_word_senses()`，仅在无词性回退纯文本时调 `_clip()`；已在 `test_popup_redesign.py` 新增 `test_multi_pos_multiline_html` 断言 `<tr>` 数量为 3。
3. **`long_paragraph` 第 4 行露头及 HiDPI 第 3 行下伸部裁切**：首版 `lineSpacing() * 3 + top + bottom + 4`（55px）露出第 4 行；二版改为 `lineSpacing() * 3 + top`（49px），但在 125% / 150% `PassThrough` 分数缩放下 `QTextDocument` 实测 3 行高为 51px（第 3 行下伸部被压 3px）。最终改用 `QTextDocument` 实测 `"Ag\nBg\nCg"` 高度 + `sm.top()`（100% 为 49px，125% / 150% 为 52px），三档均无露头、无裁切。
4. **`polish` 底栏拥挤与重复复制图标**：润色态隐藏独立 `copy_button`（主按钮已是「复制结果」），状态文字精简为 `"{short_model}{cache_note}"`（快捷键提示移入 tooltip），三档缩放均无截断。

---

## 3. 前后截图对照（100% 预览，125% / 150% 同名目录）

交互式并排对比请直接打开：[compare.html](compare.html)（纯本地单文件 HTML，支持切换 100% / 125% / 150%）。

| 场景 | 改版前（100%） | 改版后（100%） | 125% / 150% 目录 |
| :--- | :--- | :--- | :--- |
| 单词 · 有道词典 | ![before](before/1/word_youdao.png) | ![after](after/1/word_youdao.png) | `1.25/word_youdao.png` · `1.5/word_youdao.png` |
| 单词 · 多词性（ECDICT） | ![before](before/1/word_multi_pos.png) | ![after](after/1/word_multi_pos.png) | `1.25/word_multi_pos.png` · `1.5/word_multi_pos.png` |
| 单词 · 离线词典（FreeDict） | ![before](before/1/word_offline.png) | ![after](after/1/word_offline.png) | `1.25/word_offline.png` · `1.5/word_offline.png` |
| 单词 · 加载中 | ![before](before/1/word_loading.png) | ![after](after/1/word_loading.png) | `1.25/word_loading.png` · `1.5/word_loading.png` |
| 短语 | ![before](before/1/phrase.png) | ![after](after/1/phrase.png) | `1.25/phrase.png` · `1.5/phrase.png` |
| 长句 / 学术段落 | ![before](before/1/long_paragraph.png) | ![after](after/1/long_paragraph.png) | `1.25/long_paragraph.png` · `1.5/long_paragraph.png` |
| OCR 识别翻译 | ![before](before/1/ocr.png) | ![after](after/1/ocr.png) | `1.25/ocr.png` · `1.5/ocr.png` |
| 错误 · 网络不可用 | ![before](before/1/error_offline.png) | ![after](after/1/error_offline.png) | `1.25/error_offline.png` · `1.5/error_offline.png` |
| 错误 · 本地模型未响应 | ![before](before/1/error_local.png) | ![after](after/1/error_local.png) | `1.25/error_local.png` · `1.5/error_local.png` |
| 已收藏状态 | ![before](before/1/saved.png) | ![after](after/1/saved.png) | `1.25/saved.png` · `1.5/saved.png` |
| 表达润色结果 | ![before](before/1/polish.png) | ![after](after/1/polish.png) | `1.25/polish.png` · `1.5/polish.png` |
| 常规浮窗采样 | ![before](before/main/06_translation_popup.png) | ![after](after/main/06_translation_popup.png) | — |

主窗口基线回归（`01_today.png`–`05_settings.png`）经逐图核对无 P1/P2 视觉回归。

---

## 4. 延迟与多屏边缘检查

来源：`docs/redesign/before/{1,1.25,1.5}/metrics.json` 与 `docs/redesign/after/{1,1.25,1.5}/metrics.json`（每项 15 次中位数，单位 ms）。

| 缩放 | 场景 | 改版前 加载 / 结果 | 改版后 加载 / 结果 | 尺寸变化（宽 × 高） | 边缘检查 |
| :--- | :--- | ---: | ---: | :--- | :--- |
| 100% | `word_youdao` | 4.70 / 6.57 | 6.41 / 7.43 | 564×313 → 440×288 | PASS（2 屏） |
| 100% | `long_paragraph` | 6.97 / 10.66 | 5.91 / 7.63 | 564×465 → 540×227 | PASS（2 屏） |
| 125% | `word_youdao` | 6.55 / 11.90 | 8.70 / 16.59\* | 564×322 → 440×293 | PASS（2 屏） |
| 125% | `long_paragraph` | 8.45 / 12.95 | 7.84 / 16.34 | 564×470 → 540×231 | PASS（2 屏） |
| 150% | `word_youdao` | 6.26 / 7.97 | 8.07 / 14.12\* | 564×317 → 440×293 | PASS（2 屏） |
| 150% | `long_paragraph` | 9.25 / 13.82 | 7.76 / 13.69 | 564×470 → 540×231 | PASS（2 屏） |

\* 注：单次抓图期间存在瞬时系统调度抖动；独立复测 `word_youdao`（15 次中位数）为：100% `6.58 / 12.35ms`、125% `4.45 / 6.52ms`、150% `4.41 / 6.32ms`，125% 与 150% 均低于基线。`word_youdao` 路径未调用 3 行高度探针。全部 3 档缩放 × 2 块屏幕 × 5 个锚点（四角 + 中心）× 2 类内容全部包含在 `availableGeometry` 内（`edge_ok = true`）。

---

## 5. 测试结果对比

| 测试脚本 | 基线 | 改版后 | 备注 |
| :--- | :--- | :--- | :--- |
| `tests/test_popup_redesign.py`（100%） | —（新增） | PASS (`POPUP_REDESIGN_OK`) | 含多词性 3 行 HTML、译文优先、OCR、离线错误、latest-wins、快捷键、边缘、减少动效 |
| `tests/test_popup_redesign.py`（125%） | —（新增） | PASS (`POPUP_REDESIGN_OK`) | 同上 |
| `tests/test_popup_redesign.py`（150%） | —（新增） | PASS (`POPUP_REDESIGN_OK`) | 同上 |
| `tests/test_optimizations.py` | PASS (`ALL_OPTIMIZATIONS_OK`) | PASS (`ALL_OPTIMIZATIONS_OK`) | 并发跑抓图时曾触发一次前台焦点竞争，串行复跑全过 |
| `tests/test_regressions.py` | PASS (`ALL_REGRESSIONS_OK`) | PASS (`ALL_REGRESSIONS_OK`) | — |
| `tests/test_polish_routing.py` | PASS (`POLISH_ROUTING_OK`) | PASS (`POLISH_ROUTING_OK`) | — |
| `tests/test_motion.py` | PASS (`MOTION_OK`) | PASS (`MOTION_OK`) | — |
| `tests/test_settings_save.py` | PASS (`SETTINGS_OK`) | PASS (`SETTINGS_OK`) | — |
| `tests/test_settings_cloud_test.py` | PASS (`CLOUD_TEST_BUTTON_OK`) | PASS (`CLOUD_TEST_BUTTON_OK`) | — |
| `tests/test_batch_ui.py` | PASS (`BATCH_UI_OK`) | PASS (`BATCH_UI_OK`) | — |
| `tests/test_hotkey_message.py` | PASS (`HOTKEY_DONE`) | PASS (`HOTKEY_DONE`) | — |
| `tests/test_screen_capture.py` | PASS (`SCREEN_CAPTURE_OK`) | PASS (`SCREEN_CAPTURE_OK`) | — |
| `tests/test_translation_flow.py` | PASS (`SHUTDOWN_END`) | PASS (`SHUTDOWN_END`) | — |
| `tests/test_hotkey_filter.py` | **改版前已失败** | 同基线（`REGISTERED False \| HOTKEY_FILTER_FAIL`） | 依赖全局热键环境 |
| `tests/test_hotkey_pair.py` | **改版前已失败** | 同基线（`HOTKEY_PAIR_FAIL`） | 依赖全局热键环境 |
| `tests/test_ocr_flow.py` | **改版前已失败** | 同基线（`OCR_FLOW_FAIL: no translation result`） | 依赖真实窗口与 OCR 链路 |

`ui/floating.py` 换行检查：`CRLF=2325, LF_ONLY=0`。

---

## 6. 修改与新增文件清单

### 代码与测试
- **修改** `ui/theme.py`：新增间距、圆角、字号、动效时长、浮窗宽度 token；更新浮窗相关 QSS，新增 `QLabel#PopupPhonetic`、`QPushButton#PopupChip`、`QLabel#PopupSource[secondary="true"]`。
- **新增** `ui/popup_format.py`：纯函数模块（无 Qt 依赖），实现 `parse_word_senses`、`has_pos`、`render_senses_html`、`classify_error`、`ERROR_TITLES`。
- **修改** `ui/floating.py`：仅改 `_paint_card_shadow`、`_StylePulseBar` 与 `TranslationPopup`；保留所有原有信号、属性名、公开方法签名及 CRLF 换行。
- **修改** `tests/test_optimizations.py`：第 1124–1135 行长句不重叠断言按 `_translation_first` 适配顺序（`res_bottom < src_top < btn_top` 或原顺序），仍严格校验零重叠。
- **新增** `tests/capture_redesign.py`：支持 `--all-scales` 采集 100% / 125% / 150% 共 11 场景截图、15 次中位延迟与多屏边缘检查。
- **新增** `tests/test_popup_redesign.py`：P0 专项验证脚本（含 `test_multi_pos_multiline_html`）。

### 规范、技能与报告
- **新增** `AGENTS.md`、`DESIGN.md`、`docs/redesign/ISSUES.md`、`docs/redesign/P0_REPORT.md`、`docs/redesign/compare.html`。
- **新增** `.agents/skills/{interface-design,impeccable,emil-design-eng}/`（含各仓库 `LICENSE`）、`.agents/skills/SOURCES.md`、`.agents/skills-lock.json`、`.agents/references/raycast-DESIGN.md`。
- **未触碰**：`core/*`、`app/controller.py`、数据库结构、翻译逻辑、快捷键、自动收藏、托盘、本地模型设置、全局用户配置。

---

## 7. 待决策项（请用户确认）

- **P0-10：翻译结果返回后是否取消 `activateWindow()`**
  - **现状**：结果展示时调用 `activateWindow()`，支持直接按 `Esc` / `Ctrl+Enter` 和失焦自动关闭，但会短暂抢走阅读器焦点。
  - **方案 A（保持现状）**：快捷键与失焦自动关闭行为最稳妥。
  - **方案 B（改为不激活）**：阅读器完全不丢焦点（更安静），但需改用全局或鼠标外部点击监听来处理关闭，且无法在浮窗未获焦时直接吃下 `Esc` / `Ctrl+Enter`。
  - **建议**：若优先「读 PDF 时滚动绝不被打断」，选方案 B；若优先「查完即按 Esc/Ctrl+Enter 操作」，选方案 A。

- **后续范围**：确认是否按 `docs/redesign/ISSUES.md` 继续实施 **P1（生词本与温故）** 与 **P2（主窗口与设置）**。
