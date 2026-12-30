# 设计技能与参考来源记录

所有技能均仅安装在当前项目 `.agents/` 目录内，未修改任何全局配置（`~/.gemini`、`~/.agents`、npm 全局包）。

| 名称 | 仓库 | 固定 commit | 仓库内路径 | 许可证 | 安装日期 | 用途 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `interface-design` | `https://github.com/Dammyjay93/interface-design` | `2f9be3206855bcb2d1d0af262c8bae25cba6658d` | `.claude/skills/interface-design` → `.agents/skills/interface-design` | MIT (Damola Akinleye) | 2026-12-30 | 建立一致的视觉 token、层级、留白与克制的界面结构，避免模板化 |
| `impeccable` (v4.13.22) | `https://github.com/pbakaus/impeccable` | `98b3a9d307d5e2477bac5fba66b557c8728bf3ad` | `.agents/skills/impeccable` → `.agents/skills/impeccable` | Apache-2.0 | 2026-12-30 | UX critique / audit 评审维度（对比度、截断、一致性、错误态、边界情况） |
| `emil-design-eng` | `https://github.com/emilkowalski/skills` | `3ee2f065beba5b627beba0217d79d17b9c2a8423` | `skills/emil-design-eng` → `.agents/skills/emil-design-eng` | MIT (Emil Kowalski) | 2026-12-30 | 动效决策框架、时长上限、进入/退出缓动、中断平滑与减少动效规范 |
| `raycast-DESIGN.md` | `https://github.com/VoltAgent/awesome-design-md` | `990a5dcc995de6690a4af28ad65c2cad0b2eb475` | `design-md/raycast/DESIGN.md` → `.agents/references/raycast-DESIGN.md` | MIT (VoltAgent) | 2026-12-30 | 仅参考：键盘优先、紧凑层级、发丝线微层叠；保留拾词暖纸墨绿配色 |
| Vercel Web Interface Guidelines | `https://github.com/vercel-labs/web-interface-guidelines` | `434b7f91364665f2f733b310ec54809bf8f37937` | 未内置（仅参考） | MIT (Vercel Labs) | 2026-12-30 | 仅参考：提炼通用交互原则（反馈、焦点、截断、错误文案、布局稳定）至 `DESIGN.md`，不引入 Web 技术栈 |
| Apple Human Interface Guidelines | `https://developer.apple.com/design/human-interface-guidelines` | 在线规范（无 commit） | 未内置（仅参考） | Apple 文档 | 2026-12-30 | 仅参考：清晰度、克制、层级与可访问性原则已提炼至 `DESIGN.md` |
