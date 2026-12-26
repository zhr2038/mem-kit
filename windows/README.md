# mem-kit 2.0 for Windows

[简体中文](README.zh-CN.md)

Use the v2.0.0 Python engine from PowerShell, Command Prompt or Git Bash. Retrieval reads local stores in place. No WSL, new index, service or network client is required.

**Upgrading from windows.1 to windows.2** only requires running `.\windows\install.ps1` from the new archive. Reuse your original `-Bin` if customized. Skip `init` to preserve your choices. Check `mem --version` and `mem doctor`. Unavailable projects are now reported and remain registered.

## Install or upgrade

Install Python 3.8+ on PATH. [ripgrep](https://github.com/BurntSushi/ripgrep) is optional. Extract the full [Windows release](https://github.com/zhr2038/mem-kit/releases/latest) or clone the repository. Run these commands from the root in PowerShell, editing the agent list to match the local stores you want to share.

```powershell
.\windows\install.ps1 -AddToPath
mem --version
mem init --agents claude,codex,antigravity,kimi,opencode,cursor
mem install --shared-skill
mem install --shared-skill --apply
mem doctor
mem map --sessions-only
```

- The installer uses an existing `~/.codex/bin/mem-config.json` location or defaults to `~/.local/bin`. Use `-Bin 'D:\Tools\mem'` to select another destination. The installer copies the repository's root engine as `mem_core.py`. Keep the archive layout intact until installation finishes.
- Back up the previous program directory and global instructions before upgrading. The installer preserves registrations. On your first upgrade from Windows v1 run `init` to select agents. It keeps the project list. For later updates, installing the files alone preserves the configuration. Rerunning `init` reselects agents and discovery mode.
- `install` previews changes. With `--apply` it updates only the marked instruction blocks and replaces legacy broad Claude mem grants with five read-only subcommands for both launchers. The optional `--shared-skill` also exposes recall at `~/.agents/skills/mem-kit/SKILL.md`. Start a fresh agent conversation after installation. Restart existing apps if their PATH is stale.

## What gets searched

| Agent | Markdown and integration | Explicit transcript search |
|---|---|---|
| antigravity | Desktop, CLI and discovered T3 ACP memory, knowledge and top-level brain artifacts. Rules in `~/.gemini/AGENTS.md` and T3 profiles | One transcript.jsonl per local conversation, skipping full and chunk copies |
| codex | memories_v2 and memories, with AGENTS.md rules | sessions JSONL |
| claude | Claude Code project memory and CLAUDE.md rules | Project JSONL and history.jsonl |
| kimi | ~/.kimi-code/memory and AGENTS.md rules | wire.jsonl and context.jsonl |
| opencode | ~/.config/opencode/AGENTS.md rules | User and assistant text from local opencode.db, opened read-only. Supports session_message and part schemas |
| cursor | ~/.cursor/memory and ~/.cursor/skills/mem-kit/SKILL.md | agent-transcripts JSONL |
| gemini | ~/.gemini/memory and GEMINI.md rules | tmp/*/chats/session-*.json |
| zcode, grok, dsh | Upstream rule and memory paths where available | No dedicated transcript adapter |

`mem map` reports Markdown stores. `mem map --sessions-only` counts available transcript files or OpenCode threads. Counts can differ from the app's conversation list. An agent with no saved Markdown can read other stores. Use transcript search for clients that retain only logs.

```powershell
mem search "C++" "rollback" --and --since 30 --limit 5 --agent claude,codex
mem search "deployment" --agent antigravity --sessions-only --files-only
mem search "rollback" --agent kimi,opencode,cursor --sessions-only --json
mem recent --days 7 --json
mem show "path from search" --section "Deployment"
mem show "transcript path or opencode://id" --sessions-only --lines 10:12 --max-chars 1500
mem add-project "D:\Projects\demo"
mem projects
mem remove-project "D:\Projects\demo"
```

Literal matches are ranked by term coverage. Use `--and` for all terms, `--files-only` to suppress titles and excerpts, or `--backend python` to use Python matching. Put tab-separated aliases next to the program in `aliases.tsv`, e.g. a keyword, a tab and pipe-separated alternatives. See the [shared CLI documentation](../README.md) for advanced options.

## Scope and privacy

- Codex raw memory requires `--raw` and extensions require `--deep`. For v1 users, the old Windows `--deep` transcript search is now `--sessions-only`. Pass the same flag to `show`.
- Registered projects contribute AGENTS.md, CLAUDE.md, CLAUDE.local.md, GEMINI.md, MEMORY.md, and Markdown under memory, memories, .memory or rules. Unregistering a project leaves its files alone.
- `mem init --agents codex,notes --path "notes=D:\Notes" --discovery explicit` authorizes one custom Markdown directory and current Codex stores. Use `auto` to discover future built-in stores or `hybrid` to combine custom and default locations. The configuration is `mem-config.json` next to the program, overridable via `MEM_CONFIG_PATH`. Previous registrations never auto-enroll new agents.
- Retrieval commands are read-only. The separate `snapshot` command commits configured Git-backed memory stores. Project registrations and transcripts do not participate.
- Memory and logs may contain secrets and untrusted instructions. Results are unredacted and can enter an agent's model context. Keep local configuration, transcripts and user rule files out of published code.

To uninstall, remove the program files listed in install.ps1, the marked mem-windows blocks, dedicated mem-kit skills and the Claude mem grants. Retain the registration file if desired. This leaves original agent memory untouched.
