#!/usr/bin/env python3

# conventions/test_check.py - Each rule is found where it is missed, and nowhere else.
# Usage: python3 -m unittest discover -s conventions

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check

# A repository that misses one rule per file; the key is the rule expected there
BAD = {
    "src/long.ts": ("ALL-01", "// src/long.ts - Long.\n" + "export const a = 1;\n" * 1 + "\n" * 401),
    "src/bare.ts": ("ALL-12", "export const b = 1;\n"),
    "src/helpers.ts": ("ALL-02", "// src/helpers.ts - Vague.\n"),
    "src/main-screen.ts": ("TS-01", "// src/main-screen.ts - Default.\nexport default 1;\n"),
    "src/any.ts": ("TS-03", "// src/any.ts - Any.\nexport const c: any = 1;\n"),
    "src/bang.ts": ("TS-04", "// src/bang.ts - Bang.\nexport const d = (x?: string) => x!.length;\n"),
    "src/case.ts": ("TS-05", "// src/case.ts - Case.\nexport function Bad_name() {}\n"),
    "src/hook.ts": ("TS-06", "// src/hook.ts - Hook.\nexport function plain() { useThing(); }\ndeclare function useThing(): void;\n"),
    "src/BigThing.tsx": ("TS-12", "// src/BigThing.tsx - Name.\n"),
    "src/panel.ts": ("TS-17", "// src/panel.ts - Panel.\nexport const open = () => localStorage.getItem(\"open\") === \"1\";\n"),
    "src/ring.ts": ("TS-15", "// src/ring.ts - One side of a circle.\nimport { k } from \"./ring-back\";\nexport const j = () => k;\n"),
    "src/ring-back.ts": ("TS-15", "// src/ring-back.ts - The other side of the circle.\nimport { j } from \"./ring.js\";\nexport const k = () => j;\n"),
    "src/old.js": ("JS-02", "// src/old.js - Var.\nvar e = 1;\nexport { e };\n"),
    "src/quiet.js": ("JS-04", "// src/quiet.js - Empty.\ntry { go(); } catch {}\n"),
    "src/spare.js": ("JS-05", "// src/spare.js - Spare.\nconst f = 1;\n"),
    "src/ink.css": ("CSS-01", "/* src/ink.css - Color. */\n.ink { color: #fff; }\n"),
    "src/one.css": ("CSS-03", "/* src/one.css - ID. */\n#one { margin: 0; }\n"),
    "src/shout.css": ("CSS-04", "/* src/shout.css - Force. */\n.shout { margin: 0 !important; }\n"),
    "src/wide.css": ("CSS-05", "/* src/wide.css - Range. */\n@media (min-width: 40rem) { .wide { margin: 0; } }\n"),
    "src/pressed.css": ("CSS-06", "/* src/pressed.css - Pressed. */\n.roll:hover:not(:disabled) { color: var(--accent); }\n.roll.armed { color: var(--accent-ink); }\n"),
    "src/arrow.css": ("CSS-10", "/* src/arrow.css - Arrow. */\n.out { background-image: url(\"data:image/svg+xml,%3Csvg%3E%3Cpath d='M0 0'/%3E%3C/svg%3E\"); }\n"),
    "src/twice.css": ("CSS-07", "/* src/twice.css - Twice. */\n.twice { margin: 0; }\n.twice { padding: 0; }\n"),
    "src/patch.css": ("CSS-11", "/* src/patch.css - Set, then set again from a list. */\n.patch { gap: var(--sp-2); }\n.patch, .other { gap: var(--sp-3); }\n"),
    "src/typed.css": ("CSS-12", "/* src/typed.css - Typed. */\n.typed { margin-top: 7px; }\n"),
    "src/styled.tsx": ("MIX-01", "// src/styled.tsx - Style.\nexport const g = <p style={{ color: 'red' }} />;\n"),
    "scripts/loose.sh": ("SH-01", "#!/usr/bin/env bash\n# scripts/loose.sh - Loose.\necho hi\n"),
    "scripts/split.sh": ("SH-02", "#!/usr/bin/env bash\n# scripts/split.sh - Split.\nset -euo pipefail\nfor f in $(ls *.txt); do cat \"$f\"; done\nread x < <(echo a); [ $x = a ] && cd /tmp\nunused=1\n"),
    "scripts/tabs.sh": ("SH-03", "#!/usr/bin/env bash\n# scripts/tabs.sh - Tabs.\nset -euo pipefail\nif true; then\n\techo hi\nfi\n"),
    "scripts/hints.py": ("PY-02", "# scripts/hints.py - Hints.\ndef go():\n    return 1\n"),
    "scripts/bare.py": ("PY-03", "# scripts/bare.py - Bare.\ntry:\n    pass\nexcept:\n    pass\n"),
    "scripts/order.py": ("PY-05", "# scripts/order.py - Order.\nimport sys\nimport os\n\nprint(os, sys)\n"),
    "infra/variables.tf": ("TF-02", "# infra/variables.tf - Inputs.\nvariable \"a\" { type = string }\nvariable \"b\" {\n  type = string\n}\n"),
    "infra/main.tf": ("TF-03", "# infra/main.tf - Queue.\n\nresource \"aws_sqs_queue\" \"main\" {\n}\n\nresource \"aws_sns_topic\" \"news\" {\n}\n"),
    "infra/switch.tf": ("TF-04", "# infra/switch.tf - Switch.\nlocals {\n  big = var.env == \"prod\"\n}\n"),
    ".github/workflows/run.yml": ("GHA-07", "# .github/workflows/run.yml - Run.\nname: run\non: push\npermissions: {}\njobs:\n  go:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v5\n"),
    "docs/two.md": ("MD-01", "# One\n\n# Two\n"),
    "docs/plain.md": ("MD-02", "# One\n\n```\ncode\n```\n\n```sh\nls\n```\n"),
    "CHANGELOG.md": ("REPO-03", "# Changelog\n\n## Unreleased\n\n## v1.0.0 - 2026-12-29\n\n## v0.9.0\n"),
    "src/lib/gear.js": ("REPO-05", "// packages/ui/src/gear.js - A copy. Its own faults count at the source.\nvar h = 1;\n"),
}
GOOD = {
    "src/tidy.tsx": "// src/tidy.tsx - Tidy.\nexport const Tidy = ({ w }: { w: string }) => <p style={{ \"--w\": w }} />;\n",
    "src/shape.ts": "// src/shape.ts - A type may come back the other way.\nimport type { Drawn } from \"./draw\";\nexport type Shape = { drawn: Drawn };\n",
    "src/draw.ts": "// src/draw.ts - Imports one way.\nimport { type Shape } from \"./shape\";\nexport type Drawn = Shape[];\n",
    "src/drop.ts": "// src/drop.ts - Naming a key to leave it out uses it.\nexport const drop = ({ id, ...rest }: Record<string, string>) => rest;\n",
    "src/tidy.test.ts": "// src/tidy.test.ts - A test may trust a value it made.\nexport const i = (x?: string) => x!.length;\n",
    "src/tokens.css": "/* src/tokens.css - Tokens. */\n:root {\n  --ink: #111;\n}\n\n@media (width >= 40rem) { .tidy { color: var(--ink); } }\n@media print { .tidy { display: none !important; } }\n.tidy[hidden] { display: none !important; }\n",
    "src/press.css": "/* src/press.css - Hover leaves the pressed button alone. */\n.roll:hover:not(:disabled, .armed) { color: var(--accent); }\n.roll.armed { color: var(--accent-ink); }\n.tab:hover { color: var(--accent); }\n.tab[aria-selected=\"true\"] { color: var(--ink); }\n",
    "src/base.css": "/* src/base.css - A base and its variant, and a hairline. */\n.one, .two { display: grid; gap: var(--sp-2); }\n.two { gap: var(--sp-3); }\n@media (width >= 40rem) { .two { gap: var(--sp-4); } }\n.three { margin-top: -1px; padding: 0 var(--sp-1, 4px); }\n",
    "scripts/tidy.sh": "#!/usr/bin/env bash\n\n# scripts/tidy.sh - Tidy.\n\nset -euo pipefail\n\ncat <<'EOF'\n\ttabs are text here\nEOF\n",
    "vendor/thing.js": "var untouched = 1;\n",
    "src/made.js": "// Generated by scripts/make.mjs, do not edit\nvar made = 1;\n",
    "old/kept.js": "var ignored = 1;\n",
}


# Write files, make shell scripts runnable, and track them
def build(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755 if name.endswith(".sh") else 0o644)
    subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(folder), "add", "-A"], check=True)


class CheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_each_miss_is_found_in_its_file(self):
        build(self.root, {name: text for name, (_, text) in BAD.items()})
        misses = check.inspect(self.root).misses
        for name, (rule, _) in BAD.items():
            with self.subTest(rule):
                where = "v0.9.0" if rule == "REPO-03" else name
                self.assertTrue(any(where in miss for miss in misses[rule]), f"{rule} not found in {name}")
        self.assertEqual(misses["REPO-03"], ["v0.9.0"])
        self.assertEqual(len(misses["GHA-01"]), 1)
        self.assertEqual(len(misses["GHA-04"]), 1)
        self.assertEqual(len(misses["TF-02"]), 2)
        self.assertFalse(any("gear" in miss for miss in misses["JS-02"]))

    def test_tidy_files_pass(self):
        build(self.root, {**GOOD, ".conventions.json": '{"ignore": ["old/"]}'})
        misses = check.inspect(self.root).misses
        misses.pop("REPO-08")
        self.assertEqual(dict(misses), {})

    # The copyright line is the repository's own, and so is a refusal to license; anything else is the approved text
    def test_licenses_keep_the_approved_text(self):
        mit = (HERE / "LICENSES/MIT.txt").read_text(encoding="utf-8")
        mine = mit.replace("<year> <copyright holders>", "2026 The Lantern Authors")
        for text, misses in ((mine, []), ("Copyright 2026 A. All rights reserved.\n", []), ("Read this first.\n\n" + mine, ["LICENSE"]), (mine.replace("free of charge", "for a fee"), ["LICENSE"])):
            with self.subTest(text[:30]):
                build(self.root, {"LICENSE": text, "TRADEMARK.md": "# Names\n"})
                found = check.inspect(self.root).misses
                self.assertEqual(found["REPO-09"], misses)
                self.assertEqual(found["REPO-10"], ["TRADEMARK.md"])

    def test_one_comment_covers_a_terraform_group(self):
        header = "# infra/main.tf - Two jobs.\n\n"
        role, policy, topic = ('resource "aws_iam_role" "api" {\n}\n\n', 'resource "aws_iam_role_policy" "api" {\n}\n\n', 'resource "aws_sns_topic" "news" {\n}\n')
        lookup = 'data "aws_region" "here" {}\n\n'
        self.assertEqual(len(check.uncommented_blocks(header + role + topic)), 2)
        self.assertEqual(len(check.uncommented_blocks(header + "# Reads one table\n" + role + policy + topic)), 1)
        self.assertEqual(check.uncommented_blocks(header + role + policy), [])
        self.assertEqual(check.uncommented_blocks(header + lookup + "# Reads one table\n" + role + "# Release news\n" + topic), [])

    # A copy stops counting once a workflow compares it: the script runs with `check` and names the copy. Its style is still the source's
    def test_a_compared_copy_does_not_count(self):
        copy = BAD["src/lib/gear.js"][1]
        script = "#!/usr/bin/env bash\n\n# scripts/copies.sh - Copies.\n\nset -euo pipefail\n\necho {}\n"
        flow = "# .github/workflows/copies.yml - Copies.\njobs:\n  copies:\n    steps:\n      {}\n"
        cases = (("src/lib/gear.js", "- run: scripts/copies.sh check", 0), ("src/lib/other.js", "- run: scripts/copies.sh check", 1),
                 ("src/lib/gear.js", "- run: scripts/copies.sh sync", 1), ("src/lib/gear.js", "# - run: scripts/copies.sh check", 1),
                 ("old/src/lib/gear.js", "- run: scripts/copies.sh check", 1))
        for named, step, count in cases:
            with self.subTest(named=named, step=step):
                build(self.root, {"src/lib/gear.js": copy, "scripts/copies.sh": script.format(named), ".github/workflows/copies.yml": flow.format(step)})
                repo = check.Repo(self.root)
                self.assertEqual(len(repo.misses["REPO-05"]), count)
                self.assertNotIn("src/lib/gear.js", repo.files)

    # A linter that breaks must stop the run; silence would read as clean
    def test_broken_linter_is_an_error(self):
        build(self.root, {"src/torn.js": "// src/torn.js - Torn.\nconst = ;\n"})
        with self.assertRaisesRegex(RuntimeError, "torn.js"):
            check.inspect(self.root)
        repo = check.Repo(self.root)
        with self.assertRaisesRegex(RuntimeError, "ruff failed"):
            check.run(repo, ["ruff", "check", "--no-such-option"], ["src/torn.js"])
        self.assertEqual(repo.ran, {})

    # Report passes, a baseline holds, and one more miss fails
    def test_ratchet(self):
        build(self.root, {"src/old.js": BAD["src/old.js"][1]})
        run = lambda *options: subprocess.run([sys.executable, HERE / "check.py", self.root, *options], capture_output=True, text=True).returncode
        self.assertEqual(run(), 0)
        self.assertEqual(run("--strict"), 1)
        self.assertEqual(run("--update"), 0)
        self.assertEqual(json.loads((self.root / ".conventions.json").read_text())["baseline"]["JS-02"], 1)
        self.assertEqual(run("--strict"), 0)
        build(self.root, {"src/new.js": "// src/new.js - New.\nvar k = 1;\nexport { k };\n"})
        self.assertEqual(run("--strict"), 1)


if __name__ == "__main__":
    unittest.main()
