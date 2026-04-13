"""
Factory Tools AI — Extract (前工程)
====================================
動画から以下を抽出してファイル出力する。判断・提案は一切しない。

  Step 0: Video Intelligence API (optional) — ラベル検出 + 人物検出 + ショット検出
  Step 1: Gemini Flash — 動画 + Step 0のデータ → サイクル境界 + 要素作業ラベル + 3分類
  Step 2: OpenCV      — 区間に従ってフレーム切り出し
  Step 3: MediaPipe   — 骨格座標 + 関節角度 + REBA

Output:
  output/<video_name>/
  ├── extract.json
  ├── frames/c01_e01.jpg ...
  └── skeleton/c01_e01_skel.jpg ...

Usage:
  python factory_extract.py work_video.mp4
  python factory_extract.py work_video.mp4 --takt 90 --output ./results
  python factory_extract.py work_video.mp4 --backend local --port 5566

  # With Video Intelligence API (requires GCP project + service account)
  python factory_extract.py work_video.mp4 --use-video-intel --gcs-bucket my-bucket
"""

import argparse
import json
import os
import statistics
import sys
import time
import tempfile
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

# ============================================================
# AI Backend Abstraction
# ============================================================
class AIBackend:
    """AI呼び出しの抽象インターフェース"""
    def analyze_video(self, video_path: str, prompt: str) -> str:
        raise NotImplementedError


class GeminiFlashBackend(AIBackend):
    """Gemini Flash API — GPU不要、動画ネイティブ入力"""

    def __init__(self, api_key: str):
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self.model = "gemini-2.5-flash"

    def analyze_video(self, video_path: str, prompt: str) -> str:
        from google.genai import types

        file_size = os.path.getsize(video_path)
        print(f"  Video size: {file_size / 1024 / 1024:.1f} MB")

        # Upload video via Files API
        print(f"  Uploading video to Gemini...")
        video_file = self.client.files.upload(file=video_path)

        # Wait for processing
        while video_file.state.name == "PROCESSING":
            print(f"  Processing... ({video_file.state.name})")
            time.sleep(3)
            video_file = self.client.files.get(name=video_file.name)

        if video_file.state.name == "FAILED":
            raise RuntimeError(f"Video processing failed: {video_file.state}")

        print(f"  Video ready: {video_file.uri}")

        response = self.client.models.generate_content(
            model=self.model,
            contents=[
                types.Content(
                    parts=[
                        types.Part.from_uri(
                            file_uri=video_file.uri,
                            mime_type=video_file.mime_type,
                        ),
                        types.Part.from_text(text=prompt),
                    ],
                    role="user",
                ),
            ],
            config=types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=8192,
            ),
        )
        return response.text


class NemotronVLBackend(AIBackend):
    """Nemotron VL on vLLM — ローカルGPU、OpenAI互換API"""

    def __init__(self, port: int = 5566, model: str = "nemotron-vl"):
        from openai import OpenAI
        self.client = OpenAI(
            base_url=f"http://localhost:{port}/v1",
            api_key="not-needed",
        )
        self.model = model

    def analyze_video(self, video_path: str, prompt: str) -> str:
        abs_path = os.path.abspath(video_path)
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "video_url", "video_url": {"url": f"file://{abs_path}"}},
                ],
            }],
            temperature=0.0,
            max_tokens=8192,
        )
        return response.choices[0].message.content


# ============================================================
# Video Intelligence API (Optional — Step 0)
# ============================================================
class VideoIntelAnalyzer:
    """
    Google Cloud Video Intelligence API wrapper.
    Extracts labels, person detection, shot changes, and object tracking.
    
    Requires:
      - GCP project with Video Intelligence API enabled
      - Service account key (GOOGLE_APPLICATION_CREDENTIALS env var)
      - google-cloud-videointelligence package
      - Video uploaded to GCS bucket
    """

    def __init__(self):
        try:
            from google.cloud import videointelligence_v1 as vi
            self.vi = vi
            self.client = vi.VideoIntelligenceServiceClient()
            self.available = True
        except (ImportError, Exception) as e:
            self.available = False
            self.error = str(e)

    def upload_to_gcs(self, local_path: str, bucket_name: str) -> str:
        """Upload local video to GCS, return gs:// URI"""
        from google.cloud import storage
        
        client = storage.Client()
        bucket = client.bucket(bucket_name)
        blob_name = f"factory_tools/{os.path.basename(local_path)}"
        blob = bucket.blob(blob_name)
        
        print(f"  Uploading to gs://{bucket_name}/{blob_name}...")
        blob.upload_from_filename(local_path)
        return f"gs://{bucket_name}/{blob_name}"

    def analyze(self, gcs_uri: str) -> dict:
        """
        Run label detection + person detection + shot change on video.
        Returns structured data for Gemini Flash enrichment.
        """
        vi = self.vi

        # Configure features
        features = [
            vi.Feature.LABEL_DETECTION,
            vi.Feature.SHOT_CHANGE_DETECTION,
            vi.Feature.PERSON_DETECTION,
            vi.Feature.OBJECT_TRACKING,
        ]

        person_config = vi.PersonDetectionConfig(
            include_bounding_boxes=True,
            include_attributes=True,
            include_pose_landmarks=True,
        )

        label_config = vi.LabelDetectionConfig(
            label_detection_mode=vi.LabelDetectionMode.SHOT_AND_FRAME_MODE,
            frame_confidence_threshold=0.5,
        )

        context = vi.VideoContext(
            person_detection_config=person_config,
            label_detection_config=label_config,
        )

        request = vi.AnnotateVideoRequest(
            input_uri=gcs_uri,
            features=features,
            video_context=context,
        )

        print(f"  Sending to Video Intelligence API...")
        operation = self.client.annotate_video(request=request)
        print(f"  Processing (this may take 1-5 minutes)...")
        result = operation.result(timeout=600)
        
        annotation = result.annotation_results[0]
        return self._parse_results(annotation)

    def _parse_results(self, annotation) -> dict:
        """Parse Video Intelligence API results into structured dict"""
        
        # Shot changes (scene boundaries)
        shots = []
        for i, shot in enumerate(annotation.shot_annotations):
            start = shot.start_time_offset.total_seconds()
            end = shot.end_time_offset.total_seconds()
            shots.append({
                "shot_id": i + 1,
                "start_sec": round(start, 2),
                "end_sec": round(end, 2),
                "duration_sec": round(end - start, 2),
            })

        # Segment labels (what's happening in the video)
        labels = []
        for label_ann in annotation.segment_label_annotations:
            entity = label_ann.entity
            for segment in label_ann.segments:
                start = segment.segment.start_time_offset.total_seconds()
                end = segment.segment.end_time_offset.total_seconds()
                labels.append({
                    "description": entity.description,
                    "entity_id": entity.entity_id,
                    "start_sec": round(start, 2),
                    "end_sec": round(end, 2),
                    "confidence": round(segment.confidence, 3),
                })

        # Frame-level labels (per-second actions)
        frame_labels = []
        for label_ann in annotation.frame_label_annotations:
            entity = label_ann.entity
            for frame in label_ann.frames:
                ts = frame.time_offset.total_seconds()
                frame_labels.append({
                    "description": entity.description,
                    "timestamp_sec": round(ts, 2),
                    "confidence": round(frame.confidence, 3),
                })

        # Object tracking
        objects = []
        for obj_ann in annotation.object_annotations:
            entity = obj_ann.entity
            segment = obj_ann.segment
            start = segment.start_time_offset.total_seconds()
            end = segment.end_time_offset.total_seconds()
            objects.append({
                "description": entity.description,
                "entity_id": entity.entity_id,
                "start_sec": round(start, 2),
                "end_sec": round(end, 2),
                "confidence": round(obj_ann.confidence, 3),
                "n_frames": len(obj_ann.frames),
            })

        # Person detection summary
        persons = []
        if hasattr(annotation, 'person_detection_annotations'):
            for person_ann in annotation.person_detection_annotations:
                for track in person_ann.tracks:
                    start = track.segment.start_time_offset.total_seconds()
                    end = track.segment.end_time_offset.total_seconds()
                    persons.append({
                        "start_sec": round(start, 2),
                        "end_sec": round(end, 2),
                        "confidence": round(track.confidence, 3),
                        "n_frames": len(track.timestamped_objects),
                    })

        return {
            "shots": shots,
            "labels": labels,
            "frame_labels": frame_labels[:200],  # Cap to avoid huge payloads
            "objects": objects,
            "persons": persons,
        }


def step0_video_intelligence(video_path: str, gcs_bucket: str) -> dict | None:
    """
    Step 0 (Optional): Run Video Intelligence API.
    Returns structured pre-analysis data, or None if unavailable.
    """
    print("\n[Step 0/4] Video Intelligence API (enrichment)...")

    analyzer = VideoIntelAnalyzer()
    if not analyzer.available:
        print(f"  [SKIP] Video Intelligence API not available: {analyzer.error}")
        print(f"  [SKIP] Install: pip install google-cloud-videointelligence google-cloud-storage")
        return None

    try:
        gcs_uri = analyzer.upload_to_gcs(video_path, gcs_bucket)
        result = analyzer.analyze(gcs_uri)
        
        n_shots = len(result.get("shots", []))
        n_labels = len(result.get("labels", []))
        n_objects = len(result.get("objects", []))
        n_persons = len(result.get("persons", []))
        print(f"  → {n_shots} shots, {n_labels} labels, {n_objects} objects, {n_persons} person tracks")
        
        return result
    except Exception as e:
        print(f"  [ERROR] Video Intelligence API failed: {e}")
        return None


# ============================================================
# Pose Analyzer (MediaPipe)
# ============================================================
class PoseAnalyzer:
    """MediaPipe Pose — CPU only"""

    JOINTS = {
        "nose": 0, "left_shoulder": 11, "right_shoulder": 12,
        "left_elbow": 13, "right_elbow": 14,
        "left_wrist": 15, "right_wrist": 16,
        "left_hip": 23, "right_hip": 24,
        "left_knee": 25, "right_knee": 26,
        "left_ankle": 27, "right_ankle": 28,
    }

    def __init__(self):
        import mediapipe as mp
        self.mp_pose = mp.solutions.pose
        self.pose = self.mp_pose.Pose(
            static_image_mode=True,
            model_complexity=2,
            min_detection_confidence=0.5,
        )
        self.mp_drawing = mp.solutions.drawing_utils

    def analyze(self, frame_bgr: np.ndarray) -> dict | None:
        """1フレーム → 骨格座標 + 角度 + REBA"""
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        results = self.pose.process(frame_rgb)

        if not results.pose_landmarks:
            return None

        landmarks = results.pose_landmarks.landmark
        coords = {}
        for name, idx in self.JOINTS.items():
            lm = landmarks[idx]
            coords[name] = [round(lm.x, 4), round(lm.y, 4), round(lm.z, 4), round(lm.visibility, 2)]

        angles = self._calc_angles(coords)
        reba = self._calc_reba(angles)

        return {"landmarks": coords, "angles": angles, "reba": reba}

    def draw_skeleton(self, frame_bgr: np.ndarray) -> np.ndarray:
        """フレームに骨格を描画"""
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        results = self.pose.process(frame_rgb)
        out = frame_bgr.copy()
        if results.pose_landmarks:
            self.mp_drawing.draw_landmarks(
                out, results.pose_landmarks, self.mp_pose.POSE_CONNECTIONS,
                self.mp_drawing.DrawingSpec(color=(0, 255, 255), thickness=2, circle_radius=3),
                self.mp_drawing.DrawingSpec(color=(255, 216, 0), thickness=2),
            )
        return out

    def _angle(self, a, b, c):
        ba = np.array([a[0] - b[0], a[1] - b[1]])
        bc = np.array([c[0] - b[0], c[1] - b[1]])
        cos = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc) + 1e-8)
        return float(np.degrees(np.arccos(np.clip(cos, -1, 1))))

    def _pt(self, coords, name):
        c = coords[name]
        return (c[0], c[1])

    def _mid(self, coords, a, b):
        ca, cb = coords[a], coords[b]
        return ((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2)

    def _calc_angles(self, coords) -> dict:
        mid_sh = self._mid(coords, "left_shoulder", "right_shoulder")
        mid_hp = self._mid(coords, "left_hip", "right_hip")

        return {
            "neck_deg":           round(self._angle(self._pt(coords, "nose"), mid_sh, mid_hp), 1),
            "trunk_deg":          round(self._angle(mid_sh, mid_hp, (mid_hp[0], mid_hp[1] + 0.3)), 1),
            "left_shoulder_deg":  round(self._angle(self._pt(coords, "left_hip"), self._pt(coords, "left_shoulder"), self._pt(coords, "left_elbow")), 1),
            "right_shoulder_deg": round(self._angle(self._pt(coords, "right_hip"), self._pt(coords, "right_shoulder"), self._pt(coords, "right_elbow")), 1),
            "left_elbow_deg":     round(self._angle(self._pt(coords, "left_shoulder"), self._pt(coords, "left_elbow"), self._pt(coords, "left_wrist")), 1),
            "right_elbow_deg":    round(self._angle(self._pt(coords, "right_shoulder"), self._pt(coords, "right_elbow"), self._pt(coords, "right_wrist")), 1),
            "left_knee_deg":      round(self._angle(self._pt(coords, "left_hip"), self._pt(coords, "left_knee"), self._pt(coords, "left_ankle")), 1),
            "right_knee_deg":     round(self._angle(self._pt(coords, "right_hip"), self._pt(coords, "right_knee"), self._pt(coords, "right_ankle")), 1),
        }

    def _calc_reba(self, angles: dict) -> dict:
        neck = angles["neck_deg"]
        trunk = angles["trunk_deg"]
        shoulder = max(angles["left_shoulder_deg"], angles["right_shoulder_deg"])
        knee = min(angles["left_knee_deg"], angles["right_knee_deg"])

        ns = 3 if neck < 140 else (2 if neck < 160 else 1)
        ts = 4 if trunk < 130 else (3 if trunk < 150 else (2 if trunk < 170 else 1))
        us = 4 if shoulder > 90 else (3 if shoulder > 60 else (2 if shoulder > 30 else 1))
        ks = 3 if knee < 120 else (2 if knee < 150 else 1)
        total = ns + ts + us + ks

        if total <= 5:
            risk, color = "低リスク", "low"
        elif total <= 8:
            risk, color = "中リスク", "mid"
        else:
            risk, color = "高リスク", "high"

        return {
            "neck_score": ns, "trunk_score": ts,
            "upper_arm_score": us, "knee_score": ks,
            "total": total, "risk": risk, "risk_color": color,
        }


# ============================================================
# Gemini Flash Prompt (抽出のみ、判断しない)
# ============================================================
EXTRACT_PROMPT = """You are a video analysis system for manufacturing work study.
Analyze this factory work video and extract structured data.

Output ONLY valid JSON. No markdown fences, no explanation.

{{
  "video_duration_sec": <float>,
  "cycles": [
    {{
      "cycle_id": <int>,
      "start_sec": <float>,
      "end_sec": <float>,
      "duration_sec": <float>,
      "confidence": <float 0-1>
    }}
  ],
  "element_definitions": [
    {{
      "element_id": <int>,
      "name": "<English name>",
      "name_ja": "<Japanese name>",
      "category": "<value_add|incidental|waste>",
      "category_ja": "<正味|付随|ムダ>",
      "typical_duration_sec": <float>
    }}
  ],
  "observations": [
    {{
      "cycle_id": <int>,
      "element_id": <int>,
      "start_sec": <float>,
      "end_sec": <float>,
      "duration_sec": <float>
    }}
  ]
}}

Rules:
- Identify ALL repetitive cycles in the video
- Break each cycle into element works (smallest meaningful unit)
- Classify each element: value_add (directly adds value), incidental (necessary but no value), waste (should be eliminated)
- Be precise with timestamps (to 0.1 sec)
- A cycle starts when the worker begins the first element and ends when they complete the last element
- If the same element work appears in multiple cycles, use the same element_id

Takt time for this line: {takt_time} seconds."""


# ============================================================
# Step 1: Video → Gemini Flash → Cycle/Element Data
# ============================================================
def step1_analyze_video(backend: AIBackend, video_path: str, takt_time: int,
                        video_intel_data: dict | None = None) -> dict:
    """動画をGemini Flashに投げてサイクル境界と作業ラベルを取得"""
    n_steps = "4" if video_intel_data else "3"
    print(f"\n[Step 1/{n_steps}] Analyzing video with AI...")

    prompt = EXTRACT_PROMPT.format(takt_time=takt_time)

    # Enrich prompt with Video Intelligence API data if available
    if video_intel_data:
        enrichment = "\n\n--- PRE-ANALYSIS DATA (from Google Video Intelligence API) ---\n"
        
        # Shot changes → helps identify cycle boundaries
        shots = video_intel_data.get("shots", [])
        if shots:
            enrichment += f"\nShot changes detected ({len(shots)} shots):\n"
            for s in shots[:30]:
                enrichment += f"  Shot {s['shot_id']}: {s['start_sec']}s - {s['end_sec']}s ({s['duration_sec']}s)\n"
        
        # Segment labels → what's happening overall
        labels = video_intel_data.get("labels", [])
        if labels:
            enrichment += f"\nSegment labels ({len(labels)}):\n"
            for lb in sorted(labels, key=lambda x: x["confidence"], reverse=True)[:20]:
                enrichment += f"  \"{lb['description']}\" ({lb['start_sec']}s-{lb['end_sec']}s, conf={lb['confidence']})\n"
        
        # Frame-level labels → per-second action timeline
        frame_labels = video_intel_data.get("frame_labels", [])
        if frame_labels:
            enrichment += f"\nFrame-level actions (sampled, {len(frame_labels)} total):\n"
            # Group by timestamp, show top action per second
            from collections import defaultdict
            by_sec = defaultdict(list)
            for fl in frame_labels:
                sec = int(fl["timestamp_sec"])
                by_sec[sec].append(fl)
            
            for sec in sorted(by_sec.keys())[:60]:
                top = max(by_sec[sec], key=lambda x: x["confidence"])
                enrichment += f"  @{sec}s: \"{top['description']}\" (conf={top['confidence']})\n"
        
        # Object tracking → tools, parts, equipment
        objects = video_intel_data.get("objects", [])
        if objects:
            enrichment += f"\nTracked objects ({len(objects)}):\n"
            for obj in sorted(objects, key=lambda x: x["confidence"], reverse=True)[:15]:
                enrichment += f"  \"{obj['description']}\" ({obj['start_sec']}s-{obj['end_sec']}s, conf={obj['confidence']})\n"
        
        # Person detection
        persons = video_intel_data.get("persons", [])
        if persons:
            enrichment += f"\nPerson tracks ({len(persons)}):\n"
            for p in persons[:10]:
                enrichment += f"  Person: {p['start_sec']}s-{p['end_sec']}s ({p['n_frames']} frames, conf={p['confidence']})\n"
        
        enrichment += "\nUse this pre-analysis data to improve the accuracy of your cycle detection and element work identification.\n"
        enrichment += "Shot changes often correlate with cycle boundaries or element transitions.\n"
        enrichment += "Frame-level labels show the timeline of actions — use them to verify your element work timestamps.\n"
        
        prompt += enrichment
        print(f"  Enriched prompt with Video Intelligence data (+{len(enrichment)} chars)")

    raw = backend.analyze_video(video_path, prompt)

    # Parse JSON
    cleaned = raw.strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in cleaned:
        cleaned = cleaned.split("```", 1)[1].split("```", 1)[0]

    try:
        data = json.loads(cleaned.strip())
    except json.JSONDecodeError as e:
        print(f"  [ERROR] JSON parse failed: {e}")
        print(f"  Raw (first 500 chars): {raw[:500]}")
        sys.exit(1)

    n_cycles = len(data.get("cycles", []))
    n_elements = len(data.get("element_definitions", []))
    n_obs = len(data.get("observations", []))
    print(f"  → {n_cycles} cycles, {n_elements} element types, {n_obs} observations")

    return data


# ============================================================
# Step 2: Cut Frames at Element Boundaries
# ============================================================
def step2_cut_frames(video_path: str, extract_data: dict, output_dir: Path) -> dict:
    """Geminiが出した区間の中点タイムスタンプでフレームを切り出す"""
    print(f"\n[Step 2] Cutting frames at element boundaries...")

    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps

    frame_map = {}  # (cycle_id, element_id) -> {"frame_bgr": ..., "path": ..., "timestamp": ...}

    observations = extract_data.get("observations", [])
    for obs in observations:
        cid = obs["cycle_id"]
        eid = obs["element_id"]
        start = obs["start_sec"]
        end = obs["end_sec"]
        mid_sec = (start + end) / 2.0

        frame_idx = int(mid_sec * fps)
        frame_idx = min(frame_idx, total_frames - 1)

        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ret, frame = cap.read()
        if not ret:
            print(f"  [WARN] Could not read frame at {mid_sec:.1f}s (cycle {cid}, elem {eid})")
            continue

        filename = f"c{cid:02d}_e{eid:02d}.jpg"
        filepath = frames_dir / filename
        cv2.imwrite(str(filepath), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])

        frame_map[(cid, eid)] = {
            "frame_bgr": frame,
            "frame_path": f"frames/{filename}",
            "frame_timestamp_sec": round(mid_sec, 2),
        }

    cap.release()
    print(f"  → Saved {len(frame_map)} frames to {frames_dir}/")
    return frame_map


# ============================================================
# Step 3: MediaPipe Pose → Skeleton + REBA
# ============================================================
def step3_pose_analysis(frame_map: dict, output_dir: Path) -> dict:
    """各フレームをMediaPipeで分析、骨格描画済み画像を保存"""
    print(f"\n[Step 3] Running MediaPipe pose analysis...")

    skeleton_dir = output_dir / "skeleton"
    skeleton_dir.mkdir(parents=True, exist_ok=True)

    analyzer = PoseAnalyzer()
    pose_map = {}  # (cycle_id, element_id) -> pose data

    for (cid, eid), fdata in frame_map.items():
        frame_bgr = fdata["frame_bgr"]

        # Pose analysis
        pose = analyzer.analyze(frame_bgr)

        # Skeleton image
        skel_frame = analyzer.draw_skeleton(frame_bgr)
        skel_filename = f"c{cid:02d}_e{eid:02d}_skel.jpg"
        skel_path = skeleton_dir / skel_filename
        cv2.imwrite(str(skel_path), skel_frame, [cv2.IMWRITE_JPEG_QUALITY, 90])

        pose_map[(cid, eid)] = {
            "pose": pose,
            "skeleton_path": f"skeleton/{skel_filename}",
        }

    n_detected = sum(1 for v in pose_map.values() if v["pose"] is not None)
    print(f"  → Analyzed {len(pose_map)} frames, {n_detected} poses detected")
    return pose_map


# ============================================================
# Assemble extract.json
# ============================================================
def assemble_json(
    video_path: str,
    takt_time: int,
    backend_name: str,
    model_name: str,
    extract_data: dict,
    frame_map: dict,
    pose_map: dict,
    video_intel_data: dict | None = None,
) -> dict:
    """全データを extract.json スキーマに組み立てる"""

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps
    cap.release()

    # Observations with pose data merged
    observations = []
    for obs in extract_data.get("observations", []):
        cid, eid = obs["cycle_id"], obs["element_id"]
        key = (cid, eid)

        entry = {
            "cycle_id": cid,
            "element_id": eid,
            "start_sec": obs["start_sec"],
            "end_sec": obs["end_sec"],
            "duration_sec": obs["duration_sec"],
            "frame_path": frame_map.get(key, {}).get("frame_path"),
            "skeleton_path": pose_map.get(key, {}).get("skeleton_path"),
            "frame_timestamp_sec": frame_map.get(key, {}).get("frame_timestamp_sec"),
            "pose": pose_map.get(key, {}).get("pose"),
        }
        observations.append(entry)

    # Variance summary (only meaningful with 2+ cycles)
    cycles = extract_data.get("cycles", [])
    cycle_times = [c["duration_sec"] for c in cycles]
    multi_cycle = len(cycles) >= 2

    elem_defs = extract_data.get("element_definitions", [])
    per_element_var = []
    if multi_cycle:
        for edef in elem_defs:
            eid = edef["element_id"]
            durations = [
                o["duration_sec"]
                for o in extract_data.get("observations", [])
                if o["element_id"] == eid
            ]
            if len(durations) >= 2:
                per_element_var.append({
                    "element_id": eid,
                    "durations": [round(d, 2) for d in durations],
                    "mean": round(statistics.mean(durations), 2),
                    "stdev": round(statistics.stdev(durations), 2),
                })

    mean_ct = round(statistics.mean(cycle_times), 2) if cycle_times else 0
    stdev_ct = round(statistics.stdev(cycle_times), 2) if multi_cycle else None
    utilization_pct = round(mean_ct / takt_time * 100, 1) if takt_time and mean_ct else None

    return {
        "version": "3.0",
        "created_at": datetime.now().isoformat(),
        "source_video": os.path.basename(video_path),
        "video_duration_sec": round(duration, 2),
        "video_fps": round(fps, 2),
        "takt_time_sec": takt_time,

        "extract_config": {
            "backend": backend_name,
            "model": model_name,
            "mediapipe_model_complexity": 2,
            "video_intelligence_api": video_intel_data is not None,
        },

        "cycles": cycles,
        "element_definitions": elem_defs,
        "observations": observations,

        "variance_summary": {
            "cycle_times": [round(t, 2) for t in cycle_times],
            "mean_cycle_time": mean_ct,
            "stdev_cycle_time": stdev_ct,
            "utilization_pct": utilization_pct,
            "per_element_variance": per_element_var,
        },
        "video_intelligence": {
            "available": video_intel_data is not None,
            "shots": video_intel_data.get("shots", []) if video_intel_data else [],
            "labels": video_intel_data.get("labels", []) if video_intel_data else [],
            "objects": video_intel_data.get("objects", []) if video_intel_data else [],
            "persons": video_intel_data.get("persons", []) if video_intel_data else [],
        },
    }


# ============================================================
# Main
# ============================================================
def main():
    parser = argparse.ArgumentParser(
        description="Factory Tools AI — Extract (前工程)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Gemini Flash (default, no GPU needed)
  python factory_extract.py work_video.mp4 --gemini-key $GEMINI_API_KEY

  # Custom takt time and output dir
  python factory_extract.py work_video.mp4 --gemini-key $GEMINI_API_KEY --takt 90 --output ./results

  # Nemotron VL local (GPU required, vLLM nightly on port 5566)
  python factory_extract.py work_video.mp4 --backend local --port 5566
        """,
    )
    parser.add_argument("video", help="Path to work video (.mp4, .mov, .avi)")
    parser.add_argument("--gemini-key", help="Gemini API key (or set GEMINI_API_KEY env var)")
    parser.add_argument("--backend", choices=["gemini", "local"], default="gemini",
                        help="AI backend: gemini (Flash API) or local (Nemotron VL)")
    parser.add_argument("--port", type=int, default=5566, help="vLLM port for local backend")
    parser.add_argument("--model", default=None, help="Override model name")
    parser.add_argument("--takt", type=int, default=80, help="Takt time in seconds")
    parser.add_argument("--output", default="./output", help="Output base directory")
    parser.add_argument("--use-video-intel", action="store_true",
                        help="Enable Video Intelligence API (requires GCP setup)")
    parser.add_argument("--gcs-bucket", default=None,
                        help="GCS bucket name for Video Intelligence API (required with --use-video-intel)")
    parser.add_argument("--no-pose", action="store_true",
                        help="Skip MediaPipe pose analysis (Step 3)")

    args = parser.parse_args()

    # Validate
    if not os.path.isfile(args.video):
        print(f"[ERROR] File not found: {args.video}")
        sys.exit(1)

    # Backend
    if args.backend == "gemini":
        api_key = args.gemini_key or os.environ.get("GEMINI_API_KEY")
        if not api_key:
            print("[ERROR] Gemini API key required. Use --gemini-key or GEMINI_API_KEY env var.")
            sys.exit(1)
        backend = GeminiFlashBackend(api_key)
        backend_name = "gemini"
        model_name = args.model or "gemini-2.5-flash"
    else:
        backend = NemotronVLBackend(port=args.port, model=args.model or "nemotron-vl")
        backend_name = "local"
        model_name = args.model or "nemotron-vl"

    # Output dir
    video_name = Path(args.video).stem
    output_dir = Path(args.output) / video_name
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("Factory Tools AI — Extract (前工程)")
    print("=" * 60)
    print(f"  Video:   {args.video}")
    print(f"  Backend: {backend_name} ({model_name})")
    print(f"  Takt:    {args.takt}s")
    print(f"  Output:  {output_dir}/")
    print(f"  VideoAI: {'ON' if args.use_video_intel else 'OFF'}")

    # Step 0 (Optional): Video Intelligence API
    video_intel_data = None
    if args.use_video_intel:
        if not args.gcs_bucket:
            print("[ERROR] --gcs-bucket required with --use-video-intel")
            sys.exit(1)
        video_intel_data = step0_video_intelligence(args.video, args.gcs_bucket)

    # Step 1
    extract_data = step1_analyze_video(backend, args.video, args.takt, video_intel_data)

    # Step 2
    frame_map = step2_cut_frames(args.video, extract_data, output_dir)

    # Step 3
    if args.no_pose:
        print("\n[Step 3] SKIPPED (--no-pose)")
        pose_map = {}
    else:
        pose_map = step3_pose_analysis(frame_map, output_dir)

    # Assemble & Save
    import statistics
    result = assemble_json(
        args.video, args.takt, backend_name, model_name,
        extract_data, frame_map, pose_map, video_intel_data,
    )

    json_path = output_dir / "extract.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    # Summary
    print("\n" + "=" * 60)
    print("Done.")
    print("=" * 60)
    print(f"  Output:     {output_dir}/")
    print(f"  JSON:       {json_path}")
    print(f"  Frames:     {len(frame_map)}")
    print(f"  Cycles:     {len(result['cycles'])}")
    print(f"  Elements:   {len(result['element_definitions'])}")

    vs = result["variance_summary"]
    if vs["cycle_times"]:
        print(f"  Mean CT:    {vs['mean_cycle_time']}s (stdev: {vs['stdev_cycle_time']}s)")
        print(f"  Takt:       {args.takt}s {'✓' if vs['mean_cycle_time'] <= args.takt else '✗ OVER'}")

    print(f"\n[NEXT] Run the analysis UI:")
    print(f"  streamlit run factory_analyze.py")
    print(f"  → Select folder: {output_dir}/")


if __name__ == "__main__":
    main()
