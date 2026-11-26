# サブモジュール同期ログ 2026-11-26

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | cbf732e | 8534de7 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 8ed42ab | 8ed42ab | NO-CHANGE |

## 取り込み範囲

### `_creations-ai` cbf732e..8534de7

```
8534de7 chore: sync ai-dataset (creations-db@fdb3b0c3) — ai_training allowed: 187 [skip ci]
```

```
 ai-dataset/build-info.json                         |  4 ++--
 ai-dataset/image-index.json                        |  2 +-
 ai-dataset/index.json                              |  4 ++--
 ai-dataset/manifest-training.jsonl                 | 22 +++++++++++-----------
 ai-dataset/manifest.jsonl                          | 22 +++++++++++-----------
 ai-dataset/policy.json                             |  2 +-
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
 18 files changed, 40 insertions(+), 40 deletions(-)
```

### `_creations-ai/creations-db` 6491824..fdb3b0c (ネスト)

```
fdb3b0c3 Merge branch 'develop' into addon-ai-tag
ac47e561 Merge pull request #73 from radiann-kswg/claude/issue63-image-costume-map
874f249a fix(addon): 再同期で arts の手入力行（共通指定・参考用・複数衣装）を消さない (#63)
08061bcc data(addon): #60 B/C の衣装差分画像を参考用として対応表へ反映 (#63)
a2cf4c90 feat(addon): 画像ごとの形態・衣装・参考用区分を Images_Appearance で扱う (#63)
aeb88332 Merge pull request #70 from radiann-kswg/claude/json-db-initial-display-order-5260fd
261f00d0 fix(characters): リンク指定なしの初期表示を db_meta.json の先頭タイトルにする
5c3fe2fe Merge pull request #69 from radiann-kswg/dependabot/npm_and_yarn/dev-minor-patch-cdc78de702
cf0df6a1 chore(deps-dev): bump the dev-minor-patch group with 3 updates
```

```
 .github/copilot-instructions.md                    |   2 +-
 AGENTS.md                                          |   2 +-
 CHANGELOG.md                                       |  12 +
 ...026-11-24_progress_issue63-image-costume-map.md |  60 ++++
 data/Works_NumberTales/DataBases/db_Primary.json   |  66 ++++
 .../DataBases/db_SemiPrimary.json                  |  16 +
 data/db_type.json                                  |   4 +-
 docs/appearance-detail-tools.md                    |  21 +-
 docs/schema-meta-processing.md                     |   2 +-
 package-lock.json                                  | 332 ++++++++++++++-------
 package.json                                       |   6 +-
 pages/characters.html                              |   2 +-
 pages/characters.js                                |   7 +-
 tests/data.images-appearance.test.js               |  98 ++++++
 tests/pages.characters.ui-output.test.js           |  13 +
 tests/sync-numbertales-art.test.js                 |  34 ++-
 tools/sync-numbertales-art.mjs                     |  43 ++-
 17 files changed, 583 insertions(+), 137 deletions(-)
```

## 最適化メモ

### 差分把握

- CreationsAI 本体はデータセットの再生成のみ。manifest の実質的な変化は、NumberTales の 5・25・35・44・66・68・69・85・222A・222B の `images.design_alt[]` の行に `characters` と `reference_only: true` が付いたこと（パスの増減なし）。
- 由来は CreationsDB#63（`Images_Appearance.designAlt_PNGPath` の参考用区分）。

### 影響判定

- このリポジトリの `src/utils/dataset.py` の `collect_reference_images()` は `preferred_reference_images` と `images.tails_unit` だけを使い、`design_alt` の行の項目（`characters` / `reference_only`）を読まない。`preferred_reference_images` は今回変化していない。
- `_group_illustrations()` は `images` 配下のパス文字列だけを数えるため、パスに変化が無い今回の更新で結果は変わらない。
- 以上から最適化不要。

### 実施した変更

- サブモジュールの Git リンクと本ログのみ。

### テスト結果

- `GEMINI_API_KEY= OPENAI_API_KEY= NOVELAI_API_KEY= python -m pytest tests -q` → 144 passed。
