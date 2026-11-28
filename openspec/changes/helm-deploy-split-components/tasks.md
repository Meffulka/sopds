## 1. Чарт: каркас и проверки

- [x] 1.1 CI: `helm lint`, `helm template | kubeconform -strict`, unit-тесты чарта (helm-unittest) — сначала падающие
- [x] 1.2 `deploy/helm/sopds/`: `Chart.yaml`, `values.yaml`, `values.schema.json`, `_helpers.tpl` (labels, image, env из `existingSecret`/configmap)

## 2. Компоненты

- [x] 2.1 web Deployment (gunicorn, probes `/healthz`/`/readyz`/startup, resources, securityContext, emptyDir) + Service
- [x] 2.2 scanner Deployment (`replicas: 1`, `Recreate`)
- [x] 2.3 telebot Deployment (`telebot.enabled`, `replicas: 1`, `Recreate`, `TELEGRAM_BOT_TOKEN`)
- [x] 2.4 init Job hook (`pre-install,pre-upgrade`) с `sopds_init`; CronJob `clearsessions`
- [x] 2.5 Ingress (traefik, `traefik.io` middleware, cert-manager), библиотека `hostPath`|`existingClaim` RO, `nodeSelector`, `imagePullSecrets`
- [x] 2.6 helm-unittest на требования спеки: Recreate у scanner/telebot, readOnly библиотека, отсутствие секретов в рендере, bot disabled

## 3. Окружение k3s

- [x] 3.1 `deploy/helm/values-k3s.yaml` (host `sopds.puzihome.duckdns.org`, `pg-home-rw.home-database.svc`, `/storage/books`, `nuc`)
- [x] 3.2 Репетиция в kind/k3d: install → upgrade → smoke на тестовой библиотеке (выполнено на стаб-образе, throwaway kind `sopds-helm-test`; реальный smoke отложен до готовности образа, см. deploy/helm/rehearsal/README.md)
- [x] 3.3 `docs/runbooks/cutover.md` (шаги, команды, тайминги, откат)

## 4. Переезд (только с явного «го» владельца)

- [x] 4.1 Репетиция миграций на копии прод-дампа в compose, замер времени
- [x] 4.2 Бэкапы: манифест старого релиза, TLS-секрет, `pg_dump` embedded PG
- [x] 4.3 Создать `existingSecret` в namespace `sopds`
- [x] 4.4 Окно: scale 0 → `pg_restore` в `pg-home/sopds` → `helm uninstall` старого → `helm install` нового
- [ ] 4.5 Smoke: web, OPDS-клиент, поиск «елка/ёлка», скачивание fb2/zip/epub, ручной скан, бот
      (2026-11-29: curl — web, OPDS, поиск елка/ёлка, fb2/zip/epub/mobi/cover OK, бот стартовал;
      остались: реальный OPDS-клиент, ручной скан из админки, ответ бота на команду — владелец)
- [ ] 4.6 Через 2 недели: удалить `/storage/books/sopds` и `backup/` артефакты

## 5. Проверка

- [x] 5.1 CI зелёный (lint, kubeconform, unittest) (локально `deploy/helm/check.sh` зелёный; прогон GitHub Actions - после push)
- [x] 5.2 `openspec validate helm-deploy-split-components --strict`
