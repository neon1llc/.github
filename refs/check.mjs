#!/usr/bin/env node

// refs/check.mjs - Fails when a tracked file imports a name, or names a file, that no longer exists.
// Usage: node check.mjs [REPO]
//
// Tests and type checks only reach what they import, so a rename can break a recovery or deploy script unnoticed.
// Nothing is run: TypeScript reads every script, and paths in workflows, Terraform, shell, and package.json are
// looked up. A line in .refs-ignore drops any finding that contains it.

import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import ts from "typescript";

const CODE = /\.(mjs|cjs|js|jsx|ts|tsx|mts|cts)$/;
const SKIP = /(^|\/)(node_modules|vendor|dist|build)\/|\.min\.js$/;
// Missing module, missing export, and missing default: the diagnostics a removed or renamed thing causes
const CODES = new Set([1192, 2305, 2307, 2459, 2460, 2613, 2614, 2724, 2792, 2882]);
const PATH_IN_TEXT = /(?<![\w@:/.~${}-])((?:\$\{?[\w.]+\}?\/|\.{1,2}\/)*[\w.-]+(?:\/[\w.@-]+)+\.(?:mjs|cjs|js|ts|tsx|sh|py))(?![\w/*-])/g;

function git(root, args, input) {
  try {
    return execFileSync("git", ["-C", root, ...args], { input, encoding: "utf8", maxBuffer: 1 << 26 });
  } catch (error) {
    if (args[0] === "check-ignore") return error.stdout ?? "";
    throw error;
  }
}

/** Local packages as tsconfig paths, so their names resolve with nothing installed */
function localPackages(root, files) {
  const paths = {};
  for (const file of files.filter((f) => f.endsWith("/package.json") && !SKIP.test(f))) {
    const pkg = JSON.parse(readFileSync(join(root, file), "utf8"));
    if (!pkg.name) continue;
    const dir = dirname(file);
    const entries = typeof pkg.exports === "object" ? pkg.exports : { ".": pkg.exports ?? pkg.main ?? "index" };
    for (const [key, value] of Object.entries(entries)) {
      const target = typeof value === "string" ? value : (value?.types ?? value?.import ?? value?.default);
      if (typeof target === "string") paths[join(pkg.name, key)] = [`./${join(dir, target)}`];
    }
    paths[`${pkg.name}/*`] ??= [`./${dir}/*`];
  }
  // A browser import that starts at "/" is served from a public folder
  const served = new Set(files.map((f) => /^(.*?(^|\/)public)\//.exec(f)?.[1]).filter(Boolean));
  if (served.size) paths["/*"] = [...served].map((dir) => `./${dir}/*`);
  return paths;
}

/** A JavaScript importer gets the JavaScript file, so a hand-written .d.ts can't hide an export it lost */
function hostFor(options) {
  const host = ts.createCompilerHost(options);
  host.resolveModuleNameLiterals = (literals, from, redirected, opts) => literals.map((literal) => {
    const result = ts.resolveModuleName(literal.text, from, opts, host, undefined, redirected);
    const at = result.resolvedModule?.resolvedFileName;
    if (!/\.[mc]?jsx?$/.test(from) || !at || !/\.d\.[mc]?ts$/.test(at)) return result;
    const js = [".js", ".mjs", ".cjs"].map((ext) => at.replace(/\.d\.[mc]?ts$/, ext)).find(existsSync);
    return js ? { resolvedModule: { resolvedFileName: js, extension: ts.Extension.Js } } : result;
  });
  return host;
}

function imports(root, files) {
  const config = {
    options: {
      allowJs: true, checkJs: true, noEmit: true, skipLibCheck: true, types: [], baseUrl: root,
      paths: localPackages(root, files), module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
      target: ts.ScriptTarget.ESNext, jsx: ts.JsxEmit.Preserve, resolveJsonModule: true,
      allowImportingTsExtensions: true, noUncheckedSideEffectImports: true,
    },
  };
  const program = ts.createProgram({
    ...config,
    rootNames: files.filter((f) => CODE.test(f) && !SKIP.test(f)).map((f) => join(root, f)),
    host: hostFor(config.options),
  });
  const found = [];
  for (const d of ts.getPreEmitDiagnostics(program)) {
    if (!d.file) continue;
    const message = ts.flattenDiagnosticMessageText(d.messageText, " ");
    // 2339 is any missing property; only one on a module is ours (`await import()` and `import * as`)
    if (!CODES.has(d.code) && !(d.code === 2339 && message.includes("on type 'typeof import("))) continue;
    const specifier = /(?:module|Module) '"?([^'"]+)"?'|import of '([^']+)'|typeof import\("([^"]+)"\)/.exec(message);
    const name = specifier?.[1] ?? specifier?.[2] ?? specifier?.[3] ?? "";
    // A package that isn't installed here isn't something a rename in this repository can break
    const local = name.startsWith(".") || name.startsWith("/");
    if (!local) continue;
    if ([2307, 2792, 2882].includes(d.code) && existsSync(resolve(dirname(d.file.fileName), name.split("?")[0]))) continue;
    const { line } = d.file.getLineAndCharacterOfPosition(d.start);
    found.push({ file: relative(root, d.file.fileName), line: line + 1, text: message.replaceAll(`${root}/`, ""), target: name });
  }
  return found;
}

/** Script names `npm run` can reach, and the exports a Lambda handler can name */
function declared(root, files) {
  const scripts = new Set();
  for (const file of files.filter((f) => /(^|\/)package\.json$/.test(f) && !SKIP.test(f))) {
    for (const name of Object.keys(JSON.parse(readFileSync(join(root, file), "utf8")).scripts ?? {})) scripts.add(name);
  }
  return scripts;
}

/** `handler = "index.run"` needs a file of that name that defines `run` */
function handlers(root, files) {
  const found = [];
  for (const file of files.filter((f) => f.endsWith(".tf"))) {
    readFileSync(join(root, file), "utf8").split("\n").forEach((text, i) => {
      const m = /^\s*handler\s*=\s*"(?:[\w-]+\/)*([\w-]+)\.(\w+)"/.exec(text);
      if (!m) return;
      const sources = files.filter((f) => new RegExp(`(^|/)${m[1]}\\.(mjs|cjs|js|ts|py)$`).test(f) && !SKIP.test(f));
      const defines = new RegExp(`(export\\b[^\\n]*\\b${m[2]}\\b|exports\\.${m[2]}\\b|def ${m[2]}\\()`);
      if (sources.length && !sources.some((f) => defines.test(readFileSync(join(root, f), "utf8")))) {
        found.push({ file, line: i + 1, text: `handler ${m[1]}.${m[2]}: no ${m[1]} file exports ${m[2]}`, target: file });
      }
    });
  }
  return found;
}

function paths(root, files) {
  const scripts = declared(root, files);
  const known = new Set();
  for (const file of files) {
    const parts = file.split("/");
    for (let i = 0; i < parts.length; i++) for (let j = i + 1; j <= parts.length; j++) known.add(parts.slice(i, j).join("/"));
  }
  const found = [];
  for (const file of files) {
    const isTf = file.endsWith(".tf");
    const isCode = CODE.test(file);
    const isRunner = /\.(sh|ya?ml)$|(^|\/)(package\.json|Makefile)$/.test(file);
    if (SKIP.test(file) || !(isTf || isCode || isRunner)) continue;
    if (/\.(test|spec)\.|(^|\/)(test|tests|fixtures)\/|(^|\/)package-lock\.json$/.test(file)) continue;
    readFileSync(join(root, file), "utf8").split("\n").forEach((text, i) => {
      if (/^\s*(#|\/\/|\*|\/\*)/.test(text)) return;
      if (isRunner) {
        for (const m of text.matchAll(/\bnpm run (?:(?:-s|--silent|--if-present) )*([A-Za-z_][\w:-]*)(?![\w:$*-])/g)) {
          if (!scripts.has(m[1])) found.push({ file, line: i + 1, text: `runs npm script ${m[1]}, which no package.json has`, target: file });
        }
        const dir = /(?:working-directory:\s*|-chdir=|--prefix[ =])["']?([\w./-]+)["']?\s*($|\s)/.exec(text)?.[1];
        if (dir && !dir.startsWith("/") && known.has(dir.replace(/^\.\//, "").split("/")[0]) && !known.has(dir.replace(/^\.\//, "").replace(/\/$/, "")) && !existsSync(resolve(root, dirname(file), dir))) {
          found.push({ file, line: i + 1, text: `names folder ${dir}, which isn't there`, target: dir });
        }
      }
      const refs = [];
      if (isTf) for (const m of text.matchAll(/"((?:\$\{path\.module\}\/|\.{1,2}\/)[^"*]*)"/g)) refs.push(m[1]);
      // In code, only a whole quoted string is a path; elsewhere any word can be
      else if (isCode) for (const m of text.matchAll(/["'`]([^"'`\s]+\.(?:mjs|cjs|sh|py))["'`]/g)) refs.push(...[...m[1].matchAll(PATH_IN_TEXT)].map((p) => p[1]));
      else for (const m of text.matchAll(PATH_IN_TEXT)) refs.push(m[1]);
      for (const ref of refs) {
        const bare = ref.replace(/^\$\{path\.module\}\//, "").replace(/^(\$\{?[\w.]+\}?\/)+/, "");
        // Scratch and home folders, and object keys, are outside the repository
        if (/^\$\{?\w*(TEMP|TMP|HOME|BUCKET)\b/.test(ref)) continue;
        if (bare.includes("${") || /(^|\/)(node_modules|dist|build|out|tmp)(\/|$)/.test(bare)) continue;
        if (existsSync(resolve(root, dirname(file), bare))) continue;
        const tail = bare.replace(/^(\.{1,2}\/)+/, "").replace(/\/$/, "");
        if (!isTf && (known.has(tail) || existsSync(join(root, tail)))) continue;
        found.push({ file, line: i + 1, text: `names ${ref}, which isn't there`, target: join(dirname(file), bare) });
      }
    });
  }
  return found;
}

/** Every finding in a repository, without the ignored ones and without files the build writes */
export function check(repo) {
  const root = resolve(repo);
  const files = git(root, ["ls-files", "-z"]).split("\0").filter((f) => f && existsSync(join(root, f)));
  let found = [...imports(root, files), ...paths(root, files), ...handlers(root, files)];
  const targets = found.map((f) => relative(root, resolve(root, dirname(f.file), f.target))).filter((t) => t && !t.startsWith(".."));
  const built = new Set(targets.length ? git(root, ["check-ignore", "--stdin"], targets.join("\n")).split("\n") : []);
  const ignore = existsSync(join(root, ".refs-ignore"))
    ? readFileSync(join(root, ".refs-ignore"), "utf8").split("\n").filter((l) => l.trim() && !l.startsWith("#"))
    : [];
  found = found.filter((f) => !built.has(relative(root, resolve(root, dirname(f.file), f.target))));
  return found.map((f) => `${f.file}:${f.line}: ${f.text}`).filter((line) => !ignore.some((i) => line.includes(i.trim())));
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const found = check(process.argv[2] ?? ".");
  console.log(found.length ? `${found.join("\n")}\n\n${found.length} broken reference(s).` : "No broken references.");
  process.exitCode = found.length ? 1 : 0;
}
