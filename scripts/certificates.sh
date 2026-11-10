#!/usr/bin/env bash
# Certificados web: make certificados (estado), make certificados-on, make certificados-off.
# El interruptor es CAMPUS_CERTIFICATES_ENABLED (config de Tutor); ver tutor-plugins/campuscertificates.py.
source "$(dirname "$0")/common.sh"
cd "$ROOT"

# En qa y prod los workers también leen los ajustes.
services=(lms cms)
[ "$MODE" = local ] && services+=(lms-worker cms-worker)

show_status() {
  echo "Interruptor CAMPUS_CERTIFICATES_ENABLED = $("$TUTOR" config printvalue CAMPUS_CERTIFICATES_ENABLED)"
  "$TUTOR" "$MODE" exec -T lms ./manage.py lms campus_certificates --status 2>/dev/null
  echo -n "Studio FEATURES (HTML_VIEW, CUSTOM_TEMPLATES) = "
  "$TUTOR" "$MODE" exec -T cms ./manage.py cms shell -c \
    'from django.conf import settings as s; print(s.FEATURES.get("CERTIFICATES_HTML_VIEW"), s.FEATURES.get("CUSTOM_CERTIFICATE_TEMPLATES_ENABLED"))' 2>/dev/null | tail -1
}

set_enabled() {
  local enabled="$1" accent_color
  "$TUTOR" config save --set "CAMPUS_CERTIFICATES_ENABLED=$enabled"
  "$TUTOR" "$MODE" restart "${services[@]}"
  accent_color="$("$TUTOR" config printvalue INDIGO_PRIMARY_COLOR)"
  if [ "$enabled" = true ]; then
    "$TUTOR" "$MODE" exec -T lms ./manage.py lms campus_certificates --accent-color "$accent_color" 2>/dev/null
  else
    "$TUTOR" "$MODE" exec -T lms ./manage.py lms campus_certificates --disable 2>/dev/null
  fi
  echo
  show_status
}

case "${1:-status}" in
  status) show_status ;;
  on) set_enabled true ;;
  off) set_enabled false ;;
  *) echo "Uso: scripts/certificates.sh [status|on|off]" >&2; exit 1 ;;
esac
