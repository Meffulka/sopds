#!/usr/bin/env bash
# Проверки чарта: lint -> template | kubeconform -strict -> helm unittest.
# Запускается локально и из .github/workflows/helm.yml. Кластер не нужен.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CHART="$HERE/sopds"
K8S_VERSION="${K8S_VERSION:-1.31.0}"

# values-k3s.yaml не содержит image.tag (его задаёт релиз) — подставляем заглушку.
K3S_ARGS=(-f "$HERE/values-k3s.yaml" --set image.tag=0000000)
CI_ARGS=(-f "$CHART/ci/test-values.yaml")
PG_ARGS=(-f "$CHART/ci/bundled-postgresql-values.yaml")

echo "== helm lint =="
helm lint "$CHART" --strict "${CI_ARGS[@]}"
helm lint "$CHART" --strict "${K3S_ARGS[@]}"
helm lint "$CHART" --strict "${PG_ARGS[@]}"

echo "== helm template | kubeconform -strict =="
helm template sopds "$CHART" -n sopds "${CI_ARGS[@]}" \
  | kubeconform -strict -summary -kubernetes-version "$K8S_VERSION" -
helm template sopds "$CHART" -n sopds "${K3S_ARGS[@]}" \
  | kubeconform -strict -summary -kubernetes-version "$K8S_VERSION" -
helm template sopds "$CHART" -n sopds "${PG_ARGS[@]}" \
  | kubeconform -strict -summary -kubernetes-version "$K8S_VERSION" -

echo "== bundled postgresql and database.host are mutually exclusive =="
if helm template sopds "$CHART" -n sopds "${PG_ARGS[@]}" --set database.host=pg.example >/dev/null 2>&1; then
  echo "postgresql.enabled with database.host must fail" >&2
  exit 1
fi

echo "== helm unittest =="
helm unittest "$CHART"

echo "== rendered output has no Secret objects =="
if { helm template sopds "$CHART" -n sopds "${CI_ARGS[@]}" "${K3S_ARGS[@]}";
     helm template sopds "$CHART" -n sopds "${PG_ARGS[@]}"; } | grep -E '^kind: Secret$'; then
  echo "chart must not render Secret objects" >&2
  exit 1
fi
echo ok
