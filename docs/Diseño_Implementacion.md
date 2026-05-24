# Diseño de implementación — Sistema ejecutor de lotes en Python

Este documento describe la implementación realizada en Python para la práctica. El archivo `docs/Diseño.md` se conserva como propuesta de diseño original; este documento baja esa idea al código efectivamente implementado.

## 1. Componentes

El sistema está dividido en cuatro procesos independientes:

| Script | Rol |
| :--- | :--- |
| `ctrllt.py` | Controlador y enrutador de peticiones. |
| `gesfich.py` | Gestor de ficheros almacenados en `aralmac/ficheros`. |
| `gesprog.py` | Gestor de programas registrados en `aralmac/programas`. |
| `ejecutor.py` | Lanzador y supervisor de procesos con `subprocess.Popen`. |
| `common.py` | Funciones comunes para FIFOs, JSON, respuestas e ids. |

El cliente no se implementa. Para probar se usan comandos de consola escribiendo JSON hacia las FIFOs.

## 2. Comunicación por FIFOs

Cada proceso recibe peticiones por una tubería nombrada y, si se indica, responde por otra tubería nombrada. Las FIFOs se crean con `os.mkfifo` si no existen.

En Linux las tuberías son half-duplex, por eso se recomienda usar una FIFO de petición y otra de respuesta:

```text
cliente -> fifo_cliente_req -> ctrllt -> fifo_servicio_req -> servicio
cliente <- fifo_cliente_res <- ctrllt <- fifo_servicio_res <- servicio
```

Los scripts abren las FIFOs en modo lectura/escritura (`O_RDWR`) para evitar que el proceso quede bloqueado durante el arranque si todavía no hay otro extremo conectado.

## 3. Protocolo JSON

Cada mensaje es una línea JSON terminada en salto de línea (`\n`). El tamaño máximo por mensaje es de 4096 bytes.

La petición usa campos planos, no un objeto `payload`:

```json
{"servicio":"gesfich","operacion":"Crear"}
```

Las respuestas exitosas tienen esta forma:

```json
{"estado":"ok"}
```

Las respuestas con error tienen esta forma:

```json
{"estado":"error","mensaje":"descripcion del error"}
```

Los nombres de operaciones y campos siguen el enunciado de la práctica: `Crear`, `Leer`, `Actualizar`, `Borrar`, `Guardar`, `Ejecutar`, `Estado`, `Matar`, `Suspender`, `Reasumir`, `Terminar` y `Parar`.

## 4. Estructura de almacenamiento

La carpeta `aralmac` se organiza así:

```text
aralmac/
├── ficheros/
│   ├── f-0001
│   └── f-0002
├── programas/
│   ├── p-0001.json
│   └── p-0002.json
└── ejecuciones/
    ├── e-0001.json
    └── e-0002.json
```

Los ficheros se guardan directamente como archivos planos llamados `f-XXXX`. Los programas se guardan como metadatos JSON, por ejemplo:

```json
{
  "id-programa": "p-0001",
  "ejecutable": "/ruta/absoluta/al/ejecutable",
  "args": ["arg1"],
  "env": ["CLAVE=VALOR"]
}
```

Las ejecuciones también se registran en JSON con su identificador, programa asociado, PID y estado.

## 5. Estados

`gesfich.py` y `gesprog.py` tienen estos estados:

```text
Corriendo -> Suspendido -> Corriendo
Corriendo -> Terminado
Suspendido -> Terminado
```

Cuando están suspendidos, las operaciones de datos responden:

```json
{"estado":"error","mensaje":"servicio suspendido"}
```

`ejecutor.py` tiene estos estados:

```text
Ejecutando -> Suspendido -> Ejecutando
Ejecutando -> Parando -> Terminado
Suspendido -> Parando -> Terminado
```

`Parar` deja de aceptar nuevas ejecuciones y termina cuando no quedan procesos activos.

## 6. Operaciones implementadas

### `gesfich.py`

Sinopsis:

```bash
python3 gesfich.py -f <fifo_peticion> [-b <fifo_respuesta>] -x <ruta_aralmac>
```

Operaciones:

| Operación | Entrada principal | Resultado |
| :--- | :--- | :--- |
| `Crear` | `{"servicio":"gesfich","operacion":"Crear"}` | Crea `f-XXXX`. |
| `Leer` | Con o sin `id-fichero` | Devuelve contenido o lista ids. |
| `Actualizar` | `id-fichero`, `ruta` | Copia archivo externo al fichero almacenado. |
| `Borrar` | `id-fichero` | Elimina el fichero. |
| `Suspender` | Sin campos extra | Suspende el servicio. |
| `Reasumir` | Sin campos extra | Reanuda el servicio. |
| `Terminar` | Sin campos extra | Finaliza el servicio. |

### `gesprog.py`

Sinopsis:

```bash
python3 gesprog.py -p <fifo_peticion> [-c <fifo_respuesta>] -x <ruta_aralmac>
```

Operaciones:

| Operación | Entrada principal | Resultado |
| :--- | :--- | :--- |
| `Guardar` | `ejecutable`, `args`, `env` | Registra `p-XXXX.json`. |
| `Leer` | Con o sin `id-programa` | Devuelve metadata o lista ids. |
| `Actualizar` | `id-programa`, `ruta` | Cambia la ruta del ejecutable. |
| `Borrar` | `id-programa` | Elimina el programa registrado. |
| `Suspender` | Sin campos extra | Suspende el servicio. |
| `Reasumir` | Sin campos extra | Reanuda el servicio. |
| `Terminar` | Sin campos extra | Finaliza el servicio. |

### `ejecutor.py`

Sinopsis:

```bash
python3 ejecutor.py -e <fifo_peticion> [-d <fifo_respuesta>] -x <ruta_aralmac>
```

Operaciones:

| Operación | Entrada principal | Resultado |
| :--- | :--- | :--- |
| `Ejecutar` | `id-programa`, `stdin`, `stdout`, `stderr` | Lanza proceso y devuelve `id-ejecucion`. |
| `Estado` | Con o sin `id-ejecucion` | Devuelve estado de una ejecución o todas. |
| `Matar` | `id-ejecucion` | Termina el proceso. |
| `Suspender` | Sin campos extra | Envía `SIGSTOP` a procesos activos. |
| `Reasumir` | Sin campos extra | Envía `SIGCONT` a procesos suspendidos. |
| `Parar` | Sin campos extra | Cierre controlado del ejecutor. |

### `ctrllt.py`

Sinopsis:

```bash
python3 ctrllt.py \
  -c <fifo_cliente_req> [-a <fifo_cliente_resp>] \
  -f <fifo_gesfich_req> [-b <fifo_gesfich_resp>] \
  -p <fifo_gesprog_req> [-g <fifo_gesprog_resp>] \
  -e <fifo_ejecutor_req> [-d <fifo_ejecutor_resp>]
```

El controlador lee el campo `servicio` y reenvía la petición al proceso correspondiente. Para evitar el conflicto de opciones del enunciado, la respuesta de `gesprog` usa `-g`.

Si recibe:

```json
{"servicio":"ctrllt","operacion":"Terminar"}
```

envía `Terminar` a `gesfich`, `Terminar` a `gesprog`, `Parar` a `ejecutor`, responde `{"estado":"ok"}` y finaliza.

## 7. Concurrencia

Cada servicio usa `threading` para atender peticiones sin bloquear el bucle principal de lectura. En `ctrllt.py` se usa un candado por servicio para que una petición enviada a un servicio y su respuesta no se mezclen con otra petición concurrente.

`ejecutor.py` crea un hilo de vigilancia por proceso lanzado. Ese hilo espera a que termine el proceso, actualiza su estado y guarda la información persistente en `aralmac/ejecuciones`.

## 8. Decisiones técnicas

| Decisión | Motivo |
| :--- | :--- |
| Python 3 y librería estándar | Cumple el requisito de no usar frameworks externos. |
| JSON por línea | Permite leer mensajes con `readline()` de forma simple. |
| FIFOs creadas por cada servicio | Cada proceso puede arrancar de forma autónoma. |
| Campos JSON planos | Coincide con el prompt final de implementación. |
| IDs por escaneo de directorios | Evita mantener contadores en memoria o archivos extra. |
| `subprocess.Popen` | Permite lanzar procesos y consultar/terminar su ejecución. |
| `SIGSTOP`/`SIGCONT` | Implementa suspensión y reanudación de procesos en Linux. |

