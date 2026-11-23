# サブモジュール同期ログ 2026-11-22

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 68a873a | 7dbd599 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 5613487 | 5613487 | NO-CHANGE |

## 取り込み範囲

### `_creations-ai` 68a873a..7dbd599

```
7dbd599 chore: sync ai-dataset (creations-db@d6ca65e8) — ai_training allowed: 187 [skip ci]
64cc1e7 chore: sync ai-dataset (creations-db@a1c017ab) — ai_training allowed: 187 [skip ci]
2461188 chore: sync ai-dataset (creations-db@d9d0ce96) — ai_training allowed: 187 [skip ci]
```

```
 ai-dataset/build-info.json                         |    22 +-
 ai-dataset/image-index.json                        |     7 +-
 ai-dataset/index.json                              |     8 +-
 ai-dataset/manifest-training.jsonl                 |    62 +-
 ai-dataset/manifest.jsonl                          |   844 +-
 ai-dataset/policy.json                             |     2 +-
 ai-dataset/works/Works_CommonReferences.json       |     2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |     2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |     2 +-
 ai-dataset/works/Works_NumberTales.json            | 15328 ++++++++++++++++++-
 ai-dataset/works/Works_PastDivers.json             |     2 +-
 ai-dataset/works/Works_ShauErRiders.json           |     2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  |     2 +-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |     2 +-
 ai-dataset/works/Works_UnauthedLogica.json         |     2 +-
 ai-dataset/works/Works_UnibyteLive.json            |     2 +-
 ai-dataset/works/Works_VirtuesUs.json              |     2 +-
 creations-db                                       |     2 +-
 18 files changed, 15946 insertions(+), 349 deletions(-)
```

### `_creations-ai/creations-db` 09b475e..d6ca65e（ネスト）

```
d6ca65e8 Merge pull request #68 from radiann-kswg/auto/aihints-structural-resync
1763f484 AIHints: 構造的再同期（自動生成）
a1c017ab Merge remote-tracking branch 'origin/develop' into addon-ai-tag
388d9a8e AIHints更新
5ac70a09 DB進捗更新(ナンバーテールズ)
90eb1583 Merge branch 'develop' into addon-ai-tag
8a5b2ad7 NumberTales の設定画に合わせて瞳・髪の共通外見を補完 (#67)
d9d0ce96 AIHintsの非公開DB判定とマージ後の回帰テストを修正
b4f63dc8 Merge branch 'develop' into addon-ai-tag
30792d7e AIオプトアウト機能強化など
```

```
 .github/copilot-instructions.md                    |    2 +
 AGENTS.md                                          |    2 +
 CHANGELOG.md                                       |   14 +
 .../2026-11-21_progress_issue67-aihints-common.md  |   33 +
 ...26-11-21_progress_review-next-implementation.md |   62 +
 data/Works_NumberTales/DataBases/db_Primary.json   | 1523 +++++++++++++++-----
 .../DataBases/db_SelfSecondary.json                |  139 +-
 .../DataBases/db_SemiPrimary.json                  |  249 ++++
 data/Works_NumberTales/DataBases/db_meta.json      |   46 +-
 .../Images/DB_Primary/concept/cnsp_imgNTS-95.png   |  Bin 0 -> 34248 bytes
 docs/ai-hints-usage.md                             |    7 +-
 docs/api-sw-spec.md                                |    8 +-
 docs/deploy-howto.md                               |    8 +
 docs/third-party-policy.md                         |    2 +
 pkg/cloudflare/scripts/migrate-common.mjs          |   47 +-
 pkg/cloudflare/scripts/migrate.mjs                 |   10 +-
 tests/data.shape.test.js                           |    4 +-
 tests/migrate-common.test.js                       |   37 +-
 tests/patch-aihints.gates.test.js                  |   37 +-
 tests/patch-aihints.optout-images.test.js          |   10 +-
 tests/patch-aihints.resync.test.js                 |   16 +
 tests/patch-appearance-detail.test.js              |    7 +
 tests/pkg.nodejs.test.js                           |    2 +-
 tools/patch-aihints.mjs                            |   35 +-
 24 files changed, 1848 insertions(+), 452 deletions(-)
```

## 最適化メモ

- 差分把握: CreationsAI の ai-dataset 再生成 3 回分。CreationsDB 側は NumberTales のキャラクター DB 拡充（db_Primary / db_SemiPrimary / db_SelfSecondary）、AIHints の構造的再同期、AI オプトアウト判定まわりのツール・テスト修正。
- 影響判定: `manifest.jsonl` の `character` レコードが 732 → 1511 件、`work_type_definitions` が 28 → 29 件に増加。レコードのフィールド名集合、`manifest-training.jsonl`・`image-index.json`・`index.json`・works JSON のキー構造は旧版と同一（キーパスの差分なし）。参照パスと API の変更なし。
- 実施した変更: なし（最適化不要。スキーマ・フィールド名・参照パスに変化がなく、データ件数の増加のみのため）。
- テスト結果: `GEMINI_API_KEY= OPENAI_API_KEY= NOVELAI_API_KEY= python -m pytest tests -q` → 119 passed

## 追加同期（11:55・手動。CreationsDB Issue #28 のクローズを受けて）

| サブモジュール | 旧 | 新 | 結果 |
|---|---|---|---|
| `_creations-ai` | 7dbd599 | 0100f30 | FF で取り込み |
| `_creations-ai/creations-db` | d6ca65e | a2d3a3f | CreationsAI 0100f30 が固定する版へ追従 |

### 最適化メモ

- 取り込んだ更新: CreationsDB #28 の対応。NumberTales の完成絵ごとに確認済みの登場人物と形態を記録し、CreationsAI が `images.arts[].characters` に投影した。
- 実施した変更: なし。`images.arts[]` の既存の項目にキーが足されただけで、パスと既存キーは変わらない。このリポジトリは部位図では `tails_unit` だけを使い、完成絵の選び方にも影響しない。
- テスト結果: `tests/test_*.py` を `.venv` で個別に実行 → 119/119 passed（API キーは空）。
