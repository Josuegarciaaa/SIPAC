import re
import unicodedata

# All 38 official municipalities of Coahuila de Zaragoza (alphabetical)
COAHUILA_MUNICIPALITIES = [
    "ABASOLO",
    "ACUÑA",
    "ALLENDE",
    "ARTEAGA",
    "CANDELA",
    "CASTAÑOS",
    "CUATRO CIÉNEGAS",
    "ESCOBEDO",
    "FRANCISCO I. MADERO",
    "FRONTERA",
    "GENERAL CEPEDA",
    "GUERRERO",
    "HIDALGO",
    "JIMÉNEZ",
    "JUÁREZ",
    "LAMADRID",
    "MATAMOROS",
    "MONCLOVA",
    "MORELOS",
    "MÚZQUIZ",
    "NADADORES",
    "NAVA",
    "OCAMPO",
    "PARRAS",
    "PIEDRAS NEGRAS",
    "PROGRESO",
    "RAMOS ARIZPE",
    "SABINAS",
    "SACRAMENTO",
    "SALTILLO",
    "SAN BUENAVENTURA",
    "SAN JUAN DE SABINAS",
    "SAN PEDRO",
    "SIERRA MOJADA",
    "TORREÓN",
    "VIESCA",
    "VILLA UNIÓN",
    "ZARAGOZA",
]

COAHUILA_REGIONS: dict[str, tuple[str, ...]] = {
    "Sureste": ("SALTILLO", "RAMOS ARIZPE", "ARTEAGA", "PARRAS", "GENERAL CEPEDA"),
    "Laguna": ("TORREÓN", "MATAMOROS", "SAN PEDRO", "FRANCISCO I. MADERO", "VIESCA"),
    "Centro": (
        "MONCLOVA", "FRONTERA", "CASTAÑOS", "SAN BUENAVENTURA", "CUATRO CIÉNEGAS",
        "NADADORES", "SACRAMENTO", "LAMADRID", "OCAMPO", "SIERRA MOJADA",
        "ABASOLO", "ESCOBEDO", "CANDELA",
    ),
    "Carbonífera": ("SABINAS", "SAN JUAN DE SABINAS", "MÚZQUIZ", "JUÁREZ", "PROGRESO"),
    "Norte": (
        "PIEDRAS NEGRAS", "ACUÑA", "NAVA", "ALLENDE", "MORELOS",
        "ZARAGOZA", "VILLA UNIÓN", "GUERRERO", "HIDALGO", "JIMÉNEZ",
    ),
}

# Rules mapped from "TEMAS GUARDIA PATRULLAJE" + Coahuila field incident vocabulary
PATROL_RULES = (
    # --- ESTATAL (Crítico / Alto impacto) ---
    ("Material explosivo / HAZMAT", "Estatal", 42, ("material explosivo", "material de riesgo", "material peligroso", "sustancia peligrosa", "derrame quimico", "fuga quimica", "pipa de gas", "cianuro", "acido sulfurico", "carga explosiva")),
    ("Amenazas en escuelas", "Estatal", 44, ("amenaza de tiroteo", "amenazas de tiroteos en escuelas", "tiroteos en escuelas", "amenazas en escuela", "tiroteo en escuela", "tiroteo", "amenaza escolar", "amenaza en plantel", "plantel escolar", "arma en escuela")),
    ("Narcomantas / Mensajes", "Estatal", 38, ("narcomanta", "narcomantas", "manta con amenaza", "cartulina con mensaje", "narcomensaje")),
    ("Homicidios / Restos / Hallazgos", "Estatal", 39, ("homicidio", "homicidios", "feminicidio", "ejecutado", "ejecutada", "hallan cuerpo", "cuerpo sin vida", "encuentran sin vida", "asesinato", "asesinan", "restos humanos", "osamenta", "fosa clandestina", "hallan huesos")),
    ("Menores / Personas desaparecidas", "Estatal", 42, ("menor desaparecid", "menores desaparecid", "persona desaparecid", "personas desaparecid", "joven desaparecid", "mujer desaparecid", "hombre desaparecid", "nino desaparecid", "nina desaparecid", "desaparecido en", "desaparecida en", "desaparecidos en", "reportan desaparecid", "alerta amber", "protocolo alba", "ficha de busqueda", "ficha de localizacion", "comision de busqueda", "jovencita desaparece", "persona no localizad", "personas no localizad", "no ha sido localizad")),
    ("Enfrentamientos / Balaceras", "Estatal", 40, ("enfrentamiento", "balacera", "balazos", "agresion armada", "detonaciones", "fuego cruzado", "persecucion armada", "baleado", "balean")),
    ("Secuestro / Privación", "Estatal", 38, ("secuestro", "privacion de la libertad", "levanton", "privado de su libertad")),
    ("Cobro de piso", "Estatal", 36, ("cobro de piso", "derecho de piso", "cuota ilegal")),
    ("Tropa del Infierno / 35 / Pizza", "Estatal", 38, ("tropa del infierno", "35 coahuila", "grupo operativo 35", "la chapiza", "la pizza")),
    ("Huachicol / Combustible ilícito", "Estatal", 34, ("huachicol", "combustible robado", "combustible ilicito", "hidrocarburo ilicito", "toma clandestina", "pipa de huachicol")),
    ("Venta de armas", "Estatal", 36, ("venta de armas", "trafico de armas", "arsenal", "armas largas", "arma de fuego", "cartuchos")),
    ("Venta de droga / Narcomenudeo", "Estatal", 32, ("venta de droga", "narcomenudeo", "metanfetamina", "fentanilo", "marihuana", "dosis de droga", "aseguramiento de cristal", "bolsitas de cristal", "cocaina")),
    ("Violencia familiar / Abuso sexual", "Estatal", 34, ("violencia familiar", "abuso sexual", "violacion", "agresion sexual", "golpea a su pareja", "maltrato infantil")),
    ("Asaltos / Robo violento", "Estatal", 30, ("asalto", "asaltan", "robo con violencia", "despojo", "atraco", "arma blanca", "machete", "apunalado", "apunalaron", "navajeado")),
    ("Mandos estatales", "Estatal", 28, ("comandante jaguar", "capitan hugo", "hugo gutierrez", "comandante varela", "mandos estatales", "mando estatal", "federico fernandez", "secretario de seguridad")),
    ("CERESO / Penal / Abuso de autoridad", "Estatal", 28, ("cereso", "penal femenil", "motin", "tortura", "torturas", "abuso de poder", "abuso de autoridad")),
    ("Operativos / Cateos / Detenciones", "Estatal", 28, ("detienen", "detenido", "detenida", "detencion", "detenciones", "cateo", "operativo", "aseguran", "vinculan a proceso", "aprehension", "orden de captura")),
    ("Accidentes graves / Atropellos", "Estatal", 26, ("atropella", "atropellan", "atropellado", "atropellada", "atropello", "accidente grave", "termina grave", "volcadura", "choca contra", "herido de gravedad", "accidente de motocicleta", "se dio a la fuga")),
    ("Incendios / Explosiones", "Estatal", 26, ("incendio provocado", "explosion", "fuga de gas", "se incendia")),
    ("Cambios / Mandos policiales", "Estatal", 22, ("cambio en la policia", "nuevo comisario", "director de policia", "policia municipal", "fiscalia")),
    ("Policía Estatal / SSP", "Estatal", 24, ("policia estatal", "secretaria de seguridad publica", "ssp coahuila", "fuerza coahuila", "policia accion y reaccion", "seguridad publica")),
    ("Venta clandestina", "Estatal", 22, ("venta clandestina", "alcohol clandestino", "clandestinaje")),
    ("Robo / Farderos / Vehículos", "Estatal", 20, ("robo de vehiculo", "auto robado", "moto robada", "cristalazo", "fardero", "farderos", "robo a casa", "robo a comercio", "robo hormiga")),
    ("Denuncias ciudadanas", "Estatal", 18, ("denuncian", "denuncia ciudadana", "vecinos estan", "piden ayuda", "exigen justicia")),
    ("Actores / Seguridad Coahuila", "Estatal", 16, ("ricardo mejia berdeja", "antonio flores", "tania flores", "manolo jimenez")),
    # --- FEDERAL ---
    ("Reclutamiento crimen org.", "Federal", 38, ("reclutamiento crimen organizado", "reclutamiento", "reclutan", "reclutamiento forzado", "oferta laboral falsa")),
    ("Terrorismo", "Federal", 40, ("terrorismo", "narcoterrorismo", "coche bomba", "artefacto explosivo")),
    ("Cárteles / CDN / Zetas", "Federal", 34, ("cartel del noreste", "los zetas", "zetas", "carteles", "crimen organizado", "sicarios", "celula delictiva")),
    ("Los Chukis / El del Sombrero", "Federal", 30, ("los chukis", "chukis", "el del sombrero", "la mayiza", "mayo zambada")),
    ("Autoridades / Analistas Fed.", "Federal", 22, ("harfuch", "garcia harfuch", "victor ruiz", "ignacio gomez villasenor", "silikn", "guardia nacional", "ejercito mexicano", "sedena", "fgr", "fiscalia general de la republica", "batallon", "deportada a estados unidos", "deportado a estados unidos")),
    # --- CIBERSEGURIDAD ---
    ("Pornografía infantil", "Ciberseguridad", 45, ("pornografia infantil", "explotacion infantil", "abuso sexual infantil", "caldo de pollo", "cp infantil", "material de abuso infantil", "csam")),
    ("Financieras fraudulentas", "Ciberseguridad", 42, ("financiera fraudulenta", "financieras fraudulentas", "torre saltillo", "montadeudas", "prestamo fraudulento", "caja de ahorro", "app de prestamos", "suplantacion de entidad financiera", "condusef alerta", "entidad financiera falsa")),
    ("Filtración bases de datos", "Ciberseguridad", 40, ("filtracion de base", "filtraciones bases de datos", "filtraciones", "base de datos", "datos expuestos", "filtracion de datos", "data breach", "breach", "data leak", "leaked database", "exposicion de datos", "ransomware", "secuestro de datos")),
    ("Venta de datos personales", "Ciberseguridad", 36, ("venta de datos personales", "venta de datos", "datos personales", "robo de identidad", "suplantacion de identidad", "dark web", "foro de hackers", "credenciales robadas", "robo de credenciales", "datos bancarios robados")),
    ("Hackeos / Cuenta hackeada", "Ciberseguridad", 36, ("hackeo", "hackeos", "mi cuenta fue hackeada", "cuenta fue hackeada", "cuenta hackeada", "robaron cuenta", "whatsapp hackeado", "secuestro de whatsapp", "ciberataque", "ciberataques", "ciberincidente", "ciberdelito", "vulnerabilidad critica", "zero-day", "zero day", "0-day", "malware", "troyano", "infostealer", "spyware", "spoof", "ataque informatico")),
    ("Extorsiones", "Ciberseguridad", 35, ("extorsion", "extorsiones", "secuestro virtual", "llamada de extorsion", "extorsion telefonica", "extorsion digital", "sextorsion", "montadeudas")),
    ("Fraudes piramidales", "Ciberseguridad", 38, ("fraude piramidal", "fraudes piramidales", "esquema ponzi", "flor de la abundancia", "inversion falsa", "criptoestafa", "estafa cripto", "estafa piramidal")),
    ("Fraudes / Estafas", "Ciberseguridad", 32, ("fraude", "fraudes", "estafa", "estafador", "defraud", "fraude digital", "fraude bancario", "estafas", "engano digital", "suplantacion")),
    ("Phishing / Links / Correos", "Ciberseguridad", 33, ("phishing", "links falsos", "link falso", "enlace falso", "correos falsos", "correo falso", "premios falsos", "premio falso", "smishing", "vishing", "enlaces falsos", "sitio falso", "pagina falsa", "mensaje falso", "sms falso")),
    ("Robos por plataformas", "Ciberseguridad", 31, ("robos por plataformas", "robo por plataforma", "marketplace", "transferencia falsa", "comprobante falso", "estafa en marketplace", "envios por indrive", "fraude en uber", "fraude en didi", "fraude en mercado libre")),
    ("Riesgos videojuegos / Grooming", "Ciberseguridad", 33, ("riesgos videojuegos", "riesgo en videojuegos", "grooming", "acoso en roblox", "acoso en free fire", "acoso en fortnite", "videojuegos", "roblox", "free fire", "fortnite", "minecraft", "ciberacoso", "acoso digital", "control parental")),
    ("Patrones delictivos", "Ciberseguridad", 28, ("patron delictivo", "patrones delictivos", "modus operandi", "policia cibernetica", "guardia cibernetica", "silikn", "victor ruiz", "ignacio gomez villasenor", "ciberpatrullaje")),
    # --- TENDENCIAS / VIRAL / FARÁNDULA ---
    ("Tendencias / Viral / Farándula", "Estatal", 22, ("viral", "se vuelve viral", "tendencia", "espectaculos", "espectaculo", "farandula", "famosos", "concierto", "festival", "feria", "artista", "cantante", "actriz", "actor", "reality", "estreno", "cartelera", "teatro", "comediante", "influencer", "tiktoker", "youtuber", "celebridad", "alfombra roja", "gala", "polemica", "escandalo", "insolito", "curioso", "sorprende en redes", "causa furor", "conmueve en redes", "captan en video", "redes sociales")),
)

VALID_SCOPES = ("Masivo", "Colectivo", "Múltiple", "Individual", "Informativo")
PRIORITY_HUBS = {"SALTILLO", "TORREÓN", "PIEDRAS NEGRAS", "MONCLOVA"}

# Unambiguous Coahuila municipalities / local names
_UNAMBIGUOUS_PLACES = (
    ("SALTILLO", ("saltillo",)),
    ("TORREÓN", ("torreon",)),
    ("MONCLOVA", ("monclova",)),
    ("PIEDRAS NEGRAS", ("piedras negras",)),
    ("ACUÑA", ("ciudad acuna", "acuna")),
    ("RAMOS ARIZPE", ("ramos arizpe",)),
    ("SAN JUAN DE SABINAS", ("san juan de sabinas", "nueva rosita")),
    ("SABINAS", ("sabinas",)),
    ("MÚZQUIZ", ("muzquiz",)),
    ("CASTAÑOS", ("castanos",)),
    ("ARTEAGA", ("arteaga",)),
    ("CUATRO CIÉNEGAS", ("cuatro cienegas", "cuatrocienegas")),
    ("PARRAS", ("parras de la fuente", "parras")),
    ("GENERAL CEPEDA", ("general cepeda",)),
    ("SAN BUENAVENTURA", ("san buenaventura",)),
    ("NADADORES", ("nadadores",)),
    ("SIERRA MOJADA", ("sierra mojada",)),
    ("VIESCA", ("viesca",)),
    ("VILLA UNIÓN", ("villa union",)),
    ("NAVA", ("nava",)),
    ("CANDELA", ("candela",)),
    ("LAMADRID", ("lamadrid",)),
    ("SACRAMENTO", ("sacramento",)),
)

# Names shared with major hubs/states outside Coahuila; require explicit Coahuila context
_AMBIGUOUS_PLACES = (
    ("FRONTERA", ("frontera",)),
    ("SAN PEDRO", ("san pedro",)),
    ("MATAMOROS", ("matamoros",)),
    ("FRANCISCO I. MADERO", ("francisco i. madero", "francisco i madero")),
    ("ALLENDE", ("allende",)),
    ("ZARAGOZA", ("zaragoza",)),
)

# Small municipalities sharing names with entire states or large cities (Cd. Juárez, Edo. Hidalgo/Guerrero/Morelos, Escobedo NL)
_STRICT_STATE_HOMONYMS = (
    ("JUÁREZ", ("juarez",), ("municipio de juarez", "juarez, coah", "juarez coah", "villa juarez")),
    ("HIDALGO", ("hidalgo",), ("municipio de hidalgo", "hidalgo, coah", "hidalgo coah")),
    ("GUERRERO", ("guerrero",), ("municipio de guerrero", "guerrero, coah", "guerrero coah")),
    ("MORELOS", ("morelos",), ("municipio de morelos", "morelos, coah", "morelos coah", "allende y morelos", "zaragoza y morelos")),
    ("JIMÉNEZ", ("jimenez",), ("municipio de jimenez", "jimenez, coah", "jimenez coah")),
    ("ESCOBEDO", ("escobedo",), ("municipio de escobedo", "escobedo, coah", "escobedo coah")),
    ("OCAMPO", ("ocampo",), ("municipio de ocampo", "ocampo, coah", "ocampo coah", "boquillas del carmen")),
    ("PROGRESO", ("progreso",), ("municipio de progreso", "progreso, coah", "progreso coah")),
    ("ABASOLO", ("abasolo",), ("municipio de abasolo", "abasolo, coah", "abasolo coah")),
)

_SUBLOCALITY_TO_PLACE = (
    (("colinas de santiago", "lucrecia solano", "colonia eva samano", "colonia asturias"), "MONCLOVA"),
    (("nueva rosita", "villa de cloete", "cloete"), "SAN JUAN DE SABINAS"),
    (("palau", "barroteran", "minas de barroteran"), "MÚZQUIZ"),
    (("boquillas del carmen",), "OCAMPO"),
    (("derramadero", "torre saltillo", "periferico luis echeverria", "colonia fundadores", "colonia bellavista", "rancho de pena", "penal femenil de saltillo", "cereso femenil"), "SALTILLO"),
    (("sol de oriente", "linea verde"), "TORREÓN"),
    (("real del valle", "bulevar miguel ramos arizpe"), "RAMOS ARIZPE"),
    (("ampliacion praderas", "puente internacional ii"), "PIEDRAS NEGRAS"),
)

_COAHUILA_CONTEXT = (
    "coahuila",
    "coahuilense",
    "region laguna",
    "comarca lagunera",
    "region carbonifera",
    "cinco manantiales",
    "region sureste",
    "region centro",
    "fiscalia de coahuila",
    "gobierno de coahuila",
    "policia estatal de coahuila",
    "policia cibernetica del estado de coahuila",
)

_COAHUILA_NATIVE_SOURCES = (
    "el heraldo de saltillo",
    "el coahuilense",
    "el diario de coahuila",
    "zocalo",
    "la rancherita del aire",
    "vanguardia",
    "el siglo de torreon",
    "rcg media",
    "rcgmedia",
    "gm noticias",
    "gmn noticias",
    "coahuila hoy",
    "noticias del sol de la laguna",
    "el sol de la laguna",
    "tele saltillo",
    "el tiempo",
    "periodico la voz",
    "la voz",
    "super channel 12",
    "conexion pn",
    "ricardo mejia berdeja",
    "coahuila esta con ricardo mejia",
    "luis zuniga noticias",
    "noticias el molino",
    "policiaca noticias saltillo",
    "juan cobarrubias",
    "centro informativo parras",
    "jaciel martinez",
    "np noticias piedras negras",
    "el decreto de coahuila",
    "fotomexcoahuila",
    "alerta roja monclova",
    "coahuila informa",
    "fronterizo mx",
    "k911 noticias",
    "nrt region sureste",
    "canal 6 saltillo",
    "torreon 360",
    "telediario coahuila",
    "fiscalia general coahuila",
    "policia cibernetica coahuila",
    "gobierno de coahuila",
    "el factor coahuila",
    "multimedios laguna",
    "nrt mexico",
    "la prensa de coahuila",
    "zocalo saltillo",
    "saltillo 360",
    "tv azteca laguna",
    "chic magazine laguna",
    "grupo players",
    "coahuila en linea",
    "grupo region",
    "municipio de torreon",
    "a tiempo tv saltillo",
    "gobierno de saltillo",
    "el democrata coahuila",
    "la carbonifera oficial",
    "la voz de monclova",
    "municipio de acuna",
    "municipio de piedras negras",
    "cultura coahuila",
    "chic magazine mx",
    "la mejor espectaculos",
    "vanguardia saltillo",
    "vanguardia torreon",
    "vanguardia monclova",
    "vanguardia piedras negras",
    "vanguardia show",
    "el heraldo seguridad",
    "el heraldo saltillo",
    "el heraldo espectaculos",
    "rcg media coahuila",
    "la carbonifera",
    "a tiempo tv",
    "policia municipal torreon",
    "dspm",
    "gobierno de ramos arizpe",
    "info saltillo",
    "cruz roja torreon",
    "vanguardia coahuila",
    "vanguardia acuna",
    "vanguardia sabinas",
    "vanguardia noticias",
    "vanguardia vida",
    "el heraldo coahuila",
    "el heraldo torreon",
    "rcg media seguridad",
    "rcg media saltillo",
    "rcg media torreon",
    "rcg media monclova",
    "factor seguridad",
    "factor nueva rosita",
    "a tiempo tv seguridad",
    "a tiempo tv coahuila",
    "coahuila en linea saltillo",
    "noticieros grem",
    "enlace 13 saltillo",
    "nuestra revista coahuila",
    "el mirador coahuila",
    "en la mira carbonifera",
)

# Non-security routine/lifestyle/promo items that should score very low
_ROUTINE_PENALTIES = (
    "cartoon",
    "caricatura",
    "paseo dominical",
    "cafe calientito",
    "cobijas y pan",
    "invitan al",
    "segundo informe",
    "actividades legislativas",
    "presumir encuestas",
    "repartir huevo",
    "buenos dias",
    "las mananitas",
    "felicita",
    "portada de el heraldo",
    "noticias de la portada",
    "conferencia matutina",
    "promociones navidenas",
    "pago del predial",
    "concierto navideno",
    "comer de mas",
    "bajas temperaturas",
    "frente frio",
    "pronostico del tiempo",
    "amigos gamers",
    "van a premiarlos",
    "mas tiempo para comprar alcohol",
    "cucarachas",
    "gorditas",
    "opinion acontecer",
)

# International / generic non-local topics that inflate scores if unchecked
_GLOBAL_NOISE_TERMS = (
    "bill gates",
    "moscu",
    "kiev",
    "ucrania",
    "rusia",
    "franja de gaza",
    "israel",
    "donald trump",
    "casa blanca",
    "europa",
    "talibanes",
    "afganistan",
)

_DENY_TERMS = (
    "horoscopo",
    "liga mx",
    "chivas",
    "hugo camberos",
    "receta de",
    "patrocinado",
    "webinar",
    "black friday",
    "pronostico del clima",
    "santos laguna",
    "saraperos",
    "acereros",
)

# Normalize Facebook anti-censorship leetspeak inside words (e.g. VU3LCA, expl0sivo, b4lacera, mu3rte, ATROPELL0)
_LEET_MAP = str.maketrans({
    "0": "o",
    "3": "e",
    "1": "i",
    "4": "a",
    "5": "s",
    "7": "t",
    "@": "a",
    "$": "s",
})
_LEET_WORD_RE = re.compile(r"[a-z]+[031457@$][a-z031457@$]*|[031457@$][a-z]+")


def _deleet(text: str) -> str:
    def _rep(m: re.Match) -> str:
        tok = m.group(0)
        if (
            tok.isdigit()
            or re.fullmatch(r"\d+[a-z]{1,2}", tok)
            or re.fullmatch(r"[a-z]+\d{2,}", tok)
        ):
            return tok
        return tok.translate(_LEET_MAP)

    cleaned = _LEET_WORD_RE.sub(_rep, text)
    # Common censorship substitutions like tortxr&r -> torturar
    cleaned = re.sub(r"tort[x*][r&a-z]+", "tortura", cleaned)
    return cleaned


_HEADLINE_PREFIX_RE = re.compile(
    r"^(?:\*(?:[A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s]{2,26})\*\*?\s*|#[A-Za-zÁÉÍÓÚÑáéíóúñ0-9_]+\s*\|\s*|\s*\|+\s*)+"
)
_HEADLINE_TRAIL_TAGS_RE = re.compile(r"(?:\s+#[A-Za-zÁÉÍÓÚÑáéíóúñ0-9_]+){2,}$")


def clean_display_headline(title: str) -> str:
    """Strip noisy FB prefixes (#Local|, #PiedrasNegras |) and trailing hashtag spam for clean display."""
    s = str(title or "").strip()
    if not s:
        return ""
    s = _HEADLINE_PREFIX_RE.sub("", s).strip()
    s = _HEADLINE_TRAIL_TAGS_RE.sub("", s).strip()
    s = re.sub(r"\*+", "", s).strip()
    return s or str(title or "").strip()


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    plain = "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()
    return _deleet(plain)


def _has_word(norm_text: str, needle: str) -> bool:
    return re.search(rf"\b{re.escape(needle)}\b", norm_text) is not None


def _matches_rule_needle(norm_text: str, needle: str) -> bool:
    """Match a keyword/phrase on a word-start boundary (allows Spanish suffixes like desaparecid->desaparecido)."""
    return re.search(rf"\b{re.escape(needle)}", norm_text) is not None


_FALSE_PLACE_RE = re.compile(
    r"\b(?:"
    r"noticias\s+de\s+saltillo,\s*torreon[a-z,\s]*|"
    r"manolo\s+jimenez(?:\s+salinas)?|"
    r"benito\s+juarez|"
    r"miguel\s+hidalgo|"
    r"vicente\s+guerrero|"
    r"jose\s+maria\s+morelos|"
    r"ignacio\s+allende|"
    r"ignacio\s+zaragoza|"
    r"(?:calle|bulevar|blvd\.?|avenida|av\.?|colonia|col\.?|fraccionamiento|ejido|escuela|primaria|secundaria|preparatoria|plaza|parque)(?:\s+de)?\s+"
    r"(?:hidalgo|guerrero|morelos|juarez|allende|zaragoza|matamoros|francisco\s+i\.?\s+madero|ocampo|progreso|jimenez|escobedo|abasolo|frontera|san\s+pedro|arteaga|nava|sacramento|candela)"
    r")\b"
)


def _strip_false_places(norm_text: str) -> str:
    return _FALSE_PLACE_RE.sub(" ", norm_text)


def detect_all_explicit_municipalities(text: str, allow_ambiguous: bool = True) -> list[str]:
    """Return all Coahuila municipalities explicitly mentioned in text, ordered by earliest occurrence."""
    raw_norm = _norm(text)
    place_norm = _strip_false_places(raw_norm)
    found: list[tuple[int, str]] = []

    for place, needles in _UNAMBIGUOUS_PLACES:
        if place in ("ARTEAGA", "CANDELA", "SACRAMENTO", "NAVA") and not allow_ambiguous:
            continue
        best_pos = None
        for n in needles:
            m = re.search(rf"\b{re.escape(n)}\b", place_norm)
            if m and (best_pos is None or m.start() < best_pos):
                best_pos = m.start()
        if best_pos is not None:
            found.append((best_pos, place))

    has_external_marker = any(_matches_rule_needle(raw_norm, ext) for ext in _EXTERNAL_PLACES)
    if allow_ambiguous and not has_external_marker:
        for place, needles in _AMBIGUOUS_PLACES:
            best_pos = None
            for n in needles:
                m = re.search(rf"\b{re.escape(n)}\b", place_norm)
                if m and (best_pos is None or m.start() < best_pos):
                    best_pos = m.start()
            if best_pos is not None:
                found.append((best_pos, place))

        has_local_region = any(
            reg in raw_norm
            for reg in ("cinco manantiales", "region carbonifera", "region norte")
        )
        for place, needles, anchors in _STRICT_STATE_HOMONYMS:
            has_anchor = has_local_region or any(a in raw_norm for a in anchors)
            if not has_anchor:
                continue
            best_pos = None
            for n in needles:
                m = re.search(rf"\b{re.escape(n)}\b", place_norm)
                if m and (best_pos is None or m.start() < best_pos):
                    best_pos = m.start()
            if best_pos is not None:
                found.append((best_pos, place))

    if not found and not has_external_marker:
        for loc_needles, mapped_place in _SUBLOCALITY_TO_PLACE:
            for ln in loc_needles:
                pos = raw_norm.find(ln)
                if pos != -1:
                    found.append((pos, mapped_place))
                    break

    found.sort(key=lambda pair: pair[0])
    seen: set[str] = set()
    ordered: list[str] = []
    for _, place in found:
        if place not in seen:
            seen.add(place)
            ordered.append(place)
    return ordered


def detect_explicit_municipality(
    text: str, allow_ambiguous: bool = True, title: str = ""
) -> str:
    """Return the primary Coahuila municipality explicitly mentioned (prioritizing title, then earliest mention)."""
    if title:
        title_hits = detect_all_explicit_municipalities(title, allow_ambiguous=allow_ambiguous)
        if title_hits:
            return title_hits[0]
    all_hits = detect_all_explicit_municipalities(text, allow_ambiguous=allow_ambiguous)
    return all_hits[0] if all_hits else ""


def detect_place(
    text: str, publisher: str = "", source: str = "", tags=None, title: str = ""
) -> str:
    """Return one of the 38 Coahuila municipalities or 'COAHUILA', or '' if outside Coahuila."""
    norm = _norm(text)
    pub_norm = _norm(f"{publisher} {source}")
    is_coah_source = (
        any(s in pub_norm for s in _COAHUILA_NATIVE_SOURCES)
        or "coahuila_native" in (tags or [])
    )
    has_ctx = is_coah_source or any(ctx in norm for ctx in _COAHUILA_CONTEXT)

    explicit = detect_explicit_municipality(text, allow_ambiguous=has_ctx, title=title)
    if explicit:
        return explicit
    if has_ctx:
        return "COAHUILA"
    tag_set = set(tags or [])
    if "cyber_intel" in tag_set:
        return "CIBERSEGURIDAD"
    if "federal_patrol" in tag_set:
        return "NACIONAL"
    return ""


def is_noise_or_routine(title: str, summary: str = "") -> bool:
    """Return True when text clearly matches routine/promo/weather/global-noise without local security nexus."""
    norm_content = _norm(f"{title} {summary}")
    has_routine = any(_matches_rule_needle(norm_content, k) for k in _ROUTINE_PENALTIES)
    has_deny = any(_matches_rule_needle(norm_content, k) for k in _DENY_TERMS)
    has_global = any(_matches_rule_needle(norm_content, k) for k in _GLOBAL_NOISE_TERMS)
    has_local_coah = (
        bool(detect_all_explicit_municipalities(f"{title} {summary}", allow_ambiguous=False))
        or any(ctx in norm_content for ctx in _COAHUILA_CONTEXT)
    )
    if has_deny:
        return True
    if has_global and not has_local_coah:
        return True
    if has_routine:
        # Only treat as routine noise if no critical violent/cyber rule matched
        has_critical = any(
            weight >= 30 and any(_matches_rule_needle(norm_content, n) for n in needles)
            for _, _, weight, needles in PATROL_RULES
        )
        return not has_critical
    return False


_EXTERNAL_PLACES = (
    "sinaloa",
    "culiacan",
    "mazatlan",
    "jalisco",
    "tonala",
    "guadalajara",
    "zapopan",
    "nuevo leon",
    "monterrey",
    "apodaca",
    "san nicolas",
    "tamaulipas",
    "reynosa",
    "nuevo laredo",
    "cdmx",
    "ciudad de mexico",
    "estado de mexico",
    "edomex",
    "valle de bravo",
    "michelle nunez",
    "michoacan",
    "uruapan",
    "guanajuato",
    "irapuato",
    "salamanca",
    "celaya",
    "chihuahua",
    "ciudad juarez",
    "zacatecas",
    "sonora",
    "chiapas",
    "oaxaca",
    "tabasco",
    "veracruz",
    "puebla",
    "queretaro",
    "baja california",
    "tijuana",
    "gilberto loya",
    "fiscalia zona norte",
    "predio del suroriente",
    "investigacion en juarez",
    "en texas",
    "grupo de migrantes en texas",
    "helicoptero de cbp",
    "san pedro garza garcia",
    "general escobedo",
    "guadalupe, nuevo leon",
    "chilpancingo",
    "acapulco",
    "cuernavaca",
    "pachuca",
    "ecatepec",
    "toluca",
    "cancun",
    "quintana roo",
    "embajada rusa",
    "zona de conflicto",
    "colombia",
    "colombianas",
    "colombiano",
    "bogota",
    "pasto, en el suroeste",
    "ecuador",
    "venezuela",
    "guatemala",
    "el salvador",
)

_OPINION_TERMS = (
    "#opinion",
    "opinion |",
    "columna explosiva",
    "columna de",
    "hector de mauleon",
    "pax narca",
    "#confesionario",
    "confesionario :",
    "confesionario:",
    "listado fake",
    "presumir encuestas",
    "repartir huevo",
    "mejor gobernador",
    "el karma hizo su chamba",
    "como es posible que existan",
    "gobernador corrupto",
    "y sus secuaces",
    "la justicia no puede ser fabricada",
    "comunicado oficial",
    "posicionamiento",
    "exige renuncia",
    "guerra sucia",
    "campana negra",
    "no puede seguir siendo indiferente",
    "no mas silencio",
    "no mas impunidad",
    "exigimos justicia",
    "tigremejia",
    "tigre mejia",
    "abusar de su poder",
    "ordenar su liberacion",
    "ordeno su liberacion",
    "las manas de manolo",
    "el pan ya no existe",
    "paleros del pri",
    "cartel inmobiliario",
    "manipula video",
    "operacion enjambre",
    "rumbo al 2027",
    "compra de votos",
    "8 de cada 10 mexicanos",
    "contra la extorsion, mano firme",
    "iniciativa legislativa",
    "propuesta legislativa",
)

_INSTITUTIONAL_PR_LOW = (
    "invita a padres",
    "conferencia",
    "pasar las fiestas decembrinas",
    "presenta libro",
    "asisten parto",
    "ofrece mil cupones",
    "comer de mas",
    "protege a la sociedad debe actuar con congruencia",
    "reeligen a la planilla",
)

_INSTITUTIONAL_PR_MED = (
    "con el objetivo de reforzar",
    "firman convenio",
    "operativos antialcohol",
    "operativo antialcohol",
    "lucha contra el cancer",
    "desabasto en la clinica",
    "simulen despidos",
    "encabeza las quejas",
    "una vida entregada a la seguridad",
    "nombres que no salen todos los dias",
    "semblanza",
    "homenaje a",
)

_CIVIC_NON_CRIME_TERMS = (
    "apagon masivo",
    "rafagas de viento",
    "falla en los servicios de meta",
    "drenaje colapsado",
    "colapso de poste",
    "bodega abandonada",
    "se incendia palmera",
    "tiraderos municipales",
    "operativo invernal",
)

_SPANISH_NUM_WORDS = {
    "dos": 2,
    "ambos": 2,
    "ambas": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
    "decenas": 15,
    "cientos": 50,
    "miles": 100,
    "varios": 3,
    "varias": 3,
    "multiples": 4,
}


def extract_victim_and_evidence_metrics(norm_content: str) -> dict[str, int]:
    """Extract estimated affected headcount and tactical operational specificity (0-6)."""
    headcount = 1
    for m in re.finditer(
        r"\b([2-9]|[1-9]\d+|dos|ambos|ambas|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|decenas|cientos|miles|varios|varias|multiples)\s+"
        r"(?:detenid|personas|victimas|lesionad|herid|menores|ninos|ninas|mujeres|hombres|jovenes|muertos|fallecid|cuerpos|afectad|defraudad|alumnos|estudiantes|familias|ciudadanos|empleadas|comerciantes|pacientes)",
        norm_content,
    ):
        tok = m.group(1)
        val = int(tok) if tok.isdigit() else _SPANISH_NUM_WORDS.get(tok, 2)
        if val > headcount:
            headcount = val

    if any(
        k in norm_content
        for k in (
            "tres muertos",
            "tres personas sin vida",
            "mujer embarazada y dos menores",
            "comerciantes denuncian",
            "empleadas",
        )
    ):
        headcount = max(headcount, 3)
    elif any(
        k in norm_content
        for k in (
            "madre e hija",
            "madre e hijo",
            "padre e hijo",
            "padre e hija",
            "matrimonio",
            "esposos",
            "hermanos",
            "hermanas",
            "mueren dos",
            "un fallecido y una persona lesionada",
            "fallecida y dos lesionados",
            "dos lesionados",
        )
    ):
        headcount = max(headcount, 2)

    spec = 0
    if any(k in norm_content for k in ("colonia", "bulevar", "carretera", "periferico", "predio", "calle", "fraccionamiento")):
        spec += 1
    if re.search(r"\b\d+\s*anos\b", norm_content) or any(k in norm_content for k in ("sexagenario", "abuelita", "abuelito", "menor de", "joven de")):
        spec += 1
    if re.search(r"\b\d+\s*(?:envoltorios|litros|mil litros|dosis|armas|cartuchos|kilos|bolsitas|kilogramos)\b", norm_content):
        spec += 2
    if any(k in norm_content for k in ("trailer", "tractocamion", "camioneta", "motocicleta", "cuatrimoto", "tren", "pipa")):
        spec += 1
    if any(
        k in norm_content
        for k in ("fiscalia", "fge", "agencia de investigacion", "policia estatal", "policia del estado", "comisaria", "us marshals", "guardia nacional", "ejercito")
    ):
        spec += 1

    return {"headcount": headcount, "tactical_specificity": min(6, spec)}


def classify_operational_stage(norm_content: str, title: str = "", summary: str = "") -> tuple[str, str, float]:
    """Classify event into operational stage: (key, label, urgency_points)."""
    has_violent_emergency = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "balacera", "enfrentamiento", "tiroteo", "homicidio", "feminicidio",
            "material explosivo", "material de riesgo", "material peligroso",
            "sujetos armados", "4rmad0s", "alerta amber", "protocolo alba",
            "cateo", "detienen", "capturan",
        )
    )
    if _is_opinion_piece(norm_content) and not has_violent_emergency:
        return "opinion_political", "Opinión / Político", 0.5
    if any(_matches_rule_needle(norm_content, k) for k in _INSTITUTIONAL_PR_LOW + _INSTITUTIONAL_PR_MED) and not has_violent_emergency:
        return "institutional_pr", "Institucional / Preventivo", 1.5
    if any(_matches_rule_needle(norm_content, k) for k in _CIVIC_NON_CRIME_TERMS) and not any(
        k in norm_content for k in ("mujer embarazada", "matrimonio", "fallecid", "homicidio", "balacera")
    ):
        return "civic_non_crime", "Cívico / Contingencia", 3.0
    if any(_matches_rule_needle(norm_content, k) for k in ("caravana paisano", "caravana mexiquense")) and not has_violent_emergency:
        return "civic_non_crime", "Tránsito / Preventivo", 3.0

    if (
        _matches_rule_needle(norm_content, "protocolo alba")
        or _matches_rule_needle(norm_content, "alerta amber")
        or _matches_rule_needle(norm_content, "jovencita desaparece")
        or _matches_rule_needle(norm_content, "captaron huyendo")
    ):
        return "active_pursuit", "En curso / Búsqueda activa", 15.5

    is_active = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "alerta amber", "protocolo alba", "jovencita desaparece", "menor desaparecid",
            "captaron huyendo", "no regreso a dormir", "amenaza de tiroteo", "balacera",
            "enfrentamiento", "denuncian financiera", "en estos momentos", "profugo",
            "material explosivo", "material de riesgo", "material peligroso",
            "carretera se cerro", "monclova en alerta", "envios por indrive",
            "extorsion virtual", "asaltan tienda", "logran escapar",
        )
    ) or (
        ("atropell" in norm_content or "asaltan" in norm_content or "armados" in norm_content)
        and any(_matches_rule_needle(norm_content, e) for e in ("escapa", "logran escapar", "huyeron", "huyo", "dio a la fuga"))
    )
    if is_active and not _is_historical_followup(norm_content):
        return "active_pursuit", "En curso / Fuga activa", 15.5

    if any(
        _matches_rule_needle(norm_content, k)
        for k in ("prision preventiva", "vinculan a proceso", "quedo en prision", "jueza dice que", "acuerdo reparatorio", "queda libre", "velorio", "funeral", "ultimo adios", "desde hace un mes", "cinco dias sin", "cuatro dias de lucha", "cereso", "penal femenil")
    ):
        return "judicial_followup", "Seguimiento judicial", 6.0

    if any(
        _matches_rule_needle(norm_content, k)
        for k in ("cateo", "detienen", "capturan", "aseguran", "recupera", "hallan", "encuentran sin vida", "localizan sin vida", "deportada", "entregan a", "operativo")
    ):
        return "tactical_action", "Operativo / Captura", 11.0

    return "tactical_action", "Incidente operativo", 6.0

_PREVENTIVE_PHRASES = (
    "cuidado con las estafas",
    "evita caer",
    "recomendaciones",
    "toma precauciones",
    "sabias que",
    "como evitar",
    "consejos para",
    "mantente alerta",
    "no te dejes enganar",
    "guia para",
    "protege tu cuenta",
    "evita ser victima",
)

_NATIONAL_INDICATORS = (
    "en mexico",
    "en el pais",
    "a nivel nacional",
    "fosas clandestinas encontradas",
    "en cuatro meses",
    "en la republica",
    "nivel nacional",
    "todo el pais",
    "en todo mexico",
)

_HISTORICAL_FOLLOWUP_TERMS = (
    "desde hace un mes",
    "hace un ano",
    "hace meses",
    "en 2024",
    "en 2023",
    "vinculan a proceso",
    "prision preventiva",
    "audiencia intermedia",
    "sentencian a",
    "recuerdan a",
)

_POLITICAL_CONTROVERSY_TERMS = (
    "tania flores",
    "antonio flores",
    "ricardo mejia",
    "tigre mejia",
    "tigremejia",
)

_MULTI_3_RE = re.compile(
    r"\b(?:[3-9]|[1-9]\d+|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|decenas|cientos|miles|varios|varias|multiples)\s+"
    r"(?:detenid|personas|victimas|lesionad|herid|menores|ninos|ninas|mujeres|hombres|cuerpos|afectad|defraudad|alumnos|estudiantes|familias|ciudadanos)"
)
_MULTI_2_RE = re.compile(
    r"\b(?:2|dos|ambos|ambas|pareja de)\s+"
    r"(?:detenid|personas|victimas|lesionad|herid|menores|mujeres|hombres|cuerpos|molares|ocupantes)"
)


def _is_opinion_piece(norm_content: str) -> bool:
    return any(_matches_rule_needle(norm_content, k) for k in _OPINION_TERMS)


def _is_preventive_advisory(norm_content: str) -> bool:
    if not any(_matches_rule_needle(norm_content, k) for k in _PREVENTIVE_PHRASES):
        return False
    has_concrete_case = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "denuncian",
            "detienen",
            "detenido",
            "detenida",
            "capturan",
            "aseguran",
            "victimas",
            "afectados",
            "torre saltillo",
            "colonia",
            "fiscalia",
            "fge",
            "carpetas de investigacion",
        )
    )
    return not has_concrete_case


def _is_national_without_local(title: str, summary: str) -> bool:
    raw = f"{title} {summary}"
    norm_content = _norm(raw)
    if not any(_matches_rule_needle(norm_content, k) for k in _NATIONAL_INDICATORS):
        return False
    if detect_all_explicit_municipalities(raw, allow_ambiguous=True):
        return False
    has_state_anchor = any(
        ctx in norm_content
        for ctx in (
            "coahuila",
            "coahuilense",
            "fiscalia de coahuila",
            "policia estatal",
            "policia del estado",
            "fge coahuila",
            "ssp coahuila",
            "manolo jimenez",
            "region laguna",
            "comarca lagunera",
            "region carbonifera",
            "cinco manantiales",
            "region sureste",
            "region centro",
            "nueva rosita",
        )
    )
    return not has_state_anchor


def _is_historical_followup(norm_content: str) -> bool:
    return any(_matches_rule_needle(norm_content, k) for k in _HISTORICAL_FOLLOWUP_TERMS)


def _detect_external_context(title: str, summary: str) -> tuple[bool, bool]:
    """Return (has_external_place_without_coah_muni, mentions_coahuila_person_or_state)."""
    raw = f"{title} {summary}"
    norm_content = _norm(raw)
    has_ext = any(_matches_rule_needle(norm_content, k) for k in _EXTERNAL_PLACES)
    if not has_ext:
        return False, False
    explicit_coah_munis = detect_all_explicit_municipalities(raw, allow_ambiguous=False)
    if explicit_coah_munis:
        return False, False
    ctx_clean = re.sub(
        r"\b(?:se publico primero en|publicado primero en|noticias de coahuila al instante|por)?\s*(?:coahuila informa|coahuila hoy|coahuila en linea|el coahuilense|el diario de coahuila|el heraldo de coahuila|el factor coahuila|el decreto de coahuila|el democrata coahuila|el tiempo de coahuila|la prensa de coahuila|telediario coahuila|alerta roja coahuila|fotomexcoahuila|noticias de coahuila al instante)\b",
        " ",
        norm_content,
    )
    mentions_coah = (
        any(ctx in ctx_clean for ctx in _COAHUILA_CONTEXT)
        or "manolo jimenez" in ctx_clean
        or "gobernadores de coahuila" in ctx_clean
        or "gobernador de coahuila" in ctx_clean
    )
    return True, mentions_coah


def _detect_scope_and_count(
    norm_content: str,
    matched: list[str],
    is_opinion: bool,
    is_routine: bool,
) -> tuple[str, float, str]:
    """Infer population reach scope, score points (0-24), and primary criterion tag."""
    if is_routine or is_opinion:
        return "Informativo", 0.0, "Alcance: Informativo"

    has_3plus = _MULTI_3_RE.search(norm_content) is not None
    has_2 = (
        _MULTI_2_RE.search(norm_content) is not None
        or "dos victimas" in norm_content
        or "al menos dos" in norm_content
    )
    metrics = extract_victim_and_evidence_metrics(norm_content)
    if metrics["headcount"] >= 3:
        has_3plus = True
    elif metrics["headcount"] == 2:
        has_2 = True

    is_massive_event = any(
        _matches_rule_needle(norm_content, n)
        for n in (
            "amenaza de tiroteo",
            "tiroteos en escuelas",
            "tiroteo en escuela",
            "amenaza escolar",
            "amenaza en plantel",
            "arma en escuela",
            "evacuan escuela",
            "balacera",
            "enfrentamiento",
            "fuego cruzado",
            "terrorismo",
            "coche bomba",
            "artefacto explosivo",
            "reclutamiento forzado",
            "bloqueo",
            "financiera fraudulenta",
            "financieras fraudulentas",
            "torre saltillo",
            "fraude piramidal",
            "fraudes piramidales",
            "esquema ponzi",
            "montadeudas",
            "caja de ahorro",
            "filtracion de base",
            "filtraciones bases de datos",
            "datos expuestos",
            "decenas de afectados",
            "cientos de",
            "miles de",
            "phishing",
            "links falsos",
            "correos falsos",
            "premios falsos",
            "material explosivo",
            "material de riesgo",
            "material peligroso",
            "sustancia peligrosa",
            "derrame quimico",
            "fuga quimica",
            "pipa de gas",
            "carga explosiva",
        )
    )
    is_non_crime_civic_or_pr = any(
        _matches_rule_needle(norm_content, k)
        for k in _INSTITUTIONAL_PR_LOW + _INSTITUTIONAL_PR_MED + _CIVIC_NON_CRIME_TERMS + ("caravana paisano", "caravana mexiquense")
    )
    if is_massive_event and not is_non_crime_civic_or_pr:
        if "en mexico" in norm_content or "sabias que" in norm_content or "recomendaciones" in norm_content:
            return "Masivo", 18.0, "Alcance: Masivo (preventivo)"
        return "Masivo", 24.0, "Alcance: Masivo"

    is_collective_risk = (has_3plus and not is_non_crime_civic_or_pr) or any(
        _matches_rule_needle(norm_content, n)
        for n in (
            "restos humanos",
            "osamenta",
            "fosa clandestina",
            "hallan huesos",
            "cobro de piso",
            "derecho de piso",
            "pornografia infantil",
            "caldo de pollo",
            "explotacion infantil",
            "grooming",
            "motin",
            "tropa del infierno",
            "35 coahuila",
            "celula delictiva",
            "banda dedicada",
            "pipa de huachicol",
            "55 mil litros",
            "combustible robado",
            "combustible de dudosa procedencia",
            "toma clandestina",
            "envios por indrive",
            "asaltan tienda",
        )
    )
    if is_collective_risk:
        if has_3plus or any(
            _matches_rule_needle(norm_content, k)
            for k in ("cinco menores", "restos humanos", "osamenta", "fosa clandestina", "pornografia infantil", "cobro de piso", "motin", "tropa del infierno", "35 coahuila")
        ):
            tag = "Alcance: Colectivo (3+)" if has_3plus else "Alcance: Colectivo"
            return "Colectivo", 18.0, tag
        return "Colectivo", 13.0, "Alcance: Colectivo (contenido)"

    if has_2:
        return "Múltiple", 11.0, "Alcance: Múltiple (2)"

    if matched or any(
        _matches_rule_needle(norm_content, n)
        for n in (
            "detienen",
            "detenido",
            "detenida",
            "atropella",
            "atropellan",
            "fallecio",
            "sin vida",
            "asesinado",
            "homicidio",
            "desaparece",
            "desaparecid",
            "asalto",
            "robo",
            "violacion",
        )
    ):
        return "Individual", 4.0, "Alcance: Individual (1)"

    return "Informativo", 0.0, "Alcance: Informativo"


def _dedupe_criteria(items: list[str], limit: int = 4) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        clean = str(raw or "").strip()[:34]
        if not clean:
            continue
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            out.append(clean)
        if len(out) >= limit:
            break
    return out


def apply_calibration_guards(
    raw_score: int,
    scope: str,
    criteria: list[str] | None,
    title: str,
    summary: str = "",
    place: str = "",
    matched: list[str] | None = None,
    det_score: int | None = None,
    tags: list[str] | tuple[str, ...] | None = None,
) -> tuple[int, str, list[str]]:
    """Apply uniform 5-criterion population-impact ceilings and criteria normalization."""
    raw_text = f"{title} {summary}"
    norm_content = _norm(raw_text)
    matched_list = list(matched or [])
    tag_set = set(tags or [])
    is_cyber_intel = (place == "CIBERSEGURIDAD") or ("cyber_intel" in tag_set)
    is_fed_patrol = (place == "NACIONAL") or ("federal_patrol" in tag_set)

    is_routine = is_noise_or_routine(title, summary)
    is_opinion = _is_opinion_piece(norm_content)
    is_preventive = _is_preventive_advisory(norm_content)
    is_national_no_local = _is_national_without_local(title, summary)
    metrics = extract_victim_and_evidence_metrics(norm_content)
    stage_key, stage_label, _ = classify_operational_stage(norm_content, title, summary)
    det_scope, _, det_scope_tag = _detect_scope_and_count(
        norm_content, matched_list, is_opinion or is_preventive or stage_key in ("institutional_pr", "opinion_political"), is_routine
    )

    scope_norm = (scope or "").strip()
    if scope_norm not in VALID_SCOPES:
        scope_norm = det_scope
    elif is_preventive or is_opinion or is_routine or stage_key in ("institutional_pr", "opinion_political"):
        scope_norm = "Informativo"
    else:
        rank = {"Informativo": 0, "Individual": 1, "Múltiple": 2, "Colectivo": 3, "Masivo": 4}
        if rank.get(det_scope, 0) > rank.get(scope_norm, 0):
            scope_norm = det_scope

    score = int(round(float(raw_score)))
    if det_score is not None and 20 <= score <= 95 and score % 5 == 0:
        blended = int(round(0.76 * score + 0.24 * det_score))
        if blended % 5 == 0 and det_score != score:
            blended += 1 if det_score > score else -1
        score = blended

    crit_list = [str(c).strip() for c in (criteria or []) if str(c).strip()]
    is_external, ext_mentions_coah = _detect_external_context(title, summary)
    is_political = any(_matches_rule_needle(norm_content, k) for k in _POLITICAL_CONTROVERSY_TERMS)
    has_hard_crime = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "balacera",
            "balazos",
            "a balazos",
            "enfrentamiento",
            "homicidio",
            "asesinado",
            "asesinan",
            "asesinaron",
            "ejecutado",
            "ejecutada",
            "feminicidio",
            "cuerpo sin vida",
            "secuestro",
            "desaparecid",
            "protocolo alba",
            "alerta amber",
            "metanfetamina",
            "fentanilo",
            "cristal",
            "arma de fuego",
            "venta de armas",
            "financiera fraudulenta",
            "pornografia infantil",
            "amenaza de tiroteo",
            "material explosivo",
            "material de riesgo",
            "material peligroso",
            "sustancia peligrosa",
            "carga explosiva",
            "agente fallecido",
            "murio policia",
            "incluido un policia",
            "sujetos armados",
            "asaltan tienda",
        )
    )
    has_violent_or_cyber = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "homicidio",
            "feminicidio",
            "balacera",
            "enfrentamiento",
            "secuestro",
            "desaparecid",
            "alerta amber",
            "protocolo alba",
            "venta de droga",
            "metanfetamina",
            "cristal",
            "fentanilo",
            "venta de armas",
            "arma de fuego",
            "cobro de piso",
            "financiera fraudulenta",
            "pornografia infantil",
            "caldo de pollo",
            "fraude",
            "extorsion",
            "hackeo",
            "phishing",
            "filtracion de base",
            "violacion",
            "abuso sexual",
            "huachicol",
            "combustible robado",
            "material explosivo",
            "material de riesgo",
            "material peligroso",
            "sustancia peligrosa",
            "derrame quimico",
            "fuga quimica",
            "pipa de gas",
            "carga explosiva",
            "policia estatal",
            "elemento estatal",
            "elemento policial",
            "agente fallecido",
            "murio policia",
            "incluido un policia",
            "sujetos armados",
            "asaltan tienda",
            "envios por indrive",
        )
    )

    if is_routine:
        score = min(score, 19)
        scope_norm = "Informativo"
        crit_list.insert(0, "Ruido / Sin riesgo local")
    elif any(_matches_rule_needle(norm_content, k) for k in _INSTITUTIONAL_PR_LOW) and not has_hard_crime:
        score = min(score, 25)
        scope_norm = "Informativo"
        crit_list.insert(0, "Institucional / Preventivo")
    elif any(_matches_rule_needle(norm_content, k) for k in _INSTITUTIONAL_PR_MED) and not has_hard_crime:
        score = min(score, 41)
        scope_norm = "Informativo"
        crit_list.insert(0, "Institucional / Preventivo")
    elif any(_matches_rule_needle(norm_content, k) for k in ("caravana paisano", "caravana mexiquense")) and not has_hard_crime:
        score = min(score, 40)
        scope_norm = "Informativo"
        crit_list.insert(0, "Tránsito migrante / preventivo")
    elif any(_matches_rule_needle(norm_content, k) for k in _CIVIC_NON_CRIME_TERMS) and not any(
        k in norm_content for k in ("mujer embarazada", "matrimonio", "fallecid", "homicidio", "balacera")
    ):
        score = min(score, 46)
        scope_norm = "Informativo"
        crit_list.insert(0, "Servicio público / Contingencia")
    elif is_preventive:
        score = min(score, 58)
        scope_norm = "Informativo"
        crit_list.insert(0, "Aviso preventivo")
    elif is_cyber_intel:
        is_cyber_alert = any(
            m in matched_list
            for m in (
                "Pornografía infantil",
                "Financieras fraudulentas",
                "Filtración bases de datos",
                "Venta de datos personales",
                "Hackeos / Cuenta hackeada",
                "Extorsiones",
                "Fraudes piramidales",
                "Fraudes / Estafas",
                "Phishing / Links / Correos",
                "Robos por plataformas",
                "Riesgos videojuegos / Grooming",
                "Patrones delictivos",
            )
        ) or has_violent_or_cyber
        if is_cyber_alert:
            if place in COAHUILA_MUNICIPALITIES:
                score = max(78, min(score, 88))
                crit_list.insert(0, "Ciberincidente local Coahuila")
            else:
                floor_c = 68 if scope_norm in ("Masivo", "Colectivo") else 56
                score = max(floor_c, min(score, 84))
                crit_list.insert(0, "Alerta / Incidente Cibernético")
        else:
            score = min(score, 42)
            scope_norm = "Informativo"
            crit_list.insert(0, "Informativo ciberseguridad")
    elif is_national_no_local:
        if is_fed_patrol and any(
            m in matched_list
            for m in (
                "Reclutamiento crimen org.",
                "Terrorismo",
                "Cárteles / CDN / Zetas",
                "Enfrentamientos / Balaceras",
                "Venta de armas",
                "Operativos / Cateos / Detenciones",
            )
        ):
            score = max(48, min(score, 74))
            crit_list.insert(0, "Seguimiento Federal Nacional")
        else:
            score = min(score, 46)
            scope_norm = "Informativo"
            crit_list.insert(0, "Panorama nacional (sin foco local)")
    elif is_external:
        if is_fed_patrol and any(
            m in matched_list
            for m in (
                "Reclutamiento crimen org.",
                "Terrorismo",
                "Cárteles / CDN / Zetas",
                "Enfrentamientos / Balaceras",
                "Venta de armas",
                "Operativos / Cateos / Detenciones",
            )
        ):
            score = max(45, min(score, 72))
            crit_list.insert(0, "Seguimiento Federal Nacional")
        elif ext_mentions_coah:
            score = min(score, 76)
            crit_list.insert(0, "Hecho foráneo (mención Coahuila)")
        else:
            score = min(score, 26)
            scope_norm = "Informativo"
            crit_list.insert(0, "Fuera de Coahuila")
    elif (
        (
            "Tendencias / Viral / Farándula" in matched_list
            or any(
                _matches_rule_needle(norm_content, k)
                for k in ("en su concierto", "concierto en", "caifanes", "concierto navideno", "gran concierto", "espectaculos", "farandula", "alfombra roja", "se vuelve viral", "festival")
            )
        )
        and not has_hard_crime
        and not has_violent_or_cyber
        and not any(
            _matches_rule_needle(norm_content, k)
            for k in ("balacera", "balazos", "tiroteo", "homicidio", "asesin", "ejecutad", "explosion", "heridos", "atropell", "volcadura", "choca", "incendio", "robo", "asalto", "detienen", "sin vida", "secuestro", "desaparecid", "fraude", "extorsion")
        )
    ):
        score = max(26, min(score, 44))
        scope_norm = "Informativo"
        crit_list.insert(0, "Tendencia / Espectáculos")
    elif is_opinion:
        has_active_crime_alert = (
            has_hard_crime
            and any(_matches_rule_needle(norm_content, w) for w in ("detienen", "capturan", "balacera", "desaparecid", "alerta amber", "protocolo alba"))
            and not any(_matches_rule_needle(norm_content, p) for p in ("ordeno su liberacion", "exigimos justicia", "no puede seguir siendo indiferente", "tigremejia", "tigre mejia", "operacion enjambre", "rumbo al 2027", "compra de votos"))
        )
        is_pure_pol = any(_matches_rule_needle(norm_content, p) for p in ("operacion enjambre", "rumbo al 2027", "compra de votos", "cartel inmobiliario", "paleros del pri", "manipula video", "el pan ya no existe", "las manas de manolo", "8 de cada 10 mexicanos", "contra la extorsion, mano firme"))
        cap = 39 if is_pure_pol else (54 if any(k in norm_content for k in ("narca", "seguridad", "coahuila", "violencia", "fosas", "cateo", "justicia")) else 38)
        if not has_active_crime_alert:
            score = min(score, cap)
            scope_norm = "Informativo"
        crit_list.insert(0, "Política / Legislativo" if is_pure_pol else "Opinión / Pronunciamiento")
    elif (
        any(_matches_rule_needle(norm_content, k) for k in ("problemas de insalubridad", "arroja basura", "escombros y animales muertos"))
        and not has_hard_crime
    ):
        score = min(score, 64)
        crit_list.insert(0, "Denuncia vecinal / entorno")
    elif any(_matches_rule_needle(norm_content, k) for k in ("velorio", "piden ayuda para el funeral", "dan el ultimo adios", "acuerdo reparatorio")) and not any(
        k in norm_content for k in ("alerta amber", "protocolo alba", "prision preventiva", "vinculan a proceso")
    ):
        score = min(score, 46)
        scope_norm = "Informativo"
        crit_list.insert(0, "Seguimiento post-hecho")
    elif is_political and not (scope_norm in ("Masivo", "Colectivo") and has_hard_crime):
        score = min(score, 69)
        crit_list.insert(0, "Seguimiento político / penal")

    if not is_external and not is_opinion and stage_key not in ("institutional_pr", "civic_non_crime"):
        is_armed_robbery_flee = (
            any(_matches_rule_needle(norm_content, k) for k in ("sujetos armados", "asaltan tienda", "asaltan minisuper", "asalto a comercio", "arma blanca"))
            and any(_matches_rule_needle(norm_content, k) for k in ("logran escapar", "escapa", "someten", "entre la vida y la muerte", "se dio a la fuga"))
        )
        if is_armed_robbery_flee:
            floor_rob = 79 if "someten" in norm_content or "entre la vida" in norm_content else 76
            score = max(score, floor_rob)
            if not any(_matches_rule_needle(norm_content, w) for w in ("homicidio", "asesinado", "sin vida", "balacera", "secuestro")):
                score = min(score, 83)
            crit_list.insert(0, "Asalto armado / Fuga")

        is_commercial_platform_pattern = (
            any(_matches_rule_needle(norm_content, k) for k in ("envios por indrive", "comerciantes denuncian", "extorsion virtual"))
            and (place in COAHUILA_MUNICIPALITIES or place == "COAHUILA")
        )
        if is_commercial_platform_pattern:
            score = max(score, 79 if "comerciantes" in norm_content else 77)
            crit_list.insert(0, "Patrón delictivo activo")

    # Guard 5: Pure vehicular / train / traffic accidents stratified by lethality and reach
    has_non_traffic_crime = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "homicidio", "feminicidio", "balacera", "enfrentamiento", "secuestro",
            "desaparecid", "alerta amber", "protocolo alba", "venta de droga",
            "metanfetamina", "cristal", "fentanilo", "venta de armas", "arma de fuego",
            "cobro de piso", "financiera fraudulenta", "pornografia infantil", "fraude",
            "extorsion", "hackeo", "phishing", "filtracion de base", "violacion",
            "abuso sexual", "huachicol", "combustible robado", "material explosivo",
            "material de riesgo", "material peligroso", "sustancia peligrosa",
            "derrame quimico", "fuga quimica", "pipa de gas", "carga explosiva",
            "sujetos armados", "asaltan tienda", "envios por indrive",
        )
    )
    is_traffic_only = (
        any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "atropella",
                "atropellan",
                "atropellado",
                "atropellada",
                "atropello",
                "accidente de motocicleta",
                "accidente grave",
                "volcadura",
                "choca contra",
                "choque",
                "ferrocarril",
                "tren",
                "motociclista",
                "repartidor",
                "camioneta termina dentro",
                "salir del camino",
                "arrollo",
                "arrollado",
                "arrollada",
            )
        )
        and not has_non_traffic_crime
        and not any(_matches_rule_needle(norm_content, k) for k in ("velorio", "piden ayuda para el funeral", "acuerdo reparatorio"))
    )
    if is_traffic_only:
        is_minor_victim = any(_matches_rule_needle(norm_content, k) for k in ("menor de", "nino", "nina", "camino a la escuela", "hija de 9"))
        has_death = any(_matches_rule_needle(norm_content, k) for k in ("muere", "mueren", "fallece", "fallecio", "fallecieron", "fallecida", "sin vida", "pierde la vida", "perdieron la vida", "murio", "deja tres", "tres muertos"))
        has_flee = any(_matches_rule_needle(norm_content, k) for k in ("fuga", "huyo", "escapa", "intencional", "abuelita"))
        if metrics["headcount"] >= 3 and has_death:
            score = max(84, min(score if score >= 84 else 86, 88))
            scope_norm = "Colectivo"
            crit_list.insert(0, "Siniestro masivo (3+ fallecidos)")
        elif (metrics["headcount"] >= 2 and has_death) or is_minor_victim or (has_flee and ("atropell" in norm_content or "abuelita" in norm_content)):
            if metrics["headcount"] >= 2:
                scope_norm = "Múltiple" if metrics["headcount"] == 2 else "Colectivo"
            score = max(73, min(score, 78))
            crit_list.insert(0, "Siniestro fatal múltiple / menor")
        elif has_death:
            score = max(58, min(score, 64))
            scope_norm = "Individual"
            crit_list.insert(0, "Siniestro vial fatal")
        else:
            score = max(46, min(score, 54))
            scope_norm = "Individual"
            crit_list.insert(0, "Accidente vial sin fallecidos")
    else:
        crit_list = [
            c for c in crit_list
            if "siniestro vial" not in c.lower() and "accidente vial" not in c.lower()
        ]

    # Guard 6: Contained fuel tanker recovery without clash, explosion, or 3+ detainees
    is_contained_huachicol = (
        any(
            _matches_rule_needle(norm_content, k)
            for k in ("pipa", "huachicol", "combustible robado", "combustible de dudosa procedencia")
        )
        and not any(
            _matches_rule_needle(norm_content, k)
            for k in ("enfrentamiento", "balacera", "explosion", "heridos", "fallecidos")
        )
        and _MULTI_3_RE.search(norm_content) is None
    )
    if is_contained_huachicol:
        score = min(score, 79)
        crit_list.insert(0, "Aseguramiento contenido")

    # Guard 7: Population-Impact Gate for CRITICO (85+)
    is_urgent_missing_life = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "menor desaparecid",
            "menores desaparecid",
            "jovencita desaparece",
            "protocolo alba",
            "alerta amber",
            "captaron huyendo",
        )
    )
    is_active_kidnap = (
        any(_matches_rule_needle(norm_content, k) for k in ("secuestro", "privacion de la libertad", "levanton"))
        and not is_political
        and not is_opinion
    )
    if is_urgent_missing_life and not is_external:
        score = max(score, 90 if "captaron huyendo" in norm_content else 88)
    if scope_norm == "Individual" and not (is_urgent_missing_life or is_active_kidnap):
        score = min(score, 82)
        if not any("individual" in c.lower() for c in crit_list):
            crit_list.append("Hecho individual (tope Alto)")

    if not any("alcance" in c.lower() for c in crit_list):
        if scope_norm in VALID_SCOPES and scope_norm == det_scope:
            crit_list.insert(0, det_scope_tag)
        else:
            crit_list.insert(0, f"Alcance: {scope_norm}")

    if place in PRIORITY_HUBS and not any(place.lower() in c.lower() for c in crit_list):
        crit_list.append(f"Foco: {place.title()}")
    elif place in COAHUILA_MUNICIPALITIES and not any(place.lower() in c.lower() for c in crit_list):
        crit_list.append(f"Municipio: {place.title()}")

    if stage_label and not any("etapa:" in c.lower() for c in crit_list) and len(crit_list) < 4:
        crit_list.append(f"Etapa: {stage_label}")

    return max(0, min(100, score)), scope_norm, _dedupe_criteria(crit_list, limit=4)


def compute_hybrid_score(
    ai_score: int | None,
    det_score: int,
    title: str,
    summary: str = "",
    place: str = "",
    scope: str = "",
    matched: list[str] | None = None,
    criteria: list[str] | None = None,
) -> tuple[int, str, list[str]]:
    """Fuse AI + v5 deterministic signals with fine tactical tie-breaking and strict calibration."""
    norm_content = _norm(f"{title} {summary}")
    metrics = extract_victim_and_evidence_metrics(norm_content)

    if ai_score is None:
        base = det_score
    else:
        base = int(round(0.42 * float(ai_score) + 0.58 * float(det_score)))
        if det_score >= 76 and ai_score < det_score - 6:
            base = max(base, det_score - 2)

    tb = 0
    if metrics["tactical_specificity"] >= 3:
        tb += 1
    elif metrics["tactical_specificity"] == 0:
        tb -= 1
    if metrics["headcount"] >= 4:
        tb += 1
    if place in PRIORITY_HUBS and tb < 2:
        tb += 1

    raw_fused = max(0, min(98, base + tb))
    return apply_calibration_guards(
        raw_score=raw_fused,
        scope=scope,
        criteria=criteria,
        title=title,
        summary=summary,
        place=place,
        matched=matched,
        det_score=None,
    )


def score_item(item, cfg) -> int:
    """Compute a calibrated 5-criterion 0-100 impact score and populate axis, place, scope, criteria, matched, and reason."""
    title = getattr(item, "title", "") or ""
    summary = getattr(item, "summary", "") or ""
    raw_content = f"{title} {summary}"
    norm_content = _norm(raw_content)

    matched: list[str] = []
    matched_weights: list[int] = []
    axis_scores = {"Estatal": 0.0, "Federal": 0.0, "Ciberseguridad": 0.0}

    for label, axis, weight, needles in PATROL_RULES:
        if any(_matches_rule_needle(norm_content, n) for n in needles):
            matched.append(label)
            matched_weights.append(weight)
            axis_scores[axis] += weight

    matched_weights.sort(reverse=True)
    if matched_weights:
        c1_topic = matched_weights[0] * 0.88
        if len(matched_weights) > 1:
            c1_topic += matched_weights[1] * 0.24
        if len(matched_weights) > 2:
            c1_topic += matched_weights[2] * 0.12
        c1_topic = min(40.0, c1_topic)
    else:
        c1_topic = 8.0

    c1_topic += min(12.0, float(getattr(item, "cvss", 0.0) or 0.0) * 2.5)
    if getattr(item, "source", "") == "CISA KEV":
        c1_topic = max(c1_topic, 34.0)
    if getattr(item, "ransomware", False):
        c1_topic += 10.0

    is_routine = is_noise_or_routine(title, summary)
    is_opinion = _is_opinion_piece(norm_content)
    is_preventive = _is_preventive_advisory(norm_content)
    is_historical = _is_historical_followup(norm_content)
    scope, c2_people, scope_tag = _detect_scope_and_count(
        norm_content, matched, is_opinion or is_preventive, is_routine
    )

    criteria: list[str] = [scope_tag]

    # C3: Operational stage & urgency
    stage_key, stage_label, stage_urg = classify_operational_stage(norm_content, title, summary)
    if is_opinion or is_preventive:
        c3_urgency = -14.0
    else:
        c3_urgency = stage_urg
        if stage_key == "active_pursuit":
            criteria.append("Riesgo / Búsqueda activa")
        elif stage_key == "tactical_action":
            criteria.append("Operativo reciente")
        elif stage_key == "judicial_followup":
            criteria.append("Seguimiento judicial")

    # C4: Territorial impact in Coahuila vs external state
    place = detect_place(
        raw_content,
        publisher=getattr(item, "publisher", ""),
        source=item.source,
        tags=item.tags,
        title=title,
    )
    item.place = place

    is_external, ext_mentions_coah = _detect_external_context(title, summary)
    if place in PRIORITY_HUBS:
        c4_territory = 11.0
        criteria.append(f"Foco: {place.title()}")
    elif place in COAHUILA_MUNICIPALITIES:
        c4_territory = 9.0
        criteria.append(f"Municipio: {place.title()}")
    elif is_external:
        c4_territory = -6.0 if ext_mentions_coah else -25.0
    elif place == "COAHUILA":
        c4_territory = 4.0
    else:
        c4_territory = 0.0

    # C5: Institutional confirmation & specific operational location
    c5_confirm = 0.0
    if any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "fiscalia",
            "fge",
            "agencia de investigacion criminal",
            "policia estatal",
            "policia del estado",
            "secretaria de seguridad",
            "comisaria",
            "u.s. marshals",
            "protocolo alba",
            "alerta amber",
        )
    ):
        c5_confirm += 4.0
        criteria.append("Confirmación oficial")
    if any(
        _matches_rule_needle(norm_content, k)
        for k in ("colonia", "carretera", "bulevar", "predio", "torre saltillo", "centro de rehabilitacion", "cereso")
    ):
        c5_confirm += 2.0

    raw_score = 4.0 + c1_topic + c2_people + c3_urgency + c4_territory + c5_confirm

    f = (cfg or {}).get("filters", {})
    hi_bonus = 0.0
    for k in f.get("high_impact", []):
        if _matches_rule_needle(norm_content, _norm(k)):
            hi_bonus = min(4.0, hi_bonus + 2.0)
    raw_score += hi_bonus

    for k in _ROUTINE_PENALTIES:
        if _matches_rule_needle(norm_content, k):
            raw_score -= 22.0

    global_hit = any(_matches_rule_needle(norm_content, k) for k in _GLOBAL_NOISE_TERMS)
    has_explicit_coah = (
        place in COAHUILA_MUNICIPALITIES
        or place == "CIBERSEGURIDAD"
        or "cyber_intel" in (item.tags or [])
        or any(ctx in norm_content for ctx in _COAHUILA_CONTEXT)
    )
    if global_hit and not has_explicit_coah:
        raw_score -= 32.0

    for k in _DENY_TERMS:
        if _matches_rule_needle(norm_content, k):
            raw_score -= 35.0
    for k in f.get("deny", []):
        if _matches_rule_needle(norm_content, _norm(k)):
            raw_score -= 20.0

    best_axis = max(axis_scores, key=lambda a: axis_scores[a])
    if axis_scores[best_axis] > 0:
        item.axis = best_axis
    else:
        tag_axis = next((t for t in (item.tags or []) if t in axis_scores), "")
        item.axis = tag_axis or "Estatal"

    # Multi-criterion risk synergies (0 to +10 pts)
    synergy = 0.0
    if not is_routine and not is_opinion and not is_preventive:
        has_minor = any(
            _matches_rule_needle(norm_content, k)
            for k in ("menor", "nino", "nina", "adolescente", "jovencita", "escuela", "plantel escolar", "alerta amber")
        )
        has_grave_crime = any(
            _matches_rule_needle(norm_content, k)
            for k in ("desaparecid", "abuso", "violacion", "pornografia", "tiroteo", "grooming", "homicidio", "atropell")
        )
        if has_minor and has_grave_crime:
            synergy += 6.0
            criteria.append("Menor vulnerable")

        has_hazmat = any(
            _matches_rule_needle(norm_content, k)
            for k in ("material explosivo", "material de riesgo", "material peligroso", "sustancia peligrosa", "pipa de gas", "carga explosiva")
        )
        has_heavy_threat = has_hazmat or any(
            _matches_rule_needle(norm_content, k)
            for k in ("balacera", "enfrentamiento", "arma", "metanfetamina", "fentanilo", "cristal")
        )
        if scope in ("Masivo", "Colectivo") and has_heavy_threat:
            synergy += 5.0
            criteria.append("Riesgo HAZMAT" if has_hazmat else "Alto poder ofensivo")

        if (
            item.axis == "Ciberseguridad"
            and place in COAHUILA_MUNICIPALITIES
            and any(
                _matches_rule_needle(norm_content, k)
                for k in ("denuncian", "afectados", "victimas", "fraude", "estafa", "extorsion", "hackeo", "filtracion", "envios por indrive")
            )
        ):
            synergy += 6.0
            criteria.append("Ciberincidente local")

        if any(
            _matches_rule_needle(norm_content, k)
            for k in ("sujetos armados", "asaltan tienda", "4rmad0s")
        ) and any(_matches_rule_needle(norm_content, k) for k in ("logran escapar", "escapa", "someten", "arma blanca")):
            synergy += 5.0
            criteria.append("Asalto armado")

        if any(
            _matches_rule_needle(norm_content, k)
            for k in ("policia estatal", "elemento estatal", "elemento policial", "mando operativo", "director de policia", "incluido un policia")
        ):
            synergy += 4.0
            criteria.append("Personal policial")

    raw_score += min(10.0, synergy)
    raw_score += min(4.0, extract_victim_and_evidence_metrics(norm_content)["tactical_specificity"] * 0.7)

    if "Tendencias" in (getattr(item, "tags", None) or []) and "Tendencias / Viral / Farándula" not in matched:
        if not any(w >= 26 for w in matched_weights):
            matched.append("Tendencias / Viral / Farándula")

    item.matched = matched[:6]

    final_score, final_scope, final_criteria = apply_calibration_guards(
        raw_score=int(round(raw_score)),
        scope=scope,
        criteria=criteria,
        title=title,
        summary=summary,
        place=place,
        matched=item.matched,
        det_score=None,
        tags=item.tags,
    )
    item.scope = final_scope
    item.criteria = final_criteria

    if is_external and not ext_mentions_coah and place not in ("CIBERSEGURIDAD", "NACIONAL"):
        place = "COAHUILA"
        item.place = place

    if not getattr(item, "ai_evaluated", False):
        if matched:
            top = ", ".join(matched[:2])
            item.ai_reason = f"{final_scope}: {top} ({place or 'Coahuila'})"[:130]
        elif is_routine:
            item.ai_reason = "Nota comunitaria, clima, promoción o sin incidente local de riesgo"
        else:
            item.ai_reason = f"Nota informativa local · {final_scope} ({place or 'Coahuila'})"

    item.breakdown = build_calibrated_breakdown(
        final_score, final_scope, title, summary, place, item.matched
    )
    return final_score


BREAKDOWN_CAPS = {
    "alcance": 28,
    "severidad": 36,
    "urgencia": 16,
    "territorio": 12,
    "confirmacion": 8,
}


def reconcile_breakdown(final_score: int, raw_parts: dict[str, float]) -> dict[str, int]:
    """Scale 5 criterion sub-scores cleanly to integer buckets that sum strictly to final_score."""
    target = max(0, min(100, int(round(final_score))))
    keys = ("alcance", "severidad", "urgencia", "territorio", "confirmacion")
    clamped = {k: max(0.0, min(float(BREAKDOWN_CAPS[k]), float(raw_parts.get(k, 0.0)))) for k in keys}
    if target == 0:
        return {k: 0 for k in keys}
    total_raw = sum(clamped.values())
    if total_raw <= 0:
        clamped = {k: float(BREAKDOWN_CAPS[k]) for k in keys}
        total_raw = 100.0

    ratio = target / total_raw
    out = {k: min(BREAKDOWN_CAPS[k], max(0, int(round(clamped[k] * ratio)))) for k in keys}
    diff = target - sum(out.values())
    guard = 0
    while diff != 0 and guard < 200:
        guard += 1
        step = 1 if diff > 0 else -1
        progressed = False
        ordered = sorted(
            keys,
            key=lambda k: (BREAKDOWN_CAPS[k] - out[k]) if step > 0 else out[k],
            reverse=True,
        )
        for k in ordered:
            nxt = out[k] + step
            if 0 <= nxt <= BREAKDOWN_CAPS[k]:
                out[k] = nxt
                diff -= step
                progressed = True
                if diff == 0:
                    break
        if not progressed:
            break
    return out


def build_calibrated_breakdown(
    final_score: int,
    scope: str,
    title: str,
    summary: str = "",
    place: str = "",
    matched: list[str] | None = None,
) -> dict[str, int]:
    """Compute balanced 5-dimension breakdown (alcance, severidad, urgencia, territorio, confirmacion)."""
    raw_text = f"{title} {summary}"
    norm_content = _norm(raw_text)
    scope_base = {
        "Masivo": 27.0,
        "Colectivo": 22.0,
        "Múltiple": 15.0,
        "Individual": 8.0,
        "Informativo": 2.0,
    }.get(scope, 4.0)

    weights = sorted(
        (
            w
            for label, _, w, needles in PATROL_RULES
            if (matched and label in matched) or any(_matches_rule_needle(norm_content, n) for n in needles)
        ),
        reverse=True,
    )
    sev_raw = min(36.0, (weights[0] * 0.78 + (weights[1] * 0.16 if len(weights) > 1 else 0.0)) if weights else 6.0)

    if _is_opinion_piece(norm_content) or is_noise_or_routine(title, summary):
        urg_raw = 1.0
    elif any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "alerta amber", "protocolo alba", "jovencita desaparece", "menor desaparecid",
            "captaron huyendo", "amenaza de tiroteo", "balacera", "enfrentamiento",
            "denuncian financiera", "en estos momentos", "profugo",
        )
    ):
        urg_raw = 16.0
    elif any(
        _matches_rule_needle(norm_content, k)
        for k in ("cateo", "detienen", "capturan", "hallan", "aseguran", "recupera", "operativo")
    ):
        urg_raw = 10.0
    else:
        urg_raw = 5.0

    is_external, ext_coah = _detect_external_context(title, summary)
    if place in PRIORITY_HUBS and not is_external:
        terr_raw = 12.0
    elif place in COAHUILA_MUNICIPALITIES and not is_external:
        terr_raw = 10.0
    elif is_external:
        terr_raw = 4.0 if ext_coah else 1.0
    elif place == "COAHUILA":
        terr_raw = 6.0
    else:
        terr_raw = 2.0

    conf_raw = 2.0
    if any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "fiscalia", "fge", "agencia de investigacion criminal", "policia estatal",
            "policia del estado", "secretaria de seguridad", "comisaria",
            "u.s. marshals", "protocolo alba", "alerta amber",
        )
    ):
        conf_raw += 4.0
    if any(
        _matches_rule_needle(norm_content, k)
        for k in ("colonia", "carretera", "bulevar", "predio", "torre saltillo", "centro de rehabilitacion", "cereso")
    ):
        conf_raw += 2.0

    return reconcile_breakdown(
        final_score,
        {
            "alcance": scope_base,
            "severidad": sev_raw,
            "urgencia": min(16.0, urg_raw),
            "territorio": min(12.0, terr_raw),
            "confirmacion": min(8.0, conf_raw),
        },
    )


_CORROBORATION_STOPWORDS = frozenset({
    "para", "como", "este", "esta", "esto", "estos", "estas", "desde", "hasta",
    "sobre", "entre", "contra", "hacia", "tras", "pero", "porque", "cuando",
    "donde", "quien", "fueron", "sido", "tiene", "tienen", "hace", "unos", "unas",
    "coahuila", "saltillo", "torreon", "monclova", "piedras", "negras", "acuna",
    "policia", "elementos", "noticias", "reporte", "nota", "local", "ultimahora",
    "urgente", "municipio", "estado", "ciudad", "publica", "seguridad",
})


def _corroboration_tokens(item: dict) -> set[str]:
    text = f"{item.get('title') or ''} {(item.get('summary') or '')[:240]}"
    norm = _norm(text)
    norm = re.sub(r"https?://\S+", " ", norm)
    tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]{4,}", norm)
        if tok not in _CORROBORATION_STOPWORDS
    }
    return tokens


def annotate_corroboration(items: list[dict]) -> list[dict]:
    """Group matching incidents across multiple sources and annotate corroboration counts."""
    n = len(items)
    if n == 0:
        return items

    toks = [_corroboration_tokens(it) for it in items]
    places = [(it.get("place") or "COAHUILA") for it in items]
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        ti = toks[i]
        if len(ti) < 4:
            continue
        pi = places[i]
        for j in range(i + 1, n):
            tj = toks[j]
            if len(tj) < 4:
                continue
            pj = places[j]
            if pi != "COAHUILA" and pj != "COAHUILA" and pi != pj:
                continue
            inter = len(ti & tj)
            if inter < 3:
                continue
            jacc = inter / len(ti | tj)
            if jacc >= 0.36 or (inter >= 5 and jacc >= 0.28):
                union(i, j)

    clusters: dict[int, list[int]] = {}
    for idx in range(n):
        clusters.setdefault(find(idx), []).append(idx)

    for idxs in clusters.values():
        idxs_sorted = sorted(
            idxs,
            key=lambda k: (int(items[k].get("score") or 0), items[k].get("published_at") or ""),
            reverse=True,
        )
        leader = items[idxs_sorted[0]]
        primary_uid = leader["uid"]
        distinct_sources = {items[k].get("source") for k in idxs_sorted if items[k].get("source")}
        corro_count = max(1, len(distinct_sources))
        leader_score = int(leader.get("score") or 0)
        leader_scope = leader.get("scope") or ""

        # Apply corroboration uplift to non-informative multi-source events
        if corro_count >= 2 and leader_score >= 45 and leader_scope != "Informativo":
            boost = 5 if corro_count >= 3 else 3
            max_cap = 84 if leader_scope == "Individual" and leader_score <= 84 else 98
            leader_score = min(max_cap, max(leader_score, leader_score + boost))

        for k in idxs_sorted:
            it = items[k]
            cur_score = int(it.get("score") or 0)
            cur_scope = it.get("scope") or ""
            updated_score = cur_score
            if k == idxs_sorted[0]:
                updated_score = leader_score
            elif corro_count >= 2 and leader_score >= 60 and cur_scope != "Informativo":
                # Cluster consensus: avoid large drops on sister posts of the same event
                consensus_floor = max(cur_score, leader_score - 5)
                updated_score = min(leader_score, consensus_floor)

            if updated_score != cur_score:
                it["score"] = updated_score
                it["breakdown"] = build_calibrated_breakdown(
                    updated_score,
                    cur_scope or leader_scope,
                    it.get("title") or "",
                    it.get("summary") or "",
                    it.get("place") or "COAHUILA",
                    it.get("matched") or [],
                )

            siblings = [
                {
                    "uid": items[m]["uid"],
                    "source": items[m].get("source") or "",
                    "url": items[m].get("url") or "",
                    "score": int(items[m].get("score") or 0),
                    "published_at": items[m].get("published_at") or items[m].get("created_at") or "",
                }
                for m in idxs_sorted
                if items[m]["uid"] != it["uid"]
            ]
            it["cluster_id"] = primary_uid
            it["corroborated_count"] = corro_count
            it["corroborated_sources"] = siblings
            it["stage_label"] = classify_operational_stage(
                _norm(f"{it.get('title') or ''} {it.get('summary') or ''}"),
                it.get("title") or "",
                it.get("summary") or "",
            )[1]
            if (
                corro_count >= 2
                and int(it.get("score") or 0) >= 45
                and (it.get("scope") or "") != "Informativo"
            ):
                crit = list(it.get("criteria") or [])
                tag = f"Confirmado en {corro_count} medios"
                if not any("confirmado en" in c.lower() for c in crit):
                    crit.append(tag)
                    it["criteria"] = crit[:5]

    return items
