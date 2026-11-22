# サブモジュール同期ログ 2026-11-23

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 0100f30 | d6c7070 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 5613487 | 5613487 | NO-CHANGE |

## 取り込み範囲

### `_creations-ai` 0100f30..d6c7070

```
d6c7070 制作途中レコードの他DB参照で持ち主の許可画像が消えないようにする
76b6fab chore: sync ai-dataset (creations-db@6491824e) — ai_training allowed: 187 [skip ci]
```

```
 AGENTS.md                                          |  2 +-
 ai-dataset/build-info.json                         | 12 +++----
 ai-dataset/image-index.json                        | 38 +++++++++++++++++++---
 ai-dataset/index.json                              | 12 +++----
 ai-dataset/manifest-training.jsonl                 | 12 +++----
 ai-dataset/manifest.jsonl                          | 37 +++++++++++----------
 ai-dataset/policy.json                             |  2 +-
 ai-dataset/works/Works_CommonReferences.json       |  2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |  2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |  2 +-
 ai-dataset/works/Works_NumberTales.json            | 31 +++++++++++++++++-
 ai-dataset/works/Works_PastDivers.json             |  2 +-
 ai-dataset/works/Works_ShauErRiders.json           |  2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  | 22 ++++++++++++-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |  2 +-
 ai-dataset/works/Works_UnauthedLogica.json         |  2 +-
 ai-dataset/works/Works_UnibyteLive.json            |  2 +-
 ai-dataset/works/Works_VirtuesUs.json              |  2 +-
 creations-db                                       |  2 +-
 scripts/build-dataset.js                           |  9 +++--
 scripts/lib/image-policy.test.js                   | 20 +++++++++---
 21 files changed, 155 insertions(+), 62 deletions(-)
```

### `_creations-ai/creations-db` a2d3a3f..6491824（ネスト）

```
6491824e Merge branch 'develop' into addon-ai-tag
b030645e DB構想更新(ナンバーテールズ)
```

```
 .../DataBases/db_SelfSecondary.json                |   2 +
 .../DataBases/db_SemiPrimary.json                  |  68 +++++++++++---
 .../Works_NumberTales/Dictionaries/dict_Class.json |   7 ++
 data/Works_NumberTales/lot.md                      | 104 ++++++++++-----------
 4 files changed, 118 insertions(+), 63 deletions(-)
```

## 最適化メモ

- 差分把握: CreationsAI の `scripts/build-dataset.js` で、他DBへの参照元（`_DBCrossLinkPath` など）が画像を拒否側に数える条件を権利軸（非公開・`AI_Optout`）に限定した。制作途中（`AI_Unready`）の参照元が、持ち主のレコードで許可された画像を消していた問題の修正。あわせて ai-dataset を再生成。CreationsDB 側は NumberTales の構想メモ（`lot.md`）と辞書 `dict_Class.json` の更新。
- 影響判定: `manifest.jsonl`・`manifest-training.jsonl`・`image-index.json`・`index.json` のキーパス集合は旧版と同一（追加・削除なし）。`character` レコードは 1511 → 1512 件、`ai_training.allowed: true` は 187 件で変化なし。`image-index.json` に許可画像が戻った分の項目が増えたのみ。参照パスと API の変更なし。
- 実施した変更: なし（最適化不要。スキーマ・フィールド名・参照パスに変化がなく、画像の許可判定の修正による許可画像の増加とデータ件数の増加のみのため）。
- テスト結果: `requirements.txt`・`requirements-mcp.txt` と pytest を入れた venv で `GEMINI_API_KEY= OPENAI_API_KEY= NOVELAI_API_KEY= python -m pytest tests -q` → 119 passed
