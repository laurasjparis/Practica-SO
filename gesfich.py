#!/usr/bin/env python3
"""Gestor de ficheros del sistema de lotes."""

from __future__ import annotations

import argparse
import os
import shutil
import threading

from common import json_error, json_ok, next_id, operation, require_fields, serve_fifo

state = "Corriendo"
state_lock = threading.Lock()
create_lock = threading.Lock()
storage_dir = ""


def file_path(file_id: str) -> str:
    return os.path.join(storage_dir, file_id)


def list_files() -> list[str]:
    return sorted(name for name in os.listdir(storage_dir) if name.startswith("f-"))


def data_operation_allowed(op: str) -> bool:
    return op in {"Suspender", "Reasumir", "Terminar"}


def handle(message: dict, stop_event: threading.Event) -> dict:
    global state
    op = operation(message)

    with state_lock:
        current = state
        if current == "Suspendido" and not data_operation_allowed(op):
            return json_error("servicio suspendido")

        if op == "Suspender":
            if current != "Corriendo":
                return json_error("transicion invalida")
            state = "Suspendido"
            return json_ok()
        if op == "Reasumir":
            if current != "Suspendido":
                return json_error("transicion invalida")
            state = "Corriendo"
            return json_ok()
        if op == "Terminar":
            if current == "Terminado":
                return json_error("transicion invalida")
            state = "Terminado"
            stop_event.set()
            return json_ok()

    if current == "Terminado":
        return json_error("servicio terminado")

    if op == "Crear":
        with create_lock:
            file_id = next_id("f", storage_dir)
            try:
                with open(file_path(file_id), "wb"):
                    pass
            except OSError:
                return json_error("no se pudo crear el fichero")
        return json_ok(**{"id-fichero": file_id})

    if op == "Leer":
        file_id = message.get("id-fichero")
        if file_id is None:
            try:
                return json_ok(ficheros=list_files())
            except OSError:
                return json_error("error de almacenamiento")
        path = file_path(str(file_id))
        if not os.path.isfile(path):
            return json_error("fichero no encontrado")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return json_ok(contenido=fh.read())
        except OSError:
            return json_error("error de almacenamiento")

    if op == "Actualizar":
        error = require_fields(message, "id-fichero", "ruta")
        if error:
            return json_error(error)
        path = file_path(str(message["id-fichero"]))
        source = str(message["ruta"])
        if not os.path.isfile(path):
            return json_error("fichero no encontrado")
        if not os.path.isfile(source):
            return json_error("ruta no encontrada")
        try:
            shutil.copyfile(source, path)
        except OSError:
            return json_error("error de almacenamiento")
        return json_ok()

    if op == "Borrar":
        error = require_fields(message, "id-fichero")
        if error:
            return json_error(error)
        path = file_path(str(message["id-fichero"]))
        if not os.path.isfile(path):
            return json_error("fichero no encontrado")
        try:
            os.remove(path)
        except OSError:
            return json_error("error de almacenamiento")
        return json_ok()

    return json_error("operacion desconocida")


def main() -> None:
    global storage_dir
    parser = argparse.ArgumentParser(description="Gestor de ficheros")
    parser.add_argument("-f", required=True, help="FIFO de peticiones")
    parser.add_argument("-b", help="FIFO de respuestas")
    parser.add_argument("-x", required=True, help="Ruta de aralmac")
    args = parser.parse_args()

    storage_dir = os.path.join(args.x, "ficheros")
    os.makedirs(storage_dir, exist_ok=True)
    serve_fifo(args.f, args.b, handle, "gesfich")


if __name__ == "__main__":
    main()
