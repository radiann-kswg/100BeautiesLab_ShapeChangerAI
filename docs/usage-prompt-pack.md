# usage-prompt-pack.md — 確定済みの構図から生成する（prompt-pack）

定額のチャット（Gemini アプリの Pro 枠など）で試して決まった構図を、パイプラインへ渡すための受け渡し形式です（GeneratorsAI #112 のハイブリッド運用）。形式は GeneratorsAI の prompt-pack v1 と同じで、形状変化に要る指定だけを `sc:` 節に足します。GeneratorsAI は `sc:` 節を読まずに飛ばすので、同じファイルを両方で使えます。

- **試行と方向決めは定額のチャットで行う。** 場面・構図・言い回しを何度も試すのはチャット側で、API は使いません。
- **確定した構図だけを API で生成する。** 確定済みなので、Stage 3 のラフを減らして節約できます（`run.rough_count`）。
- **チャットで作った画像はパイプラインに入れない。** pack に書くのは文字の指定だけです。キャラクターの見た目と形状の寸法は、これまでどおり創作 DB とシェーダーから組み立てます。

## 1. 流れ

1. チャットで構図を試す。チャットに渡す画像は、写っている全員が `ai_training.allowed` のキャラクターの公開画像だけ。
2. 気に入った構図を先輩が選ぶ。エージェントが、その場面・構図・効いた言い回しと形状を pack に起こす。
3. pack は GeneratorsAI と同じく `_ideas/approved/YYYYMMDD_<番号>-<場面>.yaml` の名前で置く。
4. `--dry-run` で内容とラフの枚数を確かめ、先輩の承認を得てから本実行する。

## 2. 形式（`schema: prompt-pack/v1`）

```yaml
schema: prompt-pack/v1
approved_by: radiann          # 確定した人（必須）。確定していない案は渡さない
tested_in: gemini-app         # 試した場所（任意）
target:
  num: 25                     # バッジか番号（NTS-25 のような作品コード付きも可）。v1 は単体生成だけ
  form: humanoid              # 変形前の形態（任意。corefolder / humanoid）
scene: "図書館で本を読んでいる"   # 必須
composition: "斜め前から"       # 構図の言い回し（任意。200 字まで）
style: ""                     # 任意（300 字まで）
background: ""                # 任意（200 字まで）
prompt_additions: |           # チャットで効いた言い回し（任意）
  午後のやわらかい自然光
avoid: ["文字", "背景の人物"]   # 描かないもの（任意）
sc:                           # SC では必須
  mode: 4                     # 形状番号（--list-modes。0 立方体・4 真球 など）。object とどちらか一方
  object: ""                  # 物品化の変形先の名前（例: ソファ）
  placement: showcase         # showcase（形を見せる。既定）/ scene（場面に溶け込ませる）
  # face: none                # 物品化で顔を残すか（keep / none）。object のときだけ書ける
  amount: 1.0                 # 変形量（0 より大きく 1 以下。物品化では書かない）
  size: 1.0                   # 形状の大きさ（0.2〜2。物品化では書かない）
  arms: fold                  # keep / fold / hide
  legs: fold                  # keep / fold / hide
  appendages: keep            # keep / integrate
  tail_layout: ""             # 尾の置き方の文（任意）
  expression: ""              # 表情の文（任意）
run:
  rough_count: 3              # Stage 3 のラフの枚数（1〜5。省略すると既定の 3）
notes: "Gemini 試行 2026-12-12 の 1 枚目"
```

- **DB の特徴（耳・尻尾の本数・髪色・瞳色・番号）は書かない。** パイプラインが DB から足します。
- `background`・`prompt_additions`・`avoid` は、場面の文の後ろに「背景: …」「補足: …」「描かないもの: …」として足します。合わせて 600 字までです（MCP の `scene` と同じ上限）。
- SC の `--composition` は showcase / scene の 2 択なので、pack の `composition`（構図の言い回し）は追加の作画指定（`--extra`）に「構図: …」として入れます。場面に溶け込ませたいときは `sc.placement: scene` にします。
- 知らない項目があると読み込みで止まります。`target`・`sc`・`run` の中も同じです（`run.rough_counts` のような書き間違いで、ラフが黙って既定に戻らないように）。
- GA と共用する pack でラフ枚数を指定する場合は 2〜5 枚、`style` は 200 字までです。バッジの先頭のゼロは、`"00"` のように引用符で囲んで保持します。

## 3. 実行

```powershell
# 内容とラフの枚数を確かめる（課金なし）
python -m src.pipeline.shape_pipeline --from-pack _ideas/approved/20261212_25-cube.yaml --dry-run

# 承認後に本実行（課金あり）
python -m src.pipeline.shape_pipeline --from-pack _ideas/approved/20261212_25-cube.yaml
```

- `--from-pack` は、pack が管理する引数（`--badge`・`--mode`・`--scene`・`--rough-count` など）と同時に使えません。pack 内で省略した項目には既定値が使われます。`--natural`・`--joint`・`--subjects`・`--iterate-from`・`--quick`・`--images`・`--ref`・`--name` とも併用できません。pack と一緒に使う CLI オプションは正式名で指定してください。
- `--state` / `--costume` / `--cues` / `--part` / `--skip-canva` などは、ふだんどおり一緒に指定できます。
- MCP は `shapechange_generate_character` の `pack` に YAML の本文（4,000 字まで）を渡します。通常の `badge` や `name` による指定も使えます。pack を使う場合は pack が管理する項目の個別指定や、`images`・`quick` との併用がエラーになります。

## 4. 記録

本実行の `run_meta.json` の `prompt_pack` に、pack の出所（ファイルのパスか `inline`）・`approved_by`・`tested_in`・`notes`・`rough_count` が残ります。dry-run の結果にも `rough_count` と `prompt_pack` が出ます。
