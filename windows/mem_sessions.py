"""Explicit transcript access. No index or conversation copies are created."""
from collections import Counter
from contextlib import closing
from itertools import groupby, islice
import json
from pathlib import Path
import sqlite3
import time

import mem_core as core
import mem_windows_io as fs

SOURCES = {}
DB = Path.home() / ".local/share/opencode/opencode.db"


def messages(db):
    # Restrict SQLite to text messages. Never select credentials, tool calls or reasoning.
    if fs.redirected(db):
        return
    db = db.resolve()
    if not fs.verified(str(db), str(db.parent)):
        return
    wal, shm = Path(str(db) + "-wal"), Path(str(db) + "-shm")
    if fs.redirected(wal) or fs.redirected(shm):
        raise ValueError("Redirected SQLite sidecar")
    if wal.exists() and wal.stat().st_size and not shm.exists():
        raise ValueError("Live WAL without SHM, skipping to avoid writes")
    uri = db.as_uri() + "?mode=ro" + ("" if wal.exists() and shm.exists() else "&immutable=1")
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as con:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "session_message" in tables:
            sql = """SELECT session_id, time_updated, data, type FROM session_message
                     WHERE type IN ('user','assistant') ORDER BY session_id, seq"""
        elif "part" in tables:
            sql = "SELECT session_id, time_updated, data, 'part' FROM part ORDER BY session_id, time_created"
        else:
            raise ValueError("Unrecognized OpenCode schema")
        for key, rows in groupby(con.execute(sql), lambda row: row[0]):
            if not isinstance(key, str) or not key:
                continue
            lines, stamp = [], 0
            for _, updated, raw, kind in rows:
                if isinstance(updated, (int, float)):
                    stamp = max(stamp, updated / 1000)
                try:
                    data = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if not isinstance(data, dict):
                    continue
                if kind == "user" or (kind == "part" and data.get("type") == "text"):
                    lines.extend(str(data.get("text", "")).splitlines())
                if kind == "assistant" and isinstance(data.get("content"), list):
                    for item in data["content"]:
                        if isinstance(item, dict) and item.get("type") == "text":
                            lines.extend(str(item.get("text", "")).splitlines())
            if lines:
                yield "opencode://" + key, stamp, lines


def sources(agents, disabled, conf):
    seen = set()
    for name in sorted(agents):
        mode = core.get_agent_discovery_mode(conf, name)
        roots = {Path(p) for p in conf.get("session_roots", {}).get(name, [])}
        for root, pattern in SOURCES.get(name, []):
            if mode == "explicit" and root not in roots:
                continue
            if not root.is_dir() or fs.redirected(root):
                continue
            # TEMP and USERPROFILE may use 8.3 aliases. Check links before expanding them.
            root = root.resolve()
            for path in root.glob(pattern):
                if path in seen or ".git" in path.parts or any(core.is_within(str(path), x) for x in disabled):
                    continue
                if not fs.verified(str(path), str(root)):
                    continue
                seen.add(path)
                try:
                    yield name, str(path), path.stat().st_mtime, str(root)
                except OSError:
                    continue


def transcript_lines(fh):
    """Normalize JSON Unicode escapes without changing physical line numbers."""
    for line in fh:
        if "\\u" in line:
            try:
                rendered = json.dumps(json.loads(line), ensure_ascii=False)
            except (ValueError, RecursionError):
                pass  # A live producer may not have finished the last record.
            else:
                line = rendered.encode("utf-8", "replace").decode("utf-8")
        yield line


def match(lines, groups, args):
    covered, snippets = set(), []
    escaped_query = any("\\" in word or '"' in word for group in groups for word in group["variants"])
    for number, line in enumerate(lines, 1):
        folded = line.casefold()
        if escaped_query and ('\\\\' in folded or '\\"' in folded):
            folded = folded.replace("\\\\", "\\").replace('\\"', '"')
        first = len(folded)
        for i, group in enumerate(groups):
            for word in group["variants_cf"]:
                pos = folded.find(word)
                if pos >= 0:
                    covered.add(i)
                    first = min(first, pos)
                    break
        if first < len(folded) and not args.files_only and len(snippets) < args.per_file:
            plain = line.replace("\\\\", "\\").replace('\\"', '"')
            snippets.append({"line": number, "text": core.matched_excerpt(plain, groups, args.max_chars)})
        if len(covered) == len(groups) and (args.files_only or len(snippets) >= args.per_file):
            break
    if not covered or (args.strict_and and len(covered) != len(groups)):
        return None
    result = {"covered_groups": len(covered), "full_coverage": len(covered) == len(groups)}
    if not args.files_only:
        result["snippets"] = snippets
    return result


def show(lines, args, name, path):
    bounds = core.parse_line_range(args.lines) if args.lines else (1, args.max_lines)
    if not bounds or args.section:
        raise ValueError("Use --lines START:END for a transcript")
    start, end = bounds
    selected = (line.rstrip("\r\n") for line in islice(lines, start - 1, end))
    kept, last, reason = core.clamp_lines_output(selected, start, args.max_lines, args.max_chars)
    if not kept:
        raise ValueError("Start line exceeds the available session lines")
    content = "\n".join(kept)
    if args.json:
        print(json.dumps(dict(agent=name, path=path, start_line=start, end_line=last,
                              truncated=bool(reason), content=content), ensure_ascii=False))
    else:
        print(content)


def run(args, conf):
    only = core.parse_only(conf, args.agent, as_json=args.json)
    agents = set(conf.get("session_agents", [])) & set(conf["agents"])
    if only:
        agents &= only
    disabled = {str(Path(core.resolve_config_path(s["path"])).resolve()) for s in conf.get("stores", {}).values()
                if s.get("disabled") and s.get("path")}
    search = args.cmd == "search"
    reading = args.cmd == "show"
    cutoff = time.time() - args.since * 86400 if search and args.since is not None else 0
    aliases, warnings = core.load_aliases()
    groups = core.build_term_groups(args.words, aliases) if search else []
    files = [f for f in sources(agents, disabled, conf) if f[2] >= cutoff]
    candidates = None
    if search and args.backend != "python" and files:
        candidates = fs.candidates([f[1] for f in files], groups, json_lines=True)
        if candidates is None and args.backend == "rg":
            warnings.append("rg unavailable, using Python")
    counts, results = Counter(), []

    def collect(name, path, stamp, lines):
        info = match(lines, groups, args)
        if info:
            results.append(dict(info, path=path, agent=name, mtime=stamp, date=core.fmt_date(stamp)))

    target = None
    if reading and not args.path.startswith("opencode://") and not fs.redirected(args.path):
        target = Path(args.path).resolve()
    for name, path, stamp, root in files:
        counts[name] += 1
        if args.cmd == "map" or (reading and target != Path(path)):
            continue
        if candidates is not None and path not in candidates:
            continue
        try:
            with fs.open_source(path, root) as fh:
                if reading:
                    return show(transcript_lines(fh), args, name, path)
                collect(name, path, stamp, transcript_lines(fh))
        except OSError:
            warnings.append("Skipped unreadable session: " + path)

    if "opencode" in agents and (not reading or args.path.startswith("opencode://")) and not any(core.is_within(str(DB), x) for x in disabled):
        try:
            for path, stamp, lines in messages(DB):
                counts["opencode"] += 1
                if reading and args.path == path:
                    return show(lines, args, "opencode", path)
                if search and stamp >= cutoff:
                    collect("opencode", path, stamp, lines)
        except (sqlite3.Error, ValueError, OSError) as exc:
            if reading:
                raise ValueError("Cannot read OpenCode session: " + str(exc)) from exc
            warnings.append("OpenCode: " + str(exc))
    if reading:
        raise ValueError("Session not found in authorized sources")
    data = {"version": core.VERSION, "sessions": dict(counts), "warnings": warnings}
    if search:
        results.sort(key=lambda hit: (hit["covered_groups"], hit["mtime"]), reverse=True)
        data.update(total_hits=len(results), hits=results[:args.limit])
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if search:
        for hit in data["hits"]:
            print("[{}/session] {} {}".format(hit["agent"], hit["date"], hit["path"]))
            for item in hit.get("snippets", []):
                print("  :{}  {}".format(item["line"], item["text"]))
        print("Matching sessions:", len(results))
    else:
        for name in sorted(agents):
            print(f"{name}: {counts[name]} sessions")
    for warning in warnings:
        print("  !", warning)
