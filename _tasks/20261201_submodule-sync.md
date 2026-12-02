# 2026-12-01 サブモジュール同期

日次ルーチンによる同期。`develop` 上で実施。

## 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 44a5cbd | 86da2d0 | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 1e96741 | 8bc18c4 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

`_creations-ai`（44a5cbd..86da2d0）:

```
86da2d0 Merge pull request #10 from radiann-kswg/claude/ecstatic-dirac-f8b234
b4a58a3 docs: AGENTS.md のディレクトリ構成を SOUL.md と .codex/config.toml に合わせる
4f5db0f docs: ロールプレイの正典を SOUL.md に一本化し、アダプタの声カードを外す
9c96d6f Merge pull request #9 from radiann-kswg/claude/nostalgic-hopper-0438e5
a1e1b5c docs(agents): Codex の 32 KiB 上限を超える AGENTS.md の読み直し手順を追加
efb118d chore: sync ai-dataset (creations-db@8bc18c44) — ai_training allowed: 187 [skip ci]
```

```
 .codex/config.toml                                 |  8 +++++
 .github/copilot-instructions.md                    | 32 +++--------------
 .github/instructions/roleplay.instructions.md      |  2 +-
 AGENTS.md                                          | 28 ++++++++-------
 CLAUDE.md                                          | 33 +++--------------
 README.md                                          |  3 +-
 ai-dataset/build-info.json                         |  4 +--
 ai-dataset/image-index.json                        |  2 +-
 ai-dataset/index.json                              |  4 +--
 ai-dataset/manifest-training.jsonl                 |  2 +-
 ai-dataset/manifest.jsonl                          |  2 +-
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
 docs/agents/roleplay-prompt.md                     | 41 ----------------------
 25 files changed, 55 insertions(+), 132 deletions(-)
```

ネスト `_creations-ai/creations-db`（1e96741..8bc18c4）:

```
8bc18c44 Merge remote-tracking branch 'origin/develop' into addon-ai-tag
56007c2c docs(agents): Codex でも正典を末尾まで読めるよう AGENTS.md の SSOT を整備
 .github/copilot-instructions.md                    | 47 +++++++++-----
 AGENTS.md                                          | 47 +++++++++-----
 CHANGELOG.md                                       |  7 +++
 CLAUDE.md                                          | 15 ++---
 _work_in_progress/2026-07-25_remaining-task.md     | 15 ++---
 .../2026-11-30_progress_claude-codex-handoff.md    | 71 ++++++++++++++++++++++
 docs/implementation-playbook.md                    |  7 ++-
 7 files changed, 156 insertions(+), 53 deletions(-)
```

## 最適化メモ

- 差分把握: CreationsAI 側はエージェント設定書（`AGENTS.md` / `CLAUDE.md` / `.github/copilot-instructions.md` / `.codex/config.toml` / `README.md`）の整理と `docs/agents/roleplay-prompt.md` の削除、ai-dataset の再生成（`generated_at` と `submodule_commit` のみ変化、`ai_training allowed: 187` で据え置き）。CreationsDB 側は `AGENTS.md` ほかエージェント向け文書と作業ログのみ。
- 影響判定: スキーマ・フィールド名・`manifest-training.jsonl` のレコード・`policy.json` の内容・API・参照パスに変化なし。削除された `docs/agents/roleplay-prompt.md` を本体から参照している箇所もない（grep で確認）。→ **最適化不要**。
- テスト: 課金 API キーを空にして `python -m pytest tests -q` → 188 passed。デプロイのワークフローと同じ 1 ファイルずつのスクリプト実行も全件成功。
