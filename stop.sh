#!/usr/bin/env bash
# Detiene los servicios Python del sistema ejecutor de lotes.

set -u

PID_FILE="${PID_FILE:-/tmp/.lotes_pids}"
PYTHON="${PYTHON:-python3}"

PIPE_GF_REQ="${PIPE_GF_REQ:-/tmp/pipe_gesfich_req}"
PIPE_GF_RES="${PIPE_GF_RES:-/tmp/pipe_gesfich_res}"
PIPE_GP_REQ="${PIPE_GP_REQ:-/tmp/pipe_gesprog_req}"
PIPE_GP_RES="${PIPE_GP_RES:-/tmp/pipe_gesprog_res}"
PIPE_EJ_REQ="${PIPE_EJ_REQ:-/tmp/pipe_ejecutor_req}"
PIPE_EJ_RES="${PIPE_EJ_RES:-/tmp/pipe_ejecutor_res}"
PIPE_CLI_REQ="${PIPE_CLI_REQ:-/tmp/pipe_ctrllt_req}"
PIPE_CLI_RES="${PIPE_CLI_RES:-/tmp/pipe_ctrllt_res}"

echo "[stop] Solicitando cierre ordenado..."

if [ -p "$PIPE_CLI_REQ" ]; then
  "$PYTHON" - "$PIPE_CLI_REQ" "$PIPE_CLI_RES" <<'PY' >/dev/null 2>&1 || true
import os
import select
import sys

req_path = sys.argv[1]
res_path = sys.argv[2]
req = os.open(req_path, os.O_RDWR | os.O_NONBLOCK)
try:
    os.write(req, b'{"servicio":"ctrllt","operacion":"Terminar"}\n')
    if os.path.exists(res_path):
        res = os.open(res_path, os.O_RDWR | os.O_NONBLOCK)
        try:
            ready, _, _ = select.select([res], [], [], 1.0)
            if ready:
                os.read(res, 4096)
        finally:
            os.close(res)
finally:
    os.close(req)
PY
  sleep 1
fi

if [ -f "$PID_FILE" ]; then
  read -r PIDS < "$PID_FILE"
  for PID in $PIDS; do
    if kill -0 "$PID" 2>/dev/null; then
      echo "[stop] Terminando PID $PID..."
      kill "$PID" 2>/dev/null || true
    fi
  done
  rm -f "$PID_FILE"
else
  echo "[stop] No se encontro archivo de PIDs; buscando procesos Python del proyecto..."
  pkill -f "python3 gesfich.py" 2>/dev/null || true
  pkill -f "python3 gesprog.py" 2>/dev/null || true
  pkill -f "python3 ejecutor.py" 2>/dev/null || true
  pkill -f "python3 ctrllt.py" 2>/dev/null || true
fi

rm -f "$PIPE_GF_REQ" "$PIPE_GF_RES" \
      "$PIPE_GP_REQ" "$PIPE_GP_RES" \
      "$PIPE_EJ_REQ" "$PIPE_EJ_RES" \
      "$PIPE_CLI_REQ" "$PIPE_CLI_RES" \
      /tmp/.lotes_stop_response

echo "[stop] Sistema detenido."
