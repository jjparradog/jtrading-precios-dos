"""Avisos públicos de reguladores sobre inversiones (estafas, entidades no autorizadas, riesgos).

Lee una vez al día las páginas públicas de avisos de cada regulador y guarda fecha, fuente,
país, título y enlace de los más recientes en datos/historico/alertas.json. Respeta robots.txt:
si una página no permite lectura automática, no se lee y queda anotado. Sin claves ni cuentas.

Las páginas cambian de diseño; el lector busca enlaces que tengan una fecha cerca. Si una
fuente no se puede leer, queda la razón en el estado y el tablero lo muestra.
"""
import html, json, os, re, sys, time, urllib.error, urllib.request, urllib.robotparser
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

UA = "jtrading-alertas/1.0 (lectura diaria de avisos publicos)"
AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "historico", "alertas.json")
POR_FUENTE = 8

FUENTES = [
    {"id": "superfinanciera", "nombre": "Superfinanciera", "pais": "Colombia",
     "url": "https://www.superfinanciera.gov.co/publicaciones/10097510/sala-de-prensaadvertencias-y-medidas-administrativas-por-ejercicio-ilegal-de-actividad-financieraadvertencias-por-suplantacion-10097510/"},
    {"id": "sec", "nombre": "SEC (investor.gov)", "pais": "EE.UU.",
     "url": "https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins"},
    {"id": "cftc", "nombre": "CFTC", "pais": "EE.UU.",
     "url": "https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/index.htm"},
    {"id": "cnmv", "nombre": "CNMV", "pais": "España", "url": "https://www.cnmv.es/portal/advertencias?lang=es"},
    {"id": "esma", "nombre": "ESMA", "pais": "Unión Europea",
     "url": "https://www.esma.europa.eu/investor-corner/warning-and-publications-investors"},
]

MESES = {m: i + 1 for i, ms in enumerate([
    ("enero", "january", "jan", "ene"), ("febrero", "february", "feb"), ("marzo", "march", "mar"),
    ("abril", "april", "apr", "abr"), ("mayo", "may"), ("junio", "june", "jun"), ("julio", "july", "jul"),
    ("agosto", "august", "aug", "ago"), ("septiembre", "setiembre", "september", "sep", "sept", "set"),
    ("octubre", "october", "oct"), ("noviembre", "november", "nov"), ("diciembre", "december", "dec", "dic")]) for m in ms}
NUM = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)\b")
ISO = re.compile(r"\b(20\d\d)-(\d{2})-(\d{2})\b")
TXT1 = re.compile(r"\b(\d{1,2})\s+(?:de\s+)?([a-záé]{3,10})\.?\s+(?:de\s+|del\s+)?(20\d\d)\b", re.I)
TXT2 = re.compile(r"\b([a-z]{3,9})\.?\s+(\d{1,2}),?\s+(20\d\d)\b", re.I)


def _fechas(texto):
    """[(posición, 'AAAA-MM-DD')] de las fechas válidas en el texto (pasadas y de los últimos 3 años)."""
    hoy = datetime.now(timezone.utc).date()
    out = []
    for rx, orden in ((NUM, "dmy"), (ISO, "ymd"), (TXT1, "dMy"), (TXT2, "Mdy")):
        for m in rx.finditer(texto):
            g = m.groups()
            try:
                if orden == "dmy":
                    y, mo, d = int(g[2]), int(g[1]), int(g[0])
                elif orden == "ymd":
                    y, mo, d = int(g[0]), int(g[1]), int(g[2])
                elif orden == "dMy":
                    y, mo, d = int(g[2]), MESES[g[1].lower()], int(g[0])
                else:
                    y, mo, d = int(g[2]), MESES[g[0].lower()], int(g[1])
                f = datetime(y, mo, d).date()
            except (ValueError, KeyError):
                continue
            if f <= hoy and (hoy - f).days < 3 * 365:
                out.append((m.start(), f.isoformat()))
    return out


def fecha_en(texto):
    f = _fechas(texto)
    return f[0][1] if f else None


def fecha_cercana(todo, ini, fin):
    """La fecha más cercana al enlace: dentro del texto, o hasta 160 caracteres antes o después."""
    a, b = max(0, ini - 160), min(len(todo), fin + 160)
    mejor = None
    for pos, f in _fechas(todo[a:b]):
        p = a + pos
        dist = 0 if ini <= p < fin else (ini - p if p < ini else p - fin)
        if mejor is None or dist < mejor[0]:
            mejor = (dist, f)
    return mejor[1] if mejor else None


class Lector(HTMLParser):
    """Junta enlaces con el texto que los rodea (antes y después)."""
    SALTAR = {"script", "style", "nav", "header", "footer", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texto, self.enlaces, self.dentro, self.saltar = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SALTAR:
            self.saltar += 1
        if tag == "a" and not self.saltar:
            self.dentro = {"href": dict(attrs).get("href") or "", "txt": [], "pos": sum(len(t) for t in self.texto)}

    def handle_endtag(self, tag):
        if tag in self.SALTAR and self.saltar:
            self.saltar -= 1
        if tag == "a" and self.dentro is not None:
            self.dentro["txt"] = " ".join(" ".join(self.dentro["txt"]).split())
            self.enlaces.append(self.dentro)
            self.dentro = None

    def handle_data(self, data):
        if self.saltar:
            return
        self.texto.append(data)
        if self.dentro is not None:
            self.dentro["txt"].append(data)


def depurar(pagina, base):
    """Muestra en el registro qué enlaces vio el lector, para ajustar cuando una página cambia."""
    lec = Lector()
    lec.feed(pagina)
    todo = "".join(lec.texto)
    print(f"  [depurar] {len(pagina)} bytes, {len(lec.enlaces)} enlaces, {len(todo)} caracteres de texto")
    largos = [a for a in lec.enlaces if len(a["txt"]) >= 25][:20]
    for a in largos:
        ctx = " ".join(todo[max(0, a["pos"] - 80): a["pos"] + len(a["txt"]) + 80].split())
        print(f"  [depurar] {a['href'][:90]} | {ctx[:260]}")
    if not largos:
        print("  [depurar] inicio:", " ".join(pagina[:600].split()))


def extraer(pagina, base):
    lec = Lector()
    lec.feed(pagina)
    todo = "".join(lec.texto)
    dominio = urlparse(base).netloc.split(".")[-2]
    vistos, out = set(), []
    for a in lec.enlaces:
        t = a["txt"]
        if not (25 <= len(t) <= 260):
            continue
        url = urljoin(base, a["href"])
        if urlparse(url).scheme not in ("http", "https") or dominio not in urlparse(url).netloc or url in vistos:
            continue
        f = fecha_cercana(todo, a["pos"], a["pos"] + len(" ".join(t.split())))
        if not f:
            continue
        vistos.add(url)
        out.append({"fecha": f, "titulo": html.unescape(t)[:220], "url": url})
    out.sort(key=lambda x: x["fecha"], reverse=True)
    return out[:POR_FUENTE]


def permitido(url):
    rp = urllib.robotparser.RobotFileParser()
    p = urlparse(url)
    try:
        req = urllib.request.Request(f"{p.scheme}://{p.netloc}/robots.txt", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            rp.parse(r.read().decode("utf-8", "replace").splitlines())
    except Exception:
        return True   # sin robots.txt legible: se permite, como hacen los buscadores
    return rp.can_fetch(UA, url)


def leer(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


def main():
    previo = json.load(open(SALIDA)) if os.path.exists(SALIDA) else {}
    items, estado = [], {}
    for f in FUENTES:
        try:
            if not permitido(f["url"]):
                raise RuntimeError("robots.txt no permite leerla")
            pagina = leer(f["url"])
            got = extraer(pagina, f["url"])
            if not got:
                depurar(pagina, f["url"])
                raise RuntimeError("la página cargó pero no encontré avisos con fecha (pudo cambiar de diseño)")
            for g in got:
                items.append({**g, "fuente": f["nombre"], "pais": f["pais"]})
            estado[f["id"]] = {"ok": True, "avisos": len(got)}
        except urllib.error.HTTPError as e:
            estado[f["id"]] = {"ok": False, "nota": f"la página respondió HTTP {e.code}"}
        except Exception as e:
            estado[f["id"]] = {"ok": False, "nota": str(e)[:160] if isinstance(e, RuntimeError) else type(e).__name__}
        if not estado[f["id"]]["ok"]:
            # se conservan los avisos anteriores de esa fuente
            items += [x for x in previo.get("avisos", []) if x.get("fuente") == f["nombre"]]
        print(f["nombre"], estado[f["id"]], flush=True)
        time.sleep(2)
    items.sort(key=lambda x: x["fecha"], reverse=True)
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    json.dump({"actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "fuentes": {f["id"]: {"nombre": f["nombre"], "pais": f["pais"], "url": f["url"], **estado[f["id"]]} for f in FUENTES},
               "avisos": items}, open(SALIDA, "w"), indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
