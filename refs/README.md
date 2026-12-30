# Broken references check

Fails when a tracked file imports a name, or names a file, that no longer exists. Tests and type checks only reach what they import, so a rename can break a recovery or deploy script unnoticed.

## Run it

```bash
npm ci --prefix refs
node refs/check.mjs path/to/repo
```

## Add it to a repository

Add a step after the checkout, pinned to a commit:

```yaml
- uses: neon1llc/.github/refs@<commit>
```

## What it reads

TypeScript reads every script, without running it, and reports a missing module or export, including ones taken from `await import()` and `import * as`. Paths in workflows, Terraform, shell, `package.json`, and quoted strings in code must exist. Packages that aren't part of the repository are left alone.

A line in the repository's `.refs-ignore` drops any finding that contains it. Use it for a file that lives in another repository or is written at run time, with a comment that says which.

## Test it

```bash
npm ci --prefix refs && npm test --prefix refs
```
