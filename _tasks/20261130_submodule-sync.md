# 2026-11-30 サブモジュール同期（ガイドラインの禁止事項）

上流の CreationsAI PR #8（`policy.json` へ `content_policy` を出力）のマージと、その後のデータ同期を取り込んだ。PR #37（`feature/content-policy`）の対応を、実データで有効にするための同期。

## 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | f14a6fb | 44a5cbd | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 70c4159 | 1e96741 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 6598a3d | 6598a3d | 変更なし |

## 取り込み範囲

```
44a5cbd chore: sync ai-dataset (creations-db@1e967419) — ai_training allowed: 187 [skip ci]
7142ff1 chore: sync ai-dataset (creations-db@58a6edfb) — ai_training allowed: 187 [skip ci]
fbb0271 chore: sync ai-dataset (creations-db@83095b03) — ai_training allowed: 187 [skip ci]
bbed6bc Merge pull request #8 from radiann-kswg/claude/goofy-mendeleev-fe07c5
d5d10db fix(policy): 解釈できない段階・AI_Content で内容ポリシーのビルドを止める
4079eb2 chore: sync ai-dataset (creations-db@83095b03) — ai_training allowed: 187 [skip ci]
83dfff7 feat(policy): 上流の内容ポリシー（違反行為・OK/NG リスト）を policy.json へ出力
```

CreationsDB 側の主な変更は `00e49ea`（ガイドラインの違反行為・OK/NG リストの機械可読化）と `929cd9f`（日英で食い違っていた 2 セルを厳しい側へそろえる）。

## 最適化メモ

- 差分把握: `policy.json` に `content_policy`（違反行為 5 件、10 作品の `prohibited` / `permit_required` / `see_notes`、注釈 12 件）が加わった。形は PR #37 が想定した `buildContentPolicySummary` の出力と同じ。
- 影響判定: manifest を f14a6fb と 44a5cbd でレコード単位に突き合わせ、追加・削除・内容の変更は 0 件。`ai_training` の判定は変わらない。
- 実施した変更: 既存テストの偽の Vision が生成前の判定の問い合わせを受けて落ちるため、判定を確かめる `tests/test_content_policy.py` 以外の 7 ファイルでは、上流に宣言が無い版（`content_policy.load` が `None`）として流すようにした。
- テスト結果: 課金 API キーを空にして `tests/test_*.py` を 1 ファイルずつスクリプト実行 → 16 ファイル 184 件すべて成功。
- ドライラン（生成なし・課金なし）: 57 で、ナンバーテールズ列の制限 9 件（禁止 5・要許可 3・注釈 1）がプロンプトと一覧に出る。`--permit 特殊な恋愛に関わる表現` で外れ、`--permit 性器・精液に関わる表現`（禁止）はエラーで止まる。実際の LLM による生成前の判定と、実生成は未検証。
