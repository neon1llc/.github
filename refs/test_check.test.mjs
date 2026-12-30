// refs/test_check.test.mjs - The breaks a rename or removal causes are found, and working references aren't.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { check } from "./check.mjs";

function repo(files) {
  const root = mkdtempSync(join(tmpdir(), "refs-"));
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), text);
  }
  execFileSync("git", ["-C", root, "init", "-q"]);
  execFileSync("git", ["-C", root, "add", "."]);
  return root;
}

test("finds a lost export, module, and file", () => {
  const found = check(repo({
    "scripts/lib.mjs": "function hidden() {}\nexport const kept = 1;\n",
    "scripts/reset.mjs": 'import { hidden, gone } from "./lib.mjs";\nimport "./moved.mjs";\nconst { away } = await import("./lib.mjs");\nhidden(gone, away);\n',
    "run.sh": "node scripts/renamed.mjs\n",
    "infra/main.tf": 'module "a" {\n  source = "../modules/gone"\n}\nhandler = "lib.serve"\n',
    "package.json": '{"scripts":{"build":"true"}}',
    "ci.sh": "npm run biuld\n",
    "scripts/typed.js": "export const here = 1;\n",
    "scripts/typed.d.ts": "export const here: number;\nexport const dropped: number;\n",
    "scripts/use.mjs": 'import { dropped } from "./typed.js";\ndropped();\n',
  }));
  for (const name of ["'hidden'", "'gone'", "'away'", "./moved.mjs", "scripts/renamed.mjs", "../modules/gone", "biuld", "lib.serve", "'dropped'"]) {
    assert.ok(found.some((line) => line.includes(name)), `${name} in\n${found.join("\n")}`);
  }
});

test("passes what works, what the build writes, and what is ignored", () => {
  assert.deepEqual(check(repo({
    "scripts/lib.mjs": "export const kept = 1;\n",
    "scripts/run.mjs": 'import { kept } from "./lib.mjs";\nimport { made } from "../dist/made.js";\nimport "not-installed";\nmade(kept);\n',
    "run.sh": 'node "$ROOT/scripts/run.mjs"\nbash "$RUNNER_TEMP/copy.sh"\n# node scripts/comment.mjs\nnode tools/elsewhere.mjs\n',
    ".gitignore": "dist/\n",
    ".refs-ignore": "# lives in another repository\ntools/elsewhere.mjs\n",
  })), []);
});
