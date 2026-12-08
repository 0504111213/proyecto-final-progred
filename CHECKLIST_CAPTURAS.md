# Checklist de capturas fechadas - ProgRed (lo que falta para cerrar)

> Las 9 pruebas ya pasaron 9/9 en la versión hospitalaria (corrida 2026-12-07, log en `pruebas/resultado-pruebas-20261208-013534.log`). Lo que queda del equipo: las capturas fechadas en los espacios reservados de evidencia y los commits de Johann y Kevin para la Tabla 4. El proyecto ya no usa comandos de monitoreo.

## Antes de capturar

1. Terminal 1: `cd ~/workspace/progred/proyecto && python3 servidor.py` debe imprimir `Servidor ProgRed escuchando en 0.0.0.0:5000` y `Usuarios cargados: 7`.
2. Terminal 2 (cliente gráfico, el principal): `cd ~/workspace/progred/proyecto && python3 cliente_gui.py`. El cliente de consola (`cliente.py`) queda solo para pruebas.
3. Archivos de prueba (misma carpeta del cliente):
   ```
   head -c 20480 /dev/urandom > horario-personal.pdf
   head -c 1024 /dev/urandom > protocolo-clinico.pdf
   head -c 10485760 /dev/urandom > archivo-grande.bin
   ```
4. Cada captura debe mostrar fecha/hora visibles (terminal con `date` al inicio o reloj del sistema en pantalla). Nombrarlas por prueba: `captura-prueba-01.png`, etc.

## Capturas por espacio de evidencia del Doc

Bloques 1, 2, 4:

- [ ] Prueba 1 - Autenticación correcta: `login dr.ramirez ramirez123`, `whoami`, `ls privada` con respuesta 200.
- [ ] Prueba 2 - Contraseña incorrecta y operación sin sesión: tres errores 401.
- [ ] Prueba 4 - Control de acceso a carpeta ajena: error 403 en `ls privada ../dr.garcia` y en el download.

Bloques 3, 5, 6, 7:

- [ ] Prueba 3 - Carpeta privada creada en primer login: `login dr.nuevo nuevo123`, `ls privada` vacío 200, y en el servidor `ls usuarios/dr.nuevo/` existente.
- [ ] Prueba 5 - Carpeta compartida: upload de dr.ramirez (`protocolo-clinico.pdf` 1024) y ls/download desde dr.garcia.
- [ ] Prueba 6 - Transferencia a carpeta privada: upload de `horario-personal.pdf` 20480, `ls privada`, download y `stat -c%s` mostrando 20480.
- [ ] Prueba 7 - Concurrencia: 3 clientes simultáneos con `whoami`, `ls privada`, `ls compartida`, `areas`, `pacientes`, más un 4º cliente nuevo después.

Bloques 8, 9:

- [ ] Prueba 8 - Tolerancia a fallos: upload de `archivo-grande.bin` interrumpido a mitad, luego cliente B con `ls compartida`, `areas` y `pacientes` respondiendo, y verificación en servidor de que no quedó archivo parcial.
- [ ] Prueba 9 - Flujo hospitalario: `solicitar_estudio P-005 radiografia-torax` (201), subida y `enviar_estudio` a dra.lopez (200), `bandeja` y `expediente P-005` con el estudio, `expediente P-003` como rad.hernandez (403), `expediente P-005` como adm.solis (403) y `areas` con 11 áreas.

## Tabla 4 (commits del equipo)

- [ ] Johann: al menos un commit suyo en el repo (https://github.com/0504111213/proyecto-final-progred) para que la Tabla 4 refleje su trabajo.
- [ ] Kevin: ídem.
- [ ] Verificar antes de entregar que `git log` del repo muestra commits de los tres.

## Cierre

- [ ] Pegar cada captura en su espacio reservado del Doc "Proyecto final ProgRed" (carpeta "Proyectos 5to").
- [ ] Confirmar que la Tabla 5 siga diciendo 9/9 con la corrida del 2026-12-07.
- [ ] Revisar Actividad #3 (vence también 01/dic, 10 pts) - no confundirla con el proyecto final.
