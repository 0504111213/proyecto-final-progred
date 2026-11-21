# servidor.py — Servidor central tipo Active Directory (ProgRed, NRC 18985)
# Equipo: Martín Gabriel León Alanís, Johann Osvaldo Martínez Contreras,
#         Kevin Isaac Huesca de los Santos
#
# Uso: python3 servidor.py [puerto]
# Protocolo: una línea por comando (UTF-8), respuestas JSON de una línea.
# Códigos: 200 OK, 201 creado/listo, 400 sintaxis, 401 sin sesión/credenciales,
#          403 fuera de ámbito, 404 inexistente.

import csv
import hashlib
import json
import os
import platform
import shutil
import socket
import sys
import threading
from datetime import datetime

HOST = "0.0.0.0"
PUERTO = 5000

BASE = os.path.dirname(os.path.abspath(__file__))
RUTA_CSV = os.path.join(BASE, "usuarios.csv")
CARPETA_USUARIOS = os.path.join(BASE, "usuarios")
CARPETA_COMPARTIDA = os.path.join(BASE, "compartida")

candado_usuarios = threading.RLock()
usuarios = {}


def ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# Contraseñas: resumen con sal (PBKDF2-HMAC-SHA256), formato "sal$hash" en hex.
# ---------------------------------------------------------------------------

def hash_password(password, sal=None):
    if sal is None:
        sal = os.urandom(16)
    resumen = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), sal, 100_000)
    return sal.hex() + "$" + resumen.hex()


def verificar_password(password, almacenado):
    try:
        sal_hex, hash_hex = almacenado.split("$", 1)
        resumen = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(sal_hex), 100_000
        )
        return resumen.hex() == hash_hex
    except (ValueError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# Base de usuarios (CSV: usuario,hash,rol)
# ---------------------------------------------------------------------------

def cargar_usuarios():
    global usuarios
    usuarios = {}
    if os.path.exists(RUTA_CSV):
        with open(RUTA_CSV, newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                usuarios[fila["usuario"]] = fila


def guardar_usuarios():
    with candado_usuarios:
        with open(RUTA_CSV, "w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(f, fieldnames=["usuario", "hash", "rol"])
            escritor.writeheader()
            for fila in usuarios.values():
                escritor.writerow(
                    {"usuario": fila["usuario"], "hash": fila["hash"], "rol": fila["rol"]}
                )


# ---------------------------------------------------------------------------
# Utilidades de respuesta y rutas
# ---------------------------------------------------------------------------

def respuesta(codigo, mensaje="", **extra):
    estado = "OK" if codigo in (200, 201) else "ERROR"
    r = {"estado": estado, "codigo": codigo}
    if mensaje:
        r["mensaje"] = mensaje
    r.update(extra)
    return r


def base_ambito(ambito, sesion):
    if ambito == "privada":
        return os.path.join(CARPETA_USUARIOS, sesion["usuario"])
    if ambito == "compartida":
        return CARPETA_COMPARTIDA
    return None


def resolver_ruta(base, ruta_relativa):
    """Ruta absoluta confinada a 'base', o None si se sale del ámbito."""
    if ruta_relativa is None:
        ruta_relativa = ""
    base_abs = os.path.abspath(base)
    ruta_abs = os.path.abspath(os.path.join(base_abs, ruta_relativa))
    if ruta_abs == base_abs or ruta_abs.startswith(base_abs + os.sep):
        return ruta_abs
    return None


# ---------------------------------------------------------------------------
# Información de recursos (show / carac)
# ---------------------------------------------------------------------------

def info_cpu():
    datos = {"nucleos": os.cpu_count()}
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as f:
            for linea in f:
                if linea.startswith("model name"):
                    datos["modelo"] = linea.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    try:
        datos["carga"] = [round(x, 2) for x in os.getloadavg()]
    except (OSError, AttributeError):
        pass
    return datos


def info_ram():
    datos = {}
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for linea in f:
                clave, _, valor = linea.partition(":")
                if clave in ("MemTotal", "MemAvailable", "MemFree"):
                    datos[clave.lower()] = int(valor.split()[0])  # KB
    except OSError:
        pass
    return datos


def info_disk():
    uso = shutil.disk_usage("/")
    return {"total": uso.total, "usado": uso.used, "libre": uso.free}


# ---------------------------------------------------------------------------
# Procesamiento de comandos. Devuelve (respuesta_dict o None, cerrar_bool).
# ---------------------------------------------------------------------------

def procesar(linea, sesion, conexion, archivo):
    partes = linea.split()
    if not partes:
        return respuesta(400, "sintaxis invalida"), False
    comando = partes[0]

    # Sin sesión autenticada solo se acepta login (y exit para cerrar).
    if not sesion["autenticado"] and comando not in ("login", "exit"):
        return respuesta(401, "no autenticado"), False

    # ----- sesión y usuarios -----
    if comando == "exit":
        return {"estado": "OK", "codigo": 200, "mensaje": "sesion cerrada"}, True

    if comando == "login":
        if len(partes) != 3:
            return respuesta(400, "uso: login usuario password"), False
        usuario, password = partes[1], partes[2]
        fila = usuarios.get(usuario)
        if fila is None or not verificar_password(password, fila["hash"]):
            return respuesta(401, "credenciales incorrectas"), False
        sesion["autenticado"] = True
        sesion["usuario"] = usuario
        sesion["rol"] = fila.get("rol", "medico")
        # La carpeta privada se crea en el primer login.
        os.makedirs(os.path.join(CARPETA_USUARIOS, usuario), exist_ok=True)
        return {
            "estado": "OK",
            "codigo": 200,
            "mensaje": "conexion establecida",
            "usuario": usuario,
            "ambito_privado": "usuarios/" + usuario,
        }, False

    if comando == "whoami":
        if len(partes) != 1:
            return respuesta(400, "uso: whoami"), False
        return {
            "estado": "OK",
            "codigo": 200,
            "usuario": sesion["usuario"],
            "rol": sesion["rol"],
            "ambito_privado": "usuarios/" + sesion["usuario"],
        }, False

    if comando == "passch":
        if len(partes) != 3:
            return respuesta(400, "uso: passch usuario password"), False
        usuario, nuevo_password = partes[1], partes[2]
        with candado_usuarios:
            if usuario not in usuarios:
                return respuesta(404, "usuario no existe"), False
            usuarios[usuario]["hash"] = hash_password(nuevo_password)
            guardar_usuarios()
        return {"estado": "OK", "codigo": 200, "mensaje": "contrasena cambiada", "usuario": usuario}, False

    if comando == "userch":
        if len(partes) != 3:
            return respuesta(400, "uso: userch usuario newuser"), False
        usuario, nuevo = partes[1], partes[2]
        with candado_usuarios:
            if usuario not in usuarios:
                return respuesta(404, "usuario no existe"), False
            if nuevo in usuarios:
                return respuesta(400, "el usuario ya existe"), False
            fila = usuarios.pop(usuario)
            fila["usuario"] = nuevo
            usuarios[nuevo] = fila
            guardar_usuarios()
        origen = os.path.join(CARPETA_USUARIOS, usuario)
        destino = os.path.join(CARPETA_USUARIOS, nuevo)
        if os.path.isdir(origen) and not os.path.exists(destino):
            os.rename(origen, destino)
        return {"estado": "OK", "codigo": 200, "mensaje": "usuario renombrado", "usuario": nuevo}, False

    if comando == "add":
        if len(partes) != 3:
            return respuesta(400, "uso: add usuario password"), False
        usuario, password = partes[1], partes[2]
        with candado_usuarios:
            if usuario in usuarios:
                return respuesta(400, "el usuario ya existe"), False
            usuarios[usuario] = {"usuario": usuario, "hash": hash_password(password), "rol": "medico"}
            guardar_usuarios()
        os.makedirs(os.path.join(CARPETA_USUARIOS, usuario), exist_ok=True)
        return {"estado": "OK", "codigo": 201, "mensaje": "usuario creado", "usuario": usuario}, False

    if comando == "del":
        if len(partes) != 3:
            return respuesta(400, "uso: del usuario password"), False
        usuario, password = partes[1], partes[2]
        with candado_usuarios:
            fila = usuarios.get(usuario)
            if fila is None:
                return respuesta(404, "usuario no existe"), False
            if not verificar_password(password, fila["hash"]):
                return respuesta(401, "contrasena incorrecta"), False
            del usuarios[usuario]
            guardar_usuarios()
        return {"estado": "OK", "codigo": 200, "mensaje": "usuario eliminado", "usuario": usuario}, False

    # ----- monitoreo -----
    if comando == "show":
        if len(partes) != 2 or partes[1] not in ("cpu", "ram", "disk", "all"):
            return respuesta(400, "uso: show cpu|ram|disk|all"), False
        recurso = partes[1]
        datos = {}
        if recurso in ("cpu", "all"):
            datos["cpu"] = info_cpu()
        if recurso in ("ram", "all"):
            datos["ram"] = info_ram()
        if recurso in ("disk", "all"):
            datos["disk"] = info_disk()
        return {"estado": "OK", "codigo": 200, "recurso": recurso, "datos": datos}, False

    if comando == "carac":
        if len(partes) != 1:
            return respuesta(400, "uso: carac"), False
        datos = {
            "sistema": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "maquina": platform.machine(),
            "procesador": platform.processor(),
            "hostname": socket.gethostname(),
            "python": platform.python_version(),
        }
        return {"estado": "OK", "codigo": 200, "datos": datos}, False

    # ----- archivos -----
    if comando == "ls":
        if len(partes) not in (2, 3):
            return respuesta(400, "uso: ls privada|compartida [ruta]"), False
        ambito = partes[1]
        base = base_ambito(ambito, sesion)
        if base is None:
            return respuesta(400, "ambito debe ser privada o compartida"), False
        ruta_rel = partes[2] if len(partes) == 3 else ""
        destino = resolver_ruta(base, ruta_rel)
        if destino is None:
            return respuesta(403, "acceso denegado"), False
        if not os.path.exists(destino):
            return respuesta(404, "no existe"), False
        if not os.path.isdir(destino):
            return respuesta(400, "no es una carpeta"), False
        elementos = []
        for nombre in sorted(os.listdir(destino)):
            ruta_completa = os.path.join(destino, nombre)
            if os.path.isdir(ruta_completa):
                elementos.append({"nombre": nombre, "tipo": "carpeta"})
            else:
                elementos.append(
                    {"nombre": nombre, "tipo": "archivo", "tamano": os.path.getsize(ruta_completa)}
                )
        return {"estado": "OK", "codigo": 200, "ambito": ambito, "elementos": elementos}, False

    if comando == "mkdir":
        if len(partes) != 3:
            return respuesta(400, "uso: mkdir privada|compartida ruta"), False
        ambito, ruta_rel = partes[1], partes[2]
        base = base_ambito(ambito, sesion)
        if base is None:
            return respuesta(400, "ambito debe ser privada o compartida"), False
        destino = resolver_ruta(base, ruta_rel)
        if destino is None:
            return respuesta(403, "acceso denegado"), False
        os.makedirs(destino, exist_ok=True)
        return {"estado": "OK", "codigo": 201, "mensaje": "carpeta creada", "ambito": ambito, "nombre": ruta_rel}, False

    if comando == "upload":
        if len(partes) != 4:
            return respuesta(400, "uso: upload privada|compartida nombre tamaño"), False
        ambito, nombre = partes[1], partes[2]
        try:
            tamano = int(partes[3])
        except ValueError:
            return respuesta(400, "tamaño debe ser un numero"), False
        if tamano < 0:
            return respuesta(400, "tamaño invalido"), False
        base = base_ambito(ambito, sesion)
        if base is None:
            return respuesta(400, "ambito debe ser privada o compartida"), False
        destino = resolver_ruta(base, nombre)
        if destino is None:
            return respuesta(403, "acceso denegado"), False
        # Confirmar que está listo y recibir exactamente 'tamano' bytes.
        conexion.sendall(
            (json.dumps({"estado": "LISTO", "codigo": 201, "mensaje": f"envie {tamano} bytes"}) + "\n").encode("utf-8")
        )
        datos = b""
        try:
            while len(datos) < tamano:
                trozo = archivo.read(tamano - len(datos))
                if not trozo:
                    break
                datos += trozo
        except (ConnectionError, OSError):
            datos = b""
        if len(datos) < tamano:
            # Cliente desconectado a mitad: descartar, no dejar archivo parcial.
            return respuesta(400, "transferencia incompleta"), False
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(destino, "wb") as f:
            f.write(datos)
        return {
            "estado": "OK",
            "codigo": 200,
            "mensaje": "archivo guardado",
            "ambito": ambito,
            "nombre": nombre,
            "tamano": tamano,
        }, False

    if comando == "download":
        if len(partes) != 3:
            return respuesta(400, "uso: download privada|compartida nombre"), False
        ambito, nombre = partes[1], partes[2]
        base = base_ambito(ambito, sesion)
        if base is None:
            return respuesta(400, "ambito debe ser privada o compartida"), False
        origen = resolver_ruta(base, nombre)
        if origen is None:
            return respuesta(403, "acceso denegado"), False
        if not os.path.isfile(origen):
            return respuesta(404, "archivo no existe"), False
        with open(origen, "rb") as f:
            datos = f.read()
        cabecera = {
            "estado": "OK",
            "codigo": 200,
            "mensaje": "descargando",
            "ambito": ambito,
            "nombre": nombre,
            "tamano": len(datos),
        }
        conexion.sendall((json.dumps(cabecera) + "\n").encode("utf-8"))
        conexion.sendall(datos)
        return None, False  # ya se envió todo; no enviar respuesta adicional

    if comando == "rm":
        if len(partes) != 3:
            return respuesta(400, "uso: rm privada|compartida nombre"), False
        ambito, nombre = partes[1], partes[2]
        base = base_ambito(ambito, sesion)
        if base is None:
            return respuesta(400, "ambito debe ser privada o compartida"), False
        destino = resolver_ruta(base, nombre)
        if destino is None:
            return respuesta(403, "acceso denegado"), False
        if not os.path.exists(destino):
            return respuesta(404, "no existe"), False
        try:
            if os.path.isdir(destino):
                os.rmdir(destino)
            else:
                os.remove(destino)
        except OSError:
            return respuesta(400, "no se pudo eliminar (¿carpeta no vacía?)"), False
        return {"estado": "OK", "codigo": 200, "mensaje": "eliminado", "ambito": ambito, "nombre": nombre}, False

    return respuesta(400, "comando no reconocido"), False


# ---------------------------------------------------------------------------
# Atención por cliente (un hilo por conexión)
# ---------------------------------------------------------------------------

def atender_cliente(conexion, direccion):
    sesion = {"autenticado": False, "usuario": None, "rol": None}
    print(f"[{ahora()}] conexión de {direccion[0]}:{direccion[1]}", flush=True)
    try:
        with conexion:
            archivo = conexion.makefile("rb")
            while True:
                linea_bytes = archivo.readline()
                if not linea_bytes:
                    break  # cliente cerró la conexión
                linea = linea_bytes.decode("utf-8", errors="replace").strip()
                if not linea:
                    continue
                quien = sesion["usuario"] or "-"
                print(f"[{ahora()}] {quien} -> {linea}", flush=True)
                respuesta_dict, cerrar = procesar(linea, sesion, conexion, archivo)
                if respuesta_dict is not None:
                    conexion.sendall((json.dumps(respuesta_dict) + "\n").encode("utf-8"))
                if cerrar:
                    break
    except (ConnectionError, OSError) as e:
        print(f"[{ahora()}] conexión terminada con error: {e}", flush=True)
    finally:
        print(f"[{ahora()}] sesión cerrada: {direccion[0]}:{direccion[1]}", flush=True)


def main():
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else PUERTO
    os.makedirs(CARPETA_USUARIOS, exist_ok=True)
    os.makedirs(CARPETA_COMPARTIDA, exist_ok=True)
    cargar_usuarios()
    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    servidor.bind((HOST, puerto))
    servidor.listen()
    print(f"[{ahora()}] Servidor ProgRed escuchando en {HOST}:{puerto}", flush=True)
    print(f"[{ahora()}] Base: {BASE} (usuarios/ y compartida/)", flush=True)
    print(f"[{ahora()}] Usuarios cargados: {len(usuarios)}", flush=True)
    while True:
        conexion, direccion = servidor.accept()
        hilo = threading.Thread(target=atender_cliente, args=(conexion, direccion), daemon=True)
        hilo.start()


if __name__ == "__main__":
    main()
