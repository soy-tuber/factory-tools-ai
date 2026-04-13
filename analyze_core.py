"""
Factory Tools AI — Analyze core (shared module)
================================================
factory_analyze.py (Streamlit) と factory_analyze_cli.py が共通で使う
Gemini 呼び出し + kaizen 生成ロジック。
"""

import json
from pathlib import Path


def call_gemini_agentic_vision(api_key: str, images: list, prompt: str, model: str = "gemini-2.5-flash") -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    parts = []
    for i, img_bytes in enumerate(images):
        parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))
        parts.append(types.Part.from_text(text=f"[Frame {i+1}]"))
    parts.append(types.Part.from_text(text=prompt))

    response = client.models.generate_content(
        model=model,
        contents=[types.Content(parts=parts, role="user")],
        config=types.GenerateContentConfig(
            temperature=0.3,
            max_output_tokens=8192,
        ),
    )

    result_text = ""
    for part in response.candidates[0].content.parts:
        if hasattr(part, "text") and part.text:
            result_text = part.text
    return result_text


def _build_prompt(extract: dict) -> str:
    elem_list_text = "\n".join(
        f"  element_id={e['element_id']}: {e.get('name_ja', e.get('name','?'))} "
        f"({e.get('category_ja','?')}, {e.get('typical_duration_sec','?')}s)"
        for e in extract.get("element_definitions", [])
    )

    pose_text = ""
    for obs in extract.get("observations", []):
        if obs["cycle_id"] != 1 or not obs.get("pose"):
            continue
        p = obs["pose"]
        a = p.get("angles", {})
        r = p.get("reba", {})
        edef = next((e for e in extract.get("element_definitions", []) if e["element_id"] == obs["element_id"]), {})
        pose_text += (
            f"\nElement {obs['element_id']} [{edef.get('name_ja', edef.get('name', '?'))}] "
            f"({edef.get('category_ja', '?')}):\n"
            f"  Neck={a.get('neck_deg','?')}° Trunk={a.get('trunk_deg','?')}° "
            f"Shoulder(max)={max(a.get('left_shoulder_deg',0), a.get('right_shoulder_deg',0))}° "
            f"Knee(min)={min(a.get('left_knee_deg',180), a.get('right_knee_deg',180))}°\n"
            f"  REBA={r.get('total','?')} ({r.get('risk','?')})\n"
        )
    if not pose_text:
        pose_text = "(MediaPipe骨格データなし — 画像と作業時間のみで分析してください)\n"

    vs = extract.get("variance_summary", {})
    var_text = ""
    for ev in vs.get("per_element_variance", []):
        edef = next((e for e in extract.get("element_definitions", []) if e["element_id"] == ev["element_id"]), {})
        var_text += f"  {edef.get('name_ja', '?')}: mean={ev['mean']}s, stdev={ev['stdev']}s\n"

    return f"""あなたは製造業のIE（インダストリアル・エンジニアリング）専門家です。
以下のフレーム画像は工場の組立/分解作業を撮影したものです。

【element_definitions（必ずこの中から target_element_id を選ぶこと）】
{elem_list_text}

【骨格分析データ（MediaPipe + REBA）】
{pose_text}

【サイクルタイム】
平均CT: {vs.get('mean_cycle_time', '?')}s, 標準偏差: {vs.get('stdev_cycle_time', '?')}s
タクト: {extract.get('takt_time_sec', '?')}s
稼働率: {vs.get('utilization_pct', '?')}%
{var_text}

以下のJSONのみ出力してください。

{{"kaizen_proposals": [
    {{"severity": "high|mid|low",
      "category": "身体負荷|動作ロス|レイアウト",
      "title": "問題点",
      "description": "画像と骨格データの根拠",
      "suggestion": "改善提案",
      "expected_effect": "定量効果",
      "target_element_id": <int — 必須、null禁止、上記element_definitionsのIDから1つ選ぶ>
    }}
  ],
  "procedure_steps": [
    {{"step": <int>, "title": "手順名", "time_sec": <float>, "note": "ポイント", "reba": <int|null>}}
  ]
}}

ルール: 身体負荷 > 動作ロス > レイアウトの順で優先。各提案に定量根拠を含める。"""


def collect_frame_images(extract: dict, data_dir: Path) -> list:
    images = []
    for obs in extract.get("observations", []):
        if obs["cycle_id"] != 1:
            continue
        skel_rel = obs.get("skeleton_path")
        frame_rel = obs.get("frame_path")
        path = None
        if skel_rel and (data_dir / skel_rel).is_file():
            path = data_dir / skel_rel
        elif frame_rel and (data_dir / frame_rel).is_file():
            path = data_dir / frame_rel
        if path:
            images.append(path.read_bytes())
    return images


def generate_kaizen(api_key: str, extract: dict, data_dir: Path, model: str = "gemini-2.5-flash") -> dict:
    images = collect_frame_images(extract, data_dir)
    if not images:
        return {"error": "No frame images found"}

    prompt = _build_prompt(extract)
    raw = call_gemini_agentic_vision(api_key, images, prompt, model)

    cleaned = raw.strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in cleaned:
        cleaned = cleaned.split("```", 1)[1].split("```", 1)[0]

    try:
        return json.loads(cleaned.strip())
    except json.JSONDecodeError:
        return {"error": "JSON parse failed", "raw": raw[:1000]}
