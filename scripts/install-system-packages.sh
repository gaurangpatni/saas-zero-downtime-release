#!/usr/bin/env bash
# Install PostgreSQL 17 and nginx on Ubuntu or Debian (GitHub Actions runners,
# WSL 2 with Ubuntu, GitHub Codespaces). Needs sudo.
#
# PostgreSQL comes from the PostgreSQL project's own apt repository
# (apt.postgresql.org), signed with its published key, because Ubuntu 24.04
# ships PostgreSQL 16 and Azure runs 17. nginx comes from the distribution.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"

PG_MAJOR="${PG_MAJOR:-17}"
need sudo
need curl

if [ ! -x "/usr/lib/postgresql/$PG_MAJOR/bin/pg_ctl" ]; then
  log "Install PostgreSQL $PG_MAJOR from apt.postgresql.org"
  # shellcheck source=/dev/null
  . /etc/os-release
  sudo install -d /usr/share/postgresql-common/pgdg
  sudo curl -fsSLo /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc
  echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
    | sudo tee /etc/apt/sources.list.d/pgdg.list >/dev/null
  # Programs only: no default database cluster is created, so nothing starts
  # on port 5432 (scripts/start-postgres.sh runs its own throwaway server).
  sudo install -d /etc/postgresql-common/createcluster.d
  echo "create_main_cluster = false" | sudo tee /etc/postgresql-common/createcluster.d/casewren.conf >/dev/null
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "postgresql-$PG_MAJOR" >/dev/null
fi
if ! command -v nginx >/dev/null 2>&1; then
  log "Install nginx"
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends nginx >/dev/null
fi
# The release test runs its own nginx with its own config; the system one is not needed.
sudo systemctl stop nginx >/dev/null 2>&1 || true
"/usr/lib/postgresql/$PG_MAJOR/bin/postgres" --version
nginx -v
