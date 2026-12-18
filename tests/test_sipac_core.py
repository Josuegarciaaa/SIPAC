import inspect
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SIPAC_DIR = ROOT_DIR / "sipac"
if str(SIPAC_DIR) not in sys.path:
    sys.path.insert(0, str(SIPAC_DIR))

from models import Item
from score import detect_explicit_municipality, score_item
from sources import _extract_telegram_channel_handle, _fetch_rss_entries, _parse_telegram_public_html
from store import Store


class ScoreCoreTests(unittest.TestCase):
    def test_detects_saltillo_and_coahuila_municipalities(self):
        self.assertEqual(detect_explicit_municipality("Reportan operativo en Saltillo Coahuila"), "SALTILLO")
        self.assertEqual(detect_explicit_municipality("Movilización policiaca en Torreón"), "TORREÓN")
        self.assertEqual(detect_explicit_municipality("Detención en Piedras Negras"), "PIEDRAS NEGRAS")

    def test_frontera_homonym_guard(self):
        place = detect_explicit_municipality("Refuerzan la frontera norte de México con patrullajes")
        self.assertNotEqual(place, "FRONTERA")

    def test_ciberneticas_mx_preventive_tip_is_capped(self):
        it = Item(
            uid="t_cyber_tip",
            source="Policía Cibernética Chiapas",
            title="Recomendación preventiva: evita caer en estafas en estas fiestas decembrinas",
            url="https://example.com/tip",
            summary="Tips de ciberseguridad para proteger tu cuenta y contraseñas esta Navidad.",
            tags=["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"],
        )
        s = score_item(it, {})
        self.assertEqual(it.axis, "Cibernéticas MX")
        self.assertLessEqual(s, 66)

    def test_ciberneticas_mx_real_incident_stays_high(self):
        it = Item(
            uid="t_cyber_crit",
            source="Policía Cibernética Nuevo León",
            title="Alerta urgente: filtración masiva de bases de datos y fraude bancario con phishing",
            url="https://example.com/breach",
            summary="Reportan campaña activa de ransomware y robo de cuentas bancarias afectando a miles de usuarios.",
            tags=["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"],
        )
        s = score_item(it, {})
        self.assertEqual(it.axis, "Cibernéticas MX")
        self.assertGreaterEqual(s, 80)

    def test_ciberneticas_mx_hidalgo_guerrero_not_confused_with_coahuila(self):
        it = Item(
            uid="t_cyber_hgo",
            source="Policía Cibernética Hidalgo",
            title="Denuncian precio de la leche en Hidalgo",
            url="https://example.com/hgo",
            summary="Inconformidad comercial de productores locales en Hidalgo.",
            tags=["Facebook", "CiberneticasMX", "ciberneticas_mx", "cyber_intel"],
        )
        s = score_item(it, {})
        self.assertEqual(it.axis, "Cibernéticas MX")
        self.assertLess(s, 68)

    def test_ricardo_mejia_colombia_homonym_not_top_guard(self):
        it = Item(
            uid="t_mejia_co",
            source="X / Twitter — Ricardo Mejía Berdeja en X",
            title='"¿Se equivocó De la Espriella con Fedegan?" Por: Ricardo Mejía Cano, gerente de Saladejuntas Consultores',
            url="https://x.com/test/status/1",
            summary="Opinión sobre ganadería en Colombia.",
            tags=["X", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertLess(s, 70)

    def test_federico_informe_pr_capped_below_critical(self):
        it = Item(
            uid="t_ff_pr",
            source="El Coahuilense",
            title="Presenta Federico Fernández su segundo informe de gestión y reporta 745 cateos coordinados",
            url="https://example.com/informe",
            summary="Reconoce Manolo Jiménez labor de Federico Fernández al frente de Fiscalía de Coahuila.",
            tags=["WebRSS", "Coahuila", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertLessEqual(s, 74)

    def test_cisa_ransomware_active_exploitation_high(self):
        it = Item(
            uid="t_cisa_rw",
            source="Web RSS — BleepingComputer",
            title="CISA: Ransomware gangs now exploiting VMware auth bypass flaw",
            url="https://example.com/cisa",
            summary="Active exploitation observed targeting enterprise servers.",
            tags=["WebRSS", "Ciberseguridad", "cyber_intel"],
        )
        s = score_item(it, {})
        self.assertGreaterEqual(s, 88)

    def test_narcomanta_coahuila_authority_alert(self):
        it = Item(
            uid="t_narco",
            source="Web RSS — Coahuila",
            title="Exhiben a Manolo Jiménez en presuntas narcomantas colocadas en Culiacán",
            url="https://example.com/manta",
            summary="Reportan mensajes dirigidos al gobernador de Coahuila.",
            tags=["WebRSS", "Coahuila", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertGreaterEqual(s, 80)

    def test_cultural_search_not_missing_person(self):
        it = Item(
            uid="t_cult_search",
            source="El Coahuilense",
            title="Buscan a adultos mayores para reconstruir la memoria histórica de Saltillo rumbo a su aniversario",
            url="https://example.com/memoria",
            summary="Convocatoria cultural para recopilar relatos históricos y testimonios en Saltillo.",
            tags=["WebRSS", "Coahuila", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertLess(s, 50)

    def test_murder_with_pet_word_not_downgraded(self):
        it = Item(
            uid="t_murder_gato",
            source="Facebook — Noticias PN",
            title="#PiedrasNegras | Confirman asesinato de un sexagenario en la colonia Morelos",
            url="https://example.com/asesinato",
            summary="La necropsia confirmó la causa de muerte; salió en una bicicleta y hallaron un gato cerca.",
            tags=["Facebook", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertGreaterEqual(s, 65)

    def test_collective_fatal_bus_crash_is_critical(self):
        it = Item(
            uid="t_crash_fatal",
            source="Web RSS — Saltillo",
            title="Impacto frontal de autobús contra tráiler deja 5 muertos y 11 lesionados en la Saltillo-Zacatecas",
            url="https://example.com/choque",
            summary="Cuerpos de rescate acuden al accidente vial múltiple en carretera a Saltillo.",
            tags=["WebRSS", "Coahuila", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertGreaterEqual(s, 85)

    def test_whatsapp_feature_news_not_cyber_alert(self):
        it = Item(
            uid="t_wa_plus",
            source="Web RSS — Tech",
            title="¿Fotos en calidad original en WhatsApp? Llega en pruebas para WhatsApp Plus",
            url="https://example.com/wa-plus",
            summary="Nueva función en fase de pruebas para enviar imágenes sin compresión.",
            tags=["WebRSS", "Ciberseguridad", "cyber_intel"],
        )
        s = score_item(it, {})
        self.assertLessEqual(s, 30)

    def test_police_charity_event_not_critical(self):
        it = Item(
            uid="t_pcc_joy",
            source="Facebook — Coahuila",
            title="Elementos de la Policía Civil Coahuila llevan alegría a los niños de la Escuela",
            url="https://example.com/pcc",
            summary="Policía estatal entrega juguetes y realiza actividad comunitaria en Saltillo.",
            tags=["Facebook", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertLess(s, 68)

    def test_armed_robbery_and_blade_robbery_boosted(self):
        it = Item(
            uid="t_armed_rob",
            source="Web RSS — Torreón",
            title="Sujetos Armados Asaltan Sindicato del Ayuntamiento en Torreón, Coahuila",
            url="https://example.com/asalto",
            summary="Movilización policiaca tras asalto a mano armada en Torreón.",
            tags=["WebRSS", "Coahuila", "coahuila_native"],
        )
        self.assertGreaterEqual(score_item(it, {}), 80)

    def test_fire_rescue_vulnerable_victims_boosted(self):
        it = Item(
            uid="t_fire_vuln",
            source="Web RSS — Ramos Arizpe",
            title="Rescatan a mujer embarazada, dos menores y un hombre de incendio en la colonia Analco",
            url="https://example.com/incendio",
            summary="Bomberos logran poner a salvo a familia en Ramos Arizpe, Coahuila.",
            tags=["WebRSS", "Coahuila", "coahuila_native"],
        )
        self.assertGreaterEqual(score_item(it, {}), 76)

    def test_shooting_school_threat_escalates_to_100(self):
        it = Item(
            uid="t_shoot_100",
            source="Noticias Saltillo",
            title="URGENTE: Reportan amenaza de tiroteo en escuela de Saltillo, Coahuila",
            url="https://example.com/tiroteo",
            summary="Autoridades activan código rojo por amenaza de balacera en secundaria de Saltillo.",
            tags=["Facebook", "coahuila_native"],
        )
        s = score_item(it, {})
        self.assertEqual(s, 100)

    def test_unrelated_national_noise_stays_low(self):
        it = Item(
            uid="t_noise",
            source="Revista Global",
            title="Receta tradicional de pasta italiana con albahaca fresca",
            url="https://example.com/pasta",
            summary="Consejos culinarios para cocinar en casa el fin de semana.",
            tags=["Web"],
        )
        s = score_item(it, {})
        self.assertLess(s, 30)


class SourcesCoreTests(unittest.TestCase):
    def test_extract_telegram_channel_handle_supports_direct_and_legacy_rsshub(self):
        self.assertEqual(_extract_telegram_channel_handle("https://t.me/s/CoahuilaAlerta"), "CoahuilaAlerta")
        self.assertEqual(
            _extract_telegram_channel_handle("http://127.0.0.1:18120/telegram/channel/SaltilloVial"),
            "SaltilloVial",
        )
        self.assertEqual(_extract_telegram_channel_handle("https://news.google.com/rss/search?q=saltillo"), "")

    def test_parse_telegram_public_html_extracts_entry_and_image(self):
        sample_html = """
        <div class="tgme_widget_message_wrap">
          <div class="tgme_widget_message" data-post="CoahuilaAlerta/42">
            <a class="tgme_widget_message_photo_wrap" style="background-image:url('https://cdn4.telesco.pe/file/test.jpg')"></a>
            <div class="tgme_widget_message_text">Accidente vial en bulevar Venustiano Carranza Saltillo</div>
            <time datetime="2026-12-18T12:00:00+00:00"></time>
          </div>
        </div>
        """
        entries = _parse_telegram_public_html("CoahuilaAlerta", sample_html, 10)
        self.assertEqual(len(entries), 1)
        self.assertIn("Saltillo", entries[0]["title"])
        self.assertEqual(entries[0]["link"], "https://t.me/CoahuilaAlerta/42")
        self.assertEqual(entries[0]["media_content"][0]["url"], "https://cdn4.telesco.pe/file/test.jpg")

    def test_fetch_rss_entries_accepts_bypass_gnews_sem(self):
        sig = inspect.signature(_fetch_rss_entries)
        self.assertIn("bypass_gnews_sem", sig.parameters)
        self.assertFalse(sig.parameters["bypass_gnews_sem"].default)


class StoreCoreTests(unittest.TestCase):
    def test_pin_manual_score_handled_by_audit_log_and_hourly_24h(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test_state.db")
            st = Store(db_path)
            try:
                it = Item(
                    uid="a" * 64,
                    source="Test Saltillo",
                    title="Operativo preventivo en Saltillo",
                    url="https://example.com/nota-1",
                    summary="Movilización policiaca en zona centro de Saltillo.",
                    tags=["Facebook", "coahuila_native"],
                    image="https://example.com/foto.jpg",
                )
                it.score = 62
                it.axis = "Estatal"
                it.place = "SALTILLO"
                st.save_item(it, channels=[], status="detected")

                # Pin + operator tracking
                self.assertTrue(st.set_item_pinned(it.uid, True, operator="Oficial Ana"))
                pinned_rows = st.list_items(only_pinned=True)
                self.assertEqual(len(pinned_rows), 1)
                self.assertTrue(pinned_rows[0]["pinned"])
                self.assertEqual(pinned_rows[0]["handled_by"], "Oficial Ana")

                # Manual score override
                self.assertTrue(
                    st.set_item_manual_score(
                        it.uid,
                        92,
                        {"alcance": 20, "territorio": 25},
                        ["Ajuste táctico de guardia"],
                        operator="Cmdte. Ruiz",
                    )
                )
                updated = st.get_item(it.uid)
                self.assertEqual(updated["score"], 92)
                self.assertEqual(updated["handled_by"], "Cmdte. Ruiz")
                self.assertIn("Ajuste táctico de guardia", updated["criteria"])

                # Audit log
                st.log_audit_event(it.uid, "Cmdte. Ruiz", "prioridad", "Score 62 -> 92")
                st.log_audit_event(it.uid, "Oficial Ana", "fijada", "Operativo preventivo")
                logs = st.list_audit_log(limit=10)
                self.assertEqual(len(logs), 2)
                self.assertEqual(logs[0]["operator"], "Oficial Ana")

                # Stats hourly_24h buckets
                stats = st.stats()
                self.assertEqual(stats["pinned_count"], 1)
                self.assertEqual(len(stats["hourly_24h"]), 24)
            finally:
                st.close()


if __name__ == "__main__":
    unittest.main()
