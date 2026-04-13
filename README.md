# Factory Tools AI

工場の作業動画から **サイクル / 要素作業 / 3分類 (正味・付随・ムダ)** を抽出し、
Gemini に画像を見せて **改善提案 + 手順書** を生成するパイプライン。

前工程 (Extract) と 後工程 (Analyze + UI) を完全に分離。

## アーキテクチャ

```
動画 → factory_extract.py → extract.json + frames/  → factory_analyze.py (Streamlit)
       (Gemini Flash + OpenCV + MediaPipe)            (Gemini + 改善提案/手順書)
```

詳細は [DESIGN.md](DESIGN.md) を参照。

## セットアップ

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt
export GEMINI_API_KEY=YOUR_KEY
```

## 使い方

### 1. 前工程 (動画 → JSON + frames)

```bash
python factory_extract.py path/to/work_video.mp4 --takt 80
# 軽量モード (ChromeOS ARM など MediaPipe が動かない環境)
python factory_extract.py path/to/work_video.mp4 --no-pose
```

出力: `output/<video_name>/extract.json` + `frames/c01_e0X.jpg` (+ `skeleton/` if pose enabled)

### 2. 後工程 — CLI 版

```bash
python factory_analyze_cli.py output/<video_name>/
```

出力: `kaizen.json` + `procedure.md`

### 3. 後工程 — Streamlit UI

```bash
streamlit run factory_analyze.py
```

サイドバーで Gemini API キーと出力フォルダを指定。`kaizen.json` があれば自動ロード。

## デモデータ

`output/C10390_rgb/` に Assembly101 サンプル動画 (`C10390_rgb.mp4`, 約52秒) の
処理結果を含めています。動画自体はリポジトリには含めていないので、
[Assembly101](https://assembly-101.github.io/) から取得してください。

## ファイル構成

```
factory_extract.py        # 前工程 CLI (Gemini Flash + OpenCV + MediaPipe)
factory_analyze.py        # 後工程 Streamlit UI
factory_analyze_cli.py    # 後工程 CLI (Markdown 出力付き)
analyze_core.py           # Streamlit と CLI の共通ロジック
DESIGN.md                 # 設計ドキュメント
requirements.txt
output/C10390_rgb/        # デモ出力
```

## Streamlit Cloud デプロイ

`factory_analyze.py` をエントリーポイントとして指定。API キーはユーザがサイドバーから入力する設計なので Secrets 設定は不要。
