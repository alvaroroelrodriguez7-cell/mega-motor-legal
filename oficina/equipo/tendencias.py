"""1 · Tendencias: vigila los nichos, elige el que más tendencia tiene y da la alarma
cuando un vídeo hace 10 veces (o más) la media de su canal."""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import timedelta
from zoneinfo import ZoneInfo

from ..almacen import ahora, desde_iso, iso
from ..servicios import alertas, youtube
from .base import Integrante


class Tendencias(Integrante):
    clave, nombre, puesto = "tendencias", "Lucía", "Tendencias"

    def _vistas_canal(self, yt, canal_id: str, cache: dict) -> list[list]:
        horas = self.config["tendencias"]["cache_canales_horas"]
        c = cache.get(canal_id)
        if c and ahora() - desde_iso(c["cuando"]) < timedelta(hours=horas):
            return c["vistas"]
        vistas = [list(x) for x in yt.vistas_recientes_canal(canal_id, self.config["tendencias"]["videos_media_canal"])]
        cache[canal_id] = {"cuando": iso(), "vistas": vistas}
        return vistas

    def analizar_nicho(self, yt, nicho: str, cache: dict) -> dict | None:
        cfg, canal = self.config["tendencias"], self.config["canal"]
        try:
            ids = yt.buscar_videos(nicho, ahora() - timedelta(days=cfg["dias_ventana"]), canal["region"],
                                   canal["idioma"], cfg["videos_por_nicho"], solo_cortos=self.config.vertical)
            videos = yt.detalles_videos(ids)
        except Exception as e:  # cuota agotada, red, credenciales...
            self.log(f"No pude analizar «{nicho}»: {e}", "error")
            return None
        if not videos:
            return {"nicho": nicho, "puntuacion": 0, "mediana_vistas_dia": 0, "videos": [], "virales": 0}

        for v in videos:
            try:
                otros = [n for vid, n in self._vistas_canal(yt, v["canal_id"], cache) if vid != v["id"]]
            except Exception as e:
                self.log(f"Sin media para el canal {v['canal']}: {e}", "aviso")
                otros = []
            v["media_canal"] = round(statistics.fmean(otros)) if otros else None
            v["multiplo"] = round(v["vistas"] / v["media_canal"], 1) if v["media_canal"] else None
            v["vistas_dia"] = round(v["vistas"] / youtube.edad_dias(v["publicado"]))

        virales = [v for v in videos if (v["multiplo"] or 0) >= cfg["factor_alarma"]]
        mediana = statistics.median(v["vistas_dia"] for v in videos)
        # Puntuación de tendencia: ritmo típico de vistas, premiado por cuántos vídeos explotan.
        puntuacion = mediana * (1 + 2 * len(virales) / len(videos))
        videos.sort(key=lambda v: v["multiplo"] or 0, reverse=True)
        return {"nicho": nicho, "puntuacion": round(puntuacion), "mediana_vistas_dia": round(mediana),
                "virales": len(virales), "videos": videos[:12]}

    def _horas_recomendadas(self, videos: list[dict]) -> list[int]:
        """Horas (zona del canal) a las que publicaron los vídeos que mejor funcionan del nicho."""
        zona = ZoneInfo(self.config["canal"]["zona_horaria"])
        peso = Counter()
        for v in videos:
            peso[desde_iso(v["publicado"]).astimezone(zona).hour] += v["multiplo"] or 1
        return [h for h, _ in peso.most_common(2)]

    def trabajar(self) -> dict:
        cfg = self.config["tendencias"]
        yt = youtube.crear(self.config)
        cache = self.almacen.leer("cache_canales", {})
        self.log(f"Revisando {len(self.config['nichos_candidatos'])} nichos (últimos {cfg['dias_ventana']} días)…")

        ranking = [r for n in self.config["nichos_candidatos"] if (r := self.analizar_nicho(yt, n, cache))]
        self.almacen.guardar("cache_canales", cache)
        ranking.sort(key=lambda r: r["puntuacion"], reverse=True)
        if not ranking or ranking[0]["puntuacion"] == 0:
            self.log("No hay datos de tendencias esta vez.", "aviso")
            return {}

        # --- Nicho del canal: el que más tendencia tiene (o varios, si así se configura) ---
        canal = self.almacen.leer("canal", {})
        ganadores = [r["nicho"] for r in ranking[: cfg["nichos_a_trabajar"]]]
        if not canal.get("nichos"):
            canal["nichos"] = ganadores
            canal["elegido"] = iso()
            self.almacen.guardar("canal", canal)
            self.log(f"Nicho elegido para el canal: {', '.join(ganadores)} (el de más tendencia)", "ok")
        else:
            propio = max((r["puntuacion"] for r in ranking if r["nicho"] in canal["nichos"]), default=0)
            lider = ranking[0]
            if lider["nicho"] not in canal["nichos"] and lider["puntuacion"] > 1.5 * propio:
                self.avisar("jefatura", f"«{lider['nicho']}» supera a tu nicho",
                            f"Puntuación {lider['puntuacion']} frente a {propio}. "
                            "Si quieres cambiar, ejecuta: python -m oficina tendencias --elegir-nicho")
                self.log(f"«{lider['nicho']}» está superando al nicho del canal", "aviso")

        # --- Alarmas 10x ---
        enviadas = set(self.almacen.leer("alarmas_enviadas", []))
        nuevas = []
        for r in ranking:
            for v in r["videos"]:
                if (v["multiplo"] or 0) >= cfg["factor_alarma"] and v["id"] not in enviadas:
                    enviadas.add(v["id"])
                    nuevas.append({**v, "nicho": r["nicho"]})
                    titulo = f"Vídeo {v['multiplo']:.0f}x la media en «{r['nicho']}»"
                    texto = (f"«{v['titulo']}» ({v['canal']}): {v['vistas']:,} vistas; "
                             f"su canal suele hacer {v['media_canal']:,}.").replace(",", ".")
                    alertas.notificar(self.config, self.almacen, self.clave, titulo, texto,
                                      f"https://youtu.be/{v['id']}")
                    self.log(titulo, "alarma")
                    if r["nicho"] in canal["nichos"]:
                        self.avisar("guion", f"Tema caliente: {v['titulo']}", texto,
                                    {"video": v, "nicho": r["nicho"]}, prioridad="alta")
        self.almacen.guardar("alarmas_enviadas", sorted(enviadas))

        # --- Temas para el guionista y horas de publicación del nicho ---
        del_canal = [v | {"nicho": r["nicho"]} for r in ranking if r["nicho"] in canal["nichos"] for v in r["videos"]]
        del_canal.sort(key=lambda v: v["multiplo"] or 0, reverse=True)
        informe = {
            "fecha": iso(), "nichos_canal": canal["nichos"], "ranking": ranking,
            "temas": [{"referencia": v["titulo"], "video_id": v["id"], "canal": v["canal"], "nicho": v["nicho"],
                       "multiplo": v["multiplo"], "vistas": v["vistas"]} for v in del_canal[:10]],
            "horas_recomendadas": self._horas_recomendadas(del_canal[:10]),
            "alarmas_nuevas": len(nuevas),
        }
        self.almacen.guardar("tendencias", informe)
        top = ", ".join(f"{r['nicho']} ({r['puntuacion']})" for r in ranking[:3])
        self.log(f"Ranking: {top}. Alarmas nuevas: {len(nuevas)}", "ok")
        return informe

    def elegir_nicho_de_nuevo(self) -> None:
        canal = self.almacen.leer("canal", {})
        canal.pop("nichos", None)
        self.almacen.guardar("canal", canal)
