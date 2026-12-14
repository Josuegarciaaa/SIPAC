# SIPAC Coahuila — Sistema de Inteligencia y Patrullaje Cibernético

Patrullaje modular de fuentes de ciberseguridad (RSS, CISA KEV y NVD) con deduplicación en SQLite, puntuación 0–100, control de tasa y despacho multi-canal (Telegram, Discord, Mastodon, Facebook y TikTok).

## Estructura

```text
sipac/
├── patrol.py          # Orquestador CLI
├── sources.py         # Colectores RSS + CISA KEV + NVD
├── score.py           # Puntuación 0-100
├── store.py           # SQLite: deduplicación y estado
├── dispatch.py        # Canales de salida (Telegram, Discord, Mastodon, Facebook, TikTok)
├── tiktok_media.py    # Generador MP4 vertical (1080x1920) con ffmpeg
├── models.py          # Dataclass Item
├── config.yaml        # Fuentes, filtros, límites y canales
├── .env.example       # Variables de entorno para APIs
└── requirements.txt
```

## Puesta en marcha

### Windows (PowerShell)

```powershell
cd sipac
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # rellena tus credenciales
python patrol.py --dry-run    # prueba sin enviar mensajes
python patrol.py              # ejecución real
```

### Linux / macOS

```bash
cd sipac
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # rellena tus credenciales
python patrol.py --dry-run    # prueba sin enviar mensajes
python patrol.py              # ejecución real
```

## Configuración de APIs y canales

Activa o desactiva cada canal en `config.yaml` bajo `channels:`.

- **Telegram**: Habla con `@BotFather` (`/newbot`), obtén el token (`TELEGRAM_BOT_TOKEN`), añade el bot como administrador en tu canal y pon el `@canal` o ID en `TELEGRAM_CHAT_ID`.
- **Discord**: En el canal destino ve a *Editar canal → Integraciones → Webhooks*, crea uno y pega la URL en `DISCORD_WEBHOOK_URL`.
- **Mastodon**: En tu instancia ve a *Preferencias → Desarrollo → Nueva aplicación*, marca el permiso `write:statuses` y copia el token en `MASTODON_TOKEN` (y la URL base en `MASTODON_BASE_URL`).
- **Facebook**: En `developers.facebook.com` crea una app Business con `pages_manage_posts`, obtén un token de página (`/{page-id}?fields=access_token`) y rellena `FB_PAGE_ID` y `FB_PAGE_TOKEN`. Nota: hasta pasar la verificación de negocio de Meta, las publicaciones quedan en modo desarrollo.
- **TikTok (Content Posting API v2 + ffmpeg)**:
  1. Instala `ffmpeg` y asegúrate de que esté en el `PATH` (`ffmpeg -version`).
  2. Registra una app en TikTok for Developers con el producto **Content Posting API** y el scope `video.publish`.
  3. Coloca el token OAuth en `TIKTOK_ACCESS_TOKEN`.
  4. Ajusta `privacy_level` (`SELF_ONLY` mientras la app no esté auditada; `PUBLIC_TO_EVERYONE` tras la auditoría) y `duration_seconds` en `config.yaml`.
  5. `tiktok_media.py` genera un MP4 vertical (`1080x1920`, H.264 + pista AAC silenciosa) y `dispatch.py` lo sube en dos pasos (`/v2/post/publish/video/init/` + `PUT` a `upload_url`).
- **NVD**: Sin clave la API limita a 5 peticiones cada 30 s. Puedes solicitar una gratuita en `nvd.nist.gov/developers/request-an-api-key` y ponerla en `NVD_API_KEY` (en `.env`) o en `sources.nvd.api_key` (en `config.yaml`).

## Programación periódica

### Cron (Linux / macOS, cada 30 minutos)

```cron
*/30 * * * * cd /ruta/sipac && .venv/bin/python patrol.py >> patrol.log 2>&1
```

### Programador de tareas (Windows)

Crea una tarea que ejecute cada 30 minutos:

- **Programa**: `C:\ruta\sipac\.venv\Scripts\python.exe`
- **Argumentos**: `patrol.py`
- **Iniciar en**: `C:\ruta\sipac`
