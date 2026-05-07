# Diseño de la API de comunicación — Ejecutor de Lotes

> La propuesta modela el sistema como una **red de ventanillas especializadas con un portero central**. Cada servicio tiene su propia tubería de entrada (y salida en Linux), `ctrllt` actúa como portero que recibe, valida y reenvía cada mensaje. La separación de responsabilidades es física —una tubería por servicio— y también lógica —un contrato JSON claro por operación.

---

## 0. Resumen

El sistema utiliza **tuberías nombradas half-duplex** (dos tuberías por enlace: una para enviar peticiones, otra para recibir respuestas) para garantizar compatibilidad con Linux. En Windows, donde las tuberías nombradas son full-duplex, el parámetro de respuesta es opcional.

```text
Diagrama de canales físicos (Linux, half-duplex):

Cliente ──► pipe_ctrllt_req ──► ctrllt ──► pipe_gesfich_req ──► gesfich
       ◄── pipe_ctrllt_res ◄──         ◄── pipe_gesfich_res ◄──

                                   ──► pipe_gesprog_req ──► gesprog
                                   ◄── pipe_gesprog_res ◄──

                                   ──► pipe_ejecutor_req ──► ejecutor
                                   ◄── pipe_ejecutor_res ◄──

Todos los servicios leen y escriben en: aralmac/
```

El cliente puede conectarse directamente a cualquier servicio (`gesfich`, `gesprog`, `ejecutor`) o pasar por `ctrllt`. En ambos casos usa el **mismo contrato JSON**.

---

## 1. Principios del diseño

| Principio | Decisión tomada |
| :--- | :--- |
| Compatibilidad | Half-duplex como base; full-duplex es un caso especial de Windows. |
| Separación de responsabilidades | Cada servicio crea y es dueño de sus propias tuberías. |
| Identificación de mensajes | `request_id` obligatorio para desambiguar respuestas en canal compartido. |
| Contrato uniforme | Un solo esquema JSON para peticiones y otro para respuestas. |
| Manejo de concurrencia | `ejecutor` usa un pool de hilos; los otros servicios son secuenciales. |
| Estado suspendido | Los mensajes recibidos en estado `Suspendido` se ignoran y se responde con error `SERVICIO_SUSPENDIDO`. |

---

## 2. Componentes y responsabilidades

```mermaid
flowchart TD
    C[cliente] -->|pipe_ctrllt_req| T[ctrllt]
    T -->|pipe_ctrllt_res| C

    T -->|pipe_gesfich_req| F[gesfich]
    F -->|pipe_gesfich_res| T

    T -->|pipe_gesprog_req| P[gesprog]
    P -->|pipe_gesprog_res| T

    T -->|pipe_ejecutor_req| E[ejecutor]
    E -->|pipe_ejecutor_res| T

    F <-->|lectura/escritura| A[(aralmac)]
    P <-->|lectura/escritura| A
    E <-->|lectura/escritura| A
```

| Componente | Responsabilidad principal |
| :--- | :--- |
| `cliente` | Envía peticiones JSON y lee respuestas. Se conecta a `ctrllt` o directamente a un servicio. |
| `ctrllt` | Crea sus propias tuberías con el cliente. Lee peticiones, las reenvía al servicio indicado en `service`, y retorna la respuesta al cliente. |
| `gesfich` | Crea y gestiona sus propias tuberías. CRUD de ficheros en `aralmac`. |
| `gesprog` | Crea y gestiona sus propias tuberías. CRUD de programas ejecutables en `aralmac`. |
| `ejecutor` | Crea y gestiona sus propias tuberías. Lanza, consulta y termina procesos de lote. Maneja concurrencia con hilos. |
| `aralmac` | Área de almacenamiento persistente compartida. Directorio estructurado en el sistema de archivos. |

**Regla de propiedad:** cada proceso es responsable de crear las tuberías por las que recibe peticiones. `ctrllt` crea `pipe_ctrllt_req` y `pipe_ctrllt_res`; `gesfich` crea `pipe_gesfich_req` y `pipe_gesfich_res`; y así sucesivamente.

---

## 3. Nombres de tuberías y sinopsis de arranque

### 3.1. Tuberías nombradas

Cada enlace usa un par de tuberías en Linux (half-duplex):

| Enlace | Tubería de petición | Tubería de respuesta |
| :--- | :--- | :--- |
| cliente ↔ ctrllt | `pipe_ctrllt_req` | `pipe_ctrllt_res` |
| ctrllt ↔ gesfich | `pipe_gesfich_req` | `pipe_gesfich_res` |
| ctrllt ↔ gesprog | `pipe_gesprog_req` | `pipe_gesprog_res` |
| ctrllt ↔ ejecutor | `pipe_ejecutor_req` | `pipe_ejecutor_res` |



### 3.2. Orden de arranque recomendado

El orden importa porque `ctrllt` necesita que los servicios ya hayan creado sus tuberías antes de intentar conectarse a ellas:

```
1. aralmac    → (directorio, no es un proceso)
2. gesfich    → crea pipe_gesfich_req y pipe_gesfich_res
3. gesprog    → crea pipe_gesprog_req y pipe_gesprog_res
4. ejecutor   → crea pipe_ejecutor_req y pipe_ejecutor_res
5. ctrllt     → crea pipe_ctrllt_req y pipe_ctrllt_res; se conecta a las tuberías de los servicios
6. cliente    → se conecta a ctrllt (o directamente a un servicio)
```

### 3.3. Sinopsis de cada proceso

```bash
# Gestor de ficheros
gesfich -f <pipe_gesfich_req> [-b <pipe_gesfich_res>] -x <ruta_aralmac>

# Gestor de programas
gesprog -p <pipe_gesprog_req> [-c <pipe_gesprog_res>] -x <ruta_aralmac>

# Ejecutor de lotes
ejecutor -e <pipe_ejecutor_req> [-d <pipe_ejecutor_res>] -x <ruta_aralmac>

# Control de lotes (pasarela)
ctrllt -c <pipe_ctrllt_req>  [-a <pipe_ctrllt_res>]  \
       -f <pipe_gesfich_req> [-b <pipe_gesfich_res>]  \
       -p <pipe_gesprog_req> [-c <pipe_gesprog_res>]  \
       -e <pipe_ejecutor_req>[-d <pipe_ejecutor_res>]

# Cliente (se conecta a ctrllt o directamente a un servicio)
cliente -c <tuberia_req> [-a <tuberia_res>]
```

---

## 4. Protocolo de mensajes JSON

Cada mensaje es una **línea JSON terminada en `\n`**. Eso permite leer mensaje a mensaje con `readline()` sin ambigüedad.

### 4.1. Petición

```json
{
  "api_version": "1.0",
  "message_type": "request",
  "request_id": "req-20260502-0001",
  "client_id": "cli-1234",
  "service": "gesprog",
  "operation": "guardar",
  "payload": {}
}
```

| Campo | Tipo | Descripción |
| :--- | :--- | :--- |
| `api_version` | `string` | Versión del protocolo. Actualmente `"1.0"`. |
| `message_type` | `string` | Siempre `"request"` en peticiones. |
| `request_id` | `string` | Identificador único de la petición. El cliente lo elige; la respuesta lo repite. |
| `client_id` | `string` | Identificador del cliente. Puede ser el PID del proceso (`"cli-<pid>"`). |
| `service` | `string` | Servicio destino: `"gesfich"`, `"gesprog"` o `"ejecutor"`. |
| `operation` | `string` | Operación dentro del servicio (ver secciones 6, 7 y 8). |
| `payload` | `object` | Parámetros específicos de la operación. Puede ser `{}` si no aplica. |

### 4.2. Respuesta exitosa

```json
{
  "api_version": "1.0",
  "message_type": "response",
  "request_id": "req-20260502-0001",
  "client_id": "cli-1234",
  "status": "ok",
  "data": {},
  "error": null
}
```

### 4.3. Respuesta con error

```json
{
  "api_version": "1.0",
  "message_type": "response",
  "request_id": "req-20260502-0001",
  "client_id": "cli-1234",
  "status": "error",
  "data": null,
  "error": {
    "code": "PROGRAMA_NO_EXISTE",
    "message": "No existe un programa registrado con id p-9999"
  }
}
```

### 4.4. Identificación de clientes y respuestas

Cuando múltiples clientes comparten una sola tubería de respuesta (como `pipe_ctrllt_res`), **todos los clientes leen todos los mensajes**. Cada cliente descarta los mensajes cuyo `client_id` no coincida con el suyo. El campo `request_id` permite adicionalmente emparejar la respuesta con la petición específica que la originó.

El `client_id` recomendado es `"cli-<PID>"` usando el PID del proceso cliente, que es único por sesión en cualquier sistema operativo.

---

## 5. Estructura de `aralmac`

`aralmac` es un directorio en el sistema de archivos, organizado así:

```text
aralmac/
├── ficheros/
│   ├── f-0001/
│   │   ├── contenido.dat       ← datos del fichero (binario o texto)
│   │   └── metadata.json       ← id, nombre_lógico, fecha_creación, tamaño
│   └── f-0002/
│       └── ...
├── programas/
│   ├── p-0001/
│   │   ├── ejecutable          ← copia del binario o guión
│   │   └── metadata.json       ← id, nombre, args, env, fecha_registro
│   └── p-0002/
│       └── ...
└── lotes/
    ├── l-0001/
    │   ├── stdin.ref           ← referencia al file_id de entrada
    │   ├── stdout.dat          ← salida estándar del proceso
    │   ├── stderr.dat          ← error estándar del proceso
    │   └── metadata.json       ← id, program_id, estado, pid_os, fecha_inicio, fecha_fin
    └── l-0002/
        └── ...
```

La `metadata.json` de cada entidad permite consultar sin abrir el archivo de datos, lo que agiliza operaciones de listado.

---

## 6. API de `gesfich`

`gesfich` administra los ficheros que serán entrada o salida de los procesos de lote.

### 6.1. Máquina de estados

```mermaid
stateDiagram-v2
    [*] --> Corriendo : inicio
    Corriendo --> Suspendido : suspender
    Suspendido --> Corriendo : reasumir
    Corriendo --> Terminado : terminar
    Suspendido --> Terminado : terminar
```

En estado `Suspendido`, solo se permite `leer` (ver especificación). Las demás operaciones reciben error `SERVICIO_SUSPENDIDO`.

### 6.2. Operaciones

| Operación | Descripción | Campos en `payload` | Campos en `data` |
| :--- | :--- | :--- | :--- |
| `crear` | Crea un fichero vacío en `aralmac`. | `logical_name` (opcional) | `file_id` (ej. `"f-0001"`) |
| `leer` | Con `file_id`: retorna contenido. Sin `file_id`: lista todos los ficheros. | `file_id` (opcional) | Contenido o lista de metadata |
| `actualizar` | Copia el contenido de `source_path` al fichero registrado. | `file_id`, `source_path` | Metadata actualizada |
| `borrar` | Elimina el fichero de `aralmac`. | `file_id` | Confirmación |
| `suspender` | Pasa al estado `Suspendido`. | _(vacío)_ | Estado del servicio |
| `reasumir` | Pasa al estado `Corriendo`. | _(vacío)_ | Estado del servicio |
| `terminar` | Termina el servicio. | _(vacío)_ | Confirmación |

### 6.3. Ejemplo: crear fichero

```json
{
  "api_version": "1.0",
  "message_type": "request",
  "request_id": "req-0001",
  "client_id": "cli-4200",
  "service": "gesfich",
  "operation": "crear",
  "payload": {
    "logical_name": "entrada-ventas"
  }
}
```

Respuesta:

```json
{
  "api_version": "1.0",
  "message_type": "response",
  "request_id": "req-0001",
  "client_id": "cli-4200",
  "status": "ok",
  "data": { "file_id": "f-0001" },
  "error": null
}
```

---

## 7. API de `gesprog`

`gesprog` registra los programas ejecutables que luego el `ejecutor` lanzará como procesos de lote.

### 7.1. Máquina de estados

```mermaid
stateDiagram-v2
    [*] --> Corriendo : inicio
    Corriendo --> Suspendido : suspender
    Suspendido --> Corriendo : reasumir
    Corriendo --> Terminado : terminar
    Suspendido --> Terminado : terminar
    Suspendido --> Suspendido : leer (permitido)
```

En estado `Suspendido`, solo se permite `leer`.

### 7.2. Operaciones

| Operación | Descripción | Campos en `payload` | Campos en `data` |
| :--- | :--- | :--- | :--- |
| `guardar` | Registra un ejecutable con sus argumentos y ambiente. Copia el binario a `aralmac`. | `name`, `executable_path`, `args` (lista), `env` (objeto) | `program_id` (ej. `"p-0001"`) |
| `leer` | Con `program_id`: retorna metadata. Sin `program_id`: lista todos. | `program_id` (opcional) | Metadata del programa o lista |
| `actualizar` | Actualiza ejecutable, argumentos o ambiente. | `program_id`, más los campos a cambiar | Metadata actualizada |
| `borrar` | Elimina el programa de `aralmac`. | `program_id` | Confirmación |
| `suspender` | Pasa al estado `Suspendido`. | _(vacío)_ | Estado del servicio |
| `reasumir` | Pasa al estado `Corriendo`. | _(vacío)_ | Estado del servicio |
| `terminar` | Termina el servicio. | _(vacío)_ | Confirmación |

### 7.3. Ejemplo: registrar programa

```json
{
  "api_version": "1.0",
  "message_type": "request",
  "request_id": "req-0002",
  "client_id": "cli-4200",
  "service": "gesprog",
  "operation": "guardar",
  "payload": {
    "name": "contador-lineas",
    "executable_path": "./bin/contador",
    "args": ["--modo", "resumen"],
    "env": {
      "LC_ALL": "C.UTF-8"
    }
  }
}
```

Respuesta:

```json
{
  "api_version": "1.0",
  "message_type": "response",
  "request_id": "req-0002",
  "client_id": "cli-4200",
  "status": "ok",
  "data": { "program_id": "p-0001" },
  "error": null
}
```

---

## 8. API de `ejecutor`

`ejecutor` toma programas y ficheros ya registrados en `aralmac`, lanza procesos de lote y administra su ciclo de vida. Es el único componente que maneja **concurrencia real**: usa un pool de hilos, uno por lote activo más uno dedicado a atender peticiones externas.

### 8.1. Máquina de estados del servicio

```mermaid
stateDiagram-v2
    [*] --> Corriendo : inicio
    Corriendo --> Suspendido : suspender
    Suspendido --> Corriendo : reasumir
    Corriendo --> Terminado : parar (procesos=0)
    Suspendido --> Terminado : parar
```

**Diferencia entre `parar` y `terminar`:**
- `parar`: espera a que todos los lotes activos terminen naturalmente, luego cierra el servicio.
- `terminar` no existe en `ejecutor`; el cierre controlado se hace siempre con `parar`.

### 8.2. Máquina de estados de cada proceso de lote

```mermaid
stateDiagram-v2
    [*] --> Ejecutando : ejecutar
    Ejecutando --> Suspendido : suspender
    Suspendido --> Ejecutando : reasumir
    Ejecutando --> Terminado : fin normal
    Ejecutando --> Cancelado : matar
    Suspendido --> Cancelado : matar
```

### 8.3. Estructura de un paso de lote

Un lote es un arreglo de pasos. Cada paso tiene exactamente **un fichero de entrada** y **un fichero de salida**:

```json
{
  "program_id": "p-0001",
  "stdin_file_id": "f-0001",
  "stdout_file_id": "f-0002",
  "args_override": []
}
```

| Campo | Descripción |
| :--- | :--- |
| `program_id` | ID del programa registrado en `gesprog`. |
| `stdin_file_id` | ID del fichero de entrada (registrado en `gesfich`). Obligatorio. |
| `stdout_file_id` | ID del fichero de salida (registrado en `gesfich`). Obligatorio. |
| `args_override` | Argumentos adicionales que sobreescriben los del programa (opcional, lista vacía si no aplica). |

### 8.4. Operaciones

| Operación | Descripción | Campos en `payload` | Campos en `data` |
| :--- | :--- | :--- | :--- |
| `ejecutar` | Lanza el lote. Retorna inmediatamente con el `job_id`; la notificación de fin llega cuando el proceso termina. | `job_name` (opcional), `steps` (arreglo de pasos) | `job_id` (ej. `"l-0001"`) |
| `estado` | Con `job_id`: estado de ese lote. Sin `job_id`: lista todos. | `job_id` (opcional) | Estado actual o listado |
| `matar` | Termina forzosamente el lote y lo marca como `Cancelado`. | `job_id` | Estado final |
| `suspender` | Suspende el servicio. | _(vacío)_ | Estado del servicio |
| `reasumir` | Reactiva el servicio. | _(vacío)_ | Estado del servicio |
| `parar` | Espera fin de lotes activos y cierra el servicio. | _(vacío)_ | Confirmación |

### 8.5. Ejemplo: ejecutar un lote

```json
{
  "api_version": "1.0",
  "message_type": "request",
  "request_id": "req-0003",
  "client_id": "cli-4200",
  "service": "ejecutor",
  "operation": "ejecutar",
  "payload": {
    "job_name": "resumen-ventas",
    "steps": [
      {
        "program_id": "p-0001",
        "stdin_file_id": "f-0001",
        "stdout_file_id": "f-0002",
        "args_override": []
      }
    ]
  }
}
```

Respuesta inmediata (el proceso ya está corriendo):

```json
{
  "api_version": "1.0",
  "message_type": "response",
  "request_id": "req-0003",
  "client_id": "cli-4200",
  "status": "ok",
  "data": {
    "job_id": "l-0001",
    "job_status": "Ejecutando"
  },
  "error": null
}
```

---

## 9. Flujo completo de una sesión típica

```mermaid
sequenceDiagram
    participant C as cliente
    participant T as ctrllt
    participant P as gesprog
    participant F as gesfich
    participant E as ejecutor
    participant A as aralmac

    Note over F,E: Los servicios ya arrancaron y crearon sus tuberías

    C->>T: guardar programa (req-0001)
    T->>P: reenvía a gesprog
    P->>A: copia ejecutable + escribe metadata
    A-->>P: OK
    P-->>T: program_id = p-0001
    T-->>C: response req-0001, data.program_id = p-0001

    C->>T: crear fichero entrada (req-0002)
    T->>F: reenvía a gesfich
    F->>A: crea f-0001 vacío
    A-->>F: OK
    F-->>T: file_id = f-0001
    T-->>C: response req-0002, data.file_id = f-0001

    C->>T: crear fichero salida (req-0003)
    T->>F: reenvía a gesfich
    F->>A: crea f-0002 vacío
    A-->>F: OK
    F-->>T: file_id = f-0002
    T-->>C: response req-0003, data.file_id = f-0002

    C->>T: actualizar fichero entrada (req-0004)
    T->>F: reenvía a gesfich
    F->>A: copia contenido desde source_path a f-0001
    A-->>F: OK
    F-->>T: metadata actualizada
    T-->>C: response req-0004, status ok

    C->>T: ejecutar lote (req-0005)
    T->>E: reenvía a ejecutor
    E->>A: lee programa p-0001 y fichero f-0001
    E-->>T: job_id = l-0001, estado = Ejecutando
    T-->>C: response req-0005, data.job_id = l-0001

    Note over E: El lote corre en un hilo separado

    C->>T: consultar estado (req-0006)
    T->>E: reenvía a ejecutor
    E-->>T: l-0001 = Terminado
    T-->>C: response req-0006, data.job_status = Terminado
```

---

## 10. Códigos de error

| Código | Cuándo ocurre |
| :--- | :--- |
| `JSON_INVALIDO` | El mensaje recibido no es JSON válido o no está bien terminado en `\n`. |
| `CAMPO_FALTANTE` | Falta un campo obligatorio (`api_version`, `message_type`, `request_id`, etc.). |
| `TIPO_MENSAJE_INVALIDO` | `message_type` no es `"request"`. |
| `SERVICIO_DESCONOCIDO` | `service` no corresponde a `"gesfich"`, `"gesprog"` ni `"ejecutor"`. |
| `OPERACION_DESCONOCIDA` | La operación no existe para ese servicio. |
| `PAYLOAD_INVALIDO` | Faltan campos obligatorios en `payload` o tienen tipo incorrecto. |
| `FUENTE_NO_EXISTE` | No existe el `file_id` solicitado en `aralmac`. |
| `PROGRAMA_NO_EXISTE` | No existe el `program_id` solicitado en `aralmac`. |
| `LOTE_NO_EXISTE` | No existe el `job_id` solicitado. |
| `SERVICIO_SUSPENDIDO` | El servicio no acepta esta operación en estado `Suspendido`. |
| `ERROR_ALMACENAMIENTO` | Falla al leer o escribir en `aralmac` (permisos, disco lleno, etc.). |
| `ERROR_EJECUCION` | El proceso de lote no pudo lanzarse o terminó con código de salida distinto de cero. |
| `RUTA_NO_EXISTE` | La `source_path` indicada en `actualizar` no existe en el sistema de archivos local. |

---

## 11. Decisiones de diseño y justificación

| Decisión | Justificación |
| :--- | :--- |
| **Half-duplex como base (dos tuberías por enlace)** | Linux solo soporta half-duplex en tuberías nombradas. Diseñar para el caso más restrictivo garantiza que el sistema funcione en ambos sistemas operativos. |
| **Cada servicio crea sus propias tuberías** | Hace que cada proceso sea autónomo y arranca de forma independiente. `ctrllt` solo necesita saber el nombre, no crearlo. |
| **`request_id` obligatorio y generado por el cliente** | Permite que múltiples clientes compartan la misma tubería de respuesta sin confundir mensajes. El cliente usa su PID como parte del ID para garantizar unicidad. |
| **Mensajes JSON delimitados por `\n`** | Permite leer mensaje a mensaje con `readline()` sin necesidad de un campo de longitud. Simple y compatible con herramientas estándar. |
| **`ejecutor` con pool de hilos** | Es el único componente que lanza procesos reales del sistema operativo. Necesita al menos un hilo por lote activo más uno para atender peticiones. Los otros servicios son operaciones rápidas de I/O y pueden ser secuenciales. |
| **Estado `Suspendido` ignora operaciones (excepto `leer` en `gesprog`)** | El enunciado especifica que las operaciones no permitidas en ese estado simplemente no se ejecutan. Se responde con `SERVICIO_SUSPENDIDO` para no dejar al cliente esperando indefinidamente. |
| **Un solo fichero de entrada y uno de salida por paso** | Simplifica la implementación del ejecutor y el diseño de `aralmac`. Refleja el modelo clásico de lotes de mainframe (stdin → proceso → stdout). |
| **`parar` espera, `matar` es inmediato** | `parar` es un shutdown controlado (graceful shutdown): respeta los lotes en vuelo. `matar` es una señal de terminación forzosa (SIGKILL en Unix) para cuando se necesita detener un lote sin esperar. |