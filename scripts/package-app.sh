#!/usr/bin/env bash
# Package the app for Azure App Service (zip deploy) and for the release test.
#
# Usage: bash scripts/package-app.sh [version ...]
#   Default: 1.4.0 (blue, the release in production) and 1.5.0 (green, this
#   release). For each version writes dist/casewren-<version>.zip containing
#   casewren/, migrations/, gunicorn.conf.py, requirements.txt and a VERSION
#   file, then checks the package: the right files, nothing else, and the app
#   reports the version it was packaged with.
#
# App Service installs requirements.txt during the deployment (Oryx build),
# so the zip holds only our code. The same zip is what the release test runs
# and what the Azure pipeline deploys to the staging slot.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
need python3

DIST="$ROOT/dist"
mkdir -p "$DIST"
versions=("$@")
[ "${#versions[@]}" -gt 0 ] || versions=(1.4.0 1.5.0)

for v in "${versions[@]}"; do
  [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version must look like 1.5.0, got '$v'"
  log "Package casewren $v"
  python3 - "$ROOT/app" "$DIST/casewren-$v.zip" "$v" <<'PY'
import sys, zipfile
from pathlib import Path

app, out, version = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
files = [app / "gunicorn.conf.py", app / "requirements.txt"]
for folder in ("casewren", "migrations"):
    files += sorted(p for p in (app / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f, f.relative_to(app).as_posix())
    z.writestr("VERSION", version + "\n")
PY
  # Check what is inside, and that the app runs as the version it was packaged with.
  check="$(mktemp -d)"
  python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$DIST/casewren-$v.zip" "$check"
  for f in VERSION gunicorn.conf.py requirements.txt casewren/__init__.py migrations/0001_initial.sql; do
    [ -f "$check/$f" ] || die "casewren-$v.zip is missing $f"
  done
  if find "$check" -name '*.pyc' -o -name '.env' -o -name 'tests' | grep -q .; then
    die "casewren-$v.zip contains files that must not be deployed"
  fi
  # releases.py on its own (no third-party imports), so this needs no app dependencies.
  reported="$(env -u APP_VERSION python3 -I - "$check/casewren/releases.py" <<'PY2'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("releases", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
sys.modules["releases"] = mod
spec.loader.exec_module(mod)
print(mod.get_release(mod.packaged_version()).version)
PY2
)"
  rm -rf "$check"
  [ "$reported" = "$v" ] || die "casewren-$v.zip reports version $reported"
  echo "dist/casewren-$v.zip $(du -h "$DIST/casewren-$v.zip" | cut -f1) VERSION=$reported"
done
result "Package" PASS "$(printf 'casewren-%s.zip ' "${versions[@]}")built and checked"
