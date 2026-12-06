# サブモジュール同期ログ (20261207)

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| _creations-ai | origin/master | 23dadcd | 669e7a7 | UPDATED |
| _creations-ai/creations-db (ネスト) | addon-ai-tag | 2a4182e | 3619e3b | 親の記録に追従 |
| VRCShader_ShapeChange | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

### _creations-ai (23dadcd..669e7a7)

```
669e7a7 chore: sync ai-dataset (creations-db@3619e3b4) — ai_training allowed: 202 [skip ci]
cddd323 chore: sync ai-dataset (creations-db@e04af24f) — ai_training allowed: 202 [skip ci]
```

 18 files changed, 21 insertions(+), 21 deletions(-)

### _creations-ai/creations-db (2a4182e..3619e3b)

```
3619e3b4 Merge branch 'develop' into addon-ai-tag
fccf0f55 feat(tools): ロールプレイ写しの同期でクローンの場所をリポジトリごとに指定できるようにする
e04af24f Merge branch 'develop' into addon-ai-tag
20e102c4 進捗ログ更新(Issue対応) 続き
6d5d3b48 進捗ログ更新(Issue対応)
```

 7 files changed, 95 insertions(+), 3 deletions(-)

## 最適化メモ

- 差分把握: `_creations-ai` の 2 コミットはいずれもデータセットの再ビルド（`ai_training allowed: 202` のまま）。`ai-dataset/` の変更は `generated_at`・`submodule_commit`・`policy_source.commit` などのメタ情報だけで、レコードの中身・件数は不変。ネストの creations-db はロールプレイ写し同期ツール（`tools/sync-roleplay-consumers.mjs`）の改良と進捗ログ・CHANGELOG・docs の更新。
- 影響判定: スキーマ・フィールド名・`manifest-training.jsonl` の前提・API・参照パスへの影響なし。
- 実施した変更: なし（最適化不要）。
- テスト: 課金 API キーを空にして `python -m pytest tests -q` → 221 passed。デプロイのワークフローと同じ 1 ファイルずつのスクリプト実行（17 ファイル）も全件成功。VisionReview は固定 SHA (f897a76) をローカル clone からインストール（archive の URL は 403）。

### PR #69 のコンフリクト解決

- GitHub 上で `dirty`（衝突）。原因は `_creations-ai` の gitlink: main 側（#68）が 23dadcd、develop 側が 669e7a7。
- 両方とも CreationsAI の origin/master に存在し、669e7a7 は 23dadcd の子孫（fast-forward）。新しい 669e7a7 を採用。ネストの creations-db も 3619e3b（origin/addon-ai-tag に存在）で古いビルドへは戻らない。
- `git merge --no-ff origin/main` で取り込み。ほかのファイルの衝突は無く、マージ後のツリーは develop 先端（テスト済み: pytest 221 passed・スクリプト実行 17 ファイル成功）と同一。
