# correr_pruebas.py — Ejecuta las 9 pruebas formales del proyecto ProgRed
# contra servidor.py y guarda un registro fechado en pruebas/.
#
# Uso:  python3 correr_pruebas.py [puerto]
# Levanta el servidor en el puerto indicado (5001 por defecto, para no
# chocar con el 5000), corre las 9 pruebas del TEST_CHECKLIST.md y deja
# un log con hora en pruebas/resultado-pruebas-AAAAMMDD-HHMMSS.log.
# Las capturas de pantalla siguen siendo trabajo del equipo: este script
# verifica el comportamiento, no sustituye la evidencia fotográfica.

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
PUERTO = int(sys.argv[1]) if len(sys.argv) > 1 else 5001
HOST = "127.0.0.1"

resultados = []
log_lineas = []


def registrar(nombre, ok, detalle=""):
    marca = "OK  " if ok else "FALLA"
    linea = f"[{marca}] {nombre}" + (f" — {detalle}" if detalle else "")
    resultados.append(ok)
    log_lineas.append(linea)
    print(linea, flush=True)


class Cliente:
    """Cliente mínimo del protocolo (una línea JSON por comando)."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((HOST, PUERTO))
        self.archivo = self.sock.makefile("rb")

    def cmd(self, linea):
        self.sock.sendall((linea + "\n").encode("utf-8"))
        resp = self.archivo.readline()
        if not resp:
            return None
        return json.loads(resp.decode("utf-8", errors="replace").strip())

    def upload(self, ambito, nombre, datos):
        self.sock.sendall(f"upload {ambito} {nombre} {len(datos)}\n".encode("utf-8"))
        resp = self.archivo.readline()
        if not resp:
            return None
        r = json.loads(resp.decode("utf-8", errors="replace").strip())
        if r.get("codigo") == 201:
            self.sock.sendall(datos)
            resp2 = self.archivo.readline()
            if not resp2:
                return None
            return json.loads(resp2.decode("utf-8", errors="replace").strip())
        return r

    def download(self, ambito, nombre):
        self.sock.sendall(f"download {ambito} {nombre}\n".encode("utf-8"))
        resp = self.archivo.readline()
        if not resp:
            return None, None
        r = json.loads(resp.decode("utf-8", errors="replace").strip())
        if r.get("codigo") == 200 and "tamano" in r:
            datos = b""
            while len(datos) < r["tamano"]:
                trozo = self.archivo.read(r["tamano"] - len(datos))
                if not trozo:
                    break
                datos += trozo
            return r, datos
        return r, None

    def cerrar(self):
        try:
            self.sock.close()
        except OSError:
            pass


def esperar_servidor(segundos=10):
    for _ in range(segundos * 10):
        try:
            s = socket.create_connection((HOST, PUERTO), timeout=1)
            s.close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def main():
    inicio = datetime.now()
    log_lineas.append(f"Pruebas ProgRed — {inicio:%Y-%m-%d %H:%M:%S} — puerto {PUERTO}")
    log_lineas.append("")

    servidor = subprocess.Popen(
        [sys.executable, os.path.join(BASE, "servidor.py"), str(PUERTO)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not esperar_servidor():
            registrar("Servidor arranca", False, "no respondió en 10 s")
            return
        log_lineas.append("[OK  ] Servidor arranca")

        # ---- Prueba 1: autenticación correcta ----
        c = Cliente()
        r = c.cmd("login dr.ramirez ramirez123")
        ok = r and r.get("codigo") == 200 and r.get("usuario") == "dr.ramirez"
        r2 = c.cmd("whoami")
        ok = ok and r2 and r2.get("codigo") == 200 and r2.get("usuario") == "dr.ramirez"
        r3 = c.cmd("ls privada")
        ok = ok and r3 and r3.get("codigo") == 200
        registrar("Prueba 1 — Autenticación correcta (login, whoami, ls privada)", bool(ok),
                  f"login={r} whoami={r2} ls={r3 and r3.get('codigo')}")
        c.cerrar()

        # ---- Prueba 2: contraseña incorrecta y sin sesión ----
        c = Cliente()
        r1 = c.cmd("ls privada")
        r2 = c.cmd("login dr.ramirez contrasena-mala")
        r3 = c.cmd("ls privada")
        ok = all(x and x.get("codigo") == 401 for x in (r1, r2, r3))
        registrar("Prueba 2 — Sin sesión y contraseña mala dan 401", bool(ok),
                  f"sin-sesion={r1 and r1.get('codigo')} mala={r2 and r2.get('codigo')} despues={r3 and r3.get('codigo')}")
        c.cerrar()

        # ---- Prueba 3: carpeta privada creada en primer login ----
        ruta_nuevo = os.path.join(BASE, "usuarios", "dr.nuevo")
        if os.path.isdir(ruta_nuevo):
            shutil.rmtree(ruta_nuevo)
        c = Cliente()
        r = c.cmd("login dr.nuevo nuevo123")
        r2 = c.cmd("ls privada")
        existe = os.path.isdir(ruta_nuevo)
        ok = r and r.get("codigo") == 200 and r2 and r2.get("codigo") == 200 and existe
        registrar("Prueba 3 — Carpeta privada creada en primer login", bool(ok),
                  f"carpeta_existe={existe} ls={r2 and r2.get('codigo')} elementos={r2 and len(r2.get('elementos', []))}")
        c.cerrar()

        # ---- Prueba 4: control de acceso a carpeta ajena ----
        c = Cliente()
        c.cmd("login dr.ramirez ramirez123")
        r1 = c.cmd("ls privada ../dr.garcia")
        r2, _ = c.download("privada", "../dr.garcia/archivo.pdf")
        ok = r1 and r1.get("codigo") == 403 and r2 and r2.get("codigo") == 403
        registrar("Prueba 4 — Acceso a carpeta ajena denegado (403)", bool(ok),
                  f"ls={r1 and r1.get('codigo')} download={r2 and r2.get('codigo')}")
        c.cerrar()

        # ---- Prueba 5: carpeta compartida entre médicos ----
        datos5 = os.urandom(1024)
        c = Cliente()
        c.cmd("login dr.ramirez ramirez123")
        r_up = c.upload("compartida", "protocolo-clinico.pdf", datos5)
        c.cerrar()
        c2 = Cliente()
        c2.cmd("login dr.garcia garcia123")
        r_ls = c2.cmd("ls compartida")
        nombres = [e["nombre"] for e in r_ls.get("elementos", [])] if r_ls else []
        r_dl, datos_dl = c2.download("compartida", "protocolo-clinico.pdf")
        ok = (r_up and r_up.get("codigo") == 200
              and "protocolo-clinico.pdf" in nombres
              and datos_dl == datos5)
        registrar("Prueba 5 — Compartida: subida, lista y descarga íntegra", bool(ok),
                  f"upload={r_up and r_up.get('codigo')} en_lista={'protocolo-clinico.pdf' in nombres} bytes_ok={datos_dl == datos5}")
        c2.cerrar()

        # ---- Prueba 6: transferencia a privada con verificación de tamaño ----
        datos6 = os.urandom(20480)
        c = Cliente()
        c.cmd("login dr.ramirez ramirez123")
        r_up = c.upload("privada", "horario-personal.pdf", datos6)
        r_ls = c.cmd("ls privada")
        r_dl, datos_dl = c.download("privada", "horario-personal.pdf")
        ok = (r_up and r_up.get("codigo") == 200
              and r_ls and r_ls.get("codigo") == 200
              and datos_dl == datos6)
        registrar("Prueba 6 — Subida a privada con tamaño verificado (20480 B)", bool(ok),
                  f"upload={r_up and r_up.get('codigo')} descarga_ok={datos_dl == datos6}")
        c.cerrar()

        # ---- Prueba 7: concurrencia (3+ clientes simultáneos) ----
        errores = []

        def trabajador(usuario, password):
            try:
                cl = Cliente()
                cl.cmd(f"login {usuario} {password}")
                for _ in range(3):
                    for comando in ("whoami", "ls privada", "ls compartida", "areas", "pacientes"):
                        r = cl.cmd(comando)
                        if not r or r.get("codigo") != 200:
                            errores.append(f"{usuario}: {comando} -> {r}")
                cl.cerrar()
            except OSError as e:
                errores.append(f"{usuario}: {e}")

        hilos = [
            threading.Thread(target=trabajador, args=("dr.ramirez", "ramirez123")),
            threading.Thread(target=trabajador, args=("dr.garcia", "garcia123")),
            threading.Thread(target=trabajador, args=("dr.nuevo", "nuevo123")),
        ]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        c4 = Cliente()
        r4 = c4.cmd("login dr.ramirez ramirez123")
        ok = not errores and r4 and r4.get("codigo") == 200
        registrar("Prueba 7 — Concurrencia: 3 clientes en paralelo + 4.º conecta", bool(ok),
                  f"errores={errores[:2] if errores else 'ninguno'} cuarto={r4 and r4.get('codigo')}")
        c4.cerrar()

        # ---- Prueba 8: tolerancia a fallos (desconexión a mitad de subida) ----
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((HOST, PUERTO))
        f = s.makefile("rb")
        s.sendall(b"login dr.ramirez ramirez123\n")
        f.readline()
        s.sendall(b"upload privada archivo-grande.bin 10485760\n")
        resp = f.readline()
        listo = b"201" in resp if resp else False
        s.sendall(os.urandom(4096))  # solo una parte de los 10 MB
        s.close()  # desconexión a mitad de la transferencia
        time.sleep(0.5)
        c = Cliente()
        c.cmd("login dr.garcia garcia123")
        r_ls = c.cmd("ls compartida")
        r_areas = c.cmd("areas")
        r_pac = c.cmd("pacientes")
        parcial = os.path.exists(os.path.join(BASE, "usuarios", "dr.ramirez", "archivo-grande.bin"))
        ok = (listo and r_ls and r_ls.get("codigo") == 200
              and r_areas and r_areas.get("codigo") == 200
              and r_pac and r_pac.get("codigo") == 200 and not parcial)
        registrar("Prueba 8 — Desconexión a mitad de subida no deja archivo parcial", bool(ok),
                  f"listo={listo} ls={r_ls and r_ls.get('codigo')} areas={r_areas and r_areas.get('codigo')} pacientes={r_pac and r_pac.get('codigo')} parcial={parcial}")
        c.cerrar()

        # ---- Prueba 9: flujo hospitalario completo ----
        # dra.lopez solicita estudio para P-005; rad.hernandez sube el
        # estudio a compartida/radiologia y lo envía a dra.lopez; ella lo
        # ve en bandeja y en el expediente de P-005. Accesos denegados:
        # rad.hernandez no ve el expediente de P-003 y adm.solis no ve
        # ningún expediente. areas devuelve las 11 áreas.
        detalles9 = {}
        c = Cliente()
        c.cmd("login dra.lopez lopez123")
        r_ord = c.cmd("solicitar_estudio P-005 radiografia-torax")
        detalles9["solicitar_estudio"] = r_ord and r_ord.get("codigo")
        orden_existe = os.path.exists(
            os.path.join(BASE, "compartida", "radiologia", "ordenes",
                         "orden-P-005-radiografia-torax.txt"))
        detalles9["orden_existe"] = orden_existe
        c.cerrar()

        c = Cliente()
        c.cmd("login rad.hernandez hernandez123")
        datos_rx = "Estudio simulado de radiografia de torax para P-005.\n".encode("utf-8")
        r_up = c.upload("compartida", "radiologia/rx-torax-P-005.txt", datos_rx)
        detalles9["upload_rx"] = r_up and r_up.get("codigo")
        r_env = c.cmd("enviar_estudio P-005 rx-torax-P-005.txt dra.lopez")
        detalles9["enviar_estudio"] = r_env and r_env.get("codigo")
        r_exp_rad = c.cmd("expediente P-003")
        detalles9["rad_expediente_P-003"] = r_exp_rad and r_exp_rad.get("codigo")
        c.cerrar()

        c = Cliente()
        c.cmd("login dra.lopez lopez123")
        r_band = c.cmd("bandeja")
        en_bandeja = any(
            e["nombre"] == "rx-torax-P-005.txt"
            for e in (r_band.get("elementos", []) if r_band else [])
        )
        detalles9["en_bandeja"] = en_bandeja
        r_exp = c.cmd("expediente P-005")
        en_exp_estudios = any(
            e["archivo"] == "rx-torax-P-005.txt"
            for e in (r_exp.get("estudios", []) if r_exp else [])
        )
        en_exp_archivos = "rx-torax-P-005.txt" in (r_exp.get("archivos", []) if r_exp else [])
        detalles9["expediente_P-005"] = r_exp and r_exp.get("codigo")
        detalles9["en_exp_estudios"] = en_exp_estudios
        detalles9["en_exp_archivos"] = en_exp_archivos
        c.cerrar()

        c = Cliente()
        c.cmd("login adm.solis solis123")
        r_exp_adm = c.cmd("expediente P-005")
        detalles9["adm_expediente_P-005"] = r_exp_adm and r_exp_adm.get("codigo")
        r_areas = c.cmd("areas")
        detalles9["areas"] = r_areas and r_areas.get("codigo")
        detalles9["num_areas"] = len(r_areas.get("areas", [])) if r_areas else 0
        c.cerrar()

        ok = (
            detalles9["solicitar_estudio"] == 201
            and detalles9["orden_existe"]
            and detalles9["upload_rx"] == 200
            and detalles9["enviar_estudio"] == 200
            and detalles9["rad_expediente_P-003"] == 403
            and detalles9["en_bandeja"]
            and detalles9["expediente_P-005"] == 200
            and detalles9["en_exp_estudios"]
            and detalles9["en_exp_archivos"]
            and detalles9["adm_expediente_P-005"] == 403
            and detalles9["areas"] == 200
            and detalles9["num_areas"] == 11
        )
        registrar("Prueba 9 — Flujo hospitalario: orden, envío, bandeja, expediente y accesos 403", bool(ok),
                  str(detalles9))
    finally:
        servidor.terminate()
        try:
            servidor.wait(timeout=5)
        except subprocess.TimeoutExpired:
            servidor.kill()

    total = len(resultados)
    pasaron = sum(1 for x in resultados if x)
    resumen = f"\nResumen: {pasaron}/{total} pruebas pasaron ({datetime.now():%Y-%m-%d %H:%M:%S})"
    log_lineas.append(resumen)
    print(resumen)

    carpeta = os.path.join(BASE, "pruebas")
    os.makedirs(carpeta, exist_ok=True)
    ruta_log = os.path.join(carpeta, f"resultado-pruebas-{inicio:%Y%m%d-%H%M%S}.log")
    with open(ruta_log, "w", encoding="utf-8") as f:
        f.write("\n".join(log_lineas) + "\n")
    print(f"Log guardado en: {ruta_log}")


if __name__ == "__main__":
    main()
