"""
Factory Tools AI — Analyze + UI (後工程)
==========================================
前工程(factory_extract.py)が出力したextract.json + 画像フォルダを読み込み、
Gemini Proで改善提案・手順書を生成し、Streamlit UIで統合表示する。

動画には一切触らない。画像+構造化データのみで動作する。

Usage:
  streamlit run factory_analyze.py
"""

import streamlit as st
import json
import os
import base64
import statistics
from pathlib import Path
from datetime import datetime

import numpy as np

from analyze_core import generate_kaizen

# ============================================================
# Page Config
# ============================================================
st.set_page_config(page_title="Factory Tools AI", page_icon="🏭", layout="wide")

# ============================================================
# CSS
# ============================================================
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Noto+Sans+JP:wght@400;500;700;900&display=swap');
.stApp { background-color: #0a0a0a; color: #e0e0e0; font-family: 'Noto Sans JP', sans-serif; }
[data-testid="stSidebar"] { background-color: #111; border-right: 2px solid #FFD600; }
.hdr { background: linear-gradient(135deg,#1a1a1a,#0d0d0d); border: 2px solid #FFD600; padding: 1.5rem 2rem; margin-bottom: 1.5rem; position: relative; overflow: hidden; }
.hdr::before { content:''; position:absolute; top:0; left:0; right:0; height:4px; background: repeating-linear-gradient(90deg,#FFD600 0 20px,#0a0a0a 20px 40px); }
.hdr h1 { color:#FFD600; font-family:'JetBrains Mono'; font-size:1.8rem; font-weight:700; margin:0; letter-spacing:2px; }
.hdr p { color:#888; font-size:.85rem; margin:.3rem 0 0; font-family:'JetBrains Mono'; }
.mc { background:#1a1a1a; border:1px solid #333; border-left:4px solid #FFD600; padding:1rem 1.2rem; margin-bottom:.8rem; }
.mc .l { color:#888; font-size:.7rem; text-transform:uppercase; letter-spacing:1.5px; font-family:'JetBrains Mono'; }
.mc .v { color:#FFD600; font-size:1.8rem; font-weight:700; font-family:'JetBrains Mono'; margin:.2rem 0; }
.mc .d { font-size:.75rem; font-family:'JetBrains Mono'; }
.dg { color:#4CAF50; } .db { color:#f44336; }
.st { color:#FFD600; font-family:'JetBrains Mono'; font-size:1.1rem; font-weight:700; letter-spacing:2px; border-bottom:1px solid #333; padding-bottom:.5rem; margin:1.5rem 0 1rem; }
.tc { padding:.8rem 1rem; margin-bottom:.5rem; font-family:'JetBrains Mono'; font-size:.85rem; display:flex; justify-content:space-between; align-items:center; }
.ts { background:#1b2e1b; border-left:4px solid #4CAF50; color:#a5d6a7; }
.tf { background:#2e2a1b; border-left:4px solid #FF9800; color:#ffcc80; }
.tw { background:#2e1b1b; border-left:4px solid #f44336; color:#ef9a9a; }
.kc { background:#1a1a1a; border:1px solid #333; padding:1.2rem; margin-bottom:1rem; border-left:4px solid #FFD600; }
.sh { background:#f44336; color:#fff; } .sm { background:#FF9800; color:#000; } .sl { background:#4CAF50; color:#fff; }
.sv { display:inline-block; padding:.15rem .5rem; font-size:.7rem; font-weight:700; letter-spacing:1px; font-family:'JetBrains Mono'; margin-bottom:.5rem; }
.ps { background:#111; border:1px solid #222; padding:1rem; margin-bottom:.5rem; display:flex; gap:1rem; align-items:flex-start; }
.pn { background:#FFD600; color:#000; width:28px; height:28px; display:flex; align-items:center; justify-content:center; font-weight:700; font-family:'JetBrains Mono'; font-size:.85rem; flex-shrink:0; }
.pb { height:24px; display:flex; overflow:hidden; }
.pb div { display:flex; align-items:center; justify-content:center; font-size:.7rem; font-weight:700; font-family:'JetBrains Mono'; }
.pbs { background:#4CAF50; color:#fff; } .pbf { background:#FF9800; color:#000; } .pbw { background:#f44336; color:#fff; }
.rl { background:#1b3a1b; color:#4CAF50; border:1px solid #4CAF50; } .rm { background:#3a3a1b; color:#FFD600; border:1px solid #FFD600; } .rh { background:#3a1b1b; color:#f44336; border:1px solid #f44336; }
.bp { display:inline-block; margin:.3rem; padding:.4rem .8rem; font-family:'JetBrains Mono'; font-size:.75rem; font-weight:600; border-radius:2px; }
.stButton > button { background:#FFD600!important; color:#000!important; border:none!important; border-radius:0!important; font-family:'JetBrains Mono'!important; font-weight:700!important; letter-spacing:1px!important; padding:.6rem 2rem!important; }
</style>
""", unsafe_allow_html=True)




# ============================================================
# Load extract.json
# ============================================================
def load_extract(data_dir: Path) -> dict | None:
    json_path = data_dir / "extract.json"
    if not json_path.exists():
        return None
    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================
# Sidebar
# ============================================================
with st.sidebar:
    st.markdown("""
    <div style="text-align:center; padding:1rem 0;">
        <span style="font-size:2.5rem;">🏭</span>
        <div style="color:#FFD600; font-family:'JetBrains Mono'; font-size:1.1rem; font-weight:700; letter-spacing:3px; margin-top:.5rem;">FACTORY TOOLS</div>
        <div style="color:#FFD600; font-size:.65rem; font-family:'JetBrains Mono';">v3 — Extract + Analyze</div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown("---")

    api_key = st.text_input("🔑 Gemini API Key", type="password", help="Gemini 3 Flash + Agentic Visionで使用")
    st.markdown("---")

    data_path = st.text_input(
        "📂 前工程出力フォルダ",
        value="./output/",
        help="factory_extract.py の出力フォルダパスを指定",
    )

    # List available extractions
    base = Path(data_path)
    if base.exists():
        subdirs = sorted([d.name for d in base.iterdir() if d.is_dir() and (d / "extract.json").exists()])
        if subdirs:
            selected = st.selectbox("📋 分析データ選択", subdirs)
            data_dir = base / selected
        else:
            st.warning("extract.jsonが見つかりません")
            data_dir = None
            selected = None
    else:
        data_dir = None
        selected = None


# ============================================================
# Header
# ============================================================
st.markdown("""
<div class="hdr">
    <h1>🏭 FACTORY TOOLS AI v3</h1>
    <p>前工程(Extract) → 後工程(Analyze + UI) — Gemini Flash + Pro + MediaPipe</p>
</div>
""", unsafe_allow_html=True)


# ============================================================
# Main
# ============================================================
if data_dir is None:
    st.info("サイドバーで前工程の出力フォルダを指定してください。まだ前工程を実行していない場合は:\n\n`python factory_extract.py video.mp4 --gemini-key YOUR_KEY`")
    st.stop()

extract = load_extract(data_dir)
if extract is None:
    st.error(f"extract.json が見つかりません: {data_dir}")
    st.stop()

# Basic info
st.markdown(f"""
<div style="background:#111; border:1px solid #333; padding:.8rem; font-family:'JetBrains Mono'; font-size:.75rem; color:#888; margin-bottom:1rem;">
    動画: <span style="color:#e0e0e0;">{extract.get('source_video','?')}</span> |
    長さ: <span style="color:#e0e0e0;">{extract.get('video_duration_sec',0):.0f}s</span> |
    バックエンド: <span style="color:#FFD600;">{extract.get('extract_config',{}).get('model','?')}</span> |
    抽出日: <span style="color:#e0e0e0;">{extract.get('created_at','?')[:10]}</span>
</div>
""", unsafe_allow_html=True)

# Computed values
elem_defs = extract.get("element_definitions", [])
cycles = extract.get("cycles", [])
observations = extract.get("observations", [])
vs = extract.get("variance_summary", {})

cat_map_ja = {"value_add": "正味", "incidental": "付随", "waste": "ムダ"}
takt = extract.get("takt_time_sec", 80)
mean_ct = vs.get("mean_cycle_time", 0)
stdev_ct = vs.get("stdev_cycle_time")
stdev_ct = stdev_ct if stdev_ct is not None else 0

# Category totals (from cycle 1)
c1_obs = [o for o in observations if o["cycle_id"] == 1]
seimi = sum(o["duration_sec"] for o in c1_obs if next((e for e in elem_defs if e["element_id"] == o["element_id"]), {}).get("category") == "value_add")
fuzui = sum(o["duration_sec"] for o in c1_obs if next((e for e in elem_defs if e["element_id"] == o["element_id"]), {}).get("category") == "incidental")
muda = sum(o["duration_sec"] for o in c1_obs if next((e for e in elem_defs if e["element_id"] == o["element_id"]), {}).get("category") == "waste")
total = seimi + fuzui + muda or 1
seimi_r = seimi / total * 100

# REBA from observations
reba_scores = [o["pose"]["reba"]["total"] for o in observations if o.get("pose") and o["pose"].get("reba")]
avg_reba = np.mean(reba_scores) if reba_scores else 0
max_reba = max(reba_scores) if reba_scores else 0

# ── Metrics ──
c1, c2, c3, c4, c5 = st.columns(5)
util_pct = vs.get("utilization_pct")
util_str = f"稼働率{util_pct:.0f}%" if util_pct is not None else f"タクト{takt}s"
with c1:
    st.markdown(f'<div class="mc"><div class="l">平均CT</div><div class="v">{mean_ct:.1f}s</div><div class="d {"dg" if mean_ct<=takt else "db"}">{util_str} {"✓" if mean_ct<=takt else "✗"}</div></div>', unsafe_allow_html=True)
with c2:
    st.markdown(f'<div class="mc"><div class="l">正味作業率</div><div class="v">{seimi_r:.0f}%</div><div class="d {"dg" if seimi_r>=70 else "db"}">目標70%</div></div>', unsafe_allow_html=True)
with c3:
    st.markdown(f'<div class="mc"><div class="l">ムダ時間</div><div class="v">{muda:.1f}s</div><div class="d db">{muda/total*100:.0f}%</div></div>', unsafe_allow_html=True)
with c4:
    st.markdown(f'<div class="mc"><div class="l">平均REBA</div><div class="v">{avg_reba:.1f}</div><div class="d {"db" if max_reba>=7 else "dg"}">MAX={max_reba:.0f}</div></div>', unsafe_allow_html=True)
with c5:
    st.markdown(f'<div class="mc"><div class="l">CTバラつき</div><div class="v">{stdev_ct:.1f}s</div><div class="d {"dg" if stdev_ct<5 else "db"}">σ</div></div>', unsafe_allow_html=True)

# ── Composition bar ──
sp, fp, mp = seimi/total*100, fuzui/total*100, muda/total*100
st.markdown(f"""
<div style="background:#1a1a1a; border:1px solid #333; padding:1rem; margin:1rem 0;">
    <div style="display:flex; justify-content:space-between; margin-bottom:.5rem; font-family:'JetBrains Mono'; font-size:.75rem;">
        <span style="color:#4CAF50;">■ 正味 {seimi:.1f}s ({sp:.0f}%)</span>
        <span style="color:#FF9800;">■ 付随 {fuzui:.1f}s ({fp:.0f}%)</span>
        <span style="color:#f44336;">■ ムダ {muda:.1f}s ({mp:.0f}%)</span>
    </div>
    <div class="pb">
        <div class="pbs" style="width:{sp}%">{sp:.0f}%</div>
        <div class="pbf" style="width:{fp}%">{fp:.0f}%</div>
        <div class="pbw" style="width:{mp}%">{mp:.0f}%</div>
    </div>
</div>
""", unsafe_allow_html=True)

# Helper: element_id → frame image path (cycle 1) — used across tabs
def _frame_path_for_eid(eid):
    obs = next((o for o in c1_obs if o["element_id"] == eid), None)
    if not obs:
        return None
    for key in ("skeleton_path", "frame_path"):
        rel = obs.get(key)
        if rel:
            p = data_dir / rel
            if p.is_file():
                return p
    return None

# ── Tabs ──
tab1, tab2, tab3, tab4, tab5 = st.tabs(["🦴 身体負荷", "📋 要素作業", "📈 サイクル", "💡 改善提案", "📝 手順書"])

# ── Tab 1: Body Load ──
with tab1:
    st.markdown('<div class="st">▶ REBA身体負荷 — MediaPipe実測値</div>', unsafe_allow_html=True)

    if reba_scores:
        import pandas as pd
        # Per-element REBA
        elem_reba = []
        for obs in c1_obs:
            if not obs.get("pose") or not obs["pose"].get("reba"):
                continue
            edef = next((e for e in elem_defs if e["element_id"] == obs["element_id"]), {})
            r = obs["pose"]["reba"]
            a = obs["pose"]["angles"]
            elem_reba.append({
                "要素作業": edef.get("name_ja", edef.get("name", "?")),
                "頸部(°)": a.get("neck_deg", "?"),
                "体幹(°)": a.get("trunk_deg", "?"),
                "肩(°)": max(a.get("left_shoulder_deg", 0), a.get("right_shoulder_deg", 0)),
                "膝(°)": min(a.get("left_knee_deg", 180), a.get("right_knee_deg", 180)),
                "REBA": r["total"],
                "リスク": r["risk"],
            })

        if elem_reba:
            st.dataframe(pd.DataFrame(elem_reba), use_container_width=True, hide_index=True)

        # Skeleton images
        st.markdown('<div class="st">▶ 骨格フレーム画像</div>', unsafe_allow_html=True)
        cols = st.columns(min(4, len(c1_obs)))
        for i, obs in enumerate(c1_obs[:8]):
            skel_path = data_dir / obs.get("skeleton_path", "")
            if skel_path.exists():
                edef = next((e for e in elem_defs if e["element_id"] == obs["element_id"]), {})
                col_idx = i % len(cols)
                with cols[col_idx]:
                    st.image(str(skel_path), caption=f"E{obs['element_id']}: {edef.get('name_ja', '?')}", use_container_width=True)
    else:
        st.info("骨格データがありません（--no-pose で実行されたか MediaPipe が検出できませんでした）。代わりに代表フレームを表示します。")
        cols = st.columns(min(4, max(1, len(c1_obs))))
        for i, obs in enumerate(c1_obs[:8]):
            edef = next((e for e in elem_defs if e["element_id"] == obs["element_id"]), {})
            fp = _frame_path_for_eid(obs["element_id"])
            if fp:
                with cols[i % len(cols)]:
                    st.image(str(fp), caption=f"E{obs['element_id']}: {edef.get('name_ja', '?')}", use_container_width=True)

# ── Tab 2: Element Works ──
with tab2:
    st.markdown('<div class="st">▶ 要素作業一覧（3分類 + REBA + 画像）</div>', unsafe_allow_html=True)

    for edef in elem_defs:
        cat = edef.get("category", "incidental")
        cat_ja = edef.get("category_ja", cat_map_ja.get(cat, "?"))
        css = {"正味": "ts", "付随": "tf", "ムダ": "tw"}.get(cat_ja, "tf")
        badge = {"正味": "🟢", "付随": "🟡", "ムダ": "🔴"}.get(cat_ja, "⚪")

        obs_match = next((o for o in c1_obs if o["element_id"] == edef["element_id"]), None)
        reba_val = obs_match["pose"]["reba"]["total"] if obs_match and obs_match.get("pose") and obs_match["pose"].get("reba") else ""
        reba_html = f'<span style="color:{"#f44336" if reba_val and reba_val >= 7 else "#4CAF50"};margin-left:8px;">REBA={reba_val}</span>' if reba_val else ""

        evar = next((ev for ev in vs.get("per_element_variance", []) if ev["element_id"] == edef["element_id"]), {})
        var_str = f"±{evar.get('stdev', 0):.1f}s" if evar else ""

        img_col, txt_col = st.columns([1, 4])
        with img_col:
            fp = _frame_path_for_eid(edef["element_id"])
            if fp:
                st.image(str(fp), use_container_width=True)
        with txt_col:
            st.markdown(f"""
            <div class="tc {css}">
                <span>{badge} {edef['element_id']:02d}. {edef.get('name_ja', edef.get('name', '?'))}{reba_html}</span>
                <span>{edef.get('typical_duration_sec', 0):.1f}s <span style="opacity:.6;font-size:.7rem;">{var_str}</span></span>
            </div>
            """, unsafe_allow_html=True)

# ── Tab 3: Cycle Analysis ──
with tab3:
    st.markdown('<div class="st">▶ サイクル検出結果</div>', unsafe_allow_html=True)

    if cycles:
        import pandas as pd
        cycle_table = [{
            "サイクル": f"#{c['cycle_id']}",
            "開始": f"{c['start_sec']:.1f}s",
            "終了": f"{c['end_sec']:.1f}s",
            "CT": f"{c['duration_sec']:.1f}s",
            "信頼度": f"{c.get('confidence', 0)*100:.0f}%",
        } for c in cycles]
        st.dataframe(pd.DataFrame(cycle_table), use_container_width=True, hide_index=True)

        chart = pd.DataFrame({"サイクル": [f"#{c['cycle_id']}" for c in cycles], "CT(秒)": [c["duration_sec"] for c in cycles]}).set_index("サイクル")
        st.bar_chart(chart, color="#FFD600")

    # Per-element variance
    pev = vs.get("per_element_variance", [])
    if pev:
        st.markdown('<div class="st">▶ 要素作業バラつき（σ）</div>', unsafe_allow_html=True)
        max_sd = max(ev["stdev"] for ev in pev) or 1
        for ev in sorted(pev, key=lambda x: x["stdev"], reverse=True):
            edef = next((e for e in elem_defs if e["element_id"] == ev["element_id"]), {})
            ratio = ev["stdev"] / max_sd
            color = "#f44336" if ratio > .7 else ("#FF9800" if ratio > .4 else "#4CAF50")
            w = max(5, int(ratio * 100))
            st.markdown(f"""
            <div style="display:flex;align-items:center;margin-bottom:.4rem;font-family:'JetBrains Mono';font-size:.8rem;">
                <span style="color:#888;width:200px;flex-shrink:0;">{edef.get('name_ja', '?')}</span>
                <div style="flex:1;background:#1a1a1a;height:20px;border:1px solid #333;">
                    <div style="width:{w}%;height:100%;background:{color};display:flex;align-items:center;padding-left:4px;">
                        <span style="color:#fff;font-size:.65rem;">σ={ev['stdev']:.2f}s</span>
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

# ── Tab 4: Kaizen ──
with tab4:
    st.markdown('<div class="st">▶ AI改善提案（Gemini 3 Flash + Agentic Vision）</div>', unsafe_allow_html=True)

    # Auto-load kaizen.json from disk if present
    kaizen_file = data_dir / "kaizen.json"
    if "kaizen_data" not in st.session_state and kaizen_file.exists():
        with open(kaizen_file, "r", encoding="utf-8") as f:
            st.session_state["kaizen_data"] = json.load(f)
        st.success(f"📂 {kaizen_file.name} を自動ロードしました")

    if "kaizen_data" not in st.session_state:
        if not api_key:
            st.warning("Gemini API キーをサイドバーに入力してください。")
        elif st.button("🧠 Agentic Visionで改善提案を生成", use_container_width=True):
            with st.spinner("Gemini 3 Flashが画像をズームイン・注釈付けしながら分析中（Think→Act→Observe）..."):
                result = generate_kaizen(api_key, extract, data_dir)
                if "error" in result:
                    st.error(f"エラー: {result.get('error')}")
                    if "raw" in result:
                        st.code(result["raw"][:500])
                else:
                    st.session_state["kaizen_data"] = result
                    st.rerun()

    if "kaizen_data" in st.session_state:
        kd = st.session_state["kaizen_data"]

        for p in kd.get("kaizen_proposals", []):
            sev = p.get("severity", "low")
            sc = {"high": "sh", "mid": "sm", "low": "sl"}.get(sev, "sl")
            sl = {"high": "緊急", "mid": "推奨", "low": "検討"}.get(sev, "検討")

            tgt_eid = p.get("target_element_id")
            tgt_edef = next((e for e in elem_defs if e["element_id"] == tgt_eid), None) if tgt_eid else None
            tgt_label = f"E{tgt_eid:02d}: {tgt_edef.get('name_ja','?')}" if tgt_edef else ""

            img_col, txt_col = st.columns([1, 4])
            with img_col:
                fp = _frame_path_for_eid(tgt_eid) if tgt_eid else None
                if fp:
                    st.image(str(fp), caption=tgt_label, use_container_width=True)
            with txt_col:
                st.markdown(f"""
                <div class="kc">
                    <span class="sv {sc}">{sl}</span>
                    <span style="color:#888;font-size:.7rem;font-family:'JetBrains Mono';margin-left:.5rem;">{p.get('category','')}</span>
                    <h4 style="color:#e0e0e0;margin:.5rem 0 .3rem;font-size:.95rem;">{p.get('title','')}</h4>
                    <p style="color:#aaa;font-size:.8rem;margin:0 0 .5rem;">{p.get('description','')}</p>
                    <div style="background:#111;padding:.6rem;border-left:2px solid #FFD600;margin-bottom:.5rem;">
                        <span style="color:#FFD600;font-size:.75rem;font-family:'JetBrains Mono';">💡 提案:</span>
                        <span style="color:#e0e0e0;font-size:.8rem;"> {p.get('suggestion','')}</span>
                    </div>
                    <div style="color:#4CAF50;font-size:.75rem;font-family:'JetBrains Mono';">📊 {p.get('expected_effect','')}</div>
                </div>
                """, unsafe_allow_html=True)

# ── Tab 5: Procedure ──
with tab5:
    st.markdown('<div class="st">▶ 標準作業手順書（REBA付き）</div>', unsafe_allow_html=True)

    procedures = []
    if "kaizen_data" in st.session_state:
        procedures = st.session_state["kaizen_data"].get("procedure_steps", [])

    if procedures:
        st.markdown(f"""
        <div style="background:#111;border:1px solid #333;padding:.8rem;margin-bottom:1rem;font-family:'JetBrains Mono';font-size:.75rem;color:#888;">
            タクト: {takt}s | 平均CT: {mean_ct:.1f}s | 作成日: {datetime.now().strftime('%Y-%m-%d')} |
            <span style="background:#FFD600;color:#000;padding:.1rem .4rem;font-weight:600;">AI + MediaPipe生成</span>
        </div>
        """, unsafe_allow_html=True)

        for p in procedures:
            reba_val = p.get("reba", 0)
            warn = reba_val >= 7 if reba_val else False
            bc = "#f44336" if warn else "#333"
            rb = ""
            if reba_val:
                rc = "#f44336" if reba_val >= 7 else ("#FFD600" if reba_val >= 5 else "#4CAF50")
                rb = f'<span style="background:{rc}20;color:{rc};padding:.1rem .4rem;font-family:JetBrains Mono;font-size:.65rem;border:1px solid {rc};margin-left:.5rem;">REBA={reba_val}</span>'

            # Match procedure step → element_id by sequential index (step N → c1_obs[N-1])
            step_no = p.get("step", 0)
            fp = None
            if 1 <= step_no <= len(c1_obs):
                eid = c1_obs[step_no - 1]["element_id"]
                fp = _frame_path_for_eid(eid)

            img_col, txt_col = st.columns([1, 4])
            with img_col:
                if fp:
                    st.image(str(fp), use_container_width=True)
            with txt_col:
                st.markdown(f"""
                <div class="ps" style="border-color:{bc};">
                    <div class="pn">{p['step']}</div>
                    <div>
                        <div style="color:#e0e0e0;font-weight:600;font-size:.9rem;">{p['title']}{rb}</div>
                        <div style="color:#FFD600;font-family:'JetBrains Mono';font-size:.75rem;margin-top:.2rem;">⏱ {p.get('time_sec', '?')}秒</div>
                        <div style="color:#888;font-size:.8rem;margin-top:.3rem;">{p.get('note','')}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
    else:
        st.info("「💡 改善提案」タブでGemini Pro分析を実行すると、手順書が生成されます。")
