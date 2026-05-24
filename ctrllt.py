#!/usr/bin/env python3
"""Controlador/enrutador del sistema de lotes."""

from __future__ import annotations

import argparse
import select
import threading

from common import (
    ProtocolError,
    ensure_fifo,
    json_error,
    json_ok,
    open_fifo_text,
    read_json_line,
    serve_fifo,
    write_json_line,
)

service_pipes = {}
# service_locks serializa las peticiones a cada servicio (un cliente a la vez).
service_locks = {}
SERVICE_RESPONSE_TIMEOUT = 30.0


def forward(service: str, message: dict) -> dict:
    if service not in service_pipes:
        return json_error("servicio desconocido")
    req_pipe, resp_pipe = service_pipes[service]
    lock = service_locks[service]
    with lock:
        try:
            write_json_line(req_pipe, message)
        except Exception:
            return json_error("error enviando solicitud al servicio")
        try:
            ready, _, _ = select.select([resp_pipe.fileno()], [], [], SERVICE_RESPONSE_TIMEOUT)
        except Exception:
            return json_error("error leyendo respuesta del servicio")
        if not ready:
            return json_error("servicio no conectado")
        try:
            response = read_json_line(resp_pipe)
        except Exception:
            return json_error("error leyendo respuesta del servicio")
        if response is None:
            return json_error("error leyendo respuesta del servicio")
        return response


def handle(message: dict, stop_event: threading.Event) -> dict:
    service = message.get("servicio")
    op = message.get("operacion")

    if service == "ctrllt" and op == "Terminar":
        forward("gesfich", {"servicio": "gesfich", "operacion": "Terminar"})
        forward("gesprog", {"servicio": "gesprog", "operacion": "Terminar"})
        forward("ejecutor", {"servicio": "ejecutor", "operacion": "Parar"})
        stop_event.set()
        return json_ok()

    if service not in {"gesfich", "gesprog", "ejecutor"}:
        return json_error("servicio desconocido")
    return forward(str(service), message)


def connect_service(name: str, req_path: str, resp_path: str | None) -> None:
    ensure_fifo(req_path)
    if resp_path:
        ensure_fifo(resp_path)
    req_pipe = open_fifo_text(req_path)
    resp_pipe = open_fifo_text(resp_path) if resp_path else req_pipe
    service_pipes[name] = (req_pipe, resp_pipe)
    service_locks[name] = threading.Lock()


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlador de lotes")
    parser.add_argument("-c", required=True, help="FIFO de peticiones del cliente")
    parser.add_argument("-a", help="FIFO de respuestas al cliente")
    parser.add_argument("-f", required=True, help="FIFO de peticiones de gesfich")
    parser.add_argument("-b", help="FIFO de respuestas de gesfich")
    parser.add_argument("-p", required=True, help="FIFO de peticiones de gesprog")
    parser.add_argument("-g", help="FIFO de respuestas de gesprog")
    parser.add_argument("-e", required=True, help="FIFO de peticiones de ejecutor")
    parser.add_argument("-d", help="FIFO de respuestas de ejecutor")
    args = parser.parse_args()

    connect_service("gesfich", args.f, args.b)
    connect_service("gesprog", args.p, args.g)
    connect_service("ejecutor", args.e, args.d)

    try:
        serve_fifo(args.c, args.a, handle, "ctrllt")
    finally:
        for req_pipe, resp_pipe in service_pipes.values():
            req_pipe.close()
            if resp_pipe is not req_pipe:
                resp_pipe.close()


if __name__ == "__main__":
    main()
