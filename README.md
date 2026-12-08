# Proyecto ProgRed - Clínica Médica Xalapa

Servidor central de archivos y expedientes para una clínica ficticia,
con autenticación por usuario y rol (Programación de Redes, NRC 18985).
Equipo: Martín Gabriel León Alanís, Johann Osvaldo Martínez Contreras,
Kevin Isaac Huesca de los Santos.

Clínica Médica Xalapa es ficticia y todos los datos son sintéticos.
No es un expediente clínico electrónico real. Se citan como referencia
la NOM-004-SSA3-2012 (expediente clínico) y la NOM-024-SSA3-2012
(intercambio de información en salud), sin pretender cumplimiento
certificado.

## Cómo correr

Servidor (en un equipo de la LAN):

```
python3 servidor.py          # escucha en 0.0.0.0:5000
python3 servidor.py 5001     # otro puerto
```

Cliente gráfico (en el equipo de cada trabajador de la clínica):

```
python3 cliente_gui.py                 # se conecta a 127.0.0.1:5000
python3 cliente_gui.py 192.168.1.10 5000
```

La GUI es el cliente principal. Tiene login y pestañas para Pacientes,
Radiología, Mis archivos, Compartida y Bandeja. Las respuestas se
muestran en lenguaje claro y hay un panel de registro con el resumen
de cada acción.

Cliente de consola (legacy, solo para pruebas):

```
python3 cliente.py           # se conecta a 127.0.0.1:5000
python3 cliente.py 192.168.1.10 5000
```

El cliente de consola es interactivo: escribe los comandos del
protocolo y muestra la respuesta JSON del servidor. Para `upload`
busca el archivo local en el directorio desde donde corres
`cliente.py`; las descargas se guardan ahí.

## Cuentas

| usuario       | contraseña   | rol        | área                      |
|---------------|--------------|------------|---------------------------|
| dr.ramirez    | ramirez123   | medico     | Medicina Interna          |
| dr.garcia     | garcia123    | medico     | Pediatría                 |
| dr.nuevo      | nuevo123     | medico     | Medicina Interna          |
| dra.lopez     | lopez123     | medico     | Urgencias                 |
| rad.hernandez | hernandez123 | radiologia | Imagenología y Radiología |
| enf.torres    | torres123    | enfermeria | Enfermería                |
| adm.solis     | solis123     | recepcion  | Admisión y Recepción      |

Nota: son 7 cuentas (3 médicos originales más 4 cuentas nuevas:
urgencias, radiología, enfermería y recepción).

Las contraseñas se guardan en `usuarios.csv` como resumen con sal
(PBKDF2-HMAC-SHA256), nunca en texto claro. La carpeta privada de
cada usuario (`usuarios/<usuario>/`) se crea en su primer login,
con `expedientes/` y `recibidos/` adentro.

## Áreas de la clínica

`areas` devuelve las 11 áreas: Dirección General, Admisión y
Recepción, Urgencias, Medicina Interna, Pediatría, Cirugía,
Imagenología y Radiología, Laboratorio Clínico, Enfermería,
Farmacia y Archivo Clínico. Cada área trae su responsable o rol
y su función en una frase.

## Estructura

```
proyecto/
  servidor.py       servidor TCP con un hilo por cliente
  cliente_gui.py    cliente gráfico principal (tkinter, solo estándar)
  cliente.py        cliente de consola legacy para pruebas
  usuarios.csv      base de usuarios (usuario,hash,rol,area)
  pacientes.csv     pacientes sintéticos (id,nombre,edad,sexo,area,medico_asignado,estado)
  estudios.csv      registro de estudios enviados (id,paciente_id,tipo,archivo,medico_destino,enviado_por,fecha,estado)
  usuarios/         carpetas privadas, una por usuario (expedientes/ y recibidos/)
  compartida/       carpeta compartida: protocolos/, guias/,
                    radiologia/ (con ordenes/), interconsultas/
```

Archivos semilla en la carpeta compartida (texto, no binarios
inventados): `protocolos/protocolo-triage-urgencias.txt`,
`guias/guia-interconsulta.txt` y
`radiologia/rx-torax-P-001.txt` (estudio simulado; en un sistema
real sería un archivo DICOM).

## Flujo hospitalario: orden, adquisición, envío, bandeja, expediente

El flujo está inspirado en RIS/PACS: orden (como HL7), adquisición
del estudio (como DICOM), archivo y distribución, e informe al
expediente. Aquí todo es simulado con archivos de texto.

1. Orden: el médico asignado pide el estudio con
   `solicitar_estudio <paciente_id> <tipo>`. La orden queda en
   `compartida/radiologia/ordenes/orden-<paciente>-<tipo>.txt`.
2. Adquisición: Radiología toma el estudio y lo sube con
   `upload compartida radiologia/<archivo>`.
3. Envío: Radiología lo entrega con
   `enviar_estudio <paciente_id> <archivo> <medico_destino>`.
   El archivo se copia a `usuarios/<medico>/recibidos/` y a
   `usuarios/<medico>/expedientes/<paciente_id>/`, y se registra
   una fila en `estudios.csv` con estado Entregado.
4. Bandeja: el médico ve lo que le enviaron con `bandeja`.
5. Expediente: el médico consulta `expediente <paciente_id>` y ve
   la ficha del paciente, sus estudios registrados y los archivos
   de su carpeta de expediente. También puede agregar notas con
   `nota <paciente_id> <texto>` y pedir interconsultas con
   `interconsulta <paciente_id> <medico_destino> <mensaje>`, que
   quedan en `compartida/interconsultas/`.

Ejemplo completo (P-005, Carmen Ruiz, Urgencias):

```
login dra.lopez lopez123
solicitar_estudio P-005 radiografia-torax
login rad.hernandez hernandez123
upload compartida radiologia/rx-torax-P-005.txt <tamaño>
enviar_estudio P-005 rx-torax-P-005.txt dra.lopez
login dra.lopez lopez123
bandeja
expediente P-005
```

## Reglas de acceso

- `pacientes`: lo pueden listar medico, enfermeria, radiologia y
  recepcion. Recepción ve solo la lista básica, sin expediente.
- `expediente`: solo el médico asignado del paciente; radiología
  solo si tiene un estudio registrado de ese paciente; enfermería
  (servicio transversal que apoya en todas las áreas). Recepción
  siempre recibe 403. Paciente inexistente: 404.
- `solicitar_estudio`, `nota` (con enfermería) e `interconsulta`:
  solo el médico asignado del paciente.
- `enviar_estudio`: solo el rol radiologia, y el médico destino
  debe existir, ser medico y ser el médico asignado del paciente.
- Archivos: cada usuario solo entra a su carpeta privada; salir
  del ámbito con `..` da 403.

## Comandos

Sesión y usuarios: `login`, `whoami`, `passch`, `userch`, `add`,
`del`, `exit`.
Clínica: `areas`, `pacientes`, `expediente <id>`,
`solicitar_estudio <paciente_id> <tipo>`,
`enviar_estudio <paciente_id> <archivo> <medico_destino>`,
`bandeja`, `nota <paciente_id> <texto>`,
`interconsulta <paciente_id> <medico_destino> <mensaje>`.
Archivos: `ls privada|compartida [ruta]`, `mkdir`, `upload`,
`download`, `rm`.

Una línea por comando, respuestas JSON de una línea. Códigos:
200 OK, 201 creado/listo, 400 sintaxis, 401 sin sesión o
credenciales incorrectas, 403 fuera de ámbito, 404 inexistente.

## Pruebas

Las 9 pruebas se corren con:

```
python3 correr_pruebas.py        # puerto 5001 por defecto
```

El log queda en `pruebas/resultado-pruebas-AAAAMMDD-HHMMSS.log`.
Última corrida: 9/9 el 2026-12-07 (log
`pruebas/resultado-pruebas-20261208-013534.log`). El detalle de
cada prueba está en `TEST_CHECKLIST.md`.
