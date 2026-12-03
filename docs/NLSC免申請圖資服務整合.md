# NLSC 免申請圖資與開放 API 整合說明

> 依內政部國土測繪中心《國土測繪圖資服務雲免申請服務介接說明表》實測並整合進本工作台工具鏈（2026-12-03）。
> 核心模組：[`tools/site_basemap/nlsc.py`](../tools/site_basemap/nlsc.py)、[`tools/site_basemap/nlsc_services.py`](../tools/site_basemap/nlsc_services.py)。

## 1. 整合範圍總覽

### A. 與地籍相關之免申請服務
| 服務／圖層 | 代號／端點 | 整合位置與用途 |
|---|---|---|
| 公有地地籍圖 | `LAND_OPENDATA`（WMTS） | `nlsc.py`、`site_basemap.py`、`make_cadastral_map.py --fallback-nlsc` |
| 段籍外圍圖 | `LANDSECT`、`LANDSECT2`（WMTS/WMS） | 預設別名 `landsect`、`landsect2`，已接入 `make_cadastral_map.py` 暫代模式與 `--overlays` |
| 地政事務所轄區圖 | `LandOffice`（WMTS） | 預設別名 `landoffice` |
| 行政區反查（地政／戶政） | `TownVillagePointQuery` / `TownVillagePointQuery1` | `nlsc_services.admin_query()`、`site_basemap.py`、`make_cadastral_map.py` |
| 縣市／鄉鎮／地段／村里清單 | `ListCounty`、`ListTown`、`ListLandSection`、`ListVillage` | `nlsc_services.py sections` / `villages` |
| 村里向量邊界 KML | `GetMapVillage` | `nlsc_services.get_village_kml()` ＋ `parse_kml_polygons()`（轉 TWD97） |
| 圖臺直連 URL（開地籍／著色地號） | `maps.nlsc.gov.tw/go/...`、`goland/...`（`WEB_001`/`002`/`005`） | `nlsc_services.py weburl`、自動寫入 `basemap_meta.json` 與地籍 `_meta.json` |

> **限制提醒**：完整私有地向量地籍（`WFS:CADAS_MERGE`）與完整地籍影像（`DMAPS`）屬「需申請」服務（固定 IP 白名單），免申請服務僅提供公有地與段籍外圍圖，不得作為產權或鑑界依據。

### B. 對土木設計工作台實用之免申請服務
| 服務／圖層 | 代號／端點 | 土木設計用途 |
|---|---|---|
| **原生 TWD97-121 WMTS** | `https://wmts.nlsc.gov.tw/97/wmts`（`PHOTO3826`、`EMAP3826`、`LUIMAP3826`，`default028mm` z0~z13） | 無 Web Mercator 投影變形；`--native-3826` 一鍵切換 |
| **1/1000 都市計畫地形圖** | `TOPO01K_*`（由 `MapLayerInfo` 查詢，如大雅 `TOPO01K_B24`） | `nlsc_services.py topo01k --filter 大雅`、`--overlays TOPO01K_B24` |
| **1/5000 基本地形圖** | `B5000` | 預設別名 `b5000` |
| **等高線與水保坡度圖** | `MOI_CONTOUR_2`、`MOI_SLOPEP_GT30_2`（30% 坡）、`MOI_SLOPEP_LV7_2`（7 級坡）、`MOI_HILLSHADE`、`MOI_ASPECT` | 預設別名 `contour`、`slope30`、`slope7`、`hillshade`、`aspect`（邊坡／擋土牆／水保檢核） |
| **國土利用現況調查** | `LUIMAP`（圖層）＋ `LandUsePointQuery`（單點屬性 XML） | 基地現況自動反查，寫入 `basemap_meta.json` 與 `profile` JSON，供設計報告引用 |
| **官方交叉路口定位** | `api.nlsc.gov.tw/idc/ListRoadM`、`TextQueryRoad`、`ListRoadCross` | 官方路名與交叉路口 TWD97/WGS84 定位，比 OSM 更穩；`--road-cross` 直接串接 |

## 2. 常用指令範例

```bat
set PYTHONIOENCODING=utf-8

:: 1. 基地現況一鍵查詢（TWD97、地政/戶政行政區、國土利用、圖臺連結、同區 1/1000 地形圖）
python tools\site_basemap\nlsc_services.py profile --lat 24.2462728 --lon 120.6517349

:: 2. 官方交叉路口定位
python tools\site_basemap\nlsc_services.py intersection --county 臺中市 --town 大雅區 --road 大林路 --cross 120巷

:: 3. 查地段代碼 / 查 1/1000 都市計畫地形圖代號
python tools\site_basemap\nlsc_services.py sections --county 臺中市 --town 大雅區 --filter 員林
python tools\site_basemap\nlsc_services.py topo01k --filter 大雅

:: 4. 單獨抓任意圖層（自動寫 TWD97 World File .pgw/.jgw）
python tools\site_basemap\nlsc_services.py fetch --layer slope30 --lat 24.2462728 --lon 120.6517349 --width 200 --height 200 --out _temp\nlsc_test\slope30.png

:: 5. 現況平面底圖：用官方路口定位＋原生 TWD97 正射＋疊加段籍與 30% 坡度圖
python tools\site_basemap\site_basemap.py --road-cross "臺中市,大雅區,大林路,大林路120巷" --name 測試案 --native-3826 --overlays landsect,contour,slope30

:: 6. 地籍套繪圖：自動降級 NLSC 免申請模式＋純模型空間輸出
python tools\cadastral\make_cadastral_map.py --lat 24.2462728 --lon 120.6517349 --radius 30 --scale 250 --out out\測試地籍 --auto-fallback --model-only --native-3826 --overlays slope30 --publish
```

## 3. 自測與驗證
- 離線自測（已納入 `tools/selftest/run_all.py`）：`python tools\selftest\nlsc_services_selftest.py`
- 線上冒煙驗證：`python tools\selftest\nlsc_services_selftest.py --live`
