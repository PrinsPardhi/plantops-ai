# Deployment

How to run the complete application on one server with Docker Compose.

```
Internet --> web (Caddy, HTTPS) --> api ----+--> PostgreSQL, Redis, Qdrant, Neo4j
             ports 80 and 443       worker -+    (internal network without internet access)
                                    |
                                    +--> AI provider
```

Only `web` is reachable. It serves the Angular files and forwards `/api/` and `/mcp/`. The readiness
check, the metrics and the API documentation stay inside.

## Install

You need a Linux server with Docker, about 8 GB of memory, and a domain that points to it.

```bash
git clone <repository> /opt/plantops-ai && cd /opt/plantops-ai
cp .env.production.example .env.production && chmod 600 .env.production
nano .env.production    # Fill in every value

alias plantops='docker compose --env-file .env.production -f infrastructure/docker/docker-compose.production.yml'
plantops build
plantops up -d --wait
plantops exec api python -m app.auth.create_admin you@example.com
```

Caddy gets an HTTPS certificate by itself. To try it on your own computer, set
`SITE_ADDRESS=localhost`, and `HTTP_PORT` and `HTTPS_PORT` if 80 and 443 are in use. The browser then
warns about the certificate, because no public authority signed it.

| Container | Task |
| --- | --- |
| `web` | Pages, HTTPS, security headers, upload size |
| `api` | Answers requests |
| `worker` | Processes documents. More of them: `plantops up -d --scale worker=2` |
| `migrate` | Updates the database tables before `api` and `worker` start, then ends |

## Settings per environment

| | Development | Test | Production |
| --- | --- | --- | --- |
| `PLANTOPS_ENVIRONMENT` | `development` | `test` | `production` |
| Source | `.env` | Code of the tests | `.env.production` and the Compose file |
| Missing passwords or sign-in secret | Accepted | Accepted | The start fails and names them |
| API documentation at `/docs` | Yes | Yes | No |
| Rate limits counted in | Memory | Memory | Redis, shared by all processes |

## Secrets

- They are only in `.env.production`, which Git and the Docker images ignore. Only the owner may read it.
- Use a different value for each one. Never reuse those of your development computer.
- **Changing `PLANTOPS_AUTH__JWT_SECRET`** signs everyone out. Do it if it may have leaked.
- **Changing a database password** needs two steps, because the database only reads the variable when it is
  created: first change it inside the database (`ALTER USER`), then in the file.
- With several servers or administrators, use a secret store such as AWS Secrets Manager or Vault, which
  records every access.

## Backup and recovery

PostgreSQL contains everything that cannot be created again, also the original files. Qdrant and Neo4j
are rebuilt from it, so they need no backup.

```bash
scripts/backup.sh /var/backups/plantops    # Keeps 14 days. The file explains the daily cron job
```

Copy the files to another place, encrypted: a backup on the same disk does not survive the loss of the
server. They contain all documents and the password hashes.

Recovery on an empty server:

```bash
plantops up -d --wait postgres
plantops cp /var/backups/plantops/plantops-<date>.dump postgres:/tmp/restore.dump
plantops exec postgres sh -c 'pg_restore --exit-on-error -U plantops -d plantops /tmp/restore.dump && rm /tmp/restore.dump'
plantops up -d --wait
plantops exec api python -m app.jobs.reindex    # Fills Qdrant and Neo4j again
```

You can lose the changes since the last backup, so up to a day. Reindexing takes time and, with the
knowledge graph, model calls. Practise the recovery before you need it.

## Update

```bash
scripts/backup.sh /var/backups/plantops
git pull && plantops build && plantops up -d --wait
```

There is a short interruption while `api` restarts. A running document finishes or is processed again.
Migrations only go forward: to return to an older version after one, restore the backup.

## Health

| Address | Question | Used by |
| --- | --- | --- |
| `/api/v1/health` | Is the process running? | Anyone |
| `/api/v1/ready` | Do PostgreSQL and Qdrant answer? `degraded` means that Redis or Neo4j is missing | Docker, not public |

## Continuous integration

`.github/workflows/ci.yml` runs all checks for every push and pull request, with real databases, and builds
the images. It does not deploy anything: an update is a decision of a person.

## AWS

Nothing here needs AWS. If you want to move there later:

| Option | What changes | Good for |
| --- | --- | --- |
| **One EC2 server** | Nothing. Run the steps above and copy backups to S3 | A pilot |
| **EC2 or ECS with managed data** | PostgreSQL becomes RDS, Redis becomes ElastiCache, secrets come from Secrets Manager | One or a few plants |
| **ECS Fargate** | `api` and `worker` become services behind a load balancer, the Angular files move to S3 and CloudFront | Changing load, no servers to maintain |

- Qdrant and Neo4j are not AWS services. Use their cloud offers, or run them on EC2 with an EBS disk.
- RDS makes backups by itself and can restore any point in time, which closes the gap of up to a day.
- Several `api` containers work without changes: sign-ins, limits and agent runs are not kept in memory.
- Behind a load balancer, only that one may set `X-Forwarded-For`. Otherwise the limit for failed
  sign-ins can be avoided.
- Choose a region that your rules for company data allow. This also applies to the AI provider.

These options are a plan and have not been tried.

## What was tested

On 29 December 2026, with Docker Desktop, `SITE_ADDRESS=localhost` and local embeddings:

- Build and start, sign-in, upload, processing, reranked search and the MCP servers, all through Caddy
- The page in a browser with the Content Security Policy
- The limit for failed sign-ins, also with a forged `X-Forwarded-For`
- Backup, deletion of all databases, recovery and reindexing

Not tested: a public domain with a real certificate, a Linux server, the CI workflow on GitHub, and
answers of a real language model.

## Limits

- One server: if it fails, the application is unavailable until it is replaced.
- The [monitoring](observability.md) is set up for development. To use it here, connect its containers to
  the network of this Compose file and protect Grafana.
- There are no alerts.
