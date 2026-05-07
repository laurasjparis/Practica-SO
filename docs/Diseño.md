## 0. Diagramas

### Arquitectura general

```mermaid
graph TD
    C[cliente]

    C -->|tubería-prog| GP[gesprog]
    GP -->|tubería-prog-r| C

    C -->|tubería-fich| GF[gesfich]
    GF -->|tubería-fich-r| C

    C -->|tubería-ejec| EJ[ejecutor]
    EJ -->|tubería-ejec-r| C

    GP --> AL[(aralmac)]
    GF --> AL
    EJ --> AL
```

---

### Flujo de una petición típica (lanzar un lote)

```mermaid
sequenceDiagram
    participant C as cliente
    participant GP as gesprog
    participant GF as gesfich
    participant EJ as ejecutor

    C->>GP: guardar {ejecutable, args, env}
    GP-->>C: {id_programa: "p-0001"}

    C->>GF: crear {}
    GF-->>C: {id_fichero: "f-0001"}  (entrada)

    C->>GF: crear {}
    GF-->>C: {id_fichero: "f-0002"}  (salida)

    C->>GF: actualizar {id_fichero: "f-0001", ruta: "/tmp/entrada.txt"}
    GF-->>C: {estado: "ok"}

    C->>EJ: ejecutar {id_programa, id_fichero_entrada, id_fichero_salida}
    EJ-->>C: {id_lote: "l-0001"}

    Note over EJ,C: ... el lote corre en segundo plano ...

    EJ-->>C: {id_lote: "l-0001", evento: "terminado", codigo_salida: 0}
```

---

### Máquinas de estado

```mermaid
stateDiagram-v2
    direction LR

    state "gesprog / gesfich" as GG {
        [*] --> Corriendo
        Corriendo --> Corriendo : guardar / leer / actualizar / borrar
        Corriendo --> Suspendido : suspender
        Suspendido --> Corriendo : reasumir
        Corriendo --> Terminado : terminar
        Suspendido --> Terminado : terminar
    }

    state "ejecutor" as EJ2 {
        [*] --> Activo
        Activo --> Activo : ejecutar / estado / matar
        Activo --> Suspendidos : suspender
        Suspendidos --> Activo : reasumir
        Activo --> Parado : parar
        Parado --> Terminado2 : procesos = 0
    }

    state "Terminado " as Terminado2
```

---

## 1. Descripción general

Sistema que simula un ejecutor de procesos de lotes de mainframe. El cliente se conecta directamente a los tres servicios: `gesprog`, `gesfich` y `ejecutor`, que se comunican por tuberías nombradas.

Implementado en macOS / Linux: las tuberías nombradas son half-duplex, así que cada conexión usa dos tuberías, una por sentido.

---

## 2. Componentes

| Componente | Descripción |
|------------|-------------|
| `cliente`  | Lo provee el profesor. Registra programas/ficheros y lanza lotes. |
| `gesprog`  | CRUD de ejecutables en `aralmac`. |
| `gesfich`  | CRUD de ficheros en `aralmac`. |
| `ejecutor` | Lanza y controla los procesos de lotes. |
| `aralmac`  | Directorio en disco donde se guarda todo. |

---

## 3. Comunicación

Las tuberías son half-duplex, así que por cada conexión se usan dos:

```
cliente  ──[tubería-petición]──►  servicio
cliente  ◄─[tubería-respuesta]──  servicio
```

Cada servicio crea sus propias tuberías al arrancar.

### Diagrama

```
                    ┌─────────────┐
                    │   cliente   │
                    └──┬──┬──┬───┘
                       │  │  │
       ┌───────────────┘  │  └──────────────┐
       │                  │                 │
  tubería-prog       tubería-fich      tubería-ejec
  tubería-prog-r     tubería-fich-r    tubería-ejec-r
       │                  │                 │
       ▼                  ▼                 ▼
  [gesprog]          [gesfich]         [ejecutor]
       │                  │                 │
       └──────────────────┴─────────────────┘
                          │
                     [ aralmac ]
```

### Tuberías (6 en total)

| Conexión            | Petición       | Respuesta       |
|---------------------|----------------|-----------------|
| cliente ↔ gesprog   | `tubería-prog`  | `tubería-prog-r` |
| cliente ↔ gesfich   | `tubería-fich`  | `tubería-fich-r` |
| cliente ↔ ejecutor  | `tubería-ejec`  | `tubería-ejec-r` |

### Orden de arranque

```
1. gesprog
2. gesfich
3. ejecutor
4. cliente
```

---

## 4. Mensajes

Formato **JSON**. Todo mensaje lleva un campo `id` (`<pid>-<secuencia>`) para que el cliente pueda emparejar su respuesta cuando hay varios clientes leyendo la misma tubería.

```json
{ "id": "12345-001", "operacion": "guardar", "datos": {} }

{ "id": "12345-001", "estado": "ok", "resultado": {} }
```

---

## 5. Operaciones

### gesprog — identificadores `p-XXXX`

| Operación    | Entrada                                       | Respuesta                     |
|--------------|-----------------------------------------------|-------------------------------|
| `guardar`    | ruta ejecutable, argumentos, variables de env | `{ "id_programa": "p-0001" }` |
| `leer`       | `id_programa` (vacío = lista todos)           | info o lista                  |
| `actualizar` | `id_programa`, ruta nuevo ejecutable          | ok / error                    |
| `borrar`     | `id_programa`                                 | ok / error                    |
| `suspender`  | —                                             | ok / error                    |
| `reasumir`   | —                                             | ok / error                    |
| `terminar`   | —                                             | ok                            |

> La sección 3.5.3 del enunciado dice "id-fichero" en `leer`, es error tipográfico, es `id-programa`.

```json
{
  "id": "12345-001",
  "operacion": "guardar",
  "datos": {
    "ejecutable": "/ruta/binario",
    "argumentos": ["--modo", "batch"],
    "ambiente": { "VAR1": "valor1" }
  }
}
```

---

### gesfich — identificadores `f-XXXX`

| Operación    | Entrada                                  | Respuesta                    |
|--------------|------------------------------------------|------------------------------|
| `crear`      | —                                        | `{ "id_fichero": "f-0001" }` |
| `leer`       | `id_fichero` (vacío = lista todos)       | contenido o lista            |
| `actualizar` | `id_fichero`, ruta archivo local         | ok / error                   |
| `borrar`     | `id_fichero`                             | ok / error                   |
| `suspender`  | —                                        | ok / error                   |
| `reasumir`   | —                                        | ok / error                   |
| `terminar`   | —                                        | ok                           |

```json
{ "id": "12345-002", "operacion": "crear", "datos": {} }

{
  "id": "12345-003",
  "operacion": "actualizar",
  "datos": { "id_fichero": "f-0001", "ruta": "/tmp/entrada.txt" }
}
```

---

### ejecutor — identificadores `l-XXXX`

| Operación   | Entrada                                                  | Respuesta                   |
|-------------|----------------------------------------------------------|-----------------------------|
| `ejecutar`  | `id_programa`, `id_fichero_entrada`, `id_fichero_salida` | `{ "id_lote": "l-0001" }`   |
| `estado`    | `id_lote` (vacío = lista todos)                         | estado o lista              |
| `matar`     | `id_lote`                                                | ok (lote cancelado)         |
| `suspender` | —                                                        | ok / error                  |
| `reasumir`  | —                                                        | ok / error                  |
| `parar`     | —                                                        | ok (espera que terminen)    |

```json
{
  "id": "12345-004",
  "operacion": "ejecutar",
  "datos": {
    "id_programa": "p-0001",
    "id_fichero_entrada": "f-0001",
    "id_fichero_salida": "f-0002"
  }
}
```

Al terminar el lote, el ejecutor notifica:

```json
{ "id_lote": "l-0001", "evento": "terminado | cancelado", "codigo_salida": 0 }
```

---

## 6. Máquinas de estados

### gesprog y gesfich

```
         Guardar/Leer/Actualizar/Borrar
                  ┌──┐
                  ▼  │
inicio ──► Corriendo ─┘
                │            Suspender
                ├───────────────────────► Suspendido
                │            Reasumir        │  (solo gesprog permite Leer aquí)
                │         ◄──────────────────┘
                │ Terminar                Terminar
                ▼                            ▼
           Terminado ◄───────────────────────┘
```

En Suspendido las operaciones de escritura se ignoran. Lo que no aparece en el diagrama, no está permitido.

### ejecutor

```
      Ejecutar/Estado/Matar
              ┌──┐
              ▼  │
inicio ──► Ejecutar ─┘
                │            Suspender
                ├───────────────────────► Suspendidos
                │            Reasumir        │
                │         ◄──────────────────┘
                │ Parar
                ▼
             Parar ──[procesos = 0]──► Terminado
```

- `parar` espera a que terminen todos los lotes activos.
- `matar` mata un lote específico y lo marca como cancelado.
- Puede haber varios lotes corriendo al mismo tiempo.

---

## 7. Concurrencia (ejecutor)

El ejecutor tiene dos tipos de hilos:

- Uno que escucha peticiones entrantes.
- Un pool de hilos para los lotes activos.

El mapa `id_lote → estado` es compartido y se protege con mutex.

`gesprog` y `gesfich` atienden peticiones de a una, no necesitan concurrencia.

---

## 8. Almacenamiento (aralmac)

```
aralmac/
├── counters.json
├── programas/
│   └── p-0001/
│       ├── binario
│       └── meta.json
└── ficheros/
    ├── f-0001
    └── f-0002
```

`counters.json` guarda los contadores de IDs para que no se repitan entre reinicios. Incluir un script de limpieza para resetear el estado entre pruebas.

---

## 9. Arranque

```bash
gesprog  -p /tmp/pipe-prog  -c /tmp/pipe-prog-r  -x ./aralmac
gesfich  -f /tmp/pipe-fich  -b /tmp/pipe-fich-r  -x ./aralmac
ejecutor -e /tmp/pipe-ejec  -d /tmp/pipe-ejec-r  -x ./aralmac

cliente  -p /tmp/pipe-prog  -c /tmp/pipe-prog-r \
         -f /tmp/pipe-fich  -b /tmp/pipe-fich-r \
         -e /tmp/pipe-ejec  -d /tmp/pipe-ejec-r
```