# 拾词 · Shici

一个安静的 Windows 文献阅读伴侣：**划词翻译，自动收进生词本，隔一段时间在屏幕边浮现温故卡片。**

![拾词仪表盘](docs/screenshots/01_today.png)

## 功能

- **划词翻译**：在 Edge、Chrome、PDF 阅读器、Word、Notepad 等应用里选中文字，稍等片刻自动弹出翻译卡；也可以在任意应用里按 `Alt+Q` 主动取词。
- **截图 OCR**：按 `Alt+O` 框选屏幕上的图片或扫描页，本地轻量 OCR 识别后自动翻译并收进生词本；适合图片型 PDF、幻灯片和网页截图，无需联网识别。
- **自动生词本**：翻译过的单词、短语、句子会自动去重收录，保留原文、译文、音标、语境、来源应用和遇见次数。
- **不打断阅读**：翻译卡默认失焦自动收起；温故词块散布在桌面上，不抢当前阅读窗口的焦点。页面切换、弹卡和翻面都有轻量过渡动效。
- **全屏词块温故**：按设置的时间间隔（默认 30 分钟）检查到期词条，词块从整个屏幕上方随机下落；点击任意词块即可查看释义，再用“忘了 / 模糊 / 认识”按轻量 SM-2 安排下次复习。
- **桌面悬浮球**：常驻屏幕边缘，显示待复习数量；左键点击打开拾词，右键可翻译选中文字、截图 OCR、开始温故、隐藏悬浮球。
- **生词本管理**：搜索、按类型筛选、按最近/字母/遇见次数排序，编辑译文和笔记，朗读，单条或批量删除，导出 CSV / Markdown。
- **翻译源可切换**：默认免费方案（英文单词走有道词典，短语/句子走 MyMemory），内置 FreeDict 英汉离线词典兜底，也支持 OpenAI 兼容接口（默认 DeepSeek）和 DeepL。
- **大模型与表达润色**：支持连接本地大模型或云端 OpenAI 兼容 / Anthropic / Gemini 等接口，提供长句翻译与表达润色。
- **开机自启**：支持随 Windows 开机自动启动并最小化到系统托盘。
- **快捷键可自定义**：翻译与截图 OCR 使用两个独立的全局快捷键，在设置页点击输入框后按下新组合键即可修改；被占用时会自动尝试备选组合并提示。
- **本地数据**：所有词条保存在 `%APPDATA%\Shici\shici.db`，不需要账号；设置页可打开数据目录或清空词库。

## 视觉与动效

- **暖纸阅读界面**：纸米色背景、低对比奶白卡片与深墨绿侧栏，减少大面积纯白带来的突兀感。
- **清晰排版**：全局基础字号提升到 14px，标题与正文分层更明确，并开启字体微调与抗锯齿。
- **应用内对话框**：删除词条、清空词库等操作使用统一的奶白圆角对话框，不再弹出系统原生窗口。
- **轻量粒子**：页面背景中有低透明度暖色纸屑缓慢漂浮，部分带十字星芒；收藏成功时在翻译卡附近迸发一小簇粒子。
- **流畅转场与减少动效**：页面切换采用快照式方向滑入淡入，侧栏选中块平滑滑动，对话框有淡入和轻微上浮；设置中提供“减少界面动效”开关，同时遵循 Windows 的“显示动画”系统设置。

## 下载安装

前往 [GitHub Releases](https://github.com/fenhuanzhan/shici/releases/latest) 下载 Windows 64 位预编译版本：

- **`Shici-v1.5.0-windows-x64-setup.exe`（推荐）**：图形安装向导，默认安装到当前用户目录，支持创建桌面快捷方式与控制面板卸载，卸载时保留 `%APPDATA%\Shici` 中的生词本数据。
- **`Shici-v1.5.0-windows-x64-portable.zip`（免安装便携版）**：解压后**保持目录完整**（不要只拷贝单个 exe），双击目录内的 `拾词.exe` 即可运行。
- **`SHA256SUMS.txt`**：各安装包的 SHA-256 校验值，用于核对文件完整性。

首次运行若出现 Windows SmartScreen 提示，选择「更多信息 → 仍要运行」。

## 直接运行

可以从源码直接运行，或自行打包为 Windows 可执行目录：

```powershell
# 安装依赖后直接双击启动脚本
.\启动拾词.bat

# 或通过 Python 启动
python main.py
```

如需打包为独立 Windows 目录（包含 `拾词.exe` 与 `_internal` 运行库），可运行：

```powershell
python tools\package_exe.py
```

打包后默认输出到 `%LOCALAPPDATA%\ShiciDist\拾词\拾词.exe`。**请保持 `拾词` 文件夹完整**，不要只单独拷贝 exe；`_internal` 目录里是 Qt 等运行库。

首次运行 Windows 可能显示 SmartScreen 提示，选择“更多信息 → 仍要运行”。程序默认最小化到系统托盘，不会退出。

## 使用方式

1. 在阅读器里拖选一段文字，等待翻译卡出现。
2. 或选中文字后按 `Alt+Q`；也可以在托盘菜单选择“翻译选中文字”。
3. 遇到图片、扫描版 PDF 或幻灯片，按 `Alt+O`，拖动框选要识别的区域；识别完成后翻译卡会自动出现。
4. 翻译结果默认自动收藏；如果关闭了“自动收入生词本”，点击翻译卡右下角的“收藏到生词本”。
5. 点击悬浮球，或从托盘打开拾词；在“生词本”里管理词条；在“温故”页点击“让词落下”，词块会从屏幕上方随机落下，点击词块查看释义并评分。
6. 设置页可以修改翻译/OCR 两个快捷键、翻译源、离线词典、自动划词、悬浮球显示、复习间隔和每次复习数量。点击快捷键输入框后直接按新的组合键，`Esc` 取消录制。

## 翻译源说明

| 翻译源 | 说明 |
| --- | --- |
| 免费翻译（默认） | 英文单词优先请求有道词典，返回音标和中文释义；短语和句子走 MyMemory。无需 API Key。 |
| 内置离线词典 | FreeDict eng-zho（约 2.5 万英汉词条，CC BY-SA 3.0）。有道不可用或无网络时自动兜底；可在设置中选择 ECDICT `stardict.db` 扩展词库。 |
| OpenAI 兼容接口 | 在设置中填 Base URL、API Key 和模型名，默认 `https://api.deepseek.com/v1` + `deepseek-chat`。适合学术句子。 |
| DeepL | 填 DeepL API Key，使用 `api-free.deepl.com`（Key 以 `:fx` 结尾）。 |

> 内置 FreeDict 数据来自 FreeDict eng-zho 2025.11.23，遵循 CC BY-SA 3.0；许可全文见 `assets/dict/FreeDict-COPYING.txt`。

> 选中的文字会发送给对应翻译服务；如果文献内容敏感，请使用本地/自建 OpenAI 兼容服务，或关闭自动翻译。

## 项目结构

```text
shici/
  main.py                 应用入口、单实例、全局样式
  启动拾词.bat             Windows 一键启动脚本
  拾词.spec               PyInstaller 打包配置
  app/controller.py       控制器：取词、翻译线程、悬浮球、温故、托盘
  core/
    paths.py              %APPDATA%\Shici 数据路径与资源路径
    autostart.py          Windows 开机自启注册表管理
    textutil.py           文本清洗、类型判断、语言判断
    database.py           SQLite 词库、去重、occurrence、复习调度、导出
    translator.py         有道 / MyMemory / 离线词典 / OpenAI / Anthropic / Gemini / DeepL
    offline_dict.py       FreeDict/ECDICT SQLite 离线词典
    ocr.py                RapidOCR 本地 OCR 引擎与后台线程
    selection.py          前台窗口、Word COM、剪贴板取词、鼠标钩子
    hotkey.py             全局快捷键（原生事件过滤器、双快捷键）
  ui/
    theme.py              设计 token 与 QSS
    icons.py              手绘线性图标与 logo
    widgets.py            卡片、词条行、空状态、迷你折线图、淡入堆栈
    animation.py          轻量淡入/位移动效
    dialog.py             应用内确认/提示对话框
    particles.py          环境粒子与收藏粒子爆发
    floating.py           翻译卡、温故卡、悬浮球
    screen_capture.py     全屏 OCR 框选遮罩
    dashboard.py          今天页
    library.py            生词本页
    review.py             温故页
    settings.py           设置页
    mainwindow.py         无边框主窗、侧栏、标题栏
  assets/                 logo.svg / logo.png / logo.ico / dict/eng-zho.db
  docs/screenshots/       界面预览截图
  tests/                  截图与真机冒烟测试
  tools/make_icons.py     从 SVG 生成 PNG/ICO
  tools/build_offline_dict.py  从 FreeDict StarDict 构建内置词典
  tools/package_exe.py    PyInstaller 打包并修复 Windows 完整性级别
```

## 开发与打包

```powershell
# 安装依赖
python -m pip install -r requirements.txt

# 运行源码
python main.py

# 重新生成图标
python tools\make_icons.py

# 推荐打包方式（自动处理 Windows Medium integrity 权限并输出到 %LOCALAPPDATA%\ShiciDist）
python tools\package_exe.py

# 或直接调用 PyInstaller（onedir，输出到 dist\拾词\拾词.exe）
python -m PyInstaller --noconfirm --clean 拾词.spec
```

打包时不建议使用 `--onefile`：部分 Windows 环境会因临时目录权限或安全软件拦截报 `Could not create temporary directory!`，onedir 版本启动更快、也更稳。

## 测试

```powershell
# 主页面截图（会写入 tests/artifacts）
python tests\capture_ui.py

# 翻译 + 自动收藏完整流程
python tests\test_translation_flow.py

# 控制器、托盘、悬浮球启动/退出
python tests\test_controller_live.py

# OCR 识别 + 翻译 + 自动收藏链路
python tests\test_ocr_flow.py

# 原生热键消息与双热键事件过滤器
python tests\test_hotkey_filter.py

# 全屏框选遮罩
python tests\test_screen_capture.py

# 鼠标拖选（需要当前桌面允许注入鼠标；无 GUI 的测试环境会跳过）
python tests\test_auto_select_live.py
```

## 已知限制

- 普通划词只能取“可选中”的文字；扫描版 PDF、图片等不可选中内容请按 `Alt+O` 用截图 OCR 取词。
- OCR 首次识别需要加载本地模型（约 3–8 秒），之后会快很多；模型主要面向中英文，复杂公式、手写体和低清晰度图片的识别率有限。
- 浏览器和普通应用走剪贴板复制，极少数不允许复制或复制后不更新剪贴板的应用可能取词失败；Word 使用 COM 选区，因此失焦后仍可读取。
- 自动划词依赖低级鼠标钩子和剪贴板；如遇安全软件拦截，可在设置中关闭“自动识别划词”，改用翻译快捷键。
- 目前仅提供 Windows 版本（PySide6 + pywin32 + comtypes + RapidOCR）。

## 开源协议

- 源码遵循 **GNU General Public License v3.0 (GPL-3.0)**，详见 [LICENSE](LICENSE)。
- 内置 FreeDict `eng-zho` 离线词典遵循 **CC BY-SA 3.0**，详见 [assets/dict/FreeDict-COPYING.txt](assets/dict/FreeDict-COPYING.txt)。

## 版本

`1.5.0`
