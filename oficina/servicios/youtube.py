"""YouTube real: Data API v3 (búsqueda, subida, miniaturas) y Analytics API (retención).

Necesita `secretos/client_secret.json` (cliente OAuth de tipo "Aplicación de escritorio"
creado en Google Cloud). La primera vez abre el navegador para autorizar el canal y
guarda el token en `secretos/token_youtube.json`.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import Config

ALCANCES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def duracion_iso(texto: str) -> int:
    """'PT1M5S' -> 65"""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", texto or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _zulu(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class YouTube:
    def __init__(self, config: Config):
        self.config = config
        self._yt = None
        self._analytics = None

    # ---------- autenticación ----------
    def _credenciales(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        token = self.config.dir_secretos / "token_youtube.json"
        secreto = self.config.dir_secretos / "client_secret.json"
        creds = None
        if token.exists():
            creds = Credentials.from_authorized_user_file(str(token), ALCANCES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        elif not creds or not creds.valid:
            if not secreto.exists():
                raise RuntimeError(
                    f"Falta {secreto}. Crea un cliente OAuth (Aplicación de escritorio) en Google Cloud "
                    "y descárgalo ahí. Mientras tanto puedes usar --demo.")
            flujo = InstalledAppFlow.from_client_secrets_file(str(secreto), ALCANCES)
            creds = flujo.run_local_server(host="127.0.0.1", port=0, open_browser=True)
        token.write_text(creds.to_json(), encoding="utf-8")
        return creds

    @property
    def yt(self):
        if self._yt is None:
            from googleapiclient.discovery import build
            self._yt = build("youtube", "v3", credentials=self._credenciales(), cache_discovery=False)
        return self._yt

    @property
    def analytics(self):
        if self._analytics is None:
            from googleapiclient.discovery import build
            self._analytics = build("youtubeAnalytics", "v2", credentials=self._credenciales(), cache_discovery=False)
        return self._analytics

    # ---------- lectura ----------
    def buscar_videos(self, consulta: str, publicado_despues: datetime, region: str, idioma: str,
                      maximo: int = 25, solo_cortos: bool = False) -> list[str]:
        """search.list cuesta 100 unidades de cuota."""
        params = dict(part="id", q=consulta, type="video", order="viewCount", maxResults=min(maximo, 50),
                      publishedAfter=_zulu(publicado_despues), regionCode=region, relevanceLanguage=idioma)
        if solo_cortos:
            params["videoDuration"] = "short"
        r = self.yt.search().list(**params).execute()
        return [it["id"]["videoId"] for it in r.get("items", []) if it["id"].get("videoId")]

    def detalles_videos(self, ids: list[str]) -> list[dict]:
        out = []
        for i in range(0, len(ids), 50):
            r = self.yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50])).execute()
            for it in r.get("items", []):
                sn, st = it["snippet"], it.get("statistics", {})
                out.append({
                    "id": it["id"], "titulo": sn["title"], "canal_id": sn["channelId"], "canal": sn["channelTitle"],
                    "publicado": sn["publishedAt"], "vistas": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)), "comentarios": int(st.get("commentCount", 0)),
                    "duracion_s": duracion_iso(it["contentDetails"].get("duration", "")),
                    "miniatura": sn.get("thumbnails", {}).get("high", {}).get("url", ""),
                })
        return out

    def vistas_recientes_canal(self, canal_id: str, n: int = 20) -> list[tuple[str, int]]:
        """Vistas de los últimos `n` vídeos del canal (≈3 unidades de cuota)."""
        r = self.yt.channels().list(part="contentDetails", id=canal_id).execute()
        if not r.get("items"):
            return []
        subidas = r["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        p = self.yt.playlistItems().list(part="contentDetails", playlistId=subidas, maxResults=min(n, 50)).execute()
        ids = [it["contentDetails"]["videoId"] for it in p.get("items", [])]
        return [(v["id"], v["vistas"]) for v in self.detalles_videos(ids)]

    def vistas(self, video_id: str) -> int:
        d = self.detalles_videos([video_id])
        return d[0]["vistas"] if d else 0

    def curva_retencion(self, video_id: str, publicado: datetime) -> list[tuple[float, float, float]]:
        """[(fracción del vídeo, audienceWatchRatio, relativeRetentionPerformance)], 100 puntos."""
        hoy = datetime.now(timezone.utc).date()
        r = self.analytics.reports().query(
            ids="channel==MINE", startDate=str(publicado.date()), endDate=str(hoy),
            metrics="audienceWatchRatio,relativeRetentionPerformance",
            dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}").execute()
        return [(float(a), float(b), float(c)) for a, b, c in r.get("rows", [])]

    # ---------- escritura ----------
    def subir_video(self, ruta: Path, meta: dict, publicar_en: datetime | None) -> str:
        from googleapiclient.http import MediaFileUpload

        st = self.config["studio"]
        estado = {"privacyStatus": st["privacidad"], "selfDeclaredMadeForKids": False,
                  "containsSyntheticMedia": bool(st["contenido_sintetico"])}
        if publicar_en and st["privacidad"] == "public":
            # YouTube publica solo a la hora indicada: se sube privado con publishAt.
            estado.update(privacyStatus="private", publishAt=_zulu(publicar_en))
        cuerpo = {
            "snippet": {"title": meta["titulo"][:100], "description": meta["descripcion"][:5000],
                        "tags": meta.get("etiquetas", [])[:30], "categoryId": st["categoria"],
                        "defaultLanguage": self.config["canal"]["idioma"],
                        "defaultAudioLanguage": self.config["canal"]["idioma"]},
            "status": estado,
        }
        media = MediaFileUpload(str(ruta), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        peticion = self.yt.videos().insert(part="snippet,status", body=cuerpo, media_body=media)
        respuesta = None
        while respuesta is None:
            _, respuesta = peticion.next_chunk()
        return respuesta["id"]

    def poner_miniatura(self, video_id: str, ruta: Path) -> None:
        """Requiere que el canal esté verificado por teléfono (miniaturas personalizadas)."""
        from googleapiclient.http import MediaFileUpload
        self.yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(ruta), mimetype="image/png")).execute()


def crear(config: Config):
    if config.demo:
        from .demo import YouTubeDemo
        return YouTubeDemo(config)
    return YouTube(config)


def fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def edad_dias(publicado: str) -> float:
    return max((datetime.now(timezone.utc) - fecha(publicado)) / timedelta(days=1), 0.25)
