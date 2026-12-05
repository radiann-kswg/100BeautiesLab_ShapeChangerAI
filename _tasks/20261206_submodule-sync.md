# サブモジュール同期ログ (20261206)

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| _creations-ai | origin/master | 59e7464 | 13db8c4 | UPDATED |
| _creations-ai/creations-db (ネスト) | addon-ai-tag | 935ae0f | 5db76b2 | 親の記録に追従 |
| VRCShader_ShapeChange | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

### _creations-ai (59e7464..13db8c4)

```
13db8c4 chore: sync ai-dataset (creations-db@5db76b2a) — ai_training allowed: 190 -> 202 [skip ci]
39aa251 Merge pull request #13 from radiann-kswg/claude/project-thread-0jt08k
4850419 chore: sync ai-dataset (creations-db@6ca7f0c0) — ai_training allowed: 190 [skip ci]
f00f32e Merge pull request #12 from radiann-kswg/claude/project-thread-8n90to
e96d14b カテゴリの非推奨を 3 軸マッチャの選択結果だけで決める
5657c23 docs: CLAUDE.md を @import しない薄い入口にする
2e4360c Images 以外で宣言した持ち主画像にも非推奨を登録する
a041c2c 条件付きカテゴリの AI_Optout: null をタイトル単独マップへ集約しない
6f99058 作品・DB・カテゴリの AI_Optout: null を非推奨として扱う
e3db0bd chore: sync ai-dataset (creations-db@6ca7f0c0) — ai_training allowed: 190 [skip ci]
a98d069 内容ポリシーの条件と注釈を配布データに保持
3a281a5 chore: sync ai-dataset (creations-db@6ca7f0c0) — ai_training allowed: 190 [skip ci]
a339f32 chore: sync ai-dataset (creations-db@c33246e6) — ai_training allowed: 190 [skip ci]
1c6cc06 chore: sync ai-dataset (creations-db@0002220d) — ai_training allowed: 190 [skip ci]
1f2d66a chore: sync ai-dataset (creations-db@95b3098a) — ai_training allowed: 190 [skip ci]
e59bccf chore: sync ai-dataset (creations-db@fb4988bf) — ai_training allowed: 187 -> 190 [skip ci]
```

 26 files changed, 3557 insertions(+), 682 deletions(-)

### _creations-ai/creations-db (935ae0f..5db76b2、109 コミット。先頭 30 件)

```
5db76b2a ワークフロー改善
eda85858 データセット・テスト回路周り整備
b7abfd4c 進捗ログ・ドキュメント更新 続き
9161de78 Merge branch 'develop' into addon-ai-tag
f061cc62 AGNETS設定周り・データセットポリシー周り整備
d5df93ad AIオプトアウト設定整備
df8c0327 進捗ログ更新
6ca7f0c0 Merge branch 'develop' into addon-ai-tag
a7e94590 ガイドライン回り整備
c33246e6 Merge branch 'develop' into addon-ai-tag
73981ef3 UI周り(GitHub Pages全体)・URL解決周り(相関図)大幅刷新
0d5c24a5 ガイドラインを厳重化
989bf0c1 Merge pull request #111 from radiann-kswg/docs/drive-mirror-scripts
2398f178 tools/mirror: keep multi-line work titles intact when converting ICS
acbb4e2c tools/mirror: exit non-zero when --prune fails to trash an old copy
30787c04 tools/mirror: fix CodeQL string-escaping alerts
144d7d5b tools: add Drive mirror scripts for the birthday calendar
f2d3666e Merge pull request #109 from radiann-kswg/claude/project-thread-4ugvxx
2dde7369 test: 公開パッケージ @radiann-kswg/trit-logic で強 Kleene の3値論理を検証
0002220d feat(ai): 非推奨の素材を公式参照の自動選定から外す
8acc4cf9 Merge branch 'develop' into addon-ai-tag
c1c6e131 data: 制作途中のコアフォルダVRM 8体を登録
ba93cdc2 feat: 制作途中・AI生成素材のAI利用を非推奨として扱う
d1345ca8 Merge pull request #108 from radiann-kswg/claude/ual-mecha-wip-ai
d4242b54 SASSコンパイル
419e88af data: Images_WIP / VRMs_WIP を宣言し、UnauthedLogica の mechaWip_PNGPath に isWIP を付ける
85bcc893 feat: 進捗画像の印（isWIP / Images_WIP / VRMs_WIP）と「進捗」バッジを足す
95b3098a Merge branch 'develop' into addon-ai-tag
38ddfdb0 モチーフ元トピック更新(ナンバーテールズ＆人形兵ゼロイド)
169a21f0 feat(UnauthedLogica): オートマトンの Images にメカデザイン検討(WIP・AI生成)の欄を足す
```

 178 files changed, 9950 insertions(+), 1773 deletions(-)

## 最適化メモ

- 差分把握: 上流は内容ポリシーの条件と注釈を配布データ (policy.json) に保持するようになり、作品・DB・二次創作カテゴリの `AI_Optout: null` を「非推奨」として扱う（`ai_training.allowed: true` のまま `discouraged: true`、非推奨の画像は `preferred_reference_images` から外れる）。運命線探偵 (FLInvestigator78) の各 DB が `AI_Optout: null` になり、許可キャラクターは 190 -> 202 件。
- 影響判定: 生成ゲートは `ai_training.allowed` を読むだけで、代表参照は上流が選んだ `preferred_reference_images` を使うため、ゲートと参照選定の変更は不要。テストで `test_dataset_gate.py::test_characters_are_found_by_their_index_badge` が失敗: 運命線探偵のカード (#DB_Primary 32 / 33) と、今回新たに許可された持ち主 (#DB_PrimaryDealer 10 / 11: 錦野 舞・錦野 歌嫁) が同じ索引 Card (Dealer 79 / 80) を持ち、バッジ `FLI-D79` / `FLI-D80` が 2 件ずつに当たる。`find_character` は推測で選ばず複数該当で止める（fail-closed）ので、実装の振る舞いは正しいと判断。
- 実施した変更: `tests/test_dataset_gate.py` の「許可キャラクターは全員バッジ 1 語で本人に届く」の確認を、上流で同じ索引を持つ別 DB のレコードについては「複数該当で止まり、作品を添えた名前で本人に届く」ことの確認に変えた。src は変更なし。
- テスト: 課金 API キーを空にして `python -m pytest tests -q` → 修正前 1 failed / 202 passed、修正後 203 passed。テストファイル 1 本ずつのスクリプト実行（デプロイと同じ形）も全件通過。VisionReview は requirements.txt の固定 SHA (f897a76) をローカル clone からインストールして実行（archive の URL は 403 で取得できなかったため）。

### PR #66 のレビュー対応

- Codex（P2）の指摘: 自然文の入口（`natural_parser.parse_request`）は読み取ったキャラクターを `--badge <作品コード付きバッジ>`（合同は `--subjects[].id`）に戻すため、バッジが重なる FLI-D79 / D80 のレコードは名前で正しく読み取っても実行時に複数該当で止まる。妥当と判断。
- 実施した変更: `natural_parser._selector()` を追加。バッジで本人に届かないレコードは作品を添えた名前で指す（単体は `--name` と `--work`、合同は `--subjects` の `id` に名前を入れ `--work` を添える。別々の作品の該当レコードを合同にするとエラー）。`tests/test_dataset_gate.py` に自然文→引数→再解決の往復確認（単体・合同）を追加。`src/README.md` の合同の節に説明を追記。
- テスト: `python -m pytest tests -q` → 203 passed。テストファイル 1 本ずつのスクリプト実行も全件通過。
