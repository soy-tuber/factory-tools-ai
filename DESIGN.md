================================================================================
Factory Tools AI — System Design Document v3
================================================================================
Date: 2026-04-13
Status: APPROVED — Implementation Ready

================================================================================
0. 設計方針
================================================================================

・前工程と後工程を完全に分離する
・前工程は「抽出」に徹する。判断・提案は一切しない
・後工程は「分析・提案・表示」に徹する。動画には触らない
・前工程と後工程の間はファイル（JSON + 画像フォルダ）で受け渡す
・AIバックエンドは差し替え可能に設計する（interface統一）

================================================================================
1. アーキテクチャ概要
================================================================================

┌─────────────────────────────────────────────────────────────┐
│                      前工程 (Extract)                        │
│                  factory_extract.py                          │
│                                                             │
│  INPUT: 作業動画ファイル (.mp4/.mov/.avi)                     │
│                                                             │
│  Step 1: Gemini Flash ── 動画ネイティブ入力                   │
│          → サイクル境界（何秒〜何秒）                          │
│          → 各要素作業の区間 + ラベル + 3分類                   │
│                                                             │
│  Step 2: OpenCV ── Step 1の区間に従ってフレーム切り出し        │
│          → 各要素作業の代表フレーム画像（.jpg）                │
│                                                             │
│  Step 3: MediaPipe Pose (CPU) ── 各フレームの骨格分析         │
│          → 33関節座標                                        │
│          → 関節角度（頸部/体幹/肩/膝）                        │
│          → REBA簡易スコア                                    │
│          → 骨格描画済みフレーム画像（.jpg）                    │
│                                                             │
│  OUTPUT: output/<video_name>/                               │
│          ├── extract.json     ← メタデータ + 全構造化データ   │
│          ├── frames/          ← 代表フレーム画像             │
│          │   ├── c01_e01.jpg                                │
│          │   ├── c01_e02.jpg                                │
│          │   └── ...                                        │
│          └── skeleton/        ← 骨格描画済み画像             │
│              ├── c01_e01_skel.jpg                           │
│              └── ...                                        │
└─────────────────────────────────────────────────────────────┘
                            │
                     ファイル受け渡し
                            │
┌─────────────────────────────────────────────────────────────┐
│                      後工程 (Analyze + UI)                   │
│                  factory_analyze.py (Streamlit)              │
│                                                             │
│  INPUT: output/<video_name>/ フォルダを指定                   │
│                                                             │
│  Step 4: Gemini Pro ── フレーム画像 + 骨格データ + ラベル      │
│          → 改善提案（身体負荷/動作ロス/レイアウト）            │
│          → 手順書生成                                        │
│          ※ 画像を「見て」提案するので精度が高い               │
│                                                             │
│  Step 5: Streamlit UI ── 全データを統合表示                   │
│          → メトリクスダッシュボード                            │
│          → サイクル検出結果 + タイムライン                     │
│          → 身体負荷ヒートマップ（REBA）                       │
│          → 要素作業一覧（3分類 + REBA）                       │
│          → AI改善提案（Gemini Pro生成）                       │
│          → 手順書（REBA付き）                                │
│                                                             │
│  OUTPUT: 画面表示（Streamlit UI）                             │
└─────────────────────────────────────────────────────────────┘


================================================================================
2. 前工程の責務（factory_extract.py）
================================================================================

【やること】
  ・動画をGemini Flashに投げてサイクル境界と作業ラベルを取得
  ・境界情報に基づいてOpenCVでフレームを切り出す
  ・MediaPipeで骨格座標・関節角度・REBAスコアを計算
  ・骨格描画済みフレームを生成
  ・全データをJSON + 画像ファイルとして保存

【やらないこと】
  ・改善提案の生成（後工程の仕事）
  ・手順書の生成（後工程の仕事）
  ・UIの表示（後工程の仕事）
  ・データの「解釈」（前工程は事実の抽出のみ）

【依存関係】
  ・Python 3.10+
  ・google-genai（Gemini API）
  ・opencv-python-headless
  ・mediapipe
  ・numpy
  ・GPU不要（CPU only）

【実行方法】
  python factory_extract.py /path/to/video.mp4 \
      --output ./output \
      --gemini-key $GEMINI_API_KEY \
      --takt 80

【AIバックエンド差し替え】
  --backend gemini   → Gemini Flash API（デフォルト、GPU不要）
  --backend local    → Nemotron VL on vLLM（port 5566、GPU必要）
  ※ OpenAI互換APIなので、base_url と model を変えるだけ


================================================================================
3. 前工程 → 後工程 データ形式
================================================================================

3.1 ディレクトリ構造
────────────────────

output/
└── <video_name>/
    ├── extract.json          # 全メタデータ
    ├── frames/               # 代表フレーム画像（素のまま）
    │   ├── c01_e01.jpg       # cycle 1, element 1
    │   ├── c01_e02.jpg       # cycle 1, element 2
    │   ├── c01_e03.jpg
    │   ├── c02_e01.jpg       # cycle 2, element 1（同じ作業の別サイクル）
    │   └── ...
    └── skeleton/             # 骨格描画済みフレーム
        ├── c01_e01_skel.jpg
        ├── c01_e02_skel.jpg
        └── ...

ファイル命名規則:
  c{cycle_id:02d}_e{element_id:02d}.jpg
  c{cycle_id:02d}_e{element_id:02d}_skel.jpg


3.2 extract.json スキーマ
─────────────────────────

{
  // === メタ情報 ===
  "version": "3.0",
  "created_at": "2026-04-13T21:30:00+09:00",
  "source_video": "assembly_line_A.mp4",
  "video_duration_sec": 754.6,
  "video_fps": 30.0,
  "takt_time_sec": 80,

  // === 前工程の実行情報 ===
  "extract_config": {
    "backend": "gemini",               // "gemini" or "local"
    "model": "gemini-2.5-flash",       // or "nemotron-vl"
    "mediapipe_model_complexity": 2,
    "frame_sampling_fps": 2
  },

  // === サイクル検出結果 ===
  "cycles": [
    {
      "cycle_id": 1,
      "start_sec": 0.0,
      "end_sec": 72.1,
      "duration_sec": 72.1,
      "confidence": 0.95
    },
    {
      "cycle_id": 2,
      "start_sec": 72.1,
      "end_sec": 150.6,
      "duration_sec": 78.5,
      "confidence": 0.92
    }
  ],

  // === 要素作業定義（1サイクル分のテンプレート） ===
  "element_definitions": [
    {
      "element_id": 1,
      "name": "Pick up Part A",
      "name_ja": "部品Aをピックアップ",
      "category": "incidental",
      "category_ja": "付随",
      "typical_duration_sec": 4.2
    },
    {
      "element_id": 2,
      "name": "Set Part A to jig",
      "name_ja": "部品Aを治具にセット",
      "category": "value_add",
      "category_ja": "正味",
      "typical_duration_sec": 6.8
    }
  ],

  // === 各サイクル×各要素作業の実測データ ===
  "observations": [
    {
      "cycle_id": 1,
      "element_id": 1,
      "start_sec": 0.0,
      "end_sec": 4.2,
      "duration_sec": 4.2,

      // フレーム画像パス（相対パス）
      "frame_path": "frames/c01_e01.jpg",
      "skeleton_path": "skeleton/c01_e01_skel.jpg",
      "frame_timestamp_sec": 2.1,

      // MediaPipe骨格データ
      "pose": {
        "landmarks": {
          "nose": [0.52, 0.18, -0.03, 0.99],
          "left_shoulder": [0.58, 0.35, -0.05, 0.98],
          "right_shoulder": [0.45, 0.34, -0.04, 0.99]
          // ... 全12関節
        },
        "angles": {
          "neck_deg": 142.3,
          "trunk_deg": 148.7,
          "left_shoulder_deg": 52.1,
          "right_shoulder_deg": 48.3,
          "left_elbow_deg": 95.2,
          "right_elbow_deg": 88.7,
          "left_knee_deg": 162.4,
          "right_knee_deg": 164.1
        },
        "reba": {
          "neck_score": 2,
          "trunk_score": 2,
          "upper_arm_score": 2,
          "knee_score": 1,
          "total": 7,
          "risk": "中リスク",
          "risk_color": "mid"
        }
      }
    }
    // ... cycle_id × element_id の全組み合わせ
  ],

  // === サイクル間バラつき集計（前工程で計算） ===
  "variance_summary": {
    "cycle_times": [72.1, 78.5, 70.8, 85.2, 73.4],
    "mean_cycle_time": 75.6,
    "stdev_cycle_time": 5.7,
    "per_element_variance": [
      {
        "element_id": 1,
        "durations": [4.2, 4.5, 3.9, 5.1, 4.3],
        "mean": 4.4,
        "stdev": 0.44
      }
    ]
  }
}

※ 後工程（Gemini Pro）はこのJSONを読み、必要なフレーム画像を
  マルチモーダル入力としてAPIに渡す。


================================================================================
4. 後工程の責務（factory_analyze.py / Streamlit）
================================================================================

【やること】
  ・extract.json と画像フォルダを読み込む
  ・Gemini Proにフレーム画像 + 骨格データ + ラベルを渡して：
    - 改善提案を生成（身体負荷/動作ロス/レイアウト）
    - 手順書を生成（REBA付き）
  ・全データをStreamlit UIで統合表示

【やらないこと】
  ・動画ファイルを直接触る（前工程の仕事）
  ・フレーム切り出し（前工程の仕事）
  ・骨格分析（前工程の仕事）

【依存関係】
  ・Python 3.10+
  ・streamlit
  ・google-genai（Gemini Pro API）
  ・pandas, numpy
  ・Pillow（画像表示）
  ・GPU不要

【実行方法】
  streamlit run factory_analyze.py

  UI上で output/<video_name>/ フォルダを指定 → 分析開始

【Gemini Proへの入力構成】
  1回のAPI呼び出しで以下を渡す:
    ・フレーム画像: 各要素作業の代表フレーム（最大12枚程度）
    ・骨格画像: 対応する骨格描画済みフレーム
    ・テキスト: extract.json から抽出した構造化データ
      - 作業ラベル + 3分類
      - 関節角度 + REBAスコア
      - サイクルタイム + バラつき

  Gemini Proは「画像を見て」+「数値を読んで」改善提案を生成するため、
  テキストだけの提案より精度が高い。


================================================================================
5. Gemini API呼び出し設計
================================================================================

5.1 前工程: Gemini Flash（動画→構造化データ）
──────────────────────────────────────────────

  エンドポイント: generativelanguage.googleapis.com
  モデル: gemini-2.5-flash
  入力: 動画ファイル（ネイティブ）+ テキストプロンプト
  出力: JSON（サイクル境界 + 要素作業ラベル + 3分類）
  温度: 0.0
  トークン: ~4096
  コスト: ~$0.01-0.05/動画

  ※ 動画は Files API でアップロードしてURIを渡す（20MB超の場合）
  ※ 20MB以下はインライン base64 で送信可

5.2 後工程: Gemini Pro（画像+データ→改善提案）
──────────────────────────────────────────────

  エンドポイント: generativelanguage.googleapis.com
  モデル: gemini-2.5-pro
  入力: フレーム画像（複数） + テキスト（骨格データ+ラベル）
  出力: JSON（改善提案 + 手順書）
  温度: 0.3
  トークン: ~8192
  コスト: ~$0.05-0.20/分析

  ※ 1回の呼び出しで全要素作業を分析
  ※ 画像枚数が多い場合は2回に分割


================================================================================
6. AIバックエンド差し替えインターフェース
================================================================================

前工程・後工程ともに、以下の共通インターフェースでAIを呼び出す。

class AIBackend:
    """AI呼び出しの抽象インターフェース"""

    def analyze_video(self, video_path: str, prompt: str) -> dict:
        """前工程: 動画を分析してJSON返す"""
        raise NotImplementedError

    def analyze_images(self, images: list[bytes], prompt: str) -> dict:
        """後工程: 画像+テキストを分析してJSON返す"""
        raise NotImplementedError

class GeminiFlashBackend(AIBackend):
    """Gemini Flash API（前工程デフォルト）"""
    model = "gemini-2.5-flash"
    base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"

class GeminiProBackend(AIBackend):
    """Gemini Pro API（後工程デフォルト）"""
    model = "gemini-2.5-pro"
    base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"

class NemotronVLBackend(AIBackend):
    """Nemotron VL on vLLM（ローカル差し替え用）"""
    model = "nemotron-vl"
    base_url = "http://localhost:5566/v1"


================================================================================
7. Ollo Factory Tools 10機能とのマッピング
================================================================================

 #  | 機能                 | 担当     | 実装方式
----|----------------------|----------|----------------------------------
 1  | 動画アップロード     | 前工程   | CLI引数 or Streamlitアップロード
 2  | サイクル自動抽出     | 前工程   | Gemini Flash（動画ネイティブ入力）
 3  | 要素作業の自動分割   | 前工程   | Gemini Flash（同上）
 4  | 3分類（正味/付随/ムダ）| 前工程  | Gemini Flash（IEプロンプト）
 5  | サイクルタイム分析   | 前工程   | Python統計処理
 6  | バラつき要因特定     | 前工程   | variance_summary計算
 7  | 改善提案（生成AI）   | 後工程   | Gemini Pro（画像+骨格データ入力）
 8  | 手順書自動作成       | 後工程   | Gemini Pro（同上）
 9  | 山積み表             | 後工程   | Streamlit bar_chart（次期）
 10 | レポート出力         | 後工程   | PDF/Excel生成（次期）


================================================================================
8. ファイル構成
================================================================================

factory-tools-ai/
├── factory_extract.py       # 前工程（抽出CLIツール）
├── factory_analyze.py       # 後工程（Streamlit UI）
├── backends/
│   ├── __init__.py
│   ├── base.py              # AIBackend 抽象クラス
│   ├── gemini_flash.py      # Gemini Flash実装
│   ├── gemini_pro.py        # Gemini Pro実装
│   └── nemotron_vl.py       # Nemotron VL実装（ローカル差し替え用）
├── extractors/
│   ├── __init__.py
│   ├── video_analyzer.py    # Gemini Flashへの動画投入
│   ├── frame_cutter.py      # OpenCVでフレーム切り出し
│   └── pose_analyzer.py     # MediaPipe骨格分析 + REBA
├── output/                  # 分析結果（gitignore）
│   └── <video_name>/
│       ├── extract.json
│       ├── frames/
│       └── skeleton/
├── requirements.txt
└── README.md


================================================================================
9. 実行フロー（ユーザー視点）
================================================================================

Step 1: 前工程を実行
  $ python factory_extract.py assembly_line_A.mp4 --takt 80
  
  [INFO] Step 1/3: Sending video to Gemini Flash...
  [INFO]   → Detected 10 cycles, 12 element works
  [INFO] Step 2/3: Cutting frames at element boundaries...
  [INFO]   → Saved 120 frames to output/assembly_line_A/frames/
  [INFO] Step 3/3: Running MediaPipe pose analysis...
  [INFO]   → Analyzed 120 frames, REBA scores computed
  [INFO] Done. Output: output/assembly_line_A/

Step 2: 後工程を起動
  $ streamlit run factory_analyze.py

  → ブラウザが開く
  → 「フォルダを選択」で output/assembly_line_A/ を指定
  → 「分析開始」ボタン押下
  → Gemini Proがフレーム画像+骨格データを見て改善提案を生成
  → UIに全結果が表示される


================================================================================
10. 将来の拡張ポイント
================================================================================

・Nemotron VL LoRA FT: 現場特化モデルの学習（unsloth）
  → backends/nemotron_vl.py のmodel差し替えで対応
  → 前工程のbackendを "local" に切り替え

・山積み表（機能9）: element_definitions + observations から
  工程ごとのCT積み上げ棒グラフを生成

・レポート出力（機能10）: extract.json + Gemini Pro出力を
  reportlabでPDF化 / openpyxlでExcel化

・Training機能（Ollo本家の別モジュール）:
  熟練者/新人の2動画を前工程に通し、observations同士を比較

・Alert機能（Ollo本家の別モジュール）:
  前工程をリアルタイムカメラ入力に変更 + WebSocket通知

================================================================================
