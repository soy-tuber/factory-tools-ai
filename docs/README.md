# Room Redesign（静的版）

roomGPT と同じことを **サーバーなし** で行う単一HTMLアプリ。部屋の写真をアップロードすると、
スタイルを変えた部屋を生成し、before/after スライダーで比較できます。

## 動かし方

### ローカル
`index.html` をブラウザで開くだけ（ビルド不要・サーバー不要）。

### GitHub Pages
1. GitHub のリポジトリ → **Settings** → **Pages**
2. **Source** で `Deploy from a branch` を選択
3. Branch に `claude/factory-ai-tool-cv6e8`（または main にマージ後は `main`）、
   フォルダに **`/docs`** を選んで **Save**
4. 数十秒後 `https://<ユーザー名>.github.io/factory-tools-ai/` で公開される

## APIキー

画面上部でご自身の **Gemini API キー** を入力します
（取得: https://aistudio.google.com/apikey ）。

- キーは **ブラウザの localStorage にのみ保存**され、Google 以外には送信されません
- 静的サイトなのでサーバー側にキーを置く必要がなく、Secrets 設定も不要です
  （本リポジトリの Streamlit アプリと同じ設計思想）
- 生成のたびに**ご自身のキーで課金**されます（画像1枚あたり数円〜十数円程度）

## 構成

| 項目 | 内容 |
|---|---|
| ホスティング | 静的（GitHub Pages / ローカル / 任意の静的ホスト） |
| ビルド | 不要（単一HTML、依存パッケージなし） |
| 画像生成 | Gemini 画像編集モデルをブラウザから直接呼び出し |
| キー管理 | ユーザー入力 + localStorage |

## roomGPT との違い

オリジナルの roomGPT は Next.js + Replicate(ControlNet) のサーバーアプリで、
GitHub Pages のような静的ホスティングでは動作しません。理由は3点：

1. GitHub Pages は静的ファイルのみで、Next.js の API ルートが動かない
2. Replicate の API トークンはサーバー側で秘匿する必要がある
3. Replicate はブラウザからの直接呼び出しを CORS で拒否する

そのため本アプリは、**ブラウザから直接呼べる Gemini** に差し替え、
**キーはユーザー自身が入力する**方式で静的化しています。
UI（アップロード → スタイル選択 → before/after スライダー）は roomGPT を踏襲しています。

## うまく動かないとき

- **モデル名エラー** → 「詳細設定」でモデル名を変更（画像生成対応モデルである必要があります）
- **画像が返らない** → 画面にAPIのエラーメッセージをそのまま表示します
- **Failed to fetch** → ネットワークまたは CORS。ブラウザのコンソールを確認してください
