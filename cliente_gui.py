# cliente_gui.py — Cliente gráfico de la Clínica Médica Xalapa (ProgRed)
# Uso: python3 cliente_gui.py [host] [puerto]
# Solo librería estándar: tkinter + ttk + sockets. Sin dependencias externas.
# Reutiliza la misma lógica de socket con upload/download que cliente.py.
# Las respuestas se muestran en lenguaje claro; el panel de registro
# muestra un resumen, no el JSON crudo en la cara del usuario.

import json
import os
import socket
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
PUERTO = int(sys.argv[2]) if len(sys.argv) > 2 else 5000


class Cliente:
    """Cliente mínimo del protocolo (una línea JSON por comando)."""

    def __init__(self, host, puerto):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((host, puerto))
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

    def upload_archivo(self, ambito, ruta_local, nombre_remoto):
        with open(ruta_local, "rb") as f:
            datos = f.read()
        return self.upload(ambito, nombre_remoto, datos)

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
            self.cmd("exit")
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def resumen_respuesta(resp):
    """Resumen en lenguaje claro de una respuesta del servidor."""
    if resp is None:
        return "Sin respuesta del servidor."
    codigo = resp.get("codigo")
    mensaje = resp.get("mensaje", "")
    if codigo in (200, 201):
        if mensaje:
            return f"Listo ({codigo}): {mensaje}"
        return f"Listo ({codigo})."
    return f"Error ({codigo}): {mensaje or 'revisa los datos e inténtalo de nuevo'}"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Clínica Médica Xalapa - Cliente")
        self.geometry("900x620")
        self.cliente = None
        self.usuario = ""
        self._construir_login()
        self._construir_principal()
        self.marco_principal.pack_forget()

    # ----- login -----
    def _construir_login(self):
        self.marco_login = ttk.Frame(self, padding=20)
        self.marco_login.pack(fill="both", expand=True)
        ttk.Label(self.marco_login, text="Clínica Médica Xalapa",
                  font=("TkDefaultFont", 16, "bold")).pack(pady=(10, 2))
        ttk.Label(self.marco_login,
                  text="Inicia sesión con tu cuenta de la clínica.").pack(pady=(0, 15))
        form = ttk.Frame(self.marco_login)
        form.pack()
        self.ent_host = self._campo(form, "Servidor:", HOST, 0)
        self.ent_puerto = self._campo(form, "Puerto:", str(PUERTO), 1)
        self.ent_usuario = self._campo(form, "Usuario:", "", 2)
        self.ent_clave = self._campo(form, "Contraseña:", "", 3, clave=True)
        ttk.Button(self.marco_login, text="Conectar",
                   command=self.conectar).pack(pady=15)
        self.lbl_login = ttk.Label(self.marco_login, text="")
        self.lbl_login.pack()
        ttk.Label(
            self.marco_login,
            text="Cuentas de ejemplo: dr.ramirez / ramirez123, "
                 "dra.lopez / lopez123, rad.hernandez / hernandez123, "
                 "enf.torres / torres123, adm.solis / solis123",
            wraplength=500).pack(pady=10)

    def _campo(self, padre, texto, valor, fila, clave=False):
        ttk.Label(padre, text=texto).grid(row=fila, column=0, sticky="e", padx=5, pady=4)
        entrada = ttk.Entry(padre, width=30, show="*" if clave else "")
        entrada.insert(0, valor)
        entrada.grid(row=fila, column=1, padx=5, pady=4)
        return entrada

    def conectar(self):
        host = self.ent_host.get().strip() or HOST
        try:
            puerto = int(self.ent_puerto.get().strip())
        except ValueError:
            self.lbl_login.config(text="El puerto debe ser un número.")
            return
        usuario = self.ent_usuario.get().strip()
        clave = self.ent_clave.get()
        if not usuario or not clave:
            self.lbl_login.config(text="Escribe usuario y contraseña.")
            return
        try:
            cliente = Cliente(host, puerto)
        except OSError as e:
            self.lbl_login.config(text=f"No se pudo conectar: {e}")
            return
        resp = cliente.cmd(f"login {usuario} {clave}")
        if not resp or resp.get("codigo") != 200:
            self.lbl_login.config(text=resumen_respuesta(resp))
            cliente.cerrar()
            return
        self.cliente = cliente
        self.usuario = usuario
        self.marco_login.pack_forget()
        self.marco_principal.pack(fill="both", expand=True)
        self.lbl_sesion.config(
            text=f"Sesión: {usuario} ({resp.get('rol', '')}, {resp.get('area', '')})")
        self.log(f"Conectado como {usuario}.")
        self.actualizar_pacientes()
        self.actualizar_radiologia()
        self.actualizar_privada()
        self.actualizar_compartida()
        self.actualizar_bandeja()

    # ----- ventana principal -----
    def _construir_principal(self):
        self.marco_principal = ttk.Frame(self, padding=10)
        self.lbl_sesion = ttk.Label(self.marco_principal, text="", font=("TkDefaultFont", 10, "bold"))
        self.lbl_sesion.pack(anchor="w")
        cuaderno = ttk.Notebook(self.marco_principal)
        cuaderno.pack(fill="both", expand=True, pady=5)

        self._pestana_pacientes(cuaderno)
        self._pestana_radiologia(cuaderno)
        self._pestana_privada(cuaderno)
        self._pestana_compartida(cuaderno)
        self._pestana_bandeja(cuaderno)

        ttk.Label(self.marco_principal, text="Registro:").pack(anchor="w")
        self.txt_log = tk.Text(self.marco_principal, height=6, state="disabled")
        self.txt_log.pack(fill="x")
        ttk.Button(self.marco_principal, text="Cerrar sesión",
                   command=self.cerrar_sesion).pack(pady=5)

    def log(self, texto):
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", texto + "\n")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def cerrar_sesion(self):
        if self.cliente:
            self.cliente.cerrar()
            self.cliente = None
        self.marco_principal.pack_forget()
        self.marco_login.pack(fill="both", expand=True)
        self.lbl_login.config(text="Sesión cerrada.")

    # ----- pestaña Pacientes -----
    def _pestana_pacientes(self, cuaderno):
        marco = ttk.Frame(cuaderno, padding=10)
        cuaderno.add(marco, text="Pacientes")
        cols = ("id", "nombre", "edad", "sexo", "area", "medico", "estado")
        self.tabla_pacientes = ttk.Treeview(marco, columns=cols, show="headings", height=10)
        for c in cols:
            self.tabla_pacientes.heading(c, text=c.capitalize())
            self.tabla_pacientes.column(c, width=100)
        self.tabla_pacientes.column("nombre", width=180)
        self.tabla_pacientes.pack(fill="both", expand=True)
        fila = ttk.Frame(marco)
        fila.pack(fill="x", pady=5)
        ttk.Button(fila, text="Actualizar lista",
                   command=self.actualizar_pacientes).pack(side="left", padx=3)
        ttk.Button(fila, text="Ver expediente",
                   command=self.ver_expediente).pack(side="left", padx=3)
        ttk.Label(fila, text="Tipo de estudio:").pack(side="left", padx=3)
        self.ent_tipo_estudio = ttk.Entry(fila, width=20)
        self.ent_tipo_estudio.insert(0, "radiografia-torax")
        self.ent_tipo_estudio.pack(side="left", padx=3)
        ttk.Button(fila, text="Solicitar estudio",
                   command=self.solicitar_estudio).pack(side="left", padx=3)
        fila2 = ttk.Frame(marco)
        fila2.pack(fill="x", pady=5)
        ttk.Label(fila2, text="Nota:").pack(side="left", padx=3)
        self.ent_nota = ttk.Entry(fila2, width=55)
        self.ent_nota.pack(side="left", padx=3)
        ttk.Button(fila2, text="Agregar nota",
                   command=self.agregar_nota).pack(side="left", padx=3)
        self.txt_expediente = tk.Text(marco, height=8)
        self.txt_expediente.pack(fill="both", expand=True)

    def paciente_seleccionado(self):
        sel = self.tabla_pacientes.selection()
        if not sel:
            messagebox.showinfo("Pacientes", "Selecciona un paciente de la lista.")
            return None
        return self.tabla_pacientes.item(sel[0])["values"][0]

    def actualizar_pacientes(self):
        if not self.cliente:
            return
        resp = self.cliente.cmd("pacientes")
        for item in self.tabla_pacientes.get_children():
            self.tabla_pacientes.delete(item)
        if not resp or resp.get("codigo") != 200:
            self.log("Pacientes: " + resumen_respuesta(resp))
            return
        for p in resp.get("pacientes", []):
            self.tabla_pacientes.insert("", "end", values=(
                p.get("id"), p.get("nombre"), p.get("edad"), p.get("sexo"),
                p.get("area"), p.get("medico_asignado", ""), p.get("estado")))
        self.log(f"Pacientes: {len(resp.get('pacientes', []))} en la lista.")

    def ver_expediente(self):
        pid = self.paciente_seleccionado()
        if not pid:
            return
        resp = self.cliente.cmd(f"expediente {pid}")
        self.txt_expediente.delete("1.0", "end")
        if not resp or resp.get("codigo") != 200:
            self.txt_expediente.insert("end", resumen_respuesta(resp))
            self.log(f"Expediente {pid}: " + resumen_respuesta(resp))
            return
        p = resp["paciente"]
        texto = (
            f"Expediente {p['id']}\n"
            f"Nombre: {p['nombre']}\n"
            f"Edad: {p['edad']}  Sexo: {p['sexo']}\n"
            f"Área: {p['area']}  Estado: {p['estado']}\n"
            f"Médico asignado: {p['medico_asignado']}\n\n"
            "Estudios registrados:\n"
        )
        for e in resp.get("estudios", []):
            texto += f"  {e['id']} {e['tipo']} ({e['archivo']}) - {e['estado']}\n"
        texto += "\nArchivos en el expediente:\n"
        for nombre in resp.get("archivos", []):
            texto += f"  {nombre}\n"
        self.txt_expediente.insert("end", texto)
        self.log(f"Expediente {pid} abierto.")

    def solicitar_estudio(self):
        pid = self.paciente_seleccionado()
        if not pid:
            return
        tipo = self.ent_tipo_estudio.get().strip()
        if not tipo:
            messagebox.showinfo("Solicitar estudio", "Escribe el tipo de estudio.")
            return
        resp = self.cliente.cmd(f"solicitar_estudio {pid} {tipo}")
        self.log(f"Solicitar estudio {pid} ({tipo}): " + resumen_respuesta(resp))
        if resp and resp.get("codigo") == 201:
            messagebox.showinfo("Solicitar estudio",
                                f"Orden creada para {pid}: {tipo}. Radiología la verá en órdenes.")

    def agregar_nota(self):
        pid = self.paciente_seleccionado()
        if not pid:
            return
        texto = self.ent_nota.get().strip()
        if not texto:
            messagebox.showinfo("Agregar nota", "Escribe la nota.")
            return
        resp = self.cliente.cmd(f"nota {pid} {texto}")
        self.log(f"Nota en {pid}: " + resumen_respuesta(resp))
        if resp and resp.get("codigo") == 201:
            self.ent_nota.delete(0, "end")
            messagebox.showinfo("Agregar nota", "Nota guardada en el expediente.")

    # ----- pestaña Radiología -----
    def _pestana_radiologia(self, cuaderno):
        marco = ttk.Frame(cuaderno, padding=10)
        cuaderno.add(marco, text="Radiología")
        ttk.Label(marco, text="Órdenes pendientes (compartida/radiologia/ordenes):").pack(anchor="w")
        self.lista_ordenes = tk.Listbox(marco, height=5)
        self.lista_ordenes.pack(fill="x")
        ttk.Label(marco, text="Estudios en radiología (compartida/radiologia):").pack(anchor="w", pady=(8, 0))
        self.lista_estudios = tk.Listbox(marco, height=5)
        self.lista_estudios.pack(fill="x")
        fila = ttk.Frame(marco)
        fila.pack(fill="x", pady=8)
        ttk.Button(fila, text="Actualizar",
                   command=self.actualizar_radiologia).pack(side="left", padx=3)
        ttk.Button(fila, text="Subir estudio",
                   command=self.subir_estudio).pack(side="left", padx=3)
        fila2 = ttk.Frame(marco)
        fila2.pack(fill="x", pady=5)
        ttk.Label(fila2, text="Paciente:").pack(side="left", padx=3)
        self.ent_env_paciente = ttk.Entry(fila2, width=10)
        self.ent_env_paciente.pack(side="left", padx=3)
        ttk.Label(fila2, text="Archivo:").pack(side="left", padx=3)
        self.ent_env_archivo = ttk.Entry(fila2, width=25)
        self.ent_env_archivo.pack(side="left", padx=3)
        ttk.Label(fila2, text="Médico destino:").pack(side="left", padx=3)
        self.ent_env_medico = ttk.Entry(fila2, width=15)
        self.ent_env_medico.pack(side="left", padx=3)
        ttk.Button(fila2, text="Enviar estudio a médico",
                   command=self.enviar_estudio).pack(side="left", padx=3)

    def _llenar_lista(self, lista, resp):
        lista.delete(0, "end")
        if resp and resp.get("codigo") == 200:
            for e in resp.get("elementos", []):
                lista.insert("end", e["nombre"])
            return True
        return False

    def actualizar_radiologia(self):
        if not self.cliente:
            return
        self._llenar_lista(self.lista_ordenes,
                           self.cliente.cmd("ls compartida radiologia/ordenes"))
        self._llenar_lista(self.lista_estudios,
                           self.cliente.cmd("ls compartida radiologia"))
        self.log("Radiología actualizada.")

    def subir_estudio(self):
        ruta = filedialog.askopenfilename(title="Elige el archivo del estudio")
        if not ruta:
            return
        nombre = os.path.basename(ruta)
        resp = self.cliente.upload_archivo("compartida", ruta, f"radiologia/{nombre}")
        self.log(f"Subir estudio {nombre}: " + resumen_respuesta(resp))
        if resp and resp.get("codigo") == 200:
            self.actualizar_radiologia()

    def enviar_estudio(self):
        pid = self.ent_env_paciente.get().strip()
        archivo = self.ent_env_archivo.get().strip()
        medico = self.ent_env_medico.get().strip()
        if not pid or not archivo or not medico:
            messagebox.showinfo("Enviar estudio", "Llena paciente, archivo y médico destino.")
            return
        resp = self.cliente.cmd(f"enviar_estudio {pid} {archivo} {medico}")
        self.log(f"Enviar estudio {archivo} a {medico}: " + resumen_respuesta(resp))
        if resp and resp.get("codigo") == 200:
            messagebox.showinfo("Enviar estudio",
                                f"Estudio enviado a {medico} y guardado en su expediente.")
            self.actualizar_bandeja()

    # ----- pestaña Mis archivos -----
    def _pestana_privada(self, cuaderno):
        marco = ttk.Frame(cuaderno, padding=10)
        cuaderno.add(marco, text="Mis archivos")
        cols = ("nombre", "tipo", "tamano")
        self.tabla_privada = ttk.Treeview(marco, columns=cols, show="headings", height=12)
        for c in cols:
            self.tabla_privada.heading(c, text=c.capitalize())
        self.tabla_privada.pack(fill="both", expand=True)
        fila = ttk.Frame(marco)
        fila.pack(fill="x", pady=5)
        ttk.Button(fila, text="Actualizar",
                   command=self.actualizar_privada).pack(side="left", padx=3)
        ttk.Button(fila, text="Subir archivo",
                   command=self.subir_privado).pack(side="left", padx=3)
        ttk.Button(fila, text="Descargar seleccionado",
                   command=self.descargar_privado).pack(side="left", padx=3)

    def _llenar_tabla_archivos(self, tabla, resp):
        for item in tabla.get_children():
            tabla.delete(item)
        if resp and resp.get("codigo") == 200:
            for e in resp.get("elementos", []):
                tabla.insert("", "end", values=(
                    e["nombre"], e["tipo"], e.get("tamano", "")))
            return True
        return False

    def actualizar_privada(self):
        if not self.cliente:
            return
        self._llenar_tabla_archivos(self.tabla_privada,
                                    self.cliente.cmd("ls privada"))
        self.log("Mis archivos actualizados.")

    def subir_privado(self):
        ruta = filedialog.askopenfilename(title="Elige el archivo a subir")
        if not ruta:
            return
        nombre = os.path.basename(ruta)
        resp = self.cliente.upload_archivo("privada", ruta, nombre)
        self.log(f"Subir {nombre} a privada: " + resumen_respuesta(resp))
        if resp and resp.get("codigo") == 200:
            self.actualizar_privada()

    def descargar_privado(self):
        sel = self.tabla_privada.selection()
        if not sel:
            messagebox.showinfo("Mis archivos", "Selecciona un archivo.")
            return
        nombre = self.tabla_privada.item(sel[0])["values"][0]
        destino = filedialog.asksaveasfilename(initialfile=nombre)
        if not destino:
            return
        resp, datos = self.cliente.download("privada", nombre)
        if datos is None:
            self.log(f"Descargar {nombre}: " + resumen_respuesta(resp))
            return
        with open(destino, "wb") as f:
            f.write(datos)
        self.log(f"Descargado {nombre} ({len(datos)} bytes).")

    # ----- pestaña Compartida -----
    def _pestana_compartida(self, cuaderno):
        marco = ttk.Frame(cuaderno, padding=10)
        cuaderno.add(marco, text="Compartida")
        fila = ttk.Frame(marco)
        fila.pack(fill="x", pady=5)
        ttk.Label(fila, text="Carpeta:").pack(side="left", padx=3)
        self.ent_ruta_compartida = ttk.Entry(fila, width=30)
        self.ent_ruta_compartida.pack(side="left", padx=3)
        ttk.Button(fila, text="Ver",
                   command=self.actualizar_compartida).pack(side="left", padx=3)
        ttk.Button(fila, text="Ver interconsultas",
                   command=self.ver_interconsultas).pack(side="left", padx=3)
        cols = ("nombre", "tipo", "tamano")
        self.tabla_compartida = ttk.Treeview(marco, columns=cols, show="headings", height=12)
        for c in cols:
            self.tabla_compartida.heading(c, text=c.capitalize())
        self.tabla_compartida.pack(fill="both", expand=True)
        fila2 = ttk.Frame(marco)
        fila2.pack(fill="x", pady=5)
        ttk.Button(fila2, text="Descargar seleccionado",
                   command=self.descargar_compartido).pack(side="left", padx=3)

    def ver_interconsultas(self):
        self.ent_ruta_compartida.delete(0, "end")
        self.ent_ruta_compartida.insert(0, "interconsultas")
        self.actualizar_compartida()

    def actualizar_compartida(self):
        if not self.cliente:
            return
        ruta = self.ent_ruta_compartida.get().strip()
        linea = "ls compartida" + (f" {ruta}" if ruta else "")
        self._llenar_tabla_archivos(self.tabla_compartida, self.cliente.cmd(linea))
        self.log(f"Compartida actualizada ({ruta or 'raíz'}).")

    def descargar_compartido(self):
        sel = self.tabla_compartida.selection()
        if not sel:
            messagebox.showinfo("Compartida", "Selecciona un archivo.")
            return
        nombre = self.tabla_compartida.item(sel[0])["values"][0]
        ruta = self.ent_ruta_compartida.get().strip()
        remoto = f"{ruta}/{nombre}" if ruta else nombre
        destino = filedialog.asksaveasfilename(initialfile=nombre)
        if not destino:
            return
        resp, datos = self.cliente.download("compartida", remoto)
        if datos is None:
            self.log(f"Descargar {nombre}: " + resumen_respuesta(resp))
            return
        with open(destino, "wb") as f:
            f.write(datos)
        self.log(f"Descargado {nombre} ({len(datos)} bytes).")

    # ----- pestaña Bandeja -----
    def _pestana_bandeja(self, cuaderno):
        marco = ttk.Frame(cuaderno, padding=10)
        cuaderno.add(marco, text="Bandeja")
        ttk.Label(marco, text="Estudios que te han enviado:").pack(anchor="w")
        cols = ("nombre", "tipo", "tamano")
        self.tabla_bandeja = ttk.Treeview(marco, columns=cols, show="headings", height=12)
        for c in cols:
            self.tabla_bandeja.heading(c, text=c.capitalize())
        self.tabla_bandeja.pack(fill="both", expand=True)
        fila = ttk.Frame(marco)
        fila.pack(fill="x", pady=5)
        ttk.Button(fila, text="Actualizar",
                   command=self.actualizar_bandeja).pack(side="left", padx=3)
        ttk.Button(fila, text="Descargar seleccionado",
                   command=self.descargar_bandeja).pack(side="left", padx=3)

    def actualizar_bandeja(self):
        if not self.cliente:
            return
        self._llenar_tabla_archivos(self.tabla_bandeja, self.cliente.cmd("bandeja"))
        self.log("Bandeja actualizada.")

    def descargar_bandeja(self):
        sel = self.tabla_bandeja.selection()
        if not sel:
            messagebox.showinfo("Bandeja", "Selecciona un archivo.")
            return
        nombre = self.tabla_bandeja.item(sel[0])["values"][0]
        destino = filedialog.asksaveasfilename(initialfile=nombre)
        if not destino:
            return
        resp, datos = self.cliente.download("privada", f"recibidos/{nombre}")
        if datos is None:
            self.log(f"Descargar {nombre}: " + resumen_respuesta(resp))
            return
        with open(destino, "wb") as f:
            f.write(datos)
        self.log(f"Descargado {nombre} ({len(datos)} bytes).")


if __name__ == "__main__":
    App().mainloop()
