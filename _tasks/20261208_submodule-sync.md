# サブモジュール同期ログ (20261208)

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| _creations-ai | origin/master | 669e7a7 | 378f7f5 | UPDATED |
| _creations-ai/creations-db (ネスト) | addon-ai-tag | 3619e3b | 5bdccdb | 親の記録に追従 |
| VRCShader_ShapeChange | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

### _creations-ai (669e7a7..378f7f5)

```
378f7f5 chore: sync ai-dataset (creations-db@5bdccdb4) — ai_training allowed: 202 -> 203 [skip ci]
```

 18 files changed, 172 insertions(+), 36 deletions(-)

### _creations-ai/creations-db (3619e3b..5bdccdb)

```
5bdccdb4 Merge branch 'develop' into addon-ai-tag
a1d71c12 DB進捗更新(獣爾騎兵) 続き
aae9d388 Merge branch 'develop' into addon-ai-tag
22cb384a DB進捗更新(獣爾騎兵)
c5793e5e 進捗ログ更新＆キャラデザ資料訂正
```

 3 files changed, 208 insertions(+), 5 deletions(-)

## 最適化メモ

- 差分把握: `_creations-ai` の 1 コミットはデータセットの再ビルドで、獣爾騎兵（`#Works_ShauErRiders`）に学習可のキャラクター「未刻ユメウツゝ」が 1 件追加された（`ai_training allowed: 202 -> 203`、`total_characters: 1516 -> 1521`、`image_ref_stats.resolved: 542 -> 543`）。そのほかの `ai-dataset/` の変更は `generated_at`・`submodule_commit`・`policy_source.commit` などのメタ情報。ネストの creations-db は獣爾騎兵の DB 進捗更新（`db_Primary.json`）とキャラデザ資料・進捗ログの訂正。
- 影響判定: 追加レコードのトップレベルのキー構成は既存レコードと同一で、`data` 内のフィールドもすべて既存レコードで使われているもの。スキーマ・フィールド名・`manifest-training.jsonl` の前提・API・参照パスへの影響なし。
- 実施した変更: なし（最適化不要）。
- テスト: 課金 API キーを空にして `python -m pytest tests -q` → 224 passed。デプロイのワークフローと同じ 1 ファイルずつのスクリプト実行（`OUTPUT_SINK=local`）も全ファイル成功。 VisionReview は requirements.txt の固定 SHA (f897a76) をローカル clone からインストールして実行（archive の URL は 403 で取得できないため）。
