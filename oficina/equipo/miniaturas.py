"""5 · Miniaturas: crea 10 versiones, puntúa cada una y se queda con la que más clics promete.
Después de publicar, prueba las finalistas con datos reales (rotación) y deja la ganadora."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from ..almacen import ahora, desde_iso, iso
from ..medios import fuente, partir_texto
from ..servicios import youtube
from ..servicios.claude import Claude, ErrorClaude
from .animacion import PALETAS, _rgb
from .base import Integrante

W, H = 1280, 720
DISENOS = ["texto_izq", "texto_der", "centro", "franja", "flecha", "signo", "dividido"]
PALETAS_MINI = [("#ffd400", "#000000"), ("#ffffff", "#e10600"), ("#00e5ff", "#000000"), ("#ff2e63", "#ffffff"),
                ("#7cffcb", "#000000"), ("#ffea00", "#1a1a1a"), ("#ffffff", "#000000"), ("#ff9f1c", "#000000")]

ESQUEMA_PUNTOS = {
    "type": "object",
    "properties": {"puntuaciones": {"type": "array", "items": {
        "type": "object",
        "properties": {"version": {"type": "integer"}, "ctr_estimado": {"type": "number"}, "motivo": {"type": "string"}},
        "required": ["version", "ctr_estimado", "motivo"], "additionalProperties": False}}},
    "required": ["puntuaciones"], "additionalProperties": False,
}


def _luminancia(rgb) -> float:
    c = [(v / 255) / 12.92 if v <= 10 else (((v / 255) + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contraste(a, b) -> float:
    la, lb = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _colorido(img: Image.Image) -> float:
    """Métrica de Hasler-Süsstrunk."""
    a = np.asarray(img.convert("RGB").resize((320, 180)), dtype=np.float32)
    rg, yb = a[..., 0] - a[..., 1], 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


class Miniaturas(Integrante):
    clave, nombre, puesto = "miniaturas", "Vera", "Miniaturas"

    def __init__(self, config, almacen):
        super().__init__(config, almacen)
        self.claude = Claude(config["guion"]["modelo"])

    # ---------- diseño ----------
    def _fondo(self, ruta: Path, rnd: random.Random) -> Image.Image:
        img = ImageOps.fit(Image.open(ruta).convert("RGB"), (W, H), centering=(0.5, rnd.uniform(0.3, 0.7)))
        img = ImageEnhance.Color(img).enhance(1.5)
        return ImageEnhance.Contrast(img).enhance(1.25)

    def _dibujar(self, fondo: Image.Image, texto: str, diseno: str, color: str, borde: str, acento: str) -> tuple[Image.Image, tuple]:
        img = fondo.copy().convert("RGBA")
        d = ImageDraw.Draw(img)
        texto = texto.upper()
        if diseno in ("texto_izq", "texto_der"):
            ancho = int(W * 0.56)
            x0 = 40 if diseno == "texto_izq" else W - ancho - 20
            sombra = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sombra).rectangle((x0 - 40, 0, x0 + ancho + 20, H), fill=(0, 0, 0, 120))
            img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(40)))
            caja = (x0, 60, x0 + ancho, H - 60)
        elif diseno == "franja":
            franja = Image.new("RGBA", (W * 2, 300), (*_rgb(acento), 235))
            franja = franja.rotate(-8, expand=True)
            img.alpha_composite(franja, (-W // 2, H // 2 - franja.height // 2))
            caja = (80, H // 2 - 130, W - 80, H // 2 + 130)
        elif diseno == "dividido":
            d.rectangle((0, 0, W // 2, H), fill=(*_rgb(acento), 255))
            caja = (30, 80, W // 2 - 20, H - 80)
        else:
            caja = (70, 70, W - 70, H - 70)

        x0, y0, x1, y1 = caja
        tam = 200
        while tam > 40:
            fnt = fuente(tam, gruesa=True)
            lineas = partir_texto(texto, fnt, x1 - x0, separador="  ")  # el contorno se come los espacios
            alto = len(lineas) * tam * 1.05
            if alto <= (y1 - y0) and all(fnt.getlength(l) <= x1 - x0 for l in lineas) and len(lineas) <= 3:
                break
            tam -= 8
        y = y0 + ((y1 - y0) - alto) / 2
        bbox = [W, H, 0, 0]
        for linea in lineas:
            ancho_l = fnt.getlength(linea)
            x = x0 + ((x1 - x0) - ancho_l) / 2 if diseno in ("centro", "franja", "signo", "flecha") else x0
            d.text((x, y), linea, font=fnt, fill=color, stroke_width=max(5, tam // 18), stroke_fill=borde)
            bbox = [min(bbox[0], x), min(bbox[1], y), max(bbox[2], x + ancho_l), max(bbox[3], y + tam)]
            y += tam * 1.05

        if diseno == "flecha":
            ax, ay = W - 230, H - 210
            d.polygon([(ax, ay), (ax + 150, ay + 60), (ax + 60, ay + 80), (ax + 90, ay + 170), (ax + 40, ay + 180),
                       (ax + 15, ay + 95), (ax - 40, ay + 140)], fill=acento, outline=borde, width=6)
        elif diseno == "signo":
            f2 = fuente(300, gruesa=True)
            d.text((W - 240, 40), "?", font=f2, fill=acento, stroke_width=12, stroke_fill=borde)
        return img.convert("RGB"), tuple(int(v) for v in bbox)

    # ---------- puntuación ----------
    def _heuristica(self, img: Image.Image, bbox: tuple, texto: str, color: str) -> dict:
        x0, y0, x1, y1 = bbox
        recorte = img.crop((max(x0 - 20, 0), max(y0 - 20, 0), min(x1 + 20, W), min(y1 + 20, H)))
        medio = tuple(int(v) for v in np.asarray(recorte).reshape(-1, 3).mean(axis=0))
        legibilidad = min(_contraste(_rgb(color), medio) / 7, 1)
        tamano = min(((y1 - y0) / H) / 0.35, 1)
        n = len(texto.split())
        palabras = {1: 0.8, 2: 1.0, 3: 1.0, 4: 0.85}.get(n, 0.5)
        color_s = min(_colorido(img) / 90, 1)
        movil = np.asarray(img.convert("L").resize((168, 94)), dtype=np.float32)  # tamaño real en el móvil
        nitidez = min(float(movil.std()) / 70, 1)
        bordes = np.asarray(img.convert("L").resize((320, 180)).filter(ImageFilter.FIND_EDGES), dtype=np.float32)
        densidad = float((bordes > 60).mean())
        foco = 1 - min(abs(densidad - 0.1) / 0.15, 1)
        total = 30 * legibilidad + 20 * tamano + 15 * palabras + 15 * color_s + 10 * nitidez + 10 * foco
        return {"total": round(total, 1), "legibilidad": round(legibilidad, 2), "tamano_texto": round(tamano, 2),
                "palabras": n, "colorido": round(color_s, 2), "lectura_movil": round(nitidez, 2), "foco": round(foco, 2)}

    def _puntuar_con_claude(self, versiones: list[dict], titulo: str, nicho: str) -> dict[int, dict]:
        if not (self.config["miniaturas"]["usar_claude"] and self.claude.disponible()):
            return {}
        pequenas = []
        for v in versiones:
            p = Path(v["ruta"]).with_name(Path(v["ruta"]).stem + "_peq.jpg")
            Image.open(v["ruta"]).resize((640, 360)).save(p, quality=85)
            pequenas.append(p)
        try:
            r = self.claude.json(
                "Eres experto en miniaturas de YouTube y en predecir su CTR.",
                f"Título del vídeo: «{titulo}». Nicho: {nicho}. Hay {len(versiones)} miniaturas (Imagen 1 = versión 1). "
                "Estima para cada una el CTR relativo (0-100) que tendría en el feed del móvil, "
                "valorando legibilidad a tamaño pequeño, curiosidad, contraste y claridad del foco.",
                ESQUEMA_PUNTOS, imagenes=pequenas, esfuerzo="medium")
            return {p["version"]: p for p in r["puntuaciones"]}
        except ErrorClaude as e:
            self.log(f"Claude no pudo puntuar ({e}); solo heurística.", "aviso")
            return {}
        finally:
            for p in pequenas:
                p.unlink(missing_ok=True)

    # ---------- trabajo ----------
    def crear(self, guion: dict, anim: dict, carpeta: Path, ident: str) -> dict:
        n = self.config["miniaturas"]["versiones"]
        rnd = random.Random(ident + "mini")
        dir_m = carpeta / "miniaturas"
        dir_m.mkdir(parents=True, exist_ok=True)
        fondos = sorted(Path(anim["fondos"]).glob("escena_*.jpg"))
        textos = [t for t in guion["textos_miniatura"] if t.strip()] or [guion["gancho_pantalla"]]
        # 10 versiones distintas entre sí: se reparten todos los diseños y todos los textos.
        disenos = DISENOS[:]
        rnd.shuffle(disenos)
        elegidas, vistos = [], set()
        for i in range(len(disenos) * len(textos)):
            dz, tx = disenos[i % len(disenos)], textos[(i + i // len(disenos)) % len(textos)]
            if (dz, tx) not in vistos:
                vistos.add((dz, tx))
                elegidas.append((dz, tx, rnd.randrange(len(PALETAS_MINI))))
            if len(elegidas) == n:
                break

        versiones = []
        for i, (dz, tx, pal) in enumerate(elegidas, 1):
            color, borde = PALETAS_MINI[pal]
            acento = PALETAS[rnd.randrange(len(PALETAS))][2]
            fondo = self._fondo(fondos[(i - 1) % len(fondos)], rnd)
            img, bbox = self._dibujar(fondo, tx, dz, color, borde, acento)
            ruta = dir_m / f"version_{i:02d}.png"
            img.save(ruta, optimize=True)
            versiones.append({"version": i, "ruta": str(ruta), "diseno": dz, "texto": tx,
                              "heuristica": self._heuristica(img, bbox, tx, color)})

        ia = self._puntuar_con_claude(versiones, guion["titulos"][0], guion["referencia"]["nicho"])
        for v in versiones:
            h = v["heuristica"]["total"]
            if v["version"] in ia:
                v["claude"] = ia[v["version"]]
                v["puntuacion"] = round(0.5 * h + 0.5 * ia[v["version"]]["ctr_estimado"], 1)
            else:
                v["puntuacion"] = h
        versiones.sort(key=lambda v: v["puntuacion"], reverse=True)
        ganadora = versiones[0]
        self.log(f"{len(versiones)} miniaturas analizadas. Gana la v{ganadora['version']} "
                 f"«{ganadora['texto']}» ({ganadora['diseno']}, {ganadora['puntuacion']} pts)"
                 f"{' con visión de Claude' if ia else ''}.", "ok")
        return {"ganadora": ganadora["ruta"], "ranking": versiones,
                "finalistas": [v["ruta"] for v in versiones[: self.config["miniaturas"]["finalistas_prueba_real"]]]}

    # ---------- prueba real tras publicar ----------
    def rotar(self, forzar: bool = False) -> None:
        """Rota las finalistas cada `horas_por_variante` y deja la que más vistas por hora consigue.

        Es una aproximación: las vistas por hora también dependen del día y la hora. Para una prueba
        A/B exacta usa «Probar y comparar» de YouTube Studio con estas mismas finalistas.
        """
        horas = self.config["miniaturas"]["horas_por_variante"]
        producciones = self.almacen.leer("producciones", [])
        yt = None
        for p in producciones:
            prueba = p.get("prueba_miniaturas")
            if not prueba or prueba["estado"] != "en_curso" or not p.get("video_id"):
                continue
            if not self.config.demo and p.get("publicar_en") and desde_iso(p["publicar_en"]) > ahora():
                continue
            yt = yt or youtube.crear(self.config)
            if prueba.get("inicio") is None:
                prueba.update(inicio=iso(), vistas_inicio=yt.vistas(p["video_id"]))
                continue
            transcurridas = (ahora() - desde_iso(prueba["inicio"])).total_seconds() / 3600
            if transcurridas < horas and not forzar:
                continue
            vistas = yt.vistas(p["video_id"])
            ritmo = (vistas - prueba["vistas_inicio"]) / max(transcurridas, 1e-6)
            prueba["resultados"].append({"miniatura": prueba["finalistas"][prueba["actual"]],
                                         "vistas_hora": round(ritmo, 1), "horas": round(transcurridas, 2)})
            self.log(f"«{p['titulo']}»: miniatura {prueba['actual'] + 1} → {ritmo:.1f} vistas/hora")
            if prueba["actual"] + 1 < len(prueba["finalistas"]):
                prueba["actual"] += 1
                yt.poner_miniatura(p["video_id"], Path(prueba["finalistas"][prueba["actual"]]))
                prueba.update(inicio=iso(), vistas_inicio=vistas)
            else:
                mejor = max(prueba["resultados"], key=lambda r: r["vistas_hora"])
                yt.poner_miniatura(p["video_id"], Path(mejor["miniatura"]))
                prueba.update(estado="terminada", ganadora=mejor["miniatura"])
                self.log(f"Prueba terminada en «{p['titulo']}»: se queda {Path(mejor['miniatura']).name} "
                         f"({mejor['vistas_hora']} vistas/hora).", "ok")
        self.almacen.guardar("producciones", producciones)
