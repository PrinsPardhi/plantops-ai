#!/bin/sh
# Saves the production database. It contains everything that cannot be created again: users,
# original documents, tasks and ratings. Qdrant and Neo4j are rebuilt from it.
#
# Usage:   scripts/backup.sh /var/backups/plantops
# Daily:   0 2 * * * /opt/plantops-ai/scripts/backup.sh /var/backups/plantops
# Restore: see docs/deployment.md
set -eu

folder=${1:?Usage: backup.sh FOLDER}
root=$(cd "$(dirname "$0")/.." && pwd)
file="$folder/plantops-$(date +%Y-%m-%d-%H%M%S).dump"

# The files contain password hashes and all documents.
umask 077
mkdir -p "$folder"

docker compose --env-file "$root/.env.production" \
  -f "$root/infrastructure/docker/docker-compose.production.yml" \
  exec -T postgres sh -c 'pg_dump --format=custom -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > "$file.part"

# A file with the final name is always complete.
mv "$file.part" "$file"
echo "Saved $file"

# Only now, so a failing backup never removes the last good one.
find "$folder" -name 'plantops-*.dump' -mtime +14 -delete
