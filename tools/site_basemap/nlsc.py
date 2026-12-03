"""國土測繪中心 WMTS（Web Mercator / 原生 TWD97-121）與 WMS 抓圖模組。
踩坑見 docs\\踩坑紀錄.md C 節；免申請圖層清單見 docs\\NLSC免申請圖資服務整合.md。
"""
import io
import os
import time
import numpy as np
import requests
from PIL import Image
from pyproj import Transformer

to97 = Transformer.from_crs(4326, 3826, always_xy=True)
from97 = Transformer.from_crs(3826, 4326, always_xy=True)
S = requests.Session()
S.headers["User-Agent"] = "civil-design-basemap/1.0"

# 原生 TWD97 TM2 (EPSG:3826) WMTS TileMatrixSet=default028mm 參數
# 來源：https://wmts.nlsc.gov.tw/97/wmts/1.0.0/WMTSCapabilities.xml
TWD97_ORIGIN_E = 50000.0
TWD97_ORIGIN_N = 3000000.0
# z=0..13 對應 ScaleDenominator（像素地面解析度 = scale * 0.00028 m）
TWD97_SCALES = {
    0: 11811779.57593862,
    1: 9449423.660750896,
    2: 4724711.830375448,
    3: 2362355.915187724,
    4: 1181177.957593862,
    5: 472471.1830375448,
    6: 236235.5915187724,
    7: 118117.7957593862,
    8: 47247.11830375448,
    9: 23623.55915187724,
    10: 11811.77957593862,
    11: 4724.711830375448,
    12: 2362.355915187724,
    13: 944.9423660750896,
}

# 常用免申請圖層預設表（鍵名 → 設定字典）
# source: "wmts" (3857→3826), "wmts97" (原生 3826), "wms" (原生 3826)
LAYER_PRESETS = {
    # 基礎底圖與原生 TWD97 圖磚
    "photo2": {
        "layer": "PHOTO2", "source": "wmts", "z": 19, "mode": "RGB",
        "dxf_layer": "00_正射影像_NLSC", "ext": ".jpg",
        "desc": "臺灣通用電子地圖正射影像（Web Mercator 重投影）",
    },
    "photo3826": {
        "layer": "PHOTO3826", "source": "wmts97", "z": 13, "mode": "RGB",
        "dxf_layer": "00_正射影像_TWD97", "ext": ".jpg",
        "desc": "臺灣通用正射影像 TWD97-121 原生圖磚（無 Mercator 變形）",
    },
    "emap3826": {
        "layer": "EMAP3826", "source": "wmts97", "z": 13, "mode": "RGB",
        "dxf_layer": "02_電子地圖_TWD97", "ext": ".png",
        "desc": "臺灣通用電子地圖 TWD97-121 原生圖磚",
    },
    "luimap3826": {
        "layer": "LUIMAP3826", "source": "wmts97", "z": 13, "mode": "RGBA",
        "dxf_layer": "06_國土利用現況_TWD97", "ext": ".png",
        "desc": "國土利用現況調查成果圖 TWD97-121 原生圖磚",
    },
    # 地籍相關（免申請）
    "land_opendata": {
        "layer": "LAND_OPENDATA", "source": "wmts", "z": 19, "mode": "RGBA",
        "dxf_layer": "01_公有地地籍影像", "ext": ".png",
        "desc": "公有土地地籍圖（僅含公有地）",
    },
    "landsect": {
        "layer": "LANDSECT", "source": "wmts", "z": 18, "mode": "RGBA",
        "dxf_layer": "03_段籍圖影像_NLSC", "ext": ".png",
        "desc": "地段外圍圖（段籍圖）",
    },
    "landsect2": {
        "layer": "LANDSECT2", "source": "wmts", "z": 18, "mode": "RGBA",
        "dxf_layer": "03_段籍圖類別_NLSC", "ext": ".png",
        "desc": "地段外圍圖（測量類別）",
    },
    "landoffice": {
        "layer": "LandOffice", "source": "wmts", "z": 15, "mode": "RGBA",
        "dxf_layer": "03_地政事務所轄區", "ext": ".png",
        "desc": "地政事務所轄區圖",
    },
    # 地形、等高線與水保坡度（土木邊坡／擋土牆／排水實用）
    "b5000": {
        "layer": "B5000", "source": "wmts", "z": 17, "mode": "RGBA",
        "dxf_layer": "04_基本地形圖_B5000", "ext": ".png",
        "desc": "1/5000 基本地形圖（全國最新）",
    },
    "contour": {
        "layer": "MOI_CONTOUR_2", "source": "wmts", "z": 17, "mode": "RGBA",
        "dxf_layer": "05_等高線圖_NLSC", "ext": ".png",
        "desc": "等高線圖（2010-2015）",
    },
    "slope30": {
        "layer": "MOI_SLOPEP_GT30_2", "source": "wmts", "z": 17, "mode": "RGBA",
        "dxf_layer": "05_坡度30%以上_NLSC", "ext": ".png",
        "desc": "坡度圖-30%坡（2010-2015，水保／山坡地檢核用）",
    },
    "slope7": {
        "layer": "MOI_SLOPEP_LV7_2", "source": "wmts", "z": 17, "mode": "RGBA",
        "dxf_layer": "05_七級坡度圖_NLSC", "ext": ".png",
        "desc": "坡度圖-7級分類（2010-2015）",
    },
    "hillshade": {
        "layer": "MOI_HILLSHADE", "source": "wmts", "z": 16, "mode": "RGB",
        "dxf_layer": "05_地形陰影圖_NLSC", "ext": ".jpg",
        "desc": "地形陰影圖",
    },
    "aspect": {
        "layer": "MOI_ASPECT", "source": "wmts", "z": 16, "mode": "RGBA",
        "dxf_layer": "05_坡向圖_NLSC", "ext": ".png",
        "desc": "坡向圖",
    },
    "luimap": {
        "layer": "LUIMAP", "source": "wmts", "z": 17, "mode": "RGBA",
        "dxf_layer": "06_國土利用現況_NLSC", "ext": ".png",
        "desc": "國土利用現況調查成果圖（全國最新）",
    },
    "road": {
        "layer": "ROAD", "source": "wmts", "z": 18, "mode": "RGBA",
        "dxf_layer": "07_道路路網影像_NLSC", "ext": ".png",
        "desc": "臺灣通用電子地圖道路路網",
    },
}


def merc_px(lon, lat, z):
    n = 256 * 2 ** z
    return (
        (lon + 180) / 360 * n,
        (1 - np.log(np.tan(np.radians(lat)) + 1 / np.cos(np.radians(lat))) / np.pi) / 2 * n,
    )


def twd97_px(E, N, z):
    """TWD97 TM2 (EPSG:3826) 座標 → NLSC 97/wmts default028mm 全域像素座標 (px, py)。"""
    if z not in TWD97_SCALES:
        raise ValueError(f"不支援的 TWD97 WMTS 層級 z={z}（支援 0~13）")
    px_m = TWD97_SCALES[z] * 0.00028
    return (E - TWD97_ORIGIN_E) / px_m, (TWD97_ORIGIN_N - N) / px_m


def fetch_twd97(layer, z, mode, E0, N0, E1, N1, res, log=print):
    """抓取 Web Mercator WMTS 並逐像素重投影至 TWD97 TM2。
    回傳 PIL 影像，左上角=(E0,N1)，每像素 res 公尺，正北朝上。
    """
    lo, la = from97.transform([E0, E1, E0, E1], [N0, N0, N1, N1])
    px, py = merc_px(np.array(lo), np.array(la), z)
    tx0, tx1 = int(px.min() // 256) - 1, int(px.max() // 256) + 1
    ty0, ty1 = int(py.min() // 256) - 1, int(py.max() // 256) + 1
    bg = (0, 0, 0, 0) if mode == "RGBA" else (255, 255, 255)
    mos = Image.new(mode, ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256), bg)
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            r = None
            for k in range(3):
                try:
                    r = S.get(
                        f"https://wmts.nlsc.gov.tw/wmts/{layer}/default/GoogleMapsCompatible/{z}/{ty}/{tx}",
                        timeout=30,
                    )
                    r.raise_for_status()
                    break
                except Exception:
                    r = None
                    time.sleep(1 + k)
            ct = r.headers.get("Content-Type", "") if r is not None else ""
            if r is not None and r.content and ct.startswith("image/") and "gif" not in ct:
                mos.paste(Image.open(io.BytesIO(r.content)).convert(mode), ((tx - tx0) * 256, (ty - ty0) * 256))
            time.sleep(0.08)
    arr = np.asarray(mos)
    cols, rows = int(round((E1 - E0) / res)), int(round((N1 - N0) / res))
    EE, NN = np.meshgrid(E0 + (np.arange(cols) + 0.5) * res, N1 - (np.arange(rows) + 0.5) * res)
    lon, lat = from97.transform(EE.ravel(), NN.ravel())
    qx, qy = merc_px(np.asarray(lon), np.asarray(lat), z)
    ix = np.clip(np.floor(qx - tx0 * 256).astype(int), 0, arr.shape[1] - 1)
    iy = np.clip(np.floor(qy - ty0 * 256).astype(int), 0, arr.shape[0] - 1)
    log(f"{layer} z{z}: {(tx1 - tx0 + 1) * (ty1 - ty0 + 1)} tiles")
    return Image.fromarray(arr[iy, ix].reshape(rows, cols, -1).squeeze(), mode)


def fetch_twd97_native(layer, z, mode, E0, N0, E1, N1, res, log=print):
    """抓取 NLSC 原生 TWD97-121 WMTS（https://wmts.nlsc.gov.tw/97/wmts），無 Web Mercator 投影變形。
    適用圖層：PHOTO3826、EMAP3826、LUIMAP3826（z=0..13，z=13 約 0.265 m/px）。
    """
    px0, py0 = twd97_px(E0, N1, z)  # 左上角
    px1, py1 = twd97_px(E1, N0, z)  # 右下角
    tx0, tx1 = int(np.floor(px0 / 256.0)), int(np.floor(px1 / 256.0))
    ty0, ty1 = int(np.floor(py0 / 256.0)), int(np.floor(py1 / 256.0))
    bg = (0, 0, 0, 0) if mode == "RGBA" else (255, 255, 255)
    mos = Image.new(mode, ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256), bg)
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            r = None
            for k in range(3):
                try:
                    r = S.get(
                        f"https://wmts.nlsc.gov.tw/97/wmts/{layer}/default/default028mm/{z}/{ty}/{tx}",
                        timeout=30,
                    )
                    r.raise_for_status()
                    break
                except Exception:
                    r = None
                    time.sleep(1 + k)
            ct = r.headers.get("Content-Type", "") if r is not None else ""
            if r is not None and r.content and ct.startswith("image/") and "gif" not in ct:
                mos.paste(Image.open(io.BytesIO(r.content)).convert(mode), ((tx - tx0) * 256, (ty - ty0) * 256))
            time.sleep(0.08)
    arr = np.asarray(mos)
    cols, rows = int(round((E1 - E0) / res)), int(round((N1 - N0) / res))
    EE, NN = np.meshgrid(E0 + (np.arange(cols) + 0.5) * res, N1 - (np.arange(rows) + 0.5) * res)
    qx, qy = twd97_px(EE.ravel(), NN.ravel(), z)
    ix = np.clip(np.floor(qx - tx0 * 256).astype(int), 0, arr.shape[1] - 1)
    iy = np.clip(np.floor(qy - ty0 * 256).astype(int), 0, arr.shape[0] - 1)
    log(f"{layer} (97/wmts) z{z}: {(tx1 - tx0 + 1) * (ty1 - ty0 + 1)} tiles")
    return Image.fromarray(arr[iy, ix].reshape(rows, cols, -1).squeeze(), mode)


def fetch_wms_twd97(layer, mode, E0, N0, E1, N1, res, transparent=True, log=print):
    """直接以 EPSG:3826 呼叫 NLSC WMS GetMap，免重投影。"""
    cols = max(1, int(round((E1 - E0) / res)))
    rows = max(1, int(round((N1 - N0) / res)))
    # WMS 單張上限保護（超過 2048 px 則縮小再放大）
    scale = max(cols, rows) / 2048.0 if max(cols, rows) > 2048 else 1.0
    w_req, h_req = max(1, int(round(cols / scale))), max(1, int(round(rows / scale)))
    params = {
        "SERVICE": "WMS",
        "VERSION": "1.1.1",
        "REQUEST": "GetMap",
        "LAYERS": layer,
        "STYLES": "",
        "SRS": "EPSG:3826",
        "BBOX": f"{E0:.3f},{N0:.3f},{E1:.3f},{N1:.3f}",
        "WIDTH": str(w_req),
        "HEIGHT": str(h_req),
        "FORMAT": "image/png" if mode == "RGBA" else "image/jpeg",
        "TRANSPARENT": "TRUE" if (transparent and mode == "RGBA") else "FALSE",
    }
    r = None
    for k in range(3):
        try:
            r = S.get("https://wms.nlsc.gov.tw/wms", params=params, timeout=30)
            r.raise_for_status()
            break
        except Exception:
            r = None
            time.sleep(1 + k)
    if r is None or not r.headers.get("Content-Type", "").startswith("image/"):
        raise RuntimeError(f"WMS GetMap 失敗（{layer}）")
    img = Image.open(io.BytesIO(r.content)).convert(mode)
    if img.size != (cols, rows):
        img = img.resize((cols, rows), Image.Resampling.BILINEAR)
    log(f"{layer} (WMS EPSG:3826): {w_req}x{h_req} -> {cols}x{rows}")
    return img


def resolve_layer_spec(name):
    """將別名（如 'slope30'、'landsect'）或原始圖層代號（如 'TOPO01K_B24'）解析為標準設定字典。"""
    key = name.strip()
    low = key.lower()
    if low in LAYER_PRESETS:
        return dict(LAYER_PRESETS[low])
    # 支援前綴 'topo01k:TOPO01K_B24' 或直接傳 'TOPO01K_B24'
    if ":" in key:
        _, key = key.split(":", 1)
        key = key.strip()
    up = key.upper()
    if up in ("PHOTO3826", "EMAP3826", "LUIMAP3826"):
        mode = "RGBA" if up == "LUIMAP3826" else "RGB"
        return {
            "layer": up, "source": "wmts97", "z": 13, "mode": mode,
            "dxf_layer": f"08_NLSC_{up}", "ext": ".png" if mode == "RGBA" else ".jpg",
            "desc": f"NLSC 原生 TWD97 圖層 {up}",
        }
    z = 18 if up.startswith("TOPO01K") else 17
    return {
        "layer": key, "source": "wmts", "z": z, "mode": "RGBA",
        "dxf_layer": f"08_NLSC_{key}", "ext": ".png",
        "desc": f"NLSC WMTS 圖層 {key}",
    }


def fetch_preset(name, E0, N0, E1, N1, res, z=None, log=print):
    """依預設鍵名或原始圖層代號抓取 TWD97 影像，回傳 (PIL.Image, spec)。"""
    spec = resolve_layer_spec(name)
    use_z = z if z is not None else spec["z"]
    src = spec["source"]
    if src == "wmts97":
        img = fetch_twd97_native(spec["layer"], use_z, spec["mode"], E0, N0, E1, N1, res, log=log)
    elif src == "wms":
        img = fetch_wms_twd97(spec["layer"], spec["mode"], E0, N0, E1, N1, res, log=log)
    else:
        img = fetch_twd97(spec["layer"], use_z, spec["mode"], E0, N0, E1, N1, res, log=log)
    return img, spec


def write_world_file(img_path, E0, N1, res):
    """為 TWD97 影像寫出對應 World File（.jgw / .pgw），供 QGIS／CAD 直接對位。"""
    base, ext = os.path.splitext(img_path)
    wf_ext = ".jgw" if ext.lower() in (".jpg", ".jpeg") else ".pgw"
    wf_path = base + wf_ext
    lines = [
        f"{res:.8f}",
        "0.00000000",
        "0.00000000",
        f"{-res:.8f}",
        f"{E0 + res * 0.5:.6f}",
        f"{N1 - res * 0.5:.6f}",
    ]
    with open(wf_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return wf_path
