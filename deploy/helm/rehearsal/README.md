# Репетиция чарта в kind (без настоящего образа)

Стаб-образ эмулирует контракт приложения: `gunicorn` (отвечает `/healthz`, `/readyz`, проверяет
Host против `ALLOWED_HOSTS`) и `manage.py` (`sopds_init`, `sopds_scanner start`,
`sopds_telebot start`, `clearsessions`; проверяет read-only библиотеку). Настоящий smoke
(поиск, скачивание fb2/zip/epub, скан, бот) возможен только с реальным образом.

Только throwaway-кластер, свой kubeconfig, никаких существующих контекстов:

```bash
KC=$(mktemp -d)/kc
kind create cluster --name sopds-helm-test --kubeconfig "$KC" --wait 120s
docker build -t sopds-stub:t1 deploy/helm/rehearsal
kind load docker-image sopds-stub:t1 --name sopds-helm-test
docker exec sopds-helm-test-control-plane sh -c 'mkdir -p /storage/books && echo x > /storage/books/test.fb2 && chmod -R a+rX /storage'

K="kubectl --kubeconfig $KC --context kind-sopds-helm-test"
H="helm --kubeconfig $KC --kube-context kind-sopds-helm-test"
$K create namespace sopds
$K -n sopds create secret generic sopds-secrets --from-literal=SECRET_KEY=x --from-literal=DB_PASS=x \
  --from-literal=SOPDS_SU_PASS=x --from-literal=TELEGRAM_BOT_TOKEN=x
$H install sopds deploy/helm/sopds -n sopds -f deploy/helm/values-k3s.yaml \
  -f deploy/helm/rehearsal/values.yaml --set image.tag=t1 --wait --timeout 3m
# upgrade: тот же образ под тегом t2 (docker tag + kind load), затем helm upgrade --set image.tag=t2
# падение init: --set 'extraEnv[0].name=STUB_FAIL_INIT' --set-string 'extraEnv[0].value=1'

kind delete cluster --name sopds-helm-test --kubeconfig "$KC"
```
