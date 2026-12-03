r"""統一測試入口：一次跑完專案的所有自測，回報每一支的結果與耗時。

為什麼要這個模組
----------------
專案的自測散在好幾處（`tools/selftest/`、`tools/boq/selftest/`、`tools/regs/`），
「改了哪裡該跑哪幾支」只寫在 `AGENTS.md` §5 的文字裡，靠人記得跑。本模組把它變成
一條指令，並在 CI 上當唯一入口。

用法
----
    python tools\selftest\run_all.py                 # 跑全部（回歸需要本機 CAD 後端）
    python tools\selftest\run_all.py --changed       # 只跑與 git 改動範圍相關的測試
    python tools\selftest\run_all.py --no-cad        # 跳過需要 OpenCADStudio 的回歸（CI 用）
    python tools\selftest\run_all.py --with-ocss     # 另外跑 OCSS 交叉驗算（需桌面程式）
    python tools\selftest\run_all.py --only design-core,regq
    python tools\selftest\run_all.py --skip regs-verified  # 排除已知缺口（例：尚未進索引的規範）
    python tools\selftest\run_all.py --list          # 列出測試 id

退出碼 0 = 選到的每一支都通過。任一失敗即 1，並印出該支輸出的最後幾行。
"""

import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = sys.executable

# 對照表：AGENTS.md §5「改過工具後必跑」的程式版。改了路徑就同步改這裡與文件。
TESTS = [
    {
        "id": "design-core",
        "cmd": ["tools/selftest/design_core_selftest.py"],
        "globs": ["tools/design/", "tools/selftest/"],
        "what": "設計引擎手算對照（unittest）",
    },
    {
        "id": "design-workbench",
        "cmd": ["tools/selftest/design_workbench_selftest.py"],
        "globs": ["tools/design/", "tools/selftest/"],
        "what": "設計工作台 API／目錄規則",
    },
    {
        "id": "design-section",
        "cmd": ["tools/selftest/design_section_selftest.py"],
        # 11 個出圖工具目錄全部涵蓋：design_section_selftest.py 逐一驗
        # 21 個可出圖計算器（出 DXF、驗 $INSUNITS／$MEASUREMENT／TOMO、品管零錯誤）。
        # 少了任何一個，改動該工具時 `--changed` 就不會觸發出圖自測。
        "globs": ["tools/design/", "tools/wall_section/", "tools/box_section/",
                  "tools/rc_section/", "tools/basin_section/",
                  "tools/foundation_section/", "tools/foundation_plan/",
                  "tools/frame_section/", "tools/network_section/",
                  "tools/profile_section/", "tools/steel_base_section/",
                  "tools/channel_cover/", "tools/selftest/"],
        "what": "設計圖產線：三態表態、出 DXF、繪圖者（不需 CAD）",
    },
    {
        "id": "ocss-template",
        "cmd": ["tools/selftest/ocss_template_check_selftest.py"],
        "globs": ["tools/crosscheck/", "tools/selftest/"],
        "what": "OCSS template 型交叉驗算框架（假客戶端，不需桌面程式）",
    },
    {
        "id": "takeoff-reconcile",
        "cmd": ["tools/selftest/takeoff_reconcile_selftest.py"],
        # 圖／數對帳牽動所有出圖工具（量到的圖層與語意跟各工具的畫法有關），
        # 所以 globs 涵蓋全部出圖目錄，不只是 takeoff/。
        "globs": ["tools/takeoff/", "tools/design/", "tools/wall_section/",
                  "tools/box_section/", "tools/rc_section/",
                  "tools/basin_section/", "tools/foundation_section/",
                  "tools/foundation_plan/", "tools/frame_section/",
                  "tools/network_section/", "tools/profile_section/",
                  "tools/steel_base_section/", "tools/channel_cover/",
                  "tools/case_package/", "tools/selftest/"],
        "what": "圖／數對帳：13 個可出圖模型的 DXF 量測與數量模型相符（不需 CAD）",
    },
    {
        "id": "road-sections",
        "cmd": ["tools/selftest/road_sections_selftest.py"],
        "globs": ["tools/case_package/", "tools/report/", "templates/report/",
                  "cases/", "tools/selftest/"],
        "what": "道路設計章節：第 6／7／11 章有內容、缺資料誠實標需人工補（不需 CAD）",
    },
    {
        "id": "requirements",
        "cmd": ["tools/selftest/requirements_selftest.py"],
        "globs": ["tools/case_package/", "tools/report/", "templates/report/",
                  "cases/", "tools/selftest/"],
        "what": "需求單與追溯矩陣：格式檢核、追溯鏈條、可選性（不需 CAD）",
    },
    {
        "id": "ocss-live",
        "cmd": ["tools/selftest/ocss_live_selftest.py"],
        "globs": ["tools/crosscheck/", "tools/design/", "tools/regs/", "tools/selftest/"],
        "what": "工作台即時交叉驗算（參數對應、防護、可比範圍，假客戶端）",
    },
    {
        "id": "ocss-load-suggest",
        "cmd": ["tools/selftest/ocss_load_suggest_selftest.py"],
        "globs": ["tools/crosscheck/", "tools/selftest/"],
        "what": "OCSS 上游載重模組建議值（X6，假客戶端，不需桌面程式）",
    },
    {
        "id": "ocss-calcbook",
        "cmd": ["tools/selftest/ocss_calcbook_selftest.py"],
        "globs": ["tools/crosscheck/", "tools/report/", "tools/selftest/"],
        "what": "逐式計算書建置與報告附錄 D（X5，假客戶端，不需桌面程式）",
    },
    {
        "id": "ocss-map-gen",
        "cmd": ["tools/selftest/ocss_map_gen_selftest.py"],
        "globs": ["tools/crosscheck/", "tools/selftest/"],
        "what": "模板對照表產生器（X0，只讀磁碟，不需桌面程式）",
    },
    {
        "id": "design-launch",
        "cmd": ["tools/selftest/design_launch_check.py", "--all"],
        "globs": ["tools/design/", "tools/selftest/"],
        "what": "計算器上架檢核 G0~G8",
    },
    {
        "id": "regq",
        "cmd": ["tools/regs/regq_selftest.py"],
        "globs": ["tools/regs/", "tools/selftest/"],
        "what": "規範查詢引擎與主題卡",
    },
    {
        "id": "regs-verified",
        "cmd": ["tools/regs/verified_selftest.py"],
        "globs": ["tools/regs/", "tools/selftest/"],
        "what": "已驗證公式／圖表庫",
    },
    {
        "id": "regs-table-render",
        "cmd": ["tools/selftest/regs_table_render_selftest.py"],
        "globs": ["tools/regs/", "tools/design/", "tools/selftest/"],
        "what": "已驗證表格前端渲染（[object Object] 守門）",
    },
    {
        "id": "boq-rules",
        "cmd": ["tools/boq/selftest/selftest_rules.py"],
        "globs": ["tools/boq/", "tools/selftest/"],
        "what": "預算費率核心（對真實預算書）",
    },
    {
        "id": "nlsc-services",
        "cmd": ["tools/selftest/nlsc_services_selftest.py"],
        "globs": ["tools/site_basemap/", "tools/cadastral/", "tools/selftest/"],
        "what": "NLSC 免申請圖資與開放 API 整合（離線 mock＋CLI 冒煙）",
    },
    {
        "id": "portable-paths",
        "cmd": ["tools/selftest/check_portable_paths.py"],
        "globs": [""],  # 任何改動都跑：文件與程式都可能寫死路徑；本身只要約 0.1 秒
        "what": "沒有寫死的 Windows 絕對路徑",
    },
    {
        "id": "regression",
        "cmd": ["tools/selftest/regression.py"],
        # AGENTS.md §3：只有會動到數字（引擎、數量模型、案件資料、基準）才跑全案回歸；
        # 文件、UI、安裝腳本等改動不必陪跑。
        # 出圖工具也列入：改動出圖端會改變交付的圖，回歸會比對「設計圖」軸。
        "globs": ["tools/design/", "tools/case_package/", "tools/wall_section/",
                  "tools/box_section/", "tools/rc_section/", "tools/basin_section/",
                  "tools/foundation_section/", "tools/foundation_plan/",
                  "tools/frame_section/", "tools/network_section/",
                  "tools/profile_section/", "tools/steel_base_section/",
                  "tools/channel_cover/", "tools/takeoff/", "cases/",
                  "tools/selftest/baseline.json"],
        "what": "全案回歸（需本機 CAD 後端與既有 out/ 產物）",
        "needs_cad": True,
    },
    {
        "id": "ocss-checks",
        "cmd": ["tools/crosscheck/ocss_crosscheck.py", "checks"],
        "globs": ["tools/crosscheck/"],
        "what": "OCSS 交叉驗算（需桌面程式開啟）",
        "needs_ocss": True,
    },
]


def _changed_paths():
    """git 的改動範圍（含未追蹤檔）。不在 git 工作區時回傳空集合。"""
    out = []
    for args in (["git", "diff", "--name-only", "HEAD"],):
        try:
            p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
        except OSError:
            return set()
        if p.returncode != 0:
            return set()
        out += [ln.strip() for ln in (p.stdout or "").splitlines() if ln.strip()]
    p = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode == 0:
        out += [ln.strip() for ln in (p.stdout or "").splitlines() if ln.strip()]
    return {p.replace("\\", "/") for p in out}


def select(args):
    skipped_ids = set()
    for chunk in (args.skip or []):
        skipped_ids |= {x.strip() for x in chunk.split(",") if x.strip()}
    tests = [t for t in TESTS
             if (not t.get("needs_ocss") or args.with_ocss)
             and (not t.get("needs_cad") or not args.no_cad)
             and t["id"] not in skipped_ids]
    if args.only:
        ids = []
        for chunk in args.only:
            ids += [x.strip() for x in chunk.split(",") if x.strip()]
        unknown = [i for i in ids if i not in {t["id"] for t in TESTS}]
        if unknown:
            print("找不到測試 id：%s（用 --list 查看）" % "、".join(unknown))
            return None
        tests = [t for t in tests if t["id"] in ids]
        return tests
    if args.changed:
        changed = _changed_paths()
        hit = [t for t in tests if any(c.startswith(g) for c in changed for g in t["globs"])]
        if not hit:
            print("改動（%d 檔）未對應任何自測，略過。" % len(changed))
            return []
        return hit
    return tests


def run_one(t, tail_lines=40):
    print("→ %-18s %s" % (t["id"], t["what"]), flush=True)
    started = time.time()
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    p = subprocess.run([PY] + [c.replace("/", os.sep) for c in t["cmd"]],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    secs = time.time() - started
    ok = p.returncode == 0
    print("  %s %-18s %5.1fs" % ("[ok  ]" if ok else "[FAIL]", t["id"], secs), flush=True)
    if not ok:
        out = ((p.stdout or "") + (p.stderr or "")).rstrip().splitlines()
        for ln in out[-tail_lines:]:
            print("    " + ln)
    return ok, secs


def main(argv=None):
    ap = argparse.ArgumentParser(description="統一測試入口：跑專案所有自測並彙總結果。")
    ap.add_argument("--changed", action="store_true", help="只跑與 git 改動範圍相關的測試")
    ap.add_argument("--no-cad", action="store_true", help="跳過需要本機 CAD 後端的全案回歸")
    ap.add_argument("--with-ocss", action="store_true", help="另外跑 OCSS 交叉驗算")
    ap.add_argument("--only", action="append", metavar="id", help="只跑指定測試，可重複或逗號分隔")
    ap.add_argument("--skip", action="append", metavar="id",
                    help="排除指定測試（例：已知缺口），可重複或逗號分隔")
    ap.add_argument("--list", action="store_true", help="列出測試 id 後結束")
    ap.add_argument("--tail", type=int, default=40, help="失敗時印出的最後幾行（預設 40）")
    args = ap.parse_args(argv)

    if args.list:
        for t in TESTS:
            flags = "".join((" [需CAD]" if t.get("needs_cad") else "",
                             " [需OCSS]" if t.get("needs_ocss") else ""))
            print("%-18s %s%s" % (t["id"], t["what"], flags))
        return 0

    tests = select(args)
    if tests is None:
        return 2
    if not tests:
        print("沒有選到任何測試。")
        return 0

    print("自測：%d 支" % len(tests))
    results = []
    for t in tests:
        ok, secs = run_one(t, args.tail)
        results.append((t["id"], ok, secs))

    failed = [r for r in results if not r[1]]
    print()
    if not failed:
        print("✓ 全部通過（%d 支，%.1fs）" % (len(results), sum(r[2] for r in results)))
        return 0
    print("✗ 失敗 %d 支：%s" % (len(failed), "、".join(r[0] for r in failed)))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
