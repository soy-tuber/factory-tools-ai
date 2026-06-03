================================================================================
HANDOVER — 5S Kaizen Knowledge Base (実践知体系化プロジェクト)
================================================================================
Date: 2026-06-03
Status: HANDOVER — Claude Code 実装着手用
源流: トヨタ生産方式 (TPS) / 日本の現場改善 (Kaizen) の実践知体系化
親プロジェクト: Factory Tools AI (本リポジトリ。DESIGN.md 参照)

--------------------------------------------------------------------------------
このドキュメントの位置づけ
--------------------------------------------------------------------------------
ここまでの検討(チャット)の結論を、Claude Code がそのまま実装に入れる粒度で
固めたハンドオーバー。UI は後回し。今回の対象は **DB スキーマ** と
**マイニング/取り込みパイプライン** の2点に集中する。

================================================================================
0. ゴールと非ゴール
================================================================================

【作るもの (2本立て)】
  ① 辞書 (Dictionary)  — 改善事例の構造化レコード集
       {改善前写真, 改善後写真, 改善内容テキスト, 5S分類, ムダ分類,
        効果, 適用した「型」, TPS源流タグ, ベクトル埋め込み}
  ② 体系書 (Systematization / Ontology)
       — 上記事例を貫く「改善の型・原理」を TPS を源流として体系化したもの
       — 「日本の実践知の体系化」と言える、辞書の背骨

【今回の対象】
  ・辞書 DB スキーマの確定
  ・体系書 (オントロジー) スキーマの確定
  ・公開事例集を自動で辞書化する取り込みパイプライン
  ・約1週間の本格マイニング計画 (ソースを絞らず広く)

【非ゴール (今回やらない)】
  ・UI (入力層 PWA / 工場長向け画面) — 後フェーズ
  ・分析層 (類似事例判定 + 先生役アドバイス) の本実装 — スキーマで受けを作るのみ
  ・ファインチューニング — ★一切やらない。基盤モデルのゼロショットで通す
  ・著作権処理 — ★完全非公開運用のため考慮不要 (後述「前提条件」参照)

【設計上の合意事項 (これまでの議論で確定済み)】
  ・FT なし。Gemini / 埋め込みモデルの zero-shot のみで成立させる
  ・「機械可読な既製データセット」は存在しない。素材(公開事例集)は無数にある
   → やることは「収集」ではなく「既存公開事例集の自動 辞書化」
  ・辞書化の道具 = 本プロジェクトの Gemini 自身 (マルチモーダル抽出)
  ・親プロジェクト同様、抽出(前工程)と分析(後工程)を分離する思想を踏襲

================================================================================
1. 前提条件 / 運用ポリシー
================================================================================

・本ナレッジベースは **完全非公開 (社内/研究目的のクローズド運用)**。
  → 公開事例集・PDF・画像の取り込みは社内検証目的として行う。
  → 再配布・外部提供は行わない前提なので、ソースを絞らず広くマイニングしてよい。
  → ただし各レコードに必ず source(url, 取得日, 媒体) を残し、出所追跡可能にする。
   (将来、外部提供版を作る場合に「権利クリーンな部分集合」を切り出せるように)

・「源流はトヨタ」と言える状態にする:
  → 体系書の背骨は TPS の公開カノン (5S, 7つのムダ, 自働化, JIT, 標準作業,
     目で見る管理, なぜなぜ分析 等) を起点に組む。
  → 各事例(辞書)は、体系書の「型/原理」に必ず1つ以上マップする。
  → これにより「個々の事例 → 日本の実践知の体系 → トヨタの源流」と
     トレースできる三層構造になる。

================================================================================
2. アーキテクチャ概観
================================================================================

┌──────────────────────────────────────────────────────────────┐
│  マイニング/取り込み (前工程)   mine_5s.py 系                  │
│                                                              │
│  Stage 1  Source Registry   公開事例集の登録 (sources.yaml)   │
│  Stage 2  Fetch             ページ/PDF/画像のダウンロード      │
│  Stage 3  Extract (Gemini)  before/after ペア特定 + 構造化抽出 │
│           ・5S分類 / 7ムダ分類 / 効果 / 適用した型             │
│           ・TPS源流タグ付け                                    │
│  Stage 4  Normalize/Dedupe  正規化・名寄せ・重複除去           │
│  Stage 5  Embed             画像(before/after)+テキストを埋込  │
│  Stage 6  Load              ベクトルDB + 体系書オントロジーへ  │
│  Stage 7  QA                confidence採点 + サンプル人手確認  │
│                                                              │
│  OUTPUT: kb/ (dictionary.jsonl + taxonomy.json + vec store)   │
└──────────────────────────────────────────────────────────────┘
                            │ ファイル受け渡し
                            ▼
┌──────────────────────────────────────────────────────────────┐
│  分析 (後工程) ※今回はスキーマ受けのみ。本実装は後フェーズ     │
│  CBR: Retrieve(類似事例検索) → Reuse → Revise → Retain        │
│  → 工場長の新規課題(写真/音声) に対し類似事例 + 先生役助言     │
└──────────────────────────────────────────────────────────────┘

学術的backbone = Case-Based Reasoning (CBR) + マルチモーダル RAG。
辞書 = case base、体系書 = domain ontology。スキーマはこれを満たす形にする。

================================================================================
3. ディレクトリ構成 (新設分)
================================================================================

factory-tools-ai/
├── kb/                          # ★ナレッジベース成果物 (gitignore: 画像/vec)
│   ├── sources.yaml             # マイニング元レジストリ
│   ├── dictionary.jsonl         # 辞書: 1行=1事例 (CaseRecord)
│   ├── taxonomy.json            # 体系書: 型/原理オントロジー (Principle)
│   ├── images/                  # 取り込んだ before/after 画像
│   │   └── <case_id>_{before,after}.jpg
│   ├── vec/                     # LanceDB ベクトルストア
│   └── reports/                 # マイニングQAレポート
├── kb_mining/                   # ★取り込みパイプライン
│   ├── __init__.py
│   ├── registry.py              # Stage1: sources.yaml ロード
│   ├── fetcher.py               # Stage2: クロール/PDF/画像取得
│   ├── extractor.py             # Stage3: Gemini マルチモーダル抽出
│   ├── normalizer.py            # Stage4: 正規化・名寄せ・dedupe
│   ├── embedder.py              # Stage5: 画像/テキスト埋め込み
│   ├── loader.py                # Stage6: LanceDB + taxonomy ロード
│   ├── qa.py                    # Stage7: confidence採点・サンプル抽出
│   ├── schema.py                # ★Pydantic: CaseRecord / Principle
│   └── run.py                   # パイプライン オーケストレータ(CLI)
├── kb_taxonomy_seed/            # ★体系書の種 (TPSカノン手書き)
│   └── tps_principles.yaml      # 5S/7ムダ/型 の初期オントロジー
└── HANDOVER_5S_KB.md            # 本書

================================================================================
4. DB スキーマ
================================================================================

4.1 辞書: CaseRecord (dictionary.jsonl / 1行1レコード)
────────────────────────────────────────────────────
{
  "case_id": "kz-000123",              // 一意ID (連番 or ハッシュ)
  "schema_version": "1.0",

  // === 出所 (必須・追跡用) ===
  "source": {
    "collection": "flexpipe",          // sources.yaml の id
    "url": "https://.../kaizen/0123",
    "media": "web",                    // web | pdf | image
    "fetched_at": "2026-06-03T10:00:00+09:00",
    "license_note": "internal-only"    // 非公開運用前提のメモ
  },

  // === 本体 ===
  "title": "工具棚の姿置き化",
  "title_en": "Shadow board for hand tools",
  "problem": "工具が定位置になく探すムダ。平均15秒/回の探索ロス",
  "improvement": "影絵(姿置き)化 + 戻し場所のラベル色分けで戻し忘れを可視化",

  // === 画像 (相対パス。無い事例は null 可) ===
  "before_image": "images/kz-000123_before.jpg",
  "after_image":  "images/kz-000123_after.jpg",

  // === 分類 (体系書とのリンク軸) ===
  "category_5s": ["seiton"],           // seiri/seiton/seiso/seiketsu/shitsuke (複数可)
  "waste_type": ["motion", "waiting"], // 7つのムダ(後述4.3)。複数可
  "industry": "組立",                   // 任意: 組立/加工/物流/検査...
  "process_area": "部品供給ライン A",

  // === 適用した「型」= 体系書へのリンク (★源流トレースの要) ===
  "principle_ids": ["P-shadow-board", "P-visual-control"],

  // === 効果 ===
  "effect": {
    "type": ["time"],                  // time/quality/cost/safety/morale
    "metric": "探索時間",
    "before_value": 15, "after_value": 0, "unit": "sec/回",
    "note": "探索ロス消滅"
  },
  "cost_level": "low",                 // low/mid/high (導入コスト感)

  "tags": ["姿置き", "見える化", "工具管理"],

  // === 埋め込み (Stage5で付与。vecストア側に持たせ本体はIDのみでも可) ===
  "embeddings": {
    "image_before": "vec:img:kz-000123:before",
    "image_after":  "vec:img:kz-000123:after",
    "text":         "vec:txt:kz-000123"
  },

  // === 抽出メタ (QA用) ===
  "extraction": {
    "model": "gemini-2.5-pro",
    "confidence": 0.86,                // 0-1。抽出の自信度
    "needs_review": false,
    "raw_excerpt": "元ページからの該当抜粋"
  }
}

設計メモ:
  ・画像が無い「テキストのみ事例」も許容 (before/after を null)。
   → これらは体系書(型)の補強・効果データとして価値がある。
  ・category_5s / waste_type / principle_ids が「分析層の検索フィルタ軸」。
  ・embeddings は本体JSONには ID 参照のみ置き、実ベクトルは LanceDB に格納。

4.2 体系書: Principle (taxonomy.json)
────────────────────────────────────────────────────
{
  "principle_id": "P-shadow-board",
  "name_ja": "姿置き (シャドーボード)",
  "name_en": "Shadow board",
  "category_5s": ["seiton"],

  // === TPS 源流 (★「トヨタを源流」と言える根拠) ===
  "tps_origin": {
    "concept": "目で見る管理 / 整頓",
    "lineage": "TPS: 標準化された置き場の見える化",
    "canonical_ref": "tps_principles.yaml#visual-control"
  },

  "definition": "工具の輪郭(影)を置き場に描き、定位置・欠品・戻し忘れを一目で可視化する型",
  "symptoms": ["工具を探す", "戻し場所が曖昧", "欠品に気づかない"], // 適用条件
  "typical_effect": ["探索時間削減", "欠品即時検知"],
  "related_principles": ["P-visual-control", "P-red-tag"],

  // === 事例リンク (辞書 → 体系書 の逆引き) ===
  "example_case_ids": ["kz-000123", "kz-000455"],

  "evidence_count": 2                  // 紐づく事例数 (体系の「強さ」指標)
}

体系書の階層イメージ:
  TPS カノン (5S / 7ムダ / 自働化 / JIT / 標準作業 / 目で見る管理 / なぜなぜ)
    └─ 改善の「型」(姿置き, 赤札作戦, 一個流し, からくり, ポカヨケ, 山積み平準化 ...)
         └─ 個別事例 (辞書の CaseRecord)

4.3 共通コード値 (enum)
────────────────────────────────────────────────────
category_5s : seiri(整理) seiton(整頓) seiso(清掃) seiketsu(清潔) shitsuke(躾)
waste_type  : overproduction(作りすぎ) inventory(在庫) waiting(手待ち)
              motion(動作) transport(運搬) overprocessing(加工そのもの)
              defects(不良/手直し)   ※大野耐一「7つのムダ」
effect.type : time / quality / cost / safety / morale
cost_level  : low / mid / high

================================================================================
5. マイニング元レジストリ (sources.yaml の初期セット)
================================================================================

★非公開運用なのでソースを絞らない。1週間で広く回す。
  画像つき事例ギャラリー + テキスト体系書 + 公的PDF を混在で投入する。

# --- 画像つき before/after 事例ギャラリー ---
- id: flexpipe
  url: https://www.flexpipeinc.com/us_en/kaizen-improvements/
  type: web_gallery   # before/after写真+説明
- id: flexpipe_5s
  url: https://www.flexpipeinc.com/us_en/5s-kaizen-examples-gains/
  type: web_gallery
- id: sano_tec_5s
  url: https://www.sano-tec.jp/kaizen/kaizen_cat/5s/
  type: web_gallery   # 5S分類済み before/after (日本語)
- id: imao_kaizen
  url: https://www.imao.co.jp/kaizen_page_1.html
  type: web_gallery   # 100+件 before/after+改善内容
- id: leansimulations_5s
  url: https://www.leansimulations.org/2012/04/5s-before-and-after-pictures.html
  type: web_gallery
- id: avci_lean_5s
  url: https://www.avci-lean.com/5s-lean-images.html
  type: image_pack

# --- テキスト体系・事例(源流トヨタ寄り。体系書の補強) ---
- id: funaisoken_100
  url: https://smart-factory.funaisoken.co.jp/250123-2/   # 工場改善100選
  type: web_text
- id: kaizen_net
  url: https://kaizen1.net/kaizen-case/
  type: web_text
- id: suwa_monozukuri
  url: http://suwa.monozukuri.or.jp/kaizen/               # 地域公的改善事例集
  type: web_text

# --- 公的PDF (体系書の背骨。多国カイゼン。再配布安全) ---
- id: jica_kaizen_handbook
  url: https://www.jica.go.jp/Resource/jica-ri/publication/booksandreports/uc7fig000000278y-att/kaizen_20220304.pdf
  type: pdf
- id: apo_productivity_handbook
  url: https://www.apo-tokyo.org/wp-content/uploads/2015/10/Handbook-on-Productivity-2015.pdf
  type: pdf

# --- 安全/ヒヤリハット(清潔・躾・安全の次元) ---
- id: mhlw_anzen
  url: https://anzeninfo.mhlw.go.jp/    # 厚労省 職場のあんぜんサイト 事例DB
  type: web_text

※ マイニング中に到達した良質な隣接ソースは随時 sources.yaml に追記してよい。
※ Pinterest "5S before after" 等の集約ボードも画像ソースとして追加可。

================================================================================
6. 取り込みパイプライン詳細
================================================================================

Stage 2: Fetch (fetcher.py)
  ・type=web_gallery/web_text : httpx + selectolax で HTML 取得。
    JS依存サイトのみ playwright フォールバック。
  ・type=pdf : ダウンロード → pdfplumber/pymupdf でページ画像+テキスト抽出。
  ・type=image_pack : 画像一括取得。
  ・取得物は kb/_raw/<collection>/ にキャッシュ (再実行で再DLしない)。

Stage 3: Extract (extractor.py) ★パイプラインの心臓
  ・1ページ/1事例ブロックごとに Gemini Pro へマルチモーダル投入:
    入力 = ページ画像(またはbefore/after候補画像) + 本文テキスト
    プロンプト指示:
      - この事例の before / after 画像ペアを特定せよ (無ければ null)
      - problem / improvement を抽出 (原文の言語のまま + 日本語要約)
      - category_5s, waste_type を分類
      - 効果(数値があれば metric/before/after/unit)を抽出
      - 適用された「型」を体系書(tps_principles.yaml)の語彙から選ぶ。
        該当が無ければ "新規型候補" として name と理由を返す
      - 抽出 confidence を 0-1 で自己採点
  ・出力は CaseRecord(JSON) を Pydantic で検証。壊れたら needs_review=true。
  ・既存 analyze_core.call_gemini_agentic_vision() を流用/拡張する
    (google-genai は既に依存にある)。

Stage 4: Normalize/Dedupe (normalizer.py)
  ・型名・タグの表記揺れを taxonomy へ名寄せ。
  ・画像 perceptual hash (pHash) + テキスト埋め込み近傍で重複検出。
  ・"新規型候補" は taxonomy.json の pending セクションに退避 (人手昇格待ち)。

Stage 5: Embed (embedder.py)
  ・画像: CLIP/SigLIP (open_clip) で before/after 各々をベクトル化。
    ※ Gemini multimodal embedding でも可。backend差し替えI/Fに合わせる。
  ・テキスト: problem+improvement を text-embedding でベクトル化。
  ・★学習なし(zero-shot)。ここでも FT は行わない。

Stage 6: Load (loader.py)
  ・LanceDB に3テーブル: img_before / img_after / text (case_id を key)。
  ・dictionary.jsonl 追記、taxonomy.json の example_case_ids / evidence_count 更新。

Stage 7: QA (qa.py)
  ・confidence < 閾値 と needs_review を kb/reports/ に一覧出力。
  ・各 collection からランダム n 件を人手確認用に抽出。
  ・カバレッジ集計: 5S分類別・型別の件数 → 体系の「穴」を可視化。

実行:
  python -m kb_mining.run --sources kb/sources.yaml --stage all
  python -m kb_mining.run --only flexpipe,imao_kaizen --stage extract

================================================================================
7. 体系書の種 (kb_taxonomy_seed/tps_principles.yaml) — 源流トヨタの背骨
================================================================================

最初に「型/原理」の骨格を手で置いてから、マイニング事例で肉付けする。
(ゼロから AI に作らせるより、TPS カノンを背骨に据える方が体系がブレない)

最低限シードすべき TPS 由来の概念 (例):
  ・5S: 整理(赤札作戦) / 整頓(姿置き・3定) / 清掃(清掃点検) / 清潔 / 躾
  ・7つのムダ (大野耐一)
  ・目で見る管理 (アンドン, かんばん, 見える化)
  ・標準作業 (標準作業票, 山積み・平準化/ヘイジュンカ)
  ・自働化 / ポカヨケ (ニンベンの付いた自働化)
  ・JIT / 一個流し
  ・なぜなぜ分析 (5 whys) / 現地現物
  ・からくり改善

各 Principle に tps_origin.canonical_ref を必ず付け、
「この型はトヨタの○○に由来」を機械可読に保持する。

================================================================================
8. 約1週間のマイニング計画 (目安)
================================================================================

Day 1  : schema.py 確定 / sources.yaml 初期化 / tps_principles.yaml 背骨投入
Day 2  : fetcher.py — web/pdf/image 取得 + raw キャッシュ
Day 2-4: extractor.py — Gemini 抽出プロンプト調整 + 全ソース流し込み
         (まず flexpipe/sano_tec/imao で数百件 → 公的PDFへ拡張)
Day 4-5: normalizer + 体系書マッピング (新規型候補の昇格レビュー)
Day 5-6: embedder + loader (LanceDB 構築) / 類似検索の動作確認(スポット)
Day 6-7: qa — カバレッジ集計, confidence低レコード洗い出し, レポート作成

目標規模(目安): 画像つき事例 数百件 + テキスト事例/効果データ 数百件、
型(Principle) 30〜60。"意味のあるデータ量" を1週間で立ち上げる。

================================================================================
9. 技術スタック / 追加依存
================================================================================

既存: python 3.12, google-genai, numpy, pandas (流用)
追加 (requirements への追記候補):
  ・lancedb            # 軽量ベクトルDB (ファイルベース, Streamlit相性◎)
  ・open-clip-torch    # 画像 zero-shot 埋め込み (or Gemini embedding)
  ・httpx, selectolax  # 軽量クロール
  ・playwright         # JS依存サイトのフォールバックのみ
  ・pymupdf (fitz)     # PDF → 画像/テキスト
  ・pydantic>=2        # スキーマ検証
  ・imagehash          # pHash 重複検出
  ・pyyaml             # sources/taxonomy

※ GPU不要で回す方針 (open_clip は CPU でも可、件数規模なら現実的)。
※ AIバックエンドは親プロジェクトの差し替えI/F(DESIGN.md §6)に揃える。

================================================================================
10. 分析層との接続 (今回はスキーマ受けのみ)
================================================================================

将来 CBR 分析層が辞書/体系書をこう使う、という受けだけ用意:
  Retrieve : 新規課題(写真+音声→テキスト) を埋め込み → LanceDB近傍検索
             + category_5s/waste_type でフィルタ → 類似事例 top-k
  Reuse    : top-k 事例 + 紐づく Principle を Gemini に渡し改善案を生成
  Revise   : 工場長が採否・修正 (UIフェーズ)
  Retain   : 採用案を新 CaseRecord として辞書へ追記 (DBが育つ)
→ スキーマは Retain で「自社実事例」を同じ形で書き戻せる構造になっている。

================================================================================
11. Claude Code への着手チェックリスト
================================================================================

[ ] kb_mining/schema.py に CaseRecord / Principle を Pydantic で定義
[ ] kb_taxonomy_seed/tps_principles.yaml に TPS背骨を投入 (§7)
[ ] kb/sources.yaml を §5 の初期セットで作成
[ ] fetcher.py (web/pdf/image, raw キャッシュ)
[ ] extractor.py (Gemini マルチモーダル抽出 / analyze_core 流用)
[ ] normalizer.py (名寄せ + pHash dedupe + 新規型候補退避)
[ ] embedder.py (CLIP/Gemini 埋め込み, zero-shot)
[ ] loader.py (LanceDB + taxonomy 更新)
[ ] qa.py (confidence/カバレッジ レポート)
[ ] run.py (CLI オーケストレータ, --sources/--only/--stage)
[ ] requirements.txt へ §9 の依存を追記
[ ] .gitignore に kb/images, kb/vec, kb/_raw を追加 (成果物は重い)
[ ] README に本ナレッジベースの章を追記

未決事項 (実装前に判断したい点):
  ・画像埋め込みは open_clip(ローカル) か Gemini embedding(API) か
    → コスト/精度でDay5に判断。I/Fは差し替え可能に作る。
  ・"新規型候補" の昇格を完全自動にするか人手1ステップ挟むか
    → 体系の質を保つため当面は人手1ステップ推奨。

================================================================================
EOF
================================================================================
