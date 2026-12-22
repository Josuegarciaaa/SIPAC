import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
SIPAC_DIR = ROOT_DIR / "sipac"
if str(SIPAC_DIR) not in sys.path:
    sys.path.insert(0, str(SIPAC_DIR))

import api
from models import Item
from sources import _build_fb_gnews_fallback_url
from store import Store


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = os.path.join(self._tmp.name, "api_test.db")
        self.test_cfg = {
            "database": self.db_path,
            "auto_scan_seconds": 3600,
            "media_cache_keep_days": 10,
            "sources": {"rss": [], "facebook_pages": []},
        }
        st = Store(self.db_path)
        it = Item(
            uid="b" * 64,
            source="Test Coahuila",
            title="Operativo coordinado en Saltillo Coahuila",
            url="https://example.com/op-saltillo",
            summary="Despliegue preventivo en el centro de Saltillo.",
            tags=["Facebook", "coahuila_native"],
            image="https://example.com/op.jpg",
        )
        it.score = 88
        it.axis = "Estatal"
        it.place = "SALTILLO"
        st.save_item(it, channels=[], status="detected")
        st.set_item_pinned(it.uid, True, operator="CmdteTest")
        st.log_audit_event(it.uid, "CmdteTest", "fijada", "Operativo coordinado")
        st.close()

        api._invalidate_stats_cache()
        self._p_cfg = patch.object(api, "_load_cfg", return_value=self.test_cfg)
        self._p_cfg.start()
        self.client = TestClient(api.app, base_url="http://127.0.0.1:8000")

    def tearDown(self):
        try:
            self.client.close()
        except Exception:
            pass
        self._p_cfg.stop()
        api._invalidate_stats_cache()
        # Close pooled read connection pointing at temp dir so Windows can delete it cleanly
        tl_st = getattr(api._READ_STORE_TLS, "store", None)
        if tl_st is not None:
            try:
                tl_st.c.close()
            except Exception:
                pass
            api._READ_STORE_TLS.store = None
            api._READ_STORE_TLS.db_path = None
        try:
            from store import _SHARED_WRITERS, _SHARED_WRITERS_LOCK
            with _SHARED_WRITERS_LOCK:
                sw = _SHARED_WRITERS.pop(os.path.abspath(self.db_path), None)
            if sw is not None:
                sw.c.close()
        except Exception:
            pass
        self._tmp.cleanup()

    def test_stats_items_and_audit_log(self):
        r_st = self.client.get("/api/stats")
        self.assertEqual(r_st.status_code, 200)
        js = r_st.json()
        self.assertIn("spikes", js)
        self.assertIn("ai_pending_count", js)

        r_it = self.client.get("/api/items?limit=5&has_image=false")
        self.assertEqual(r_it.status_code, 200)
        items = r_it.json().get("items") or []
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["handled_by"], "CmdteTest")

        r_al = self.client.get("/api/audit-log?limit=10")
        self.assertEqual(r_al.status_code, 200)
        self.assertEqual(len(r_al.json().get("items") or []), 1)

    def test_shift_handover_csv_and_html_no_pdf(self):
        r_csv = self.client.get("/api/shift-handover?format=csv&hours=12")
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
        self.assertIn("FIJADA", r_csv.text)
        self.assertIn("CmdteTest", r_csv.text)

        r_html = self.client.get("/api/shift-handover?format=html&hours=12")
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers.get("content-type", ""))
        self.assertIn("Acta de Relevo de Turno", r_html.text)

    def test_security_invalid_uid_and_pin_flow(self):
        r_bad = self.client.post("/api/items/not-a-valid-uid/pin", json={"pinned": True})
        self.assertEqual(r_bad.status_code, 400)

        r_probe = self.client.get("/api/items?q=../../etc/passwd")
        self.assertEqual(r_probe.status_code, 403)

        r_ps = self.client.get("/api/security/pin-status")
        self.assertEqual(r_ps.status_code, 200)
        self.assertFalse(r_ps.json()["enabled"])

        r_set = self.client.post("/api/security/operator-pin", json={"enabled": True, "pin": "4321"})
        self.assertEqual(r_set.status_code, 200)
        self.assertTrue(r_set.json()["enabled"])

        r_bad_pin = self.client.post("/api/security/verify-pin", json={"pin": "0000"})
        self.assertEqual(r_bad_pin.status_code, 403)
        r_ok_pin = self.client.post("/api/security/verify-pin", json={"pin": "4321"})
        self.assertEqual(r_ok_pin.status_code, 200)

        # Clean disable
        r_off = self.client.post("/api/security/operator-pin", json={"enabled": False, "pin": ""})
        self.assertEqual(r_off.status_code, 200)
        self.assertFalse(r_off.json()["enabled"])

    def test_fb_gnews_fallback_url_builder(self):
        u1 = _build_fb_gnews_fallback_url({"name": "Facebook — La Rancherita del Aire (Piedras Negras)", "tags": ["Facebook"]})
        self.assertIn("news.google.com/rss/search?q=", u1)
        self.assertIn("when%3A14d", u1)
        u2 = _build_fb_gnews_fallback_url({"name": "Facebook — Policía Cibernética Chiapas", "tags": ["Facebook", "ciberneticas_mx"]})
        self.assertNotIn("Coahuila", u2)

    def test_reputational_filter_and_stats_count(self):
        st = Store(self.db_path)
        it_rep = Item(
            uid="c" * 64,
            source="Facebook — La Censura Coahuila",
            title="Denuncian abuso policial y corrupción en Saltillo, Coahuila",
            url="https://example.com/rep-saltillo",
            summary="Vecinos exigen renuncia de mandos.",
            tags=["Facebook", "coahuila_native"],
        )
        it_rep.score = 92
        it_rep.axis = "Estatal"
        it_rep.place = "SALTILLO"
        it_rep.criteria = ["Alcance: Colectivo", "Alerta Reputacional: SSP/Mandos"]
        st.save_item(it_rep, channels=[], status="detected")
        st.close()

        api._invalidate_stats_cache()
        r_st = self.client.get("/api/stats")
        self.assertEqual(r_st.status_code, 200)
        self.assertEqual(r_st.json().get("reputational_count"), 1)

        r_rep = self.client.get("/api/items?only_reputational=true&limit=10")
        self.assertEqual(r_rep.status_code, 200)
        items = r_rep.json().get("items") or []
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["uid"], "c" * 64)


if __name__ == "__main__":
    unittest.main()
