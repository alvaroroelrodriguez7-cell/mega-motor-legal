"""Memoria compartida de la oficina: archivos JSON, bitácora y buzón entre integrantes."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

_cerrojo = threading.Lock()


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or ahora()).astimezone(timezone.utc).isoformat(timespec="seconds")


def desde_iso(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


class Almacen:
    def __init__(self, directorio: Path):
        self.dir = Path(directorio)
        self.dir.mkdir(parents=True, exist_ok=True)

    # ---------- JSON ----------
    def leer(self, nombre: str, defecto=None):
        ruta = self.dir / f"{nombre}.json"
        if not ruta.exists():
            return defecto
        with _cerrojo:
            return json.loads(ruta.read_text(encoding="utf-8"))

    def guardar(self, nombre: str, datos) -> None:
        ruta = self.dir / f"{nombre}.json"
        tmp = ruta.with_suffix(".tmp")
        with _cerrojo:
            tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(ruta)

    def _anexar(self, nombre: str, registro: dict) -> None:
        with _cerrojo:
            with open(self.dir / f"{nombre}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(registro, ensure_ascii=False) + "\n")

    def _lineas(self, nombre: str) -> list[dict]:
        ruta = self.dir / f"{nombre}.jsonl"
        if not ruta.exists():
            return []
        with _cerrojo:
            return [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()]

    # ---------- Bitácora (lo que hace cada integrante) ----------
    def registrar(self, miembro: str, texto: str, nivel: str = "info") -> None:
        self._anexar("bitacora", {"cuando": iso(), "miembro": miembro, "nivel": nivel, "texto": texto})
        marca = {"info": " ", "ok": "✓", "aviso": "!", "alarma": "🚨", "error": "✗"}.get(nivel, " ")
        print(f"[{miembro:<10}] {marca} {texto}", flush=True)

    def bitacora(self, ultimas: int = 200) -> list[dict]:
        return self._lineas("bitacora")[-ultimas:]

    # ---------- Buzón entre integrantes ----------
    def enviar(self, de: str, para: str, asunto: str, cuerpo: str = "", datos: dict | None = None,
               prioridad: str = "normal") -> dict:
        msg = {"id": uuid.uuid4().hex[:12], "cuando": iso(), "de": de, "para": para, "asunto": asunto,
               "cuerpo": cuerpo, "datos": datos or {}, "prioridad": prioridad}
        self._anexar("buzon", msg)
        return msg

    def mensajes(self, para: str | None = None, solo_pendientes: bool = False) -> list[dict]:
        leidos = {l["id"] for l in self._lineas("buzon_leidos")}
        out = []
        for m in self._lineas("buzon"):
            if para and m["para"] != para:
                continue
            m["leido"] = m["id"] in leidos
            if solo_pendientes and m["leido"]:
                continue
            out.append(m)
        return out

    def marcar_leido(self, msg_id: str) -> None:
        self._anexar("buzon_leidos", {"id": msg_id, "cuando": iso()})
