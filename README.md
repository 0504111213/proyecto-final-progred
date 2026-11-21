# Proyecto ProgRed — Servidor central tipo Active Directory

Servidor centralizado de archivos con autenticación tipo Active Directory
(Programación de Redes, NRC 18985). Equipo: Martín Gabriel León Alanís,
Johann Osvaldo Martínez Contreras, Kevin Isaac Huesca de los Santos.

## Cómo correr

Servidor (en un equipo de la LAN):

```
python3 servidor.py          # escucha en 0.0.0.0:5000
python3 servidor.py 5001     # otro puerto
```

Cliente (en el equipo de cada médico):

```
python3 cliente.py           # se conecta a 127.0.0.1:5000
python3 cliente.py 192.168.1.10 5000
```

El cliente es interactivo: escribe los comandos del protocolo y muestra la
respuesta JSON del servidor. Para `upload` busca el archivo local en el
directorio desde donde corres `cliente.py`; las descargas se guardan ahí.

## Cuentas de ejemplo

| usuario     | contraseña | rol    |
|-------------|------------|--------|
| dr.ramirez  | ramirez123 | medico |
| dr.garcia   | garcia123  | medico |
| dr.nuevo    | nuevo123   | medico |

Las contraseñas se guardan en `usuarios.csv` como resumen con sal
(PBKDF2-HMAC-SHA256), nunca en texto claro. La carpeta privada de cada
usuario (`usuarios/<usuario>/`) se crea en su primer login.

## Estructura

```
proyecto/
  servidor.py     servidor TCP con un hilo por cliente
  cliente.py      cliente de consola
  usuarios.csv    base de usuarios (usuario,hash,rol)
  usuarios/       carpetas privadas, una por usuario
  compartida/     carpeta compartida para todos los autenticados
```

## Comandos

`login`, `whoami`, `ls privada|compartida [ruta]`, `mkdir`, `upload`,
`download`, `rm`, `show cpu|ram|disk|all`, `carac`, `passch`, `userch`,
`add`, `del`, `exit`. Una línea por comando, respuestas JSON de una línea.
Códigos: 200 OK, 201 creado/listo, 400 sintaxis, 401 sin sesión o
credenciales incorrectas, 403 fuera de ámbito, 404 inexistente.

Las 9 pruebas de evaluación se corren con el checklist del equipo
(`TEST_CHECKLIST.md` en la carpeta del proyecto).
