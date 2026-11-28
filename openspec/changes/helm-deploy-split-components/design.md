## Context

Текущий деплой: `helm get manifest sopds` — StatefulSet + NodePort Service + Ingress (traefik, `default-https-redirect@kubernetescrd`, `cert-manager.io/cluster-issuer: letsencrypt-prod`, TLS `sopds-tls`). Библиотека — hostPath `/storage/books` на `nuc`; в constance `SOPDS_ROOT_LIB=/library`. Узлы: `k3s` arm64, `nuc` amd64. В namespace `tgbot` уже есть pull-secret `ghcr-pull` для GHCR.

## Goals / Non-Goals

**Goals:** один компонент — один под; безопасные обновления; воспроизводимый переезд с откатом.

**Non-Goals:** см. proposal.md.

## Decisions

- **Один образ, разные команды:** web `gunicorn sopds.wsgi`, scanner `manage.py sopds_scanner start`, telebot `manage.py sopds_telebot`, init `manage.py sopds_init`. Альтернатива — отдельные образы на компонент: лишняя сборка без выгоды.
- **scanner/telebot:** `replicas: 1`, `strategy: Recreate` — два сканера дают гонки вставок, два бота — 409 Conflict у Telegram.
- **init как Helm hook** (`pre-install,pre-upgrade`, `hook-delete-policy: before-hook-creation`): миграции до старта новых подов. Альтернатива — initContainer в web: гонки миграций при нескольких репликах.
- **Хранилище:** `library.hostPath` (по умолчанию `/storage/books`) **или** `library.existingClaim`; монтирование в `/library` read-only; `emptyDir` для `/sopds/tmp` и `/tmp`; `readOnlyRootFilesystem: true`, `runAsNonRoot`, uid 1000.
- **Размещение:** `nodeSelector: kubernetes.io/hostname: nuc` (библиотека — локальный диск).
- **Секреты:** `existingSecret` с ключами `SECRET_KEY`, `DB_PASS`, `SOPDS_SU_PASS`, `TELEGRAM_BOT_TOKEN`; чарт не генерирует секреты (иначе ротация при каждом upgrade).
- **Ingress:** `traefik.io` middleware (после homelab `traefik-v3-readiness`), аннотации и host — из values.
- **Probes web:** liveness `/healthz`, readiness `/readyz`, startupProbe с запасом на холодный старт.
- **Релиз:** удаляем старый релиз и ставим новый под тем же именем `sopds` (Service/Ingress с теми же именами принадлежат старому релизу; `helm uninstall` заодно удаляет историю, где в rev 2 засвечен пароль БД).

## Risks / Trade-offs

- [Миграции Django 2.1→5.2 + constance на прод-данных] → репетиция на копии дампа в compose; время фиксируется в runbook.
- [hostPath + readOnlyRootFilesystem ломают fb2c (пишет во временный каталог)] → `TMPDIR=/sopds/tmp`, проверка конвертации в smoke.
- [Сертификат перевыпускается при пересоздании Ingress] → TLS-секрет `sopds-tls` не удаляется (сохранить и восстановить при необходимости).

## Migration Plan

`docs/runbooks/cutover.md`:
1. Подготовка: образ собран и проверен, `existingSecret` создан, БД `sopds` в `pg-home` пустая.
2. `helm get manifest sopds -n sopds > backup/sopds-old.yaml`; бэкап TLS-секрета.
3. `kubectl exec sopds-0 -- pg_dump -Fc -U sopds sopds > sopds.dump` (embedded PG).
4. `kubectl -n sopds scale sts sopds --replicas=0` (начало окна).
5. `pg_restore --no-owner --role=sopds -d sopds` в `pg-home`.
6. `helm uninstall sopds -n sopds` → `helm install sopds deploy/helm/sopds -n sopds -f deploy/helm/values-k3s.yaml --set image.tag=<sha>`.
7. Smoke: web/OPDS, поиск «елка/ёлка», скачивание fb2/zip/epub, ручной скан, бот.
8. Откат: `helm uninstall sopds` → `kubectl apply -f backup/sopds-old.yaml`.
9. Через 2 недели: удалить `/storage/books/sopds` (данные embedded PG).
