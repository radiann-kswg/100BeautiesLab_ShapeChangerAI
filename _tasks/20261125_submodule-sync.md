# サブモジュール同期ログ 2026-11-25

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | d6c7070 | cbf732e | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 5613487 | 8ed42ab | UPDATED |

## 取り込み範囲

### `_creations-ai` d6c7070..cbf732e

```
cbf732e chore: sync ai-dataset (creations-db@6491824e) — ai_training allowed: 187 [skip ci]
6ebc2f9 Merge pull request #6 from radiann-kswg/claude/angry-vaughan-986d03
01ee292 feat: 画像ごとの形態・衣装・参考用区分を manifest と代表画像選択へ反映 (CreationsDB #63)
```

```
 AGENTS.md                           |  3 +-
 CHANGELOG.md                        |  7 ++++
 ai-dataset/manifest-training.jsonl  |  2 +-
 ai-dataset/manifest.jsonl           |  2 +-
 ai-dataset/policy.json              |  2 +-
 scripts/build-dataset.js            | 80 +++++++++++++++++++++++++------------
 scripts/lib/dataset-helpers.js      | 16 +++++---
 scripts/lib/dataset-helpers.test.js | 13 ++++++
 scripts/lib/image-policy.test.js    | 10 +++--
 9 files changed, 96 insertions(+), 39 deletions(-)
```

ネストの `_creations-ai/creations-db` は 6491824 のまま（変化なし）。

### `VRCShader_ShapeChange` 5613487..8ed42ab

```
8ed42ab Migrate legacy ShapeChange assets on VPM install (1.0.1)
```

```
 .github/scripts/sync_from_dev.py |  9 +++++++--
 .github/workflows/release.yml    |  5 +++++
 CHANGELOG.md                     |  5 +++++
 Editor.meta                      |  2 +-
 FurTwoPass.meta                  |  2 +-
 README.md                        | 16 ++++++++++------
 Validation.meta                  |  2 +-
 package.json                     | 35 +++++++++++++++++++++++++++++++++--
 8 files changed, 63 insertions(+), 13 deletions(-)
```

## 最適化メモ

- 差分把握: CreationsAI が CreationsDB #63 に対応し、`Images_Appearance` の `arts_PNGPath` 以外の画像フィールドと `Costume` / `ReferenceOnly` を読むようになった。`images.arts` / `images.design_alt` の各要素に `form_common` / `costume` / `costumes` / `costume_common` / `reference_only` を投影する（いずれも許諾は変えない）。`preferred_reference_images` の形態別代表から、参考用の画像と形態の手がかりが無い未確認の arts を外した。ai-dataset は `policy.json` の説明文と manifest のポリシー見出し行のみ変化。
- 影響判定: 追加はオプションのフィールドのみで、既存キー（`path` / `form` / `forms` / `characters`）の意味・型は不変。現行の `manifest.jsonl`・`manifest-training.jsonl` で新フィールドを持つレコードはまだ無い（出現はポリシー見出し行の説明文のみ）。参照パスと API の変更なし。
  - ShapeChangerAI の `src/utils/dataset.py` の `collect_reference_images` は上流の `preferred_reference_images` と `tails_unit` だけを使い、arts の要素を直接読まない。#63 の代表選択の変更（参考用・未確認 arts の除外）はそのまま反映される。
- 差分把握（VRCShader_ShapeChange）: 1.0.1。旧 `.unitypackage` と VPM 版の `ShapeChange.Editor` の重複を解消する移行処理（`package.json` の設定、フォルダーの `.meta` GUID、リリース用スクリプト）と README の導入手順の更新。
- 影響判定（VRCShader_ShapeChange）: パイプラインが寸法を読む `ShapeChange.hlsl` と `ShapeChangeProperties.lilblock` は不変。`src/shape/` は `package.json`・`.meta`・README を読まない。`vm_bundle` が書き出す 2 ファイルも同じ。
- 実施した変更: なし（最適化不要。CreationsAI の追加はオプションのフィールドのみで既存フィールド・参照パス・API は不変、シェーダーの寸法定義も不変のため）。
- テスト結果: `requirements.txt`・`requirements-mcp.txt` と pytest を入れた venv で `GEMINI_API_KEY= OPENAI_API_KEY= NOVELAI_API_KEY= python -m pytest tests -q` → 119 passed
