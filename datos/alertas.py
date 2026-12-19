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
     "url": "https://www.superfinanciera.gov.co/loader.php?lServicio=Publicaciones&id=10115711",
     "otras": ["https://www.superfinanciera.gov.co/loader.php?lServicio=Publicaciones&id=10097527",
               "https://www.superfinanciera.gov.co/loader.php?lServicio=Publicaciones&id=10115238"]},
    {"id": "sec", "nombre": "SEC (investor.gov)", "pais": "EE.UU.",
     "url": "https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins"},
    {"id": "cftc", "nombre": "CFTC", "pais": "EE.UU.",
     "url": "https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/index.htm"},
    {"id": "cnmv", "nombre": "CNMV", "pais": "España", "url": "https://www.cnmv.es/Portal/advertenciaslistado.aspx?tipoAdv=1"},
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
TXT2 = re.compile(r"\b([a-z]{3,10})\.?\s+(\d{1,2}),?\s+(?:de\s+)?(20\d\d)\b", re.I)
PEGADO = re.compile(r"([a-z\)])((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+20\d\d)")
RUTA_MES = re.compile(r"/(20\d\d)-(\d{2})/")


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
        data = PEGADO.sub(r"\1 \2 · ", data)
        self.texto.append(data)
        if self.dentro is not None:
            self.dentro["txt"].append(data)


def por_texto(pagina, base):
    """Avisos que son líneas de texto con fecha, sin enlace propio (algunos listados)."""
    lec = Lector()
    lec.feed(pagina.replace("<br", "\n<br").replace("</tr>", "\n</tr>").replace("</li>", "\n</li>").replace("</p>", "\n</p>").replace("</td>", " </td>").replace("</span>", " </span>"))
    out, vistos = [], set()
    for linea in "".join(lec.texto).split("\n"):
        linea = " ".join(linea.split())
        if not (25 <= len(linea) <= 300):
            continue
        f = _fechas(linea)
        if not f:
            continue
        titulo = (linea[:f[0][0]] + linea[f[0][0]:].split(" ", 3)[-1] if f[0][0] > 15 else linea).strip(" -·:")
        titulo = re.sub(r"^\d{1,2}[/.-]\d{1,2}[/.-]20\d\d\s*", "", titulo)
        if len(titulo) < 15 or titulo in vistos:
            continue
        vistos.add(titulo)
        out.append({"fecha": f[0][1], "titulo": html.unescape(titulo)[:220], "url": base})
    out.sort(key=lambda x: x["fecha"], reverse=True)
    return out[:POR_FUENTE]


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
        if len(t) < 25 or "?f%5B" in a["href"] or "?f[" in a["href"]:
            continue
        url = urljoin(base, a["href"])
        if urlparse(url).scheme not in ("http", "https") or dominio not in urlparse(url).netloc or url in vistos:
            continue
        f = fecha_cercana(todo, a["pos"], a["pos"] + len(t))
        titulo = t
        dentro = _fechas(t)
        if dentro and dentro[0][0] > 15:          # tarjeta larga: el título va antes de la fecha
            titulo = t[:dentro[0][0]].rstrip(" ·–-")
        m = RUTA_MES.search(url)                  # documentos con año y mes en la ruta (ESMA)
        if m and (not f or f[:7] != f"{m.group(1)}-{m.group(2)}"):
            if True:
                f = f"{m.group(1)}-{m.group(2)}-01"
                hoy = datetime.now(timezone.utc).date().isoformat()
                if f > hoy:
                    f = None
        if not f or len(titulo) < 15:
            continue
        titulo = re.sub(r"^\s*(Investor (Alerts|Bulletins)\s*)+", "", titulo).strip()
        vistos.add(url)
        out.append({"fecha": f, "titulo": html.unescape(titulo)[:220], "url": url})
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
            got = []
            for url in [f["url"]] + f.get("otras", []):
                if not permitido(url):
                    continue
                pagina = leer(url)
                nuevos = extraer(pagina, url) or por_texto(pagina, url)
                if not nuevos:
                    depurar(pagina, url)
                got += nuevos
                time.sleep(1)
            vistos = set()
            got = [g for g in sorted(got, key=lambda x: x["fecha"], reverse=True) if not (g["url"] + g["titulo"] in vistos or vistos.add(g["url"] + g["titulo"]))][:POR_FUENTE]
            if not got:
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
