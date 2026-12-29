# サブモジュール同期ログ（2026-12-30）

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | b9912ee | 320fa41 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | ed7d0a4 | ed7d0a4 | NO-CHANGE |
| `_creations-ai/creations-db`（入れ子） | — | e088cac | 3be221a | 親の記録に追従 |

## 取り込み範囲

### _creations-ai (b9912ee..320fa41)

```
320fa41 chore: sync ai-dataset (creations-db@3be221a9) — ai_training allowed: 206 [skip ci]
```

```
 ai-dataset/build-info.json                         |  10 +-
 ai-dataset/image-index.json                        |   4 +-
 ai-dataset/index.json                              |   8 +-
 ai-dataset/manifest-training.jsonl                 |  10 +-
 ai-dataset/manifest.jsonl                          |  64 ++-
 ai-dataset/policy.json                             |   4 +-
 ai-dataset/works/Works_CommonReferences.json       |   2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |   2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |   2 +-
 ai-dataset/works/Works_NumberTales.json            |   2 +-
 ai-dataset/works/Works_PastDivers.json             |   2 +-
 ai-dataset/works/Works_ShauErRiders.json           |   2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  |   2 +-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |   2 +-
 ai-dataset/works/Works_UnauthedLogica.json         | 611 ++++++++++++++++++++-
 ai-dataset/works/Works_UnibyteLive.json            |   2 +-
 ai-dataset/works/Works_VirtuesUs.json              |   2 +-
 creations-db                                       |   2 +-
 18 files changed, 682 insertions(+), 51 deletions(-)
```

### _creations-ai/creations-db（入れ子, e088cac..3be221a）

```
3be221a9 Merge branch 'develop' into addon-ai-tag
bbe4f578 DB情報更新(アンオースドロジカ) その11
2d789644 DB情報更新(アンオースドロジカ) その10
581a6829 指示書更新(ローカル環境に sub4 を追加)
```

```
 .github/copilot-instructions.md                    |    8 +-
 AGENTS.md                                          |    8 +-
 CHANGELOG.md                                       |    6 +
 .../2026-12-28_progress_ul-7274-codex-drafts.md    |   56 +
 .../2026-12-28_progress_ul-same-logica-tests.md    |   19 +
 .../DataBases/db_Mobs7274.json                     | 1868 +++++++++++++-------
 .../Works_UnauthedLogica/DataBases/db_Mobs755.json |  572 +-----
 data/Works_UnauthedLogica/DataBases/db_type.json   |   10 +
 .../Dictionaries/dict_MobClass.json                |   10 +
 .../ss_mechaUAL-74x11-armoredMechanism.png         |  Bin 721338 -> 719072 bytes
 .../7274IS11/ss_mechaUAL-74x11-armoredPose.png     |  Bin 571916 -> 568735 bytes
 .../7274IS11/ss_mechaUAL-74x11-rearDeployment.png  |  Bin 547923 -> 546265 bytes
 .../7274IS11/ss_mechaUAL-74x11-transformation.png  |  Bin 976951 -> 972445 bytes
 .../ss_mechaUAL-74x20-armoredMechanism.png         |  Bin 849589 -> 844416 bytes
 .../7274IS20/ss_mechaUAL-74x20-armoredPose.png     |  Bin 809093 -> 805599 bytes
 .../7274IS20/ss_mechaUAL-74x20-rearDeployment.png  |  Bin 540534 -> 537347 bytes
 .../7274IS20/ss_mechaUAL-74x20-transformation.png  |  Bin 944831 -> 938765 bytes
 data/db_meta.json                                  |    1 +
 docs/viewer-guide.md                               |   10 +-
 tests/data.field-order.test.js                     |   31 +-
 tests/enrich.index-alias-dict.test.js              |   69 +-
 tests/pages.characters.ui-output.test.js           |   62 +-
 tests/pages.characters.url-params.test.js          |   58 +-
 tools/normalize-field-order.mjs                    |    4 +-
 24 files changed, 1533 insertions(+), 1259 deletions(-)
```

## 最適化メモ

- 差分把握: 上流はアンオースドロジカの DB 情報更新（`db_Mobs7274.json`・`db_Mobs755.json` の内容、`dict_MobClass.json` に区分 2 件追加、`db_meta.json` のフィールド一覧に `SameLogica_DBLink` を 1 行追加）と、それを受けた `ai-dataset` の再ビルド。`total_characters` は 1557 → 1587（増えた 30 件はアンオースドロジカで、学習不許可側）。`ai_training allowed` は 206 のまま。
- 影響判定: `manifest-training.jsonl` の差分はヘッダー行と `work_type_definitions`（アンオースドロジカ）4 行だけで、character レコードとフィールド名・スキーマは変わっていない。DB キーの改名・分割、参照パスの変更も無い。`src/` は `db_meta.json` を `CreationWorks` と列挙定義の参照にしか使っておらず、追加されたフィールド名を読む処理は無い。
- 実施した変更: 最適化不要（gitlink の更新と本ログのみ）。
- テスト結果: `python -m pytest tests -q`（課金 API キーは空）で 246 passed。デプロイのワークフローと同じ 1 ファイルずつのスクリプト実行（`tests/test_*.py` 19 ファイル）も全て成功。
