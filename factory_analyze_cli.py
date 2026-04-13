"""
Factory Tools AI — Analyze CLI
================================
analyze_core.generate_kaizen を呼び出して kaizen.json を保存する CLI ラッパ。

Usage:
  python factory_analyze_cli.py output/C10390_rgb/
"""

import argparse
import json
import os
import sys
from pathlib import Path

from analyze_core import generate_kaizen


def write_procedure_markdown(extract: dict, kaizen: dict, out_path: Path) -> None:
    """kaizen.json の procedure_steps を Markdown 表 + 画像参照付きで書き出す"""
    elem_defs = extract.get("element_definitions", [])
    c1_obs = [o for o in extract.get("observations", []) if o["cycle_id"] == 1]
    procedures = kaizen.get("procedure_steps", [])

    lines = []
    lines.append(f"# 標準作業手順書 — {extract.get('source_video', '?')}")
    lines.append("")
    lines.append(f"- タクト: {extract.get('takt_time_sec', '?')}s")
    vs = extract.get("variance_summary", {})
    lines.append(f"- 平均CT: {vs.get('mean_cycle_time', '?')}s")
    util = vs.get("utilization_pct")
    if util is not None:
        lines.append(f"- 稼働率: {util}%")
    lines.append(f"- 生成日: {extract.get('created_at', '?')[:10]}")
    lines.append("")
    lines.append("| # | 作業 | 時間 | REBA | ポイント | 画像 |")
    lines.append("|---|---|---|---|---|---|")
    for p in procedures:
        step = p.get("step", 0)
        title = p.get("title", "")
        time_s = p.get("time_sec", "")
        reba = p.get("reba", "") or ""
        note = (p.get("note", "") or "").replace("|", "\\|").replace("\n", " ")
        img_md = ""
        if 1 <= step <= len(c1_obs):
            obs = c1_obs[step - 1]
            rel = obs.get("skeleton_path") or obs.get("frame_path")
            if rel:
                img_md = f"![]({rel})"
        lines.append(f"| {step} | {title} | {time_s}s | {reba} | {note} | {img_md} |")

    lines.append("")
    lines.append("## 改善提案")
    lines.append("")
    sev_label = {"high": "🔴 緊急", "mid": "🟡 推奨", "low": "🟢 検討"}
    for kp in kaizen.get("kaizen_proposals", []):
        sev = sev_label.get(kp.get("severity", "low"), "🟢 検討")
        tgt = kp.get("target_element_id")
        tgt_edef = next((e for e in elem_defs if e["element_id"] == tgt), None) if tgt else None
        tgt_str = f"E{tgt:02d} {tgt_edef.get('name_ja','?')}" if tgt_edef else ""
        lines.append(f"### {sev}  {kp.get('title','')}  [{kp.get('category','')}] {tgt_str}".rstrip())
        lines.append("")
        lines.append(f"- **問題**: {kp.get('description','')}")
        lines.append(f"- **提案**: {kp.get('suggestion','')}")
        lines.append(f"- **効果**: {kp.get('expected_effect','')}")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Factory Tools AI — Analyze CLI")
    ap.add_argument("data_dir", help="Path to extract output dir (containing extract.json)")
    ap.add_argument("--gemini-key", help="Gemini API key (or GEMINI_API_KEY env)")
    ap.add_argument("--model", default="gemini-2.5-flash", help="Gemini model name")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    json_path = data_dir / "extract.json"
    if not json_path.exists():
        print(f"[ERROR] extract.json not found: {json_path}")
        sys.exit(1)

    api_key = args.gemini_key or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("[ERROR] Gemini API key required")
        sys.exit(1)

    with open(json_path, encoding="utf-8") as f:
        extract = json.load(f)

    print("=" * 60)
    print("Factory Tools AI — Analyze (後工程 CLI)")
    print("=" * 60)
    print(f"  Source:  {extract.get('source_video','?')}")
    print(f"  Cycles:  {len(extract.get('cycles', []))}")
    print(f"  Elements:{len(extract.get('element_definitions', []))}")
    print(f"  Model:   {args.model}")

    print("\n[Generating kaizen proposals]...")
    result = generate_kaizen(api_key, extract, data_dir, args.model)

    out_path = data_dir / "kaizen.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved: {out_path}")
    if "error" in result:
        print(f"  [ERROR] {result['error']}")
        if "raw" in result:
            print(f"  Raw: {result['raw'][:300]}")
        sys.exit(1)

    n_kai = len(result.get("kaizen_proposals", []))
    n_proc = len(result.get("procedure_steps", []))
    print(f"  → {n_kai} kaizen proposals, {n_proc} procedure steps")

    md_path = data_dir / "procedure.md"
    write_procedure_markdown(extract, result, md_path)
    print(f"  Saved: {md_path}")


if __name__ == "__main__":
    main()
