# Checklist de ejecución - 9 casos de prueba ProgRed (adaptado a la implementación)

Proyecto: Servidor central de la Clínica Médica Xalapa (Programación en Red, NRC 18985)
Equipo: Martín Gabriel León Alanís, Johann Osvaldo Martínez Contreras, Kevin Isaac Huesca de los Santos
Implementación: `servidor.py` + `cliente_gui.py` + `cliente.py` + `usuarios.csv` + `pacientes.csv` + `estudios.csv` en esta carpeta. Puerto por defecto: **5000**.

## Cuentas reales (de `usuarios.csv` / README)
| usuario | contraseña | rol | área |
|---|---|---|---|
| dr.ramirez | ramirez123 | medico | Medicina Interna |
| dr.garcia | garcia123 | medico | Pediatría |
| dr.nuevo | nuevo123 | medico | Medicina Interna |
| dra.lopez | lopez123 | medico | Urgencias |
| rad.hernandez | hernandez123 | radiologia | Imagenología y Radiología |
| enf.torres | torres123 | enfermeria | Enfermería |
| adm.solis | solis123 | recepcion | Admisión y Recepción |

## Antes de empezar
1. Terminal 1 (servidor): `cd ~/workspace/progred/proyecto && python3 servidor.py`
   Debe imprimir: `Servidor ProgRed escuchando en 0.0.0.0:5000` y `Usuarios cargados: 7`.
2. Terminal 2 (cliente gráfico): `cd ~/workspace/progred/proyecto && python3 cliente_gui.py`
   Debe abrir la ventana de login de la Clínica Médica Xalapa.
   El cliente de consola (`cliente.py`) queda solo para pruebas.
3. Para las pruebas de subida, `cliente.py` busca el archivo local en el directorio donde lo corres y exige que el tamaño anunciado coincida con el archivo real. Crea los archivos de prueba así (en la misma carpeta del cliente):
   ```
   head -c 20480 /dev/urandom > horario-personal.pdf
   head -c 1024 /dev/urandom > protocolo-clinico.pdf
   stat -c%s horario-personal.pdf      # debe decir 20480
   stat -c%s protocolo-clinico.pdf     # debe decir 1024
   ```
4. Guarda captura fechada de terminal cliente + servidor por cada prueba (fecha/hora visibles). Espacios de evidencia del documento: bloques 1,2,4 / 3,5,6,7 / 8,9.
5. Protocolo: una línea por comando, respuestas JSON de una línea. Códigos: 200 OK, 201 creado/listo, 400 sintaxis, 401 sin sesión/credenciales, 403 fuera de ámbito, 404 inexistente.
6. Para correr las 9 pruebas de forma automática: `python3 correr_pruebas.py` (puerto 5001 por defecto). El log queda en `pruebas/`.

## Prueba 1 - Autenticación correcta
Cliente A:
```
login dr.ramirez ramirez123
whoami
ls privada
```
Esperado: login devuelve `{"estado":"OK","codigo":200,"mensaje":"conexion establecida","usuario":"dr.ramirez","ambito_privado":"usuarios/dr.ramirez"}`, whoami devuelve usuario, rol y área, y ls privada responde 200.

## Prueba 2 - Contraseña incorrecta y operación sin sesión
Cliente nuevo (sin login):
```
ls privada
login dr.ramirez contrasena-mala
ls privada
```
Esperado: error 401 ("no autenticado" / "credenciales incorrectas") en los tres casos; ningún comando de archivos se ejecuta.

## Prueba 3 - Carpeta privada creada en primer login
Si ya existe `usuarios/dr.nuevo/` en el servidor, bórrala antes (`rm -rf usuarios/dr.nuevo`). Cliente:
```
login dr.nuevo nuevo123
ls privada
```
En el servidor verificar que existe `usuarios/dr.nuevo/` con `expedientes/` y `recibidos/` adentro.
Esperado: ls privada devuelve 200 con esas dos carpetas la primera vez y la carpeta existe en el servidor.

## Prueba 4 - Control de acceso a carpeta ajena
Cliente A autenticado como dr.ramirez:
```
ls privada ../dr.garcia
download privada ../dr.garcia/archivo.pdf
```
Esperado: error 403 "acceso denegado" en ambos; no se lista ni se transfiere ningún archivo de B.

## Prueba 5 - Carpeta compartida entre médicos
Cliente A (dr.ramirez), con el archivo local ya creado:
```
upload compartida protocolo-clinico.pdf 1024
```
Tras la respuesta LISTO 201, `cliente.py` envía los bytes automáticamente y el servidor responde "archivo guardado".
Cliente B (dr.garcia):
```
login dr.garcia garcia123
ls compartida
download compartida protocolo-clinico.pdf
```
Esperado: el archivo aparece en ls compartida de B y la descarga llega completa (1024 bytes, verificar con `ls -l protocolo-clinico.pdf` en el cliente).

## Prueba 6 - Transferencia a carpeta privada con verificación de tamaño
Cliente A:
```
upload privada horario-personal.pdf 20480
ls privada
download privada horario-personal.pdf
```
Esperado: el servidor confirma (201 LISTO, luego 200 "archivo guardado"), y el archivo descargado coincide en tamaño con el original (20480 bytes; verificar con `stat -c%s`).

## Prueba 7 - Concurrencia (3+ clientes simultáneos)
Abrir 3 clientes a la vez (A, B y un tercero), cada uno ejecutando en paralelo:
```
whoami
ls privada
ls compartida
areas
pacientes
```
Esperado: cada cliente recibe respuestas correctas de su propia sesión, sin mezclarse; el servidor sigue aceptando conexiones nuevas (probar un 4º cliente después).

## Prueba 8 - Tolerancia a fallos (desconexión a mitad de subida)
Cliente A:
```
upload privada archivo-grande.bin 10485760
```
Ojo: `cliente.py` solo envía si el archivo local existe y tiene el tamaño anunciado. Crea uno de 10 MB:
```
head -c 10485760 /dev/urandom > archivo-grande.bin
```
Luego cierra el cliente (Ctrl+C / cerrar ventana) antes de que termine de enviar los bytes.
Después, desde cliente B:
```
login dr.garcia garcia123
ls compartida
areas
pacientes
```
Esperado: el servidor detecta el cierre, descarta la operación incompleta, libera hilo y sesión, y sigue atendiendo a los demás. Verificar en el servidor que no quedó archivo parcial en `usuarios/dr.ramirez/` (el servidor no escribe el archivo hasta recibir todos los bytes).

## Prueba 9 - Flujo hospitalario completo
Flujo orden, adquisición, envío, bandeja y expediente (inspirado en RIS/PACS, simulado con archivos):

```
login dra.lopez lopez123
solicitar_estudio P-005 radiografia-torax
```
Esperado: 201 y se crea `compartida/radiologia/ordenes/orden-P-005-radiografia-torax.txt`.

```
login rad.hernandez hernandez123
upload compartida radiologia/rx-torax-P-005.txt <tamaño>
enviar_estudio P-005 rx-torax-P-005.txt dra.lopez
```
Esperado: upload 200 y envío 200. El archivo queda en `usuarios/dra.lopez/recibidos/` y en `usuarios/dra.lopez/expedientes/P-005/`, y se registra una fila en `estudios.csv` con estado Entregado.

```
login dra.lopez lopez123
bandeja
expediente P-005
```
Esperado: la bandeja trae `rx-torax-P-005.txt` y el expediente de P-005 lo trae en sus estudios y en sus archivos.

Accesos que deben fallar con 403:
```
login rad.hernandez hernandez123
expediente P-003
login adm.solis solis123
expediente P-005
```
Esperado: 403 en ambos. Radiología no tiene estudios de P-003 y recepción nunca ve expedientes.

Y por último:
```
areas
```
Esperado: 200 con las 11 áreas de la clínica.

## Al terminar cada prueba
- Anotar en la Tabla 5 del documento: "Resultado obtenido" = lo observado (no dejar "Pendiente de ejecución").
- Pegar captura fechada en el espacio de evidencia correspondiente (bloques: 1,2,4 / 3,5,6,7 / 8,9).
- Si alguna prueba falla, registrar el código de error real y el paso exacto; no maquillar el resultado.

## Resultado de la corrida automática
Última corrida: 9/9 el 2026-12-07, log en `pruebas/resultado-pruebas-20261208-013534.log`.

## Pendientes de equipo que bloquean la entrega (no son de ejecución)
- Enlace de GitHub: placeholder en el documento; sustituir por el repo real y verificar que los commits respalden las 3 funciones por integrante (Tabla 4). Para que las carpetas vacías viajen en git, ya están los `.gitkeep` en `usuarios/`, `compartida/` y `pruebas/`, y el `.gitignore` excluye `__pycache__/` y los archivos de prueba generados.
- Maestro en portada (Dr. Juan Manuel Gutiérrez Méndez) y matrícula de Martín (S24013061): HECHO 2026-11-22, agregados a la portada del Doc.
- Artículo de interés: Saleem et al. (2025) está en el documento; el equipo puede dejarlo o cambiarlo a Kerberos (Steiner, Neuman y Schiller, 1988) si lo decide.
