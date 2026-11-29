# Deploying SOPDS to Kubernetes (Helm)

**English** | [Русский](kubernetes.ru.md)

The chart lives in `deploy/helm/sopds` (chart version `0.2.0`). It deploys one image as separate workloads
and does **not** include PostgreSQL, a Secret object or a PersistentVolume: bring your own database,
create the Secret yourself and point the chart at the library.

| Object (release `sopds`) | Kind | Notes |
|--------------------------|------|-------|
| `sopds-init` | Job, Helm hook `pre-install,pre-upgrade` | `python manage.py sopds_init`; hook policy `before-hook-creation` |
| `sopds-web` | Deployment, RollingUpdate (`maxUnavailable: 0`, `maxSurge: 1`) | gunicorn, port `web.port`, probes `/healthz` and `/readyz` |
| `sopds` | Service, ClusterIP | port `web.port` |
| `sopds-scanner` | Deployment, **1 replica, Recreate** | `sopds_scanner start`; replicas are not configurable |
| `sopds-telebot` | Deployment, **1 replica, Recreate**, if `telebot.enabled` | `sopds_telebot start`; two pollers per token give `409 Conflict` |
| `sopds-clearsessions` | CronJob | `python manage.py clearsessions`, `concurrencyPolicy: Forbid` |
| `sopds` | Ingress, if `ingress.enabled` | `ingress.host` is required then |

Object names follow `<release>-<chart>` unless the release name already contains `sopds`.

## Prerequisites

- Kubernetes and Helm (CI validates the chart with Helm 4.3 and kubeconform against Kubernetes 1.31).
- PostgreSQL 16 or newer, see [Database](#database).
- An image tag: `ghcr.io/meffulka/sopds` has tags `sha-<short>` for every commit on `master` and `X.Y.Z` / `X.Y`
  for release tags `vX.Y.Z`. `image.tag` is mandatory, there is no `latest`.
- Optional: an ingress controller (the defaults assume Traefik) and cert-manager.

## Database

Requirements:

- PostgreSQL **16 or newer** (the project is tested on 18).
- Extension **`pg_trgm`**. The migration runs `CREATE EXTENSION IF NOT EXISTS pg_trgm`; it is a trusted extension, so
  the database owner is enough. Declaring it in advance is cleaner when the application role is not allowed to.
- The database `LC_CTYPE` must be a **UTF-8** ctype (for example `C.UTF-8` or `en_US.UTF-8`). With
  `LC_CTYPE = 'C'`, `pg_trgm` builds no trigrams for Cyrillic (`show_trgm('ёлка')` returns `{}`), the trigram
  indexes cannot filter and a title search degrades to a sequential scan (about 12 s instead of about 20 ms on
  a 1.1 million book catalogue).
- The role used by the application owns the database and can create tables and indexes (migrations build
  GIN indexes `CONCURRENTLY`).

Plain PostgreSQL:

```sql
CREATE ROLE sopds LOGIN PASSWORD '...';
CREATE DATABASE sopds OWNER sopds TEMPLATE template0 ENCODING 'UTF8'
  LC_COLLATE 'C' LC_CTYPE 'C.UTF-8';
\c sopds
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

CloudNativePG (`Database` custom resource; the role `sopds` must exist in the `Cluster` under
`spec.managed.roles`; check field names against the CRD of your CNPG version, `Database` needs a release with the
`extensions` field):

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Database
metadata:
  name: sopds
  namespace: databases        # namespace of the Cluster
spec:
  cluster:
    name: pg-main             # your Cluster
  name: sopds
  owner: sopds
  encoding: UTF8
  template: template0
  localeCollate: C
  localeCType: C.UTF-8
  extensions:
    - name: pg_trgm
      ensure: present
```

Verify before the first start (and after every restore) that the ctype is right:

```sql
SELECT datname, datcollate, datctype FROM pg_database WHERE datname = 'sopds';
SELECT show_trgm('ёлка');     -- must not be empty
```

The ctype cannot be changed on an existing database: recreate it (from a dump if there is data).
`database.host` is the service name or DNS name of the read-write endpoint, for example
`pg-main-rw.databases.svc`.

## Secret

The chart never renders or generates secrets. Create a Secret **before** `helm install` (the init hook needs it)
and set its name in `existingSecret`:

| Key | Used by | Required |
|-----|---------|----------|
| `SECRET_KEY` | all components | yes, the same value everywhere |
| `DB_PASS` | all components | yes |
| `SOPDS_SU_PASS` | init job (administrator password) | yes |
| `TELEGRAM_BOT_TOKEN` | telebot | only if `telebot.enabled: true` |

```bash
kubectl -n sopds create secret generic sopds-secrets --from-env-file=/path/outside/git/sopds.env
# sopds.env: SECRET_KEY=..., DB_PASS=..., SOPDS_SU_PASS=..., TELEGRAM_BOT_TOKEN=...
```

Take the values from your secret manager, not from the shell history or git, and delete the env file afterwards.

## Library

The library is mounted read-only at `library.mountPath` (default `/library`) in every pod; the chart also
sets `SOPDS_ROOT_LIB` to that path. Choose one source (the chart fails if both or neither are set):

- `library.hostPath`: directory on the node (type `Directory`). The default value of the chart is
  `/storage/books`, so when you use a claim you must clear it: `library.hostPath: ""`. A hostPath volume is
  node-local: pin the pods with `nodeSelector` to the node that holds the files (all components mount the library).
- `library.existingClaim`: name of an existing PersistentVolumeClaim, mounted `readOnly`. All pods use the
  same claim, so it needs `ReadWriteMany` or all pods must land on one node.

Pods run as uid/gid 1000 (`runAsNonRoot`). Kubernetes does not apply `fsGroup` to hostPath, so the files and
directories must already be readable (and directories traversable) for uid 1000, e.g. `chmod -R a+rX`.
Otherwise the scanner sees an empty library.

## Install

Minimal values file (`my-values.yaml`):

```yaml
existingSecret: sopds-secrets
database:
  host: pg-main-rw.databases.svc
  name: sopds
  user: sopds
library:
  hostPath: /srv/books
nodeSelector:
  kubernetes.io/hostname: node-with-books
ingress:
  host: sopds.example.com
  className: traefik
  tlsSecretName: sopds-tls
  certManagerIssuer: letsencrypt-prod
admin:
  username: admin
# Initial application settings are applied once by sopds_init
extraEnv:
  - name: SOPDS_LANGUAGE
    value: ru-RU
  - name: SOPDS_INPX_ENABLE
    value: "true"
```

```bash
helm install sopds deploy/helm/sopds -n sopds --create-namespace \
  -f my-values.yaml --set image.tag=sha-0123abc --wait --timeout 10m
```

`helm install` runs the init hook first (migrations, genres, administrator), then starts web, scanner and
telebot. If the hook fails, no workloads are created: `kubectl -n sopds logs job/sopds-init`.
The administrator is created only if the user does not exist; later password changes are not overwritten.

## Values reference

`values.schema.json` is strict (`additionalProperties: false` almost everywhere): unknown keys are rejected.
Required: `image.repository`, `image.tag`, `existingSecret`, `database.host/port/name/user` (`host` must be non-empty at
render time) and a library source.

| Key | Default | Description |
|-----|---------|-------------|
| `image.repository` | `ghcr.io/meffulka/sopds` | image repository |
| `image.tag` | `""` | **required**, no `latest` |
| `image.pullPolicy` | `IfNotPresent` | `Always`, `IfNotPresent` or `Never` |
| `imagePullSecrets` | `[]` | list of `{name: ...}` |
| `existingSecret` | `""` | **required**, name of the Secret (keys above) |
| `database.host` | `""` | **required** |
| `database.port` | `5432` | integer or string |
| `database.name` / `database.user` | `sopds` / `sopds` | |
| `timezone` | `Etc/UTC` | becomes `TIME_ZONE`; affects the scan schedule |
| `admin.username` | `admin` | becomes `SOPDS_SU_NAME` of the init job |
| `library.mountPath` | `/library` | mount path and `SOPDS_ROOT_LIB` |
| `library.hostPath` | `/storage/books` | mutually exclusive with `existingClaim` |
| `library.existingClaim` | `""` | |
| `nodeSelector`, `tolerations`, `affinity` | empty | applied to all pods |
| `podSecurityContext` | `runAsNonRoot`, uid/gid 1000, `RuntimeDefault` seccomp | |
| `containerSecurityContext` | no privilege escalation, read-only root filesystem, drop `ALL` | `/tmp` and `/sopds/tmp` are emptyDir volumes |
| `extraEnv` | `[]` | extra container env entries (list of `name`/`value` or `valueFrom`), added to all components |
| `web.replicas` | `1` | |
| `web.port` | `8001` | container and Service port; keep in sync with the `command` bind |
| `web.command` | gunicorn, `gthread`, 2 workers x 4 threads, timeout 120 | list of strings (the container command) |
| `web.resources` | req `100m` / `256Mi`, limit memory `1Gi` | |
| `web.startupProbe` / `livenessProbe` / `readinessProbe` | see below | only `periodSeconds`, `timeoutSeconds`, `failureThreshold` |
| `scanner.resources` | req `100m` / `256Mi`, limit `1Gi` | |
| `telebot.enabled` | `true` | |
| `telebot.resources` | req `50m` / `128Mi`, limit `256Mi` | |
| `init.backoffLimit` / `init.activeDeadlineSeconds` | `2` / `1800` | the deadline must cover the longest migration |
| `init.resources` | req `100m` / `256Mi`, limit `1Gi` | |
| `clearsessions.schedule` | `17 3 * * *` | cron, in the controller time zone |
| `clearsessions.resources` | req `50m` / `128Mi`, limit `256Mi` | |
| `ingress.enabled` | `true` | requires `ingress.host` |
| `ingress.className` | `traefik` | |
| `ingress.host` | `""` | when set also becomes `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS=https://<host>`, `SOPDS_SITE_URL=https://<host>` and the `Host` header of the probes |
| `ingress.tlsSecretName` | `sopds-tls` | empty value disables the `tls` section |
| `ingress.certManagerIssuer` | `""` | adds `cert-manager.io/cluster-issuer` |
| `ingress.httpsRedirectMiddleware` | `""` | adds the Traefik `router.middlewares` annotation, e.g. `default-https-redirect@kubernetescrd` |
| `ingress.annotations` | `{}` | extra annotations |

Scaling: the web Deployment is the only one that scales; the scanner and the bot are always a
single pod with `Recreate`, so a rollout briefly stops them but never runs two.

**Probes.** The web container has a startup probe (`/healthz`, default period 5 s, 36 failures, so up to 3 minutes),
a liveness probe (`/healthz`, 20 s) and a readiness probe (`/readyz`, 10 s, checks the database). The probes bypass
`ALLOWED_HOSTS` and authentication. The scanner and the bot have no probes.

**Env set by the chart:** `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`, `SECRET_KEY`, `TIME_ZONE`, `TMPDIR`
(`/sopds/tmp`), `SOPDS_TEMP_DIR` (`/sopds/tmp/sopds`), `SOPDS_ROOT_LIB`, `PYTHONDONTWRITEBYTECODE`, plus the
`ingress.host` derived ones above. Converters (`SOPDS_FB2TOEPUB`, `SOPDS_FB2TOMOBI`) come from the image.
Everything else from the [README table](../../README.md#configuration) goes into `extraEnv`. Runtime settings such
as the scan schedule are not chart values: change them in `/admin/` or with
`kubectl -n sopds exec deploy/sopds-scanner -- python manage.py sopds_util setconf SOPDS_SCAN_SHED_DAY '*'`
(default schedule: monthly, 10th at 03:00; `SOPDS_SCAN_START_DIRECTLY True` starts a scan within 10 minutes).

## Upgrade and rollback

```bash
helm upgrade sopds deploy/helm/sopds -n sopds -f my-values.yaml --set image.tag=sha-4567def --wait --timeout 10m
```

The `pre-upgrade` hook runs `sopds_init` (migrations) with the new image **while the old pods still serve**, so a
release with a destructive migration needs a maintenance window. Back up first:

```bash
kubectl -n databases exec <db-pod> -- pg_dump -Fc -U sopds -f /tmp/sopds.dump sopds
```

(or use your CNPG backup). `helm rollback sopds <revision> -n sopds` restores the previous workloads and image but
**not the database schema**: migrations are forward-only, so after a release with migrations restore the dump
taken before the upgrade as well (then run `ANALYZE`).

## Migrating from the legacy single-pod chart

The old release was one StatefulSet with an embedded PostgreSQL. The full procedure, the downtime window,
timings and the rollback plan are in [docs/runbooks/cutover.md](../runbooks/cutover.md). In short:

1. Prepare the target database with the right ctype and `pg_trgm` (see [Database](#database)) and create the Secret.
2. Take counters (`count(*)` of books and authors) and a `pg_dump -Fc` of the old database, then stop the old pod.
3. Restore into the new database, run `ANALYZE`, compare the counters.
4. `helm uninstall` the old release and `helm install` the new chart; the init hook migrates the old schema forward.
5. Smoke test: login, search for `елка` and `ёлка` (same result), OPDS, a download with conversion, a manual scan, the bot.

Lessons learned from the real cutover:

- Do **not** stream `pg_dump` through `kubectl exec ... > file`: the stream was truncated without an error and the
  restore lost the indexes and primary keys. Dump to a file **inside the pod** (`pg_dump -Fc -f /tmp/sopds.dump`),
  check it with `pg_restore --list` and `sha256sum` there, then `kubectl cp --retries=10`, and compare the checksum
  locally. Restore from a file, in a temporary pod with a `postgres` image of the target major version and the
  password from a `secretKeyRef`, not from the command line.
- The ctype must be `C.UTF-8`, not `C` (see [Database](#database)); a wrong database had to be recreated and cost
  several minutes of extra downtime.
- Run `ANALYZE` after `pg_restore`.
- The administrator password travels with the dump; `sopds_init` does not touch an existing user.
- Use images that include the log redaction filter (httpx logged the Telegram URL with the bot token on older images).

## Troubleshooting

| Symptom | Check |
|---------|-------|
| `helm install` fails with `image.tag is required` / `existingSecret is required` / `library: set either ...` | values, see the table above |
| `sopds-init` pod stuck in `CreateContainerConfigError` | the Secret or one of its keys (`SECRET_KEY`, `DB_PASS`, `SOPDS_SU_PASS`) is missing |
| init fails on `CREATE EXTENSION` or index creation | the role is not the owner, or `pg_trgm` is not available; declare the extension on the database |
| web not ready | `kubectl -n sopds logs deploy/sopds-web`; `/readyz` fails when the database is unreachable |
| web `400 Bad Request` for the ingress host | `ingress.host` is empty or differs from the requested host (`ALLOWED_HOSTS`) |
| Library empty, scanner logs no books | permissions of uid 1000 on the hostPath/PVC, wrong node (`nodeSelector`), `library.mountPath` |
| Bot logs `409 Conflict` | a second process polls with the same token; keep one pod and stop other bots |
| Search takes seconds | database ctype is `C` or tables were not analyzed: see [Database](#database) |
