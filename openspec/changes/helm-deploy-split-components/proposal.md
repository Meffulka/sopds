## Why

Прод — один StatefulSet `sopds/sopds-0` (Helm-релиз `sopds`, chart 0.1.0 без исходников) с образом апстрима `ichbinkirgiz/sopds:latest`: в одном контейнере embedded PostgreSQL 14 (данные на hostPath внутри библиотеки), web, сканер и бот. Нет probes/resources, нельзя обновлять компоненты независимо, падение одного процесса никто не перезапускает, а `start.sh` способен стереть каталог.

## What Changes

- Helm-чарт `deploy/helm/sopds/`: отдельные Deployment для web, scanner, telebot; init Job (hook) с `sopds_init`; CronJob `clearsessions`; Service, Ingress (Traefik, cert-manager), `values.schema.json`.
- Внешняя БД — CNPG-кластер `pg-home` (PG 18, homelab change `pg-home-18`); секреты — через `existingSecret`.
- Библиотека монтируется read-only во все поды; поды привязаны к узлу `nuc`.
- `values-k3s.yaml` для домашнего кластера.
- Переезд прод-данных: `pg_dump` embedded PG → `pg_restore` в `pg-home/sopds` → замена Helm-релиза; задокументированный откат.
- **BREAKING (эксплуатация)**: старый релиз `sopds` удаляется; образ меняется на `ghcr.io/meffulka/sopds:<sha>`.

## Capabilities

### New Capabilities
- `kubernetes-deployment`: как SOPDS разворачивается и работает в Kubernetes (компоненты, единственность сканера/бота, инициализация, доступ к библиотеке, обновления).

### Modified Capabilities

## Impact

- Новое: `deploy/helm/sopds/**`, `deploy/helm/values-k3s.yaml`, `docs/runbooks/cutover.md`; CI: `helm lint`, `kubeconform`.
- Кластер: namespace `sopds`, ingress `sopds.puzihome.duckdns.org`, hostPath `/storage/books` на `nuc`.
- Зависит от: `modernize-runtime`, `security-hardening`, `fix-search-yo-normalization`, `rewrite-telegram-bot` и homelab `pg-home-18`.

## Non-goals

- GitOps (ArgoCD/Flux), HPA, мульти-нодовое размещение библиотеки.

## Risks / rollback

- Даунтайм на время дампа/восстановления (~30–60 мин) — согласованное окно.
- Откат: `helm uninstall` нового релиза + `kubectl apply` сохранённого манифеста старого релиза; embedded PG на hostPath не трогается до подтверждения успеха (удаляется через 2 недели).
