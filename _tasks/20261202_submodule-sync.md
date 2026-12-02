# 2026-12-02 サブモジュール同期

Issue #39 の対応と同じ作業で実施。`develop` 上。

## 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 86da2d0 | 99769db | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 8bc18c4 | 302a481 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

`_creations-ai`（86da2d0..99769db）:

```
99769db chore: sync ai-dataset (creations-db@302a481c) — ai_training allowed: 187 [skip ci]
f1b61ca chore: sync ai-dataset (creations-db@958f1368) — ai_training allowed: 187 [skip ci]
084dbe2 chore: sync ai-dataset (creations-db@be15320a) — ai_training allowed: 187 [skip ci]
```

変更は `ai-dataset/`（manifest.jsonl・policy.json・works/*.json）と `creations-db` のリンクだけ（18 files, +139 -139）。

ネスト `_creations-ai/creations-db`（8bc18c4..302a481）: ナンバーテールズの台詞推敲・代名詞の調整（roleplay-prompt と JSON）、Cloudflare D1 投入のリトライ、story-era テストの整理、文書のアンカー修正（70 files, +670 -510）。

## 最適化メモ

- manifest のレコード数（1567）、レコードのキー、`ai_training.allowed` の件数は前後で同じ。変わったのは台詞・代名詞などの本文と `_generated_at`。
- スキーマ・`policy.json` の構造・参照パスに変化なし。→ **機能適応は不要**。
- テスト: `tests/test_*.py` を 1 ファイルずつ実行し全件成功。`test_mcp_auth.py` の `test_unknown_tokens_do_not_keep_reading_the_store` は 5 回中 1 回落ちる揺らぎがあり、変更前のツリーでも同様（今回の差分とは無関係）。
