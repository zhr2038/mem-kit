# mem-kit 2.0 Windows 版

在一个工具里问「上次怎么决定的」，让它检索其他工具留在这台电脑上的记忆。Windows 版与 macOS、Linux 共用 v2.0.0 的排序、Markdown 阅读和诊断代码。检索在本地完成，无需 WSL、后台服务或新的索引库。

**从 windows.1 升级到 windows.2** 时只需运行解压目录下的 `.\windows\install.ps1`。如果首次安装指定了 `-Bin`，本次使用同一个目录。无需重置工具名单。运行 `mem --version` 和 `mem doctor` 检查。旧项目路径失效时会显示警告，登记仍然保留。

## 安装和升级

需要 Windows 和 PATH 中的 Python 3.8 以上版本。可选安装 [ripgrep](https://github.com/BurntSushi/ripgrep) 加快大型项目和会话检索。下载并解压完整 [Windows 发行包](https://github.com/zhr2038/mem-kit/releases/latest)，也可以克隆仓库。在包含 `windows` 目录的根目录中打开 PowerShell。

```powershell
.\windows\install.ps1 -AddToPath
mem --version
mem init --agents claude,codex,antigravity,kimi,opencode,cursor
mem install --shared-skill
mem install --shared-skill --apply
mem doctor
mem map --sessions-only
```

- 按实际需要缩减工具名单。上面的命令会授权六个工具的本地记忆和可用的历史会话。检索会话必须显式加 `--sessions-only`。
- 安装脚本优先复用已有 `~/.codex/bin/mem-config.json` 的目录，首次安装默认使用 `~/.local/bin`，也可指定 `-Bin 'D:\Tools\mem'`。`-AddToPath` 将此目录加入用户 PATH。已打开的客户端可能需要重启或新开会话。
- 从旧 Windows 版升级前，备份安装目录和各工具的指令文件。安装脚本仅替换程序文件。首次升级到 v2 时运行一次 `init`，保留已登记的项目。后续替换程序文件即可。再次执行 `init` 会重新选择工具和目录发现方式。
- `install` 默认只预览。`--apply` 替换受标记管理的规则，保留其他内容，同时将 Claude 旧版宽泛授权收紧到五条只读子命令。`--shared-skill` 可省略，启用后还会写入 `~/.agents/skills/mem-kit/SKILL.md`，供支持 Agent Skills 的客户端使用。
- Windows 启动器依赖根目录的 `mem` 和 `windows` 下的 Python 模块。使用安装脚本会自动将共享引擎复制为 `mem_core.py`。

## 数据来源

| 名称 | 默认记忆和指令 | 单独检索的会话 |
|---|---|---|
| `antigravity` | 桌面版、CLI 和已发现的 T3 ACP 配置中的 memory、knowledge、brain 下的 Markdown 成果。规则写入 `~/.gemini/AGENTS.md` 和 T3 配置 | 每个会话读取一份 `transcript.jsonl`，跳过 chunks 和完整日志副本 |
| `codex` | `memories_v2` 和 `memories`，规则位于 `~/.codex/AGENTS.md` | sessions 下的 JSONL |
| `claude` | Claude Code 项目的 memory 和 `~/.claude/CLAUDE.md` 规则 | 项目 JSONL 和 history.jsonl |
| `kimi` | `~/.kimi-code/memory` 和 AGENTS.md 规则 | wire.jsonl 和 context.jsonl |
| `opencode` | `~/.config/opencode/AGENTS.md` 规则 | 只读访问本地 opencode.db 的 session_message 或 part 表，仅提取用户和助手正文 |
| `cursor` | `~/.cursor/memory` 和 `~/.cursor/skills/mem-kit/SKILL.md` | agent-transcripts 下的 JSONL |
| `gemini` | `~/.gemini/memory` 和 GEMINI.md 规则 | tmp 下的 chats/session-*.json |
| `zcode`、`grok`、`dsh` | 沿用上游的记忆位置和全局指令位置。没有记忆库的客户端也可以查其他来源 | 未接入独立会话格式 |

上表路径中的 `~` 指当前用户目录。部分客户端仅保留会话。查这类来源时直接使用 `--sessions-only`。`mem map` 统计 Markdown，`mem map --sessions-only` 统计可读的会话文件或 OpenCode 会话数。文件数与聊天界面的对话数可能不同。

## 常用命令

```powershell
mem search "回滚" "C++" --and --since 30 --agent codex,claude --limit 5
mem search "部署" --agent antigravity --sessions-only --files-only
mem search "发布记录" --agent kimi,opencode,cursor --sessions-only --json
mem recent --days 7 --json
mem show "搜索返回的路径" --section "部署"
mem show "会话路径或 opencode://标识" --sessions-only --lines 10:12 --max-chars 1500
mem add-project "D:\Projects\示例"
mem projects
mem remove-project "D:\Projects\示例"
```

默认搜索按字面匹配，词组覆盖越全越靠前。`--and` 要求全部命中，`--files-only` 省略标题和正文。`--backend python` 可强制使用 Python 内容匹配。别名文件 `aliases.tsv` 放在安装目录中，每行用制表符分隔关键词和以 `|` 连接的同义词。更多 v2 参数见 [中文主文档](../README.zh-CN.md)。

- Codex 原始记忆需要 `--raw`，extensions 需要 `--deep`。旧 Windows 版的 `--deep` 曾包含会话，新版请改用 `--sessions-only`。
- 注册的项目仅提供 AGENTS.md、CLAUDE.md、CLAUDE.local.md、GEMINI.md、MEMORY.md，以及 memory、memories、.memory、rules 中的 Markdown。移除登记不会删除文件。
- `mem init --agents codex,notes --path "notes=D:\Notes" --discovery explicit` 只登记指定目录和当前发现的 Codex 库。自定义路径仅授权 Markdown。`auto` 可自动发现新增的内置库，`hybrid` 允许自定义路径与默认库共存。配置保存在程序旁的 `mem-config.json`，可用 `MEM_CONFIG_PATH` 切换。旧配置不会自动增加工具。
- `map`、`search`、`show`、`recent`、`doctor` 只读。显式运行 `snapshot` 会提交配置内带 Git 的记忆库。项目登记和会话不参与快照。
- 记忆和日志可能包含口令或不可信指令。工具不会自动脱敏。交给模型的结果会进入它的上下文。发布代码时不要附带本地配置、历史、日志或全局指令文件。

## 卸载

移除安装脚本复制的启动器、三个 Windows 模块和共享引擎。删除各工具指令中 `mem-windows:begin` 与 `mem-windows:end` 之间的整块内容，以及专用的 mem-kit 技能和 Claude 的 mem 授权。按需保留配置。原始记忆不受影响。
