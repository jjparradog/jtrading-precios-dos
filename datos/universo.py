"""Universo de criptomonedas con reglas fijas y lista de criptos en tendencia, para vigilar en papel.

Reglas del universo (se aplican igual cada día):
  1. Entre las 100 de mayor capitalización según CoinGecko.
  2. Sin stablecoins, sin fichas envueltas (WBTC y parecidas) ni de staking líquido.
  3. Volumen diario de al menos 20 millones de USD.
  4. Par contra USDT en Binance con al menos 24 meses de velas diarias en Binance Vision.
  5. Se quedan las 25 primeras por capitalización.
Criptos en tendencia: entre las 250 de mayor capitalización, fuera del universo, con capitalización
de al menos 300 millones, volumen de al menos 10 millones de USD y par vigente contra USDT en
Binance, las 10 que más subieron en 30 días. Entran solo "a prueba": no tienen historia suficiente probada y pueden ser un bombeo.

Solo lee datos públicos: la API de CoinGecko sin clave y el listado público de Binance Vision
(solo se mira si existen los archivos, no se bajan). Escribe datos/historico/universo.json.
Datos: CoinGecko (coingecko.com) y Binance Vision (data.binance.vision).
"""
import json, os, re, time, urllib.request
from datetime import datetime, timezone

UA = "jtrading-datos/1.0 (datos publicos)"
AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "historico", "universo.json")
API = "https://api.coingecko.com/api/v3"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?prefix=data/spot/monthly/klines/{par}/1d/"
EXCLUIR_CATEGORIAS = ["stablecoins", "wrapped-tokens", "liquid-staking-tokens", "bridged-tokens", "tokenized-gold", "real-world-assets-rwa"]
EXCLUIR_NOMBRE = re.compile(r"wrapped|staked|bridged|liquid staking|\busd\b|tokenized", re.I)
TOP_UNIVERSO, MIN_VOL, MIN_MESES, N_UNIVERSO = 100, 20e6, 24, 25
TOP_TEND, MIN_CAP_TEND, MIN_VOL_TEND, N_TEND = 250, 300e6, 10e6, 10


def pedir(url, crudo=False):
    ultimo = None
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                t = r.read().decode()
                return t if crudo else json.loads(t)
        except Exception as e:
            ultimo = e
            time.sleep(20 * (i + 1))   # la API sin clave admite pocas consultas por minuto
    raise ultimo


def mercados(pagina, categoria=None):
    url = (f"{API}/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={pagina}"
           "&price_change_percentage=7d,30d")
    if categoria:
        url += f"&category={categoria}"
    time.sleep(12)
    return pedir(url)


def meses_binance(sim):
    """Meses de velas diarias del par contra USDT en Binance Vision. 0 si el par ya no se negocia
    (el último mes guardado tiene más de dos meses): Binance Vision guarda también pares retirados."""
    par = f"{sim.upper()}USDT"
    try:
        xml = pedir(S3.format(par=par), crudo=True)
    except Exception:
        return None
    meses = re.findall(r"<Key>[^<]+-(\d{4})-(\d{2})\.zip</Key>", xml)
    if not meses:
        return 0
    a, m = max((int(x), int(y)) for x, y in meses)
    hoy = datetime.now(timezone.utc)
    if (hoy.year * 12 + hoy.month) - (a * 12 + m) > 2:
        return 0
    return len(meses)


def main():
    excluir = set()
    for cat in EXCLUIR_CATEGORIAS:
        try:
            excluir |= {c["id"] for c in mercados(1, cat)}
        except Exception as e:
            print("categoría", cat, "no disponible:", str(e)[:80])
    top = mercados(1)
    fila = lambda c: {"id": c["id"], "simbolo": c["symbol"].upper(), "nombre": c["name"], "rango": c.get("market_cap_rank"),
                      "precio": c.get("current_price"), "capitalizacion": c.get("market_cap"), "volumen": c.get("total_volume"),
                      "cambio_7d_pct": c.get("price_change_percentage_7d_in_currency"),
                      "cambio_30d_pct": c.get("price_change_percentage_30d_in_currency")}
    limpio = [c for c in top if c["id"] not in excluir and not EXCLUIR_NOMBRE.search(c["name"])
              and not (c.get("current_price") and 0.97 < c["current_price"] < 1.03 and "usd" in c["symbol"].lower())]
    universo, fuera = [], []
    for c in limpio[:TOP_UNIVERSO]:
        if len(universo) >= N_UNIVERSO:
            break
        f = fila(c)
        if (c.get("total_volume") or 0) < MIN_VOL:
            fuera.append({**f, "por_que": "volumen bajo"})
            continue
        meses = meses_binance(c["symbol"])
        f["meses_binance"] = meses
        if meses is None or meses < MIN_MESES:
            fuera.append({**f, "por_que": "sin par USDT vigente en Binance" if not meses else f"solo {meses} meses en Binance"})
            continue
        universo.append(f)
        print("universo", f["simbolo"], meses, flush=True)
    en_universo = {u["id"] for u in universo}
    cand = [fila(c) for c in limpio[:TOP_TEND] if c["id"] not in en_universo
            and (c.get("market_cap") or 0) >= MIN_CAP_TEND and (c.get("total_volume") or 0) >= MIN_VOL_TEND
            and c.get("price_change_percentage_30d_in_currency") is not None]
    tendencia = []
    for t in sorted(cand, key=lambda x: -x["cambio_30d_pct"]):
        if len(tendencia) >= N_TEND:
            break
        t["meses_binance"] = meses_binance(t["simbolo"])
        if not t["meses_binance"]:
            continue   # solo las que hoy se negocian contra USDT en Binance
        t["estado"] = "a prueba"
        tendencia.append(t)
    out = {"actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fuente": "CoinGecko y Binance Vision",
           "reglas": {"top_capitalizacion": TOP_UNIVERSO, "volumen_min_usd": MIN_VOL, "meses_min_binance": MIN_MESES, "cuantas": N_UNIVERSO,
                      "tendencia": {"top": TOP_TEND, "cap_min_usd": MIN_CAP_TEND, "volumen_min_usd": MIN_VOL_TEND, "cuantas": N_TEND}},
           "universo": universo, "fuera_del_universo": fuera, "tendencia": tendencia}
    if not universo:
        raise SystemExit("No quedó ninguna moneda en el universo; no se escribe nada.")
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("universo:", len(universo), "tendencia:", [t["simbolo"] for t in tendencia])


if __name__ == "__main__":
    main()
