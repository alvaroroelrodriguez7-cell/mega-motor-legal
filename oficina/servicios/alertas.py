"""Alarmas hacia fuera de la oficina: consola + webhook (Slack/Discord) + Telegram."""
from __future__ import annotations

import requests

from ..almacen import Almacen
from ..config import Config


def notificar(config: Config, almacen: Almacen, de: str, titulo: str, texto: str, enlace: str = "") -> list[str]:
    """Envía una alarma por todos los canales configurados. Devuelve los canales que la recibieron."""
    mensaje = f"🚨 {titulo}\n{texto}" + (f"\n{enlace}" if enlace else "")
    almacen.enviar(de, "jefatura", titulo, mensaje, prioridad="alarma")
    canales = ["panel"]

    webhook = config.secreto("ALARMA_WEBHOOK_URL")
    if webhook:
        try:
            # "text" lo entiende Slack, "content" Discord
            requests.post(webhook, json={"text": mensaje, "content": mensaje[:1900]}, timeout=10).raise_for_status()
            canales.append("webhook")
        except requests.RequestException as e:
            almacen.registrar(de, f"No se pudo enviar la alarma al webhook: {e}", "error")

    token, chat = config.secreto("TELEGRAM_BOT_TOKEN"), config.secreto("TELEGRAM_CHAT_ID")
    if token and chat:
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat, "text": mensaje}, timeout=10).raise_for_status()
            canales.append("telegram")
        except requests.RequestException as e:
            almacen.registrar(de, f"No se pudo enviar la alarma a Telegram: {e}", "error")
    return canales
