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
