#!/usr/bin/env python3
"""Ejecutor de procesos de lote."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import threading
import time
from typing import Any

from common import json_error, json_ok, next_id, operation, require_fields, serve_fifo

state = "Ejecutando"
state_lock = threading.Lock()
process_lock = threading.Lock()
exec_create_lock = threading.Lock()
base_dir = ""
programs_dir = ""
files_dir = ""
executions_dir = ""
processes: dict[str, dict[str, Any]] = {}


class StorageError(Exception):
    pass


def program_path(program_id: str) -> str:
    return os.path.join(programs_dir, f"{program_id}.json")


def file_path(file_id: str) -> str:
    return os.path.join(files_dir, file_id)


def execution_path(execution_id: str) -> str:
    return os.path.join(executions_dir, f"{execution_id}.json")


def load_program(program_id: str) -> dict | None:
    path = program_path(program_id)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError from exc


def env_list_to_dict(env_list: Any) -> dict[str, str]:
    env = os.environ.copy()
    if env_list is None:
        return env
    if isinstance(env_list, dict):
        env.update({str(k): str(v) for k, v in env_list.items()})
        return env
    if isinstance(env_list, list):
        for item in env_list:
            if isinstance(item, str) and "=" in item:
                key, value = item.split("=", 1)
                env[key] = value
    return env


def persist(record: dict[str, Any]) -> None:
    try:
        with open(execution_path(record["id-ejecucion"]), "w", encoding="utf-8") as fh:
            json.dump(record, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        raise StorageError from exc


def public_record(record: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id-ejecucion": record["id-ejecucion"],
        "id-programa": record["id-programa"],
        "proceso-estado": record["proceso-estado"],
    }
    if "codigo-salida" in record:
        result["codigo-salida"] = record["codigo-salida"]
    return result


def maybe_stop_after_drain(stop_event: threading.Event) -> None:
    global state
    with state_lock, process_lock:
        active = any(r["proceso-estado"] in {"Ejecutando", "Suspendido"} for r in processes.values())
        if state == "Parando" and not active:
            state = "Terminado"
            stop_event.set()


def watch_process(execution_id: str, stop_event: threading.Event) -> None:
    with process_lock:
        record = processes[execution_id]
        proc: subprocess.Popen = record["proc"]

    while True:
        try:
            finished_pid, status = os.waitpid(proc.pid, os.WNOHANG)
        except ChildProcessError:
            code = proc.returncode if proc.returncode is not None else -1
            break
        if finished_pid == 0:
            time.sleep(0.2)
            continue
        code = os.waitstatus_to_exitcode(status)
        proc.returncode = code
        break

    with process_lock:
        record = processes[execution_id]
        record["proceso-estado"] = "Terminado"
        record["codigo-salida"] = code
        try:
            persist({k: v for k, v in record.items() if k != "proc"})
        except StorageError:
            pass
    maybe_stop_after_drain(stop_event)


def validate_file_id(file_id: Any, purpose: str) -> str | None:
    if file_id is None:
        return None
    path = file_path(str(file_id))
    if not os.path.isfile(path):
        raise FileNotFoundError(f"{purpose} no encontrado")
    return path


def handle_execute(message: dict, stop_event: threading.Event) -> dict:
    error = require_fields(message, "id-programa")
    if error:
        return json_error(error)

    program_id = str(message["id-programa"])
    try:
        program = load_program(program_id)
    except StorageError:
        return json_error("error de almacenamiento")
    if program is None:
        return json_error("programa no encontrado")

    executable = program.get("ejecutable")
    if not isinstance(executable, str) or not os.path.isfile(executable):
        return json_error("ejecutable no encontrado")

    try:
        stdin_path = validate_file_id(message.get("stdin"), "stdin")
        stdout_path = validate_file_id(message.get("stdout"), "stdout")
        stderr_path = validate_file_id(message.get("stderr"), "stderr")
    except FileNotFoundError as exc:
        return json_error(str(exc))

    args = program.get("args", [])
    if not isinstance(args, list):
        return json_error("args debe ser una lista")

    handles = []
    try:
        if stdin_path:
            fh = open(stdin_path, "rb")
            handles.append(fh)
            stdin_fh = fh
        else:
            stdin_fh = None
        if stdout_path:
            fh = open(stdout_path, "wb")
            handles.append(fh)
            stdout_fh = fh
        else:
            stdout_fh = None
        if stderr_path:
            fh = open(stderr_path, "wb")
            handles.append(fh)
            stderr_fh = fh
        else:
            stderr_fh = None
        command = [executable] + [str(arg) for arg in args]
        proc = subprocess.Popen(
            command,
            stdin=stdin_fh,
            stdout=stdout_fh,
            stderr=stderr_fh,
            env=env_list_to_dict(program.get("env", [])),
        )
    except Exception as exc:
        return json_error(f"no se pudo ejecutar: {exc}")
    finally:
        for fh in handles:
            fh.close()

    with exec_create_lock:
        execution_id = next_id("e", executions_dir)
        record = {
            "id-ejecucion": execution_id,
            "id-programa": program_id,
            "pid": proc.pid,
            "proceso-estado": "Ejecutando",
            "proc": proc,
        }
        with process_lock:
            processes[execution_id] = record
        try:
            persist({k: v for k, v in record.items() if k != "proc"})
        except StorageError:
            try:
                proc.kill()
            except Exception:
                pass
            with process_lock:
                processes.pop(execution_id, None)
            return json_error("error de almacenamiento")

    threading.Thread(target=watch_process, args=(execution_id, stop_event), daemon=True).start()
    return json_ok(**{"id-ejecucion": execution_id})


def handle_status(message: dict) -> dict:
    execution_id = message.get("id-ejecucion")
    with process_lock:
        if execution_id is None:
            return json_ok(procesos=[public_record(record) for record in processes.values()])
        record = processes.get(str(execution_id))
        if record is None:
            return json_error("proceso no encontrado")
        return json_ok(**public_record(record))


def signal_process(record: dict[str, Any], sig: signal.Signals) -> None:
    proc: subprocess.Popen = record["proc"]
    try:
        os.kill(proc.pid, sig)
    except ProcessLookupError:
        pass


def handle_kill(message: dict, stop_event: threading.Event) -> dict:
    error = require_fields(message, "id-ejecucion")
    if error:
        return json_error(error)
    execution_id = str(message["id-ejecucion"])
    with process_lock:
        record = processes.get(execution_id)
        if record is None:
            return json_error("proceso no encontrado")
        proc = record.get("proc")
        if proc is not None:
            signal_process(record, signal.SIGKILL)
    maybe_stop_after_drain(stop_event)
    return json_ok()


def handle(message: dict, stop_event: threading.Event) -> dict:
    global state
    op = operation(message)

    with state_lock:
        current = state
        if current == "Suspendido" and op == "Ejecutar":
            return json_error("servicio suspendido")
        if current == "Parando" and op == "Ejecutar":
            return json_error("servicio parando")
        if current == "Terminado":
            return json_error("servicio terminado")

        if op == "Suspender":
            if current != "Ejecutando":
                return json_error("transicion invalida")
            state = "Suspendido"
            with process_lock:
                for record in processes.values():
                    if record["proceso-estado"] == "Ejecutando":
                        try:
                            signal_process(record, signal.SIGSTOP)
                            record["proceso-estado"] = "Suspendido"
                        except Exception:
                            pass
            return json_ok()

        if op == "Reasumir":
            if current != "Suspendido":
                return json_error("transicion invalida")
            state = "Ejecutando"
            with process_lock:
                for record in processes.values():
                    if record["proceso-estado"] == "Suspendido":
                        try:
                            signal_process(record, signal.SIGCONT)
                            record["proceso-estado"] = "Ejecutando"
                        except Exception:
                            pass
            return json_ok()

        if op == "Parar":
            if current == "Parando":
                return json_error("transicion invalida")
            state = "Parando"
            if current == "Suspendido":
                with process_lock:
                    for record in processes.values():
                        if record["proceso-estado"] == "Suspendido":
                            try:
                                signal_process(record, signal.SIGCONT)
                                record["proceso-estado"] = "Ejecutando"
                            except Exception:
                                pass

    if op == "Parar":
        maybe_stop_after_drain(stop_event)
        return json_ok()

    if op == "Ejecutar":
        return handle_execute(message, stop_event)
    if op == "Estado":
        return handle_status(message)
    if op == "Matar":
        return handle_kill(message, stop_event)
    return json_error("operacion desconocida")


def main() -> None:
    global base_dir, programs_dir, files_dir, executions_dir
    parser = argparse.ArgumentParser(description="Ejecutor de lotes")
    parser.add_argument("-e", required=True, help="FIFO de peticiones")
    parser.add_argument("-d", help="FIFO de respuestas")
    parser.add_argument("-x", required=True, help="Ruta de aralmac")
    args = parser.parse_args()

    base_dir = args.x
    programs_dir = os.path.join(base_dir, "programas")
    files_dir = os.path.join(base_dir, "ficheros")
    executions_dir = os.path.join(base_dir, "ejecuciones")
    for directory in (programs_dir, files_dir, executions_dir):
        os.makedirs(directory, exist_ok=True)

    # Carga ejecuciones de sesiones anteriores y marca las activas como Terminado.
    for name in sorted(os.listdir(executions_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(executions_dir, name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                record = json.load(fh)
        except Exception:
            continue
        exec_id = record.get("id-ejecucion")
        if not exec_id or exec_id in processes:
            continue
        if record.get("proceso-estado") in {"Ejecutando", "Suspendido"}:
            record["proceso-estado"] = "Terminado"
            record["codigo-salida"] = -1
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(record, fh, ensure_ascii=False, indent=2)
            except Exception:
                pass
        processes[exec_id] = record

    serve_fifo(args.e, args.d, handle, "ejecutor")


if __name__ == "__main__":
    main()
