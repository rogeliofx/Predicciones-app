#!/bin/bash
# Sube a esta misma rama las capturas y el resultado. Lo usa .github/workflows/ios.yml.
cd "$(dirname "$0")/.."
git add ios/capturas
git commit -qm "Capturas de la app" || exit 0
for _ in 1 2 3; do
  git pull -q --rebase origin "$GITHUB_REF_NAME" && git push -q origin "HEAD:$GITHUB_REF_NAME" && exit 0
  sleep 5
done
