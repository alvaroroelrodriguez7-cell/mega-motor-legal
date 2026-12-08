"""7 · Retención: lee la curva de audiencia de cada vídeo. Si la gente se va en el segundo 3,
manda un aviso al guionista para que analice y mejore."""
from __future__ import annotations

from ..almacen import ahora, desde_iso, iso
from ..servicios import youtube
from .base import Integrante


def interpolar(curva: list[tuple], fraccion: float) -> float:
    if fraccion <= curva[0][0]:
        return curva[0][1]
    for (x0, y0, *_), (x1, y1, *_) in zip(curva, curva[1:]):
        if x0 <= fraccion <= x1:
            return y0 + (y1 - y0) * (fraccion - x0) / ((x1 - x0) or 1)
    return curva[-1][1]


class Retencion(Integrante):
    clave, nombre, puesto = "retencion", "Nora", "Retención"

    def trabajar(self) -> list[dict]:
        cfg = self.config["retencion"]
        seg = cfg["segundo_critico"]
        for msg in self.pendientes():  # respuestas del guionista a avisos anteriores
            self.log(f"Mateo respondió («{msg['asunto']}»): {msg['cuerpo']}")
            self.almacen.marcar_leido(msg["id"])
        producciones = self.almacen.leer("producciones", [])
        yt, revisados = None, []
        for p in producciones:
            if not p.get("video_id") or p.get("retencion", {}).get("avisado"):
                continue
            publicado = desde_iso(p.get("publicar_en") or p["creado"])
            horas = (ahora() - publicado).total_seconds() / 3600
            if not self.config.demo and (horas < cfg["horas_minimas"] or horas > cfg["dias_seguimiento"] * 24):
                continue
            yt = yt or youtube.crear(self.config)
            try:
                curva = yt.curva_retencion(p["video_id"], publicado)
            except Exception as e:
                self.log(f"Sin datos de retención para «{p['titulo']}»: {e}", "aviso")
                continue
            if not curva:
                self.log(f"«{p['titulo']}» aún no tiene curva de retención.")
                continue

            dur = max(p.get("duracion", 0), 1)
            base = curva[0][1] or 1  # los shorts pueden superar el 100 % por las repeticiones

            def en(s: float) -> float:
                return interpolar(curva, min(s / dur, 1)) / base

            inicio = {s: round(en(s), 3) for s in range(0, min(int(dur), 10) + 1)}
            critica = en(seg)
            caidas = [(round(curva[k][0] * dur, 1), curva[k - 1][1] - curva[k][1]) for k in range(1, len(curva))]
            mayor = max(caidas, key=lambda c: c[1]) if caidas else (0, 0)
            p["retencion"] = {"fecha": iso(), "al_1s": round(en(1), 3), f"al_{seg}s": round(critica, 3),
                              "al_5s": round(en(5), 3), "curva_inicio": inicio, "mayor_caida_s": mayor[0],
                              "rendimiento_relativo": round(sum(c[2] for c in curva[:10]) / min(len(curva), 10), 2),
                              "avisado": False}
            self.log(f"«{p['titulo']}»: sigue el {critica:.0%} en el segundo {seg} "
                     f"(mayor caída hacia el segundo {mayor[0]}).")
            if critica < cfg["umbral"]:
                self.avisar("guion", f"Se van en el segundo {seg}: {p['titulo']}",
                            f"Solo sigue el {critica:.0%} en el segundo {seg} (umbral {cfg['umbral']:.0%}). "
                            "Revisa el gancho y mejora los próximos guiones.",
                            {"video_id": p["video_id"], "titulo": p["titulo"], "gancho": p["gancho"],
                             "gancho_pantalla": p.get("gancho_pantalla", ""), "primera_escena": p["primera_escena"],
                             "segundo_critico": seg, "retencion_critica": round(critica, 3),
                             "curva_inicio": inicio}, prioridad="alta")
                p["retencion"]["avisado"] = True
                self.log(f"Aviso enviado al guionista: «{p['titulo']}» pierde gente en el segundo {seg}.", "aviso")
            revisados.append(p)
        self.almacen.guardar("producciones", producciones)
        if not revisados:
            self.log("No hay vídeos con datos de retención nuevos.")
        return revisados
