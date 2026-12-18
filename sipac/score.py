from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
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
    ("Amenazas en escuelas", "Estatal", 44, ("amenaza de tiroteo", "amenazas de tiroteos en escuelas", "tiroteos en escuelas", "amenazas en escuela", "tiroteo en escuela", "tiroteo", "tiroteos", "tirador activo", "tiroteo activo", "amenaza escolar", "amenaza en plantel", "plantel escolar", "arma en escuela")),
    ("Narcomantas / Mensajes", "Estatal", 38, ("narcomanta", "narcomantas", "manta con amenaza", "cartulina con mensaje", "narcomensaje")),
    ("Homicidios / Restos / Hallazgos", "Estatal", 39, ("homicidio", "homicidios", "feminicidio", "ejecutado", "ejecutada", "hallan cuerpo", "cuerpo sin vida", "encuentran sin vida", "sin vida en", "a hombre sin vida", "a mujer sin vida", "a joven sin vida", "a persona sin vida", "localizan sin vida", "hallan sin vida", "aparece sin vida", "asesinato", "asesinan", "ultiman", "acribill", "descuartiz", "embolsad", "encobijad", "restos humanos", "osamenta", "fosa clandestina", "hallan huesos")),
    ("Menores / Personas desaparecidas", "Estatal", 42, ("menor desaparecid", "menores desaparecid", "persona desaparecid", "personas desaparecid", "joven desaparecid", "mujer desaparecid", "hombre desaparecid", "nino desaparecid", "nina desaparecid", "desaparecido en", "desaparecida en", "desaparecidos en", "reportan desaparecid", "alerta amber", "protocolo alba", "ficha de busqueda", "ficha de localizacion", "comision de busqueda", "jovencita desaparece", "persona no localizad", "personas no localizad", "no ha sido localizad")),
    ("Enfrentamientos / Balaceras", "Estatal", 40, ("enfrentamiento", "balacera", "balaceras", "balazos", "ataque a balazos", "amenaza de balacera", "agresion armada", "detonaciones", "reportan detonaciones", "reportan disparos", "fuego cruzado", "persecucion armada", "baleado", "balean")),
    ("Secuestro / Privación", "Estatal", 38, ("secuestro", "privacion de la libertad", "levanton", "privado de su libertad")),
    ("Cobro de piso", "Estatal", 36, ("cobro de piso", "derecho de piso", "cuota ilegal")),
    ("Tropa del Infierno / 35 / Pizza", "Estatal", 38, ("tropa del infierno", "35 coahuila", "grupo operativo 35", "la chapiza", "la pizza")),
    ("Huachicol / Combustible ilícito", "Estatal", 34, ("huachicol", "combustible robado", "combustible ilicito", "hidrocarburo ilicito", "toma clandestina", "pipa de huachicol")),
    ("Venta de armas", "Estatal", 36, ("venta de armas", "trafico de armas", "arsenal", "armas largas", "arma de fuego", "cartuchos")),
    ("Venta de droga / Narcomenudeo", "Estatal", 32, ("venta de droga", "narcomenudeo", "metanfetamina", "fentanilo", "marihuana", "dosis de droga", "aseguramiento de cristal", "bolsitas de cristal", "cocaina")),
    ("Violencia familiar / Abuso sexual", "Estatal", 34, ("violencia familiar", "abuso sexual", "violacion", "agresion sexual", "golpea a su pareja", "maltrato infantil")),
    ("Asaltos / Robo violento", "Estatal", 30, ("asalto", "asaltan", "robo con violencia", "despojo", "atraco", "arma blanca", "machete", "machetazo", "machetazos", "atacan a machetazos", "herido con arma blanca", "lesionado con arma blanca", "apunalado", "apunalaron", "navajeado", "rina campal", "batazos", "golpiza", "linchamiento", "mano armada")),
    ("Mandos y Comandantes Estatales", "Estatal", 44, ("comandante jaguar", "capitan hugo", "hugo gutierrez", "comandante varela", "mandos estatales", "mando estatal", "comandantes estatales", "comandante estatal", "comandante de la policia", "comandante de policia", "comandante policial", "comandante regional", "subcomandante", "federico fernandez", "secretario de seguridad publica", "secretario de seguridad")),
    ("CERESO / Penal / Abuso de autoridad", "Estatal", 28, ("cereso", "penal femenil", "motin", "tortura", "torturas", "abuso de poder", "abuso de autoridad")),
    ("Operativos / Cateos / Detenciones", "Estatal", 28, ("detienen", "detenido", "detenida", "detencion", "detenciones", "cateo", "operativo", "aseguran", "vinculan a proceso", "aprehension", "orden de captura")),
    ("Accidentes graves / Atropellos", "Estatal", 26, ("atropella", "atropellan", "atropellado", "atropellada", "atropello", "accidente grave", "termina grave", "tras accidente", "fatal accidente", "en accidente", "accidente automovilistico", "accidente vial", "carambola", "encontronazo", "prensado", "embestido", "embiste", "pierde el control", "volcadura", "choca contra", "herido de gravedad", "accidente de motocicleta", "se dio a la fuga")),
    ("Incendios / Explosiones", "Estatal", 26, ("incendio provocado", "voraz incendio", "consume incendio", "incendio consume", "tras incendio", "incendio en casa", "incendio de casa", "incendio en vivienda", "incendio en restaurante", "incendio en negocio", "incendio en fabrica", "evacuan a", "desalojan a", "combate de incendio", "explosion", "fuga de gas", "se incendia")),
    ("Contingencia / Servicios / Bloqueos", "Estatal", 25, ("dejan sin agua", "colonias sin agua", "suspension del servicio de agua", "sin agua potable", "bloqueo vial", "cierran carretera", "cierre parcial de circulacion", "cierre carretero", "paro laboral", "huelga", "apagon en colonias", "fallas electricas dejan")),
    ("Cambios / Mandos policiales", "Estatal", 22, ("cambio en la policia", "nuevo comisario", "director de policia", "policia municipal", "fiscalia")),
    ("Policía Estatal / SSP", "Estatal", 24, ("policia estatal", "secretaria de seguridad publica", "ssp coahuila", "fuerza coahuila", "policia accion y reaccion", "seguridad publica")),
    ("Venta clandestina", "Estatal", 22, ("venta clandestina", "alcohol clandestino", "clandestinaje")),
    ("Robo / Farderos / Vehículos", "Estatal", 20, ("robo de vehiculo", "auto robado", "moto robada", "cristalazo", "fardero", "farderos", "robo a casa", "robo a comercio", "robo hormiga")),
    ("Denuncias ciudadanas", "Estatal", 18, ("denuncian", "denuncia ciudadana", "vecinos estan", "piden ayuda", "exigen justicia")),
    ("Objetivos Top Guardia", "Estatal", 44, ("ricardo mejia berdeja", "ricardo mejia", "mejia berdeja", "tigre mejia", "tigremejia", "el tigre mejia", "tania flores", "tania flores guerra", "tania vanessa flores", "antonio flores", "antonio flores guerra", "tony flores", "diputado antonio flores")),
    ("Actores / Gobierno Coahuila", "Estatal", 18, ("manolo jimenez", "manolo jimenez salinas", "gobierno de coahuila")),
    # --- FEDERAL ---
    ("Reclutamiento crimen org.", "Federal", 38, ("reclutamiento crimen organizado", "reclutamiento", "reclutan", "reclutamiento forzado", "oferta laboral falsa")),
    ("Terrorismo", "Federal", 40, ("terrorismo", "narcoterrorismo", "coche bomba", "artefacto explosivo")),
    ("Cárteles / CDN / Zetas", "Federal", 34, ("cartel del noreste", "los zetas", "zetas", "carteles", "crimen organizado", "sicarios", "celula delictiva")),
    ("Los Chukis / El del Sombrero", "Federal", 30, ("los chukis", "chukis", "el del sombrero", "la mayiza", "mayo zambada")),
    ("Autoridades / Analistas Fed.", "Federal", 22, ("harfuch", "garcia harfuch", "victor ruiz", "ignacio gomez villasenor", "silikn", "guardia nacional", "ejercito mexicano", "sedena", "fgr", "fiscalia general de la republica", "batallon", "deportada a estados unidos", "deportado a estados unidos")),
    # --- CIBERSEGURIDAD ---
    ("Pornografía infantil", "Ciberseguridad", 45, ("pornografia infantil", "explotacion infantil", "abuso sexual infantil", "caldo de pollo", "cp infantil", "material de abuso infantil", "csam")),
    ("Financieras fraudulentas", "Ciberseguridad", 42, ("financiera fraudulenta", "financieras fraudulentas", "torre saltillo", "montadeudas", "prestamo fraudulento", "caja de ahorro", "app de prestamos", "suplantacion de entidad financiera", "condusef alerta", "entidad financiera falsa")),
    ("Filtración bases de datos", "Ciberseguridad", 40, ("filtracion de base", "filtraciones bases de datos", "filtraciones", "base de datos", "datos expuestos", "filtracion de datos", "data breach", "breach", "data leak", "leaked database", "exposicion de datos", "ransomware", "secuestro de datos", "ddos", "supply chain attack")),
    ("Venta de datos personales", "Ciberseguridad", 36, ("venta de datos personales", "venta de datos", "datos personales", "robo de identidad", "suplantacion de identidad", "dark web", "foro de hackers", "credenciales robadas", "robo de credenciales", "datos bancarios robados", "credential stuffing")),
    ("Hackeos / Cuenta hackeada", "Ciberseguridad", 36, ("hackeo", "hackeos", "mi cuenta fue hackeada", "cuenta fue hackeada", "cuenta hackeada", "robaron cuenta", "whatsapp hackeado", "robo de whatsapp", "secuestro de whatsapp", "ciberataque", "ciberataques", "ciberincidente", "ciberdelito", "vulnerabilidad critica", "critical vulnerability", "zero-day", "zero day", "0-day", "remote code execution", "rce", "exploit", "backdoor", "botnet", "malware", "troyano", "banking trojan", "infostealer", "spyware", "spoof", "ataque informatico", "cve-")),
    ("Extorsiones", "Ciberseguridad", 35, ("extorsion", "extorsiones", "secuestro virtual", "llamada de extorsion", "extorsion telefonica", "extorsion digital", "sextorsion", "montadeudas")),
    ("Fraudes piramidales", "Ciberseguridad", 38, ("fraude piramidal", "fraudes piramidales", "esquema ponzi", "flor de la abundancia", "inversion falsa", "criptoestafa", "estafa cripto", "estafa piramidal")),
    ("Fraudes / Estafas", "Ciberseguridad", 32, ("fraude", "fraudes", "estafa", "estafador", "defraud", "fraude digital", "fraude bancario", "estafas", "engano digital", "suplantacion", "clonacion de voz", "estafa telefonica")),
    ("Phishing / Links / Correos", "Ciberseguridad", 33, ("phishing", "links falsos", "link falso", "enlace falso", "correos falsos", "correo falso", "premios falsos", "premio falso", "smishing", "vishing", "ingenieria social", "enlaces falsos", "sitio falso", "pagina falsa", "mensaje falso", "sms falso")),
    ("Robos por plataformas", "Ciberseguridad", 31, ("robos por plataformas", "robo por plataforma", "marketplace", "transferencia falsa", "comprobante falso", "estafa en marketplace", "envios por indrive", "fraude en uber", "fraude en didi", "fraude en mercado libre")),
    ("Riesgos videojuegos / Grooming", "Ciberseguridad", 33, ("riesgos videojuegos", "riesgo en videojuegos", "grooming", "acoso en roblox", "acoso en free fire", "acoso en fortnite", "videojuegos", "roblox", "free fire", "fortnite", "minecraft", "ciberacoso", "acoso digital", "control parental")),
    ("Patrones delictivos", "Ciberseguridad", 28, ("patron delictivo", "patrones delictivos", "modus operandi", "policia cibernetica", "unidad cibernetica", "guardia cibernetica", "alerta cibernetica", "forense digital", "amidci", "cert-mx", "silikn", "victor ruiz", "ignacio gomez villasenor", "ciberpatrullaje")),
    # --- TENDENCIAS / VIRAL / FARÁNDULA ---
    ("Tendencias / Viral / Farándula", "Estatal", 22, ("viral", "se vuelve viral", "tendencia", "espectaculos", "espectaculo", "farandula", "famosos", "concierto", "festival", "feria", "artista", "cantante", "actriz", "actor", "reality", "estreno", "cartelera", "teatro", "comediante", "influencer", "tiktoker", "youtuber", "celebridad", "alfombra roja", "gala", "polemica", "escandalo", "insolito", "curioso", "sorprende en redes", "causa furor", "conmueve en redes", "captan en video", "redes sociales")),
)

_CYBER_RULE_LABELS = frozenset(
    label for label, ax, _, _ in PATROL_RULES if ax == "Ciberseguridad"
)

VALID_SCOPES = ("Masivo", "Colectivo", "Múltiple", "Individual", "Informativo")
PRIORITY_HUBS = {"SALTILLO", "TORREÓN", "PIEDRAS NEGRAS", "MONCLOVA"}

# Unambiguous Coahuila municipalities / local names
_UNAMBIGUOUS_PLACES = (
    ("SALTILLO", ("saltillo",)),
    ("TORREÓN", ("torreon",)),
    ("MONCLOVA", ("monclova",)),
    ("PIEDRAS NEGRAS", ("piedras negras", "piedrasnegras")),
    ("ACUÑA", ("ciudad acuna", "ciudadacuna", "acuna")),
    ("RAMOS ARIZPE", ("ramos arizpe", "ramosarizpe")),
    ("SAN JUAN DE SABINAS", ("san juan de sabinas", "sanjuandesabinas", "nueva rosita", "nuevarosita")),
    ("SABINAS", ("sabinas",)),
    ("MÚZQUIZ", ("muzquiz",)),
    ("CASTAÑOS", ("castanos",)),
    ("ARTEAGA", ("arteaga",)),
    ("CUATRO CIÉNEGAS", ("cuatro cienegas", "cuatrocienegas")),
    ("PARRAS", ("parras de la fuente", "parrasdelafuente", "parras")),
    ("GENERAL CEPEDA", ("general cepeda", "generalcepeda")),
    ("SAN BUENAVENTURA", ("san buenaventura", "sanbuenaventura")),
    ("NADADORES", ("nadadores",)),
    ("SIERRA MOJADA", ("sierra mojada",)),
    ("VIESCA", ("viesca",)),
    ("VILLA UNIÓN", ("villa union", "villaunion")),
    ("NAVA", ("nava",)),
    ("CANDELA", ("candela",)),
    ("LAMADRID", ("lamadrid",)),
    ("SACRAMENTO", ("sacramento",)),
)

# Names shared with major hubs/states outside Coahuila; require explicit Coahuila context
_AMBIGUOUS_PLACES = (
    ("SAN PEDRO", ("san pedro",)),
    ("MATAMOROS", ("matamoros",)),
    ("FRANCISCO I. MADERO", ("francisco i. madero", "francisco i madero")),
    ("ALLENDE", ("allende",)),
    ("ZARAGOZA", ("zaragoza",)),
)

# Small municipalities sharing names with entire states or large cities (Cd. Juárez, Edo. Hidalgo/Guerrero/Morelos, Escobedo NL)
_STRICT_STATE_HOMONYMS = (
    ("FRONTERA", ("frontera",), ("municipio de frontera", "frontera, coah", "frontera coah", "ciudad frontera", "alcalde de frontera", "alcaldesa de frontera", "monclova y frontera", "en frontera", "de frontera", "pc de frontera", "proteccion civil de frontera", "policia de frontera", "accidente en frontera", "detenido en frontera", "motociclistas de frontera", "jovenes de frontera", "estudiantes de frontera")),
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
    (("colinas de santiago", "lucrecia solano", "colonia eva samano", "colonia asturias", "bulevar harold r. pape", "harold pape", "estancias de santa ana", "ahmsa"), "MONCLOVA"),
    (("nueva rosita", "villa de cloete", "cloete", "en rosita", "de rosita", "rosita, coah"), "SAN JUAN DE SABINAS"),
    (("palau", "barroteran", "minas de barroteran"), "MÚZQUIZ"),
    (("agujita", "pasta de conchos"), "SABINAS"),
    (("boquillas del carmen",), "OCAMPO"),
    (("derramadero", "torre saltillo", "periferico luis echeverria", "colonia fundadores", "colonia bellavista", "rancho de pena", "penal femenil de saltillo", "cereso femenil", "teresitas", "saltillo 2000", "mirasierra", "lomas de lourdes", "bulevar venustiano carranza", "bulevar fundadores", "los chorros", "alameda saltillo"), "SALTILLO"),
    (("sol de oriente", "linea verde", "ejido ana", "la joya torreon", "periferico raul lopez sanchez", "bulevar revolucion", "calzada colon", "abastos torreon", "alameda torreon"), "TORREÓN"),
    (("real del valle", "bulevar miguel ramos arizpe"), "RAMOS ARIZPE"),
    (("ampliacion praderas", "puente internacional ii", "puente internacional i", "puente internacional 2", "arroyo el soldado", "villa de fuente"), "PIEDRAS NEGRAS"),
    (("presa de la amistad", "parque braulio fernandez"), "ACUÑA"),
)

_COAHUILA_CONTEXT = (
    "coahuila",
    "coahuilense",
    "coahuilenses",
    "region laguna",
    "comarca lagunera",
    "region carbonifera",
    "cinco manantiales",
    "region sureste",
    "region centro",
    "carretera 30",
    "carretera federal 30",
    "carretera 57",
    "carretera federal 57",
    "autopista saltillo",
    "autopista premier",
    "fiscalia de coahuila",
    "fiscalia general del estado de coahuila",
    "fge coahuila",
    "uadec",
    "ua de c",
    "ut coahuila",
    "dif coahuila",
    "gobierno de coahuila",
    "ssp coahuila",
    "policia estatal de coahuila",
    "policia de accion y reaccion",
    "policia cibernetica del estado de coahuila",
    "policia cibernetica de coahuila",
    "policia cibernetica coahuila",
    "manolo jimenez",
    "federico fernandez",
    "hugo gutierrez",
    "ricardo mejia berdeja",
    "ricardo mejia",
    "mejia berdeja",
    "tigre mejia",
    "tigremejia",
    "tania flores",
    "tania flores guerra",
    "antonio flores",
    "antonio flores guerra",
    "tony flores",
    "jacobo rodriguez",
    "javier diaz",
    "roman cepeda",
    "comandante jaguar",
    "capitan hugo",
    "comandante varela",
    "35 coahuila",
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
    "pepe informa",
    "el periodico de saltillo",
    "ramos arizpe al dia",
    "noticias de saltillo",
    "infonor",
    "tania flores",
    "manolo jimenez salinas",
    "roman alberto cepeda",
    "gobierno de monclova",
    "prensa digital saltillo",
    "noticia urbana",
    "riky el urbano",
    "alerta laguna torreon",
    "milton andree martinez galindo",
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


@lru_cache(maxsize=4096)
def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    plain = "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()
    return _deleet(plain)


@lru_cache(maxsize=2048)
def _word_re(needle: str) -> re.Pattern:
    return re.compile(rf"\b{re.escape(needle)}\b")


@lru_cache(maxsize=2048)
def _prefix_re(needle: str) -> re.Pattern:
    return re.compile(rf"\b{re.escape(needle)}")


def _has_word(norm_text: str, needle: str) -> bool:
    return needle in norm_text and _word_re(needle).search(norm_text) is not None


def _matches_rule_needle(norm_text: str, needle: str) -> bool:
    """Match a keyword/phrase on a word-start boundary (allows Spanish suffixes like desaparecid->desaparecido)."""
    return needle in norm_text and _prefix_re(needle).search(norm_text) is not None


_FALSE_PLACE_RE = re.compile(
    r"\b(?:"
    r"noticias\s+de\s+saltillo,\s*torreon[a-z,\s]*|"
    r"coahuila\s+de\s+zaragoza|"
    r"alameda\s+zaragoza|"
    r"manolo\s+jimenez(?:\s+salinas)?|"
    r"benito\s+juarez|"
    r"miguel\s+hidalgo|"
    r"vicente\s+guerrero|"
    r"jose\s+maria\s+morelos|"
    r"ignacio\s+allende|"
    r"ignacio\s+zaragoza|"
    r"villa\s+juarez,?\s+lerdo|"
    r"san\s+miguel\s+de\s+allende|"
    r"allende,?\s+(?:nuevo\s+leon|nl|chihuahua)|"
    r"san\s+pedro\s+garza(?:\s+garcia)?|"
    r"(?:reapertura|cruce|zona|franja|ciudad|estados?)\s+de\s+la\s+frontera|"
    r"la\s+frontera\s+(?:norte|sur|mas\s+blanca|con\s+estados|mexicana|chica|colombiana)|"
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
            if place == "FRONTERA":
                has_anchor = any(a in raw_norm for a in anchors)
            else:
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


_CYBER_MX_STATE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("CHIAPAS", ("chiapas", "guardiaestatalciberneticachiapas", "policiaciberneticachiapas", "tuxtla gutierrez", "ssypc chiapas")),
    ("TAMAULIPAS", ("tamaulipas", "guardiaestatalcibernetica", "ssptamaulipas", "ciudad victoria", "reynosa", "matamoros tamaulipas")),
    ("JALISCO", ("jalisco", "ciberneticajal", "guadalajara", "zapopan", "fiscalia de jalisco")),
    ("NUEVO LEÓN", ("nuevo leon", "cipolnuevoleon", "fuerza civil", "monterrey", "san pedro garza")),
    ("CHIHUAHUA", ("chihuahua", "ciberpoliciacuu", "sspe chihuahua", "sspe_chihuahua", "ciudad juarez")),
    ("QUINTANA ROO", ("quintana roo", "q.roo", "qroo", "ciberneticaqroossc", "cancun", "chetumal")),
    ("SAN LUIS POTOSÍ", ("san luis potosi", "slp", "policiaciberneticaslp", "sspc slp")),
    ("AGUASCALIENTES", ("aguascalientes", "policiaciberneticaags", "sspe aguascalientes")),
    ("MICHOACÁN", ("michoacan", "policiaciberneticamich", "morelia", "ssp michoacan")),
    ("COLIMA", ("colima", "policiaciberneticacolima", "manzanillo")),
    ("OAXACA", ("oaxaca", "policiaciberneticaoaxaca", "sspc oaxaca")),
    ("GUERRERO", ("guerrero", "policia.cibernetica.gro", "sspgro", "chilpancingo", "acapulco")),
    ("YUCATÁN", ("yucatan", "sspyuc", "merida yucatan")),
    ("GUANAJUATO", ("guanajuato", "pazgobgente", "leon guanajuato", "irapuato", "celaya")),
    ("VERACRUZ", ("veracruz", "spveracruz", "sp_veracruz", "xalapa", "boca del rio")),
    ("BAJA CALIFORNIA SUR", ("baja california sur", "la paz bcs", "los cabos")),
    ("BAJA CALIFORNIA", ("baja california", "seguridadciudadanabc", "tijuana", "mexicali", "ensenada")),
    ("ESTADO DE MÉXICO", ("estado de mexico", "edomex", "ss_edomex", "ssedomex", "policiaciberneticaedomex", "toluca", "ecatepec", "naucalpan")),
    ("CDMX", ("cdmx", "ciudad de mexico", "ssc_cdmx", "ssccdmx", "policia_cdmx", "ucs_gcdmx")),
    ("PUEBLA", ("puebla", "ga.delitosciberneticos", "ciberpolicia pue", "ciberpoliciapue", "sspgobpue")),
    ("SONORA", ("sonora", "cibersonora", "hermosillo", "caborca", "ciudad obregon")),
    ("DURANGO", ("durango", "sspdurango", "sspdgo", "gomez palacio", "lerdo")),
    ("SINALOA", ("sinaloa", "culiacan", "mazatlan", "los mochis")),
    ("HIDALGO", ("hidalgo", "ssphcibernetica", "pachuca")),
    ("MORELOS", ("morelos", "cuernavaca", "ces morelos")),
    ("QUERÉTARO", ("queretaro", "poes queretaro", "ssc queretaro")),
    ("ZACATECAS", ("zacatecas", "ssp zacatecas", "fresnillo")),
    ("TABASCO", ("tabasco", "villahermosa", "uidi tabasco")),
    ("TLAXCALA", ("tlaxcala", "ssc tlaxcala")),
    ("CAMPECHE", ("campeche", "spsc campeche")),
    ("NAYARIT", ("nayarit", "tepic")),
    ("CERT-MX", ("cert-mx", "cert mx", "guardia nacional", "gn_mexico")),
)

_CYBER_FILTER_KEYWORDS: tuple[str, ...] = (
    "cibernetic", "ciber", "phishing", "hacke", "malware", "ransomware",
    "estaf", "fraud", "extors", "sextors", "grooming", "suplant",
    "whatsapp", "montadeudas", "clonacion", "robo de identidad",
    "robo de cuentas", "cuenta hackeada", "perfil falso", "sitio falso",
    "pagina falsa", "link falso", "enlace falso", "codigo qr",
    "verificacion en dos pasos", "contrasena", "datos personales",
    "delito informatico", "ciberacoso", "ciberprevencion", "ciberalerta",
    "alerta cibernetica", "stickers con audio", "redes sociales",
    "seguridad digital", "compras en linea", "marketplace",
    "desplazadores", "skimming", "cajero automatico", "spei",
    "banca en linea", "inteligencia artificial", "deepfake", "troyano",
    "cert-mx", "estafa telefonica", "llamada de extorsion",
    "secuestro virtual", "delitos ciberneticos",
)

_CYBER_MX_NON_CYBER_EXCLUDE: tuple[str, ...] = (
    "operativo basilica", "peregrinos", "carreteras federales", "desfile",
    "licenciatura", "informe de gobierno", "protege tu hogar",
    "viaja y disfruta", "estrategia #confia", "estrategia confia",
    "dia del policia", "sector #tezonco", "sector tezonco", "aseguramientos",
)

_CYBER_MX_HARD_OVERRIDE: tuple[str, ...] = (
    "cibernetic", "phishing", "hacke", "malware", "ransomware",
    "whatsapp", "estaf", "fraud", "extors", "grooming",
    "skimming", "desplazadores", "suplant", "montadeudas", "delitos ciberneticos",
)


def detect_cyber_mx_state(source: str, title: str = "", summary: str = "") -> str:
    """Identify the specific non-Coahuila Mexican state or CERT-MX unit for Cibernéticas MX items."""
    src_norm = _norm(source or "")
    for state, pats in _CYBER_MX_STATE_PATTERNS:
        if state == "CERT-MX":
            continue
        if any(p in src_norm for p in pats):
            return state
    txt_norm = _norm(f"{title} {summary}")
    for state, pats in _CYBER_MX_STATE_PATTERNS:
        if any(_matches_rule_needle(txt_norm, p) for p in pats):
            return state
    if any(p in src_norm for p in ("cert-mx", "cert mx", "guardia nacional", "gn_mexico")):
        return "CERT-MX"
    return "CIBERNÉTICAS MX"


def detect_place(
    text: str, publisher: str = "", source: str = "", tags=None, title: str = ""
) -> str:
    """Return one of the 38 Coahuila municipalities, state for Cibernéticas MX, 'COAHUILA', 'CIBERSEGURIDAD', 'NACIONAL', or ''."""
    tag_set = set(tags or [])
    if "ciberneticas_mx" in tag_set:
        return detect_cyber_mx_state(source, title, text)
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
    "milwaukee",
    "arizona",
    "argentina",
    "javier milei",
    "milei",
    "sicilia",
    "italia",
    "la paz",
    "baja california sur",
    "san luis potosi",
    "aguascalientes",
    "yucatan",
    "campeche",
    "tlaxcala",
    "nayarit",
    "colima",
    "durango",
    "buscadora de morelos",
    "estado de morelos",
    "en morelos",
    "estados unidos",
    "ee.uu.",
    "peru",
    "chile",
    "espana",
    "francia",
    "alemania",
    "china",
    "japon",
    "canada",
    "cuba",
    "brasil",
    "ipiales",
    "narino",
    "cai de la policia",
    "gomez palacio",
    "lerdo",
    "villa juarez, lerdo",
    "garcia, nuevo leon",
    "santa catarina, nuevo leon",
    "cadereyta",
    "pesqueria",
    "juarez, nuevo leon",
    "allende, nuevo leon",
    "allende, nl",
    "san miguel de allende",
    "chalco",
    "malinalco",
    "iguala",
    "coyoacan",
    "gustavo a. madero",
    "santa maria la ribera",
    "rosario, argentina",
    "paris",
    "hong kong",
    "reino unido",
    "uk:",
    "jpn:",
    "escocia",
    "scottish",
    "marruecos",
    "morocco",
    "rumania",
    "romania",
    "#mundo",
    "#internacional",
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
    "desfile navideno",
    "kilometro del juguete",
    "entrega de juguetes",
    "posada navidena",
    "encendido del pino",
    "villa magica",
    "inversion superior a",
    "destaca inversion",
    "inaugura obra",
    "rehabilitacion del bulevar",
    "avanza rehabilitacion",
    "licenciatura en criminologia",
    "protege tu hogar",
    "viaja y disfruta",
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
    "consejo estatal de seguridad",
    "sesion ordinaria del consejo",
    "pilar de los buenos resultados",
    "el estado mas seguro",
    "cierra 2026 como",
    "cierre de ano",
    "balance anual",
    "informe de seguridad",
    "presentamos los resultados",
    "fortalecieron las acciones",
    "segundo informe",
    "primer informe",
    "informe de gestion",
    "cifra historica a la baja",
    "baja historica en homicidios",
    "cero secuestros en coahuila",
    "reconoce manolo jimenez labor",
    "construimos la mejor fiscalia",
    "la mejor fiscalia",
    "nadie por encima de la ley",
    "resultados en materia de seguridad",
    "presenta su informe",
    "expo coahuila",
    "rodeo de manolo",
    "reconocio el trabajo conjunto",
    "destaca coordinacion",
    "preservar la tranquilidad",
    "trabajo conjunto",
    "presencia policial y videovigilancia refuerzan",
    "asegura tenerlos todos resueltos",
    "encabeza gobernador la",
    "segundo informe",
    "informe de gestion",
    "presentara ante el congreso",
    "rinde informe",
    "vivir en un estado seguro",
    "es un privilegio",
    "es clave para mantener",
    "mucho que informar",
    "coordinacion con fiscalia general",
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
        r"(?:detenid|personas|victimas|lesionad|herid|menores|ninos|ninas|mujeres|hombres|jovenes|muertos|fallecid|cuerpos|afectad|defraudad|alumnos|estudiantes|familias|ciudadanos|empleadas|comerciantes|pacientes|maestros|jubilados|ahorradores|trabajadores|clientes|inversionistas|socios)",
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
            "cuatro muertos",
            "cinco muertos",
            "tres personas sin vida",
            "mujer embarazada y dos menores",
            "comerciantes denuncian",
            "empleadas",
            "maestros jubilados",
            "ahorradores",
            "decenas de victimas",
            "cientos de victimas",
            "cien denuncias",
            "100 denuncias",
            "multiples victimas",
            "decenas de denuncias",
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


_ARMED_CLASH_EXPLICIT = (
    "balacera",
    "enfrentamiento armado",
    "fuego cruzado",
    "ataque armado",
    "detonaciones de arma",
    "disparos de arma",
    "terrorismo",
    "coche bomba",
    "artefacto explosivo",
    "granada",
    "narcobloqueo",
    "bloqueo armado",
)
_BRAWL_NO_GUNS_TERMS = (
    "rina",
    "en bar",
    "al interior de un bar",
    "en antro",
    "golpes y empujones",
    "forcejeando",
    "lanzandose golpes",
    "pleito",
    "altercado",
    "enfrentamiento verbal",
    "enfrentamiento politico",
    "entre jugadores",
    "entre porras",
)
_WEAPON_TACTICAL_CUES = (
    "armad",
    "balaz",
    "dispar",
    "detonac",
    "arma",
    "cartel",
    "sicari",
    "policia",
    "estatal",
    "ejercito",
    "guardia nacional",
    "abatid",
    "patrulla",
    "fuego",
    "balas",
    "rifle",
    "pistola",
)


def _is_armed_clash(norm_content: str) -> bool:
    """Distinguish true armed clashes/shootouts from bar fights, verbal disputes, or sports brawls."""
    if any(_matches_rule_needle(norm_content, k) for k in _ARMED_CLASH_EXPLICIT):
        return True
    if not _matches_rule_needle(norm_content, "enfrentamiento"):
        return False
    has_weapon_cue = any(c in norm_content for c in _WEAPON_TACTICAL_CUES)
    if any(_matches_rule_needle(norm_content, b) for b in _BRAWL_NO_GUNS_TERMS) and not any(
        w in norm_content for w in ("armad", "balaz", "dispar", "detonac", "arma de fuego", "rifle", "pistola", "abatid")
    ):
        return False
    return has_weapon_cue


_SHOOTING_FICTION_EXCLUSIONS = (
    "videojuego",
    "videojuegos",
    "pelicula",
    "peliculas",
    "en el cine",
    "serie de netflix",
    "grand theft auto",
    "gta",
    "call of duty",
    "fortnite",
    "free fire",
    "valorant",
)
_SCHOOL_SHOOTING_TERMS = (
    "amenaza de tiroteo",
    "amenazas de tiroteos",
    "amenazas de tiroteo",
    "tiroteo en escuela",
    "tiroteos en escuelas",
    "tiroteo en secundaria",
    "tiroteo en primaria",
    "tiroteo en preparatoria",
    "balacera en escuela",
    "balacera en secundaria",
    "balacera en plantel",
    "arma en escuela",
    "arma de fuego en escuela",
    "evacuan escuela",
    "amenaza escolar",
    "amenaza en plantel",
    "amenaza en secundaria",
    "amenaza en preparatoria",
    "disparos en escuela",
    "balazos en escuela",
    "sujeto armado en escuela",
    "amenaza de balacera en",
)
_SHOOTING_EMERGENCY_TERMS = (
    "tiroteo",
    "tiroteos",
    "tirador activo",
    "tiroteo activo",
    "amenaza de balacera",
    "amenaza de ataque armado",
    "balacera",
    "balaceras",
    "balazos",
    "a balazos",
    "ataque a balazos",
    "ataque armado",
    "enfrentamiento armado",
    "fuego cruzado",
    "detonaciones de arma",
    "detonaciones de fuego",
    "reportan detonaciones",
    "disparos de arma",
    "reportan disparos",
    "lluvia de balas",
    "rafagas de arma",
    "rafagas de fuego",
    "rafagas de bala",
    "rafagas de balas",
    "rafagas de disparos",
    "persecucion y balacera",
    "persecucion armada",
    "codigo rojo por balacera",
    "masacre",
)


def is_shooting_emergency(norm_content: str) -> tuple[bool, bool]:
    """Detect shooting/gunfire/school-threat emergencies; returns (is_shooting, is_school_shooting)."""
    if not norm_content or any(_matches_rule_needle(norm_content, ex) for ex in _SHOOTING_FICTION_EXCLUSIONS):
        return False, False
    is_school = any(_matches_rule_needle(norm_content, k) for k in _SCHOOL_SHOOTING_TERMS)
    has_armed_clash_gunfire = _matches_rule_needle(norm_content, "enfrentamiento") and _is_armed_clash(norm_content)
    is_shooting = is_school or has_armed_clash_gunfire or any(
        _matches_rule_needle(norm_content, k) for k in _SHOOTING_EMERGENCY_TERMS
    )
    return is_shooting, is_school


_HISTORICAL_RE = re.compile(
    r"\b(?:en|de|del|ano|desde|hacia|siglo)\s+1[5-9]\d\d\b"
    r"(?!\s*(?:herid|lesionad|muert|fallecid|personas|victimas|detenid|pesos|dolares|litros|metros|kilos|dosis|bolsitas|envoltorios|familias|alumnos|casas|elementos|km|mdp|mil))"
)


def _is_historical_ephemeris(norm_content: str) -> bool:
    if _HISTORICAL_RE.search(norm_content):
        return True
    return any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "efemeride",
            "un dia como hoy",
            "provincias internas",
            "obispado",
            "virrey",
            "independencia de mexico",
            "revolucion mexicana",
        )
    )


def _is_holiday_or_light_pr(norm_content: str) -> bool:
    return any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "queridosanta",
            "no descansa en navidad",
            "feliz navidad",
            "operativo guadalupe-reyes",
            "guadalupe-reyes",
            "cafe infinito",
            "feliz ano nuevo",
            "no se baja la guardia ni en diciembre",
        )
    )


def classify_operational_stage(norm_content: str, title: str = "", summary: str = "") -> tuple[str, str, float]:
    """Classify event into operational stage: (key, label, urgency_points)."""
    has_violent_emergency = _is_armed_clash(norm_content) or any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "balacera", "tiroteo", "tiroteos", "ataque armado",
            "detonaciones de arma", "disparos de arma", "fuego cruzado", "terrorismo",
            "artefacto explosivo", "coche bomba", "reclutamiento forzado", "cobro de piso",
            "homicidio", "feminicidio", "pornografia infantil", "caldo de pollo",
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
        k in norm_content for k in ("mujer embarazada", "matrimonio", "fallecid", "homicidio", "balacera", "tiroteo", "enfrentamiento")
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
            "captaron huyendo", "no regreso a dormir", "amenaza de tiroteo", "tiroteo",
            "tiroteos", "ataque armado", "balacera", "enfrentamiento", "fuego cruzado",
            "terrorismo", "artefacto explosivo", "coche bomba", "reclutamiento forzado",
            "denuncian financiera", "en estos momentos", "profugo",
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
    "como proteger",
    "blindar tus datos",
    "guia completa",
    "buenas practicas",
    "mejores practicas",
    "regla 3-2-1",
    "que es el ransomware",
    "que es el phishing",
    "how to protect",
    "how to prevent",
    "best practices",
    "tips to",
    "consejos para",
    "consejos de seguridad",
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


def _strip_media_bylines(norm_text: str) -> str:
    return re.sub(
        r"\b(?:se publico primero en|publicado primero en|noticias de coahuila al instante|por|fuente)?\s*"
        r"(?:coahuila informa|coahuila hoy|coahuila en linea|el coahuilense|el diario de coahuila|"
        r"el heraldo de coahuila|el factor coahuila|el decreto de coahuila|el democrata coahuila|"
        r"el tiempo de coahuila|la prensa de coahuila|telediario coahuila|alerta roja coahuila|"
        r"fotomexcoahuila|noticias de coahuila al instante|super channel 12|multimedios laguna|"
        r"nrt mexico|nrt region sureste)\b",
        " ",
        norm_text,
    )


def has_explicit_coahuila_anchor(title: str, summary: str = "") -> tuple[bool, bool]:
    """Return (has_coahuila_anchor, has_explicit_municipality) in cleaned text (ignoring outlet bylines)."""
    raw = f"{title} {summary}"
    norm_raw = _norm(raw)
    ctx_clean = _strip_media_bylines(norm_raw)
    has_coah_ctx = any(_matches_rule_needle(ctx_clean, c) for c in _COAHUILA_CONTEXT)
    has_unambig = bool(detect_all_explicit_municipalities(ctx_clean, allow_ambiguous=False))
    has_ext = any(_matches_rule_needle(norm_raw, ext) for ext in _EXTERNAL_PLACES)
    has_ambig = bool(detect_all_explicit_municipalities(ctx_clean, allow_ambiguous=True)) and (
        has_coah_ctx or not has_ext
    )
    has_explicit_muni = has_unambig or has_ambig
    return (has_explicit_muni or has_coah_ctx), has_explicit_muni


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
    ctx_clean = _strip_media_bylines(norm_content)
    mentions_coah = (
        any(_matches_rule_needle(ctx_clean, ctx) for ctx in _COAHUILA_CONTEXT)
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

    is_massive_event = _is_armed_clash(norm_content) or any(
        _matches_rule_needle(norm_content, n)
        for n in (
            "tiroteo",
            "tiroteos",
            "amenaza de tiroteo",
            "tiroteos en escuelas",
            "tiroteo en escuela",
            "amenaza escolar",
            "amenaza en plantel",
            "arma en escuela",
            "evacuan escuela",
            "balacera",
            "ataque armado",
            "detonaciones de arma",
            "disparos de arma",
            "fuego cruzado",
            "terrorismo",
            "coche bomba",
            "artefacto explosivo",
            "granada",
            "narcobloqueo",
            "bloqueo armado",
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
            "filtracion de datos",
            "filtracion masiva",
            "filtraciones bases de datos",
            "base de datos",
            "bases de datos",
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
    has_violent_hard_signal = _is_armed_clash(norm_content) or any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "tiroteo", "tiroteos", "balacera", "ataque armado",
            "fuego cruzado", "terrorismo", "artefacto explosivo", "coche bomba",
            "alerta amber", "protocolo alba", "pornografia infantil", "caldo de pollo",
        )
    )
    is_non_crime_civic_or_pr = any(
        _matches_rule_needle(norm_content, k)
        for k in _INSTITUTIONAL_PR_LOW + _INSTITUTIONAL_PR_MED + _CIVIC_NON_CRIME_TERMS + ("caravana paisano", "caravana mexiquense")
    )
    if is_massive_event and (not is_non_crime_civic_or_pr or has_violent_hard_signal):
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


PRIORITY_GUARD_NAMED_TARGETS = (
    "ricardo mejia berdeja",
    "ricardo mejia",
    "mejia berdeja",
    "tigre mejia",
    "tigremejia",
    "el tigre mejia",
    "tania flores",
    "tania flores guerra",
    "tania vanessa flores",
    "antonio flores",
    "antonio flores guerra",
    "tony flores",
    "diputado antonio flores",
    "comandante jaguar",
    "capitan hugo",
    "hugo gutierrez",
    "comandante varela",
    "federico fernandez",
)

PRIORITY_GUARD_COMMANDER_TERMS = (
    "comandante",
    "comandantes",
    "mandos estatales",
    "mando estatal",
    "subcomandante",
)

PRIORITY_GUARD_SOURCES = (
    "ricardo mejia berdeja",
    "coahuila esta con ricardo mejia",
    "tania flores",
)


def matches_top_guard_target(
    title: str,
    summary: str = "",
    source: str = "",
    has_coah_anchor: bool | None = None,
) -> tuple[bool, str, str]:
    """Identify priority guard watch targets (Ricardo Mejía, Tania Flores, Antonio Flores, Comandantes).

    Returns (matched, label, match_kind) where match_kind is 'text_named', 'text_cmd', or 'source'.
    """
    norm_txt = _norm(f"{title} {summary}")
    if _is_historical_ephemeris(norm_txt):
        return False, "", ""
    norm_src = _norm(source)
    if has_coah_anchor is None:
        has_coah_anchor, _ = has_explicit_coahuila_anchor(title, summary)

    is_colombian_mejia = any(
        k in norm_txt
        for k in ("ricardo mejia cano", "fedegan", "de la espriella", "saladejuntas", "petro", "bogota")
    )
    if not is_colombian_mejia and any(_matches_rule_needle(norm_txt, k) for k in ("ricardo mejia", "mejia berdeja", "tigre mejia", "tigremejia")):
        return True, "Objetivo Top: Ricardo Mejía", "text_named"
    if any(_matches_rule_needle(norm_txt, k) for k in ("tania flores", "tania vanessa flores")):
        return True, "Objetivo Top: Tania Flores", "text_named"
    if any(_matches_rule_needle(norm_txt, k) for k in ("antonio flores", "tony flores")):
        return True, "Objetivo Top: Antonio Flores", "text_named"
    if any(_matches_rule_needle(norm_txt, k) for k in ("comandante jaguar", "capitan hugo", "hugo gutierrez", "comandante varela", "federico fernandez")):
        return True, "Objetivo Top: Comandantes / Mandos", "text_named"
    if has_coah_anchor and any(_matches_rule_needle(norm_txt, k) for k in PRIORITY_GUARD_COMMANDER_TERMS):
        return True, "Objetivo Top: Comandantes / Mandos", "text_cmd"
    if norm_src.startswith("facebook") and any(ps in norm_src for ps in PRIORITY_GUARD_SOURCES):
        if "tania flores" in norm_src:
            return True, "Objetivo Top: Tania Flores", "source"
        return True, "Objetivo Top: Ricardo Mejía", "source"
    return False, "", ""


_NON_HUMAN_MISSING_TERMS = (
    "perro",
    "perrito",
    "perrita",
    "gato",
    "gatito",
    "gatita",
    "mascota",
    "cachorro",
    "lomito",
    "dinosaurio",
    "peluche",
    "juguete",
    "muneco",
    "muneca",
    "bicicleta",
    "cartera",
    "celular",
    "llaves",
    "mochila",
)

_CYBER_NON_INCIDENT_EDITORIAL = (
    "weekly update",
    "recap:",
    "in review",
    "rewind",
    "holiday season",
    "best gift",
    "margin calls",
    "proposes ",
    "podcast",
    "retrospective",
    "apologizes for",
    "dos anos despues",
    "two years after",
    "opinion:",
    "how to ",
    "what is ",
    "tutorial",
)

_CYBER_MX_RELEVANCE = (
    "mexico",
    "mexican",
    "coahuila",
    "saltillo",
    "torreon",
    "monclova",
    "piedras negras",
    "telmex",
    "bbva",
    "banorte",
    "banamex",
    "santander",
    "sat ",
    "imss",
    "pemex",
    "cfe",
    "condusef",
    "profeco",
    "unitec",
    "unam",
    "infonavit",
    "mercado libre",
    "seguros atlas",
    "gnp",
    "qualitas",
    "aseguradora mexicana",
    "mercado pago",
    "amidci",
    "cert-mx",
    "policia cibernetica",
    "financiera fraudulenta",
    "montadeudas",
)

_STALE_GUARD_CRIT_PREFIXES = (
    "alerta 100:",
    "alerta crítica:",
    "alerta critica:",
    "impacto crítico",
    "impacto critico",
    "búsqueda activa",
    "busqueda activa",
    "accidente vial",
    "siniestro",
    "aseguramiento contenido",
    "efeméride",
    "efemeride",
    "boletín institucional",
    "boletin institucional",
    "boletín / informe",
    "boletin / informe",
    "fuera de coahuila",
    "ajena a coahuila",
    "sin mención de coahuila",
    "sin mencion de coahuila",
    "objetivo top",
    "explotación activa",
    "explotacion activa",
    "brecha / ransomware",
    "brecha / alerta ciber",
    "brecha corporativa",
    "ransomware / brecha",
    "análisis / resumen ciberseguridad",
    "analisis / resumen ciberseguridad",
    "incendio fatal",
    "incendio / evacuación",
    "incendio / evacuacion",
    "agresión con arma blanca",
    "agresion con arma blanca",
    "afectación colectiva",
    "afectacion colectiva",
    "alcance:",
    "foco:",
    "municipio:",
    "etapa:",
    "hecho individual",
    "tendencia / espectáculos",
    "tendencia / espectaculos",
    "guía / aviso preventivo",
    "guia / aviso preventivo",
    "política / legislativo",
    "politica / legislativo",
    "opinión / pronunciamiento",
    "opinion / pronunciamiento",
    "seguimiento post-hecho",
    "seguimiento político",
    "seguimiento politico",
    "tecnología sin amenaza",
    "tecnologia sin amenaza",
    "ruido / sin riesgo",
    "institucional /",
    "servicio público /",
    "servicio publico /",
    "hecho foráneo",
    "hecho foraneo",
    "panorama nacional",
    "seguimiento federal",
    "alerta / incidente cibernético",
    "alerta / incidente cibernetico",
    "informativo ciberseguridad",
)


def _freshness_adjustment(published: str) -> int:
    """Return a gentle recency tie-breaker (+2 very fresh to -4 stale >5d) from ISO or RFC-2822 timestamp."""
    s = str(published or "").strip()
    if not s:
        return 0
    epoch = _parse_ts_epoch_cached(s)
    if epoch is None:
        try:
            dt = parsedate_to_datetime(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            epoch = dt.timestamp()
        except Exception:
            return 0
    age_h = (datetime.now(timezone.utc).timestamp() - epoch) / 3600.0
    if age_h < 0:
        age_h = 0.0
    if age_h < 6.0:
        return 2
    if age_h < 18.0:
        return 1
    if age_h <= 72.0:
        return 0
    if age_h <= 120.0:
        return -2
    return -4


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
    source: str = "",
    published: str = "",
) -> tuple[int, str, list[str]]:
    """Apply uniform 5-criterion population-impact ceilings and criteria normalization."""
    raw_text = f"{title} {summary}"
    norm_content = _norm(raw_text)
    matched_list = list(matched or [])
    tag_set = set(tags or [])
    is_cyber_mx = "ciberneticas_mx" in tag_set
    is_cyber_intel = (place == "CIBERSEGURIDAD") or ("cyber_intel" in tag_set) or is_cyber_mx
    is_fed_patrol = (place == "NACIONAL") or ("federal_patrol" in tag_set)

    is_routine = is_noise_or_routine(title, summary)
    is_historical_ephem = _is_historical_ephemeris(norm_content)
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

    raw_crit_list = [str(c).strip() for c in (criteria or []) if str(c).strip()]
    crit_list = [
        c for c in raw_crit_list
        if not any(c.lower().startswith(pref) for pref in _STALE_GUARD_CRIT_PREFIXES)
    ]
    is_external, ext_mentions_coah = _detect_external_context(title, summary)
    has_coah_anchor, _ = has_explicit_coahuila_anchor(title, summary)
    is_top_guard, top_guard_label, top_guard_kind = matches_top_guard_target(
        title, summary, source=source, has_coah_anchor=has_coah_anchor
    )
    has_digital_cyber_signal = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "hackeo", "hackeada", "hackeado", "phishing", "ransomware", "data breach",
            "filtracion", "zero-day", "0-day", "malware", "troyano", "infostealer",
            "pornografia infantil", "caldo de pollo", "csam", "financiera fraudulenta",
            "fraude piramidal", "esquema ponzi", "venta de datos", "datos personales",
            "links falsos", "correos falsos", "premios falsos", "extorsion virtual",
            "extorsion digital", "sextorsion", "grooming", "riesgos videojuegos",
            "policia cibernetica", "ciberataque", "ciberincidente", "ciberdelito",
            "envios por indrive", "marketplace", "remote code execution", "rce",
            "supply chain attack", "leaked database", "ddos",
        )
    )
    is_cyber_item = (
        is_cyber_intel
        or has_digital_cyber_signal
        or (any(m in _CYBER_RULE_LABELS for m in matched_list) and not (is_external and not ext_mentions_coah))
    )
    is_political = any(_matches_rule_needle(norm_content, k) for k in _POLITICAL_CONTROVERSY_TERMS)
    has_hard_crime = _is_armed_clash(norm_content) or any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "balacera",
            "balazos",
            "a balazos",
            "tiroteo",
            "tiroteos",
            "ataque armado",
            "detonaciones de arma",
            "disparos de arma",
            "fuego cruzado",
            "terrorismo",
            "coche bomba",
            "artefacto explosivo",
            "reclutamiento forzado",
            "cobro de piso",
            "derecho de piso",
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
            "caldo de pollo",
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
    is_light_holiday = _is_holiday_or_light_pr(norm_content) and not has_hard_crime
    if is_light_holiday:
        is_top_guard = False
    has_violent_or_cyber = _is_armed_clash(norm_content) or any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "homicidio",
            "feminicidio",
            "balacera",
            "tiroteo",
            "tiroteos",
            "ataque armado",
            "fuego cruzado",
            "terrorismo",
            "artefacto explosivo",
            "coche bomba",
            "reclutamiento forzado",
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

    is_pr_balance = (
        any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "consejo estatal de seguridad",
                "sesion ordinaria del consejo",
                "pilar de los buenos resultados",
                "el estado mas seguro",
                "cierra 2026 como",
                "destaca inversion",
                "inversion superior a",
                "desfile navideno",
                "kilometro del juguete",
                "entrega de juguetes",
                "asegura tenerlos todos resueltos",
                "segundo informe",
                "informe de gestion",
                "presentara ante el congreso",
                "rinde informe",
                "vivir en un estado seguro",
                "es un privilegio",
                "es clave para mantener",
                "mucho que informar",
                "coordinacion con fiscalia general",
            )
        )
        or bool(re.search(r"reporta\s+\d+\s+homicidios?\s+en\s+202\d", norm_content))
    )
    is_resolved_missing = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "localizan con vida",
            "localizada con vida",
            "localizado con vida",
            "localizado sin vida",
            "localizada sin vida",
            "localizan sin vida",
            "ya fue localizad",
            "ya aparecio",
            "encontrado sano",
            "encontrada sana",
            "desactivan alerta",
            "desactiva alerta",
        )
    )
    has_official_search = any(
        _matches_rule_needle(norm_content, k)
        for k in ("alerta amber", "protocolo alba", "comision de busqueda")
    )
    has_violent_death_override = any(
        _matches_rule_needle(norm_content, k)
        for k in ("asesinato", "homicidio", "necropsia", "feminicidio", "ejecutado", "hallan sin vida", "localizan sin vida", "hallan cuerpo")
    )
    is_non_human_missing = (
        any(_matches_rule_needle(norm_content, k) for k in _NON_HUMAN_MISSING_TERMS)
        and not has_official_search
        and not has_hard_crime
        and not has_violent_death_override
        and any(
            _matches_rule_needle(norm_content, k)
            for k in ("se perdio", "extravia", "extraviad", "mascota", "perrito", "gatito", "lomito", "se busca", "desaparecid", "buscan a ")
        )
    )
    is_cultural_search_call = any(
        _matches_rule_needle(norm_content, k)
        for k in (
            "memoria historica", "reconstruir la memoria", "documental", "casting",
            "testimonios", "participar en", "vacantes", "buscan talento", "bolsa de trabajo",
            "cronistas", "relatos historicos",
        )
    )
    is_active_missing_coah = (
        not is_resolved_missing
        and not is_non_human_missing
        and not is_cultural_search_call
        and (not is_external or ext_mentions_coah)
        and (place in COAHUILA_MUNICIPALITIES or place == "COAHUILA" or has_coah_anchor)
        and any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "alerta amber",
                "protocolo alba",
                "ficha de busqueda",
                "en busqueda",
                "buscan a ",
                "reportan desaparecid",
                "menor desaparecid",
                "nino desaparecid",
                "nina desaparecid",
                "hombre desaparecido",
                "mujer desaparecida",
                "desaparecido en ",
                "desaparecida en ",
            )
        )
    )
    is_minor_missing = bool(
        not is_non_human_missing
        and (
            any(
                _matches_rule_needle(norm_content, k)
                for k in ("alerta amber", "menor", "nino", "nina", "adolescente", "jovencita")
            )
            or re.search(r"\b([1-9]|1[0-7])\s+anos\b", norm_content)
        )
    )

    is_non_threat_cyber = is_cyber_intel and not is_cyber_mx and (
        any(k in norm_content for k in ("clave catastral", "matricula catastral", "predial"))
        or (
            not has_digital_cyber_signal
            and not any(
                k in norm_content
                for k in (
                    "cve-", "vulnerab", "exploit", "breach", "cyber", "ciber",
                    "estafa", "fraude", "extors", "phishing", "malware",
                    "ransomware", "hack", "worm", "zero-day", "0-day",
                    "spyware", "trojan", "infostealer", "leak", "filtracion",
                )
            )
        )
    )
    is_pol_top_target = (
        any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "ricardo mejia", "mejia berdeja", "tigre mejia", "tigremejia",
                "tania flores", "tania vanessa flores",
                "antonio flores", "tony flores",
            )
        )
        or top_guard_kind == "source"
    )
    is_named_pol_top = is_pol_top_target or any(
        _matches_rule_needle(norm_content, k)
        for k in ("comandante jaguar", "capitan hugo", "comandante varela")
    )
    has_service_contingency = (
        not is_external
        and has_coah_anchor
        and not has_hard_crime
        and any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "dejan sin agua",
                "colonias sin agua",
                "suspension del servicio de agua",
                "sin agua potable",
                "cierre parcial de circulacion",
                "bloqueo vial",
                "cierran carretera",
                "cierre carretero",
            )
        )
    )

    if is_historical_ephem:
        score = min(score, 18)
        scope_norm = "Informativo"
        crit_list = ["Efeméride / Histórico"]
    elif is_non_human_missing:
        score = min(score, 30)
        scope_norm = "Informativo"
        crit_list.insert(0, "Mascota / Objeto extraviado")
    elif is_light_holiday:
        score = min(score, 44)
        scope_norm = "Informativo"
        crit_list = ["Institucional / Temporada"]
    elif is_pr_balance and not is_named_pol_top and not is_active_missing_coah:
        score = min(score, 66 if is_top_guard else 42)
        scope_norm = "Informativo"
        crit_list.insert(0, "Boletín / Informe de Mando" if is_top_guard else "Boletín institucional / Balance")
    elif is_active_missing_coah:
        if is_minor_missing:
            score = max(score, 93)
            scope_norm = "Colectivo"
            crit_list.insert(0, "Búsqueda activa de menor")
        else:
            score = max(score, 87)
            crit_list.insert(0, "Búsqueda activa de persona")
    elif is_routine and not is_top_guard and not is_cyber_mx:
        score = min(score, 19)
        scope_norm = "Informativo"
        crit_list.insert(0, "Ruido / Sin riesgo local")
    elif any(_matches_rule_needle(norm_content, k) for k in _INSTITUTIONAL_PR_LOW) and not has_hard_crime and not is_top_guard and not is_cyber_mx:
        score = min(score, 25)
        scope_norm = "Informativo"
        crit_list.insert(0, "Institucional / Preventivo")
    elif any(_matches_rule_needle(norm_content, k) for k in _INSTITUTIONAL_PR_MED) and not has_hard_crime and not is_top_guard and not is_cyber_mx:
        score = min(score, 41)
        scope_norm = "Informativo"
        crit_list.insert(0, "Institucional / Preventivo")
    elif any(_matches_rule_needle(norm_content, k) for k in ("caravana paisano", "caravana mexiquense")) and not has_hard_crime:
        score = min(score, 40)
        scope_norm = "Informativo"
        crit_list.insert(0, "Tránsito migrante / preventivo")
    elif any(_matches_rule_needle(norm_content, k) for k in _CIVIC_NON_CRIME_TERMS) and not has_service_contingency and not any(
        k in norm_content for k in ("mujer embarazada", "matrimonio", "fallecid", "homicidio", "balacera")
    ):
        score = min(score, 46)
        scope_norm = "Informativo"
        crit_list.insert(0, "Servicio público / Contingencia")
    elif is_preventive and not is_cyber_mx:
        score = min(score, 54)
        scope_norm = "Informativo"
        crit_list.insert(0, "Guía / Aviso preventivo")
    elif is_opinion and not is_top_guard and (
        any(_matches_rule_needle(norm_content, p) for p in ("contra la extorsion, mano firme", "operacion enjambre", "rumbo al 2027", "compra de votos", "cartel inmobiliario", "iniciativa legislativa", "propuesta legislativa"))
    ):
        score = min(score, 39)
        scope_norm = "Informativo"
        crit_list.insert(0, "Política / Legislativo")
    elif is_cyber_intel:
        is_cadastral_non_threat = any(
            k in norm_content for k in ("clave catastral", "matricula catastral", "predial")
        )
        has_any_threat_signal = has_digital_cyber_signal or any(
            k in norm_content
            for k in (
                "cve-", "vulnerab", "exploit", "breach", "cyber", "ciber",
                "estafa", "fraude", "extors", "phishing", "malware",
                "ransomware", "hack", "worm", "zero-day", "0-day",
                "spyware", "trojan", "infostealer", "leak", "filtracion",
            )
        )
        if not is_cyber_mx and (is_cadastral_non_threat or not has_any_threat_signal):
            score = min(score, 22)
            scope_norm = "Informativo"
            crit_list.insert(0, "Tecnología sin amenaza ciber")
        else:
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
                is_csam = any(_matches_rule_needle(norm_content, k) for k in ("pornografia infantil", "caldo de pollo", "explotacion sexual infantil", "csam"))
                is_editorial_cyber = any(_matches_rule_needle(norm_content, k) for k in _CYBER_NON_INCIDENT_EDITORIAL)
                is_coah_cyber_place = (not is_cyber_mx) and (place in COAHUILA_MUNICIPALITIES)
                has_mx_cyber_rel = (
                    is_cyber_mx
                    or is_coah_cyber_place
                    or any(_matches_rule_needle(norm_content, k) for k in _CYBER_MX_RELEVANCE)
                    or any(_matches_rule_needle(norm_content, k) for k in ("alerta fge", "fge alerta", "fiscalia alerta"))
                )
                is_active_worm_zero = any(
                    _matches_rule_needle(norm_content, k)
                    for k in (
                        "self-spreading worm", "actively exploited", "zero-day", "0-day",
                        "cisa kev", "known exploited vulnerabilities", "remote code execution", "rce", "now exploiting",
                        "ransomware gangs now", "ransomware gangs using", "exploited in zero-day",
                        "exploited in the wild", "auth bypass flaw",
                    )
                )
                is_widely_exploited_breach = any(_matches_rule_needle(norm_content, k) for k in ("widely targeted", "active exploitation", "nemesiis")) and any(_matches_rule_needle(norm_content, k) for k in ("data breach", "exploited", "steal customer", "credentials"))
                is_massive_breach = (
                    any(_matches_rule_needle(norm_content, k) for k in ("million", "millones", "1.7m", "passport", "identity data", "payroll", "supply chain attack", "leaked database"))
                    and any(_matches_rule_needle(norm_content, k) for k in ("breach", "filtracion", "exposes", "discloses", "data", "attack"))
                )
                is_mx_cyber_alert = is_cyber_mx or any(_matches_rule_needle(norm_content, k) for k in ("amidci", "policia cibernetica", "cert-mx", "financiera fraudulenta", "montadeudas", "robo de whatsapp", "clonacion de voz", "alerta fge", "fge alerta", "fiscalia alerta"))
                is_ransomware_incident = any(_matches_rule_needle(norm_content, k) for k in ("ransomware", "data breach", "discloses data breach", "warns customers of data breach", "filtracion de datos"))
                cyber_spec = (
                    (1 if any(k in norm_content for k in ("self-spreading", "actively exploited", "active exploitation", "widely targeted", "out-of-band")) else 0)
                    + (1 if any(k in norm_content for k in ("zero-day", "0-day", "rce", "unauthenticated", "cve-")) else 0)
                    + (1 if any(k in norm_content for k in ("microsoft", "exchange", "apple", "chrome", "pan-os", "cisa", "hospital", "government")) else 0)
                    + (1 if place in COAHUILA_MUNICIPALITIES else 0)
                )
                spec_bonus = min(4, max(metrics["tactical_specificity"], cyber_spec))

                if is_editorial_cyber and not is_csam and not (is_coah_cyber_place and has_mx_cyber_rel):
                    score = max(54, min(score, 66))
                    scope_norm = "Informativo"
                    crit_list.insert(0, "Análisis / Resumen Ciberseguridad")
                elif is_csam or (is_coah_cyber_place and (is_mx_cyber_alert or is_ransomware_incident or has_mx_cyber_rel)):
                    score = max(score, 90 + min(5, spec_bonus))
                    crit_list.insert(0, "Ciberincidente Crítico Local")
                elif is_active_worm_zero:
                    score = max(score, 89 + min(5, spec_bonus))
                    crit_list.insert(0, "Explotación Activa / Zero-Day")
                elif is_widely_exploited_breach:
                    score = max(83, min(max(score, 84 + min(2, spec_bonus)), 88))
                    crit_list.insert(0, "Brecha / Explotación Activa")
                elif has_mx_cyber_rel and (is_ransomware_incident or is_massive_breach or "dark web" in norm_content or "filtracion" in norm_content):
                    score = max(84, min(max(score, 85 + min(3, spec_bonus)), 90))
                    crit_list.insert(0, "Brecha / Alerta Ciber MX")
                elif has_mx_cyber_rel and is_mx_cyber_alert:
                    is_generic_tip = any(
                        _matches_rule_needle(norm_content, k)
                        for k in (
                            "recomendaciones", "compra seguro", "no se convierta en una estafa",
                            "ten cuidado", "evitar ser victima", "evita caer", "consejos",
                            "tips de", "como proteger", "como evitar", "en esta navidad",
                            "esta temporada", "buen fin", "dia seguro", "prevencion",
                        )
                    )
                    if is_generic_tip and not any(
                        _matches_rule_needle(norm_content, k)
                        for k in ("filtracion", "ransomware", "zero-day", "0-day", "secuestro de cuenta", "detenido", "denuncia", "victimas")
                    ):
                        score = max(56, min(score, 66))
                        scope_norm = "Informativo"
                        crit_list.insert(0, "Recomendación preventiva Ciber MX")
                    else:
                        score = max(72, min(max(score, 74 + min(4, spec_bonus)), 83))
                        crit_list.insert(0, "Alerta Ciber MX")
                elif is_ransomware_incident or is_massive_breach:
                    score = max(70 + min(3, spec_bonus), min(score, 77))
                    crit_list.insert(0, "Brecha Corporativa Exterior")
                else:
                    floor_c = 66 + min(3, spec_bonus) if scope_norm in ("Masivo", "Colectivo") else 56
                    score = max(floor_c, min(score, 78))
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
    elif is_opinion and not is_top_guard:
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
    elif is_political and not is_top_guard and not (scope_norm in ("Masivo", "Colectivo") and has_hard_crime):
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
        not is_cyber_intel
        and not is_external
        and any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "atropella",
                "atropellan",
                "atropellado",
                "atropellada",
                "atropello",
                "accidente de motocicleta",
                "accidente grave",
                "tras accidente",
                "fatal accidente",
                "en accidente",
                "accidente automovilistico",
                "accidente vial",
                "carambola",
                "encontronazo",
                "prensado",
                "embestido",
                "embiste",
                "pierde el control",
                "volcadura",
                "choca contra",
                "choque",
                "impacto frontal",
                "autobus",
                "contra trailer",
                "ferrocarril",
                "locomotora",
                "vias del tren",
                "el tren",
                "un tren",
                "del tren",
                "por el tren",
                "al tren",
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
        and not any(_matches_rule_needle(norm_content, k) for k in ("velorio", "piden ayuda para el funeral", "acuerdo reparatorio", "capacitacion", "curso de seguridad"))
    )
    if is_traffic_only and has_coah_anchor:
        is_minor_victim = any(_matches_rule_needle(norm_content, k) for k in ("menor de", "nino", "nina", "camino a la escuela", "hija de 9"))
        has_death = any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "muere", "mueren", "muerto", "muertos", "fallece", "fallecio",
                "fallecieron", "fallecida", "fallecido", "fallecidos", "sin vida",
                "pierde la vida", "perdieron la vida", "murio", "deja tres",
                "tres muertos", "cuatro muertos", "cinco muertos", "fatal accidente",
                "fallecido en fatal", "victimas mortales", "victima mortal",
            )
        )
        has_injured = any(_matches_rule_needle(norm_content, k) for k in ("lesionad", "herid", "hospitalizad", "prensado", "carambola", "al hospital"))
        has_flee = any(_matches_rule_needle(norm_content, k) for k in ("fuga", "huyo", "escapa", "intencional", "abuelita"))
        if (metrics["headcount"] >= 3 and has_death) or (metrics["headcount"] >= 10 and has_injured):
            score = max(85, min(score if score >= 85 else 87, 90))
            scope_norm = "Colectivo"
            crit_list.insert(0, "Siniestro masivo (3+ fallecidos / 10+ lesionados)")
        elif (metrics["headcount"] >= 2 and has_death) or is_minor_victim or (has_flee and ("atropell" in norm_content or "abuelita" in norm_content)):
            if metrics["headcount"] >= 2:
                scope_norm = "Múltiple" if metrics["headcount"] == 2 else "Colectivo"
            score = max(75, min(score if score >= 75 else 77, 81))
            crit_list.insert(0, "Siniestro fatal múltiple / menor")
        elif has_death:
            score = max(64, min(score if score >= 64 else 67, 70))
            scope_norm = "Individual"
            crit_list.insert(0, "Siniestro vial fatal")
        elif has_injured:
            score = max(53, min(score if score >= 53 else 57, 61))
            if metrics["headcount"] >= 2 or "carambola" in norm_content:
                scope_norm = "Múltiple"
            else:
                scope_norm = "Individual"
            crit_list.insert(0, "Accidente vial con lesionados")
        else:
            score = max(42, min(score if score >= 42 else 46, 49))
            scope_norm = "Individual"
            crit_list.insert(0, "Accidente vial sin fallecidos")
    else:
        crit_list = [
            c for c in crit_list
            if "siniestro vial" not in c.lower() and "accidente vial" not in c.lower()
        ]

    # Guard 5B: Coahuila fires, explosions, evacuations, bladed-weapon attacks & collective utility/road contingencies
    is_minor_fire_death = False
    if not is_external and has_coah_anchor and not is_opinion and not is_routine and not is_non_human_missing:
        has_explosion = any(_matches_rule_needle(norm_content, k) for k in ("explosion", "estallido", "fuga de gas"))
        has_fire = any(_matches_rule_needle(norm_content, k) for k in ("incendio", "se incendia", "consume incendio", "voraz incendio", "llamas"))
        has_fire_death = any(_matches_rule_needle(norm_content, k) for k in ("muere", "mueren", "fallece", "fallecio", "sin vida", "calcinad", "recien nacido", "personas sin vida"))
        has_fire_evac = any(_matches_rule_needle(norm_content, k) for k in ("evacuan", "desalojan", "dif", "escuela", "hospital", "restaurante", "bombero", "lesionad", "herid", "intoxicad", "rescatan", "rescate", "mujer embarazada"))
        if has_explosion and (has_fire_death or metrics["headcount"] >= 5) and not is_historical_ephem:
            score = max(score, 90 if metrics["headcount"] >= 10 else 88)
            scope_norm = "Masivo"
            crit_list.insert(0, "Explosión / Siniestro Masivo")
        elif has_fire and has_fire_death and not is_historical_ephem:
            is_minor_or_multi_fire = (
                metrics["headcount"] >= 2
                or any(_matches_rule_needle(norm_content, k) for k in ("recien nacido", "bebe", "menor", "nino", "nina"))
            )
            is_minor_fire_death = is_minor_or_multi_fire
            score = max(score, 86 if is_minor_or_multi_fire else 82)
            if scope_norm == "Informativo":
                scope_norm = "Colectivo" if is_minor_or_multi_fire else "Individual"
            crit_list.insert(0, "Incendio fatal local")
        elif has_fire and has_fire_evac and not is_historical_ephem:
            has_evac_or_public = any(_matches_rule_needle(norm_content, k) for k in ("evacuan", "desalojan", "dif", "escuela", "hospital", "restaurante"))
            has_vulnerable_rescue = "rescatan" in norm_content and any(k in norm_content for k in ("embarazada", "menor", "menores", "nino", "nina", "bebe"))
            score = max(score, 80 if has_vulnerable_rescue else (72 if has_evac_or_public else 68))
            if has_vulnerable_rescue or any(_matches_rule_needle(norm_content, k) for k in ("evacuan", "desalojan")):
                scope_norm = "Colectivo"
            elif scope_norm == "Informativo":
                scope_norm = "Individual"
            crit_list.insert(0, "Incendio con rescate de vulnerables" if has_vulnerable_rescue else "Incendio / Evacuación local")

        has_armed_robbery = (
            any(_matches_rule_needle(norm_content, k) for k in ("sujetos armados", "a mano armada", "hombres armados", "comando armado"))
            and "asalt" in norm_content
        )
        has_blade_robbery = (
            any(_matches_rule_needle(norm_content, k) for k in ("cuchillo", "machete", "punal", "navaja", "arma blanca"))
            and "asalt" in norm_content
        )
        if has_armed_robbery:
            score = max(score, 84)
            scope_norm = "Colectivo"
            crit_list.insert(0, "Asalto a mano armada")
        elif has_blade_robbery:
            score = max(score, 76)
            if scope_norm in ("Informativo", "Individual"):
                scope_norm = "Múltiple"
            crit_list.insert(0, "Asalto con arma blanca")

        has_blade_attack = any(_matches_rule_needle(norm_content, k) for k in ("machetazo", "machetazos", "atacan a machetazos", "apunalad", "navajead", "arma blanca"))
        if has_blade_attack:
            is_minor_blade = bool(
                any(_matches_rule_needle(norm_content, k) for k in ("menor", "nino", "nina", "adolescente"))
                or re.search(r"\b([1-9]|1[0-7])\s+anos\b", norm_content)
            )
            score = max(score, 80 if is_minor_blade else 74)
            if scope_norm == "Informativo":
                scope_norm = "Múltiple" if (is_minor_blade or "rina" in norm_content) else "Individual"
            crit_list.insert(0, "Agresión con arma blanca")

        if has_service_contingency:
            score = max(55, min(score if score >= 55 else 59, 66))
            scope_norm = "Colectivo"
            crit_list.insert(0, "Afectación colectiva / Servicios")

    # Guard 6: Contained fuel tanker recovery without clash, explosion, or 3+ detainees
    is_contained_huachicol = (
        any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "pipa de huachicol",
                "pipa con combustible",
                "pipa de diesel",
                "pipa de gasolina",
                "huachicol",
                "combustible robado",
                "combustible de dudosa procedencia",
                "hidrocarburo ilicito",
            )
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
    is_urgent_missing_life = (
        not is_non_human_missing
        and not is_resolved_missing
        and any(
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
    )
    is_active_kidnap = (
        any(_matches_rule_needle(norm_content, k) for k in ("secuestro", "privacion de la libertad", "levanton"))
        and not is_political
        and not is_opinion
    )
    is_police_chief_misconduct = (
        any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "exdirector de policia", "exdirector de la policia", "director de la policia",
                "director de policia", "exmando policiaco", "exmando policial",
                "mando policial", "director de seguridad",
            )
        )
        and any(
            _matches_rule_needle(norm_content, k)
            for k in ("violacion", "abuso sexual", "detienen", "destituyen", "imputan", "vinculan", "prision", "acoso")
        )
    )
    if is_police_chief_misconduct and has_coah_anchor:
        score = max(score, 84)
        scope_norm = "Colectivo"
        if "Conducta grave de mando policial" not in crit_list:
            crit_list.insert(0, "Conducta grave de mando policial")
    if is_urgent_missing_life and not is_external:
        score = max(score, 90 if "captaron huyendo" in norm_content else 88)
    if scope_norm == "Individual" and not (is_urgent_missing_life or is_active_kidnap or is_top_guard or is_minor_fire_death or is_police_chief_misconduct):
        score = min(score, 82)
        if not any("individual" in c.lower() for c in crit_list):
            crit_list.append("Hecho individual (tope Alto)")

    # Guard 8: Immutable High-Impact Floor (requires Coahuila territorial anchor OR Cybersecurity)
    if (
        not is_routine
        and not is_historical_ephem
        and not is_non_human_missing
        and not is_light_holiday
        and not is_non_threat_cyber
        and not (is_pr_balance and not is_named_pol_top and not is_active_missing_coah)
    ):
        has_active_incident_verb = any(
            _matches_rule_needle(norm_content, v)
            for v in (
                "reportan", "registra", "evacuan", "detienen", "capturan", "buscan",
                "activan", "denuncian", "ocurrio", "sujetos armados", "disparos",
                "heridos", "sin vida", "amenaza", "aseguran", "cateo", "atacan",
                "ataque", "detonaciones", "victimas", "afectados", "filtran",
            )
        )
        allow_coah_override = has_coah_anchor and (
            not is_opinion or place in COAHUILA_MUNICIPALITIES or has_active_incident_verb
        )
        if allow_coah_override:
            if any(
                _matches_rule_needle(norm_content, k)
                for k in (
                    "tiroteo", "tiroteos", "amenaza de tiroteo", "tiroteo en escuela",
                    "tiroteos en escuelas", "arma en escuela", "evacuan escuela",
                    "amenaza escolar", "amenaza en plantel",
                )
            ):
                score = max(score, 93)
                scope_norm = "Masivo"
                crit_list.insert(0, "Alerta Crítica: Tiroteo / Escuela")
            elif _is_armed_clash(norm_content):
                score = max(score, 91)
                scope_norm = "Masivo"
                crit_list.insert(0, "Alerta Crítica: Evento Armado")
            elif any(
                _matches_rule_needle(norm_content, k)
                for k in (
                    "alerta amber", "protocolo alba", "menor desaparecid",
                    "menores desaparecid", "jovencita desaparece",
                    "pornografia infantil", "caldo de pollo", "explotacion sexual infantil", "csam",
                )
            ):
                score = max(score, 91)
                if scope_norm in ("Informativo", "Individual", "Múltiple"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Alerta Crítica: Menor en Riesgo")
            elif any(
                _matches_rule_needle(norm_content, k)
                for k in (
                    "secuestro", "privacion de la libertad", "levanton",
                    "reclutamiento forzado", "cobro de piso", "derecho de piso",
                    "tropa del infierno", "35 coahuila", "material explosivo",
                    "material de riesgo", "material peligroso",
                    "derrame quimico", "fuga quimica", "financiera fraudulenta",
                    "financieras fraudulentas", "filtracion de bases de datos",
                    "filtracion de datos", "filtracion masiva",
                    "filtraciones bases de datos", "venta de datos personales",
                    "base de datos filtrada", "bases de datos filtradas",
                    "data breach", "leaked database", "supply chain attack",
                )
            ):
                score = max(score, 89)
                if scope_norm in ("Informativo", "Individual"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Impacto Crítico Protegido")
            elif (
                not is_opinion
                and not is_preventive
                and any(
                    _matches_rule_needle(norm_content, k)
                    for k in (
                        "homicidio", "feminicidio", "ejecutado", "asesinado", "asesinan",
                        "cuerpo sin vida", "a hombre sin vida", "a mujer sin vida",
                        "localizan sin vida", "localizado sin vida", "sin vida en",
                        "restos humanos", "osamenta", "fosa clandestina",
                        "venta de armas", "arsenal", "ransomware", "hackeo",
                        "cuenta hackeada", "fraude piramidal", "esquema ponzi",
                        "extorsion virtual", "extorsion telefonica",
                        "zero-day", "0-day", "remote code execution", "rce", "backdoor", "infostealer", "ddos",
                    )
                )
            ):
                score = max(score, 78)
        elif is_cyber_item and not is_opinion and not is_preventive:
            is_csam_c = any(
                _matches_rule_needle(norm_content, k)
                for k in ("pornografia infantil", "caldo de pollo", "explotacion sexual infantil", "csam")
            )
            is_editorial_c = any(_matches_rule_needle(norm_content, k) for k in _CYBER_NON_INCIDENT_EDITORIAL)
            is_coah_c = (not is_cyber_mx) and (place in COAHUILA_MUNICIPALITIES)
            has_mx_c = is_cyber_mx or is_coah_c or any(_matches_rule_needle(norm_content, k) for k in _CYBER_MX_RELEVANCE)
            is_active_zero_c = any(
                _matches_rule_needle(norm_content, k)
                for k in (
                    "self-spreading worm", "actively exploited", "zero-day", "0-day",
                    "cisa kev", "known exploited vulnerabilities", "remote code execution", "rce", "now exploiting",
                    "ransomware gangs now", "ransomware gangs using", "exploited in zero-day",
                    "exploited in the wild", "auth bypass flaw",
                )
            )
            is_widely_c = any(_matches_rule_needle(norm_content, k) for k in ("widely targeted", "active exploitation", "nemesiis")) and any(_matches_rule_needle(norm_content, k) for k in ("data breach", "exploited", "steal customer", "credentials"))
            is_massive_c = any(
                _matches_rule_needle(norm_content, k)
                for k in (
                    "million", "millones", "1.7m", "passport", "identity data", "payroll",
                    "supply chain attack", "leaked database", "financiera fraudulenta",
                    "montadeudas", "desaparece financiera", "fraude a maestros", "con sus ahorros",
                )
            )
            is_breach_c = any(
                _matches_rule_needle(norm_content, k)
                for k in ("data breach", "filtracion de bases de datos", "filtracion de datos", "filtracion masiva", "venta de datos personales")
            ) or (
                any(_matches_rule_needle(norm_content, k) for k in ("bases de datos", "base de datos", "servers", "enterprise", "critical", "hospital", "government"))
                and ("ransomware" in norm_content or "data breach" in norm_content)
            )
            cyber_spec_c = (
                (1 if any(k in norm_content for k in ("self-spreading", "actively exploited", "active exploitation", "widely targeted", "out-of-band")) else 0)
                + (1 if any(k in norm_content for k in ("zero-day", "0-day", "rce", "unauthenticated", "cve-")) else 0)
                + (1 if any(k in norm_content for k in ("microsoft", "exchange", "apple", "chrome", "pan-os", "cisa", "hospital", "government")) else 0)
                + (1 if place in COAHUILA_MUNICIPALITIES else 0)
            )
            c_bonus = min(4, max(metrics["tactical_specificity"], cyber_spec_c))
            if is_editorial_c and not is_csam_c and not (is_coah_c and has_mx_c):
                score = max(54, min(score, 66))
                scope_norm = "Informativo"
                crit_list.insert(0, "Análisis / Resumen Ciberseguridad")
            elif is_csam_c or (is_coah_c and (has_mx_c or is_breach_c)):
                score = max(score, 90 + min(5, c_bonus))
                if scope_norm in ("Informativo", "Individual", "Múltiple"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Ciberincidente Crítico Local" if is_coah_c else "Alerta Crítica: Menor en Riesgo")
            elif is_active_zero_c:
                score = max(score, 89 + min(5, c_bonus))
                if scope_norm in ("Informativo", "Individual"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Explotación Activa / Zero-Day")
            elif is_widely_c:
                score = max(83, min(max(score, 84 + min(2, c_bonus)), 88))
                if scope_norm in ("Informativo", "Individual"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Brecha / Explotación Activa")
            elif has_mx_c and (is_massive_c or is_breach_c or "dark web" in norm_content or "filtracion" in norm_content):
                score = max(84, min(max(score, 85 + min(3, c_bonus)), 90))
                if scope_norm in ("Informativo", "Individual"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Brecha / Alerta Ciber MX")
            elif is_breach_c or is_massive_c or "ransomware" in norm_content:
                score = max(70 + min(3, c_bonus), min(score, 77))
                if scope_norm in ("Informativo", "Individual"):
                    scope_norm = "Colectivo"
                crit_list.insert(0, "Brecha Corporativa Exterior")
            elif any(
                _matches_rule_needle(norm_content, k)
                for k in ("hackeo", "cuenta hackeada", "fraude piramidal", "esquema ponzi", "extorsion virtual", "backdoor", "infostealer", "ddos")
            ):
                score = max(68 + min(4, c_bonus), min(score, 80))

    # Guard 8A: Stratified Top Guard Priority Actors (85-96; separate PR/informes of commandos to 62-68)
    is_mando_pr_only = False
    if is_top_guard:
        norm_title = _norm(title)
        has_crisis_or_penal = has_hard_crime or any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "causa penal", "penal femenil", "proceso penal", "tortura", "cateo",
                "detencion", "detienen", "abuso", "fosas", "amenaza", "investigacion",
                "fiscalia", "orden de aprehension", "extorsion", "armas", "droga",
                "capturan", "vinculan a proceso",
            )
        )
        # Note: in headlines like "Fiscalía General..." don't count generic "fiscalia" as crisis if it's an annual report/PR
        is_mando_pr_phrase = is_pr_balance or any(
            _matches_rule_needle(norm_content, k)
            for k in _INSTITUTIONAL_PR_LOW + _INSTITUTIONAL_PR_MED
        )
        has_real_crisis = has_hard_crime or any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "causa penal", "penal femenil", "proceso penal", "tortura",
                "detencion", "detienen", "abuso", "fosas", "amenaza",
                "orden de aprehension", "extorsion", "armas", "droga", "capturan",
                "dan de baja", "mordidas", "vinculan a proceso",
            )
        )
        is_pol_dispute_only = any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "pide auditoria", "expo coahuila", "rodeo de manolo", "regreso a medias",
                "ausente", "columna", "opinion", "carta abierta", "invitacion",
                "que bonita foto", "confio plenamente", "bendiciones", "siempre contigo",
                "feliz cumpleanos", "orgullosamente", "pronto estaras libre",
            )
        )
        if not is_pol_top_target and is_mando_pr_phrase and not has_real_crisis:
            is_mando_pr_only = True
            score = max(62, min(score if score >= 62 else 65, 68))
            scope_norm = "Informativo"
            crit_list.insert(0, "Boletín / Informe de Mando")
        elif top_guard_kind == "text_cmd" and not has_real_crisis:
            is_mando_pr_only = True
            score = max(55, min(score, 66))
            scope_norm = "Informativo"
            crit_list.insert(0, "Mención operativa sin crisis")
        elif is_pol_top_target and is_pol_dispute_only and not has_real_crisis:
            score = max(68, min(score if score >= 68 else 74, 78))
            scope_norm = "Colectivo"
            crit_list.insert(0, "Seguimiento Político Top Guardia")
            if top_guard_label and top_guard_label not in crit_list:
                crit_list.insert(0, top_guard_label)
        elif is_pol_top_target and is_mando_pr_phrase and not has_real_crisis:
            score = max(64, min(score if score >= 64 else 70, 74))
            scope_norm = "Informativo"
            crit_list.insert(0, "Declaración / Seguimiento Top Guardia")
            if top_guard_label and top_guard_label not in crit_list:
                crit_list.insert(0, top_guard_label)
        else:
            has_security_context = has_crisis_or_penal or any(
                _matches_rule_needle(norm_content, k)
                for k in ("seguridad", "policia", "denuncia", "corrupcion", "operativo")
            )
            in_headline = any(_matches_rule_needle(norm_title, k) for k in PRIORITY_GUARD_NAMED_TARGETS) or (
                has_coah_anchor and any(_matches_rule_needle(norm_title, k) for k in PRIORITY_GUARD_COMMANDER_TERMS)
            )
            if top_guard_kind == "source" and not has_crisis_or_penal:
                score = 70 + (2 if has_security_context else 0) + (1 if len(title.strip()) > 28 else 0)
            elif in_headline and has_real_crisis:
                score = (
                    90
                    + (1 if place in COAHUILA_MUNICIPALITIES else 0)
                    + (2 if has_hard_crime else 0)
                    + (1 if len(title.strip()) > 30 else 0)
                )
            elif is_pol_top_target:
                score = (
                    84
                    + (1 if in_headline else 0)
                    + (1 if place in COAHUILA_MUNICIPALITIES else 0)
                    + (2 if has_real_crisis else 0)
                )
            else:
                score = (
                    84
                    + (1 if in_headline else 0)
                    + (1 if place in COAHUILA_MUNICIPALITIES else 0)
                    + (2 if has_real_crisis else 0)
                )
            score = min(94, max(70, score))
            if scope_norm in ("Informativo", "Individual"):
                scope_norm = "Colectivo"
            if top_guard_label and top_guard_label not in crit_list:
                crit_list.insert(0, top_guard_label)
            if "Objetivo Top Guardia" not in crit_list:
                crit_list.insert(0, "Objetivo Top Guardia")

    # Guard 8B: Stub headlines, job postings, Coahuila Narcomanta, Official Local Alerts & Non-threat App Features
    is_stub_or_job = bool(
        re.match(r"^publicaci[oó]n detectada\s*[·\-:]", (title or "").strip(), flags=re.I)
        or any(
            k in norm_content
            for k in (
                "busqueda de empleo", "estamos contratando", "solicita promotor",
                "solicita: promotor", "vacante disponible", "vacantes disponibles",
                "sueldo base", "prestaciones de ley", "unete a nuestro equipo",
                "postulate", "promotor sr", "promotor de ventas",
            )
        )
    )
    is_app_feature_news = any(
        k in norm_content
        for k in ("whatsapp plus", "llega en pruebas", "calidad original", "nueva funcion", "novedades de whatsapp", "modo oscuro en whatsapp")
    ) and not any(
        k in norm_content
        for k in ("estafa", "fraude", "hack", "phishing", "malware", "virus", "suplant", "robo", "alerta", "breach", "cve-", "ransomware")
    )
    if is_stub_or_job:
        score = min(score, 16)
        scope_norm = "Informativo"
        crit_list = ["Vacante / Titular genérico"]
    elif is_app_feature_news:
        score = min(score, 24)
        scope_norm = "Informativo"
        crit_list = ["Noticia tech sin amenaza"]
    elif any(k in norm_content for k in ("narcomanta", "narcomantas")) and (
        has_coah_anchor or any(k in norm_content for k in ("manolo jimenez", "federico fernandez", "coahuila"))
    ):
        score = max(score, 85)
        scope_norm = "Masivo"
        if "Alerta: Narcomanta Coahuila" not in crit_list:
            crit_list.insert(0, "Alerta: Narcomanta Coahuila")
    elif (
        place in COAHUILA_MUNICIPALITIES or has_coah_anchor or ("coahuila" in tag_set)
    ) and any(
        k in norm_content for k in ("fiscalia alerta", "ssp alerta", "policia cibernetica alerta", "alertan por fraude", "alerta fge", "fge alerta", "fge coahuila alerta")
    ) and any(k in norm_content for k in ("extorsion", "extorsiones", "fraude", "fraudes", "llamadas telefonicas", "multas de transito", "rentas de cabanas", "cabanas")):
        score = max(score, 82)
        if scope_norm in ("Informativo", "Individual"):
            scope_norm = "Colectivo"
        if "Alerta Oficial Local: Extorsión/Fraude" not in crit_list:
            crit_list.insert(0, "Alerta Oficial Local: Extorsión/Fraude")
    elif (place in COAHUILA_MUNICIPALITIES or has_coah_anchor) and any(
        k in norm_content for k in ("venta por facebook", "marketplace", "compra venta en facebook", "compra en facebook")
    ) and any(
        k in norm_content for k in ("pierde su vehiculo", "estafa", "estafan", "fraude", "robo", "despojan", "asaltan")
    ):
        score = max(score, 72)
        if scope_norm in ("Informativo", "Individual"):
            scope_norm = "Múltiple"
        if "Fraude / Robo por plataforma" not in crit_list:
            crit_list.insert(0, "Fraude / Robo por plataforma")
    elif (place in COAHUILA_MUNICIPALITIES or has_coah_anchor) and any(
        k in norm_content for k in ("abuso de menores", "abuso contra menor", "abuso sexual infantil", "presunto abuso de menores")
    ):
        score = max(score, 76)
        if scope_norm in ("Informativo", "Individual"):
            scope_norm = "Colectivo"
        if "Presunto abuso de menores" not in crit_list:
            crit_list.insert(0, "Presunto abuso de menores")
    elif ("fge entrega" in norm_content or "fge coahuila" in norm_content) and "abuso" in norm_content and any(k in norm_content for k in ("menor", "menores", "nino", "nina")):
        score = max(score, 80)
        scope_norm = "Colectivo"
        if "Extradición / Abuso de menores (FGE)" not in crit_list:
            crit_list.insert(0, "Extradición / Abuso de menores (FGE)")

    # Guard 9: Strict Coahuila Territorial Gate (non-cyber MUST mention Coahuila or a Coahuila municipality/anchor)
    if not is_cyber_item and not has_coah_anchor and not is_top_guard:
        if is_external or "#mundo" in norm_content or "#internacional" in norm_content:
            score = min(score, 18)
            scope_norm = "Informativo"
            crit_list = [
                c for c in crit_list
                if "alerta crítica" not in c.lower() and "impacto crítico" not in c.lower() and "alcance:" not in c.lower()
            ]
            crit_list.insert(0, "Ajena a Coahuila")
        else:
            score = min(score, 24)
            scope_norm = "Informativo"
            crit_list = [
                c for c in crit_list
                if "alerta crítica" not in c.lower() and "impacto crítico" not in c.lower() and "alcance:" not in c.lower()
            ]
            crit_list.insert(0, "Sin mención de Coahuila / Municipio")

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

    if is_pr_balance and not is_named_pol_top and not is_active_missing_coah and not is_mando_pr_only:
        score = min(score, 66 if is_top_guard else 42)
        scope_norm = "Informativo"

    if is_non_human_missing:
        score = min(score, 30)
        scope_norm = "Informativo"

    # Freshness tie-breaker (25-95 range, preserving protected floors and Guard 8A ceiling 96)
    fresh_adj = _freshness_adjustment(published)
    if fresh_adj and 25 <= score <= 95:
        protected_floor = 0
        if is_active_missing_coah:
            protected_floor = 93 if is_minor_missing else 87
        elif is_cyber_item and any(c.startswith(("Ciberincidente Crítico Local", "Explotación Activa")) for c in crit_list):
            protected_floor = 89
        elif is_top_guard and not is_mando_pr_only:
            protected_floor = 85
        cap_fresh = 96 if is_top_guard else 97
        score = max(protected_floor, min(cap_fresh, score + fresh_adj))

    # Guard 10 (Immutable Lock): Shootings / gunfire / school shooting threats in Coahuila stay at 100
    is_shoot_emg, is_school_shoot = is_shooting_emergency(norm_content)
    ext_title_only, ext_title_coah = _detect_external_context(title, "")
    shooting_coah_locked = (
        is_shoot_emg
        and not is_historical_ephem
        and not is_non_human_missing
        and not is_light_holiday
        and not (is_opinion and not is_school_shoot)
        and not (is_external and not ext_mentions_coah)
        and not (ext_title_only and not ext_title_coah)
        and (
            has_coah_anchor
            or place in COAHUILA_MUNICIPALITIES
            or (is_school_shoot and "coahuila_native" in tag_set and not is_external)
        )
    )
    if shooting_coah_locked:
        score = 100
        scope_norm = "Masivo"
        crit_list = [
            c for c in crit_list
            if "ajena a coahuila" not in c.lower()
            and "sin mención de coahuila" not in c.lower()
            and "alcance:" not in c.lower()
            and "alerta 100:" not in c.lower()
        ]
        crit_list.insert(
            0,
            "ALERTA 100: Tiroteo / Escuela"
            if is_school_shoot
            else "ALERTA 100: Tiroteo / Armado",
        )
        crit_list.insert(1, "Alcance: Masivo")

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
    tags: list[str] | tuple[str, ...] | None = None,
    source: str = "",
    published: str = "",
) -> tuple[int, str, list[str]]:
    """Fuse AI + v6 deterministic signals with fine tactical tie-breaking and strict calibration."""
    norm_content = _norm(f"{title} {summary}")
    metrics = extract_victim_and_evidence_metrics(norm_content)

    if ai_score is None:
        base = det_score
    else:
        base = int(round(0.42 * float(ai_score) + 0.58 * float(det_score)))
        if det_score >= 85:
            base = max(base, det_score)
        elif det_score >= 72:
            base = max(base, det_score - 1)
        elif det_score >= 76 and ai_score < det_score - 6:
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
        tags=tags,
        source=source,
        published=published,
    )


def score_item(item, cfg) -> int:
    """Compute a calibrated 5-criterion 0-100 impact score and populate axis, place, scope, criteria, matched, and reason."""
    title = getattr(item, "title", "") or ""
    summary = getattr(item, "summary", "") or ""
    raw_content = f"{title} {summary}"
    norm_content = _norm(raw_content)

    matched: list[str] = []
    matched_weights: list[int] = []
    matched_in_title = False
    norm_title = _norm(title)
    axis_scores = {"Estatal": 0.0, "Federal": 0.0, "Ciberseguridad": 0.0}

    for label, axis, weight, needles in PATROL_RULES:
        if label == "Enfrentamientos / Balaceras":
            if not _is_armed_clash(norm_content):
                continue
        if any(_matches_rule_needle(norm_content, n) for n in needles):
            matched.append(label)
            matched_weights.append(weight)
            axis_scores[axis] += weight
            if any(_matches_rule_needle(norm_title, n) for n in needles) and weight == max(matched_weights):
                matched_in_title = True

    matched_weights.sort(reverse=True)
    if matched_weights:
        c1_topic = matched_weights[0] * 0.88
        if len(matched_weights) > 1:
            c1_topic += matched_weights[1] * 0.24
        if len(matched_weights) > 2:
            c1_topic += matched_weights[2] * 0.12
        c1_topic = min(40.0, c1_topic)
        if matched_in_title:
            c1_topic = min(42.0, c1_topic + 3.0)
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

    item_tags = set(getattr(item, "tags", None) or [])
    is_cyber_mx = "ciberneticas_mx" in item_tags
    is_cyber_filter_only = "cyber_filter_only" in item_tags
    if is_cyber_mx and is_cyber_filter_only:
        has_non_cyber_excl = any(k in norm_content for k in _CYBER_MX_NON_CYBER_EXCLUDE)
        has_hard_cyber_ovr = any(k in norm_content for k in _CYBER_MX_HARD_OVERRIDE)
        has_cyber_kw = any(k in norm_content for k in _CYBER_FILTER_KEYWORDS)
        has_cyber_rule = any(m in _CYBER_RULE_LABELS for m in matched)
        if (has_non_cyber_excl and not has_hard_cyber_ovr) or (not has_cyber_kw and not has_cyber_rule):
            item.axis = "Cibernéticas MX"
            item.matched = []
            item.scope = "Informativo"
            item.criteria = ["Sin foco cibernético"]
            item.ai_reason = f"Nota estatal sin temática cibernética ({place})"
            item.breakdown = build_calibrated_breakdown(0, "Informativo", title, summary, place, [])
            return 0

    is_external, ext_mentions_coah = _detect_external_context(title, summary)
    has_coah_anchor, _ = has_explicit_coahuila_anchor(title, summary)
    is_top_guard, top_guard_label, top_guard_kind = matches_top_guard_target(
        title, summary, source=getattr(item, "source", "") or "", has_coah_anchor=has_coah_anchor
    )
    is_cyber_item = (
        place == "CIBERSEGURIDAD"
        or "cyber_intel" in (item.tags or [])
        or is_cyber_mx
        or any(m in _CYBER_RULE_LABELS for m in matched)
    )
    if is_cyber_mx:
        c4_territory = 4.0
        criteria.append(f"Cibernética MX: {place.title()}")
    elif place in PRIORITY_HUBS and has_coah_anchor:
        c4_territory = 11.0
        criteria.append(f"Foco: {place.title()}")
    elif place in COAHUILA_MUNICIPALITIES and has_coah_anchor:
        c4_territory = 9.0
        criteria.append(f"Municipio: {place.title()}")
    elif not is_cyber_item and not has_coah_anchor and not is_top_guard:
        c4_territory = -22.0 if is_external else -14.0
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
    if global_hit and not has_explicit_coah and not is_cyber_mx:
        raw_score -= 32.0

    for k in _DENY_TERMS:
        if _matches_rule_needle(norm_content, k):
            raw_score -= 35.0
    for k in f.get("deny", []):
        if _matches_rule_needle(norm_content, _norm(k)):
            raw_score -= 20.0

    best_axis = max(axis_scores, key=lambda a: axis_scores[a])
    if is_cyber_mx:
        item.axis = "Cibernéticas MX"
    elif axis_scores[best_axis] > 0:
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
        has_heavy_threat = has_hazmat or _is_armed_clash(norm_content) or any(
            _matches_rule_needle(norm_content, k)
            for k in ("balacera", "arma", "metanfetamina", "fentanilo", "cristal")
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
        source=getattr(item, "source", "") or "",
        published=getattr(item, "published", "") or "",
    )
    if is_cyber_mx:
        is_prev_tip = "Recomendación preventiva Ciber MX" in final_criteria
        has_crit_mx = any(
            _matches_rule_needle(norm_content, k)
            for k in (
                "pornografia infantil", "csam", "caldo de pollo",
                "filtracion masiva", "filtracion de bases de datos",
                "ransomware", "zero-day", "0-day",
                "financiera fraudulenta", "montadeudas", "secuestro virtual",
            )
        )
        has_cyber_rule = any(m in _CYBER_RULE_LABELS for m in item.matched)
        if not is_prev_tip and has_crit_mx and has_cyber_rule:
            final_score = max(final_score, 86)
        elif has_cyber_rule and not is_prev_tip:
            final_score = max(final_score, 68)
        elif is_prev_tip:
            final_score = max(56, min(final_score, 66))
        else:
            final_score = max(min(final_score, 62), 38)
        item.axis = "Cibernéticas MX"
        item.place = place

    item.scope = final_scope
    item.criteria = final_criteria

    if is_external and not ext_mentions_coah and place not in ("CIBERSEGURIDAD", "NACIONAL") and not is_cyber_mx:
        place = "COAHUILA"
        item.place = place

    if not getattr(item, "ai_evaluated", False):
        if is_cyber_mx:
            if matched:
                top = ", ".join(matched[:2])
                item.ai_reason = f"Alerta cibernética ({place}): {top}"[:130]
            else:
                item.ai_reason = f"Alerta preventiva/cibernética · {place}"[:130]
        elif matched:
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
            "denuncian financiera", "en estos momentos", "profugo", "ransomware",
            "zero-day", "0-day", "cisa", "machete", "cuchillo", "sujetos armados",
            "alerta fge", "narcomanta", "rescatan", "incendio",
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
    "sabinas", "ramos", "arizpe", "parras", "frontera", "allende", "muzquiz",
    "policia", "elementos", "noticias", "reporte", "nota", "local", "ultimahora",
    "urgente", "municipio", "estado", "ciudad", "publica", "seguridad",
    "autoridades", "presunto", "presunta", "presuntos", "sujeto", "sujetos",
    "personas", "persona", "hombre", "mujer", "hechos", "ocurrio", "registro",
    "informo", "revelan", "video", "ultimos", "momentos", "dejando", "deja",
    "alerta", "aviso", "vivo", "minutos", "horas", "ayer", "hoy", "tarde", "noche",
})

_LEET_MAP = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

_CORROBORATION_SYNONYMS = {
    "volcadura": "vuelca", "volco": "vuelca", "volcaron": "vuelca", "vuelca": "vuelca",
    "trailer": "vehiculo_pesado", "trailers": "vehiculo_pesado", "tractocamion": "vehiculo_pesado", "pipa": "vehiculo_pesado",
    "explosivo": "explosivo", "explosivos": "explosivo", "dinamita": "explosivo",
    "balacera": "disparos", "balaceras": "disparos", "balazos": "disparos", "disparos": "disparos",
    "detonaciones": "disparos", "tiroteo": "disparos", "tiroteos": "disparos",
    "enfrentamiento": "disparos", "enfrentamientos": "disparos", "baleado": "disparos", "balean": "disparos",
    "asesinan": "homicidio", "asesinado": "homicidio", "asesinada": "homicidio", "asesinato": "homicidio",
    "homicidio": "homicidio", "homicidios": "homicidio", "feminicidio": "homicidio",
    "ejecutado": "homicidio", "ejecutada": "homicidio", "ejecucion": "homicidio", "ultiman": "homicidio",
    "desaparecido": "desaparecido", "desaparecida": "desaparecido", "desaparecidos": "desaparecido",
    "desaparece": "desaparecido", "desaparicion": "desaparecido", "extravio": "desaparecido", "localizada": "desaparecido",
    "detienen": "detenido", "detenido": "detenido", "detenida": "detenido", "detenidos": "detenido",
    "detencion": "detenido", "capturan": "detenido", "capturado": "detenido", "arrestan": "detenido", "aprehenden": "detenido",
    "asalto": "robo_asalto", "asaltan": "robo_asalto", "asaltado": "robo_asalto", "atraco": "robo_asalto",
    "robo": "robo_asalto", "roban": "robo_asalto", "despojo": "robo_asalto",
    "choque": "choque", "choca": "choque", "chocan": "choque", "colision": "choque", "accidente": "choque", "percance": "choque",
    "atropella": "atropello", "atropellan": "atropello", "atropellado": "atropello", "atropellada": "atropello", "arrollado": "atropello",
    "incendio": "incendio", "incendia": "incendio", "incendian": "incendio", "quema": "incendio", "quemada": "incendio", "llamas": "incendio",
    "fraude": "fraude", "fraudes": "fraude", "estafa": "fraude", "fraudulenta": "fraude",
    "extorsion": "extorsion", "extorsionan": "extorsion", "extorsiones": "extorsion",
    "cateo": "cateo", "catean": "cateo", "cateos": "cateo", "allanamiento": "cateo",
    "secuestro": "secuestro", "secuestran": "secuestro", "secuestrado": "secuestro", "levanton": "secuestro",
    "adolescente": "menor", "jovencita": "menor", "menor": "menor", "nino": "menor", "nina": "menor",
}

_EVENT_CONCEPTS = frozenset({
    "vuelca", "explosivo", "disparos", "homicidio", "desaparecido", "detenido",
    "robo_asalto", "choque", "atropello", "incendio", "fraude", "extorsion",
    "cateo", "secuestro",
})

_NUM_WORD_MAP = {"dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8", "nueve": "9", "diez": "10"}
_ANCHOR_PROPER_EXCLUDE = frozenset({
    *(_norm(m) for m in COAHUILA_MUNICIPALITIES),
    "coahuila", "coahuila de zaragoza", "santa catarina", "nuevo leon", "estados unidos",
    "guardia nacional", "policia estatal", "policia municipal", "policia cibernetica",
    "fiscalia general", "ultima hora", "alerta roja", "alerta amber", "protocolo alba",
    "proteccion civil", "cruz roja", "seguridad publica", "gobierno municipal",
    "poder judicial", "derechos humanos", "servicio social", "ficha de busqueda",
})


def _deleet_text(norm_txt: str) -> str:
    """Normalize Facebook censor leetspeak inside mixed alphanumeric/symbol tokens without touching plain numbers."""
    def _rep(match):
        tok = match.group(0)
        if any(ch.isalpha() or ch in ("@", "$") for ch in tok):
            return tok.translate(_LEET_MAP)
        return tok
    return re.sub(r"[a-z0-9@$]+", _rep, norm_txt)


@lru_cache(maxsize=4096)
def _corroboration_profile_cached(title: str, summary_prefix: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    raw = f"{title} {summary_prefix}"
    raw_clean = unicodedata.normalize("NFKC", re.sub(r"https?://\S+", " ", raw))
    norm_deleet = _deleet_text(_norm(raw_clean))

    canon_tokens: set[str] = set()
    event_types: set[str] = set()
    for tok in re.findall(r"[a-z0-9]{4,}", norm_deleet):
        if tok in _CORROBORATION_STOPWORDS:
            continue
        mapped = _CORROBORATION_SYNONYMS.get(tok, tok)
        if mapped in _CORROBORATION_STOPWORDS:
            continue
        canon_tokens.add(mapped)
        if mapped in _EVENT_CONCEPTS:
            event_types.add(mapped)

    anchors: set[str] = set()
    for val in re.findall(r"\b(?:carretera|autopista|libramiento|bulevar|blvd|periferico|calzada)\s+(?:federal\s+|estatal\s+|libre\s+|cuota\s+)?([a-z0-9]{1,16})\b", norm_deleet):
        if val not in _CORROBORATION_STOPWORDS:
            anchors.add(f"via_{val}")
    for val in re.findall(r"\b(?:km|kilometro)\s*\.?\s*(\d{1,4})\b", norm_deleet):
        anchors.add(f"km_{val}")
    for val in re.findall(r"\b(?:colonia|col|ejido|fraccionamiento|fracc)\s+([a-z0-9]{4,20})\b", norm_deleet):
        if val not in _CORROBORATION_STOPWORDS:
            anchors.add(f"loc_{val}")
    for num_tok, noun in re.findall(r"\b(\d{1,3}|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+(anos|detenidos|detenidas|muertos|fallecidos|lesionados|heridos|personas|menores|victimas)\b", norm_deleet):
        n_val = _NUM_WORD_MAP.get(num_tok, num_tok)
        noun_c = {"detenidas": "detenidos", "fallecidos": "muertos", "lesionados": "heridos"}.get(noun, noun)
        anchors.add(f"qty_{n_val}_{noun_c}")
    for qm in re.findall(r'["“«\']([^"”»\']{3,24})["”»\']', raw_clean):
        qnorm = _deleet_text(_norm(qm)).strip()
        if len(qnorm) >= 4 and qnorm not in _CORROBORATION_STOPWORDS and qnorm not in _ANCHOR_PROPER_EXCLUDE:
            anchors.add(f"nick_{qnorm.replace(' ', '_')}")
    for pm in re.findall(r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,}(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,}){1,2}\b", raw_clean):
        pnorm = _norm(pm).strip()
        if pnorm not in _ANCHOR_PROPER_EXCLUDE and not all(w in _CORROBORATION_STOPWORDS for w in pnorm.split()):
            anchors.add(f"ent_{pnorm.replace(' ', '_')}")
    for mp in re.findall(r"(?:B[ÚU]SQUEDA|BUSCAN\s+A|LOCALIZAR\s+A)\s*[|:]\s*([A-ZÁÉÍÓÚÑ]{3,}(?:\s+[A-ZÁÉÍÓÚÑ]{3,}){1,3})", raw_clean):
        pnorm = _norm(mp).strip()
        if pnorm not in _ANCHOR_PROPER_EXCLUDE and not all(w in _CORROBORATION_STOPWORDS for w in pnorm.split()):
            anchors.add(f"ent_{pnorm.replace(' ', '_')}")

    return frozenset(canon_tokens), frozenset(anchors), frozenset(event_types)


@lru_cache(maxsize=4096)
def _parse_ts_epoch_cached(ts_str: str) -> float | None:
    s = (ts_str or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


@lru_cache(maxsize=4096)
def _corroboration_tokens_cached(title: str, summary_prefix: str) -> frozenset[str]:
    return _corroboration_profile_cached(title, summary_prefix)[0]


def _corroboration_tokens(item: dict) -> set[str]:
    return set(
        _corroboration_tokens_cached(
            item.get("title") or "",
            (item.get("summary") or "")[:240],
        )
    )


@lru_cache(maxsize=4096)
def _stage_label_cached(title: str, summary_prefix: str) -> str:
    return classify_operational_stage(
        _norm(f"{title} {summary_prefix}"),
        title,
        summary_prefix,
    )[1]


def annotate_corroboration(items: list[dict], image_hashes: dict[str, int] | None = None) -> list[dict]:
    """Group matching incidents across multiple sources using 4 layers (anti-censor + synonyms, overlap + anchors, 36h window, and visual dHash)."""
    n = len(items)
    if n == 0:
        return items

    profiles = [
        _corroboration_profile_cached(it.get("title") or "", (it.get("summary") or "")[:240])
        for it in items
    ]
    toks = [p[0] for p in profiles]
    anchors = [p[1] for p in profiles]
    events = [p[2] for p in profiles]
    places = [(it.get("place") or "COAHUILA") for it in items]
    epochs = [_parse_ts_epoch_cached(it.get("published_at") or it.get("created_at") or "") for it in items]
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

    def _geo_and_time_ok(ia: int, ib: int) -> bool:
        pa, pb = places[ia], places[ib]
        both_cmx = (
            items[ia].get("axis") == "Cibernéticas MX"
            and items[ib].get("axis") == "Cibernéticas MX"
        )
        if not both_cmx and pa not in ("COAHUILA", "NACIONAL", "") and pb not in ("COAHUILA", "NACIONAL", "") and pa != pb:
            return False
        ta, tb = epochs[ia], epochs[ib]
        if ta is not None and tb is not None and abs(ta - tb) > 36 * 3600:
            return False
        return True

    tok_lists: dict[str, list[int]] = {}
    anchor_lists: dict[str, list[int]] = {}
    for i in range(n):
        ti = toks[i]
        if len(ti) >= 2:
            for tok in ti:
                tok_lists.setdefault(tok, []).append(i)
        for anc in anchors[i]:
            anchor_lists.setdefault(anc, []).append(i)

    max_df = max(12, int(n * 0.25))
    pair_shared: dict[tuple[int, int], int] = {}
    for idxs in tok_lists.values():
        m = len(idxs)
        if m < 2 or m > max_df:
            continue
        for pos_a in range(m - 1):
            ia = idxs[pos_a]
            for pos_b in range(pos_a + 1, m):
                ib = idxs[pos_b]
                if _geo_and_time_ok(ia, ib):
                    pair_shared[(ia, ib)] = pair_shared.get((ia, ib), 0) + 1

    pair_anchor_shared: dict[tuple[int, int], int] = {}
    for idxs in anchor_lists.values():
        m = len(idxs)
        if m < 2 or m > max_df:
            continue
        for pos_a in range(m - 1):
            ia = idxs[pos_a]
            for pos_b in range(pos_a + 1, m):
                ib = idxs[pos_b]
                if _geo_and_time_ok(ia, ib):
                    pair_anchor_shared[(ia, ib)] = pair_anchor_shared.get((ia, ib), 0) + 1

    candidate_pairs = set(pair_shared.keys()) | set(pair_anchor_shared.keys())
    for i, j in candidate_pairs:
        inter = pair_shared.get((i, j), 0)
        anc_cnt = pair_anchor_shared.get((i, j), 0)
        ti, tj = toks[i], toks[j]
        min_len = min(len(ti), len(tj))
        if min_len == 0 and anc_cnt < 2:
            continue
        jacc = (inter / (len(ti) + len(tj) - inter)) if min_len > 0 else 0.0
        overlap = (inter / min_len) if min_len > 0 else 0.0
        ev_cnt = len(events[i] & events[j])

        # Do not merge two distinct named individuals/entities (e.g. two different missing minors)
        ents_i = {a for a in anchors[i] if a.startswith(("ent_", "nick_"))}
        ents_j = {a for a in anchors[j] if a.startswith(("ent_", "nick_"))}
        if ents_i and ents_j and not (ents_i & ents_j) and jacc < 0.70:
            continue

        if (
            (inter >= 3 and jacc >= 0.36)
            or (inter >= 5 and jacc >= 0.26)
            or (inter >= 4 and overlap >= 0.65)
            or (inter >= 3 and min_len <= 6 and overlap >= 0.62 and (anc_cnt >= 1 or ev_cnt >= 1))
            or (anc_cnt >= 2 and (ev_cnt >= 1 or inter >= 2))
            or (anc_cnt >= 1 and ev_cnt >= 1 and inter >= 3 and overlap >= 0.48)
        ):
            union(i, j)

    # Layer 4: Visual dHash similarity (ignoring repetitive outlet logos/templates)
    if image_hashes:
        hash_counts = Counter(image_hashes.values())
        img_entries = [
            (i, image_hashes[it.get("uid")])
            for i, it in enumerate(items)
            if it.get("uid") in image_hashes and hash_counts[image_hashes[it.get("uid")]] <= 3
        ]
        m_img = len(img_entries)
        for pos_a in range(m_img - 1):
            ia, ha = img_entries[pos_a]
            ents_a = {a for a in anchors[ia] if a.startswith(("ent_", "nick_"))}
            for pos_b in range(pos_a + 1, m_img):
                ib, hb = img_entries[pos_b]
                if find(ia) == find(ib):
                    continue
                if not _geo_and_time_ok(ia, ib):
                    continue
                ents_b = {a for a in anchors[ib] if a.startswith(("ent_", "nick_"))}
                if ents_a and ents_b and not (ents_a & ents_b):
                    continue
                dist = (ha ^ hb).bit_count()
                if dist <= 3:
                    union(ia, ib)
                elif dist <= 6:
                    if (toks[ia] & toks[ib]) or (events[ia] & events[ib]) or (anchors[ia] & anchors[ib]):
                        union(ia, ib)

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
        distinct_states = sorted(
            {
                items[k].get("place")
                for k in idxs_sorted
                if items[k].get("place")
                and items[k].get("place") not in ("COAHUILA", "CIBERSEGURIDAD", "NACIONAL", "CIBERNÉTICAS MX")
            }
        )
        leader_score = int(leader.get("score") or 0)
        leader_scope = leader.get("scope") or ""

        # Apply corroboration uplift to non-informative multi-source events (skip stubs/jobs)
        if corro_count >= 2 and leader_score >= 45 and leader_scope != "Informativo":
            boost = 5 if corro_count >= 3 else 3
            max_cap = 100 if leader_score >= 100 else (84 if leader_scope == "Individual" and leader_score <= 84 else 98)
            leader_score = min(max_cap, max(leader_score, leader_score + boost))

        for k in idxs_sorted:
            it = items[k]
            cur_score = int(it.get("score") or 0)
            cur_scope = it.get("scope") or ""
            updated_score = cur_score
            if cur_score >= 100:
                updated_score = 100
            elif k == idxs_sorted[0]:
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
            it["corroborated_states"] = distinct_states
            it["corroborated_sources"] = siblings
            it["stage_label"] = _stage_label_cached(
                it.get("title") or "",
                (it.get("summary") or "")[:240],
            )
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


def source_trust_delta(source: str) -> int:
    """Return small source reliability calibration (-3..+3) for scoring tie-breaks."""
    low = _norm(source or "")
    if any(
        k in low
        for k in ("cisa", "alerta amber", "protocolo alba", "fiscalia", "fge", "ssp coahuila", "cert-mx", "incibe")
    ):
        return 3
    if any(k in low for k in ("virales", "memes", "humor", "farandula", "espectaculos")):
        return -3
    return 0


def compute_effective_score(item: dict, now_epoch: float | None = None) -> int:
    """Compute freshness-adjusted operational score for sorting without altering stored base score."""
    base = max(0, min(100, int(item.get("score") or 0)))
    if base >= 100 or bool(item.get("pinned")):
        return base
    crit_low = " ".join(str(c) for c in (item.get("criteria") or [])).lower()
    if "búsqueda activa de menor" in crit_low or "alerta amber" in crit_low or "protocolo alba" in crit_low:
        return base
    ts_raw = item.get("published_at") or item.get("created_at") or ""
    ep = _parse_ts_epoch_cached(str(ts_raw))
    if ep is None:
        return base
    now_ep = float(now_epoch) if now_epoch is not None else datetime.now(timezone.utc).timestamp()
    age_h = max(0.0, (now_ep - ep) / 3600.0)
    if age_h < 12.0:
        decay = 0
    elif age_h < 24.0:
        decay = 1
    elif age_h < 48.0:
        decay = 3
    elif age_h < 72.0:
        decay = 6
    else:
        decay = 10
    trust = source_trust_delta(str(item.get("source") or "")) if base >= 40 else 0
    return max(0, min(99, base - decay + trust))
