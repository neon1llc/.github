# Code conventions check

Counts where a neon1 repository misses the shared code conventions, by rule. It reports and passes until a repository opts in to strict.

## Run it

```bash
conventions/run.sh /tmp/conventions path/to/repo
```

Then, with the linters installed:

```bash
PATH=/tmp/conventions/python/bin:$PATH
python3 /tmp/conventions/check.py path/to/repo --list TS-04
python3 /tmp/conventions/check.py path/to/repo --update
```

`--list` prints where one rule is missed. `--update` saves today's counts as the baseline.

## Add it to a repository

Add a step after the checkout, pinned to a commit:

```yaml
- uses: neon1llc/.github/conventions@<commit>
```

The settings live in the repository's `.conventions.json`: `ignore` lists paths that belong to someone else or are built, and `baseline` holds the counts. With `strict: "true"`, a count above its baseline fails the run. A count may fall, never rise.

## How it works

`check.py` reads tracked files, runs ESLint, Stylelint, ShellCheck, Ruff, actionlint, and zizmor with the settings here, and maps each finding to a rule ID. Each run lists the linters, their versions, and how many files each one read; a linter that breaks fails the run. Generated and vendored files are skipped. A file whose header names another path is a copy: its style is checked where its source lives. It counts once, as a copy, unless a workflow runs `<script> check` and that script names the copy's full path: then CI already compares it with its source.

`layout.mjs` reads every stylesheet together, because layout is patched across files as often as inside one. CSS-11 is a selector given the same layout property twice, where the first never shows. One rule for several things followed by a narrower rule for one of them is a base and its variant, and isn't counted. CSS-12 is a gap, margin, or padding typed as a length over 2px instead of a step of the spacing scale.

A `LICENSE` or `LICENSE-CODE` has to be one of the texts in [`LICENSES/`](../LICENSES/), word for word, apart from its copyright line. What each license covers goes in `NOTICE`. A repository that grants no license, and says "All rights reserved", has nothing to compare.

Terraform formatting, types, tests, and secrets stay in each repository's own checks.

## Test it

```bash
python3 -m unittest discover -s conventions
```
