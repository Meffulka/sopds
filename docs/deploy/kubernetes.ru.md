# Развёртывание SOPDS в Kubernetes (Helm)

[English](kubernetes.md) | **Русский**

Чарт лежит в `deploy/helm/sopds` (версия чарта `0.3.0`). Он разворачивает один образ отдельными
workload'ами. Объект Secret и том библиотеки чарт не создаёт: Secret вы создаёте сами, а чарту указываете,
где библиотека. PostgreSQL либо свой (по умолчанию), либо необязательный встроенный в чарт однорепличный
(`postgresql.enabled: true`), см. [База данных](#база-данных).

| Объект (релиз `sopds`) | Вид | Примечания |
|------------------------|-----|------------|
| `sopds-init` | Job, Helm hook `pre-install,pre-upgrade` | `python manage.py sopds_init`; политика хука `before-hook-creation` |
| `sopds-web` | Deployment, RollingUpdate (`maxUnavailable: 0`, `maxSurge: 1`) | gunicorn, порт `web.port`, пробы `/healthz` и `/readyz` |
| `sopds` | Service, ClusterIP | порт `web.port` |
| `sopds-scanner` | Deployment, **1 реплика, Recreate** | `sopds_scanner start`; число реплик не настраивается |
| `sopds-telebot` | Deployment, **1 реплика, Recreate**, если `telebot.enabled` | `sopds_telebot start`; два poller'а на один токен дают `409 Conflict` |
| `sopds-clearsessions` | CronJob | `python manage.py clearsessions`, `concurrencyPolicy: Forbid` |
| `sopds` | Ingress, если `ingress.enabled` | тогда обязателен `ingress.host` |
| `sopds-postgresql` | StatefulSet (1 реплика) + Service + PVC, если `postgresql.enabled` | встроенный PostgreSQL 18; init-хук становится `post-install,pre-upgrade` |

Имена объектов строятся как `<release>-<chart>`, если имя релиза уже не содержит `sopds`.

## Требования

- Kubernetes и Helm (CI проверяет чарт Helm 4.3 и kubeconform против Kubernetes 1.31).
- PostgreSQL 16 или новее либо встроенный (нужен StorageClass по умолчанию или `postgresql.persistence.*`),
  см. [База данных](#база-данных).
- Тег образа: у `ghcr.io/meffulka/sopds` есть теги `sha-<short>` на каждый коммит в `master` и `X.Y.Z` / `X.Y`
  на релизные теги `vX.Y.Z`. `image.tag` обязателен, `latest` нет.
- Опционально: ingress-контроллер (по умолчанию рассчитано на Traefik) и cert-manager.

## База данных

PostgreSQL можно получить тремя способами. Выберите один:

| Вариант | Когда выбирать | Не подходит для |
|---------|----------------|-----------------|
| [A. Встроенный PostgreSQL](#a-встроенный-postgresql) | нет ни PostgreSQL, ни оператора; домашняя или небольшая установка | HA, point-in-time recovery |
| [B. Существующий / управляемый PostgreSQL](#b-существующий-или-управляемый-postgresql) | сервер или облачный сервис (RDS, Cloud SQL, Azure, ...) уже есть | |
| [C. CloudNativePG](#c-cloudnativepg) | в кластере работает CNPG; нужны бэкапы и реплики от оператора | кластеры без оператора |

Без Kubernetes используйте [Docker Compose](compose.ru.md): там PostgreSQL 18 уже с нужными настройками.

Требования:

- PostgreSQL **16 или новее** (проект проверяется на 18).
- Расширение **`pg_trgm`**. Миграция выполняет `CREATE EXTENSION IF NOT EXISTS pg_trgm`; расширение trusted, поэтому
  достаточно прав владельца БД. Если роли приложения это запрещено, объявите расширение заранее.
- `LC_CTYPE` базы должен быть **UTF-8** (например `C.UTF-8` или `en_US.UTF-8`). При `LC_CTYPE = 'C'` `pg_trgm`
  не строит триграммы по кириллице (`show_trgm('ёлка')` даёт `{}`), триграммные индексы не фильтруют, и поиск по
  названию вырождается в seq scan (около 12 с вместо около 20 мс на каталоге в 1,1 млн книг).
- Роль приложения владеет базой и может создавать таблицы и индексы (миграции строят GIN-индексы `CONCURRENTLY`).

### A. Встроенный PostgreSQL

```yaml
postgresql:
  enabled: true
  persistence:
    size: 10Gi            # по умолчанию
    storageClass: ""      # пусто = StorageClass по умолчанию
    existingClaim: ""     # готовый PVC вместо volumeClaimTemplates
database:
  host: ""                # должен быть пустым: DB_HOST указывает на сервис встроенной БД
```

Чарт добавляет StatefulSet `<release>-postgresql` (1 реплика, образ `postgres:18.x`, тег зафиксирован в
`postgresql.image.tag`), Service с тем же именем и PVC `data-<release>-postgresql-0`. При первом запуске образ
создаёт базу `database.name` с владельцем `database.user` и паролем из ключа `DB_PASS` в `existingSecret`, с
`--encoding=UTF8 --lc-collate=C --lc-ctype=C.UTF-8` (`postgresql.initdbArgs`); `pg_trgm` затем создаёт миграция.
Под работает от uid/gid 999 (пользователь `postgres` официального образа), корневая ФС только для чтения, пробы
`pg_isready`. Одновременно `postgresql.enabled` и `database.host` — ошибка рендера.

Со встроенной БД init Job запускается хуком `post-install,pre-upgrade` (сначала должна появиться БД) и ждёт её в
init-контейнере `wait-for-db`. При самой первой установке web и scanner стартуют до окончания миграций: web
остаётся неготовым, scanner может несколько раз перезапуститься, пока хук не завершится.

Ограничения: одна реплика, без HA и без автоматических бэкапов; данные в одном PVC. `DB_PASS` применяется только
при инициализации: смена значения в Secret позже не меняет пароль роли (нужен ещё `ALTER ROLE`).
Бэкапы — ваша забота, например в локальный файл:

```bash
kubectl -n sopds exec sopds-postgresql-0 -- pg_dump -Fc -U sopds sopds > sopds-$(date +%F).dump
```

или CronJob (поправьте имя релиза и claim для бэкапов):

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: sopds-pg-dump
  namespace: sopds
spec:
  schedule: "30 2 * * *"
  concurrencyPolicy: Forbid
  jobTemplate:
    spec:
      template:
        spec:
          restartPolicy: OnFailure
          securityContext: {runAsUser: 999, runAsGroup: 999, fsGroup: 999, runAsNonRoot: true}
          containers:
            - name: dump
              image: postgres:18.7-bookworm      # та же мажорная версия, что у сервера
              command: [sh, -c, 'pg_dump -Fc -h sopds-postgresql -U sopds sopds > /backup/sopds-$(date +%F).dump && find /backup -name "*.dump" -mtime +14 -delete']
              env:
                - name: PGPASSWORD
                  valueFrom: {secretKeyRef: {name: sopds-secrets, key: DB_PASS}}
              volumeMounts: [{name: backup, mountPath: /backup}]
          volumes:
            - name: backup
              persistentVolumeClaim: {claimName: sopds-backup}
```

Мажорное обновление PostgreSQL (тег `18` -> `19`) на месте не выполняется: дамп, переустановка с пустым томом,
восстановление.

### B. Существующий или управляемый PostgreSQL

Задайте `database.host` (и `port`, `name`, `user`), `postgresql.enabled: false`. Подготовьте базу:

```sql
CREATE ROLE sopds LOGIN PASSWORD '...';
CREATE DATABASE sopds OWNER sopds TEMPLATE template0 ENCODING 'UTF8'
  LC_COLLATE 'C' LC_CTYPE 'C.UTF-8';
\c sopds
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

Управляемые сервисы (сверяйтесь с документацией провайдера, предложения меняются):

- `pg_trgm` указан как поддерживаемое расширение в AWS RDS / Aurora PostgreSQL, Google Cloud SQL и Azure Database
  for PostgreSQL Flexible Server. В Azure его сначала нужно разрешить в серверном параметре `azure.extensions`.
- ctype `C.UTF-8` может быть недоступен в некоторых управляемых сервисах. Используйте UTF-8 ctype, который сервис
  предлагает, например `en_US.UTF-8`, и проверьте через `show_trgm` (ниже). Важно, чтобы ctype был UTF-8, а не
  конкретное имя.
- Роль должна владеть базой; админ-роль провайдера обычно не суперпользователь, и это нормально: `pg_trgm` —
  trusted-расширение.

### C. CloudNativePG

CloudNativePG (кастомный ресурс `Database`; роль `sopds` должна быть описана в `Cluster` в
`spec.managed.roles`; сверьте имена полей с CRD вашей версии CNPG, нужен релиз, где у `Database` есть поле
`extensions`):

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Database
metadata:
  name: sopds
  namespace: databases        # namespace кластера
spec:
  cluster:
    name: pg-main             # ваш Cluster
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

Это лишь пример: домашний кластер автора использует CNPG-кластер `pg-home`; любой CNPG `Cluster` подключается так же.

### Проверка базы

Перед первым запуском (и после каждого restore) проверьте ctype:

```sql
SELECT datname, datcollate, datctype FROM pg_database WHERE datname = 'sopds';
SELECT show_trgm('ёлка');     -- не должно быть пустым
```

Ctype у существующей базы изменить нельзя: пересоздайте её (из дампа, если есть данные).
Для вариантов B и C `database.host` — имя сервиса или DNS-имя read-write точки, например
`pg-main-rw.databases.svc`. Для встроенной БД проверки выполняются через
`kubectl -n sopds exec sopds-postgresql-0 -- psql -U sopds -d sopds -c "..."`.

## Secret

Чарт не рендерит и не генерирует секреты. Создайте Secret **до** `helm install` (он нужен init-хуку) и
укажите его имя в `existingSecret`:

| Ключ | Кто использует | Обязателен |
|------|----------------|------------|
| `SECRET_KEY` | все компоненты | да, одно значение везде |
| `DB_PASS` | все компоненты | да |
| `SOPDS_SU_PASS` | init-задача (пароль администратора) | да |
| `TELEGRAM_BOT_TOKEN` | telebot | только при `telebot.enabled: true` |

```bash
kubectl -n sopds create secret generic sopds-secrets --from-env-file=/path/outside/git/sopds.env
# sopds.env: SECRET_KEY=..., DB_PASS=..., SOPDS_SU_PASS=..., TELEGRAM_BOT_TOKEN=...
```

Значения берите из менеджера секретов, не из истории shell и не из git; файл env потом удалите.

## Библиотека

Библиотека монтируется только на чтение в `library.mountPath` (по умолчанию `/library`) в каждый под; чарт
также задаёт `SOPDS_ROOT_LIB` равным этому пути. Выберите один источник (если заданы оба или ни одного, чарт
выдаст ошибку):

- `library.hostPath`: каталог на узле (тип `Directory`). Значение по умолчанию в чарте — `/storage/books`,
  поэтому при использовании claim его нужно очистить: `library.hostPath: ""`. hostPath привязан к узлу:
  закрепите поды `nodeSelector`'ом за узлом с файлами (библиотеку монтируют все компоненты).
- `library.existingClaim`: имя существующего PersistentVolumeClaim, монтируется `readOnly`. Все поды используют
  один claim, поэтому нужен `ReadWriteMany` либо все поды должны попасть на один узел.

Поды работают от uid/gid 1000 (`runAsNonRoot`). Для hostPath Kubernetes не применяет `fsGroup`, поэтому файлы и
каталоги уже должны читаться (а каталоги быть проходимыми) для uid 1000, например `chmod -R a+rX`. Иначе
сканер увидит пустую библиотеку.

## Установка

Минимальный values-файл (`my-values.yaml`):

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
# Начальные настройки приложения применяются один раз в sopds_init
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

`helm install` сначала выполняет init-хук (миграции, жанры, администратор), затем стартуют web, scanner и
telebot. Если хук упал, workload'ы не создаются: `kubectl -n sopds logs job/sopds-init`.
С `postgresql.enabled` при установке порядок обратный (сначала БД и workload'ы, затем хук), см.
[A. Встроенный PostgreSQL](#a-встроенный-postgresql).
Администратор создаётся, только если такого пользователя нет; позднее изменённый пароль не перезаписывается.

## Справочник values

`values.schema.json` строгий (почти везде `additionalProperties: false`): неизвестные ключи отклоняются.
Обязательны: `image.repository`, `image.tag`, `existingSecret`, `database.host/port/name/user` (`host` не пустой на
момент рендера, если не включён `postgresql.enabled`; тогда он должен быть пустым) и источник библиотеки.

| Ключ | По умолчанию | Описание |
|------|--------------|----------|
| `image.repository` | `ghcr.io/meffulka/sopds` | репозиторий образа |
| `image.tag` | `""` | **обязателен**, без `latest` |
| `image.pullPolicy` | `IfNotPresent` | `Always`, `IfNotPresent` или `Never` |
| `imagePullSecrets` | `[]` | список `{name: ...}` |
| `existingSecret` | `""` | **обязателен**, имя Secret (ключи выше) |
| `database.host` | `""` | **обязателен** для внешней БД; пустой при `postgresql.enabled` |
| `database.port` | `5432` | число или строка |
| `database.name` / `database.user` | `sopds` / `sopds` | |
| `timezone` | `Etc/UTC` | становится `TIME_ZONE`; влияет на расписание скана |
| `admin.username` | `admin` | становится `SOPDS_SU_NAME` init-задачи |
| `library.mountPath` | `/library` | путь монтирования и `SOPDS_ROOT_LIB` |
| `library.hostPath` | `/storage/books` | взаимоисключающе с `existingClaim` |
| `library.existingClaim` | `""` | |
| `nodeSelector`, `tolerations`, `affinity` | пусто | применяются ко всем подам |
| `podSecurityContext` | `runAsNonRoot`, uid/gid 1000, seccomp `RuntimeDefault` | |
| `containerSecurityContext` | без повышения привилегий, read-only корневая ФС, drop `ALL` | `/tmp` и `/sopds/tmp` — emptyDir |
| `extraEnv` | `[]` | дополнительные env контейнеров (список `name`/`value` или `valueFrom`), добавляются всем компонентам |
| `web.replicas` | `1` | |
| `web.port` | `8001` | порт контейнера и Service; держите в согласии с bind в `command` |
| `web.command` | gunicorn, `gthread`, 2 воркера x 4 потока, timeout 120 | список строк (command контейнера) |
| `web.resources` | req `100m` / `256Mi`, limit памяти `1Gi` | |
| `web.startupProbe` / `livenessProbe` / `readinessProbe` | см. ниже | только `periodSeconds`, `timeoutSeconds`, `failureThreshold` |
| `scanner.resources` | req `100m` / `256Mi`, limit `1Gi` | |
| `telebot.enabled` | `true` | |
| `telebot.resources` | req `50m` / `128Mi`, limit `256Mi` | |
| `init.backoffLimit` / `init.activeDeadlineSeconds` | `2` / `1800` | дедлайн должен покрывать самую долгую миграцию |
| `init.resources` | req `100m` / `256Mi`, limit `1Gi` | |
| `init.waitForDatabase.enabled` / `timeoutSeconds` | `true` / `300` | init-контейнер ждёт, пока БД примет логин |
| `postgresql.enabled` | `false` | встроенный PostgreSQL (вариант A) |
| `postgresql.image.repository` / `tag` / `pullPolicy` | `docker.io/library/postgres` / `18.7-bookworm` / `IfNotPresent` | тег зафиксирован; можно заменить на зеркало |
| `postgresql.initdbArgs` | `--encoding=UTF8 --lc-collate=C --lc-ctype=C.UTF-8` | только при первой инициализации |
| `postgresql.persistence.size` / `storageClass` / `existingClaim` | `10Gi` / `""` / `""` | |
| `postgresql.resources` | req `100m` / `256Mi`, limit memory `1Gi` | |
| `postgresql.podSecurityContext` / `containerSecurityContext` | uid/gid/fsGroup 999, корневая ФС только для чтения, drop `ALL` | |
| `postgresql.nodeSelector` / `tolerations` / `affinity` | пусто | |
| `clearsessions.schedule` | `17 3 * * *` | cron, во времени контроллера |
| `clearsessions.resources` | req `50m` / `128Mi`, limit `256Mi` | |
| `ingress.enabled` | `true` | требует `ingress.host` |
| `ingress.className` | `traefik` | |
| `ingress.host` | `""` | если задан, то также становится `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS=https://<host>`, `SOPDS_SITE_URL=https://<host>` и заголовком `Host` проб |
| `ingress.tlsSecretName` | `sopds-tls` | пустое значение убирает секцию `tls` |
| `ingress.certManagerIssuer` | `""` | добавляет `cert-manager.io/cluster-issuer` |
| `ingress.httpsRedirectMiddleware` | `""` | добавляет аннотацию Traefik `router.middlewares`, например `default-https-redirect@kubernetescrd` |
| `ingress.annotations` | `{}` | дополнительные аннотации |

Масштабирование: масштабируется только Deployment `web`; сканер и бот всегда один под со стратегией
`Recreate`, поэтому при выкладке они ненадолго останавливаются, но никогда не работают в двух экземплярах.

**Пробы.** У web есть startup-проба (`/healthz`, период 5 с, 36 неудач, то есть до 3 минут), liveness
(`/healthz`, 20 с) и readiness (`/readyz`, 10 с, проверяет БД). Пробы обходят `ALLOWED_HOSTS` и
авторизацию. У сканера и бота проб нет.

**Env, которые задаёт чарт:** `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`, `SECRET_KEY`, `TIME_ZONE`,
`TMPDIR` (`/sopds/tmp`), `SOPDS_TEMP_DIR` (`/sopds/tmp/sopds`), `SOPDS_ROOT_LIB`, `PYTHONDONTWRITEBYTECODE`, плюс
производные от `ingress.host` выше. Конвертер (`SOPDS_FB2_CONVERTER`, `SOPDS_FB2_CONVERTER_CONFIG`; fbc из fb2cng) приходит из образа.
Всё остальное из [таблицы README](../../README.ru.md#конфигурация) кладите в `extraEnv`. Настройки времени
выполнения, например расписание скана, не являются values чарта: меняйте их в `/admin/` или командой
`kubectl -n sopds exec deploy/sopds-scanner -- python manage.py sopds_util setconf SOPDS_SCAN_SHED_DAY '*'`
(расписание по умолчанию: раз в месяц, 10-го в 03:00; `SOPDS_SCAN_START_DIRECTLY True` запускает скан в течение 10 минут).

## Обновление и откат

```bash
helm upgrade sopds deploy/helm/sopds -n sopds -f my-values.yaml --set image.tag=sha-4567def --wait --timeout 10m
```

Хук `pre-upgrade` выполняет `sopds_init` (миграции) новым образом, **пока старые поды ещё обслуживают
запросы**, поэтому релиз с разрушающей миграцией требует окна обслуживания. Сначала бэкап:

```bash
kubectl -n databases exec <db-pod> -- pg_dump -Fc -U sopds -f /tmp/sopds.dump sopds
```

(или бэкап средствами CNPG). `helm rollback sopds <revision> -n sopds` вернёт прежние workload'ы и образ, но
**не схему БД**: миграции только вперёд, поэтому после релиза с миграциями восстановите ещё и дамп, снятый
перед обновлением (затем `ANALYZE`).

## Миграция со старого однопода

Старый релиз — один StatefulSet со встроенным PostgreSQL. Полная процедура, окно простоя, тайминги и план
отката описаны в [docs/runbooks/cutover.md](../runbooks/cutover.md). Коротко:

1. Подготовьте целевую БД с правильным ctype и `pg_trgm` (см. [База данных](#база-данных)) и создайте Secret.
2. Снимите счётчики (`count(*)` книг и авторов) и `pg_dump -Fc` старой базы, затем остановите старый под.
3. Восстановите в новую БД, выполните `ANALYZE`, сверьте счётчики.
4. `helm uninstall` старого релиза и `helm install` нового чарта; init-хук домигрирует старую схему.
5. Smoke: вход, поиск `елка` и `ёлка` (одинаковый результат), OPDS, скачивание с конвертацией, ручной скан, бот.

Уроки реального переезда:

- **Не** стримьте `pg_dump` через `kubectl exec ... > file`: поток обрезался без ошибки, и после restore не
  оказалось индексов и первичных ключей. Снимайте дамп в файл **внутри пода** (`pg_dump -Fc -f /tmp/sopds.dump`),
  проверяйте его `pg_restore --list` и `sha256sum` там же, затем `kubectl cp --retries=10` и сверяйте сумму
  локально. Восстанавливайте из файла во временном поде с образом `postgres` целевой мажорной версии, пароль
  берите через `secretKeyRef`, а не из командной строки.
- Ctype должен быть `C.UTF-8`, а не `C` (см. [База данных](#база-данных)); неверную базу пришлось пересоздавать,
  это стоило нескольких минут лишнего простоя.
- После `pg_restore` выполняйте `ANALYZE`.
- Пароль администратора переезжает с дампом; `sopds_init` существующего пользователя не трогает.
- Используйте образы с фильтром редактирования логов (на старых образах httpx писал URL Telegram с токеном бота).

## Диагностика

| Симптом | Что проверить |
|---------|---------------|
| `helm install` падает с `image.tag is required` / `existingSecret is required` / `library: set either ...` | values, см. таблицу выше |
| под `sopds-init` в `CreateContainerConfigError` | нет Secret или одного из его ключей (`SECRET_KEY`, `DB_PASS`, `SOPDS_SU_PASS`) |
| init падает на `CREATE EXTENSION` или создании индексов | роль не владелец базы или `pg_trgm` недоступен; объявите расширение на базе |
| web не готов | `kubectl -n sopds logs deploy/sopds-web`; `/readyz` падает, когда БД недоступна |
| web отвечает `400 Bad Request` на хост ingress | `ingress.host` пуст или не совпадает с запрошенным хостом (`ALLOWED_HOSTS`) |
| Библиотека пуста, сканер не находит книги | права uid 1000 на hostPath/PVC, не тот узел (`nodeSelector`), `library.mountPath` |
| Бот пишет `409 Conflict` | с тем же токеном опрашивает второй процесс; оставьте один под и остановите остальных ботов |
| Поиск занимает секунды | ctype базы `C` или таблицы не анализировались: см. [База данных](#база-данных) |
