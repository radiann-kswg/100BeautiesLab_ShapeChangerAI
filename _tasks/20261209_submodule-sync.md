# サブモジュール同期ログ (20261209)

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| _creations-ai | origin/master | 378f7f5 | 378f7f5 | NO-CHANGE |
| VRCShader_ShapeChange | origin/main | 6598a3d | bb37ddf | UPDATED |

## 取り込み範囲

### VRCShader_ShapeChange (6598a3d..bb37ddf)

```
bb37ddf ShapeChange Shader 1.3.3を配布する
7b5ec0e Worldの立体ごとに模様を面の座標に合わせる
3728667 ShapeChange Shader 1.3.2を配布する
b6116e3 Worldの前後撮影を通常カメラ描画に切り替える
26fdfde ShapeChange Shader 1.3.1を配布する
43f93a6 Worldの取得座標を揃え頭と胴体の色を分離する
f447c55 ShapeChange Shader 1.3.0を配布する
d29b5c9 Worldの全モードを彩色し頭と四肢をボーンへ追従させる
858b5f7 World版の真球を閉じた球面で描画する
6327c21 World向けに着用アバターのカラー再描画を追加する
fc887e6 単独のアバターの装飾を固定範囲で切り取らない
d0f66d6 WorldサンプルのUdonプログラムを初回導入時に生成する
3acd7bd ミラーのProjector描画と形状別の法線調整を修正
19fbda7 AvatarのExpressions Menuに形状変化トグルを追加
38a433b Worlds向けのカメラ不要な形状変化サンプルを追加
```

 37 files changed, 1988 insertions(+), 13 deletions(-)

ネストのサブモジュールなし。

## 最適化メモ

- 差分把握: 配布パッケージ 1.0.1 → 1.3.3。追加は World 向けのサンプル（`Samples~/World Avatar Projector/`、`package.json` の `samples`）と `Worlds/` 配下のシェーダー・cginc、Avatar の Expressions Menu に形状変化トグルを足すエディタ拡張（`Editor/ShapeChangeAvatarExpressions.cs`）、`Editor/ShapeChangeAnimations.cs`・`Editor/ShapeChangeSetup.cs` の修正、README・CHANGELOG。
- 影響判定: 本リポジトリが読むのは `src/shape/vrc_source.py` のルート直下の `ShapeChange.hlsl` と `ShapeChangeProperties.lilblock` の 2 ファイルだけで、どちらも今回の範囲で変更なし（`git diff --stat` に出ない）。形状寸法・プロパティ既定値・定数の読み取り、API・参照パスへの影響なし。docs にパッケージの版数や World サンプルへの言及は無く、追従の必要なし。
- 実施した変更: なし（最適化不要）。
- テスト: 課金 API キーを空にして `python -m pytest tests -q` → 224 passed。デプロイのワークフローと同じ 1 ファイルずつのスクリプト実行（`OUTPUT_SINK=local`、18 ファイル）も全件成功。VisionReview は requirements.txt の固定 SHA (f897a76) をローカル clone からインストール（archive の URL は 403）。
