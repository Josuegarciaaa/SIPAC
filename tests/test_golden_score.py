import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SIPAC_DIR = ROOT_DIR / "sipac"
if str(SIPAC_DIR) not in sys.path:
    sys.path.insert(0, str(SIPAC_DIR))

from models import Item
from score import (
    annotate_corroboration,
    build_calibrated_breakdown,
    compute_effective_score,
    extract_pattern_signatures,
    score_item,
)


# Curated labeled golden set: (label, source, title, summary, tags, min_score, max_score)
GOLDEN_CASES = [
    ("tiroteo_escuela_100", "Noticias Saltillo", "URGENTE: Amenaza de tiroteo en secundaria de Saltillo, Coahuila", "Activan código rojo en plantel educativo.", ["Facebook", "coahuila_native"], 100, 100),
    ("alerta_amber_menor", "Alerta Amber Coahuila", "ALERTA AMBER: Buscan a adolescente de 13 años desaparecida en Torreón", "Fiscalía solicita apoyo urgente en Coahuila.", ["Facebook", "coahuila_native"], 92, 99),
    ("choque_masivo_5_muertos", "Web RSS — Saltillo", "Impacto frontal de autobús contra tráiler deja 5 muertos y 11 lesionados en la Saltillo-Zacatecas", "Rescate en carretera a Saltillo.", ["WebRSS", "coahuila_native"], 85, 95),
    ("cisa_ransomware_active", "Web RSS — BleepingComputer", "CISA: Ransomware gangs now exploiting VMware auth bypass flaw", "Active exploitation targeting enterprise servers.", ["WebRSS", "Ciberseguridad", "cyber_intel"], 88, 99),
    ("asalto_mano_armada", "Web RSS — Torreón", "Sujetos Armados Asaltan Sindicato del Ayuntamiento en Torreón, Coahuila", "Operativo policiaco en la zona.", ["WebRSS", "coahuila_native"], 80, 96),
    ("narcomanta_coah", "Web RSS — Coahuila", "Exhiben a Manolo Jiménez en presuntas narcomantas colocadas en Culiacán", "Mensajes dirigidos al gobernador de Coahuila.", ["WebRSS", "coahuila_native"], 80, 92),
    ("incendio_rescate_vuln", "Web RSS — Ramos Arizpe", "Rescatan a mujer embarazada, dos menores y un hombre de incendio en la colonia Analco", "Bomberos atienden vivienda en Ramos Arizpe.", ["WebRSS", "coahuila_native"], 76, 92),
    ("exdirector_policia_abuso", "Web RSS — Piedras Negras", "Vinculan a proceso a Ricardo N, exdirector de la Policía de Piedras Negras por presunta violación", "Audiencia penal en Coahuila.", ["WebRSS", "coahuila_native"], 78, 92),
    ("alerta_oficial_fraude_pn", "Fiscalía Coahuila", "Fiscalía alerta por llamadas telefónicas utilizadas para cometer extorsiones en Piedras Negras", "Prevención oficial en Coahuila.", ["WebRSS", "coahuila_native"], 78, 90),
    ("homicidio_con_gato_resumen", "Facebook — Noticias PN", "#PiedrasNegras | Confirman asesinato de un sexagenario en la colonia Morelos", "La necropsia confirmó muerte violenta; salió en una bicicleta y había un gato.", ["Facebook", "coahuila_native"], 65, 90),
    ("ciber_mx_real_breach", "Policía Cibernética Nuevo León", "Alerta urgente: filtración masiva de bases de datos y fraude bancario con phishing", "Campaña de ransomware afectando usuarios.", ["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"], 80, 95),
    ("ciber_mx_tip_preventivo", "Policía Cibernética Chiapas", "Recomendación preventiva: evita caer en estafas en estas fiestas decembrinas", "Tips de ciberseguridad para proteger tu cuenta esta Navidad.", ["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"], 50, 66),
    ("ciber_mx_hidalgo_no_coah", "Policía Cibernética Hidalgo", "Denuncian precio de la leche en Hidalgo", "Inconformidad comercial en Hidalgo.", ["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"], 30, 67),
    ("federico_informe_pr", "El Coahuilense", "Presenta Federico Fernández su segundo informe de gestión y reporta 745 cateos coordinados", "Reconoce Manolo Jiménez labor de Federico Fernández.", ["WebRSS", "coahuila_native"], 45, 74),
    ("mejia_colombia_homonimo", "X / Twitter — Ricardo Mejía Berdeja en X", '"¿Se equivocó De la Espriella con Fedegan?" Por: Ricardo Mejía Cano', "Columna de opinión sobre ganadería en Colombia.", ["X", "coahuila_native"], 0, 69),
    ("policia_caridad_escuela", "Facebook — Coahuila", "Elementos de la Policía Civil Coahuila llevan alegría a los niños de la Escuela", "Entrega de juguetes en Saltillo.", ["Facebook", "coahuila_native"], 0, 67),
    ("convocatoria_cultural", "El Coahuilense", "Buscan a adultos mayores para reconstruir la memoria histórica de Saltillo", "Convocatoria de relatos históricos.", ["WebRSS", "coahuila_native"], 0, 49),
    ("whatsapp_plus_feature", "Web RSS — Tech", "¿Fotos en calidad original en WhatsApp? Llega en pruebas para WhatsApp Plus", "Nueva función en pruebas.", ["WebRSS", "Ciberseguridad", "cyber_intel"], 0, 30),
    ("vacante_empleo_batta", "Facebook — Saltillo", "¿Estás en búsqueda de empleo? Grupo Batta solicita: PROMOTOR SR para sucursal Saltillo", "Sueldo base y prestaciones de ley.", ["Facebook", "coahuila_native"], 0, 20),
    ("stub_publicacion_detectada", "Facebook — Saltillo News", "Publicación detectada · Saltillo News", "Contenido breve sin titular.", ["Facebook", "coahuila_native"], 0, 20),
    ("ruido_internacional", "Revista Global", "Receta tradicional de pasta italiana con albahaca fresca", "Consejos culinarios para cocinar.", ["Web"], 0, 25),
    ("cisa_kev_catalog", "Web RSS — CISA", "CISA Adds 10 Known Exploited Vulnerabilities to Catalog", "Federal cybersecurity advisory on active flaws.", ["WebRSS", "Ciberseguridad", "cyber_intel"], 88, 99),
    ("alcalde_pr_coordinacion", "Web RSS — A Tiempo TV", "Alcalde de Ramos Arizpe destaca coordinación en seguridad", "Reconoció el trabajo conjunto con el gobernador Manolo Jiménez y el fiscal Federico Fernández para preservar la tranquilidad.", ["WebRSS", "coahuila_native"], 45, 70),
    ("alerta_fge_cabanas", "Web RSS — Coahuila", "Alerta FGE por fraudes en redes sociales con falsas ofertas de cabañas", "Fiscalía General del Estado alerta a ciudadanos en Coahuila.", ["WebRSS", "Ciberseguridad", "coahuila_native"], 76, 90),
    ("alerta_fge_cabanas_empty_sum", "Instagram — Ciberseguridad Coahuila", "Alerta FGE por fraudes en redes sociales con falsas ofertas de cabañas", "", ["Instagram", "Ciberseguridad", "Coahuila", "cyber_intel"], 74, 90),
    ("uadec_title_only_anchor", "Facebook Grupos — Saltillo", "Suma exdirector de la UAdeC denuncia por privación de la libertad", "", ["Facebook", "coahuila_native"], 80, 96),
    ("marketplace_pn_fraud", "Web RSS — El Coahuilense", "Hombre pierde su vehículo tras pactar una venta por Facebook en Piedras Negras", "", ["WebRSS", "Coahuila", "coahuila_native"], 68, 84),
    ("abuso_menores_pn", "Facebook — Piedras Negras", "Alcalde de Piedras Negras minimiza presunto abuso de menores", "", ["Facebook", "coahuila_native"], 72, 86),
    ("grooming_saltillo_arrest", "Web RSS — Saltillo", "Usaba falsas ofertas de trabajo para contactar menores; así fue detenido un sujeto en Saltillo", "Investigación policial en Saltillo, Coahuila.", ["WebRSS", "coahuila_native"], 85, 96),
    ("falsa_alerta_parras", "Facebook — Parras", "Falsa alerta de persona sin vida en Parras", "Autoridades confirman que resultó ser falsa alarma en Parras, Coahuila.", ["Facebook", "coahuila_native"], 0, 42),
    ("funeral_ultimo_adios", "Facebook — Saltillo", "DAN EL ÚLTIMO ADIÓS A LA PEQUEÑA CITLALI, ENTRE LÁGRIMAS Y DOLOR EN SALTILLO", "Familiares y amigos acuden al sepelio en Saltillo, Coahuila.", ["Facebook", "coahuila_native"], 0, 49),
    ("choque_2_adultos_1_menor", "Web RSS — Saltillo", "Mueren dos adultos y un menor de cuatro años en fatal accidente sobre la carretera a Saltillo", "Cuerpos de rescate acuden al siniestro vial en Coahuila.", ["WebRSS", "coahuila_native"], 85, 94),
    ("disparo_contra_padre_san_pedro", "Web RSS — San Pedro", "Adolescente de 16 años dispara contra su padre tras discusión familiar en San Pedro, Coahuila", "Movilización policial en San Pedro, Coahuila.", ["WebRSS", "coahuila_native"], 85, 100),
    ("eslogan_politico_top_guard", "Facebook — Ricardo Mejía Berdeja", "¡La democracia se defiende con hechos y sin miedo!", "Mensaje político para simpatizantes en Coahuila.", ["Facebook", "coahuila_native"], 50, 76),
    ("acronis_hackers_exploit", "Web RSS — The Hacker News", "Hackers Exploit Two Acronis Backup Plugin Flaws Threatening Linux Hosting", "Active exploitation observed in the wild.", ["WebRSS", "Ciberseguridad", "cyber_intel"], 88, 96),
    ("policia_ciber_coah_alerto", "Web RSS — Coahuila", "La Policía Cibernética de Coahuila alertó que los fraudes en línea y el robo de cuentas aumentan", "Autoridad estatal llama a extremar precauciones.", ["WebRSS", "Ciberseguridad", "coahuila_native"], 78, 90),
    ("frontera_homonimo", "Web Nacional", "Refuerzan la frontera norte de México con patrullajes", "Cobertura migratoria nacional.", ["Web"], 0, 30),
    # --- Module 1: Polarity, Modality & Preventive Imperatives ---
    ("baja_historica_homicidios_mando", "Web RSS — Coahuila", "Destaca Federico Fernández baja histórica en homicidios y cero secuestros en Coahuila", "Balance anual de incidencia delictiva.", ["WebRSS", "coahuila_native"], 54, 66),
    ("disminuyen_extorsiones_virtuales", "Web RSS — Coahuila", "Disminuyen 30% extorsiones virtuales en Coahuila; plantea fiscal erradicarlas", "Informe de tendencias delictivas.", ["WebRSS", "coahuila_native"], 40, 56),
    ("congreso_propuesta_penas", "Web RSS — Coahuila", "Ante el Congreso de Coahuila, diputados propusieron endurecer las penas por homicidio y privación de la libertad", "Iniciativa presentada en el pleno legislativo.", ["WebRSS", "coahuila_native"], 40, 56),
    ("ciber_mx_cuidado_secuestro_virtual", "Policía Cibernética Aguascalientes", "¡CUIDADO CON EL SECUESTRO VIRTUAL!", "Aprende a identificar llamadas de engaño y no caigas en extorsión.", ["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"], 48, 64),
    ("ciber_mx_evita_pago_94", "Policía Cibernética Estado de México", "Policía Cibernética mexiquense evita pago de 94% del dinero exigido en intentos de extorsión", "Balance de prevención estatal en EdoMéx.", ["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"], 50, 64),
    ("tigre_mejia_asistencia_congreso", "Facebook — Ricardo Mejía Berdeja", "EL TIGRE MEJÍA TUVO EL 100% DE ASISTENCIA EN LAS SESIONES DE LA CÁMARA DE DIPUTADOS", "Reporte legislativo sin incidente penal.", ["Facebook", "coahuila_native"], 55, 73),
    ("mando_baja_policias_mordidas", "Facebook — Coahuila", "¡Dan de baja a dos policías estatales en Coahuila por pedir mordidas!", "El secretario de Seguridad Pública Federico Fernández confirmó la sanción.", ["Facebook", "coahuila_native"], 85, 95),
    # --- Module 4: Cyber CVE Stratification ---
    ("cve_minor_apexcharts_xss", "Telegram — CVE Notify", "CVE-2026-155793 apexcharts.js 7.1.0 before 8.10.1 contains a cross-site scripting vulnerability", "Update to patched version 8.10.1.", ["Telegram", "Ciberseguridad", "cyber_intel"], 34, 46),
    ("cve_major_fortinet_unauth_rce", "Telegram — CVE Notify", "CVE-2026-99999 Unauthenticated remote code execution vulnerability in Fortinet FortiOS", "Vendor recommends immediate patching.", ["Telegram", "Ciberseguridad", "cyber_intel"], 65, 82),
    # --- Module 5: Incident Lifecycle Resolution ---
    ("localizada_con_vida_coah", "Web RSS — Saltillo", "Localizan con vida a menor reportada desaparecida en Saltillo, Coahuila", "Autoridades desactivan alerta tras hallarla sana y salva.", ["WebRSS", "coahuila_native"], 52, 63),
    ("carretera_abierta_sin_bloqueo", "X / Twitter — #Saltillo", "#ReporteVial Carretera Saltillo - Monterrey libre y cuota se encuentra abierta y opera con normalidad", "", ["X", "coahuila_native"], 32, 42),
    # --- Reputational / Sensationalist Attacks vs Coahuila Police, Command & State Gov ---
    (
        "amarillista_par_cartel_torreon",
        "Facebook — Comunicado Ciudadano Coahuila (61596794082668)",
        "COMUNICADO CIUDADANO ELECCIONES 2027 | TORREÓN, COAHUILA CINTHIA CUEVAS: EL CAMINO HACIA LA ALCALDÍA NO SERÁ FÁCIL",
        "Entre los señalamientos que deben investigarse se encuentra la presunta influencia de un grupo vinculado a elementos de la Policía Estatal, al que algunas versiones identifican como La PAR. También circulan señalamientos sobre una supuesta relación de estructuras policiales con el crimen organizado y el Cártel de Sinaloa.",
        ["Facebook", "coahuila_native"],
        88,
        97,
    ),
    (
        "amarillista_posada_olivas_ssp_gob",
        "Facebook — Frente Ciudadano Anticorrupción Coahuila (61587404885105)",
        "POSADA CON ALFREDO OLIVAS: SIGUE SIN SABERSE CUÁNTO COSTÓ NI DE DÓNDE SALIÓ EL DINERO",
        "La posada navideña de la Policía Estatal y la Fiscalía General del Estado, realizada en Saltillo, fue amenizada por Alfredo Olivas. El diputado Ricardo Mejía Berdeja anunció que solicitará a la Auditoría Superior de la Federación (ASF) investigar el gasto. ¡Manifestación pacífica! ¡Fuera el PRI, fuera Manolo, fuera Riquelme! El Pueblo No Se Rendirá Hasta Ver El Derrocamiento Del Goberladrón De Coahuila Manolo Jiménez Salinas.",
        ["Facebook", "coahuila_native"],
        87,
        96,
    ),
    (
        "amarillista_29kg_criko_progreso",
        "Facebook — R.C.G. Noticias Coahuila",
        "¡LA INFORMACIÓN FUE OMITIDA! AUTORIDADES FEDERALES TUMBAN CASI 29 KILOS DE CRIKO EN PROGRESO, COAHUILA ¿Y LOS PUNTOS DE REVISIÓN DE LA POLICÍA ESTATAL? ¿DE ADORNO?",
        "La FGR decomisó 28 kilos con 930 gramos de clorhidrato de metanfetamina, conocido como cristal o criko, en el entronque San José Aura, municipio de Progreso. Detuvieron a Rogelio N, enviado al CEFERESO número 18 de Ramos Arizpe. La noticia sin censura.",
        ["Facebook", "coahuila_native"],
        88,
        96,
    ),
    (
        "criko_headline_only_coah",
        "Facebook — Noticias Coahuila",
        "Aseguran 29 kilos de criko en entronque San José Aura",
        "",
        ["Facebook", "coahuila_native"],
        85,
        95,
    ),
    (
        "a_la_par_no_false_positive",
        "Facebook — Coahuila",
        "Municipio y empresas trabajan a la par con la Policía Estatal en feria de empleo en Saltillo",
        "Invitan a ciudadanos a participar en la jornada laboral de este fin de semana en Saltillo, Coahuila.",
        ["Facebook", "coahuila_native"],
        0,
        68,
    ),
    # --- v9 Precision & Coverage: De-leetspeak, Narcocorridos/Scandal & False-Positive Fixes ---
    (
        "leetspeak_n4rcocorridos_posada_gob",
        "Facebook — Coahuila",
        "¡ESCÁNDALO! GOBERNADOR PRIISTA PAGA PARA QUE CANTEN N4RCOCORRIDOS EN LA POSADA DE LA POLICÍA ESTATAL",
        "El evento navideño en Saltillo, Coahuila desató indignación ciudadana.",
        ["Facebook", "coahuila_native"],
        88,
        96,
    ),
    (
        "posada_alfredo_olivas_narcocorridos_short",
        "X / Twitter — Coahuila",
        "ALFREDO OLIVAS CANTA NARCOCORRIDOS EN POSADA DE POLICÍAS Y FISCALÍA DE COAHUILA",
        "La Fiscalía General y la Policía Estatal realizaron su posada en Saltillo.",
        ["X", "coahuila_native"],
        87,
        96,
    ),
    (
        "juicio_politico_manolo",
        "Facebook — Coahuila está con Ricardo Mejía",
        "AUDITORÍA Y JUICIO POLÍTICO A MANOLO JIMÉNEZ",
        "Exigen revisión de gastos del Gobierno de Coahuila.",
        ["Facebook", "coahuila_native"],
        88,
        96,
    ),
    (
        "retenida_contra_voluntad_saltillo",
        "X / Twitter — Diarios Coahuila",
        "#Seguridad: Nueva denuncia sacude caso Montalvo, docente señala que fue retenida contra su voluntad",
        "Denuncia formal en Saltillo, Coahuila.",
        ["X", "coahuila_native"],
        85,
        95,
    ),
    (
        "fp_hielo_piedras_negras",
        "Facebook — Comercio PN",
        "Que el hielo nunca falte en tus planes. Bolsas de 5 kg en Piedras Negras",
        "Servicio a domicilio en reuniones y eventos en Piedras Negras, Coahuila.",
        ["Facebook", "coahuila_native"],
        0,
        35,
    ),
    (
        "fp_serpiente_100kg_indonesia",
        "Facebook — Zócalo Piedras Negras",
        "Abo, la serpiente de seis metros y 100 kilos que es la 'mejor amiga' de una niña en Indonesia #Viral",
        "Visita nuestro sitio web Zócalo: Piedras Negras, Tele Saltillo.",
        ["Facebook", "coahuila_native"],
        0,
        30,
    ),
    (
        "fp_choque_tres_lesionados_ramos",
        "Web RSS — Ramos Arizpe",
        "Choque múltiple deja tres lesionados en Ramos Arizpe",
        "",
        ["WebRSS", "coahuila_native"],
        53,
        66,
    ),
    (
        "fp_balance_vial_49_fallecidos",
        "Web RSS — Torreón",
        "Torreón suma 49 fallecidos en accidentes viales durante 2026; 25 eran motociclistas, la cifra más alta registrada",
        "",
        ["WebRSS", "coahuila_native"],
        42,
        62,
    ),
    (
        "fp_fiscalia_745_cateos_anual",
        "Web RSS — Coahuila",
        "Fiscalía de Coahuila reporta 745 cateos y 98.6% de efectividad en búsquedas durante 2026",
        "La Fiscalía General del Estado de Coahuila aseguró más de una tonelada de narcóticos, de acuerdo con el Segundo Informe de Gestión Institucional.",
        ["WebRSS", "coahuila_native"],
        30,
        45,
    ),
    (
        "fp_cero_tolerancia_paisanos",
        "Web RSS — NRT México",
        "Ni extorsiones ni abusos policiacos contra los paisanos; advierte Gobierno de Coahuila que habrá cero tolerancia",
        "Autoridades estatales piden respeto a los paisanos en Coahuila.",
        ["WebRSS", "coahuila_native"],
        45,
        72,
    ),
    # --- v10 Precision: Freshness Floor, Annual Reports, Suspect Search & Shooting 100 ---
    (
        "disparos_vehiculo_diputada_100",
        "YouTube — Tele Saltillo (Zócalo)",
        "Disparos contra vehículo de diputada",
        "Visita nuestro sitio web Zócalo: Piedras Negras, Tele Saltillo.",
        ["YouTube", "Coahuila", "Estatal", "coahuila_native"],
        100,
        100,
    ),
    (
        "abuso_policial_protesta_pn",
        "Web RSS — La Rancherita del Aire (Piedras Negras)",
        "Denuncia comerciante amenazas y abuso policial durante protesta contra la administración de Piedras Negras",
        "",
        ["WebRSS", "Coahuila", "Estatal", "coahuila_native"],
        87,
        96,
    ),
    (
        "fp_news_digest_no_resurrect",
        "Instagram — Denuncias, Alertas y Viral Coahuila",
        "Noticias para el fin de semana: Morena denuncia a Maru Campos y Cordero, UIF bloquea mil 800 MDP en NL, Choque en carretera deja 5 muertos y Clima frío en Saltillo",
        "Noticias para el fin de semana: Morena denuncia a Maru Campos y Cordero, UIF bloquea mil 800 MDP en NL, Choque en carretera deja 5 muertos y Clima frío en Saltillo",
        ["Instagram", "Estatal", "Coahuila", "radar_social"],
        0,
        50,
    ),
    (
        "fp_buscan_responsables_incendio",
        "Web RSS — Piedras Negras",
        "Buscan a Responsables de Incendiar Retroexcavadora Municipal en Piedras Negras",
        "Autoridades investigan daños en Piedras Negras, Coahuila.",
        ["WebRSS", "coahuila_native"],
        0,
        72,
    ),
    (
        "fp_informe_anual_745_cateos_federico",
        "Web RSS — El Coahuilense",
        "Presenta Federico Fernández su segundo informe de gestión y reporta 745 cateos coordinados y 644 detenciones durante 2026",
        "Reconoce Manolo Jiménez labor de la Fiscalía de Coahuila.",
        ["WebRSS", "coahuila_native"],
        50,
        72,
    ),
]


class GoldenScoreTests(unittest.TestCase):
    def test_golden_set_precision_and_bounds(self):
        failures = []
        for idx, (label, source, title, summary, tags, lo, hi) in enumerate(GOLDEN_CASES):
            it = Item(
                uid=f"golden_{idx}",
                source=source,
                title=title,
                url=f"https://example.com/{idx}",
                summary=summary,
                tags=tags,
            )
            got = score_item(it, {})
            if not (lo <= got <= hi):
                failures.append(f"{label}: got {got}, expected [{lo}..{hi}] (crit={it.criteria})")
        self.assertFalse(failures, "Golden set regressions:\n" + "\n".join(failures))

    def test_effective_score_freshness_decay_and_exemptions(self):
        now = datetime(2026, 12, 18, 18, 0, tzinfo=timezone.utc)
        now_ep = now.timestamp()
        fresh = {"score": 88, "published_at": (now - timedelta(hours=2)).isoformat(), "source": "Prensa Saltillo"}
        old = {"score": 88, "published_at": (now - timedelta(hours=96)).isoformat(), "source": "Prensa Saltillo"}
        pinned_old = {**old, "pinned": True}
        minor_old = {**old, "criteria": ["Búsqueda activa de menor"]}
        alert_100_old = {**old, "score": 100}

        self.assertEqual(compute_effective_score(fresh, now_ep), 88)
        self.assertEqual(compute_effective_score(old, now_ep), 78)
        self.assertEqual(compute_effective_score(pinned_old, now_ep), 88)
        self.assertEqual(compute_effective_score(minor_old, now_ep), 88)
        self.assertEqual(compute_effective_score(alert_100_old, now_ep), 100)

    def test_cyber_mx_title_state_overrides_syndicated_feed(self):
        it = Item(
            uid="cyber_mx_override",
            source="Web RSS — Cibernética San Luis Potosí",
            title="Policía Cibernética mexiquense evita pago de 94% del dinero exigido en EdoMéx",
            url="https://example.com/edomex",
            summary="Autoridades del Estado de México frustraron extorsiones digitales.",
            tags=["WebRSS", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"],
        )
        score_item(it, {})
        self.assertEqual(it.place, "ESTADO DE MÉXICO")

    def test_breakdown_honesty_caps(self):
        bd = build_calibrated_breakdown(
            final_score=46,
            scope="Informativo",
            title="Nota comunitaria general sobre actividades en Saltillo",
            summary="Sin corporación policial citada.",
            place="SALTILLO",
            matched=[],
        )
        self.assertEqual(sum(bd.values()), 46)
        self.assertLess(bd["confirmacion"], 8)
        self.assertLessEqual(bd["alcance"], 8)

    def test_module2_sublocality_and_source_inferred_municipality(self):
        it_trc = Item(
            uid="m2_cuatro_caminos",
            source="Facebook — Noticias Laguna",
            title="AUTO ROBADO ESCONDÍA 2 KILOS DE CRISTAL EN CUATRO CAMINOS",
            url="https://example.com/trc",
            summary="",
            tags=["Facebook", "coahuila_native"],
        )
        sc_trc = score_item(it_trc, {})
        self.assertEqual(it_trc.place, "TORREÓN")
        self.assertGreaterEqual(sc_trc, 76)

        it_slw = Item(
            uid="m2_col_republica",
            source="Facebook Grupos — Saltillo",
            title="Caen tres farderos por robo de mercancía en supermercado de la colonia República",
            url="https://example.com/slw",
            summary="",
            tags=["Facebook", "coahuila_native"],
        )
        sc_slw = score_item(it_slw, {})
        self.assertEqual(it_slw.place, "SALTILLO")
        self.assertGreaterEqual(sc_slw, 45)

    def test_module3_quantitative_magnitude_scaling(self):
        small = Item(
            uid="m3_small",
            source="Web RSS — Saltillo",
            title="Detienen a sujeto con 2 bolsitas de cristal en Saltillo, Coahuila",
            url="https://example.com/m3s",
            summary="",
            tags=["WebRSS", "coahuila_native"],
        )
        kilos = Item(
            uid="m3_kilos",
            source="Web RSS — Saltillo",
            title="Detienen a sujeto con 2 kilos de cristal en Saltillo, Coahuila",
            url="https://example.com/m3k",
            summary="",
            tags=["WebRSS", "coahuila_native"],
        )
        mega = Item(
            uid="m3_mega",
            source="Web RSS — Saltillo",
            title="Asegura Coahuila droga valuada en 12 millones de dólares en Saltillo",
            url="https://example.com/m3m",
            summary="",
            tags=["WebRSS", "coahuila_native"],
        )
        s_small = score_item(small, {})
        s_kilos = score_item(kilos, {})
        s_mega = score_item(mega, {})
        self.assertLess(s_small, s_kilos)
        self.assertGreaterEqual(s_kilos, 78)
        self.assertGreaterEqual(s_mega, 85)

        fuel_big = Item(
            uid="m3_fuel_big",
            source="Web RSS — Torreón",
            title="Aseguran pipa con 55,000 litros de combustible robado en Torreón, Coahuila",
            url="https://example.com/fb",
            summary="",
            tags=["WebRSS", "coahuila_native"],
        )
        fuel_small = Item(
            uid="m3_fuel_small",
            source="Web RSS — Torreón",
            title="Aseguran bidones de combustible robado en Torreón, Coahuila",
            url="https://example.com/fs",
            summary="",
            tags=["WebRSS", "coahuila_native"],
        )
        self.assertGreater(score_item(fuel_big, {}), score_item(fuel_small, {}))

    def test_module5_cluster_context_inheritance_and_lifecycle(self):
        now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        items = [
            {
                "uid": "c1",
                "source": "Web RSS — El Siglo de Torreón",
                "title": "Buscan a joven María Fernanda desaparecida tras salir de su casa en San Pedro, Coahuila",
                "summary": "Fiscalía activó ficha de búsqueda en San Pedro, Coahuila tras no regresar a su domicilio por la tarde en la colonia centro.",
                "url": "https://example.com/c1",
                "place": "SAN PEDRO",
                "axis": "Estatal",
                "score": 89,
                "scope": "Colectivo",
                "criteria": ["Búsqueda activa de persona"],
                "matched": ["Menores / Personas desaparecidas"],
                "published_at": (now - timedelta(hours=6)).isoformat(),
            },
            {
                "uid": "c2",
                "source": "Facebook — Noticias Coahuila",
                "title": "Buscan a joven María Fernanda desaparecida tras salir de su casa en Coahuila",
                "summary": "",
                "url": "https://example.com/c2",
                "place": "COAHUILA",
                "axis": "Estatal",
                "score": 84,
                "scope": "Individual",
                "criteria": [],
                "matched": [],
                "published_at": (now - timedelta(hours=5)).isoformat(),
            },
            {
                "uid": "c3",
                "source": "Web RSS — Coahuila Hoy",
                "title": "Localizan con vida a joven María Fernanda desaparecida en San Pedro, Coahuila",
                "summary": "Autoridades confirmaron que fue localizada sana y salva en San Pedro, Coahuila.",
                "url": "https://example.com/c3",
                "place": "SAN PEDRO",
                "axis": "Estatal",
                "score": 58,
                "scope": "Informativo",
                "criteria": ["Caso resuelto: Localizado con vida"],
                "matched": ["Menores / Personas desaparecidas"],
                "published_at": (now - timedelta(hours=1)).isoformat(),
            },
        ]
        annotated = annotate_corroboration(items)
        by_uid = {x["uid"]: x for x in annotated}
        self.assertEqual(by_uid["c2"]["place"], "SAN PEDRO")
        self.assertTrue(by_uid["c2"].get("inherited_place"))
        self.assertTrue(bool(by_uid["c2"].get("cluster_summary")))
        self.assertEqual(by_uid["c1"].get("cluster_lifecycle"), "resolved_closed")

        eff_open = compute_effective_score(by_uid["c1"], now_epoch=now.timestamp())
        self.assertLess(eff_open, by_uid["c1"]["score"])

    def test_module6_patterns_and_affinity_effective_score(self):
        sigs = dict(
            extract_pattern_signatures(
                "Denuncian fraude de financiera ANM Motors en Saltillo; usan número 844-123-4567 y sitio falso prestamoseguro.xyz",
                "Afectados reportan estafa en la colonia Mirasierra",
                place="SALTILLO",
                matched=["Financieras fraudulentas", "Fraudes / Estafas"],
            )
        )
        self.assertIn("tel:8441234567", sigs)
        self.assertIn("dom:prestamoseguro.xyz", sigs)
        self.assertIn("fin:anm_motors", sigs)

        now_ep = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc).timestamp()
        base_item = {
            "title": "Denuncian fraude de financiera ANM Motors en Saltillo",
            "summary": "Usa sitio falso prestamoseguro.xyz",
            "source": "Facebook — RCG Media",
            "axis": "Ciberseguridad",
            "place": "SALTILLO",
            "matched": ["Financieras fraudulentas"],
            "score": 72,
            "published_at": datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc).isoformat(),
        }
        aff = {"by_source_axis": {"Facebook — RCG Media|Ciberseguridad": 4.0}, "by_source": {}, "by_topic": {}}
        pats = {"fin:anm_motors": {"label": "Entidad: ANM Motors", "clusters": 3, "sources": 3, "bonus": 10}}
        eff = compute_effective_score(base_item, now_epoch=now_ep, affinity_profile=aff, patterns_72h=pats)
        self.assertGreater(eff, 80)

    def test_reputational_attacks_places_and_scopes(self):
        cases = [
            (
                "rep_par",
                "Facebook — Comunicado Ciudadano Coahuila (61596794082668)",
                "COMUNICADO CIUDADANO ELECCIONES 2027 | TORREÓN, COAHUILA",
                "Señalamientos sobre La PAR, elementos de la Policía Estatal y su relación de estructuras policiales con el crimen organizado y el Cártel de Sinaloa.",
                "TORREÓN",
            ),
            (
                "rep_posada",
                "Facebook — Frente Ciudadano Anticorrupción Coahuila (61587404885105)",
                "POSADA CON ALFREDO OLIVAS: SIGUE SIN SABERSE CUÁNTO COSTÓ NI DE DÓNDE SALIÓ EL DINERO",
                "Posada de la Policía Estatal y Fiscalía General del Estado en Saltillo. Ricardo Mejía solicitará a la ASF investigar el gasto. ¡Fuera Manolo, Goberladrón de Coahuila!",
                "SALTILLO",
            ),
            (
                "rep_criko",
                "Facebook — R.C.G. Noticias Coahuila",
                "¡LA INFORMACIÓN FUE OMITIDA! TUMBAN CASI 29 KILOS DE CRIKO EN PROGRESO, COAHUILA ¿Y LOS PUNTOS DE REVISIÓN DE LA POLICÍA ESTATAL? ¿DE ADORNO?",
                "En el entronque San José Aura, Progreso, Coahuila. Detenido enviado al CEFERESO número 18 de Ramos Arizpe.",
                "PROGRESO",
            ),
            (
                "rep_criko_short",
                "Facebook — Noticias Coahuila",
                "Aseguran 29 kilos de criko en entronque San José Aura",
                "",
                "PROGRESO",
            ),
        ]
        for uid, src, title, summary, expected_place in cases:
            it = Item(
                uid=uid,
                source=src,
                title=title,
                url=f"https://example.com/{uid}",
                summary=summary,
                tags=["Facebook", "coahuila_native"],
            )
            sc = score_item(it, {})
            self.assertEqual(it.place, expected_place, f"{uid}: place {it.place} != {expected_place}")
            self.assertGreaterEqual(sc, 85, f"{uid}: score {sc} < 85 (crit={it.criteria})")

        it_fp = Item(
            uid="rep_a_la_par_fp",
            source="Facebook — Coahuila",
            title="Municipio y empresas trabajan a la par con la Policía Estatal en feria de empleo en Saltillo",
            url="https://example.com/rep_a_la_par_fp",
            summary="Invitan a ciudadanos a participar en la jornada laboral de este fin de semana en Saltillo, Coahuila.",
            tags=["Facebook", "coahuila_native"],
        )
        sc_fp = score_item(it_fp, {})
        self.assertLess(sc_fp, 70)
        self.assertFalse(any("alerta reputacional" in c.lower() for c in it_fp.criteria))


if __name__ == "__main__":
    unittest.main()
