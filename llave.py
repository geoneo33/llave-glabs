"""Llave GLABS: lee un iPhone por USB y se lo entrega a la página de GLABS Academy. SOLO LECTURA.

python llave.py            abre la Llave para glabs-academy.com
python llave.py --dev      la abre también para http://localhost:3000
python llave.py --probar   lee el iPhone y muestra un resumen aquí, sin abrir el servidor
"""
import argparse
import asyncio
import json
import logging
import socket
import sys
import time

import uvicorn

import lecturas
from iphone import NoListo
from servidor import ORIGEN_DEV, ORIGENES, PUERTO, VERSION, Llave, crear_app


def tomar_puerto():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: que otro programa no pueda usar el mismo puerto
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        s.bind(("127.0.0.1", PUERTO))
    except OSError:
        s.close()
        return None
    return s


def servir(dev):
    s = tomar_puerto()
    if not s:
        print(f"El puerto {PUERTO} está ocupado. ¿Ya hay otra Llave abierta? Ciérrala y vuelve a intentar.")
        return 1
    print(f"Llave GLABS {VERSION} abierta en http://127.0.0.1:{PUERTO} (solo esta PC, solo lectura).")
    print("Páginas permitidas:", ", ".join((*ORIGENES, ORIGEN_DEV) if dev else ORIGENES))
    print("Deja esta ventana abierta. Para cerrarla: Ctrl+C.")
    config = uvicorn.Config(crear_app(dev=dev), access_log=False, log_config=None, server_header=False, ws="none")
    try:
        asyncio.run(uvicorn.Server(config).serve(sockets=[s]))
    except KeyboardInterrupt:
        pass
    print("Llave cerrada.")
    return 0


# ── --probar ─────────────────────────────────────────────────────────────────

def tapar(texto):
    if not texto:
        return "-"
    return "****" + texto[-4:] if len(texto) >= 8 else "****"


def ver(v):
    return "-" if v is None else {True: "sí", False: "no"}[v] if isinstance(v, bool) else str(v)


def entre(v, divisor, unidad):
    return f"{v / divisor:.2f} {unidad}" if isinstance(v, (int, float)) and not isinstance(v, bool) else "-"


CARGA = {
    "CARGANDO": "Cargando",
    "NO_CARGA": "Conectado, pero no carga (consume lo que entra)",
    "COMPLETA": "Conectado, con la batería llena",
    "SIN_CONECTAR": "Sin cargador conectado",
    "SIN_CONFIRMAR": "Conectado, pero los datos no coinciden: espera 2 minutos y repite",
    "SIN_DATOS": "El iPhone no dio los datos de carga",
}
USB_DE_PC = ("Conectado al puerto USB de una PC (poca potencia): puede cargar lento o no cargar. "
             "Para revisar la carga, usa un cargador de pared.")


async def probar():
    llave = Llave()
    try:
        conexion = await llave.vigia.mirar()
    except NoListo as e:
        print(f"{e.estado}: {e.mensaje}")
        return 1
    print(f"Llave GLABS {VERSION}. Leyendo (las series salen solo con los últimos 4)...")
    total = 0

    async def parte(titulo, funcion, *args):
        nonlocal total
        inicio = time.monotonic()
        try:
            r = await llave.leer(funcion, *args)
        except NoListo as e:
            print(f"\n== {titulo}: {e.estado}. {e.mensaje}")
            return None
        except Exception as e:
            print(f"\n== {titulo}: error {type(e).__name__}")
            return None
        peso = len(json.dumps(r, ensure_ascii=False).encode())
        total += peso
        print(f"\n== {titulo} ({time.monotonic() - inicio:.1f} s, {peso / 1024:.1f} KB)")
        for nombre, como in r["fuentes"].items():
            if como != "OK":
                print(f"   ({nombre}: {como})")
        return r

    equipo = await parte("Equipo", lecturas.leer_equipo)
    if equipo:
        print("  Modelo:   ", ver(equipo["nombre_comercial"]), f"({ver(equipo['modelo'])}),", ver(equipo["numero_modelo"]))
        print("  iOS:      ", ver(equipo["ios"]))
        print("  Serie:    ", tapar(equipo["serie"]))
        print("  IMEI:     ", tapar(equipo["imei"]), "/", tapar(equipo["imei2"]))
        print("            ", {0: "no llegó", None: "sin dato"}.get(equipo["imei_intentos"], f"llegó en el intento {equipo['imei_intentos']}"))
        print("  MEID:     ", tapar(equipo["meid"]))
        print("  Módem:    ", equipo["modem_firmware"] or "Sin respuesta", "| Estado:", equipo["modem_estado"] or "Sin respuesta")
        print("  Capacidad:", ver(equipo["capacidad_gb"]), "GB | Color: código", ver(equipo["color_codigo"]))

    b = await parte("Batería y carga", lecturas.leer_bateria)
    if b:
        v, a, p = b["valores"], b["adaptador"], b["puerto"]
        print("  Instalada:  ", ver(v["BatteryInstalled"]), "| HasBattery:", ver(v["HasBattery"]),
              "| Serie:", b["serie"]["estado"], tapar(b["serie"]["serie"]))
        print("  Salud:      ", ver(b["salud"]), "% | AppleRawMaxCapacity:", ver(b["salud_cruda"]), "% | Ciclos:", ver(v["CycleCount"]))
        print("  Capacidad:  ", ver(v["NominalChargeCapacity"]), "de", ver(v["DesignCapacity"]), "mAh")
        print("  Carga:      ", ver(v["CurrentCapacity"]), "% | Temp:", entre(v["Temperature"], 100, "°C"),
              "| Voltaje:", entre(v["Voltage"], 1000, "V"))
        print("  Cargando:   ", CARGA[b["carga"]["estado"]])
        if b["carga"]["usb_de_pc"]:
            print("              ", USB_DE_PC)
        print("  Corriente:  ", ver(v["Amperage"]), "mA | Potencia de entrada:", ver(b["energia"]["SystemPowerIn"]),
              "mW | IsCharging (dato crudo):", ver(v["IsCharging"]))
        print("  Adaptador:  ", ver(a["Description"]), "|", ver(a["Watts"]), "W |", ver(a["AdapterVoltage"]), "mV |",
              ver(a["Current"]), "mA")
        print("  Puerto:     ", ver(p["nombre"]), "| Detecta cable:", ver(p["IOAccessoryDetect"]),
              "| Energía USB:", ver(p["IOAccessoryUSBPower"]))
        print("  Campos crudos:", ", ".join(f"{n} {len(c)}" for n, c in b["crudo"].items()))

    piezas = await parte("Piezas", lecturas.leer_piezas)
    for x in piezas["piezas"] if piezas else []:
        print(f"  {x['pieza'] or 'Sin identificar: ' + x['campo']}: {x['estado']} {tapar(x['serie']) if x['serie'] else ''}")

    panics = await parte("Panics", lecturas.leer_panics)
    if panics:
        print("  Encontrados:", len(panics["panics"]))
        for x in panics["panics"]:
            print("  -", x["fecha"] or "sin fecha", x["nombre"])
        if panics["panics"]:
            r = await parte("Panic más reciente", lecturas.leer_panic, panics["panics"][0]["nombre"])
            if r and r["panic"]:
                x = r["panic"]
                print("  ", ver(x["product"]), "|", ver(x["os_version"]), "|", ver(x["fecha"]))
                print("  ", len(x["panicString"]), "letras", "(recortado)" if x["recortado"] else "")
                print("  ", x["panicString"].split("\n")[0][:200])
            elif r:
                print("  ", r["motivo"])

    print(f"\nTamaño de todo junto: {total / 1024:.1f} KB")
    if conexion.ya_estaba:
        print("Aviso: si acabas de conectar el iPhone, espera 2 minutos y repite: al inicio puede decir que no carga.")
    return 0 if equipo else 1


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Llave GLABS: lee un iPhone por USB (solo lectura).")
    modo = p.add_mutually_exclusive_group()
    modo.add_argument("--dev", action="store_true", help=f"permite también {ORIGEN_DEV}")
    modo.add_argument("--probar", action="store_true", help="lee el iPhone y muestra un resumen, sin abrir el servidor")
    args = p.parse_args()
    # Las librerías pueden escribir datos del equipo en sus registros: se apagan todos
    logging.disable(logging.CRITICAL)
    try:
        return asyncio.run(probar()) if args.probar else servir(args.dev)
    except KeyboardInterrupt:
        return 1


if __name__ == "__main__":
    sys.exit(main())
