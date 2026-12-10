# サブモジュール同期ログ (20261211)

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
| --- | --- | --- | --- | --- |
| `_creations-ai` | `origin/master` | `fcfa85e` | `fcfa85e` | NO-CHANGE |
| `VRCShader_ShapeChange` | `origin/main` | `bb37ddf` | `51919a3` | UPDATED |

## 取り込み範囲

`git -C VRCShader_ShapeChange log --oneline bb37ddf..51919a3`:

```
51919a3 Avatar と Worlds の初回導入を図解する
df4ebe7 ShapeChange Worlds 0.2.0 と独立した配布手順を追加する
6879b9f 対応アバターのワールド登録信号を追加する
1cd5feb 対応アバターをワールド Contact で変形できるようにする
a9c72ab アバターの16形状に移動アニメーションを追加する
c07b3d4 平面系の法線ブレンドと接線を補正する
```

`git diff --stat`（要約）: 72 files changed, 5170 insertions(+), 119 deletions(-)。主な内訳は `Worlds~/`（新規の Worlds パッケージ）、`Samples~/World Avatar Contact/`、`Editor/ShapeChangeLocomotion.cs` ほか Editor 拡張、`Documentation~/`、`README.md`。本リポジトリが読む 2 ファイルは次のとおり。

```
 ShapeChange.hlsl               | 210 ++++++++++++++++++++++++++++++++++++++++-
 ShapeChangeProperties.lilblock |   4 +
```

入れ子のサブモジュールは無い。

## 最適化メモ

- 差分把握: 本リポジトリが実行時に読むのは `src/shape/vrc_source.py` の `ShapeChange.hlsl`（`SCHalfSize()` ほか）と `ShapeChangeProperties.lilblock`（既定値）だけ。前者は移動アニメーション（ピボット・傾き）の処理追加、後者は `_SCLocoPhase` / `_SCLocoWeight` / `_SCLocoTravelX` / `_SCLocoTravelZ`（既定値 0、非表示）の追加。
- 影響判定: 旧版（`bb37ddf`）と新版を `load_shader_source()` で読み比べ、モード 0〜12 の半寸法と定数は完全一致。プロパティは上記 4 件の追加のみで、既存プロパティの既定値に変化なし。Worlds・Samples・Editor 側の追加は本リポジトリから参照していない。
- 実施した変更: 最適化不要（スキーマ・フィールド名・参照パス・寸法に影響なし）。gitlink の更新と本ログのみ。
- テスト結果: 課金 API キーを空にして `python -m pytest tests -q` で全 230 件通過。デプロイと同じ 1 ファイルずつのスクリプト実行（`OUTPUT_SINK=local`）も全ファイル通過。VisionReview は requirements の固定（`3ca40d0`）をローカルに導入して実行。画像生成・Vision の実呼び出しは 0 回。
