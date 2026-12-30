# AGENTS.md — 拾词（Shici）协作指南

拾词是一个安静、轻盈的 Windows 文献阅读伴侣：划词翻译，自动收进生词本，隔一段时间在桌面边浮现温故卡片。

## 运行方式

- 直接启动：`python main.py` 或双击 `启动拾词.bat`
- 打包：`python tools\package_exe.py`
- Windows PowerShell 运行 Python 脚本前先设置 UTF-8 输出，避免 GBK 编码报错：
  ```powershell
  $env:PYTHONIOENCODING='utf-8'
  ```

## 目录地图

| 目录 | 职责 |
| :--- | :--- |
| `app/` | 控制器 `controller.py`：连接热键、取词、翻译、OCR、托盘、复习与窗口 |
| `core/` | 数据库、热键、选区、翻译引擎、离线词典、OCR、语音、自启动 |
| `ui/` | PySide6 界面层、QSS 样式、浮窗、动效与粒子 |
| `tests/` | 冒烟测试、回归脚本、截图采集脚本 |
| `tools/` | 离线词典构建、图标生成、打包脚本 |
| `.agents/` | 项目级设计技能（含固定 commit 与来源记录） |
| `docs/redesign/` | 设计改版问题清单、前后截图、对比页与验收报告 |

## UI 模块职责

| 模块 | 职责 |
| :--- | :--- |
| `ui/theme.py` | 全局颜色、字号、间距、圆角、动效时长、浮窗宽度等 token（设计变量）与 QSS 样式表 |
| `ui/widgets.py` | 通用控件（按钮、卡片、标签、切换开关、分段栏、空状态、列表行等） |
| `ui/floating.py` | 翻译浮窗 `TranslationPopup`、桌面温故浮窗/词块/词雨、悬浮球 `FloatingOrb` |
| `ui/popup_format.py` | 翻译浮窗纯函数：词性拆分、HTML 释义排版、错误分类（不依赖 Qt） |
| `ui/animation.py` | 统一动效时长、缓动、窗口淡入淡出与几何过渡、系统减少动效检测 |
| `ui/particles.py` | 轻量粒子（背景飘落、收藏迸发、温故消散） |
| `ui/library.py` / `ui/review.py` | 生词本与温故主页面（P1 范围） |
| `ui/mainwindow.py` / `ui/dashboard.py` / `ui/settings.py` | 主窗口壳、今日页、设置页（P2 范围） |

## 硬约束

1. 保留 PySide6/QSS 技术栈，不引入 Web 前端框架或浏览器渲染层。
2. 不重写 `core/*`、`app/controller.py`、数据库结构、翻译逻辑。
3. 不改变现有快捷键、自动收藏、托盘菜单与本地模型设置默认值。
4. 不修改全局配置（`~/.gemini`、`~/.agents`、npm 全局包）。
5. 所有新增或调整的颜色、间距、圆角、字号、动效时长、浮窗宽度必须引用 `ui/theme.py` 中的 token（不要在业务代码里硬编码散落的魔术数字）。
6. 保持 `ui/floating.py` 的 CRLF 换行风格，以及已有信号、属性名、公开方法签名兼容现有测试。
7. 改版前需保留基线截图；每次修改 UI 后需通过 100% / 125% / 150% DPI 截图与回归验证。

## 常用测试与截图命令

```powershell
$env:PYTHONIOENCODING='utf-8'

# 浮窗改版专项测试（支持 QT_SCALE_FACTOR=1.0 / 1.25 / 1.5）
python tests/test_popup_redesign.py

# 浮窗多 DPI 截图与延迟/边缘检查
python tests/capture_redesign.py --all-scales --out docs/redesign/after

# 主窗口与浮窗截图
python tests/capture_ui.py
python tests/capture_floating.py

# 核心回归脚本（不依赖真实外部窗口或打包 exe）
python tests/test_optimizations.py
python tests/test_regressions.py
python tests/test_polish_routing.py
python tests/test_motion.py
python tests/test_settings_save.py
python tests/test_settings_cloud_test.py
python tests/test_batch_ui.py
python tests/test_screen_capture.py
python tests/test_translation_flow.py
```

注：`test_hotkey_filter.py`、`test_hotkey_pair.py`、`test_ocr_flow.py`、`*_live.py`、`*_packaged*.py`、`debug_*.py` 依赖全局热键、真实前台窗口或打包目录，在自动化环境可能输出失败或超时，详见 `docs/redesign/P0_REPORT.md`。

## 设计技能位置与使用约定

项目内设计技能位于 `.agents/skills/`（来源、固定 commit 与许可证见 `.agents/skills/SOURCES.md` 和 `.agents/skills-lock.json`）：

- 修改任何界面前，先阅读根目录 `DESIGN.md`。
- 使用 `interface-design` 保持视觉体系一致、避免模板化堆砌。
- 使用 `impeccable` 的 critique / audit 思路做布局、对比度、截断、层级评审。
- 使用 `emil-design-eng` 的动效规则（时长上限、进入/退出缓动、减少动效、布局稳定）。
- 参考 `.agents/references/raycast-DESIGN.md`（若已内置）、Apple HIG 与 Vercel Web Interface Guidelines 时，只提炼桌面交互与视觉原则，不引入 Web 技术栈。
