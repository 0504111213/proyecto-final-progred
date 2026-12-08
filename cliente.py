# cliente.py — Cliente de consola para el servidor ProgRed
# Uso: python3 cliente.py [host] [puerto]
# Escribe comandos del protocolo; para upload/download maneja la
# transferencia de bytes automáticamente.
# Los archivos para subir se buscan en el directorio actual (donde corres
# cliente.py) y las descargas se guardan ahí mismo.

import json
import os
import socket
import sys

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PUERTO = int(sys.argv[2]) if len(sys.argv) > 2 else 5000


def leer_linea(archivo):
    datos = archivo.readline()
    if not datos:
        return None
    return datos.decode("utf-8", errors="replace").strip()


def main():
    print(f"Conectando a {HOST}:{PUERTO} ...")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as cliente:
        cliente.connect((HOST, PUERTO))
        print("Conectado. Escribe 'exit' para salir.")
        print(
            "Comandos: login, whoami, areas, pacientes, expediente, "
            "solicitar_estudio, enviar_estudio, bandeja, nota, interconsulta, "
            "ls, mkdir, upload, download, rm, passch, userch, add, del, exit"
        )
        archivo = cliente.makefile("rb")
        while True:
            try:
                linea = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not linea:
                continue
            partes = linea.split()
            comando = partes[0]

            if comando == "upload":
                if len(partes) != 4:
                    print("uso: upload privada|compartida nombre tamaño")
                    continue
                nombre, tamano_str = partes[2], partes[3]
                try:
                    tamano = int(tamano_str)
                except ValueError:
                    print("el tamaño debe ser un número")
                    continue
                if not os.path.isfile(nombre):
                    print(f"archivo local no encontrado: {nombre}")
                    continue
                with open(nombre, "rb") as f:
                    datos = f.read(tamano)
                if len(datos) < tamano:
                    print(f"el archivo local tiene {len(datos)} bytes, se anunciaron {tamano}")
                    continue
                cliente.sendall((linea + "\n").encode("utf-8"))
                resp = leer_linea(archivo)
                if resp is None:
                    print("conexión cerrada por el servidor")
                    break
                print(resp)
                try:
                    r = json.loads(resp)
                except json.JSONDecodeError:
                    continue
                if r.get("codigo") == 201:
                    cliente.sendall(datos)
                    resp2 = leer_linea(archivo)
                    if resp2 is None:
                        print("conexión cerrada por el servidor")
                        break
                    print(resp2)
                continue

            if comando == "download":
                cliente.sendall((linea + "\n").encode("utf-8"))
                resp = leer_linea(archivo)
                if resp is None:
                    print("conexión cerrada por el servidor")
                    break
                print(resp)
                try:
                    r = json.loads(resp)
                except json.JSONDecodeError:
                    continue
                if r.get("codigo") == 200 and "tamano" in r:
                    tamano = r["tamano"]
                    datos = b""
                    while len(datos) < tamano:
                        trozo = archivo.read(tamano - len(datos))
                        if not trozo:
                            break
                        datos += trozo
                    if len(datos) < tamano:
                        print(f"descarga incompleta: {len(datos)} de {tamano} bytes")
                        continue
                    nombre = partes[2] if len(partes) == 3 else "descarga.bin"
                    carpeta = os.path.dirname(nombre)
                    if carpeta:
                        os.makedirs(carpeta, exist_ok=True)
                    with open(nombre, "wb") as f:
                        f.write(datos)
                    print(f"archivo guardado: {nombre} ({len(datos)} bytes)")
                continue

            # Comandos normales: enviar y mostrar la respuesta JSON.
            cliente.sendall((linea + "\n").encode("utf-8"))
            resp = leer_linea(archivo)
            if resp is None:
                print("conexión cerrada por el servidor")
                break
            print(resp)
            if comando == "exit":
                break


if __name__ == "__main__":
    main()
