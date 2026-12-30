#!/usr/bin/env python3

# conventions/check.py - Counts where a repository misses the shared code conventions, by rule.
# Usage: python3 check.py [REPO] [--list RULE] [--update] [--strict] [--json FILE]
#
# It reports and passes by default. With --strict it fails when a count is above the baseline in the repository's
# .conventions.json; --update writes that baseline. A count may fall, never rise. "ignore" there lists paths to skip.

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml

HERE = Path(__file__).resolve().parent
SETTINGS = ".conventions.json"

# Rule ID to what a miss means, in the order they print
RULES = {
    "ALL-01": "file over 400 lines",
    "ALL-12": "no header line",
    "ALL-02": "vague file or folder name",
    "TS-01": "default export",
    "TS-03": "`any`",
    "TS-04": "`!` outside tests",
    "TS-05": "name in the wrong case",
    "TS-06": "`use` name or hook call that isn't a hook's",
    "TS-08": "effect with missing dependencies",
    "TS-12": "file name not in kebab-case",
    "TS-13": "folder over 40 files",
    "TS-15": "files that import each other in a circle",
    "TS-17": "browser storage used directly, not through `@neon1llc/ui/browser-store`",
    "JS-02": "`var`, or `let` that never changes",
    "JS-04": "empty block",
    "JS-05": "unused name",
    "CSS-01": "raw color or layer number",
    "CSS-03": "ID selector or class name",
    "CSS-04": "`!important`",
    "CSS-05": "old min- or max-width form",
    "CSS-06": "hover repaints a pressed control",
    "CSS-07": "selector written twice",
    "CSS-10": "icon drawn in a stylesheet",
    "CSS-11": "layout set twice for one selector",
    "CSS-12": "gap, margin, or padding off the spacing scale",
    "MIX-01": "style written in TSX",
    "SH-01": "not strict Bash",
    "SH-02": "ShellCheck finding",
    "SH-03": "indent not in steps of 2 spaces",
    "SH-08": "script not executable",
    "PY-02": "public function without type hints",
    "PY-03": "bare except, shared default, or shell string",
    "PY-05": "imports out of order",
    "TF-02": "variable or output without type or description",
    "TF-03": "block without a comment",
    "TF-04": "test of the environment's name",
    "GHA-01": "action not pinned",
    "GHA-02": "permissions wider than needed",
    "GHA-03": "outside text inside `run`",
    "GHA-04": "checkout keeps its token",
    "GHA-07": "job without a timeout",
    "GHA-08": "long `run` block",
    "GHA-09": "workflow fault",
    "MD-01": "more than one title",
    "MD-02": "code block without a language",
    "REPO-03": "changelog heading without a version and date",
    "REPO-05": "copy of a file owned elsewhere",
    "REPO-08": "missing baseline file",
    "REPO-09": "license that isn't the approved text, word for word",
    "REPO-10": "own trademark page, where the shared one covers it",
}
# A linter's own rule name to ours
ESLINT = {
    "@typescript-eslint/no-explicit-any": "TS-03",
    "@typescript-eslint/no-non-null-assertion": "TS-04",
    "@typescript-eslint/naming-convention": "TS-05",
    "react-hooks/rules-of-hooks": "TS-06",
    "react-hooks/exhaustive-deps": "TS-08",
    "no-var": "JS-02",
    "prefer-const": "JS-02",
    "no-empty": "JS-04",
    "@typescript-eslint/no-unused-vars": "JS-05",
}
STYLELINT = {
    "color-no-hex": "CSS-01",
    "selector-max-id": "CSS-03",
    "selector-class-pattern": "CSS-03",
    "neon1/no-important": "CSS-04",
    "neon1/hover-under-pressed": "CSS-06",
    "neon1/no-drawn-icon": "CSS-10",
    "media-feature-range-notation": "CSS-05",
    "no-duplicate-selectors": "CSS-07",
}
ZIZMOR = {
    "unpinned-uses": "GHA-01",
    "excessive-permissions": "GHA-02",
    "template-injection": "GHA-03",
    "artipacked": "GHA-04",
}
SKIP = re.compile(r"(^|/)(vendor|third_party|node_modules|dist|fixtures|testdata|generated|__snapshots__)/|\.min\.|\.d\.ts$|-lock\.json$")
CODE = {".ts", ".tsx", ".mts", ".js", ".mjs", ".cjs", ".css", ".html", ".sh", ".py", ".tf", ".yml", ".yaml"}
SCRIPT = {".ts", ".tsx", ".mts", ".js", ".mjs", ".cjs"}
KEBAB = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*(\.[a-z0-9-]+)*")
SNAKE = re.compile(r"_{0,2}[a-z0-9]+(_[a-z0-9]+)*_{0,2}\.\w+")
VAGUE = {"utils", "util", "helpers", "helper", "misc", "common", "stuff"}


# One repository's tracked files, and the misses found so far
class Repo:
    def __init__(self, root: Path):
        self.root = root
        path = root / SETTINGS
        self.settings = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        ignored = tuple(self.settings.get("ignore", ()))
        listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True)
        self.tracked = [name for name in listed.stdout.split("\0") if name and (root / name).is_file()]
        self.misses: dict[str, list[str]] = defaultdict(list)
        self.ran: dict[str, int] = {}
        self.files = []
        self.scripts: list[str] | None = None
        for name in self.tracked:
            if SKIP.search(name) or name.startswith(ignored) or self.generated(name):
                continue
            # A copy answers to the rules where its source lives; here it counts as a copy, unless CI compares it with that source
            if source := self.copied_from(name):
                if not self.compared(name):
                    self.add("REPO-05", f"{name} from {source}")
            else:
                self.files.append(name)

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8", errors="replace")

    # A generated file answers to its generator
    def generated(self, name: str) -> bool:
        if Path(name).suffix not in CODE:
            return False
        head = self.read(name)[:600].lower()
        return "generated" in head and ("do not edit" in head or "don't edit" in head or "@generated" in head)

    # A copy's header still names its source's path
    def copied_from(self, name: str) -> str:
        if Path(name).suffix not in CODE:
            return ""
        head = "\n".join(self.read(name).splitlines()[:8])
        found = re.search(rf"(?:^|\s)((?:packages|src|shared|tools|lambda|\.github)/(?:\S+/)?{re.escape(Path(name).name)}) - ", head)
        return found[1] if found and not name.endswith(found[1]) else ""

    # A workflow runs `<script> check`, and that script names the copy by its full path
    def compared(self, name: str) -> bool:
        if self.scripts is None:
            flows = "\n".join(self.read(flow) for flow in self.tracked if re.match(r"\.github/workflows/[^/]+\.ya?ml$", flow))
            ran = set(re.findall(r"^[^#\n]*?(?<![\w./-])(?:\./)?((?:scripts|tools|ops)/[\w./-]+) +(?:--)?check\b", flows, re.M))
            self.scripts = [self.read(script) for script in self.tracked if script in ran]
        return any(re.search(rf"(?<![\w./-]){re.escape(name)}(?![\w./-])", text) for text in self.scripts)

    def of(self, *suffixes: str) -> list[str]:
        return [name for name in self.files if Path(name).suffix in suffixes]

    def add(self, rule: str, where: str) -> None:
        self.misses[rule].append(where)


# Run a linter and read its JSON. Findings exit with 1; anything else is a broken run, never "no misses"
def run(repo: Repo, command: list[str], files: list[str]) -> list[dict]:
    result = subprocess.run([*command, *files], cwd=repo.root, capture_output=True, text=True)
    if result.returncode not in (0, 1) or not result.stdout.strip():
        raise RuntimeError(f"{command[0]} failed: {result.stderr.strip()[-400:]}")
    repo.ran[command[0]] = len(files)
    return json.loads(result.stdout) or []


# Paths from a linter come back absolute or with ./ in front
def short(repo: Repo, path: str) -> str:
    return os.path.relpath(path, repo.root) if os.path.isabs(path) else path.removeprefix("./")


# --- Whole files: headers, length, and names ---

def check_files(repo: Repo) -> None:
    folders = Counter(str(Path(name).parent) for name in repo.files)
    for name in repo.files:
        path = Path(name)
        if path.suffix not in CODE:
            continue
        text = repo.read(name)
        count = text.count("\n")
        if count > 400:
            repo.add("ALL-01", f"{name} ({count} lines)")
        # A copy keeps its source's path, so only the file's own name has to match
        if not any(f"{path.name} - " in line for line in text.splitlines()[:8]):
            repo.add("ALL-12", name)
        fits = SNAKE if path.suffix in {".py", ".tf"} else KEBAB
        if not fits.fullmatch(path.name):
            repo.add("TS-12", name)
        if path.name.split(".")[0] in VAGUE:
            repo.add("ALL-02", name)
        if path.suffix == ".tsx":
            for number, line in enumerate(text.splitlines(), 1):
                # A custom property is the one allowed use
                if re.search(r"style=\{\{(?!\s*(\[?[\"'`]--))", line):
                    repo.add("MIX-01", f"{name}:{number}")
        if path.suffix == ".css":
            plain = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", "", m[0]), text, flags=re.S)
            for number, line in enumerate(plain.splitlines(), 1):
                if re.search(r"(?<![\w-])(rgba?|hsla?)\(\s*\d|(?<![\w-])z-index:\s*\d{2,}", line) and not line.lstrip().startswith("--"):
                    repo.add("CSS-01", f"{name}:{number}")
        # A tool's settings file must export a default
        if path.suffix in SCRIPT and ".config." not in path.name and not path.name.startswith("."):
            for number, line in enumerate(text.splitlines(), 1):
                if line.startswith("export default "):
                    repo.add("TS-01", f"{name}:{number}")
    for folder, count in sorted(folders.items()):
        if Path(folder).name in VAGUE:
            repo.add("ALL-02", folder + "/")
        code = sum(1 for name in repo.files if str(Path(name).parent) == folder and Path(name).suffix in CODE)
        if code > 40:
            repo.add("TS-13", f"{folder}/ ({code} files)")


# --- Imports ---

IMPORT = re.compile(r"""^\s*(?:import|export)\s+(?!type\b)(?:[^;'"]*?\sfrom\s+)?['"](\.[^'"]+)""", re.M)


# The file a relative import opens: as written, with its extension left off, or `.js` standing for a TypeScript file
def opened(files: set[str], source: str, target: str) -> str | None:
    path = os.path.normpath(os.path.join(os.path.dirname(source), target))
    stem = re.sub(r"\.m?js$", "", path)
    tries = [path, *(base + end for base in (path, stem) for end in sorted(SCRIPT)), *(f"{path}/index{end}" for end in sorted(SCRIPT))]
    return next((name for name in tries if name in files), None)


# Files that can each be reached from the other (Tarjan's strongly connected components). `import type` is left out, since it's gone once built
def check_imports(repo: Repo) -> None:
    files = set(repo.of(*SCRIPT))
    goes = {name: sorted({to for target in IMPORT.findall(repo.read(name)) if (to := opened(files, name, target))}) for name in files}
    order: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    for start in sorted(files):
        if start in order:
            continue
        # Each entry is a file and the imports left to follow, kept in a list because a long chain would overflow Python's own
        order[start] = low[start] = len(order)
        stack.append(start)
        path = [(start, iter(goes[start]))]
        while path:
            name, rest = path[-1]
            following = next(rest, None)
            if following is None:
                path.pop()
                if path:
                    low[path[-1][0]] = min(low[path[-1][0]], low[name])
                if low[name] == order[name]:
                    circle = stack[stack.index(name):]
                    del stack[stack.index(name):]
                    if len(circle) > 1:
                        repo.add("TS-15", " and ".join(sorted(circle)))
            elif following not in order:
                order[following] = low[following] = len(order)
                stack.append(following)
                path.append((following, iter(goes[following])))
            elif following in stack:
                low[name] = min(low[name], order[following])


# Every product reads and writes browser storage through @neon1llc/ui/browser-store, which handles blocked, full, or damaged storage
def check_storage(repo: Repo) -> None:
    for name in repo.of(".ts", ".tsx"):
        if Path(name).name.startswith("browser-store.") or re.search(r"\.(test|spec|stories|d)\.tsx?$|(^|/)(e2e|tests?|scripts)/", name):
            continue
        for number, line in enumerate(repo.read(name).split("\n"), 1):
            if re.search(r"\b(?:localStorage|sessionStorage)(?:\.|\))", line.split("//")[0]):
                repo.add("TS-17", f"{name}:{number}")



# --- Shell ---

def check_shell(repo: Repo) -> None:
    scripts = repo.of(".sh")
    if not scripts:
        return
    for name in scripts:
        text = repo.read(name)
        # A formatter would also squeeze the two blank lines between sections, so only the indent is checked
        code = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n\s*\1\n", "\n", text, flags=re.S)
        previous = ""
        for line in code.splitlines():
            space = re.match(r"[ \t]*", line)[0]
            if line.strip() and not previous.endswith(("\\", "|", "(")) and ("\t" in space or (len(space) % 2 and not line.lstrip().startswith("#"))):
                repo.add("SH-03", f"{name}: {line.strip()[:50]}")
            previous = line.rstrip()
        # A file meant to be sourced has no first line of its own
        if text.startswith("#!"):
            if not text.startswith("#!/usr/bin/env bash") or "set -euo pipefail" not in text:
                repo.add("SH-01", name)
            if not os.access(repo.root / name, os.X_OK):
                repo.add("SH-08", name)
    for found in run(repo, ["shellcheck", "-f", "json", "-S", "warning"], scripts):
        repo.add("SH-02", f"{found['file']}:{found['line']} SC{found['code']}")


# --- Python ---

def check_python(repo: Repo) -> None:
    files = repo.of(".py")
    if not files:
        return
    # A test's name and signature are fixed by its runner
    is_test = lambda name: Path(name).name.startswith("test_") or "tests" in Path(name).parts
    rules = {"I001": "PY-05", "E722": "PY-03", "B006": "PY-03", "S602": "PY-03", "ANN201": "PY-02"}
    command = ["ruff", "check", "--isolated", "--no-cache", "--output-format", "json", "--select", "I001,E722,B006,S602,ANN201", "--line-length", "120", "--config", "lint.isort.force-sort-within-sections=true"]
    for found in run(repo, command, files):
        name = short(repo, found["filename"])
        if found["code"] in rules and not (found["code"] == "ANN201" and is_test(name)):
            repo.add(rules[found["code"]], f"{name}:{found['location']['row']}")


# --- Terraform ---

def uncommented_blocks(text: str) -> list[int]:
    """Where a resource, module, or data block says nothing about itself.

    A comment above or inside covers the block, and the ones after it that carry the same name: a role and its policies have one
    meaning. A description says it already, and a lookup has nothing to add. The file's header covers a file about one name."""
    names = {first if kind == "module" else second for kind, first, second in re.findall(r'^(resource|module|data) +"([^"]+)"(?: +"([^"]+)")?', text, re.M)}
    if len(names) == 1 and text.startswith("#"):
        return []
    bare, covered = [], set()
    for block in re.finditer(r'^(resource|module|data) +"([^"]+)"(?: +"([^"]+)")? *\{(?:[^\n]*\}$|.*?^\})', text, re.M | re.S):
        kind, name = block[1], block[3] or block[2]
        before = re.sub(r"^(?:import|ephemeral)[^{]*\{.*?^\}\s*\Z", "", text[:block.start()], flags=re.M | re.S)
        above = re.search(r"(?:^#[^\n]*\n)+\n*\Z", before, re.M)
        said = bool(above and above.start() > 0) or bool(re.search(r"^\s+#", block[0], re.M))
        if said or re.search(r"^  (?:alarm_description|description|comment|statement_id) +=", block[0], re.M) or (kind == "data" and block[2] != "aws_iam_policy_document") or name in covered:
            covered.add(name)
        else:
            bare.append(block.start())
    return bare


def check_terraform(repo: Repo) -> None:
    for name in repo.of(".tf"):
        text = repo.read(name)
        line = lambda at: text.count("\n", 0, at) + 1
        for block in re.finditer(r'^(variable|output)\s+"[^"]+"\s*\{(?:([^\n]*)\}$|.*?^\})', text, re.M | re.S):
            body = block[0]
            if not re.search(r"\bdescription\s*=", body) or (block[1] == "variable" and not re.search(r"\btype\s*=", body)):
                repo.add("TF-02", f"{name}:{line(block.start())}")
        for at in uncommented_blocks(text):
            repo.add("TF-03", f"{name}:{line(at)}")
        for test in re.finditer(r'(env|environment|stage)\s*[!=]=\s*"\w+"', text):
            repo.add("TF-04", f"{name}:{line(test.start())}")


# --- Workflows ---

def check_workflows(repo: Repo) -> None:
    files = [n for n in repo.files if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", n)]
    if not files:
        return
    for name in files:
        workflow = yaml.safe_load(repo.read(name)) or {}
        for job_id, job in (workflow.get("jobs") or {}).items():
            if "uses" not in job and "timeout-minutes" not in job:
                repo.add("GHA-07", f"{name}: {job_id}")
            for step in job.get("steps") or []:
                lines = [one for one in str(step.get("run", "")).splitlines() if one.strip() and not one.lstrip().startswith("#")]
                if len(lines) > 10:
                    repo.add("GHA-08", f"{name}: {job_id}, {step.get('name', 'a step')} ({len(lines)} lines)")
    # Its own runners are known by label; ShellCheck findings are counted for scripts
    command = ["actionlint", "-shellcheck=", "-pyflakes=", "-ignore", "label .+ is unknown", "-format", "{{json .}}"]
    for found in run(repo, command, files):
        repo.add("GHA-09", f"{found['filepath']}:{found['line']} {found['message'][:80]}")
    for found in run(repo, ["zizmor", "--offline", "--quiet", "--format", "json", "--no-exit-codes"], files):
        judged = found["determinations"]
        # A kept token is always a guess to the tool, since it can't see what later steps do
        sure = judged["confidence"] != "Low" or found["ident"] == "artipacked"
        if found["ident"] in ZIZMOR and sure and judged["severity"] != "Informational":
            place = found["locations"][0]
            local = place["symbolic"]["key"].get("Local", {})
            name = local.get("given_path") or local.get("verbatim_path", "")
            # A workflow that pushes needs the token it keeps
            if found["ident"] == "artipacked" and "git push" in repo.read(short(repo, name)):
                continue
            repo.add(ZIZMOR[found["ident"]], f"{short(repo, name)}:{place['concrete']['location']['start_point']['row'] + 1}")


# --- Markdown, changelog, and the files every repository has ---

def check_words(repo: Repo) -> None:
    for name in repo.of(".md"):
        text = re.sub(r"\A---\n.*?\n---\n", "", repo.read(name), flags=re.S)
        opened = None
        titles = 0
        for number, line in enumerate(text.splitlines(), 1):
            fence = re.match(r"\s*(`{3,}|~{3,})\s*(\S*)", line)
            if fence and opened is None:
                opened = fence[1]
                if not fence[2] and Path(name).name != "CHANGELOG.md":
                    repo.add("MD-02", f"{name}:{number}")
            elif fence and fence[1].startswith(opened) and not fence[2]:
                opened = None
            elif opened is None and line.startswith("# "):
                titles += 1
        if titles > 1:
            repo.add("MD-01", name)
    if "CHANGELOG.md" in repo.tracked:
        for heading in re.findall(r"^## (.+)$", repo.read("CHANGELOG.md"), re.M):
            if not re.fullmatch(r"Unreleased|Before v[\d.]+|\[?v\d+\.\d+\.\d+[\w.-]*\]?(\(\S+\))? - \d{4}-\d\d-\d\d", heading):
                repo.add("REPO-03", heading[:60])
    wanted = ["README.md", "CHANGELOG.md", "LICENSE", ".editorconfig", ".gitattributes", ".github/dependabot.yml"]
    if "package.json" in repo.tracked:
        wanted.append(".nvmrc")
    for name in wanted:
        if name not in repo.tracked:
            repo.add("REPO-08", name)



# --- Licenses ---

# A license's words alone: no copyright line, punctuation, or line breaks
def license_words(text: str) -> str:
    terms = re.sub(r"^\s*Copyright (\(c\) )?(\d{4}|<year>|\$\{year\}).*$", "", text, flags=re.I | re.M)
    return " ".join(re.findall(r"\w+", terms.lower()))


def check_licenses(repo: Repo) -> None:
    approved = {license_words(path.read_text(encoding="utf-8")) for path in (HERE / "LICENSES").glob("*.txt")}
    if not approved:
        raise SystemExit("no approved licenses beside the check; conventions/run.sh copies them there")
    for name in ("LICENSE", "LICENSE.md", "LICENSE-CODE"):
        if name not in repo.tracked:
            continue
        text = repo.read(name)
        if license_words(text) not in approved and "all rights reserved" not in text.lower():
            repo.add("REPO-09", name)
    # The shared repository is the one place the page lives
    if "TRADEMARK.md" in repo.tracked and "LICENSES/MIT.txt" not in repo.tracked:
        repo.add("REPO-10", "TRADEMARK.md")


# --- ESLint and Stylelint ---

# Files go in batches, so a long list never passes the command length limit
def lint_json(repo: Repo, tool: str, options: list[str], files: list[str]) -> list[dict]:
    command = [str(HERE / "node_modules/.bin" / tool), *options]
    batches = [files[at:at + 300] for at in range(0, len(files), 300)]

    def one(batch: list[str]) -> list[dict]:
        done = subprocess.run([*command, *batch], cwd=repo.root, capture_output=True, text=True)
        # Stylelint writes its report to the error stream when it finds something
        for text in (done.stdout, done.stderr):
            if text.lstrip().startswith("["):
                return json.loads(text)
        raise RuntimeError(f"{tool} failed: {done.stderr.strip()[-400:]}")

    with ThreadPoolExecutor(4) as pool:
        entries = [entry for part in pool.map(one, batches) for entry in part]
    repo.ran[tool] = len(entries)
    return entries


def check_scripts(repo: Repo) -> None:
    files = [name for name in repo.of(*SCRIPT)]
    options = ["--no-config-lookup", "--config", str(HERE / "eslint.config.mjs"), "--format", "json", "--no-warn-ignored", "--no-error-on-unmatched-pattern"]
    for entry in lint_json(repo, "eslint", options, files) if files else []:
        for found in entry["messages"]:
            # A file it can't parse has no other findings, so the run would look clean
            if found.get("fatal"):
                raise RuntimeError(f"eslint can't read {short(repo, entry['filePath'])}:{found.get('line')} {found['message']}")
            if found["ruleId"] in ESLINT:
                repo.add(ESLINT[found["ruleId"]], f"{short(repo, entry['filePath'])}:{found['line']}")


def check_styles(repo: Repo) -> None:
    files = repo.of(".css")
    options = ["--config", str(HERE / "stylelint.config.mjs"), "--config-basedir", str(HERE), "--formatter", "json", "--allow-empty-input"]
    for entry in lint_json(repo, "stylelint", options, files) if files else []:
        for found in entry["warnings"]:
            if found["rule"] not in STYLELINT:
                continue
            name = short(repo, entry["source"])
            # A token's own definition is where a raw color belongs
            if found["rule"] == "color-no-hex" and repo.read(name).splitlines()[found["line"] - 1].lstrip().startswith("--"):
                continue
            repo.add(STYLELINT[found["rule"]], f"{name}:{found['line']}")


# Layout is read across files, which Stylelint can't do
def check_layout(repo: Repo) -> None:
    files = repo.of(".css")
    if files:
        done = subprocess.run(["node", str(HERE / "layout.mjs"), str(repo.root), *files], capture_output=True, text=True, check=True)
        for miss in json.loads(done.stdout):
            repo.add(miss["rule"], f"{miss['file']}:{miss['line']}")


CHECKS = (check_files, check_imports, check_storage, check_shell, check_python, check_terraform, check_workflows, check_words, check_licenses, check_scripts, check_styles, check_layout)


# Every miss in one repository, by rule
def inspect(root: Path) -> Repo:
    repo = Repo(root)
    for tool in ("shellcheck", "ruff", "actionlint", "zizmor"):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool} is missing: pip install -r {HERE / 'requirements.txt'}")
    with ThreadPoolExecutor(len(CHECKS)) as pool:
        for job in [pool.submit(check, repo) for check in CHECKS]:
            job.result()
    return repo


# Markdown table of counts against the baseline, worst first
def table(repo: Repo) -> str:
    baseline = repo.settings.get("baseline", {})
    lines = ["| Rule | Miss | Now | Baseline |", "|---|---|---:|---:|"]
    for rule in sorted(set(repo.misses) | {r for r, n in baseline.items() if n}, key=lambda r: -len(repo.misses.get(r, []))):
        lines.append(f"| {rule} | {RULES[rule]} | {len(repo.misses.get(rule, []))} | {baseline.get(rule, 0) if baseline else 'none'} |")
    return "\n".join(lines) if len(lines) > 2 else "No misses."


# Which linters ran, their versions, and how many files each one read
def proof(repo: Repo) -> str:
    lines = ["| Linter | Version | Files read |", "|---|---|---:|"]
    for tool, count in sorted(repo.ran.items()):
        # The machine may have its own copy; name the one that ran
        local = HERE / "node_modules/.bin" / tool
        command = str(local) if local.exists() else tool
        said = subprocess.run([command, "--version"], capture_output=True, text=True).stdout
        lines.append(f"| {tool} | {re.search(r'[0-9]+[.][0-9.]+', said)[0]} | {count} |")
    return "\n".join(lines) if len(lines) > 2 else "No files for a linter to read."


def main() -> int:
    parser = argparse.ArgumentParser(description="Count where a repository misses the shared code conventions.")
    parser.add_argument("repo", nargs="?", default=".", type=Path)
    parser.add_argument("--list", metavar="RULE", help="print where one rule is missed")
    parser.add_argument("--update", action="store_true", help="write today's counts as the baseline")
    parser.add_argument("--strict", action="store_true", help="fail when a count is above the baseline")
    parser.add_argument("--json", type=Path, help="also write every miss to this file")
    args = parser.parse_args()
    repo = inspect(args.repo.resolve())
    counts = {rule: len(repo.misses[rule]) for rule in RULES if repo.misses.get(rule)}
    if args.json:
        args.json.write_text(json.dumps(repo.misses, indent=1, sort_keys=True), encoding="utf-8")
    if args.list:
        print("\n".join(repo.misses.get(args.list, [])) or f"{args.list}: no misses")
        return 0
    report = f"{table(repo)}\n\n{proof(repo)}"
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"## Code conventions\n\n{report}\n")
    if args.update:
        settings = {**repo.settings, "baseline": counts}
        (repo.root / SETTINGS).write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    risen = [rule for rule, count in counts.items() if count > repo.settings.get("baseline", {}).get(rule, 0)]
    if risen and args.strict:
        # The new miss is one of these; the baseline holds a count, not places
        for rule in risen:
            print(f"\n{rule} is above its baseline: {RULES[rule]}")
            print("\n".join(f"  {where}" for where in repo.misses[rule]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
