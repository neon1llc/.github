# neon1 .github

neon1's organization-wide GitHub files.

- [`profile/README.md`](profile/README.md) is the organization profile.
- [`SECURITY.md`](SECURITY.md) and [`SUPPORT.md`](SUPPORT.md) are the defaults for repositories without their own.
- [`TRADEMARK.md`](TRADEMARK.md) covers the names and logos in every repository that links to it.
- [`LICENSES/`](LICENSES/) holds the exact text of each license neon1 uses, named by its [SPDX](https://spdx.org/licenses/) identifier as [REUSE](https://reuse.software/spec-3.3/) does. A repository keeps its own copy, because GitHub and package tools read it there, and the conventions check compares the two.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) explains how to report problems and propose changes.
- [`.github/workflows/quality.yml`](.github/workflows/quality.yml) is the reusable action, workflow, and secret check. `docs.yml` calls it here.
- [`shared-packages/`](shared-packages/action.yml) is the action that puts a product's update to the newest `@neon1llc` packages on one branch. It never merges.
- [`refs/`](refs/README.md) is the check that fails when a script, workflow, or Terraform file names something that no longer exists, so a rename can't break an emergency script unnoticed.
- [`.github/workflows/docs.yml`](.github/workflows/docs.yml) checks Markdown and links. [`.markdownlint-cli2.yaml`](.markdownlint-cli2.yaml) configures Markdownlint.

## Checks

- Markdown: Markdownlint for structure, Codespell for spelling, Lychee for links.
- GitHub Actions workflows: Actionlint.

They run on relevant pushes and pull requests. Link checks also run weekly.

Other neon1 repositories can call `quality.yml` from a workflow in their own repository. Pin the `uses` reference to the full commit SHA reviewed for that release. Each repository decides when to adopt it.

---

<sub>© 2026 neon1 LLC. Each repository states its own license. [neon1.tech](https://neon1.tech)</sub>
