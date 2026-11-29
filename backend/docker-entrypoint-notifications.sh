#!/bin/bash
set -e

HOUR="${NOTIFICATIONS_HOUR:-9}"
MINUTE="${NOTIFICATIONS_MINUTE:-0}"
HOUR=$((10#$HOUR))
MINUTE=$((10#$MINUTE))

EXPORT_ENABLED="${EMERGENCY_EXPORT_ENABLED:-true}"
RAW_EXPORT_HOURS="${EMERGENCY_EXPORT_HOURS:-${EMERGENCY_EXPORT_HOUR:-2,12,18}}"
EXPORT_MINUTE="${EMERGENCY_EXPORT_MINUTE:-0}"
EXPORT_MINUTE=$((10#$EXPORT_MINUTE))

EXPORT_HOURS_LIST=()
EXPORT_SCHEDULE_DISPLAY=""
IFS=',' read -ra _raw_hours <<< "${RAW_EXPORT_HOURS// /}"
for _h in "${_raw_hours[@]}"; do
  [ -z "$_h" ] && continue
  _h_num=$((10#$_h))
  EXPORT_HOURS_LIST+=("$_h_num")
  _slot_fmt="$(printf '%02d:%02d' "$_h_num" "$EXPORT_MINUTE")"
  if [ -n "$EXPORT_SCHEDULE_DISPLAY" ]; then
    EXPORT_SCHEDULE_DISPLAY="${EXPORT_SCHEDULE_DISPLAY}, ${_slot_fmt}"
  else
    EXPORT_SCHEDULE_DISPLAY="${_slot_fmt}"
  fi
done

echo "Notification scheduler started (Europe/Warsaw ${HOUR}:$(printf '%02d' "$MINUTE"))"
if [ "$EXPORT_ENABLED" = "true" ]; then
  echo "Emergency .xlsx export scheduled (Europe/Warsaw ${EXPORT_SCHEDULE_DISPLAY})"
fi

last_run_date=""
last_export_slot=""

while true; do
  current_hour=$(TZ=Europe/Warsaw date +%H)
  current_minute=$(TZ=Europe/Warsaw date +%M)
  current_date=$(TZ=Europe/Warsaw date +%Y-%m-%d)
  current_hour=$((10#$current_hour))
  current_minute=$((10#$current_minute))

  if [ "$current_hour" -eq "$HOUR" ] && [ "$current_minute" -eq "$MINUTE" ] && [ "$last_run_date" != "$current_date" ]; then
    ok=1
    echo "Running send_invitation_expiry_reminders..."
    if ! python manage.py send_invitation_expiry_reminders; then
      echo "WARNING: send_invitation_expiry_reminders failed; will retry while still in the scheduled minute" >&2
      ok=0
    fi
    echo "Running auto_reject_missing_fire_certs..."
    if ! python manage.py auto_reject_missing_fire_certs; then
      echo "WARNING: auto_reject_missing_fire_certs failed; will retry while still in the scheduled minute" >&2
      ok=0
    fi
    if [ "$ok" -eq 1 ]; then
      last_run_date="$current_date"
    fi
  fi

  if [ "$EXPORT_ENABLED" = "true" ] && [ "$current_minute" -eq "$EXPORT_MINUTE" ]; then
    current_slot="${current_date}_${current_hour}:${current_minute}"
    if [ "$last_export_slot" != "$current_slot" ]; then
      should_export=0
      for _h in "${EXPORT_HOURS_LIST[@]}"; do
        if [ "$current_hour" -eq "$_h" ]; then
          should_export=1
          break
        fi
      done
      if [ "$should_export" -eq 1 ]; then
        last_export_slot="$current_slot"
        echo "Running export_emergency_xlsx..."
        if ! python manage.py export_emergency_xlsx; then
          echo "WARNING: export_emergency_xlsx failed (email alert sent if configured)" >&2
        fi
      fi
    fi
  fi

  sleep 20
done
