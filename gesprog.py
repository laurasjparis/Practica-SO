#!/usr/bin/env python3
"""Gestor de programas ejecutables."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import threading

from common import json_error, json_ok, next_id, operation, require_fields, serve_fifo

state = "Corriendo"
state_lock = threading.Lock()
create_lock = threading.Lock()
storage_dir = ""


class StorageError(Exception):
    pass


def program_path(program_id: str) -> str:
    return os.path.join(storage_dir, f"{program_id}.json")


def list_programs() -> list[str]:
    ids = []
    for name in os.listdir(storage_dir):
        if name.startswith("p-") and name.endswith(".json"):
            ids.append(name[:-5])
    return sorted(ids)


def load_program(program_id: str) -> dict | None:
    path = program_path(program_id)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError from exc


def save_program(metadata: dict) -> None:
    try:
        with open(program_path(metadata["id-programa"]), "w", encoding="utf-8") as fh:
            json.dump(metadata, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        raise StorageError from exc


def allowed_while_suspended(op: str) -> bool:
    return op in {"Suspender", "Reasumir", "Terminar"}


def handle(message: dict, stop_event: threading.Event) -> dict:
    global state
    op = operation(message)

    with state_lock:
        current = state
        if current == "Suspendido" and not allowed_while_suspended(op):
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

    if op == "Guardar":
        error = require_fields(message, "ejecutable")
        if error:
            return json_error(error)
        executable = str(message["ejecutable"])
        if not os.path.isfile(executable) or not os.access(executable, os.X_OK):
            return json_error("ejecutable no encontrado o no ejecutable")
        args = message.get("args", [])
        if not isinstance(args, list):
            return json_error("args debe ser una lista")
        env = message.get("env", [])
        if not isinstance(env, (list, dict)):
            return json_error("env debe ser lista o diccionario")
        with create_lock:
            program_id = next_id("p", storage_dir)
            dest = os.path.join(storage_dir, program_id)
            try:
                shutil.copy2(executable, dest)
                os.chmod(dest, os.stat(dest).st_mode | 0o111)
            except OSError as exc:
                return json_error(f"no se pudo copiar el ejecutable: {exc}")
            metadata = {
                "id-programa": program_id,
                "nombre": str(message.get("nombre", os.path.basename(executable))),
                "ejecutable": dest,
                "args": args,
                "env": env,
            }
            try:
                save_program(metadata)
            except StorageError:
                return json_error("error de almacenamiento")
        return json_ok(**{"id-programa": program_id})

    if op == "Leer":
        program_id = message.get("id-programa")
        if program_id is None:
            try:
                return json_ok(programas=list_programs())
            except OSError:
                return json_error("error de almacenamiento")
        try:
            metadata = load_program(str(program_id))
        except StorageError:
            return json_error("error de almacenamiento")
        if metadata is None:
            return json_error("programa no encontrado")
        return json_ok(programa=metadata)

    if op == "Actualizar":
        error = require_fields(message, "id-programa", "ruta")
        if error:
            return json_error(error)
        try:
            metadata = load_program(str(message["id-programa"]))
        except StorageError:
            return json_error("error de almacenamiento")
        if metadata is None:
            return json_error("programa no encontrado")
        route = str(message["ruta"])
        if not os.path.isfile(route) or not os.access(route, os.X_OK):
            return json_error("ruta no encontrada o no ejecutable")
        dest = os.path.join(storage_dir, str(message["id-programa"]))
        try:
            shutil.copy2(route, dest)
            os.chmod(dest, os.stat(dest).st_mode | 0o111)
        except OSError as exc:
            return json_error(f"no se pudo actualizar el ejecutable: {exc}")
        metadata["ejecutable"] = dest
        if "nombre" in message:
            metadata["nombre"] = str(message["nombre"])
        if "args" in message:
            if not isinstance(message["args"], list):
                return json_error("args debe ser una lista")
            metadata["args"] = message["args"]
        if "env" in message:
            if not isinstance(message["env"], (list, dict)):
                return json_error("env debe ser lista o diccionario")
            metadata["env"] = message["env"]
        try:
            save_program(metadata)
        except StorageError:
            return json_error("error de almacenamiento")
        return json_ok()

    if op == "Borrar":
        error = require_fields(message, "id-programa")
        if error:
            return json_error(error)
        path = program_path(str(message["id-programa"]))
        if not os.path.isfile(path):
            return json_error("programa no encontrado")
        exec_copy = os.path.join(storage_dir, str(message["id-programa"]))
        try:
            if os.path.isfile(exec_copy):
                os.remove(exec_copy)
            os.remove(path)
        except OSError:
            return json_error("error de almacenamiento")
        return json_ok()

    return json_error("operacion desconocida")


def main() -> None:
    global storage_dir
    parser = argparse.ArgumentParser(description="Gestor de programas")
    parser.add_argument("-p", required=True, help="FIFO de peticiones")
    parser.add_argument("-c", help="FIFO de respuestas")
    parser.add_argument("-x", required=True, help="Ruta de aralmac")
    args = parser.parse_args()

    storage_dir = os.path.join(args.x, "programas")
    os.makedirs(storage_dir, exist_ok=True)
    serve_fifo(args.p, args.c, handle, "gesprog")


if __name__ == "__main__":
    main()
