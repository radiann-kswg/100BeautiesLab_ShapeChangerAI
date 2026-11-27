# サブモジュール更新ログ (20261128)

## 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 7404f01 | 9de1627 | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 56c0c82 | 6fc55c7 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

### `_creations-ai` 7404f01..9de1627

```
9de1627 chore: sync ai-dataset (creations-db@6fc55c78) — ai_training allowed: 187 [skip ci]
```

```
 ai-dataset/build-info.json                         |  4 ++--
 ai-dataset/image-index.json                        |  2 +-
 ai-dataset/index.json                              |  4 ++--
 ai-dataset/manifest-training.jsonl                 |  4 ++--
 ai-dataset/manifest.jsonl                          |  8 ++++----
 ai-dataset/policy.json                             |  2 +-
 ai-dataset/works/Works_CommonReferences.json       |  2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |  2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |  2 +-
 ai-dataset/works/Works_NumberTales.json            |  2 +-
 ai-dataset/works/Works_PastDivers.json             |  2 +-
 ai-dataset/works/Works_ShauErRiders.json           |  2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  | 14 +++++++-------
 ai-dataset/works/Works_StardustVsKaleidoscope.json |  2 +-
 ai-dataset/works/Works_UnauthedLogica.json         |  2 +-
 ai-dataset/works/Works_UnibyteLive.json            |  2 +-
 ai-dataset/works/Works_VirtuesUs.json              |  2 +-
 creations-db                                       |  2 +-
 18 files changed, 30 insertions(+), 30 deletions(-)
```

### `_creations-ai/creations-db` 56c0c82..6fc55c7

```
6fc55c78 Merge branch 'develop' into addon-ai-tag
4a0534ae DB構想追加(豹変系女子)
```

```
 data/Dictionaries/dict_RaceType.json               |  6 ++++
 .../DataBases/db_SemiPrimary.json                  | 40 ++++++++++++++++++++--
 2 files changed, 44 insertions(+), 2 deletions(-)
```

## 最適化メモ

- 差分把握: CreationsDB は「DB構想追加(豹変系女子)」で `dict_RaceType.json` に `Half-Humanoid`（basis: Human / Humanoid）を追加し、豹変系女子 `db_SemiPrimary.json` の 2 レコード（旧 id `2` / `7`）に名前を付与。CreationsAI はそれに合わせて ai-dataset を再生成（`ai_training allowed: 187` は据え置き）。
- 影響判定: `manifest-training.jsonl` の character は 187 件で旧版と同数・同じ id 集合（変わったのは header の生成時刻と `dict_RaceType` 辞書行だけ）。id が変わった豹変系女子 SemiPrimary の 2 件は `isPrivate: true` で `ai_training.allowed: false` のまま、学習・生成の対象外。RaceType は辞書駆動で読み、値の固定リストを持たないので、辞書への追加でコードの変更は要らない。スキーマ・フィールド名・API・参照パスの変更なし。
- 実施した変更: 最適化不要（gitlink の追従とこのログのみ）。
- テスト結果: 課金 API キーを空にして `python -m pytest tests -q` → 175 passed。`tests/test_*.py` を 1 ファイルずつスクリプト実行（`OUTPUT_SINK=local`）→ 失敗なし。
