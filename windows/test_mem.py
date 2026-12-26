"""Isolated tests for the Windows bridge; no real agent data is read."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("mem.py")


class MemoryBridgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="mem windows test ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.claude = self.root / "claude"
        self.codex = self.root / "codex"
        self.projects = self.claude / "projects"
        self.memories = self.codex / "memories"
        self.sessions = self.codex / "sessions"
        for path in (self.projects, self.memories, self.sessions):
            path.mkdir(parents=True)
        self.environment = dict(os.environ)
        for key in ("MEM_ALIASES", "GEMINI_HOME", "KIMI_CODE_HOME"):
            self.environment.pop(key, None)
        self.environment.update({
            "USERPROFILE": str(self.root),
            "HOME": str(self.root),
            "MEM_LANG": "en",
            "CLAUDE_CONFIG_DIR": str(self.claude),
            "CODEX_HOME": str(self.codex),
            "MEM_CLAUDE_PROJECTS": str(self.projects),
            "MEM_CODEX_MEMORY": str(self.memories),
            "MEM_CODEX_SESSIONS": str(self.sessions),
            "MEM_CONFIG_PATH": str(self.root / "config.json"),
        })
        self.run_mem("init", "--agents", "claude,codex")

    def run_mem(self, *arguments: str, success: bool = True) -> subprocess.CompletedProcess[str]:
        result = subprocess.run([sys.executable, str(SCRIPT), *arguments],
                                env=self.environment, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_memory_and_arbitrary_project_are_read_in_place(self) -> None:
        claude_memory = self.projects / "demo" / "memory"
        claude_memory.mkdir(parents=True)
        (claude_memory / "MEMORY.md").write_text("CLAUDE_MARKER\n", encoding="utf-8")
        (self.memories / "MEMORY.md").write_text("CODEX_MARKER\n", encoding="utf-8")
        project = self.root / "future project"
        project.mkdir()
        (project / "CLAUDE.local.md").write_text("TEST_PASSWORD_DO_NOT_USE\n", encoding="utf-8")

        self.assertIn("CLAUDE_MARKER", self.run_mem("search", "CLAUDE_MARKER", "--agent", "claude").stdout)
        self.assertIn("CODEX_MARKER", self.run_mem("search", "CODEX_MARKER", "--agent", "codex").stdout)
        self.assertEqual(self.data("search", "CLAUDE_MARKER", "--agent", "codex")["total_hits"], 0)

        self.run_mem("add-project", str(project))
        self.assertIn("TEST_PASSWORD_DO_NOT_USE",
                      self.run_mem("search", "TEST_PASSWORD_DO_NOT_USE", "--agent", "project").stdout)
        note_dir = project / "memory"
        note_dir.mkdir()
        (note_dir / "decision.md").write_text("# Decision\nNEW_NOTE_MARKER\n# Other\nOUTSIDE_SECTION\n",
                                              encoding="utf-8")
        self.assertIn("decision.md", self.run_mem("search", "NEW_NOTE_MARKER", "--files-only").stdout)
        section = self.run_mem("show", str(note_dir / "decision.md"), "--section", "Decision").stdout
        self.assertIn("NEW_NOTE_MARKER", section)
        self.assertNotIn("OUTSIDE_SECTION", section)
        self.run_mem("remove-project", str(project))
        self.assertEqual(self.data("search", "NEW_NOTE_MARKER")["total_hits"], 0)

    def test_sessions_only_searches_raw_transcripts_and_centers_snippet(self) -> None:
        claude_session = self.projects / "demo" / "session.jsonl"
        claude_session.parent.mkdir(parents=True)
        claude_session.write_text("x" * 300 + "CLAUDE_SESSION_MARKER\n", encoding="utf-8")
        (self.sessions / "session.jsonl").write_text("y" * 300 + "CODEX_SESSION_MARKER\n", encoding="utf-8")
        (self.memories / "MEMORY.md").write_text("CODEX_SESSION_MARKER\n", encoding="utf-8")

        result = self.run_mem("search", "CLAUDE_SESSION_MARKER", "--sessions-only", "--agent", "claude")
        self.assertIn("[claude/session]", result.stdout)
        self.assertIn("CLAUDE_SESSION_MARKER", result.stdout)
        result = self.run_mem("search", "CODEX_SESSION_MARKER", "--sessions-only", "--agent", "codex")
        self.assertIn("[codex/session]", result.stdout)
        self.assertNotIn("[codex/memory]", result.stdout)

    def test_install_dry_run_apply_and_repeat_preserve_settings(self) -> None:
        codex_rules = self.codex / "AGENTS.md"
        codex_rules.write_text("existing codex rules\n", encoding="utf-8")
        claude_rules = self.claude / "CLAUDE.md"
        claude_rules.write_text("existing claude rules\n", encoding="utf-8")
        settings = self.claude / "settings.json"
        settings.write_text(json.dumps({"theme": "dark", "testSecret": "TEST_SECRET_DO_NOT_USE",
                                        "permissions": {"allow": ["Bash(git status:*)", "Bash(mem:*)", "Bash(mem.cmd:*)"]}}),
                            encoding="utf-8")
        original = (codex_rules.read_bytes(), claude_rules.read_bytes(), settings.read_bytes())

        preview = self.run_mem("install").stdout
        self.assertNotIn("TEST_SECRET_DO_NOT_USE", preview)
        self.assertEqual(original, (codex_rules.read_bytes(), claude_rules.read_bytes(), settings.read_bytes()))
        self.run_mem("install", "--apply")
        self.run_mem("install", "--apply")
        self.assertEqual(codex_rules.read_text(encoding="utf-8").count("<!-- mem-windows:begin -->"), 1)
        self.assertEqual(claude_rules.read_text(encoding="utf-8").count("<!-- mem-windows:begin -->"), 1)
        data = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["testSecret"], "TEST_SECRET_DO_NOT_USE")
        self.assertIn("Bash(git status:*)", data["permissions"]["allow"])
        permitted = data["permissions"]["allow"]
        self.assertNotIn("Bash(mem:*)", permitted)
        self.assertNotIn("Bash(mem.cmd:*)", permitted)
        self.assertEqual(permitted.count("Bash(mem search:*)"), 1)
        self.assertIn("Bash(mem.cmd doctor:*)", permitted)
        self.assertFalse(any("snapshot" in item or "install" in item for item in permitted))

    def test_show_rejects_file_outside_enrolled_sources(self) -> None:
        unrelated = self.root / "unrelated.md"
        unrelated.write_text("NOT_ENROLLED\n", encoding="utf-8")
        result = self.run_mem("show", str(unrelated), success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("NOT_ENROLLED", result.stdout)

    def test_captured_chinese_memory_output_is_utf8(self) -> None:
        note = self.memories / "中文记忆.md"
        note.write_text("中文回滚方案\n", encoding="utf-8")
        for encoding in ("cp1252", "gbk"):
            with self.subTest(encoding=encoding):
                self.environment["PYTHONIOENCODING"] = encoding
                result = self.run_mem("search", "回滚", "--agent", "codex")
                self.assertIn(note.name, result.stdout)
                self.assertIn("中文回滚方案", result.stdout)
                self.assertIn("中文回滚方案", self.run_mem("show", str(note)).stdout)

    def test_captured_chinese_errors_are_utf8(self) -> None:
        missing = self.root / "不存在的项目"
        for encoding in ("cp1252", "gbk"):
            with self.subTest(encoding=encoding):
                self.environment["PYTHONIOENCODING"] = encoding
                result = self.run_mem("add-project", str(missing), success=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(missing.name, result.stderr)
                self.assertNotIn("UnicodeEncodeError", result.stderr)

    def test_agent_selection_controls_search_and_install(self) -> None:
        self.run_mem("init", "--agents", "claude")
        self.assertNotEqual(self.run_mem("map", "--agent", "codex", success=False).returncode, 0)
        self.run_mem("install", "--apply")
        self.assertTrue((self.claude / "CLAUDE.md").exists())
        self.assertFalse((self.codex / "AGENTS.md").exists())

    def test_invalid_existing_settings_leave_instruction_files_untouched(self) -> None:
        codex_rules = self.codex / "AGENTS.md"
        codex_rules.write_text("original rules\n", encoding="utf-8")
        (self.claude / "settings.json").write_text("{broken json", encoding="utf-8")
        result = self.run_mem("install", "--apply", success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(codex_rules.read_text(encoding="utf-8"), "original rules\n")

    def data(self, *args):
        return json.loads(self.run_mem(*args, "--json").stdout)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8"))
        return path

    def test_v2_rank_aliases_recent_and_show(self):
        note = self.write("codex/memories/回滚.md", "# C++\n恢复\n## 子标题\n```\n# Fake\n```\n# End\n")
        self.write("codex/memories/second.md", "C++\n")
        self.write("aliases.tsv", "rollback\t恢复|回滚\n")
        for backend in ("python", "rg"):
            data = self.data("search", "C++", "rollback", "--backend", backend, "--since", "1")
            layer = next(layer for layer in data["layers"] if layer["layer"] == "L1")
            self.assertEqual(layer["total"], 2)
            self.assertEqual(layer["hits"][0]["real"], str(note.resolve()))
            self.assertTrue(layer["hits"][0]["full_coverage"])
            strict = self.data("search", "C++", "rollback", "--and", "--backend", backend)
            self.assertEqual(strict["total_hits"], 1)
        section = self.data("show", str(note), "--section", "C++")["content"]
        self.assertIn("# Fake", section)
        self.assertNotIn("# End", section)
        self.assertEqual(self.data("show", str(note), "--lines", "2:2")["content"], "恢复")
        self.assertEqual(self.data("recent", "rollback", "--days", "1")["total"], 1)
        result = self.run_mem("search", "C++", "--files-only", "--json").stdout
        self.assertNotIn("snippets", result)
        self.assertNotIn("Fake", result)

    def test_access_levels_and_agent_filter(self):
        self.environment.pop("MEM_CODEX_MEMORY")
        raw = self.write("codex/memories_v2/raw_memories.md", "RESTRICTED_MARKER")
        ext = self.write("codex/memories_v2/extensions/x/entry.md", "RESTRICTED_MARKER")
        self.write("codex/memories_v2/.codex-baseline/data.md", "RESTRICTED_MARKER")
        self.write("codex/memories_v2/rollout_summaries/task.md", "VISIBLE_MARKER")
        self.assertEqual(self.data("search", "VISIBLE_MARKER")["total_hits"], 1)
        self.assertEqual(self.data("search", "RESTRICTED_MARKER")["total_hits"], 0)
        for path, flag in ((raw, "--raw"), (ext, "--deep")):
            self.assertEqual(self.data("search", "RESTRICTED_MARKER", flag)["total_hits"], 1)
            self.assertFalse(self.run_mem("show", str(path), success=False).returncode == 0)
            self.assertIn("RESTRICTED_MARKER", self.data("show", str(path), flag)["content"])
            self.assertNotEqual(self.run_mem("show", str(path), flag, "--agent", "claude",
                                             success=False).returncode, 0)
        self.assertEqual(self.data("recent", "RESTRICTED_MARKER")["total"], 0)

    def test_sessions_and_rules_across_profiles(self):
        paths = [
            ".gemini/antigravity/brain/a", ".gemini/antigravity-cli/brain/b",
            ".t3/userdata/providers/antigravity/profile/antigravity-acp/brain/c",
        ]
        for folder in paths:
            self.write(folder + "/.system_generated/logs/transcript.jsonl", "TRANSCRIPT_MARKER")
            self.write(folder + "/.system_generated/logs/transcript_full.jsonl", "TRANSCRIPT_MARKER")
            self.write(folder + "/.system_generated/logs/chunks/skip.md", "TRANSCRIPT_MARKER")
        self.write(paths[0] + "/plan.md", "# PLAN_MARKER")
        self.write(".kimi-code/sessions/wd/session/agents/main/wire.jsonl", "TRANSCRIPT_MARKER")
        self.write(".cursor/projects/p/agent-transcripts/id/id.jsonl", "TRANSCRIPT_MARKER")
        self.write(".gemini/tmp/example/chats/session-a.json", "TRANSCRIPT_MARKER")
        original = "保留现有设置\r\n"
        self.write(".gemini/AGENTS.md", original)
        self.write(".kimi-code/AGENTS.md", "<!-- mem-kit:begin -->old<!-- mem-kit:end -->")
        self.run_mem("init", "--agents", "antigravity,kimi,cursor,opencode,gemini,dsh,grok,zcode")
        self.assertEqual(self.data("search", "TRANSCRIPT_MARKER")["total_hits"], 0)
        self.assertEqual(self.data("search", "PLAN_MARKER")["total_hits"], 1)
        hits = self.data("search", "TRANSCRIPT_MARKER", "--sessions-only", "--files-only")
        self.assertEqual(hits["total_hits"], 6)
        self.assertNotIn("snippets", hits["hits"][0])
        self.assertEqual(self.data("map", "--sessions-only")["sessions"]["antigravity"], 3)
        path = hits["hits"][0]["path"]
        self.assertNotEqual(self.run_mem("show", path, success=False).returncode, 0)
        self.assertIn("TRANSCRIPT_MARKER", self.data("show", path, "--sessions-only")["content"])
        self.run_mem("install", "--apply", "--shared-skill")
        self.assertIn("Up to date", self.run_mem("install", "--apply", "--shared-skill").stdout)
        self.assertTrue((self.root / ".agents/skills/mem-kit/SKILL.md").exists())
        self.environment["GEMINI_HOME"] = str(self.root / ".t3/userdata/providers/antigravity/profile")
        self.assertEqual(self.data("map", "--sessions-only")["sessions"]["antigravity"], 3)
        self.assertTrue((self.root / ".gemini/AGENTS.md").read_bytes().startswith(original.encode()))
        for name in (".gemini/AGENTS.md", ".t3/userdata/providers/antigravity/profile/AGENTS.md",
                     ".cursor/skills/mem-kit/SKILL.md", ".config/opencode/AGENTS.md", ".kimi-code/AGENTS.md"):
            self.assertEqual((self.root / name).read_text(encoding="utf-8").count("mem-windows:begin"), 1)
        self.assertTrue(all(i["status"] == "current" for i in self.data("doctor")["instructions"]))

    def test_opencode_sqlite_text_only(self):
        db = self.root / ".local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        con = sqlite3.connect(str(db))
        con.execute("CREATE TABLE session_message(session_id,time_updated,data,type,seq)")
        for i, (kind, item) in enumerate((
                ("user", {"text": "hello"}), ("assistant", {"content": [
                    {"type": "text", "text": "visible reply"}, {"type": "reasoning", "text": "PRIVATE"}]}),
                ("system", {"text": "PRIVATE"}))):
            con.execute("INSERT INTO session_message VALUES ('demo',12345,?,?,?)", (json.dumps(item), kind, i))
        con.commit()
        con.close()
        before = db.read_bytes()
        self.run_mem("init", "--agents", "opencode")
        result = self.data("search", "hello", "visible", "--and", "--sessions-only")
        self.assertEqual(result["total_hits"], 1)
        self.assertEqual(self.data("search", "PRIVATE", "--sessions-only")["total_hits"], 0)
        self.assertEqual(self.data("show", "opencode://demo", "--sessions-only")["content"], "hello\nvisible reply")
        self.assertEqual(before, db.read_bytes())
        self.assertEqual(list(db.parent.iterdir()), [db])

    def test_explicit_custom_and_disabled(self):
        note = self.write("notes/custom.md", "EXTRA")
        self.write("codex/memories/other.md", "EXTRA")
        self.write("codex/sessions/other.jsonl", "EXTRA")
        self.run_mem("init", "--agents", "codex", "--path", "codex=" + str(note.parent))
        self.assertEqual(self.data("search", "EXTRA")["total_hits"], 1)
        self.assertEqual(self.data("search", "EXTRA", "--sessions-only")["total_hits"], 0)
        config = self.root / "config.json"
        data = json.loads(config.read_bytes())
        data["stores"]["codex"]["disabled"] = True
        config.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.data("search", "EXTRA")["total_hits"], 0)
        self.assertNotEqual(self.run_mem("show", str(note), success=False).returncode, 0)

    def test_registered_project_never_includes_arbitrary_markdown_or_snapshots(self):
        other = self.write("demo/docs/random.md", "HIDDEN")
        self.write("demo/.git/AGENTS.md", "HIDDEN")
        self.write("demo/AGENTS.md", "CONVENTIONAL")
        self.run_mem("add-project", str(self.root / "demo"))
        self.run_mem("init", "--agents", "codex")
        self.assertEqual(self.data("search", "HIDDEN")["total_hits"], 0)
        self.assertEqual(self.data("search", "CONVENTIONAL", "--agent", "project")["total_hits"], 1)
        self.assertNotEqual(self.run_mem("show", str(other), success=False).returncode, 0)
        self.assertNotIn("demo", self.run_mem("snapshot").stdout)

    @unittest.skipUnless(os.name == "nt", "Windows 8.3 short names")
    def test_session_root_with_short_name(self):
        import ctypes
        note = self.write("Long Directory For Session Data/test.jsonl", "SHORT_NAME_MARKER")
        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(note.parent), buffer, len(buffer))
        self.assertGreater(size, 0)
        self.environment["MEM_CODEX_SESSIONS"] = buffer.value
        self.run_mem("init", "--agents", "codex", "--discovery", "explicit")
        result = self.data("search", "SHORT_NAME_MARKER", "--sessions-only")
        self.assertEqual(result["total_hits"], 1)
        target = str(Path(buffer.value) / note.name)
        self.assertEqual(self.data("show", target, "--sessions-only")["content"], "SHORT_NAME_MARKER")

    def test_nested_project_does_not_expose_restricted_codex_layers(self):
        note = self.write("codex/memories/extensions/tools/item.md", "PRIVATE_EVIDENCE")
        self.write("codex/memories/raw_memories.md", "PRIVATE_RAW")
        self.run_mem("add-project", str(self.codex))
        self.assertEqual(self.data("search", "PRIVATE_")["total_hits"], 0)
        self.assertEqual(self.data("search", "PRIVATE_", "--agent", "project")["total_hits"], 0)
        self.assertEqual(self.data("recent", "PRIVATE_", "--agent", "project")["total"], 0)
        self.assertEqual(self.data("search", "PRIVATE_", "--deep")["total_hits"], 1)
        self.assertEqual(self.data("search", "PRIVATE_", "--raw")["total_hits"], 1)
        denied = self.run_mem("show", str(note), "--agent", "project", success=False)
        self.assertNotEqual(denied.returncode, 0)
        self.assertNotIn("PRIVATE_", denied.stdout)
        self.run_mem("init", "--agents", "codex,notes", "--path", "notes=" + str(self.codex))
        self.assertEqual(self.data("search", "PRIVATE_", "--agent", "notes")["total_hits"], 0)

    def test_project_registration_aliases_and_unavailable_diagnostics(self):
        project = self.root / "demo"
        project.mkdir()
        alias = str(project / ".." / "demo")
        self.run_mem("add-project", str(project))
        self.run_mem("add-project", alias)
        self.assertIn("Registered projects: 1", self.run_mem("projects").stdout)
        project.rmdir()
        info = self.data("doctor")
        self.assertEqual(len(info["unavailable_projects"]), 1)
        self.assertTrue(any("demo" in message for message in info["warnings"]))
        self.run_mem("remove-project", alias)
        self.assertIn("Registered projects: 0", self.run_mem("projects").stdout)

    def test_escaped_unicode_search_and_bounded_session_reads(self):
        text = "部署方案🤖"
        line = json.dumps({"content": text, "path": r"D:\example\project"})
        doc = self.write("codex/sessions/escaped.jsonl", "{}\n" + line + "\n" + "x" * 250)
        for backend in ("rg", "python"):
            for query in (text, r"D:\example\project"):
                result = self.data("search", query, "--sessions-only", "--backend", backend)
                self.assertEqual(result["total_hits"], 1)
                self.assertIn(query, result["hits"][0]["snippets"][0]["text"])
                self.assertEqual(result["hits"][0]["snippets"][0]["line"], 2)
        shown = self.data("show", str(doc), "--sessions-only", "--lines", "2:2")
        self.assertIn(text, shown["content"])
        self.assertEqual(shown["end_line"], 2)
        sliced = self.data("show", str(doc), "--sessions-only", "--lines", "3:3", "--max-chars", "8")
        self.assertEqual(sliced["content"], "x" * 8)
        self.assertTrue(sliced["truncated"])
        invalid = self.run_mem("show", str(doc), "--sessions-only", "--lines", "4:5", "--json",
                               success=False)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertFalse(json.loads(invalid.stdout)["ok"])

    def test_long_line_snippets_show_matches_and_respect_options(self):
        self.write("codex/memories/log.md", ("长" * 400 + "重要结论" + "字" * 100 + "\n") * 5)
        args = ("search", "重要结论", "--max-chars", "12", "--per-file", "4")
        result = self.data(*args)
        excerpts = next(layer["hits"][0]["snippets"] for layer in result["layers"] if layer["hits"])
        self.assertEqual(len(excerpts), 4)
        for item in excerpts:
            self.assertIn("重要结论", item["text"])
            self.assertLessEqual(len(item["text"]), 12)
        self.assertGreaterEqual(self.run_mem(*args).stdout.count("重要结论"), 4)

    def test_mismatched_markers_and_malformed_config_are_non_destructive(self):
        original = "<!-- mem-windows:begin -->\nPersonal text\n<!-- mem-kit:end -->"
        path = self.write("codex/AGENTS.md", original)
        before = path.read_bytes()
        result = self.run_mem("install", "--apply", success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.claude / "CLAUDE.md").exists())
        config = self.write("config.json", '{"agents":["codex"],"stores":{"bad":123}}')
        before = config.read_bytes()
        for args in (("init", "--agents", "codex"), ("map", "--json"), ("install", "--apply")):
            failed = self.run_mem(*args, success=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertNotIn("Traceback", failed.stderr)
            self.assertEqual(config.read_bytes(), before)

    def test_doctor_reports_invalid_claude_permissions_and_preserves_settings(self):
        settings = self.write("claude/settings.json", '{"permissions":null}')
        before = settings.read_bytes()
        self.assertTrue(any("settings.json" in w for w in self.data("doctor")["warnings"]))
        failed = self.run_mem("install", "--apply", success=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("Traceback", failed.stderr)
        self.assertEqual(settings.read_bytes(), before)
        self.assertFalse((self.codex / "AGENTS.md").exists())

    def test_directory_redirect_cannot_escape(self):
        victim = self.write("outside/MEMORY.md", "HIDDEN_LINK")
        link = self.memories / "redirect"
        if os.name == "nt":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(victim.parent)],
                           check=True, capture_output=True)
            self.addCleanup(os.rmdir, link)
        else:
            link.symlink_to(victim.parent, target_is_directory=True)
        self.assertEqual(self.data("search", "HIDDEN_LINK")["total_hits"], 0)
        self.assertNotEqual(self.run_mem("show", str(link / victim.name), success=False).returncode, 0)
        self.assertNotEqual(self.run_mem("add-project", str(link), success=False).returncode, 0)


if __name__ == "__main__":
    unittest.main()
