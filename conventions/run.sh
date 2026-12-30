#!/usr/bin/env bash

# conventions/run.sh - Installs the pinned linters into a folder, then checks a repository.
# Usage: conventions/run.sh TOOLS_FOLDER REPO [true|false]   the last one is strict

set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
tools=${1:?tools folder}
repo=${2:?repository}
options=()
[ "${3:-false}" = true ] && options+=(--strict)

# The checker reads its linters from beside itself, so it runs from the tools folder
mkdir -p "$tools"
cp "$here"/{check.py,requirements.txt,package.json,package-lock.json,eslint.config.mjs,stylelint.config.mjs,layout.mjs} "$tools/"
cp -R "$here/../LICENSES" "$tools/"
python3 -m venv "$tools/python"
# Python from python.org on a Mac trusts no certificates until it is told where they are; pip carries its own list
export SSL_CERT_FILE="${SSL_CERT_FILE:-$("$tools/python/bin/python" -m pip._vendor.certifi)}"
"$tools/python/bin/pip" install --quiet --disable-pip-version-check -r "$tools/requirements.txt"
npm ci --prefix "$tools" --ignore-scripts --no-audit --no-fund --silent

PATH="$tools/python/bin:$PATH" python3 "$tools/check.py" "$repo" ${options[@]+"${options[@]}"}
