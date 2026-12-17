# サブモジュール同期ログ（2026-12-17）

| サブモジュール | 更新前 | 確認・反映後 |
| --- | --- | --- |
| `_creations-ai` | `f4bb110` | `f4bb110`（`origin/master`） |
| `_creations-ai/creations-db` | `d32e9be` | `627c884`（CreationsAI の固定先） |
| `VRCShader_ShapeChange` | `51919a3` | `ed7d0a4`（`origin/main`、Avatar 1.4.1） |

## 影響と検証

- シェーダー側の主な変更は複数形状 Expressions と描画補正。`load_shader_source()` で旧版と新版を比較し、モード 0〜12 の半寸法・プロパティ既定値・定数が一致した。SC の実装追従は不要。
- CreationsAI の manifest とポリシーは同じ固定先の GA と内容が一致。原典 DB は親が固定した版へ fast-forward で一致させた。
- ローカル `.venv` を requirements の VisionReview `3ca40d0` と PyYAML 6.0.5 にそろえた。旧 VisionReview で失敗した房飾りの除外テストは再実行で通過。
- オフラインの `pytest tests` は **239 件通過**。CLI の真球 dry-run も成功。
