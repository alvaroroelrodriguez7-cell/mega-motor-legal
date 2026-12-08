"""YouTube simulado para el modo demo: mismos métodos que `YouTube`, datos inventados.

Sirve para ver la oficina funcionando de punta a punta sin cuentas ni claves.
Nada de lo que devuelve es real.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import Config

TEMAS = {
    "curiosidades del mundo": ["el país sin carreteras", "la isla de los gatos", "el pueblo sin sombra", "la ciudad bajo tierra"],
    "misterios sin resolver": ["el vuelo que nunca aterrizó", "las luces de Hessdalen", "el manuscrito Voynich", "el barco fantasma"],
    "historia oscura": ["la peste bailarina", "el emperador que declaró la guerra al mar", "la ciudad que se tragó el barro"],
    "inteligencia artificial": ["la IA que aprendió a mentir", "el robot que pidió vacaciones", "la IA que diseña chips"],
    "finanzas personales": ["la regla del 50/30/20", "el error que te hace pobre", "el truco del interés compuesto"],
    "datos de ciencia": ["el metal que se derrite en la mano", "el animal inmortal", "el sonido más fuerte de la historia"],
}
GENERICOS = ["el secreto que nadie cuenta", "lo que pasó después", "el dato que lo cambia todo", "el error de todos"]
FORMULAS = ["Nadie sabe por qué existe {t}", "{t}: la verdad", "Esto es {t} (y da miedo)", "Por qué {t} es real",
            "{t} en 60 segundos", "Lo que no te contaron de {t}"]


def _semilla(*partes) -> int:
    return int(hashlib.sha256("|".join(map(str, partes)).encode()).hexdigest()[:12], 16)


class YouTubeDemo:
    def __init__(self, config: Config):
        self.config = config
        self.ruta_estado = config.dir_datos / "demo_youtube.json"
        self.estado = json.loads(self.ruta_estado.read_text()) if self.ruta_estado.exists() else {"subidos": {}}
        self._videos: dict[str, dict] = {}
        self._canales: dict[str, list[tuple[str, int]]] = {}

    def _guardar(self):
        self.ruta_estado.write_text(json.dumps(self.estado, ensure_ascii=False, indent=2))

    def buscar_videos(self, consulta, publicado_despues, region, idioma, maximo=25, solo_cortos=False):
        dia = datetime.now(timezone.utc).date().isoformat()
        rnd = random.Random(_semilla(consulta, dia))
        # Popularidad del nicho: estable por nicho, con algo de ruido diario.
        popularidad = 0.4 + (_semilla(consulta) % 1000) / 1000 * 1.6 * rnd.uniform(0.85, 1.15)
        temas = TEMAS.get(consulta, GENERICOS)
        ids = []
        for i in range(maximo):
            vid = f"demo{_semilla(consulta, dia, i) % 10**8:08d}"
            canal = f"UCdemo{_semilla(consulta, i % 8) % 10**6:06d}"
            media = int(rnd.lognormvariate(math.log(8000 * popularidad), 0.8))
            factor = rnd.lognormvariate(0, 0.7)
            if rnd.random() < 0.015 * popularidad:  # algunos vídeos explotan
                factor = rnd.uniform(10, 28)
            horas = rnd.uniform(6, 24 * 7)
            hora_pub = rnd.choice([12, 13, 17, 18, 18, 19, 19, 20, 21])
            publicado = (datetime.now(timezone.utc) - timedelta(hours=horas)).replace(hour=hora_pub, minute=0, second=0)
            if publicado > datetime.now(timezone.utc):
                publicado -= timedelta(days=1)
            self._videos[vid] = {
                "id": vid, "titulo": rnd.choice(FORMULAS).format(t=rnd.choice(temas)).capitalize(),
                "canal_id": canal, "canal": f"Canal {consulta.split()[0].capitalize()} {i % 8 + 1}",
                "publicado": publicado.isoformat(), "vistas": int(media * factor),
                "likes": int(media * factor * 0.04), "comentarios": int(media * factor * 0.003),
                "duracion_s": rnd.randint(20, 59), "miniatura": "",
            }
            self._canales.setdefault(canal, [(f"{canal}-{k}", int(media * rnd.lognormvariate(0, 0.45))) for k in range(20)])
            ids.append(vid)
        return ids

    def detalles_videos(self, ids):
        return [self._videos[i] for i in ids if i in self._videos]

    def vistas_recientes_canal(self, canal_id, n=20):
        return self._canales.get(canal_id, [])[:n]

    # ---------- canal propio ----------
    def subir_video(self, ruta: Path, meta: dict, publicar_en):
        vid = f"demo-{_semilla(meta['titulo'], datetime.now().isoformat()) % 10**10:010d}"
        destino = self.config.dir_salida / "youtube_simulado" / f"{vid}.mp4"
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ruta, destino)
        self.estado["subidos"][vid] = {"meta": meta, "publicar_en": publicar_en.isoformat() if publicar_en else None,
                                       "subido": datetime.now(timezone.utc).isoformat(), "miniaturas": []}
        self._guardar()
        return vid

    def poner_miniatura(self, video_id, ruta):
        self.estado["subidos"].setdefault(video_id, {"miniaturas": []})["miniaturas"].append(
            {"ruta": str(ruta), "desde": datetime.now(timezone.utc).isoformat()})
        self._guardar()

    def vistas(self, video_id):
        info = self.estado["subidos"].get(video_id)
        if not info:
            return 0
        total, ahora = 0.0, datetime.now(timezone.utc)
        minis = info["miniaturas"] or [{"ruta": "", "desde": info["subido"]}]
        for i, m in enumerate(minis):
            ini = datetime.fromisoformat(m["desde"])
            fin = datetime.fromisoformat(minis[i + 1]["desde"]) if i + 1 < len(minis) else ahora
            ritmo = 40 + _semilla(m["ruta"]) % 120  # cada miniatura atrae a un ritmo distinto
            total += ritmo * max((fin - ini).total_seconds(), 0) / 3600
        return round(total + 50, 3)  # decimales: permite medir rotaciones rápidas en la demo

    def curva_retencion(self, video_id, publicado):
        rnd = random.Random(_semilla(video_id, "retencion"))
        gancho_flojo = rnd.random() < 0.5
        caida = 0.48 if gancho_flojo else 0.85   # cuánta gente sigue al pasar el segundo 3
        duracion = self.estado["subidos"].get(video_id, {}).get("meta", {}).get("duracion_s", 45) or 45
        filas = []
        for k in range(101):
            t = k / 100 * duracion
            if t <= 3:
                r = 1 - (1 - caida) * (t / 3) ** 1.5
            else:
                r = caida * math.exp(-(t - 3) / (duracion * 1.4))
            filas.append((k / 100, round(r, 4), round(0.35 if gancho_flojo else 0.62, 2)))
        return filas
