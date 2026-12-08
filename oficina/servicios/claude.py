"""Acceso a Claude (Anthropic) con salidas JSON validadas por esquema.

Credenciales: `ant auth login` (recomendado) o la variable ANTHROPIC_API_KEY.
Si no hay credenciales, `disponible()` devuelve False y cada integrante usa su
alternativa sin IA.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

try:
    import anthropic
except ImportError:  # pragma: no cover - dependencia opcional
    anthropic = None


class ErrorClaude(RuntimeError):
    pass


def _hay_credenciales() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    perfil = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "anthropic"
    return perfil.exists() and any(perfil.iterdir())


class Claude:
    def __init__(self, modelo: str = "claude-opus-5-5"):
        self.modelo = modelo
        self._cliente = None

    def disponible(self) -> bool:
        return anthropic is not None and _hay_credenciales() and os.environ.get("OFICINA_SIN_IA") != "1"

    @property
    def cliente(self):
        if self._cliente is None:
            self._cliente = anthropic.Anthropic()
        return self._cliente

    def json(self, sistema: str, prompt: str, esquema: dict, imagenes: list[Path] | None = None,
             esfuerzo: str = "high") -> dict:
        """Pide a Claude una respuesta que cumple `esquema` (JSON Schema) y la devuelve como dict."""
        contenido: list[dict] = []
        for i, ruta in enumerate(imagenes or []):
            contenido.append({"type": "text", "text": f"Imagen {i + 1}:"})
            contenido.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png" if str(ruta).endswith(".png") else "image/jpeg",
                "data": base64.standard_b64encode(Path(ruta).read_bytes()).decode()}})
        contenido.append({"type": "text", "text": prompt})
        try:
            # fallbacks="default": si el modelo rechaza la petición, la API la reintenta
            # con el modelo de respaldo adecuado dentro de la misma llamada.
            respuesta = self.cliente.beta.messages.create(
                model=self.modelo,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=sistema,
                output_config={"effort": esfuerzo, "format": {"type": "json_schema", "schema": esquema}},
                messages=[{"role": "user", "content": contenido}],
            )
        except anthropic.AuthenticationError as e:
            raise ErrorClaude("Credenciales de Anthropic no válidas (ejecuta `ant auth login`).") from e
        except anthropic.RateLimitError as e:
            raise ErrorClaude("Límite de uso de la API de Anthropic alcanzado; prueba más tarde.") from e
        except anthropic.APIStatusError as e:
            raise ErrorClaude(f"Error de la API de Anthropic ({e.status_code}): {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ErrorClaude("Sin conexión con la API de Anthropic.") from e

        if respuesta.stop_reason == "refusal":
            raise ErrorClaude("Claude declinó la petición.")
        if respuesta.stop_reason == "max_tokens":
            raise ErrorClaude("La respuesta de Claude se cortó por longitud.")
        texto = next((b.text for b in respuesta.content if b.type == "text"), "")
        return json.loads(texto)
