#!/usr/bin/env python3
"""Utilidades compartidas para el sistema ejecutor de lotes."""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import threading
from typing import Any, TextIO

MSG_MAX_LEN = 4096


class ProtocolError(Exception):
    """Error recuperable del protocolo JSON sobre FIFO."""


def ensure_fifo(path: str) -> None:
    """Crea un FIFO si no existe."""
    if os.path.exists(path):
        mode = os.stat(path).st_mode
        if not stat.S_ISFIFO(mode):
            raise ProtocolError(f"{path} existe pero no es FIFO")
        return

    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    try:
        os.mkfifo(path, 0o666)
    except OSError as exc:
        if exc.errno != errno.EEXIST:
            raise


class DuplexFIFO:
    """Wrapper de texto para leer y escribir sobre una FIFO abierta O_RDWR."""

    def __init__(self, fd: int):
        self.reader = os.fdopen(fd, "r", encoding="utf-8", buffering=1)
        self.writer = os.fdopen(os.dup(fd), "w", encoding="utf-8", buffering=1)

    def read(self, n: int = -1) -> str:
        return self.reader.read(n)

    def readline(self) -> str:
        return self.reader.readline()

    def write(self, data: str) -> int:
        return self.writer.write(data)

    def flush(self) -> None:
        self.writer.flush()

    def fileno(self) -> int:
        return self.reader.fileno()

    def close(self) -> None:
        self.reader.close()
        self.writer.close()


def open_fifo_text(path: str) -> DuplexFIFO:
    """Abre un FIFO para lectura/escritura sin bloquear durante el arranque."""
    fd = os.open(path, os.O_RDWR)
    return DuplexFIFO(fd)


def validate_message_size(data: str | bytes) -> None:
    size = len(data.encode("utf-8") if isinstance(data, str) else data)
    if size > MSG_MAX_LEN:
        raise ProtocolError(f"mensaje supera {MSG_MAX_LEN} bytes")


def read_json_line(pipe: TextIO) -> dict[str, Any] | None:
    """Lee una línea JSON con límite estricto de MSG_MAX_LEN bytes. Retorna None en EOF limpio."""
    chars: list[str] = []
    byte_count = 0
    while True:
        ch = pipe.read(1)
        if ch == "":
            if not chars:
                return None
            raise ProtocolError("EOF sin terminador \\n")
        byte_count += len(ch.encode("utf-8"))
        if byte_count > MSG_MAX_LEN:
            # Drena hasta \n para mantener el canal sincronizado
            while pipe.read(1) not in ("", "\n"):
                pass
            raise ProtocolError(f"mensaje supera {MSG_MAX_LEN} bytes")
        chars.append(ch)
        if ch == "\n":
            break
    line = "".join(chars).rstrip("\n")
    if not line:
        raise ProtocolError("mensaje vacio")
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"JSON invalido: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ProtocolError("el mensaje JSON debe ser un objeto")
    return data


def write_json_line(pipe: TextIO, data: dict[str, Any]) -> None:
    line = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    validate_message_size(line)
    pipe.write(line)
    pipe.flush()


def next_id(prefix: str, directory: str) -> str:
    """Genera ids f-0001, p-0001 o e-0001 escaneando un directorio."""
    os.makedirs(directory, exist_ok=True)
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d{{4}})(?:\.json)?$")
    maximum = 0
    for name in os.listdir(directory):
        match = pattern.match(name)
        if match:
            maximum = max(maximum, int(match.group(1)))
    return f"{prefix}-{maximum + 1:04d}"


def json_ok(**kwargs: Any) -> dict[str, Any]:
    return {"estado": "ok", **kwargs}


def json_error(message: str) -> dict[str, str]:
    return {"estado": "error", "mensaje": message}


def operation(msg: dict[str, Any]) -> str:
    op = msg.get("operacion")
    return op if isinstance(op, str) else ""


def require_fields(msg: dict[str, Any], *fields: str) -> str | None:
    missing = [field for field in fields if field not in msg]
    if not missing:
        return None
    if len(missing) == 1:
        return f"falta campo: {missing[0]}"
    return "faltan campos: " + ", ".join(missing)


# Limitación: diseñado para un único cliente simultáneo. Con múltiples
# clientes concurrentes las respuestas podrían entremezclarse en el mismo FIFO.
def serve_fifo(
    req_path: str,
    resp_path: str | None,
    handler,
    service_name: str,
) -> None:
    """Bucle comun: lee peticiones del FIFO y atiende cada una en un hilo."""
    ensure_fifo(req_path)
    if resp_path:
        ensure_fifo(resp_path)

    req_pipe = open_fifo_text(req_path)
    resp_pipe = open_fifo_text(resp_path) if resp_path else req_pipe
    write_lock = threading.Lock()
    stop_event = threading.Event()

    # Garantiza que el self-pipe se escribe exactamente una vez, tanto si
    # stop_event lo activa el handler como un hilo externo (ej. watch_process).
    _stop_once_lock = threading.Lock()
    _stop_once_done = [False]

    def _send_stop_pipe() -> None:
        with _stop_once_lock:
            if _stop_once_done[0]:
                return
            _stop_once_done[0] = True
        try:
            write_json_line(req_pipe, {"_control": "stop"})
        except Exception:
            pass

    def _stop_watcher() -> None:
        stop_event.wait()
        _send_stop_pipe()

    threading.Thread(target=_stop_watcher, daemon=True).start()

    def worker(message: dict[str, Any]) -> None:
        try:
            response = handler(message, stop_event)
        except Exception as exc:  # Mantiene vivo el servicio ante errores inesperados.
            response = json_error(str(exc))
        with write_lock:
            try:
                write_json_line(resp_pipe, response)
            except ProtocolError:
                try:
                    write_json_line(resp_pipe, json_error(f"respuesta supera {MSG_MAX_LEN} bytes"))
                except Exception:
                    pass
        if stop_event.is_set():
            _send_stop_pipe()

    print(f"[{service_name}] listo. req={req_path} resp={resp_path or req_path}", flush=True)
    while not stop_event.is_set():
        try:
            message = read_json_line(req_pipe)
            if message is None:
                continue
        except ProtocolError as exc:
            with write_lock:
                write_json_line(resp_pipe, json_error(str(exc)))
            continue

        if stop_event.is_set():
            break
        thread = threading.Thread(target=worker, args=(message,), daemon=True)
        thread.start()

    req_pipe.close()
    if resp_pipe is not req_pipe:
        resp_pipe.close()
