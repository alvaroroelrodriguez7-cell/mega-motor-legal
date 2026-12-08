"""6 · Studio: sube el vídeo con título, descripción, etiquetas y miniatura, programado para
la hora en que la audiencia está conectada."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..almacen import ahora, desde_iso
from ..servicios import youtube
from .base import Integrante


class Studio(Integrante):
    clave, nombre, puesto = "studio", "Hugo", "Studio"

    def horas_audiencia(self) -> tuple[list[int], str]:
        st = self.config["studio"]
        if st["horas_audiencia"]:
            return sorted(st["horas_audiencia"]), "tu audiencia (YouTube Studio)"
        recomendadas = self.almacen.leer("tendencias", {}).get("horas_recomendadas")
        if recomendadas:
            return sorted(recomendadas), "los vídeos que mejor funcionan del nicho"
        return sorted(st["horas_por_defecto"]), "horario por defecto"

    def hora_publicacion(self) -> tuple[datetime, str]:
        zona = ZoneInfo(self.config["canal"]["zona_horaria"])
        horas, origen = self.horas_audiencia()
        ocupadas = {p["publicar_en"] for p in self.almacen.leer("producciones", []) if p.get("publicar_en")}
        local = ahora().astimezone(zona)
        for dias in range(0, 14):
            dia = (local + timedelta(days=dias)).date()
            for h in horas:
                momento = datetime(dia.year, dia.month, dia.day, h, tzinfo=zona) \
                    - timedelta(minutes=self.config["studio"]["adelanto_minutos"])
                # YouTube exige que publishAt esté en el futuro; dejamos margen para la subida.
                if momento > local + timedelta(minutes=30) and momento.isoformat() not in ocupadas:
                    return momento, origen
        return local + timedelta(hours=1), origen

    def publicar(self, guion: dict, anim: dict, minis: dict, duracion: float) -> dict:
        momento, origen = self.hora_publicacion()
        hashtags = " ".join(f"#{e.replace(' ', '')}" for e in guion["etiquetas"][:3])
        descripcion = guion["descripcion"].strip()
        if self.config.vertical and "#shorts" not in descripcion.lower():
            descripcion += "\n\n#shorts"
        if hashtags.lower() not in descripcion.lower():
            descripcion += f" {hashtags}"
        meta = {"titulo": guion["titulos"][0], "descripcion": descripcion, "etiquetas": guion["etiquetas"],
                "duracion_s": round(duracion)}

        yt = youtube.crear(self.config)
        self.log(f"Subiendo «{meta['titulo']}», programado para {momento:%d/%m %H:%M} ({origen})…")
        video_id = yt.subir_video(Path(anim["video"]), meta, momento)
        miniatura_ok = True
        try:
            yt.poner_miniatura(video_id, Path(minis["ganadora"]))
        except Exception as e:  # canal sin verificar, cuota…
            miniatura_ok = False
            self.log(f"No se pudo poner la miniatura ({e}). Verifica el canal por teléfono.", "aviso")
        enlace = f"https://youtu.be/{video_id}"
        self.log(f"Subido: {enlace} · se publica el {momento:%d/%m a las %H:%M}.", "ok")
        return {"video_id": video_id, "enlace": enlace, "publicar_en": momento.isoformat(), "origen_hora": origen,
                "titulo": meta["titulo"], "miniatura_puesta": miniatura_ok}

    @staticmethod
    def publicado(p: dict) -> bool:
        return bool(p.get("video_id")) and (not p.get("publicar_en") or desde_iso(p["publicar_en"]) <= ahora())
