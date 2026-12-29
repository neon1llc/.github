// shared-packages/bump.test.mjs - The update moves only what is behind, on its own branch, and leaves others' work alone.
// Usage: node --test shared-packages/*.test.mjs

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { test } from "node:test";
import { BRANCH, moved, newest } from "./bump.mjs";

const SCRIPT = new URL("bump.mjs", import.meta.url).pathname;

test("the newest version is counted as numbers, and a side line is never taken", () => {
  assert.equal(newest(["0.1.9", "0.1.10", "0.3.12-keep.8"]), "0.1.10");
});

test("a pin moves forward only, and the rest of the file stays as it was", () => {
  const text = '{\n  "dependencies": { "@neon1llc/ui": "0.3.12-keep.8", "@neon1llc/tokens": "0.2.0", "left": "0.3.12" }\n}\n';
  const { text: after, moves } = moved(text, { "@neon1llc/ui": "0.3.41", "@neon1llc/tokens": "0.1.55" });
  assert.equal(after, text.replace("0.3.12-keep.8", "0.3.41"));
  assert.deepEqual(moves, [{ name: "@neon1llc/ui", from: "0.3.12-keep.8", to: "0.3.41" }]);
});

/** A product with a remote, and an npm that knows tokens 0.1.55 */
function product() {
  const home = mkdtempSync(join(tmpdir(), "bump-test-"));
  const [remote, work, bin] = ["remote", "work", "bin"].map((name) => join(home, name));
  const env = { ...process.env, PATH: `${bin}${delimiter}${process.env.PATH}`, NODE_AUTH_TOKEN: "none", GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_SYSTEM: "/dev/null", GIT_AUTHOR_NAME: "a", GIT_AUTHOR_EMAIL: "a@example.com", GIT_COMMITTER_NAME: "a", GIT_COMMITTER_EMAIL: "a@example.com" };
  delete env.GITHUB_OUTPUT;
  const git = (...args) => execFileSync("git", args, { cwd: work, env, encoding: "utf8" }).trim();
  mkdirSync(bin);
  writeFileSync(join(bin, "npm"), `#!/usr/bin/env bash
case "$1" in
  view) echo '["0.1.54","0.1.55"]' ;;
  pack) v=\${2##*@}; mkdir -p package/src/styles; echo "$v" > package/src/styles/neon1.css; echo same > package/src/styles/pairs.css; tar -czf p.tgz package; echo p.tgz ;;
esac
`);
  chmodSync(join(bin, "npm"), 0o755);
  execFileSync("git", ["init", "--quiet", "--bare", remote]);
  mkdirSync(join(work, "tokens"), { recursive: true });
  writeFileSync(join(work, "tokens/package.json"), '{ "devDependencies": { "@neon1llc/tokens": "0.1.54" } }\n');
  git("init", "--quiet", "-b", "dev");
  git("remote", "add", "origin", remote);
  git("add", "--all");
  git("commit", "--quiet", "-m", "start");
  git("push", "--quiet", "origin", "dev");
  const bump = () => { git("checkout", "--quiet", "--force", "dev"); const done = spawnSync("node", [SCRIPT], { cwd: work, env, encoding: "utf8" }); return done; };
  const back = () => git("checkout", "--quiet", "-B", "dev", "origin/dev");
  return { git, work, bump, back };
}

test("a newer version is pushed once, and says when the site goes first", () => {
  const { git, bump, back } = product();
  const first = bump();
  assert.equal(first.status, 0, first.stderr);
  assert.match(git("ls-remote", "origin", BRANCH), /refs\/heads/);
  assert.match(git("log", "-1", "--format=%B"), /^Shared packages: tokens 0\.1\.55\n\n- tokens 0\.1\.54 to 0\.1\.55\n\nneon1\.css changed: merge the site's branch first/);
  back();
  assert.match(bump().stdout, /already holds this/);
});

test("a branch someone else has worked on is left alone", () => {
  const { git, work, bump, back } = product();
  assert.equal(bump().status, 0);
  writeFileSync(join(work, "fix.txt"), "a fix\n");
  git("add", "--all");
  git("commit", "--quiet", "-m", "Fix what the update broke");
  git("push", "--quiet", "origin", `HEAD:${BRANCH}`);
  const kept = git("ls-remote", "origin", BRANCH);
  back();
  const again = bump();
  assert.notEqual(again.status, 0);
  assert.match(again.stderr, /holds other work \(Fix what the update broke\)/);
  assert.equal(git("ls-remote", "origin", BRANCH), kept);
  assert.ok(readFileSync(join(work, "tokens/package.json"), "utf8").includes("0.1.54"));
});
