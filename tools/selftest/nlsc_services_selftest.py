# -*- coding: utf-8 -*-
"""NLSC 免申請圖資與開放 API 模組離線自測（不需連網，全部以 mock session 驗證）。
另可加 `--live` 參數針對真實 NLSC 端點執行線上冒煙驗證。
"""
import argparse
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SB_DIR = os.path.join(ROOT, "tools", "site_basemap")
if SB_DIR not in sys.path:
    sys.path.insert(0, SB_DIR)

import nlsc  # noqa: E402
import nlsc_services  # noqa: E402


class _FakeResp:
    def __init__(self, text="", status=200, json_obj=None):
        self.text = text
        self.status_code = status
        self._json = json_obj
        self.encoding = "utf-8"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


class _FakeSession:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, timeout=20, verify=False, **kwargs):
        self.calls.append(url)
        for prefix, resp in self.routes:
            if prefix in url:
                return resp
        return _FakeResp("", status=404)


class TestNlscCore(unittest.TestCase):
    def test_twd97_px_matches_z13_daya(self):
        # 2026-12-03 實測：大雅區大林路321巷交叉口 (214634.562, 2682341.712) 落於 z13 col=2430, row=4689
        px, py = nlsc.twd97_px(214634.562, 2682341.712, 13)
        self.assertEqual(int(px // 256), 2430)
        self.assertEqual(int(py // 256), 4689)
        with self.assertRaises(ValueError):
            nlsc.twd97_px(214634.562, 2682341.712, 99)

    def test_resolve_layer_spec(self):
        s1 = nlsc.resolve_layer_spec("photo3826")
        self.assertEqual(s1["layer"], "PHOTO3826")
        self.assertEqual(s1["source"], "wmts97")
        s2 = nlsc.resolve_layer_spec("slope30")
        self.assertEqual(s2["layer"], "MOI_SLOPEP_GT30_2")
        s3 = nlsc.resolve_layer_spec("topo01k:TOPO01K_B24")
        self.assertEqual(s3["layer"], "TOPO01K_B24")
        self.assertEqual(s3["z"], 18)

    def test_write_world_file(self):
        with tempfile.TemporaryDirectory() as td:
            p_png = os.path.join(td, "test.png")
            wf = nlsc.write_world_file(p_png, 214600.0, 2682400.0, 0.25)
            self.assertTrue(wf.endswith(".pgw"))
            lines = open(wf, encoding="utf-8").read().strip().splitlines()
            self.assertEqual(len(lines), 6)
            self.assertAlmostEqual(float(lines[0]), 0.25)
            self.assertAlmostEqual(float(lines[3]), -0.25)
            self.assertAlmostEqual(float(lines[4]), 214600.125)
            self.assertAlmostEqual(float(lines[5]), 2682399.875)


class TestNlscServicesOffline(unittest.TestCase):
    def _mock_session(self):
        return _FakeSession([
            ("/other/ListCounty", _FakeResp(
                "<countyItems><countyItem><countycode>B</countycode><countyname>臺中市</countyname></countyItem></countyItems>"
            )),
            ("/other/ListTown/B", _FakeResp(
                "<townItems><townItem><towncode>B18</towncode><townname>大雅區</townname></townItem></townItems>"
            )),
            ("/other/ListLandSection/B/B18", _FakeResp(
                "<sectItems><sectItem><office>BH</office><officestr>雅潭</officestr>"
                "<sectcode>7001</sectcode><sectstr>員林段</sectstr></sectItem></sectItems>"
            )),
            ("/other/TownVillagePointQuery1/", _FakeResp(
                "<townVillageItem><ctyCode>66000</ctyCode><ctyName>臺中市</ctyName>"
                "<townCode>66000180</townCode><townName>大雅區</townName><villageName>員林里</villageName></townVillageItem>"
            )),
            ("/other/TownVillagePointQuery/", _FakeResp(
                "<townVillageItem><ctyCode>B</ctyCode><ctyName>臺中市</ctyName>"
                "<townCode>B18</townCode><townName>大雅區</townName><villageName>員林里</villageName></townVillageItem>"
            )),
            ("/other/LandUsePointQuery/", _FakeResp(
                "<root><ITEM><YEAR>112</YEAR><Lcode_C1>03</Lcode_C1><Lname_C1>交通利用土地</Lname_C1>"
                "<Lcode_C2>0305</Lcode_C2><Lname_C2>道路</Lname_C2></ITEM></root>"
            )),
            ("/other/MapLayerInfo", _FakeResp(json_obj=[
                {"layerCode": "TOPO01K_B24", "layerName": "臺中市大雅都市計畫(97年)"},
                {"layerCode": "EMAP", "layerName": "臺灣通用電子地圖"},
            ])),
            ("/idc/ListRoadCross/B/B18/", _FakeResp(
                "<crossRoads><crossRoad><name>大林路321巷</name><x>120.6517349</x><y>24.2462728</y></crossRoad>"
                "<crossRoad><name>大林路120巷</name><x>120.6445427</x><y>24.2349091</y></crossRoad></crossRoads>"
            )),
            ("/other/GetMapVillage/B/B18/66000180005", _FakeResp(
                '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><Polygon><outerBoundaryIs>'
                '<LinearRing><coordinates>120.65,24.24,0 120.66,24.24,0 120.66,24.25,0 120.65,24.24,0</coordinates>'
                '</LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>'
            )),
        ])

    def test_find_intersection_chinese_names(self):
        sess = self._mock_session()
        res = nlsc_services.find_intersection("台中市", "大雅區", "大林路", "321巷", session=sess)
        self.assertEqual(res["county"], "B")
        self.assertEqual(res["town"], "B18")
        self.assertEqual(len(res["matches"]), 1)
        m = res["matches"][0]
        self.assertEqual(m["name"], "大林路321巷")
        self.assertAlmostEqual(m["E"], 214634.562, places=0)
        self.assertAlmostEqual(m["N"], 2682341.712, places=0)

    def test_site_profile_and_urls(self):
        sess = self._mock_session()
        prof = nlsc_services.site_profile(24.2462728, 120.6517349, session=sess)
        self.assertEqual(prof["admin_land"]["townName"], "大雅區")
        self.assertEqual(prof["land_use"]["Lname_C1"], "交通利用土地")
        self.assertEqual(len(prof["topo01k_candidates"]), 1)
        self.assertEqual(prof["topo01k_candidates"][0]["layerCode"], "TOPO01K_B24")
        self.assertIn("https://maps.nlsc.gov.tw/go/120.6517349/24.2462728/18/PHOTO2_B/DMAPS", prof["webmap_url_dmaps"])
        purl = nlsc_services.parcel_webmap_url("B", "201303420000")
        self.assertEqual(purl, "https://maps.nlsc.gov.tw/goland/B/201303420000/PHOTO2_B/DMAPS")

    def test_sections_and_kml_parse(self):
        sess = self._mock_session()
        secs = nlsc_services.list_sections("B", "B18", session=sess)
        self.assertEqual(secs[0]["sectstr"], "員林段")
        kml = nlsc_services.get_village_kml("B", "B18", "66000180005", session=sess)
        rings = nlsc_services.parse_kml_polygons(kml, to_twd97=True)
        self.assertEqual(len(rings), 1)
        self.assertGreaterEqual(len(rings[0]), 4)
        self.assertGreater(rings[0][0][0], 200000.0)

    def test_cli_help_smoke(self):
        for rel in (
            "tools/site_basemap/nlsc_services.py",
            "tools/site_basemap/site_basemap.py",
            "tools/cadastral/make_cadastral_map.py",
        ):
            p = subprocess.run([sys.executable, os.path.join(ROOT, rel), "-h"],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0, f"{rel} -h failed: {p.stderr}")


def _run_live_smoke():
    prof = nlsc_services.site_profile(24.2462728, 120.6517349)
    assert prof["admin_land"].get("townName") == "大雅區", prof
    assert prof["land_use"].get("Lcode_C1"), prof
    rc = nlsc_services.find_intersection("臺中市", "大雅區", "大林路", "大林路120巷")
    assert rc["matches"], rc
    print("LIVE SMOKE OK:", prof["admin_land"]["townName"], prof["land_use"].get("Lname_C1"),
          "| cross:", rc["matches"][0]["name"], "| topo01k:", len(prof["topo01k_candidates"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="額外執行線上 NLSC 真實端點冒煙測試")
    args, rest = ap.parse_known_args()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    if not res.wasSuccessful():
        sys.exit(1)
    if args.live:
        _run_live_smoke()
