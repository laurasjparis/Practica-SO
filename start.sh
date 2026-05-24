#!/usr/bin/env bash
# Arranca los servicios Python del sistema ejecutor de lotes.

set -u

PYTHON="${PYTHON:-python3}"
ARALMAC="${ARALMAC:-./aralmac}"
LOG_DIR="${LOG_DIR:-./logs}"
PID_FILE="${PID_FILE:-/tmp/.lotes_pids}"

PIPE_GF_REQ="${PIPE_GF_REQ:-/tmp/pipe_gesfich_req}"
PIPE_GF_RES="${PIPE_GF_RES:-/tmp/pipe_gesfich_res}"
PIPE_GP_REQ="${PIPE_GP_REQ:-/tmp/pipe_gesprog_req}"
PIPE_GP_RES="${PIPE_GP_RES:-/tmp/pipe_gesprog_res}"
PIPE_EJ_REQ="${PIPE_EJ_REQ:-/tmp/pipe_ejecutor_req}"
PIPE_EJ_RES="${PIPE_EJ_RES:-/tmp/pipe_ejecutor_res}"
PIPE_CLI_REQ="${PIPE_CLI_REQ:-/tmp/pipe_ctrllt_req}"
PIPE_CLI_RES="${PIPE_CLI_RES:-/tmp/pipe_ctrllt_res}"

mkdir -p "$ARALMAC/ficheros" "$ARALMAC/programas" "$ARALMAC/ejecuciones" "$LOG_DIR"

echo "[start] Iniciando servicios Python..."

nohup "$PYTHON" gesfich.py -f "$PIPE_GF_REQ" -b "$PIPE_GF_RES" -x "$ARALMAC" > "$LOG_DIR/gesfich.log" 2>&1 &
PID_GESFICH=$!

nohup "$PYTHON" gesprog.py -p "$PIPE_GP_REQ" -c "$PIPE_GP_RES" -x "$ARALMAC" > "$LOG_DIR/gesprog.log" 2>&1 &
PID_GESPROG=$!

nohup "$PYTHON" ejecutor.py -e "$PIPE_EJ_REQ" -d "$PIPE_EJ_RES" -x "$ARALMAC" > "$LOG_DIR/ejecutor.log" 2>&1 &
PID_EJECUTOR=$!

sleep 0.5

nohup "$PYTHON" ctrllt.py \
  -c "$PIPE_CLI_REQ" -a "$PIPE_CLI_RES" \
  -f "$PIPE_GF_REQ"  -b "$PIPE_GF_RES" \
  -p "$PIPE_GP_REQ"  -g "$PIPE_GP_RES" \
  -e "$PIPE_EJ_REQ"  -d "$PIPE_EJ_RES" \
  > "$LOG_DIR/ctrllt.log" 2>&1 &
PID_CTRLLT=$!

printf "%s %s %s %s\n" "$PID_GESFICH" "$PID_GESPROG" "$PID_EJECUTOR" "$PID_CTRLLT" > "$PID_FILE"

echo "[start] Sistema listo."
echo "  PIDs: gesfich=$PID_GESFICH gesprog=$PID_GESPROG ejecutor=$PID_EJECUTOR ctrllt=$PID_CTRLLT"
echo "  Peticiones cliente:  $PIPE_CLI_REQ"
echo "  Respuestas cliente:  $PIPE_CLI_RES"
echo "  Logs:                $LOG_DIR/"
echo ""
echo "Prueba rapida:"
echo "  cat $PIPE_CLI_RES"
echo "  printf '%s\\n' '{\"servicio\":\"gesfich\",\"operacion\":\"Crear\"}' > $PIPE_CLI_REQ"
echo ""
echo "Para detener:"
echo "  ./stop.sh"
