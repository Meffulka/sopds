# Cutover: SOPDS с монолитного StatefulSet на Helm-чарт

Change: `openspec/changes/helm-deploy-split-components`, секция 4. Выполняется только по явному «го» владельца.
Каждая команда против кластера требует подтверждения владельца в момент выполнения; контекст ВСЕГДА `k3s`
(`kubectl --context k3s`, `helm --kube-context k3s`), контекст по умолчанию - рабочий кластер.

Текущее состояние: Helm-релиз `sopds` (chart 0.1.0) в namespace `sopds`, StatefulSet `sopds-0` с
образом `ichbinkirgiz/sopds:latest`, embedded PostgreSQL 14 (данные на hostPath `/storage/books/sopds`),
NodePort Service и Ingress `sopds.puzihome.duckdns.org`.

Целевое состояние: релиз `sopds` из `deploy/helm/sopds`, образ `ghcr.io/meffulka/sopds:<sha>`,
БД `sopds` в CNPG-кластере `pg-home` (namespace `home-database`, PG 18).

Переменные для примеров:

```bash
export CTX=k3s NS=sopds
export BK=~/sopds-cutover/$(date +%Y%m%d)   # вне git: здесь будут дампы и бэкапы
mkdir -p "$BK" && chmod 700 "$BK"
```

## 0. Предусловия (go/no-go, ничего не меняют)

| Проверка | Команда | Ожидание |
|---|---|---|
| Образ собран и проверен (modernize-runtime, CI зелёный) | `docker manifest inspect ghcr.io/meffulka/sopds:<sha>` | есть amd64 (и arm64) |
| Миграции отрепетированы на копии дампа (задача 4.1) | запись времени в этом файле, раздел «Тайминги» | есть |
| `pg-home` готов, БД `sopds` пустая, роль `sopds` есть | `kubectl --context $CTX -n home-database get cluster pg-home` | `Cluster in healthy state` |
| Pull-secret для GHCR | `kubectl --context $CTX -n $NS get secret ghcr-pull` | существует (если нет, скопировать из `tgbot`) |
| Чарт зелёный | `deploy/helm/check.sh` | exit 0 |
| Smoke-скрипт кластера | `runbooks/smoke.sh` в homelab-k3s | OK до начала |
| Окно согласовано | - | да |

## 1. Подготовка (до окна, сервис работает)

1. Бэкап манифеста старого релиза и истории (для отката):

   ```bash
   helm --kube-context $CTX get manifest sopds -n $NS > "$BK/sopds-old.yaml"
   helm --kube-context $CTX get values sopds -n $NS -o yaml > "$BK/sopds-old-values.yaml"   # содержит пароль БД, не коммитить
   ```

2. Бэкап TLS-секрета (чтобы не ждать перевыпуск сертификата):

   ```bash
   kubectl --context $CTX -n $NS get secret sopds-tls -o yaml > "$BK/sopds-tls.yaml"
   ```

3. Secret `sopds-secrets` (ключи `SECRET_KEY`, `DB_PASS`, `SOPDS_SU_PASS`, `TELEGRAM_BOT_TOKEN`). Значения берутся из
   менеджера секретов/Vault, не из shell-истории и не из git. `DB_PASS` - пароль роли `sopds` в `pg-home`.
   Токен бота - действующий токен (старый под можно оставить как источник).

   ```bash
   kubectl --context $CTX -n $NS create secret generic sopds-secrets \
     --from-literal=SECRET_KEY="$(openssl rand -base64 48)" \
     --from-file=DB_PASS=/dev/stdin   # вставить пароль, Ctrl-D; аналогично SOPDS_SU_PASS и TELEGRAM_BOT_TOKEN
   ```

   Допустимо создать через `kubectl create secret ... --from-env-file=<файл вне git>` и сразу удалить файл.
   Откат шага: `kubectl delete secret sopds-secrets`.

4. Сухой прогон чарта (клиентский, без изменений в кластере):

   ```bash
   helm template sopds deploy/helm/sopds -n $NS -f deploy/helm/values-k3s.yaml --set image.tag=<sha> | kubeconform -strict -
   ```

Время: 10-15 мин.

## 2. Окно: счётчики, дамп, остановка

Начало окна фиксируется временем в чате. Embedded PG живёт внутри `sopds-0`, поэтому дамп снимается ДО остановки пода,
а запись в приложение прекращается сразу после дампа (иначе новые данные потеряются).

1. Контрольные счётчики (записать, понадобятся для сверки после restore):

   ```bash
   kubectl --context $CTX -n $NS exec sopds-0 -- psql -U sopds -d sopds -Atc \
     "select 'books', count(*) from opds_catalog_book union all select 'authors', count(*) from opds_catalog_author" | tee "$BK/counts-old.txt"
   ```

2. Дамп (~1-5 мин, оценка, замерить в 4.1):

   Не стримить дамп через `kubectl exec ... > file`: поток обрезается без ошибки (см. «Уроки»).

   ```bash
   kubectl --context $CTX -n $NS exec sopds-0 -- su postgres -c \
     "pg_dump -Fc -f /tmp/sopds.dump sopds && pg_restore --list /tmp/sopds.dump | grep -c 'FK CONSTRAINT' && sha256sum /tmp/sopds.dump" \
     | tee "$BK/dump-pod.txt"
   kubectl --context $CTX -n $NS cp --retries=10 sopds-0:/tmp/sopds.dump "$BK/sopds.dump"
   shasum -a 256 "$BK/sopds.dump"                  # должен совпасть с последней строкой dump-pod.txt
   ```

3. Остановка старого сервиса (начало простоя):

   ```bash
   kubectl --context $CTX -n $NS scale sts sopds --replicas=0
   ```

   Откат шага: `kubectl --context $CTX -n $NS scale sts sopds --replicas=1` (дамп при этом считать устаревшим).

## 3. Восстановление в pg-home

Клиент `pg_restore` должен быть версии не ниже 18. Восстанавливать из файла внутри временного пода `postgres:18`
в `home-database`; пароль подставляется через `secretKeyRef`, не через командную строку. Целевая БД должна быть
создана с `LC_CTYPE 'C.UTF-8'` (проверка: `select show_trgm('ёлка')` не пустой), иначе поиск по кириллице не использует индекс.

```bash
cat <<'YAML' | kubectl --context $CTX apply -f -
apiVersion: v1
kind: Pod
metadata: {name: sopds-restore, namespace: home-database}
spec:
  restartPolicy: Never
  containers:
  - name: pg
    image: postgres:18
    command: ["sleep", "7200"]
    env:
    - {name: PGHOST, value: pg-home-rw}
    - {name: PGUSER, value: sopds}
    - {name: PGDATABASE, value: sopds}
    - name: PGPASSWORD
      valueFrom: {secretKeyRef: {name: sopds-db-credentials, key: password}}
YAML
kubectl --context $CTX -n home-database wait --for=condition=Ready pod/sopds-restore --timeout=300s
kubectl --context $CTX -n home-database cp --retries=10 "$BK/sopds.dump" sopds-restore:/tmp/sopds.dump
kubectl --context $CTX -n home-database exec sopds-restore -- sha256sum /tmp/sopds.dump   # сверить
kubectl --context $CTX -n home-database exec sopds-restore -- sh -c \
  'pg_restore --no-owner --role=sopds -d sopds -j4 /tmp/sopds.dump; psql -c ANALYZE'
kubectl --context $CTX -n home-database delete pod sopds-restore
```

Проверка: счётчики в `pg-home` (`select count(*) from opds_catalog_book;`) совпадают с `$BK/counts-old.txt` (шаг 2.1);
старая БД после `scale 0` недоступна, поэтому сверка идёт по сохранённому файлу.

Время: 2-10 мин. Откат: пересоздать пустую БД (`drop database sopds; create database sopds owner sopds;`), повторить.

## 4. Замена релиза

```bash
helm --kube-context $CTX uninstall sopds -n $NS
helm --kube-context $CTX install sopds deploy/helm/sopds -n $NS \
  -f deploy/helm/values-k3s.yaml --set image.tag=<sha> --wait --timeout 10m
```

Что происходит: pre-install Job `sopds-init` выполняет `sopds_init` (Django-миграции 2.1 до 5.2, constance, справочники) на
восстановленных данных, затем стартуют web, scanner, telebot. `--wait` ждёт готовности. Если init упал, install
завершается ошибкой и подов нет: смотреть `kubectl -n $NS logs job/sopds-init`.

Замечания:
- `helm uninstall` не удаляет Job-хуки: при повторной установке `sopds-init` пересоздаётся (`before-hook-creation`).
- TLS-секрет `sopds-tls` управляется cert-manager и переживает uninstall; если исчез, восстановить из `$BK/sopds-tls.yaml`.
- Бот: после переезда старый под не должен быть запущен (два бота дают 409 Conflict). Он остановлен шагом 2.3.

Время: 3-10 мин (определяется временем миграций, замерить в 4.1).

## 5. Smoke

1. `kubectl --context $CTX -n $NS get pods` - web/scanner/telebot `Running`, init `Completed`.
2. `curl -sI http://sopds.puzihome.duckdns.org/opds/` - редирект 301/308 на https; `curl -sIL` по нему - 200/401 (Basic Auth по настройкам).
3. Веб: логин, главная, поиск «елка» и «ёлка» дают один результат.
4. OPDS-клиент: открыть каталог, листание.
5. Скачивание: fb2, zip, epub/kepub/azw3 (конвертация fbc пишет в `TMPDIR=/sopds/tmp`).
6. Ручной скан из админки; в логе `kubectl logs deploy/sopds-scanner`.
7. Бот: ответ на команду.
8. `runbooks/smoke.sh` homelab-k3s.

Время: 10-15 мин. Конец окна - после успешного smoke. Общий простой: ~30-60 мин.

## 6. Откат

Условие: smoke не прошёл и быстро не чинится. Данные embedded PG на hostPath не тронуты.

```bash
helm --kube-context $CTX uninstall sopds -n $NS
kubectl --context $CTX -n $NS apply -f "$BK/sopds-old.yaml"
kubectl --context $CTX -n $NS scale sts sopds --replicas=1
kubectl --context $CTX -n $NS rollout status sts/sopds --timeout=10m
```

Если `sopds-tls` пропал: `kubectl apply -f "$BK/sopds-tls.yaml"`. После отката старый сервис работает на прежних данных (изменения
между дампом и откатом отсутствуют, запись была остановлена). Время: 5-10 мин. Отчёт об инциденте - в beads.

## 7. Через 2 недели

После подтверждения, что всё работает: удалить данные embedded PG `/storage/books/sopds` на `nuc`
(`ssh nuc`, проверить путь и размер перед `rm -rf`), удалить `$BK` вместе с дампами и `sopds-old-values.yaml`
(там пароль БД). Удалить Job `sopds-init` и секрет `sopds-secrets` не нужно (используются).

## Тайминги (репетиция 2026-11-28, переезд 2026-11-29)

Данные: 1 144 860 книг, 324 916 авторов, БД 5,1 ГБ, дамп `-Fc` 253 МБ.

| Шаг | Оценка | Репетиция (локально, PG 18) | Факт (k3s) |
|---|---|---|---|
| 1 Подготовка | 10-15 мин (вне окна) | - | ~15 мин |
| 2 pg_dump в файл в поде | 1-5 мин | - | 2 мин 16 с |
| 2 `kubectl cp` дампа наружу | - | - | 4 мин (1 докачка) |
| 3 cp в под + pg_restore | 2-10 мин | 30 с | 27 с + 4 мин 2 с |
| 4 init (миграции) + rollout | 3-10 мин | init 17 с | 2 мин 35 с |
| 5 smoke | 10-15 мин | 4 с | ~8 мин |
| Пересоздание БД с `C.UTF-8` (см. ниже) | - | - | 6 мин 34 с простоя |
| Всего простой | 30-60 мин | - | ~16 мин + ~6,5 мин |

## Уроки переезда (обязательно при повторе)

1. **Не стримить `pg_dump` через `kubectl exec ... > file`.** Поток обрезался без ошибки (репетиция:
   `pg_restore: could not read from input file: end of file`, без индексов и PK). Делать так:
   `pg_dump -Fc -f /tmp/sopds.dump` внутри пода → `pg_restore --list` и `sha256sum` в поде →
   `kubectl cp --retries=10` → сверить sha256 локально. Восстанавливать из файла внутри временного
   пода `postgres:18`, пароль через `secretKeyRef`, не через командную строку.
2. **ctype БД должен быть `C.UTF-8`, не `C`.** При `lc_ctype=C` `pg_trgm` не строит триграммы по
   кириллице (`show_trgm('ЕЛКА') = {}`), индекс `book_search_title_trgm` не фильтрует, поиск ~12 с вместо
   ~20 мс. Создавать: `CREATE DATABASE sopds OWNER sopds TEMPLATE template0 ENCODING 'UTF8'
   LC_COLLATE 'C' LC_CTYPE 'C.UTF-8'` (в CNPG Database CR: `template: template0`, `localeCType: C.UTF-8`).
   Проверка до окна: `select show_trgm('ёлка')` в целевой БД не пустой.
3. **После `pg_restore` запускать `ANALYZE`.**
4. **Логи бота.** httpx на INFO пишет URL Telegram API с токеном; исправлено в `sopds/logging_filters.py`
   (PR #4). Образы до `sha-38b2360` светят токен в логах.
5. **Пароль админа.** `SOPDS_SU_PASS` старого пода не совпадал с паролем в БД (менялся через админку);
   `sopds_init` существующего пользователя не трогает, пароли переезжают с дампом как есть.

## Известные допущения

- Контракт приложения (имена env, команды) взят из `openspec/changes/modernize-runtime/design.md`; при расхождении поправить
  `deploy/helm/sopds/templates/_helpers.tpl` и тесты.
- `TIME_ZONE` по умолчанию `Etc/UTC`; если старый под использовал другую зону (расписание скана), задать `timezone` в `values-k3s.yaml`.
- Владелец файлов в `/storage/books` должен позволять чтение uid 1000 (hostPath не поддерживает `fsGroup`).
