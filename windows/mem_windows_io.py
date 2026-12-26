"""Local filesystem operations for mem. Windows lacks dir_fd and O_NOFOLLOW."""
import json
import os
import stat
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

from mem_core import allowed_layers, classify_layer, display_path, is_within

IGNORE = {".git", ".codex-baseline"}
BUILD = {".worktrees", "worktrees", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"}
NOTES = {"agents.md", "claude.md", "claude.local.md", "gemini.md", "memory.md"}
FOLDERS = {"memory", "memories", ".memory", "rules"}
CODEX_ROOTS = set()
RG = shutil.which("rg")
if not RG:
    bundled = Path(__file__).with_name("mem-rg.exe")
    if bundled.is_file():
        RG = str(bundled)


def redirected(path):
    """Reject symlinks and reparse points including directory junctions on Python 3.8."""
    path = Path(path).absolute()
    for entry in (path, *path.parents):
        try:
            info = entry.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return True
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return True
    return False


def verified(path, root):
    path = os.path.abspath(path)
    return (is_within(path, root) and not redirected(path)
            and os.path.normcase(os.path.realpath(path)) == os.path.normcase(path)
            and os.path.isfile(path))


def final_path(fh):
    """Check the file actually opened even if a directory was swapped since enumeration."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    get_name = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
    get_name.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    get_name.restype = wintypes.DWORD
    buf = ctypes.create_unicode_buffer(32768)
    length = get_name(msvcrt.get_osfhandle(fh.fileno()), buf, len(buf), 0)
    if not 0 < length < len(buf):
        raise ctypes.WinError(ctypes.get_last_error())
    name = buf.value
    if name.startswith("\\\\?\\UNC\\"):
        return "\\\\" + name[8:]
    return name[4:] if name.startswith("\\\\?\\") else name


@contextmanager
def open_source(path, root):
    if not verified(path, root):
        raise OSError("Unverified memory path")
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise OSError("Not a regular file")
        if os.name == "nt" and os.path.normcase(final_path(fh)) != os.path.normcase(path):
            raise OSError("Redirected memory file")
        yield fh


def read_lines(real_path, root_real):
    try:
        with open_source(real_path, root_real) as fh:
            return fh.read().splitlines()
    except (OSError, ValueError):
        return None


def project_paths(root):
    """First enumerate names only. Apply the same Python policy for both backends."""
    if RG:
        command = [RG, "--no-config", "--files", "--hidden", "--no-ignore", "-0",
                   "--iglob", "{AGENTS,CLAUDE,CLAUDE.local,GEMINI,MEMORY}.md",
                   "--iglob", "**/{memory,memories,.memory,rules}/**/*.md",
                   "--iglob", "!**/{" + ",".join(sorted(IGNORE | BUILD)) + "}/**", "--", root]
        try:
            proc = subprocess.run(command, capture_output=True, timeout=60)
            if proc.returncode in (0, 1):
                yield from (Path(s) for s in proc.stdout.decode("utf-8").split("\0") if s)
                return
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            pass
    yield from walk(root, IGNORE | BUILD)


def walk(root, ignore):
    # Validate the root once, then inspect each directory entry without following junctions.
    pending = [root]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for item in entries:
                    if item.name.lower() in ignore or item.is_symlink():
                        continue
                    if item.is_dir(follow_symlinks=False):
                        info = item.stat(follow_symlinks=False)
                        if not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            pending.append(item.path)
                    elif item.name.lower().endswith(".md"):
                        yield Path(item.path)
        except OSError:
            continue


def discover_files(store_list, raw=False, deep=False, include_all_layers=False):
    layers = allowed_layers(raw, deep)
    by_real, warnings = {}, []
    for store in store_list:
        root, agent = store["real"], store["agent"]
        if redirected(root):
            continue
        if agent == "project":
            paths = project_paths(root)
        elif agent == "antigravity" and Path(root).name == "brain":
            # The hidden log/chunk tree can be huge. Only immediate Markdown artifacts.
            paths = Path(root).glob("*/*.md")
        else:
            paths = walk(root, IGNORE)
        for path in paths:
            try:
                rel = path.relative_to(root)
            except ValueError:
                continue
            parts = {s.lower() for s in rel.parts[:-1]}
            if parts & IGNORE or path.suffix.lower() != ".md":
                continue
            if agent == "project" and (parts & BUILD or
                    (path.name.lower() not in NOTES and not parts & FOLDERS)):
                continue
            # Store aliases and overlapping projects must never reclassify Codex as L1.
            parents = set(path.parents)
            owners = CODEX_ROOTS.intersection(parents)
            if owners and agent != "codex":
                continue
            if agent == "project" and (".codex" in parts or path.name.lower() == "raw_memories.md"):
                continue
            real = str(path)
            if real in by_real or any(is_within(real, dr) for dr in store.get("disabled_reals", ())):
                continue
            if not verified(real, root):
                warnings.append("Skipped redirected or missing file: " + display_path(real))
                continue
            layer = classify_layer(agent, root, real)
            if agent == "codex":
                if path.name.lower() == "raw_memories.md":
                    layer = "L3"
                elif rel.parts[0].lower() == "extensions" or any(
                        path.relative_to(base).parts[0].lower() == "extensions" for base in owners):
                    layer = "L4"
            if not include_all_layers and layer not in layers:
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            by_real[real] = dict(real=real, display=display_path(real), rel=rel.as_posix(),
                                 store=store["key"], store_real=root, agent=agent, layer=layer,
                                 size=info.st_size, mtime=info.st_mtime, archived=store["archived"],
                                 weight=store["weight"])
    return list(by_real.values()), by_real, warnings


def candidates(paths, groups, json_lines=False):
    """Pass only individually authorized paths to rg. Stay below CreateProcess limits."""
    if not RG:
        return None
    argv = [RG, "--no-config", "-ilF", "--null", "--text"]
    escapes = set()
    for group in groups:
        for word in group["variants"]:
            argv.extend(("-e", word))
            if json_lines:
                encoded = json.dumps(word, ensure_ascii=False)[1:-1]
                if encoded != word:
                    argv.extend(("-e", encoded))
                # Match only escapes for query characters. A bare \u matches huge
                # unrelated tool outputs and defeats the JSONL prefilter.
                for char in set(word + word.swapcase()):
                    escapes.add("\\u%04x" % ord(char) if ord(char) <= 0xffff
                                else json.dumps(char, ensure_ascii=True)[1:-1])
    for pattern in sorted(escapes):
        argv.extend(("-e", pattern))
    argv.append("--")
    matches = set()
    batch, length = [], 0
    for path in [*paths, None]:
        if batch and (path is None or length + len(path) > 12000):
            try:
                result = subprocess.run(argv + batch, capture_output=True, timeout=120)
                if result.returncode not in (0, 1):
                    return None
                matches.update(result.stdout.decode("utf-8").split("\0"))
            except (OSError, UnicodeError, subprocess.TimeoutExpired):
                return None
            batch, length = [], 0
        if path is not None:
            batch.append(path)
            length += len(path) + 3
    return matches


def scan_store_rg(store, store_files, by_real, groups, raw=False, deep=False):
    from mem_core import scan_store_python
    names = candidates([f["real"] for f in store_files], groups)
    if names is None:
        return {}, ["rg unavailable; using Python"], False
    hits, warnings = scan_store_python([f for f in store_files if f["real"] in names], groups)
    return hits, warnings, True
