# servidor.py — Servidor central de la Clínica Médica Xalapa (ProgRed, NRC 18985)
# Equipo: Martín Gabriel León Alanís, Johann Osvaldo Martínez Contreras,
#         Kevin Isaac Huesca de los Santos
#
# Clínica ficticia con datos sintéticos. No es un expediente clínico
# electrónico real. Se citan como referencia la NOM-004-SSA3-2012
# (expediente clínico) y la NOM-024-SSA3-2012 (intercambio de información
# en salud), sin pretender cumplimiento certificado.
#
# Uso: python3 servidor.py [puerto]
# Protocolo: una línea por comando (UTF-8), respuestas JSON de una línea.
# Códigos: 200 OK, 201 creado/listo, 400 sintaxis, 401 sin sesión/credenciales,
#          403 fuera de ámbito, 404 inexistente.
#
# Flujo hospitalario (simulado, inspirado en RIS/PACS):
#   orden (el médico solicita el estudio)
#   adquisición (radiología toma el estudio y lo sube a compartida/radiologia)
#   envío (radiología lo entrega al médico que lo pidió)
#   bandeja y expediente (el médico lo recibe y queda en el expediente)

import csv
import hashlib
import json
import os
import shutil
import socket
import sys
import threading
from datetime import datetime

HOST = "0.0.0.0"
PUERTO = 5000

BASE = os.path.dirname(os.path.abspath(__file__))
RUTA_CSV = os.path.join(BASE, "usuarios.csv")
RUTA_PACIENTES = os.path.join(BASE, "pacientes.csv")
RUTA_ESTUDIOS = os.path.join(BASE, "estudios.csv")
CARPETA_USUARIOS = os.path.join(BASE, "usuarios")
CARPETA_COMPARTIDA = os.path.join(BASE, "compartida")

candado_usuarios = threading.RLock()
candado_estudios = threading.Lock()
usuarios = {}

# 11 áreas de la clínica. Cada área trae responsable/rol y su función.
AREAS = [
    {"nombre": "Dirección General", "responsable": "Director General",
     "funcion": "Coordina la operación general de la clínica y sus áreas."},
    {"nombre": "Admisión y Recepción", "responsable": "Recepcionista",
     "funcion": "Registra la llegada de los pacientes y los canaliza al área que les toca."},
    {"nombre": "Urgencias", "responsable": "Médico de urgencias",
     "funcion": "Atiende pacientes con padecimientos que no pueden esperar."},
    {"nombre": "Medicina Interna", "responsable": "Médico internista",
     "funcion": "Diagnostica y da seguimiento a enfermedades de adultos."},
    {"nombre": "Pediatría", "responsable": "Pediatra",
     "funcion": "Atiende la salud de niñas y niños."},
    {"nombre": "Cirugía", "responsable": "Cirujano",
     "funcion": "Realiza procedimientos quirúrgicos programados y de urgencia."},
    {"nombre": "Imagenología y Radiología", "responsable": "Técnico radiólogo",
     "funcion": "Toma estudios de imagen y los entrega al médico que los solicitó."},
    {"nombre": "Laboratorio Clínico", "responsable": "Químico laboratorista",
     "funcion": "Procesa análisis de sangre, orina y otros estudios de laboratorio."},
    {"nombre": "Enfermería", "responsable": "Enfermera jefe",
     "funcion": "Apoya la atención de los pacientes en todas las áreas de la clínica."},
    {"nombre": "Farmacia", "responsable": "Farmacéutico",
     "funcion": "Dispensa los medicamentos recetados por los médicos."},
    {"nombre": "Archivo Clínico", "responsable": "Archivista clínico",
     "funcion": "Resguarda y organiza los expedientes de los pacientes."},
]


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
# Base de usuarios (CSV: usuario,hash,rol,area)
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
            escritor = csv.DictWriter(
                f, fieldnames=["usuario", "hash", "rol", "area"]
            )
            escritor.writeheader()
            for fila in usuarios.values():
                escritor.writerow(
                    {
                        "usuario": fila["usuario"],
                        "hash": fila["hash"],
                        "rol": fila.get("rol", "medico"),
                        "area": fila.get("area", "Medicina Interna"),
                    }
                )


# ---------------------------------------------------------------------------
# Pacientes y estudios (CSV sintéticos de la clínica)
# ---------------------------------------------------------------------------

def cargar_pacientes():
    pacientes = []
    if os.path.exists(RUTA_PACIENTES):
        with open(RUTA_PACIENTES, newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                pacientes.append(fila)
    return pacientes


def buscar_paciente(paciente_id):
    for fila in cargar_pacientes():
        if fila["id"] == paciente_id:
            return fila
    return None


def cargar_estudios():
    estudios = []
    if os.path.exists(RUTA_ESTUDIOS):
        with open(RUTA_ESTUDIOS, newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                estudios.append(fila)
    return estudios


def registrar_estudio(fila):
    with candado_estudios:
        existe = os.path.exists(RUTA_ESTUDIOS)
        with open(RUTA_ESTUDIOS, "a", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(
                f,
                fieldnames=[
                    "id", "paciente_id", "tipo", "archivo",
                    "medico_destino", "enviado_por", "fecha", "estado",
                ],
            )
            if not existe:
                escritor.writeheader()
            escritor.writerow(fila)


def tipo_desde_nombre(nombre):
    bajo = nombre.lower()
    if "torax" in bajo or "rx" in bajo or "radiografia" in bajo:
        return "Radiografia de torax"
    if "tomografia" in bajo or "tac" in bajo:
        return "Tomografia"
    if "resonancia" in bajo or "rm-" in bajo or bajo.startswith("rm"):
        return "Resonancia magnetica"
    if "ultrasonido" in bajo or "eco" in bajo:
        return "Ultrasonido"
    if "mamografia" in bajo:
        return "Mamografia"
    return "Estudio de imagen"


def puede_ver_expediente(sesion, paciente):
    """Reglas de acceso al expediente de un paciente."""
    rol = sesion.get("rol")
    usuario = sesion.get("usuario")
    if rol == "medico":
        return usuario == paciente["medico_asignado"]
    if rol == "radiologia":
        # Radiología lo ve solo si tiene un estudio registrado de ese paciente.
        return any(
            e["paciente_id"] == paciente["id"] and e["enviado_por"] == usuario
            for e in cargar_estudios()
        )
    if rol == "enfermeria":
        # Enfermería es un servicio transversal: apoya en todas las áreas.
        return True
    return False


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


def carpeta_usuario(usuario):
    """Crea (si falta) la carpeta privada con expedientes y recibidos."""
    base = os.path.join(CARPETA_USUARIOS, usuario)
    os.makedirs(os.path.join(base, "expedientes"), exist_ok=True)
    os.makedirs(os.path.join(base, "recibidos"), exist_ok=True)
    return base


def asegurar_estructura():
    os.makedirs(CARPETA_USUARIOS, exist_ok=True)
    os.makedirs(CARPETA_COMPARTIDA, exist_ok=True)
    for sub in (
        "protocolos",
        "guias",
        os.path.join("radiologia", "ordenes"),
        "interconsultas",
    ):
        os.makedirs(os.path.join(CARPETA_COMPARTIDA, sub), exist_ok=True)
    if not os.path.exists(RUTA_ESTUDIOS):
        with open(RUTA_ESTUDIOS, "w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(
                f,
                fieldnames=[
                    "id", "paciente_id", "tipo", "archivo",
                    "medico_destino", "enviado_por", "fecha", "estado",
                ],
            )
            escritor.writeheader()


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
        sesion["area"] = fila.get("area", "Medicina Interna")
        # La carpeta privada se crea en el primer login.
        carpeta_usuario(usuario)
        return {
            "estado": "OK",
            "codigo": 200,
            "mensaje": "conexion establecida",
            "usuario": usuario,
            "rol": sesion["rol"],
            "area": sesion["area"],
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
            "area": sesion.get("area", ""),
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
            usuarios[usuario] = {
                "usuario": usuario,
                "hash": hash_password(password),
                "rol": "medico",
                "area": "Medicina Interna",
            }
            guardar_usuarios()
        carpeta_usuario(usuario)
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

    # ----- áreas de la clínica -----
    if comando == "areas":
        if len(partes) != 1:
            return respuesta(400, "uso: areas"), False
        return {"estado": "OK", "codigo": 200, "areas": AREAS}, False

    # ----- pacientes -----
    if comando == "pacientes":
        if len(partes) != 1:
            return respuesta(400, "uso: pacientes"), False
        rol = sesion.get("rol")
        if rol not in ("medico", "enfermeria", "radiologia", "recepcion"):
            return respuesta(403, "tu rol no puede listar pacientes"), False
        lista = []
        for p in cargar_pacientes():
            if rol == "recepcion":
                # Recepción ve solo la lista básica, sin expediente.
                lista.append(
                    {
                        "id": p["id"],
                        "nombre": p["nombre"],
                        "edad": p["edad"],
                        "sexo": p["sexo"],
                        "area": p["area"],
                        "estado": p["estado"],
                    }
                )
            else:
                lista.append(dict(p))
        return {"estado": "OK", "codigo": 200, "pacientes": lista}, False

    if comando == "expediente":
        if len(partes) != 2:
            return respuesta(400, "uso: expediente <id>"), False
        paciente = buscar_paciente(partes[1])
        if paciente is None:
            return respuesta(404, "paciente no existe"), False
        if not puede_ver_expediente(sesion, paciente):
            return respuesta(403, "no tienes acceso a este expediente"), False
        estudios = [
            e for e in cargar_estudios() if e["paciente_id"] == paciente["id"]
        ]
        carpeta = os.path.join(
            CARPETA_USUARIOS,
            paciente["medico_asignado"],
            "expedientes",
            paciente["id"],
        )
        archivos = sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []
        return {
            "estado": "OK",
            "codigo": 200,
            "paciente": dict(paciente),
            "estudios": estudios,
            "archivos": archivos,
        }, False

    if comando == "solicitar_estudio":
        if len(partes) < 3:
            return respuesta(400, "uso: solicitar_estudio <paciente_id> <tipo>"), False
        paciente_id = partes[1]
        tipo = " ".join(partes[2:])
        paciente = buscar_paciente(paciente_id)
        if paciente is None:
            return respuesta(404, "paciente no existe"), False
        if sesion.get("rol") != "medico" or sesion["usuario"] != paciente["medico_asignado"]:
            return respuesta(403, "solo el medico asignado puede solicitar estudios"), False
        nombre_seguro = tipo.replace(" ", "-").replace("/", "-")
        ruta_orden = os.path.join(
            CARPETA_COMPARTIDA, "radiologia", "ordenes",
            f"orden-{paciente_id}-{nombre_seguro}.txt",
        )
        contenido = (
            "Orden de estudio - Clinica Medica Xalapa\n"
            f"Fecha: {ahora()}\n"
            f"Paciente: {paciente['id']} {paciente['nombre']}\n"
            f"Medico solicitante: {sesion['usuario']}\n"
            f"Tipo de estudio: {tipo}\n"
            "Estado: Pendiente\n"
        )
        with open(ruta_orden, "w", encoding="utf-8") as f:
            f.write(contenido)
        return {
            "estado": "OK",
            "codigo": 201,
            "mensaje": "orden de estudio creada",
            "paciente_id": paciente_id,
            "tipo": tipo,
            "orden": f"radiologia/ordenes/orden-{paciente_id}-{nombre_seguro}.txt",
        }, False

    if comando == "enviar_estudio":
        if len(partes) != 4:
            return respuesta(400, "uso: enviar_estudio <paciente_id> <archivo> <medico_destino>"), False
        paciente_id, archivo_nombre, medico_destino = partes[1], partes[2], partes[3]
        if sesion.get("rol") != "radiologia":
            return respuesta(403, "solo radiologia puede enviar estudios"), False
        if "/" in archivo_nombre or "\\" in archivo_nombre or ".." in archivo_nombre:
            return respuesta(403, "nombre de archivo no valido"), False
        paciente = buscar_paciente(paciente_id)
        if paciente is None:
            return respuesta(404, "paciente no existe"), False
        destino_fila = usuarios.get(medico_destino)
        if destino_fila is None:
            return respuesta(404, "medico destino no existe"), False
        if destino_fila.get("rol") != "medico":
            return respuesta(403, "el destino debe ser un medico"), False
        if paciente["medico_asignado"] != medico_destino:
            return respuesta(403, "el medico destino no es el medico asignado del paciente"), False
        origen = os.path.join(CARPETA_COMPARTIDA, "radiologia", archivo_nombre)
        if not os.path.isfile(origen):
            return respuesta(404, "el estudio no existe en compartida/radiologia"), False
        with open(origen, "rb") as f:
            datos = f.read()
        carpeta_usuario(medico_destino)
        carpeta_exp = os.path.join(
            CARPETA_USUARIOS, medico_destino, "expedientes", paciente_id
        )
        os.makedirs(carpeta_exp, exist_ok=True)
        for ruta in (
            os.path.join(CARPETA_USUARIOS, medico_destino, "recibidos", archivo_nombre),
            os.path.join(carpeta_exp, archivo_nombre),
        ):
            with open(ruta, "wb") as f:
                f.write(datos)
        estudios = cargar_estudios()
        nuevo_id = f"EST-{len(estudios) + 1:03d}"
        registrar_estudio(
            {
                "id": nuevo_id,
                "paciente_id": paciente_id,
                "tipo": tipo_desde_nombre(archivo_nombre),
                "archivo": archivo_nombre,
                "medico_destino": medico_destino,
                "enviado_por": sesion["usuario"],
                "fecha": ahora(),
                "estado": "Entregado",
            }
        )
        return {
            "estado": "OK",
            "codigo": 200,
            "mensaje": "estudio enviado al medico",
            "estudio_id": nuevo_id,
            "paciente_id": paciente_id,
            "archivo": archivo_nombre,
            "medico_destino": medico_destino,
        }, False

    if comando == "bandeja":
        if len(partes) != 1:
            return respuesta(400, "uso: bandeja"), False
        carpeta = os.path.join(CARPETA_USUARIOS, sesion["usuario"], "recibidos")
        os.makedirs(carpeta, exist_ok=True)
        elementos = []
        for nombre in sorted(os.listdir(carpeta)):
            ruta = os.path.join(carpeta, nombre)
            if os.path.isdir(ruta):
                elementos.append({"nombre": nombre, "tipo": "carpeta"})
            else:
                elementos.append(
                    {"nombre": nombre, "tipo": "archivo", "tamano": os.path.getsize(ruta)}
                )
        return {"estado": "OK", "codigo": 200, "elementos": elementos}, False

    if comando == "nota":
        if len(partes) < 3:
            return respuesta(400, "uso: nota <paciente_id> <texto>"), False
        paciente_id = partes[1]
        texto = " ".join(partes[2:])
        paciente = buscar_paciente(paciente_id)
        if paciente is None:
            return respuesta(404, "paciente no existe"), False
        rol = sesion.get("rol")
        es_medico_asignado = (
            rol == "medico" and sesion["usuario"] == paciente["medico_asignado"]
        )
        if not (es_medico_asignado or rol == "enfermeria"):
            return respuesta(403, "solo el medico asignado o enfermeria pueden agregar notas"), False
        carpeta_exp = os.path.join(
            CARPETA_USUARIOS,
            paciente["medico_asignado"],
            "expedientes",
            paciente_id,
        )
        os.makedirs(carpeta_exp, exist_ok=True)
        ruta_notas = os.path.join(carpeta_exp, "notas.txt")
        with open(ruta_notas, "a", encoding="utf-8") as f:
            f.write(f"[{ahora()}] {sesion['usuario']} ({rol}): {texto}\n")
        return {
            "estado": "OK",
            "codigo": 201,
            "mensaje": "nota agregada al expediente",
            "paciente_id": paciente_id,
        }, False

    if comando == "interconsulta":
        if len(partes) < 4:
            return respuesta(400, "uso: interconsulta <paciente_id> <medico_destino> <mensaje>"), False
        paciente_id, medico_destino = partes[1], partes[2]
        mensaje = " ".join(partes[3:])
        paciente = buscar_paciente(paciente_id)
        if paciente is None:
            return respuesta(404, "paciente no existe"), False
        if sesion.get("rol") != "medico" or sesion["usuario"] != paciente["medico_asignado"]:
            return respuesta(403, "solo el medico asignado puede pedir interconsulta"), False
        destino_fila = usuarios.get(medico_destino)
        if destino_fila is None:
            return respuesta(404, "medico destino no existe"), False
        if destino_fila.get("rol") != "medico":
            return respuesta(403, "el destino debe ser un medico"), False
        ruta = os.path.join(
            CARPETA_COMPARTIDA, "interconsultas",
            f"interconsulta-{paciente_id}-{medico_destino}.txt",
        )
        contenido = (
            "Interconsulta - Clinica Medica Xalapa\n"
            f"Fecha: {ahora()}\n"
            f"Paciente: {paciente['id']} {paciente['nombre']}\n"
            f"De: {sesion['usuario']}\n"
            f"Para: {medico_destino}\n"
            f"Mensaje: {mensaje}\n"
        )
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(contenido)
        return {
            "estado": "OK",
            "codigo": 201,
            "mensaje": "interconsulta creada",
            "paciente_id": paciente_id,
            "medico_destino": medico_destino,
        }, False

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
    sesion = {"autenticado": False, "usuario": None, "rol": None, "area": None}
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
    asegurar_estructura()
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
