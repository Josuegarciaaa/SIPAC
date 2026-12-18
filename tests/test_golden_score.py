import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SIPAC_DIR = ROOT_DIR / "sipac"
if str(SIPAC_DIR) not in sys.path:
    sys.path.insert(0, str(SIPAC_DIR))

from models import Item
from score import compute_effective_score, score_item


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
    ("frontera_homonimo", "Web Nacional", "Refuerzan la frontera norte de México con patrullajes", "Cobertura migratoria nacional.", ["Web"], 0, 30),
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


if __name__ == "__main__":
    unittest.main()
