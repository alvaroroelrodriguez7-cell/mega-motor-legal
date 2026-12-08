"""3 · Voz y audio: locución por escenas, sin silencio al inicio (el gancho suena en el primer
segundo), volumen normalizado para YouTube y música de fondo opcional."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import requests

from ..medios import duracion, ffmpeg
from .base import Integrante

PAUSA_ENTRE_ESCENAS = 0.12


class Voz(Integrante):
    clave, nombre, puesto = "voz", "Sara", "Voz y audio"

    def proveedor(self) -> str:
        p = self.config["voz"]["proveedor"]
        if p != "auto":
            return p
        if self.config.secreto("ELEVENLABS_API_KEY"):
            return "elevenlabs"
        if self.config.secreto("OPENAI_API_KEY"):
            return "openai"
        if shutil.which("espeak-ng") or shutil.which("espeak"):
            return "espeak"
        return "silencio"

    # ---------- proveedores ----------
    def _elevenlabs(self, texto: str, destino: Path) -> Path:
        cfg = self.config["voz"]
        r = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{cfg['elevenlabs_voz']}",
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": self.config.secreto("ELEVENLABS_API_KEY")},
            json={"text": texto, "model_id": cfg["elevenlabs_modelo"],
                  "voice_settings": {"stability": 0.4, "similarity_boost": 0.8, "style": 0.35}},
            timeout=120)
        r.raise_for_status()
        destino = destino.with_suffix(".mp3")
        destino.write_bytes(r.content)
        return destino

    def _openai(self, texto: str, destino: Path) -> Path:
        cfg = self.config["voz"]
        r = requests.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {self.config.secreto('OPENAI_API_KEY')}"},
            json={"model": cfg["openai_modelo"], "voice": cfg["openai_voz"], "input": texto, "response_format": "mp3",
                  "instructions": "Narrador de YouTube en español, enérgico, ritmo rápido, arranca sin pausa."},
            timeout=120)
        r.raise_for_status()
        destino = destino.with_suffix(".mp3")
        destino.write_bytes(r.content)
        return destino

    def _espeak(self, texto: str, destino: Path) -> Path:
        binario = shutil.which("espeak-ng") or shutil.which("espeak")
        destino = destino.with_suffix(".wav")
        subprocess.run([binario, "-v", "es", "-s", "175", "-w", str(destino), texto], check=True)
        return destino

    def _silencio(self, texto: str, destino: Path) -> Path:
        """Modo demo sin voz: pista muda con la duración que tendría la locución."""
        segundos = max(len(texto.split()) / self.config["voz"]["palabras_por_segundo"], 1.2)
        destino = destino.with_suffix(".wav")
        ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{segundos:.2f}", destino)
        return destino

    # ---------- trabajo ----------
    def grabar(self, guion: dict, carpeta: Path) -> dict:
        proveedor = self.proveedor()
        sintetizar = getattr(self, f"_{proveedor}")
        if proveedor == "silencio":
            self.log("Sin proveedor de voz configurado: pista muda con tiempos estimados.", "aviso")
        dir_voz = carpeta / "voz"
        dir_voz.mkdir(parents=True, exist_ok=True)

        piezas, tiempos, t = [], [], 0.0
        for i, escena in enumerate(guion["escenas"], 1):
            crudo = sintetizar(escena["narracion"], dir_voz / f"escena_{i:02d}_crudo")
            limpio = dir_voz / f"escena_{i:02d}.wav"
            # Quita el silencio inicial de cada escena: el gancho arranca en el fotograma 0.
            recorte = "" if proveedor == "silencio" else \
                "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,"
            ffmpeg("-i", crudo, "-af", f"{recorte}apad=pad_dur={PAUSA_ENTRE_ESCENAS}",
                   "-ar", "48000", "-ac", "1", limpio)
            d = duracion(limpio)
            tiempos.append({"escena": i, "inicio": round(t, 3), "fin": round(t + d, 3), "duracion": round(d, 3)})
            piezas.append(limpio)
            t += d

        lista = dir_voz / "lista.txt"
        lista.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in piezas), encoding="utf-8")
        unida = dir_voz / "voz_unida.wav"
        ffmpeg("-f", "concat", "-safe", "0", "-i", lista, "-c", "copy", unida)

        final = carpeta / "audio.wav"
        musica = self.config["voz"]["musica_fondo"]
        filtro_voz = "loudnorm=I=-14:TP=-1.5:LRA=11"  # sonoridad de referencia de YouTube
        if musica and Path(musica).exists():
            vol = self.config["voz"]["volumen_musica"]
            ffmpeg("-i", unida, "-stream_loop", "-1", "-i", musica, "-filter_complex",
                   f"[0:a]{filtro_voz}[v];[1:a]volume={vol}[m];[v][m]amix=inputs=2:duration=first:dropout_transition=0",
                   "-ar", "48000", final)
        elif proveedor == "silencio":
            shutil.copy(unida, final)
        else:
            ffmpeg("-i", unida, "-af", filtro_voz, "-ar", "48000", final)

        self.log(f"Locución lista con {proveedor}: {t:.1f} s en {len(piezas)} escenas.", "ok")
        return {"audio": str(final), "proveedor": proveedor, "duracion": round(t, 2), "tiempos": tiempos}
