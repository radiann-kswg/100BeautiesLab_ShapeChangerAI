# サブモジュール同期ログ（2026-12-20）

| サブモジュール | 更新前 | 確認・反映後 |
| --- | --- | --- |
| `_creations-ai` | `f4bb110` | `c20f142`（`origin/master`） |
| `_creations-ai/creations-db` | `627c884` | `fb0566d`（CreationsAI の固定先） |
| `VRCShader_ShapeChange` | `ed7d0a4` | `ed7d0a4`（`origin/main`、Avatar 1.4.1 のまま） |

## 影響と検証

- gitlink の更新は User のローカルコミット `6497a52`（Update _creations-ai）。作業コピーの入れ子 `creations-db` が旧版のままだったので `git submodule update --init --recursive` で固定先にそろえた。
- CreationsAI の差分は `ai-dataset/` の再生成のみで、GA と同じ内容（AI 利用許可 206 件のまま）。シェーダーは更新なし。SC 本体の追従は不要と判断。
- ローカル `.venv` に pytest が無かったので入れ直した（移動後に作り直した環境と思われる）。
- オフラインの `pytest tests` は **239 件通過**。`python -m src.pipeline.shape_pipeline --joint 58:0,42:0 --form corefolder --dry-run` もプロンプトの組み立てまで完走（API 呼び出しなし）。

## 最適化メモ（同日2回目）

- `develop` の `3bf12b2` から `_creations-ai` を `c20f142` → `64b13e6`、その固定先の CreationsDB を `fb0566d1` → `b9100fb1` へ早送りした。シェーダーは `ed7d0a4`（1.4.1）のまま。
- 進捗辞書の展開は上流側で完了しており、本体で使う作品カタログの読み取りに変更は不要。データセット検証は成功し、学習許可206件、原本の AIHints 131件、派生4件を維持した。
- 初回は全239件中2件でサブモジュールの版が記録されなかった。Windows でテストが環境変数を復元すると、Git の空文字の設定値が子プロセスで欠けることを再現した。`src/utils/paths.py` から環境を明示して渡し、復元前後に両方のコミット番号が一致することを確認した。
- 修正後のオフライン全テストは239件成功。合同の `--joint 58:0,42:0 --form corefolder --dry-run` は参照画像・プロンプトを含む出力が更新前と一致した。実生成・本番反映は対象外。
