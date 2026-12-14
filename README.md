# SIPAC Coahuila — Sistema de Inteligencia y Patrullaje Cibernético

Centro de monitoreo Táctico C4i para la **Guardia Estatal y Policía Cibernética de Coahuila (SSP Coahuila)**. Recolecta, clasifica, geolocaliza y evalúa en tiempo real publicaciones de **128 fuentes activas de Coahuila, Ciberseguridad y Patrullaje Federal** (**78 páginas de Facebook** vía RSSHub + Playwright/Browserless en Docker y **50 portales/secciones Web RSS XML**).

---

## Características Principales

- **128 Fuentes en 5 Regiones + Ciberincidentes + Federal:** Cobertura en **Sureste**, **Laguna**, **Centro**, **Carbonífera** y **Norte** (38 municipios), además de **Farándula / Tendencias**, fuentes de **Incidentes Cibernéticos** (`SILIKN`, `ESET`, `Kaspersky ES`, `Policía Cibernética`, `CONDUSEF`, `PROFECO`, `Ciberseguridad LATAM`, `Segu-Info`, `The Hacker News`, `RedesZone`, `MuySeguridad`, `Krebs`, `Dark Reading`, `Infosecurity`) y **Patrullaje Federal** (`Guardia Nacional`, `FGR`).
- **Doble Tubería de Recolección (cada 5 min):**
  - *Facebook vía RSSHub Docker (`127.0.0.1:1200`):* rotación en bloques balanceados con caché Redis (`900s`) para prevenir límites de tasa en GraphQL sin perder frescura.
  - *Portales Web XML Directos:* escaneo paralelo completo en cada ciclo sin depender de Facebook.
- **Motor Híbrido de Score Inteligente:**
  - Reglas determinísticas alineadas a los ejes **Estatal**, **Federal**, **Ciberseguridad** y **Tendencias / Viral / Farándula** (`0–100` con desglose en 5 dimensiones: Alcance poblacional, Severidad, Urgencia, Territorio Coahuila y Confirmación).
  - Desambiguación geográfica de homónimos (`Juárez`, `Hidalgo`, `Guerrero`, `Morelos`, `Escobedo`, etc.) y limpieza de menciones foráneas.
  - Fusión opcional con LLM (`Gemini`, `Groq` u `OpenAI` desde `.env`) preservando piso de gravedad y reglas de mitigación.
- **Interfaz Operativa Grafito Mate (C4i):**
  - Modo oscuro por defecto (`Alt+D` alterna oscuro/claro), vista dual **Tarjetas | Tabla** (`Alt+V`), agrupación por suceso (`Alt+G`), filtro de región, buscador de fuentes por canal (`Todas | Facebook | Web RSS`), corte ejecutivo de guardia (`Alt+R`) y exportación **CSV** compatible con Excel.
- **Despacho Directo a WhatsApp Windows:** Apertura en la aplicación nativa de escritorio hacia el chat configurado (ej. `CIBERNETICA SSP 2025`) con copia directa de fotografía PNG al portapapeles.
- **Acceso en Red Local (LAN / VPN) + QR:** Exposición controlada en `0.0.0.0:5173` con código QR listo para celulares de guardia.
- **Ciberseguridad Integrada:** Protección anti-spoofing de `X-Forwarded-For`, bloqueo CORS estricto a red local/VPN, guardia DNS Rebinding, bloqueo de rutas y sondeos maliciosos, auto-ban por IP, protección SSRF en proxy de imágenes, límite de tamaño de cuerpo (`64 KB`), prevención de inyección CSV, bloqueo de funciones administrativas al host local (`ADMIN_LOCAL_ONLY=true`) y registro de auditoría en SQLite WAL (`Escudo`).

---

## Estructura del Proyecto

```text
Patrullaje/
├── sipac/                  # Backend FastAPI, motor de score, SQLite WAL y recolector RSS
│   ├── api.py              # API REST, auto-scan cada 5 min y middlewares de seguridad
│   ├── config.yaml         # 128 fuentes (78 FB + 50 Web RSS de Coahuila y ciberincidentes) y retención 10 días
│   ├── score.py            # Motor de clasificación territorial (38 municipios / 5 regiones)
│   ├── sources.py          # Recolección dual RSSHub + Web RSS y enriquecimiento multimedia
│   ├── store.py            # Persistencia SQLite WAL con limpieza automática a 10 días
│   ├── ai_eval.py          # Clasificación híbrida opcional con Gemini / Groq / OpenAI
│   ├── .env.example        # Plantilla de variables de entorno (sin secretos reales)
│   └── requirements.txt
├── web/                    # Frontend React + Vite + proxy seguro hacia :8000
│   ├── src/App.jsx
│   ├── src/styles.css
│   ├── dev.mjs             # Lanzador unificado backend (:8000) + frontend (:5173) + IPs LAN
│   └── vite.config.js
└── rsshub/                 # Docker Compose endurecido (RSSHub + Browserless + Redis)
    ├── docker-compose.yml
    └── .env.example
```

---

## Arranque Rápido

### 1. Levantar RSSHub en Docker (para las 78 fuentes de Facebook)
```bash
cd rsshub
cp .env.example .env
# Opcional: genera un token aleatorio para BROWSERLESS_TOKEN en .env
docker compose up -d
```

### 2. Configurar Backend Python
```bash
cd sipac
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
```

### 3. Instalar Dependencias Frontend y Ejecutar el Sistema
```bash
cd ../web
npm install
cd ..
npm run dev
```

- Panel web local: `http://127.0.0.1:5173`
- Acceso desde otros equipos en red local / VPN: URL e IP mostradas en consola y en el botón **Red Local (QR)** de la cabecera.
- Instancia local RSSHub: `http://127.0.0.1:1200`
