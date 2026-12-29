#!/usr/bin/env node

// shared-packages/bump.mjs - Moves a product to the newest shared @neon1llc packages on a branch of its own.
// Usage: NODE_AUTH_TOKEN=... node bump.mjs [--dry-run]   run inside a checkout of the branch the product works on
//
// It commits only when a version moved, reuses one branch, and stops when anyone else has committed there. It never
// merges, and it never renews pictures: a picture that differs is something to look at.

import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

export const BRANCH = "chore/shared-packages";
export const SUBJECT = "Shared packages: ";
const SCOPE = "@neon1llc/";
// Other products take these from the live site, so the site has to move first
const SITE_FIRST = ["src/styles/neon1.css", "src/styles/pairs.css"];

const order = (a, b) => {
  const [x, y] = [a, b].map((version) => version.split(".").map(Number));
  return x[0] - y[0] || x[1] - y[1] || x[2] - y[2];
};

/** The newest plain release; a version with a suffix is a side line nobody should land on by itself */
export function newest(versions) {
  return versions.filter((version) => /^\d+\.\d+\.\d+$/.test(version)).sort(order).at(-1);
}

/** Every exact pin of a shared package in a manifest's text, as [name, version] */
export function pins(text) {
  const manifest = JSON.parse(text);
  return ["dependencies", "devDependencies"]
    .flatMap((kind) => Object.entries(manifest[kind] ?? {}))
    .filter(([name, version]) => name.startsWith(SCOPE) && /^\d+\.\d+\.\d+(-|$)/.test(version));
}

/** The manifest's text with each pin that is behind moved, and nothing else touched */
export function moved(text, latest) {
  const moves = [];
  for (const [name, version] of pins(text)) {
    const to = latest[name];
    if (!to || order(version.split("-")[0], to) >= 0) continue;
    text = text.replace(new RegExp(`("${name}"\\s*:\\s*")${version.replaceAll(".", "\\.")}(")`, "g"), `$1${to}$2`);
    moves.push({ name, from: version, to });
  }
  return { text, moves };
}

/** Where a product keeps its manifests */
function manifests(root) {
  const inside = (folder) => (existsSync(join(root, folder)) ? readdirSync(join(root, folder)).map((name) => `${folder}/${name}/package.json`) : []);
  return ["package.json", "tokens/package.json", "lambda/package.json", ...inside("apps"), ...inside("packages")].filter((file) => existsSync(join(root, file)));
}

/** The folder whose lockfile covers a manifest, or null */
function lockFolder(root, file) {
  for (let at = dirname(join(root, file)); ; at = dirname(at)) {
    if (existsSync(join(at, "package-lock.json"))) return at;
    if (at === root || at === dirname(at)) return null;
  }
}

function main(dry) {
  const root = process.cwd();
  const scratch = mkdtempSync(join(tmpdir(), "shared-packages-"));
  const userconfig = join(scratch, "npmrc");
  // The token stays in the environment; npm fills it in when it reads the line
  writeFileSync(userconfig, "@neon1llc:registry=https://npm.pkg.github.com\n//npm.pkg.github.com/:_authToken=${NODE_AUTH_TOKEN}\n");
  const run = (command, args, cwd = root) => execFileSync(command, args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"], env: { ...process.env, npm_config_userconfig: userconfig } }).trim();
  const git = (...args) => run("git", args);

  const files = manifests(root);
  const names = [...new Set(files.flatMap((file) => pins(readFileSync(join(root, file), "utf8")).map(([name]) => name)))];
  const latest = Object.fromEntries(names.map((name) => [name, newest([JSON.parse(run("npm", ["view", name, "versions", "--json"], scratch))].flat())]));
  const changed = files.map((file) => ({ file, ...moved(readFileSync(join(root, file), "utf8"), latest) })).filter(({ moves }) => moves.length);
  if (!changed.length) return console.log("Every shared package is the newest one.");
  const moves = [...new Map(changed.flatMap(({ moves: some }) => some).map((move) => [`${move.name} ${move.from}`, move])).values()];
  const lines = moves.map(({ name, from, to }) => `- ${name.slice(SCOPE.length)} ${from} to ${to}`);
  console.log(lines.join("\n"));
  if (dry) return;

  // Someone may have built on the branch; their work is theirs
  const base = git("rev-parse", "HEAD");
  const remote = git("ls-remote", "origin", `refs/heads/${BRANCH}`).split(/\s/)[0];
  if (remote) {
    // A shallow checkout can't tell the branch's own commits from the ones it started on
    if (git("rev-parse", "--is-shallow-repository") === "true") git("fetch", "--quiet", "--unshallow", "origin", base);
    git("fetch", "--quiet", "origin", remote);
    const others = git("log", "--format=%s", remote, `^${base}`).split("\n").filter((subject) => subject && !subject.startsWith(SUBJECT));
    if (others.length) throw new Error(`${BRANCH} holds other work (${others[0]}). Merge or remove it, then run this again.`);
  }

  for (const { file, text } of changed) writeFileSync(join(root, file), text);
  for (const folder of new Set(changed.map(({ file }) => lockFolder(root, file)).filter(Boolean))) run("npm", ["install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"], folder);
  if (existsSync(join(root, "scripts/tokens.sh"))) run("bash", ["scripts/tokens.sh", "sync"]);

  const tokens = moves.find(({ name }) => name === `${SCOPE}tokens`);
  const styles = tokens ? SITE_FIRST.filter((path) => {
    const [before, after] = [tokens.from, tokens.to].map((version) => {
      const folder = join(scratch, version);
      if (!existsSync(folder)) {
        mkdirSync(folder);
        run("tar", ["-xzf", run("npm", ["pack", `${SCOPE}tokens@${version}`, "--silent"], folder).split("\n").at(-1)], folder);
      }
      const at = join(folder, "package", path);
      return existsSync(at) ? readFileSync(at, "utf8") : "";
    });
    return before !== after;
  }) : [];
  const note = styles.length ? `\n${styles.map((path) => path.split("/").at(-1)).join(" and ")} changed: merge the site's branch first, since other products take it from the live site.\n` : "";

  git("add", "--all");
  if (remote && git("write-tree") === git("rev-parse", `${remote}^{tree}`)) return console.log(`${BRANCH} already holds this.`);
  git("commit", "--quiet", "--no-verify", "-m", `${SUBJECT}${moves.map(({ name, to }) => `${name.slice(SCOPE.length)} ${to}`).join(", ")}`, "-m", `${lines.join("\n")}\n${note}`);
  git("push", "--quiet", `--force-with-lease=refs/heads/${BRANCH}:${remote}`, "origin", `HEAD:refs/heads/${BRANCH}`);
  if (process.env.GITHUB_OUTPUT) writeFileSync(process.env.GITHUB_OUTPUT, "pushed=true\n", { flag: "a" });
  console.log(`Pushed ${BRANCH} at ${git("rev-parse", "--short", "HEAD")}.`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main(process.argv.includes("--dry-run"));
