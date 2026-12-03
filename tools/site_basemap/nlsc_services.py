# -*- coding: utf-8 -*-
"""國土測繪圖資服務雲（NLSC）免申請服務統一介接模組與 CLI。

涵蓋《國土測繪圖資服務雲免申請服務介接說明表》中與地籍參考、道路交叉口定位、
地形／等高線／坡度（水保檢核）及國土利用現況相關之免申請 API 與圖資服務：

  1. 地籍與行政區參考（免申請）：
     - TownVillagePointQuery / TownVillagePointQuery1：單點查詢地政／戶政行政區
     - ListCounty / ListTown / ListLandSection / ListVillage：代碼與地段清單
     - GetMapVillage：村里邊界向量 KML（可解析為 TWD97 座標）
     - WEB_001 / WEB_002 / WEB_005（go / goland）：國土測繪圖資服務雲直連 URL
     - LAND_OPENDATA（公有地地籍圖）、LANDSECT / LANDSECT2（段籍外圍圖）
  2. 官方道路與交叉路口定位（/idc/）：
     - ListRoadM / TextQueryRoad / ListRoadCross：官方路名與交叉路口座標（免 OSM 限流）
  3. 土木設計基地現況與地形坡度：
     - LandUsePointQuery：單點查詢國土利用現況調查屬性（供設計報告基地現況章節引用）
     - MapLayerInfo：查詢 1/1000 都市計畫地形圖（TOPO01K_*）等圖層清單
     - 原生 TWD97 WMTS（PHOTO3826、EMAP3826、LUIMAP3826）與坡度／等高線／地形圖抓圖

注意：
  - 本模組僅使用國土測繪中心公開免申請服務，不含需授權之私有地完整地籍向量。
  - 所有路徑皆相對解析，不寫死磁碟絕對路徑。
"""
import argparse
import json
import math
import os
import sys
import urllib.parse
import xml.etree.ElementTree as ET

import requests
import urllib3

urllib3.disable_warnings()

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import nlsc  # noqa: E402

API_BASE = "https://api.nlsc.gov.tw"
WEBMAP_BASE = "https://maps.nlsc.gov.tw"
DEFAULT_TIMEOUT = 20

_SESSION = requests.Session()
_SESSION.headers["User-Agent"] = "Mozilla/5.0 (civil-design-workbench)"


def _get_text(url, timeout=DEFAULT_TIMEOUT, session=None):
    sess = session or _SESSION
    r = sess.get(url, timeout=timeout, verify=False)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def _get_json(url, timeout=DEFAULT_TIMEOUT, session=None):
    sess = session or _SESSION
    r = sess.get(url, timeout=timeout, verify=False)
    r.raise_for_status()
    return r.json()


def _parse_xml(xml_text):
    return ET.fromstring(xml_text.strip().encode("utf-8"))


def _xml_children_dict(elem):
    return {
        ch.tag.split("}")[-1]: (ch.text or "").strip()
        for ch in elem
    }


# -----------------------------------------------------------------------------
# 1. 地政／戶政行政區、地段、村里與 KML 向量
# -----------------------------------------------------------------------------
def admin_query(lat, lon, household=False, session=None):
    """COM_001（地政）或 COM_002（戶政）：單點經緯度查行政區。"""
    ep = "TownVillagePointQuery1" if household else "TownVillagePointQuery"
    url = f"{API_BASE}/other/{ep}/{lon}/{lat}/4326"
    xml_text = _get_text(url, session=session)
    if not xml_text.strip():
        return {}
    root = _parse_xml(xml_text)
    return _xml_children_dict(root)


def list_counties(session=None):
    """COM_003：縣市代碼清單 -> [{'countycode', 'countyname'}, ...]"""
    root = _parse_xml(_get_text(f"{API_BASE}/other/ListCounty", session=session))
    return [_xml_children_dict(item) for item in root.findall(".//countyItem")]


def list_towns(county_code, household=False, session=None):
    """COM_004（地政）或 COM_005（戶政）：鄉鎮市區代碼清單。"""
    ep = "ListTown1" if household else "ListTown"
    root = _parse_xml(_get_text(f"{API_BASE}/other/{ep}/{urllib.parse.quote(str(county_code))}", session=session))
    return [_xml_children_dict(item) for item in root.findall(".//townItem")]


def list_sections(county_code, town_code, session=None):
    """COM_006：地段清單 -> [{'office', 'officestr', 'sectcode', 'sectstr'}, ...]"""
    url = f"{API_BASE}/other/ListLandSection/{urllib.parse.quote(str(county_code))}/{urllib.parse.quote(str(town_code))}"
    root = _parse_xml(_get_text(url, session=session))
    return [_xml_children_dict(item) for item in root.findall(".//sectItem")]


def list_villages(county_code, town_code, session=None):
    """COM_007：村里清單 -> [{'villageId', 'villageName'}, ...]"""
    url = f"{API_BASE}/other/ListVillage/{urllib.parse.quote(str(county_code))}/{urllib.parse.quote(str(town_code))}"
    root = _parse_xml(_get_text(url, session=session))
    return [_xml_children_dict(item) for item in root.findall(".//village")]


def get_village_kml(county_code, town_code, village_id, session=None):
    """COM_008：取得村里邊界向量 KML 原文。"""
    url = (
        f"{API_BASE}/other/GetMapVillage/"
        f"{urllib.parse.quote(str(county_code))}/"
        f"{urllib.parse.quote(str(town_code))}/"
        f"{urllib.parse.quote(str(village_id))}"
    )
    return _get_text(url, session=session)


def parse_kml_polygons(kml_text, to_twd97=True):
    """解析 KML 內所有 LinearRing <coordinates> 為多邊形頂點列表（預設轉 TWD97 TM2）。"""
    if not kml_text or not kml_text.strip():
        return []
    root = _parse_xml(kml_text)
    rings = []
    for elem in root.iter():
        if elem.tag.split("}")[-1] == "coordinates" and elem.text:
            pts = []
            for tok in elem.text.strip().split():
                parts = tok.split(",")
                if len(parts) >= 2:
                    lon, lat = float(parts[0]), float(parts[1])
                    if to_twd97:
                        e, n = nlsc.to97.transform(lon, lat)
                        pts.append((round(e, 3), round(n, 3)))
                    else:
                        pts.append((lon, lat))
            if len(pts) >= 3:
                rings.append(pts)
    return rings


def _norm_city(s):
    return (s or "").strip().replace("台", "臺")


def resolve_county_town(county_or_name, town_or_name=None, session=None):
    """將縣市／鄉鎮市區中文名稱或代碼解析為地政代碼 (county_code, town_code)。"""
    c_in = _norm_city(county_or_name)
    counties = list_counties(session=session)
    c_code = None
    for c in counties:
        if c.get("countycode", "").upper() == c_in.upper() or _norm_city(c.get("countyname")) == c_in:
            c_code = c["countycode"]
            break
    if not c_code:
        for c in counties:
            if c_in and c_in in _norm_city(c.get("countyname")):
                c_code = c["countycode"]
                break
    if not c_code:
        raise ValueError(f"找不到縣市：{county_or_name}")
    if not town_or_name:
        return c_code, None
    t_in = _norm_city(town_or_name)
    towns = list_towns(c_code, household=False, session=session)
    t_code = None
    for t in towns:
        if t.get("towncode", "").upper() == t_in.upper() or _norm_city(t.get("townname")) == t_in:
            t_code = t["towncode"]
            break
    if not t_code:
        for t in towns:
            if t_in and t_in in _norm_city(t.get("townname")):
                t_code = t["towncode"]
                break
    if not t_code:
        raise ValueError(f"在縣市 {c_code} 中找不到鄉鎮市區：{town_or_name}")
    return c_code, t_code


# -----------------------------------------------------------------------------
# 2. 官方道路與交叉路口定位（COM_014 ~ COM_016）
# -----------------------------------------------------------------------------
def list_roads(county_code, town_code, session=None):
    """COM_014：查詢鄉鎮市區主要道路列表。"""
    url = f"{API_BASE}/idc/ListRoadM/{urllib.parse.quote(str(county_code))}/{urllib.parse.quote(str(town_code))}"
    root = _parse_xml(_get_text(url, session=session))
    return [(el.text or "").strip() for el in root.findall(".//name") if (el.text or "").strip()]


def search_roads(county_code, keyword, session=None):
    """COM_015：以關鍵字查詢縣市道路清單 -> [{'name', 'townCode', 'townName'}, ...]"""
    url = f"{API_BASE}/idc/TextQueryRoad/{urllib.parse.quote(str(county_code))}/{urllib.parse.quote(str(keyword))}"
    root = _parse_xml(_get_text(url, session=session))
    return [_xml_children_dict(item) for item in root.findall(".//road")]


def list_road_cross(county_code, town_code, road_name, session=None):
    """COM_016：查詢指定道路之所有交叉路口與 WGS84/TWD97 座標。"""
    url = (
        f"{API_BASE}/idc/ListRoadCross/"
        f"{urllib.parse.quote(str(county_code))}/"
        f"{urllib.parse.quote(str(town_code))}/"
        f"{urllib.parse.quote(str(road_name))}"
    )
    xml_text = _get_text(url, session=session)
    if not xml_text.strip():
        return []
    root = _parse_xml(xml_text)
    out = []
    for item in root.findall(".//crossRoad"):
        d = _xml_children_dict(item)
        try:
            lon = float(d["x"])
            lat = float(d["y"])
            e, n = nlsc.to97.transform(lon, lat)
            out.append({
                "name": d.get("name", ""),
                "lat": round(lat, 7),
                "lon": round(lon, 7),
                "E": round(e, 3),
                "N": round(n, 3),
            })
        except (KeyError, ValueError):
            continue
    return out


def find_intersection(county_or_name, town_or_name, road1, road2=None, session=None):
    """官方交叉路口定位（支援中文縣市／鄉鎮區名稱或代碼）。
    若提供 road2，優先完全比對，其次子字串比對；省略 road2 則回傳整條路所有路口。
    """
    c_code, t_code = resolve_county_town(county_or_name, town_or_name, session=session)
    crosses = list_road_cross(c_code, t_code, road1, session=session)
    if not road2:
        return {"county": c_code, "town": t_code, "road": road1, "matches": crosses}
    key = road2.strip()
    exact = [x for x in crosses if x["name"] == key]
    if exact:
        return {"county": c_code, "town": t_code, "road": road1, "query": road2, "matches": exact}
    sub = [x for x in crosses if key in x["name"] or x["name"] in key]
    return {"county": c_code, "town": t_code, "road": road1, "query": road2, "matches": sub}


# -----------------------------------------------------------------------------
# 3. 國土利用現況、1/1000 都市計畫地形圖清單與圖臺直連 URL
# -----------------------------------------------------------------------------
def land_use_query(lat, lon, session=None):
    """COM_017：單點查詢國土利用現況調查成果圖屬性（年份、一二三級分類）。"""
    url = f"{API_BASE}/other/LandUsePointQuery/{lon}/{lat}/4326"
    xml_text = _get_text(url, session=session)
    if not xml_text.strip():
        return {}
    root = _parse_xml(xml_text)
    item = root.find(".//ITEM")
    return _xml_children_dict(item) if item is not None else _xml_children_dict(root)


def list_topo01k(keyword=None, session=None):
    """COM_013（MapLayerInfo）：列出免申請 1/1000 都市計畫地形圖（TOPO01K_*）。"""
    rows = _get_json(f"{API_BASE}/other/MapLayerInfo", session=session)
    kw = _norm_city(keyword) if keyword else ""
    out = []
    for row in rows:
        code = (row.get("layerCode") or "").strip()
        name = (row.get("layerName") or "").strip()
        if not code.upper().startswith("TOPO01K"):
            continue
        if kw and kw not in _norm_city(name) and kw.upper() not in code.upper():
            continue
        out.append({"layerCode": code, "layerName": name})
    out.sort(key=lambda x: x["layerCode"])
    return out


def webmap_url(lat, lon, zoom=18, basemap="PHOTO2_B", overlay="DMAPS"):
    """WEB_001 / WEB_002：產生國土測繪圖資服務雲直連 URL（預設正射影像疊地籍圖）。"""
    parts = [WEBMAP_BASE, "go", f"{lon:.7f}", f"{lat:.7f}", str(int(zoom))]
    if basemap:
        parts.append(basemap)
        if overlay:
            parts.append(overlay)
    return "/".join(parts)


def parcel_webmap_url(county_code, parno, basemap="PHOTO2_B", overlay="DMAPS"):
    """WEB_005（goland）：產生開啟圖臺並將指定地號著色的直連 URL。
    parno 格式：4 碼段代碼 + 8 碼地號（如 '201303420000'），多筆以逗號分隔。
    """
    parts = [WEBMAP_BASE, "goland", str(county_code).upper(), str(parno).strip()]
    if basemap:
        parts.append(basemap)
        if overlay:
            parts.append(overlay)
    return "/".join(parts)


def site_profile(lat, lon, include_topo=True, session=None):
    """土木設計基地現況一鍵查詢：TWD97、地政/戶政行政區、國土利用現況、圖臺連結、同區 1/1000 地形圖。"""
    e, n = nlsc.to97.transform(lon, lat)
    adm_land = {}
    adm_hh = {}
    lu = {}
    topo_hits = []
    try:
        adm_land = admin_query(lat, lon, household=False, session=session)
    except Exception:
        pass
    try:
        adm_hh = admin_query(lat, lon, household=True, session=session)
    except Exception:
        pass
    try:
        lu = land_use_query(lat, lon, session=session)
    except Exception:
        pass
    if include_topo and adm_land.get("townName"):
        try:
            town_short = adm_land["townName"].rstrip("區鄉鎮市")
            topo_hits = list_topo01k(keyword=town_short, session=session)
        except Exception:
            pass
    return {
        "wgs84": {"lat": round(lat, 7), "lon": round(lon, 7)},
        "twd97": {"E": round(e, 3), "N": round(n, 3), "epsg": 3826},
        "admin_land": adm_land,
        "admin_household": adm_hh,
        "land_use": lu,
        "webmap_url_dmaps": webmap_url(lat, lon, zoom=18, basemap="PHOTO2_B", overlay="DMAPS"),
        "webmap_url_emap": webmap_url(lat, lon, zoom=18, basemap="EMAP_B", overlay="LANDSECT"),
        "topo01k_candidates": topo_hits,
    }


# -----------------------------------------------------------------------------
# 4. CLI 入口
# -----------------------------------------------------------------------------
def _build_parser():
    ap = argparse.ArgumentParser(
        description="國土測繪中心（NLSC）免申請圖資與開放 API 統一工具"
    )
    sp = ap.add_subparsers(dest="cmd", required=True)

    p_prof = sp.add_parser("profile", help="查詢基地現況（TWD97、行政區、國土利用、圖臺連結、1/1000 地形圖）")
    p_prof.add_argument("--lat", type=float, required=True)
    p_prof.add_argument("--lon", type=float, required=True)
    p_prof.add_argument("--no-topo", action="store_true", help="略過 MapLayerInfo 1/1000 地形圖比對")

    p_int = sp.add_parser("intersection", help="官方交叉路口精準定位（ListRoadCross）")
    p_int.add_argument("--county", required=True, help="縣市名稱或代碼（如 臺中市 或 B）")
    p_int.add_argument("--town", required=True, help="鄉鎮市區名稱或代碼（如 大雅區 或 B18）")
    p_int.add_argument("--road", required=True, help="主要路名（如 大林路）")
    p_int.add_argument("--cross", default=None, help="交叉路名關鍵字（省略則列出全部路口）")

    p_sec = sp.add_parser("sections", help="查詢地段代碼清單（ListLandSection）")
    p_sec.add_argument("--county", required=True)
    p_sec.add_argument("--town", required=True)
    p_sec.add_argument("--filter", default=None, help="段名關鍵字篩選")

    p_vil = sp.add_parser("villages", help="查詢村里清單或下載村里邊界 KML")
    p_vil.add_argument("--county", required=True)
    p_vil.add_argument("--town", required=True)
    p_vil.add_argument("--kml-id", default=None, help="指定 villageId 下載 KML")
    p_vil.add_argument("--out", default=None, help="KML 輸出路徑")

    p_topo = sp.add_parser("topo01k", help="查詢免申請 1/1000 都市計畫地形圖圖層代號")
    p_topo.add_argument("--filter", default=None, help="關鍵字篩選（如 大雅、臺中）")

    p_fetch = sp.add_parser("fetch", help="抓取指定 NLSC 圖層並存成 TWD97 影像＋World File")
    p_fetch.add_argument("--layer", required=True, help="預設鍵名（如 photo3826、slope30、contour、landsect、b5000）或原始圖層代號（如 TOPO01K_B24）")
    p_fetch.add_argument("--lat", type=float, required=True)
    p_fetch.add_argument("--lon", type=float, required=True)
    p_fetch.add_argument("--width", type=float, default=200.0, help="東西向寬度（公尺）")
    p_fetch.add_argument("--height", type=float, default=200.0, help="南北向高度（公尺）")
    p_fetch.add_argument("--res", type=float, default=0.25, help="每像素公尺數")
    p_fetch.add_argument("--z", type=int, default=None, help="手動指定 WMTS 縮放層級")
    p_fetch.add_argument("--out", required=True, help="輸出影像路徑（.png 或 .jpg）")

    p_url = sp.add_parser("weburl", help="產生國土測繪圖資服務雲直連 URL（go / goland）")
    p_url.add_argument("--lat", type=float, default=None)
    p_url.add_argument("--lon", type=float, default=None)
    p_url.add_argument("--zoom", type=int, default=18)
    p_url.add_argument("--county", default=None, help="地號模式：縣市代碼（如 B）")
    p_url.add_argument("--parno", default=None, help="地號模式：4碼段碼+8碼地號（多筆逗號分隔）")
    p_url.add_argument("--basemap", default="PHOTO2_B")
    p_url.add_argument("--overlay", default="DMAPS")

    sp.add_parser("presets", help="列出所有內建免申請圖層預設鍵名")
    return ap


def main(argv=None):
    ap = _build_parser()
    a = ap.parse_args(argv)

    if a.cmd == "presets":
        print(json.dumps(nlsc.LAYER_PRESETS, ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "profile":
        print(json.dumps(site_profile(a.lat, a.lon, include_topo=not a.no_topo), ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "intersection":
        print(json.dumps(find_intersection(a.county, a.town, a.road, a.cross), ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "sections":
        c_code, t_code = resolve_county_town(a.county, a.town)
        secs = list_sections(c_code, t_code)
        if a.filter:
            secs = [s for s in secs if a.filter in s.get("sectstr", "") or a.filter in s.get("sectcode", "")]
        print(json.dumps({"county": c_code, "town": t_code, "count": len(secs), "sections": secs}, ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "villages":
        c_code, t_code = resolve_county_town(a.county, a.town)
        if a.kml_id:
            kml = get_village_kml(c_code, t_code, a.kml_id)
            if a.out:
                os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
                with open(a.out, "w", encoding="utf-8") as f:
                    f.write(kml)
                rings = parse_kml_polygons(kml, to_twd97=True)
                print(json.dumps({"saved": a.out, "rings": len(rings), "bytes": len(kml.encode("utf-8"))}, ensure_ascii=False))
            else:
                print(kml)
        else:
            vils = list_villages(c_code, t_code)
            print(json.dumps({"county": c_code, "town": t_code, "count": len(vils), "villages": vils}, ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "topo01k":
        hits = list_topo01k(keyword=a.filter)
        print(json.dumps({"count": len(hits), "layers": hits}, ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "fetch":
        ce, cn = nlsc.to97.transform(a.lon, a.lat)
        e0, e1 = ce - a.width / 2.0, ce + a.width / 2.0
        n0, n1 = cn - a.height / 2.0, cn + a.height / 2.0
        img, spec = nlsc.fetch_preset(a.layer, e0, n0, e1, n1, a.res, z=a.z)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        if a.out.lower().endswith((".jpg", ".jpeg")):
            img.convert("RGB").save(a.out, quality=92)
        else:
            img.save(a.out)
        wf = nlsc.write_world_file(a.out, e0, n1, a.res)
        print(json.dumps({
            "saved": a.out,
            "world_file": wf,
            "layer": spec["layer"],
            "source": spec["source"],
            "size_px": list(img.size),
            "extent_twd97": {"E0": round(e0, 3), "N0": round(n0, 3), "E1": round(e1, 3), "N1": round(n1, 3)},
            "res_m": a.res,
        }, ensure_ascii=False, indent=2))
        return 0

    if a.cmd == "weburl":
        if a.county and a.parno:
            print(parcel_webmap_url(a.county, a.parno, basemap=a.basemap, overlay=a.overlay))
        elif a.lat is not None and a.lon is not None:
            print(webmap_url(a.lat, a.lon, zoom=a.zoom, basemap=a.basemap, overlay=a.overlay))
        else:
            ap.error("weburl 需提供 (--lat 與 --lon) 或 (--county 與 --parno)")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
