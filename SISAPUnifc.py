import requests
import pandas as pd
from datetime import datetime, timedelta
from io import StringIO
import os
import time
import random

# =========================
# CONFIG
# =========================
URL = "http://sistemas.midagri.gob.pe/sisap/portal2/mayorista/resumenes/filtrar"

VARIABLES = ["precio_min", "precio_max", "precio_prom"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept": "*/*",
    "Connection": "keep-alive",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "X-Requested-With": "XMLHttpRequest"
}

CARPETA = "datos"
ARCHIVO = os.path.join(CARPETA, "precios_total.csv")

os.makedirs(CARPETA, exist_ok=True)

# =========================
# SESSION GLOBAL (CLAVE)
# =========================
session = requests.Session()
session.headers.update(HEADERS)

# =========================
# FECHAS
# =========================
def fechas_rango(inicio, fin):
    while inicio <= fin:
        yield inicio.strftime("%d/%m/%Y")
        inicio += timedelta(days=1)

# =========================
# LIMPIEZA
# =========================
def limpiar(df):

    if all(str(c).isdigit() for c in df.columns):
        df = df.reset_index(drop=True)
        df.columns = df.iloc[0]
        df = df[1:].reset_index(drop=True)

    df.columns = df.columns.astype(str).str.strip()

    df = df[df.iloc[:, 0].astype(str).str.lower() != "producto"]
    df = df.dropna(how="all")

    return df

# =========================
# DETECTAR PRECIO
# =========================
def detectar_columna_precio(df, variable):

    for c in df.columns:
        c_low = str(c).lower()

        if variable == "precio_min" and "mín" in c_low:
            return c

        if variable == "precio_max" and "máx" in c_low:
            return c

        if variable == "precio_prom" and ("prom" in c_low or "medio" in c_low):
            return c

    return None

# =========================
# REQUEST ULTRA ROBUSTO
# =========================
def request_day(fecha, variable):

    payload = {
        "mercado": "15011501",
        "variables[]": variable,
        "fecha": fecha,
        "productos[]": "010406",
        "periodicidad": "dia",
        "__ajax_carga_final": "consulta",
        "ajax": "true"
    }

    inicio_tiempo = time.time()

    for intento in range(4):

        # 🔥 límite total por fecha (clave)
        if time.time() - inicio_tiempo > 45:
            print("⏱️ timeout global por fecha")
            return None

        try:
            print(f"   🔁 intento {intento+1}")

            r = session.post(URL, data=payload, timeout=25)

            if r.status_code != 200:
                continue

            html = r.text.lower()

            # 🔥 validar HTML real
            if "<table" not in html or "no se encontraron" in html:
                print("   ⚠ sin tabla válida")
                continue

            tablas = pd.read_html(StringIO(r.text))

            if not tablas:
                continue

            df = tablas[0]
            df = limpiar(df)

            if df.empty or len(df.columns) < 3:
                print("   ⚠ tabla inválida")
                continue

            print(f"   ✅ {variable} OK")
            return df

        except Exception as e:
            print(f"   ⚠ error: {str(e)[:60]}")

        # 🔥 BACKOFF EXPONENCIAL (clave real)
        espera = (2 ** intento) + random.uniform(1, 3)
        print(f"   ⏳ esperando {espera:.1f}s...")
        time.sleep(espera)

    print(f"❌ {variable} sin datos")
    return None

# =========================
# MAIN
# =========================
def main():

    print("📡 SCRAPER MIDAGRI ULTRA ROBUSTO")

    df_list = []

    hoy = datetime.utcnow()
    ayer = hoy - timedelta(days=1)

    inicio = ayer
    fin = hoy

    for i, f in enumerate(fechas_rango(inicio, fin)):

        print(f"\n📅 {i+1} - {f}")

        for var in VARIABLES:

            print(f"➡ {var}")

            df = request_day(f, var)

            if df is not None and not df.empty:

                col_precio = detectar_columna_precio(df, var)

                if col_precio is None:
                    print("❌ columna no detectada")
                    continue

                df = df.rename(columns={col_precio: "Precio"})
                df["Fecha"] = pd.to_datetime(f, dayfirst=True)
                df["Variable"] = var

                df_list.append(df)

            time.sleep(random.uniform(1.5, 3.5))  # 🔥 anti-bloqueo real

    if not df_list:
        print("❌ sin datos totales")
        return

    df = pd.concat(df_list, ignore_index=True)
    df = limpiar(df)

    # =========================
    # VALIDACIÓN
    # =========================
    for col in ["Producto", "Variedad"]:
        if col not in df.columns:
            raise ValueError(f"❌ Falta columna: {col}")

    # =========================
    # PIVOT
    # =========================
    df_final = df.pivot_table(
        index=["Fecha", "Producto", "Variedad"],
        columns="Variable",
        values="Precio",
        aggfunc="first"
    ).reset_index()

    for col in VARIABLES:
        if col not in df_final.columns:
            df_final[col] = None

    # =========================
    # HISTORIAL
    # =========================
    if os.path.exists(ARCHIVO):
        old = pd.read_csv(ARCHIVO, encoding="utf-8-sig")
        old["Fecha"] = pd.to_datetime(old["Fecha"], errors="coerce")
        df_final = pd.concat([old, df_final], ignore_index=True)

    # =========================
    # DUPLICADOS
    # =========================
    df_final = df_final.drop_duplicates(
        subset=["Fecha", "Producto", "Variedad"],
        keep="last"
    )

    df_final = df_final.sort_values(by=["Fecha", "Producto", "Variedad"])
    df_final = df_final.reset_index(drop=True)

    df_final.to_csv(ARCHIVO, index=False, encoding="utf-8-sig")

    print("\n✅ FINAL COMPLETO")
    print(df_final.tail(10))


if __name__ == "__main__":
    main()