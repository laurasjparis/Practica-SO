# Practica V-II — Ejecutor de lotes

Implementacion en Python 3 de un sistema ejecutor de lotes usando procesos separados y comunicacion por tuberias nombradas FIFO.

## Participante

Laura Sofia Jimenez Paris

## Componentes

| Archivo | Funcion |
| :--- | :--- |
| `ctrllt.py` | Controlador que recibe peticiones del cliente y las enruta. |
| `gesfich.py` | Gestiona ficheros en `aralmac/ficheros`. |
| `gesprog.py` | Gestiona programas registrados en `aralmac/programas`. |
| `ejecutor.py` | Ejecuta programas con `subprocess.Popen`. |
| `common.py` | Funciones comunes para FIFOs, JSON, respuestas e ids. |

El cliente no esta implementado. Las pruebas se hacen escribiendo JSON directamente en las FIFOs.

## Requisitos

- Python 3.
- Linux o entorno compatible con FIFOs (`os.mkfifo`).
- Solo se usan librerias estandar.

## Arranque rapido

Desde la raiz del proyecto:

```bash
chmod +x start.sh stop.sh
./start.sh
```

El script crea:

```text
aralmac/
├── ficheros/
├── programas/
└── ejecuciones/
```

Tambien crea logs en `logs/` y FIFOs en `/tmp`.

Para detener:

```bash
./stop.sh
```

## Arranque manual

En terminales separadas:

```bash
mkdir -p aralmac/ficheros aralmac/programas aralmac/ejecuciones

python3 gesfich.py -f /tmp/pipe_gesfich_req -b /tmp/pipe_gesfich_res -x ./aralmac
python3 gesprog.py -p /tmp/pipe_gesprog_req -c /tmp/pipe_gesprog_res -x ./aralmac
python3 ejecutor.py -e /tmp/pipe_ejecutor_req -d /tmp/pipe_ejecutor_res -x ./aralmac

python3 ctrllt.py \
  -c /tmp/pipe_ctrllt_req -a /tmp/pipe_ctrllt_res \
  -f /tmp/pipe_gesfich_req -b /tmp/pipe_gesfich_res \
  -p /tmp/pipe_gesprog_req -g /tmp/pipe_gesprog_res \
  -e /tmp/pipe_ejecutor_req -d /tmp/pipe_ejecutor_res
```

Nota: `gesprog.py` usa `-c` para su FIFO de respuesta. `ctrllt.py` usa `-g` para conectarse a esa misma FIFO y evitar conflicto con su propia opcion `-c`.

## Protocolo

Cada mensaje es un objeto JSON en una sola linea y debe terminar con `\n`.

Respuesta correcta:

```json
{"estado":"ok"}
```

Respuesta con error:

```json
{"estado":"error","mensaje":"descripcion"}
```

## Pruebas con FIFOs

Abre una terminal para leer respuestas:

```bash
cat /tmp/pipe_ctrllt_res
```

En otra terminal envia peticiones.

Crear un fichero:

```bash
printf '%s\n' '{"servicio":"gesfich","operacion":"Crear"}' > /tmp/pipe_ctrllt_req
```

Listar ficheros:

```bash
printf '%s\n' '{"servicio":"gesfich","operacion":"Leer"}' > /tmp/pipe_ctrllt_req
```

Actualizar un fichero desde un archivo externo:

```bash
printf 'hola desde stdin\n' > /tmp/entrada_lotes.txt
printf '%s\n' '{"servicio":"gesfich","operacion":"Actualizar","id-fichero":"f-0001","ruta":"/tmp/entrada_lotes.txt"}' > /tmp/pipe_ctrllt_req
```

Leer un fichero:

```bash
printf '%s\n' '{"servicio":"gesfich","operacion":"Leer","id-fichero":"f-0001"}' > /tmp/pipe_ctrllt_req
```

Guardar un programa:

```bash
printf '%s\n' '{"servicio":"gesprog","operacion":"Guardar","ejecutable":"/bin/cat","args":[],"env":[]}' > /tmp/pipe_ctrllt_req
```

Crear fichero de salida:

```bash
printf '%s\n' '{"servicio":"gesfich","operacion":"Crear"}' > /tmp/pipe_ctrllt_req
```

Ejecutar el programa usando `f-0001` como entrada y `f-0002` como salida:

```bash
printf '%s\n' '{"servicio":"ejecutor","operacion":"Ejecutar","id-programa":"p-0001","stdin":"f-0001","stdout":"f-0002"}' > /tmp/pipe_ctrllt_req
```

Consultar estado:

```bash
printf '%s\n' '{"servicio":"ejecutor","operacion":"Estado"}' > /tmp/pipe_ctrllt_req
```

Leer salida:

```bash
printf '%s\n' '{"servicio":"gesfich","operacion":"Leer","id-fichero":"f-0002"}' > /tmp/pipe_ctrllt_req
```

Cerrar todo por protocolo:

```bash
printf '%s\n' '{"servicio":"ctrllt","operacion":"Terminar"}' > /tmp/pipe_ctrllt_req
```

## Documentacion

- `docs/Diseño.md`: propuesta de diseno original.
- `docs/Diseño_Implementacion.md`: diseno de la implementacion Python entregada.
