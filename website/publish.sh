#!/usr/bin/env bash
# Publish generated files from a clean checkout. No library history goes to Pages.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run --script website/build.py
source_dir=$PWD
work=$(mktemp -d)
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$work"' EXIT
git clone --quiet --depth 1 git@github.com:caiomoura1994/django-easymcp-docs.git "$work/site"
cd "$work/site"
git switch -C main
# Only the generated output belongs in this dedicated public repository.
git rm --quiet -r --ignore-unmatch -- '*.html' assets
cp -R "$source_dir/_site/." .
cp "$source_dir/website/public-readme.md" README.md
git add -- .nojekyll README.md *.html assets
if git diff --cached --quiet; then
  echo "Documentation is already up to date."
  exit 0
fi
git diff --cached --stat
git commit -m "Update Django EasyMCP documentation"
git push origin HEAD:main
