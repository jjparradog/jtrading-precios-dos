#!/usr/bin/env python3
"""Baja velas públicas de Coinbase (1h y 1d desde 2020, y 4h armadas de las de 1h)
la tasa efectiva de fondos federales (EFFR) de la API pública de la Fed de Nueva York,
y el índice amplio del dólar (DTWEXBGS) de FRED. Ninguna de las dos pide clave.

Uso: python3 datos/precios.py
Guarda en datos/historico/velas/, datos/historico/fed/ y datos/historico/fred/, y anota en datos/historico/estado.json qué respondió.
Es incremental: lee lo guardado y solo baja lo que falta.
Solo datos públicos: sin cuentas, sin claves, sin estrategias.
"""
import csv, json, os, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
VELAS = os.path.join(AQUI, "historico", "velas")
FRED = os.path.join(AQUI, "historico", "fred")
FED = os.path.join(AQUI, "historico", "fed")
DESDE = datetime(2020, 1, 1, tzinfo=timezone.utc)
CAB = ["timestamp", "open", "high", "low", "close", "volume"]


def monedas():
    try:
        lista = json.load(open(os.path.join(AQUI, "monedas.json")))["monedas"]
        return [m["simbolo"] for m in lista if m.get("activa")]
    except (OSError, ValueError, KeyError):
        return ["BTC", "ETH"]


def pedir(url, intentos=4, crudo=False, espera=30):
    ultimo = None
    for i in range(intentos):
        req = urllib.request.Request(url, headers={"User-Agent": "jtrading-datos/1.0 (datos publicos)"})
        try:
            with urllib.request.urlopen(req, timeout=espera) as r:
                b = r.read()
                return b.decode() if crudo else json.loads(b)
        except urllib.error.HTTPError as e:
            ultimo = f"HTTP {e.code}"
            if e.code in (400, 401, 403, 404, 451):
                break
        except Exception as e:
            ultimo = type(e).__name__
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url.split('?')[0]} -> {ultimo}")


def leer(ruta):
    if not os.path.exists(ruta):
        return {}
    with open(ruta) as f:
        r = csv.reader(f)
        next(r, None)
        return {int(x[0]): x[1:] for x in r if x}


def guardar(ruta, filas, cab=CAB):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta + ".tmp", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cab)
        for ts in sorted(filas):
            w.writerow([ts, *filas[ts]])
    os.replace(ruta + ".tmp", ruta)


def bajar(par, seg):
    ruta = os.path.join(VELAS, f"{par}_{'1h' if seg == 3600 else '1d'}.csv")
    filas = leer(ruta)
    t = datetime.fromtimestamp(max(filas), timezone.utc) if filas else DESDE
    fin = datetime.now(timezone.utc)
    while t < fin:
        t2 = min(t + timedelta(seconds=seg * 300), fin)
        for ts, low, high, opn, close, vol in pedir(
                f"https://api.exchange.coinbase.com/products/{par}/candles?granularity={seg}"
                f"&start={t.isoformat()}&end={t2.isoformat()}"):
            if ts + seg <= fin.timestamp():  # solo velas cerradas
                filas[int(ts)] = [opn, high, low, close, vol]
        t = t2
        time.sleep(0.25)
    guardar(ruta, filas)
    return filas


def armar_4h(par, h1):
    bloques = {}
    for ts in sorted(h1):
        bloques.setdefault(ts - ts % 14400, []).append(h1[ts])
    salida = {}
    for b, vs in bloques.items():
        if len(vs) == 4:
            salida[b] = [float(vs[0][0]), max(float(v[1]) for v in vs), min(float(v[2]) for v in vs),
                         float(vs[-1][3]), round(sum(float(v[4]) for v in vs), 8)]
    guardar(os.path.join(VELAS, f"{par}_4h.csv"), salida)
    return salida


def fred(serie):
    """Serie diaria de FRED desde 2020. Guarda timestamp (00:00 UTC del día) y valor."""
    texto = pedir(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}&cosd=2020-01-01",
                  intentos=3, crudo=True, espera=90)
    filas = {}
    for r in csv.DictReader(texto.splitlines()):
        d, v = r.get("observation_date") or r.get("DATE"), r.get(serie)
        if d and v not in (None, "", "."):
            ts = int(datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
            if ts >= DESDE.timestamp():
                filas[ts] = [v]
    if not filas:
        raise RuntimeError("FRED respondió sin datos")
    guardar(os.path.join(FRED, f"{serie}.csv"), filas, ["timestamp", serie])
    return filas


def effr():
    """Tasa efectiva de fondos federales, diaria desde 2020, de la API pública de la Fed de Nueva York.
    Se pide por años para no hacer consultas muy grandes."""
    filas = {}
    for anio in range(DESDE.year, datetime.now(timezone.utc).year + 1):
        datos = pedir("https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json"
                      f"?startDate={anio}-01-01&endDate={anio}-12-31", espera=60)
        for r in datos.get("refRates", []):
            d, v = r.get("effectiveDate"), r.get("percentRate")
            if d and v is not None:
                ts = int(datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
                filas[ts] = [v]
        time.sleep(0.5)
    if not filas:
        raise RuntimeError("la Fed de Nueva York respondió sin datos")
    guardar(os.path.join(FED, "EFFR.csv"), filas, ["timestamp", "EFFR"])
    return filas


def main():
    estado, fallas = {}, []
    for m in monedas():
        par = f"{m}-USD"
        for seg, marco in ((3600, "1h"), (86400, "1d")):
            clave = f"{par} {marco}"
            try:
                f = bajar(par, seg)
                if seg == 3600:
                    armar_4h(par, f)
                hasta = datetime.fromtimestamp(max(f), timezone.utc).strftime("%Y-%m-%d %H:%M") if f else None
                estado[clave] = {"ok": True, "filas": len(f), "hasta": hasta}
            except Exception as e:
                estado[clave] = {"ok": False, "nota": str(e)}
                fallas.append(clave)
            print(clave, estado[clave], flush=True)
    for clave, bajar_serie in (("Fed NY EFFR", effr), ("FRED DTWEXBGS", lambda: fred("DTWEXBGS"))):
        try:
            f = bajar_serie()
            estado[clave] = {"ok": True, "filas": len(f),
                             "hasta": datetime.fromtimestamp(max(f), timezone.utc).strftime("%Y-%m-%d")}
        except Exception as e:
            estado[clave] = {"ok": False, "nota": str(e)}
            fallas.append(clave)
        print(clave, estado[clave], flush=True)
    estado["revisado"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    json.dump(estado, open(os.path.join(AQUI, "historico", "estado.json"), "w"), indent=1, sort_keys=True)
    print("Fallaron:", fallas or "ninguna")


if __name__ == "__main__":
    main()
