# サブモジュール更新ログ (20261127)

## 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 8534de7 | 05bc698 | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | fdb3b0c | 3f646ce | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 8ed42ab | 6598a3d | UPDATED |

## 取り込み範囲

### `_creations-ai` 8534de7..05bc698

```
05bc698 chore: sync ai-dataset (creations-db@3f646ce1) — ai_training allowed: 187 [skip ci]
eea86d3 ci: Claude Code の自動コードレビューを追加
e78b6ba chore: sync ai-dataset (creations-db@5e9288aa) — ai_training allowed: 187 [skip ci]
bf1f8b6 Merge pull request #7 from radiann-kswg/claude/newyear-form-refs
dbbd60c fix: 形態別の代表で設定資料の形態・参考用区分を確認する
26306c4 feat: 年賀絵の形態を preferred_reference_images へ反映 (CreationsDB #75)
a4facf4 chore: sync ai-dataset (creations-db@5e9288aa) — ai_training allowed: 187 [skip ci]
```

```
 .github/workflows/claude-code-review.yml           | 31 +++++++++++++++++
 AGENTS.md                                          |  3 +-
 CHANGELOG.md                                       |  7 ++++
 ai-dataset/build-info.json                         |  4 +--
 ai-dataset/image-index.json                        |  2 +-
 ai-dataset/index.json                              |  4 +--
 ai-dataset/manifest-training.jsonl                 |  4 +--
 ai-dataset/manifest.jsonl                          |  4 +--
 ai-dataset/policy.json                             |  6 ++--
 ai-dataset/works/Works_CommonReferences.json       |  2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |  2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |  2 +-
 ai-dataset/works/Works_NumberTales.json            |  2 +-
 ai-dataset/works/Works_PastDivers.json             |  2 +-
 ai-dataset/works/Works_ShauErRiders.json           |  2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  |  2 +-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |  2 +-
 ai-dataset/works/Works_UnauthedLogica.json         |  2 +-
 ai-dataset/works/Works_UnibyteLive.json            |  2 +-
 ai-dataset/works/Works_VirtuesUs.json              |  2 +-
 creations-db                                       |  2 +-
 scripts/build-dataset.js                           | 18 ++++++----
 scripts/lib/dataset-helpers.js                     | 40 ++++++++++++++++++----
 scripts/lib/dataset-helpers.test.js                | 32 +++++++++++++++++
 scripts/lib/image-policy.test.js                   | 16 +++++++--
 scripts/validate-dataset.js                        | 10 +++---
 26 files changed, 160 insertions(+), 45 deletions(-)
```

### `_creations-ai/creations-db` fdb3b0c..3f646ce

```
3f646ce1 ci: Claude Code の自動コードレビューを追加
5e9288aa Merge pull request #76 from radiann-kswg/claude/issue75-kamitsu-formation
7a212a58 data(addon): 巳刻カミツの年賀絵に形態を対応付け、normal の代表画像を置く (#75)
```

```
 .github/workflows/claude-code-review.yml          | 31 +++++++++++++++++++++++
 data/Works_ShauErRiders/DataBases/db_Primary.json | 12 ++++++++-
 2 files changed, 42 insertions(+), 1 deletion(-)
```

### `VRCShader_ShapeChange` 8ed42ab..6598a3d

```
6598a3d ci: Claude Code の自動コードレビューを追加
```

```
 .github/workflows/claude-code-review.yml | 31 +++++++++++++++++++++++++++++++
 1 file changed, 31 insertions(+)
```

## 最適化メモ

### 1. 差分把握

- CreationsAI: `Images_Appearance` の投影先を `arts` / `design_alt` から `images.*` の全カテゴリへ拡大（CreationsDB #75）。対応表にある画像は、文字列から `{path, form, ..., characters}` へ広がる。
- `preferred_reference_images.forms` に `corefolder` / `humanoid` 以外の形態キー（獣爾騎兵の `normal` / `beasted`）が入りうる。
- 現行 manifest の実測: オブジェクト形式の画像は `arts` 141 件・`design_alt` 16 件・`new_year` 4 件。
- CreationsDB: 巳刻カミツの年賀絵に形態を対応付けたデータ変更と CI ワークフロー追加のみ。
- VRCShader_ShapeChange: `.github/workflows/claude-code-review.yml` の追加のみ。シェーダー本体（`ShapeChange.hlsl` / `ShapeChangeProperties.lilblock`）は無変更。

### 2. 影響判定

- `src/utils/dataset.py` の公式参照画像選択は、`images.corefolder` と `images.tails_unit` を文字列のまま候補へ入れていた。オブジェクトになると `isinstance(rel, str)` で黙って落ちる。→ 最小限の追従が必要。
- `_image_paths`（所有画像の集合）は辞書を再帰するので影響なし。`preferred_reference_images.forms.<form>` は形態キーで引くだけなので、新しい形態キーが増えても壊れない。
- シェーダーの寸法読み取り（`src/shape/vrc_source.py`）は影響なし。

### 3. 実施した変更

- `src/utils/dataset.py`: `_category_paths()` を追加し、`corefolder` / `tails_unit` の候補を文字列・`{path, ...}` の両方から取り出す（`reference_only` は除く）。
- `tests/test_image_category_objects.py`: `_category_paths()` の単体テストを追加。

### 4. テスト結果

- `GEMINI_API_KEY= OPENAI_API_KEY= NOVELAI_API_KEY= python -m pytest tests -q` → 175 passed。
