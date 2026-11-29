{{- define "sopds.fullname" -}}
{{- if contains .Chart.Name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "sopds.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{/* Labels of a component. Call: include "sopds.labels" (dict "ctx" . "component" "web") */}}
{{- define "sopds.labels" -}}
{{ include "sopds.selectorLabels" .ctx }}
app.kubernetes.io/component: {{ .component }}
app.kubernetes.io/managed-by: {{ .ctx.Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .ctx.Chart.Name .ctx.Chart.Version | replace "+" "_" }}
{{- end -}}

{{- define "sopds.componentSelector" -}}
{{ include "sopds.selectorLabels" .ctx }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "sopds.image" -}}
{{- printf "%s:%s" .Values.image.repository (required "image.tag is required (no floating latest)" .Values.image.tag) -}}
{{- end -}}

{{- define "sopds.secretName" -}}
{{- required "existingSecret is required (chart never generates secrets)" .Values.existingSecret -}}
{{- end -}}

{{- define "sopds.secretEnv" -}}
- name: {{ .name }}
  valueFrom:
    secretKeyRef:
      name: {{ include "sopds.secretName" .ctx }}
      key: {{ .name }}
{{- end -}}

{{/* Common env of every component. Secrets only via secretKeyRef. */}}
{{- define "sopds.env" -}}
- name: DB_HOST
  value: {{ include "sopds.dbHost" . | quote }}
- name: DB_PORT
  value: {{ .Values.database.port | toString | quote }}
- name: DB_NAME
  value: {{ .Values.database.name | quote }}
- name: DB_USER
  value: {{ .Values.database.user | quote }}
{{ include "sopds.secretEnv" (dict "ctx" . "name" "DB_PASS") }}
{{ include "sopds.secretEnv" (dict "ctx" . "name" "SECRET_KEY") }}
- name: TIME_ZONE
  value: {{ .Values.timezone | quote }}
{{- if .Values.ingress.host }}
- name: ALLOWED_HOSTS
  value: {{ .Values.ingress.host | quote }}
- name: CSRF_TRUSTED_ORIGINS
  value: {{ printf "https://%s" .Values.ingress.host | quote }}
- name: SOPDS_SITE_URL
  value: {{ printf "https://%s" .Values.ingress.host | quote }}
{{- end }}
- name: TMPDIR
  value: /sopds/tmp
- name: SOPDS_TEMP_DIR
  value: /sopds/tmp/sopds
- name: SOPDS_ROOT_LIB
  value: {{ .Values.library.mountPath | quote }}
- name: PYTHONDONTWRITEBYTECODE
  value: "1"
{{- with .Values.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "sopds.volumeMounts" -}}
- name: library
  mountPath: {{ .Values.library.mountPath }}
  readOnly: true
- name: tmp
  mountPath: /tmp
- name: sopds-tmp
  mountPath: /sopds/tmp
{{- end -}}

{{/* Library: hostPath OR existingClaim, always read-only. */}}
{{- define "sopds.volumes" -}}
{{- if and .Values.library.hostPath .Values.library.existingClaim -}}
{{- fail "library.hostPath and library.existingClaim are mutually exclusive" -}}
{{- end -}}
{{- if not (or .Values.library.hostPath .Values.library.existingClaim) -}}
{{- fail "library: set either library.hostPath or library.existingClaim" -}}
{{- end -}}
- name: library
{{- if .Values.library.existingClaim }}
  persistentVolumeClaim:
    claimName: {{ .Values.library.existingClaim }}
    readOnly: true
{{- else }}
  hostPath:
    path: {{ .Values.library.hostPath }}
    type: Directory
{{- end }}
- name: tmp
  emptyDir: {}
- name: sopds-tmp
  emptyDir: {}
{{- end -}}

{{/* Shared pod spec part (everything except containers). */}}
{{- define "sopds.podCommon" -}}
{{- with .Values.imagePullSecrets }}
imagePullSecrets:
{{- toYaml . | nindent 2 }}
{{- end }}
securityContext:
{{- toYaml .Values.podSecurityContext | nindent 2 }}
{{- with .Values.nodeSelector }}
nodeSelector:
{{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.tolerations }}
tolerations:
{{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.affinity }}
affinity:
{{- toYaml . | nindent 2 }}
{{- end }}
volumes:
{{- include "sopds.volumes" . | nindent 2 }}
{{- end -}}

{{- define "sopds.postgresql.fullname" -}}
{{- printf "%s-postgresql" (include "sopds.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* DB host: the bundled PostgreSQL Service when postgresql.enabled, else database.host. */}}
{{- define "sopds.dbHost" -}}
{{- if .Values.postgresql.enabled -}}
{{- if .Values.database.host -}}
{{- fail "postgresql.enabled=true and database.host are mutually exclusive: clear database.host to use the bundled PostgreSQL" -}}
{{- end -}}
{{- include "sopds.postgresql.fullname" . -}}
{{- else -}}
{{- required "database.host is required (or set postgresql.enabled=true for the bundled PostgreSQL)" .Values.database.host -}}
{{- end -}}
{{- end -}}
