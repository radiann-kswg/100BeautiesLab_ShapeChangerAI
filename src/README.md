# src — 形状変化イラスト生成パイプライン

創作キャラクターのデータと形状変化シェーダーの寸法からプロンプトを組み立て、ラフの生成・検査・修正・清書までを行う。作業ルールは [AGENTS.md](../AGENTS.md) が正本。合意した要件と保留事項は [docs/requirements-5stage-connector.md](../docs/requirements-5stage-connector.md)。

## 入力

| 入力 | 読む場所 | 使う内容 |
| --- | --- | --- |
| キャラクター | `_creations-ai/ai-dataset/manifest.jsonl` | 名前・身長・外見の特徴・尾の構造・配色・AI 利用可否・公式画像のパス |
| 参照画像 | `_creations-ai/creations-db/data/` | 対象キャラクター本人の公式イラスト・設定画・尾の部位図（背面から見た図。添付ラベルにそう書く）・デザイン表（最大 4 枚）。ほかのキャラクターも一緒に写るイラスト（2 件以上のレコードが参照する絵）は、本人だけの画像があれば使わない |
| 形状の寸法 | `VRCShader_ShapeChange/`（公開用のシェーダーパッケージ）の `ShapeChange.hlsl` と `ShapeChangeProperties.lilblock` | 16 形状の完成寸法（変形前の身長を 1 とした比）、厚み、顔の比率、四肢と付属物の既定 |
| 形状の記述 | [`shape/mode_descriptions.json`](shape/mode_descriptions.json) | 輪郭・顔の位置・面と衣装の割り当て・途中の姿（2D 作画向けの言葉） |
| 内容面の制限 | `_creations-ai/ai-dataset/policy.json` の `content_policy` | 原著作者のガイドラインの違反行為と、作品ごとの禁止・要許可・注釈で条件が決まる項目（下の「ガイドラインの禁止事項」） |

寸法はこのリポジトリへ写さず、実行のたびにシェーダーから読む。シェーダーの記述が変わって読めなくなった場合は、古い値で続けずエラーで止まる。読むのはこの 2 ファイルだけ。

外見の要約は、CreationsDB の構造再同期で更新される `ai_hints.forms.<形態>.ai_tags` を優先する。タグがない場合だけ `silhouette_notes.body_description`・`attached_items` と `outfit_features` を使う。手書きの旧説明を新しいタグへ混ぜない。`negative_visuals` は `negative_keywords` とともに生成時に避ける要素へ渡すが、正のタグと同じ項目（前後の空白・大小文字は無視）は除外する。`AppearanceDetail.Laterality` の左右はキャラクター本人の身体が基準で、DB に左右の記述がある子と、Stage 2 の観察に片側だけの特徴（「右耳の先端が高い」など）が出た子のプロンプトに `[左右の基準]`（正面図では本人の右が画面の左。鏡写しにしない）を足す。配色の `Note_EN` / `Note_JP`（色を使う部位や条件の注記）もプロンプト・観察・検査に残す。

共通・形態別の AIHints から要約へ取り込むリストでは、`TODO:` で始まる未記入項目（先頭の空白・大小文字は無視）を除外する。原典や manifest の内容は変更しない。

`AppearanceDetail` の属性は、辞書コード（`vdict_EarShapeType` など）を末尾の語で、個体差の補足（`about_EN` / `about_JP`）を括弧で、本数（`value_Num`）を `count: 1` の形で要約へ入れる。項目の `Note_EN` / `Note_JP`（通常制服などの適用範囲）も残す。`TailsUnit` を持たない作品では、尾の項目に書かれた本数を Stage 4 の本数の照合に使う。

`Formation` が `humanoid` / `corefolder` 以外の項目は、作品内の状態（豹変系女子の `beforeChange` / `afterChanged`、獣爾騎兵の `normal` / `beasted`）として扱う。`beforeChange` と `normal` は通常の項目として描く。それ以外の状態の項目は「別状態だけの特徴。今回の絵には描かない」と付けて要約に残す。公式設定画には両方の状態が描かれているため、項目を捨てると観察と検査が通常の姿の特徴と取り違える。`--state` に状態の名前を渡すと、その状態の項目を通常の項目として描き、既定の状態の項目に「別状態だけの特徴」を付ける（下の「状態と衣装の指定」）。

`AppearanceDetail` の `Costume`（衣装）が `usual` 以外の項目は、manifest を読む時点で落とす。AIHints に写された同じ項目の文面も落とす。描くのは通常衣装だけで、別衣装（NumberTales 35 の `miko`、60 の `otaku` など）の特徴を混ぜない。`Costume` を持たない項目は、どの衣装でも描く特徴として残す。`--costume` に衣装の名前を渡すと、その衣装の項目を残し、通常衣装の項目と文面を落とす。

権利上 AI に渡さない画像（`_AI_EXCLUDED_IMAGE_STEMS`）は、同じ時点でレコードの画像一覧から外す。いまの対象は、NumberTales 61 のアイドル衣装（衣装デザインが第三者によるもの）を描いた 3 枚。上流で衣装・画像の単位の指定ができるようになるまでの、このリポジトリ側の除外。

作品メタの共通色（獣爾騎兵の制服共通色 `$EnumDef_CommonColor`）は manifest に無く、どのキャラクターが使うかの記録も無いため、配色へ足さない。別作品のレコードからの外見の継承（豹変系女子の N が NumberTales の 0 を参照する設定）も manifest に展開されないため、要約には入らない。

## ガイドラインの禁止事項

CreationsAI の `policy.json` に `content_policy`（原著作者の二次創作ガイドラインの「違反行為」と「OK/NG リスト」の機械可読版）があれば、キャラクターの作品について次の 4 か所で使う。線引きは上流の宣言をそのまま使い、このリポジトリでは持たない。`content_policy` が無い版では何もしない（`ai_training` の判定とは別）。

| 使う場所 | 内容 |
| --- | --- |
| 生成前の判定 | 依頼の文面（形状・物・状態・衣装・場面・追加の指定・表情・改稿の変更点・入力画像の説明）が制限に当たるかを、生成の前に LLM へ 1 回判定させる。当たれば生成せずに終了コード 2（コネクタはジョブの失敗）で止め、実行フォルダーも作らない。判定できなかったときも、許可として扱わずに止める。入力画像そのもの（加筆の起点・赤入れ・参考）はここでは見ず、生成後の画像の検査で確かめる（範囲は `content_screening.scope`） |
| プロンプト | `[表現の約束]` に、全作品共通の違反行為と、その作品で描かない表現の一覧、上流の説明と条件の注釈を足す |
| 検査 | Stage 4・5 の検査で、描かない表現に当たる描写を `禁止事項: 〜` として指摘させる。`--quick` でも、出力の前に各画像の禁止事項だけを 1 回検査する（画像ごとに課金が 1 回分増える） |
| 出力の判断 | 画像ごとの内容判定（下の表）で、外へ出す画像を決める |
| 記録 | `run_meta.json` の `subjects[].content_restrictions`、`content_screening`、`content_review`（画像ごとの判定）、`withheld`（出力しなかった画像と理由）、`vision_retries`（Vision に断られて聞き直した目的と理由） |

上流の説明（項目の `detail_ja`・違反行為の説明）と条件の注釈（`notes` の `kind: condition`。注釈から参照される注釈も含む）は、生成前の判定・プロンプト・画像の検査に同じ文面で入れる。形状変化・物品化（箱や球、道具になる姿）は項目「状態変化／形状変化」で判断し、体の一部を伸縮させるなどの「変形」と区別する。その境界も上流の項目の説明をそのまま使う。上流の作品一覧（`by_work`）に無い作品は `other_works`（「その他」の列）に従う。

画像ごとの内容判定（`content_review`）は次の 4 つ。禁止事項の指摘は、形状・配色などの品質の指摘（`issues`）とは別に数える。

| 判定 | 意味 | 外へ出すか |
| --- | --- | --- |
| `clear` | ガイドラインの検査を付けた検査が終わり、禁止事項の指摘が無い | 出す |
| `violation` | 検査が `禁止事項: 〜` を挙げた | 出さない |
| `unchecked` | 検査が終わっていない（API の失敗・拒否・回答の形の崩れ） | 出さない |
| `no_policy` | 上流に `content_policy` の宣言が無い版。照らす条件が無いので従来どおり出す（判定済みとは扱わない。実行時に警告を出す） | 出す |

- Stage 4: 最後の検査（直した絵は再検査）で禁止事項が残ったラフと、内容を検査できなかったラフは、清書の基準から外す（`stages.stage4[].content_blocked`）。内容検査を通ったラフがなければ `status: failed` で止める。
- Stage 5: 清書のやり直しは、禁止事項を項目（指摘の文面）ごとに数え、どれか 1 つでも増えたら採用しない（装飾の指摘が禁止事項に入れ替わったやり直しも、禁止事項 A が B に入れ替わったやり直しも、形が良くなっても採用しない）。候補の指摘の件数は `stages.stage5.retries[].counts` に残る。部分修正（取り違え・左右）とラフの修正の指示にも、通常の作画と同じガイドラインの段落を入れる。`violation`・`unchecked` の清書は Canva へ送らず、完成画像（`finals`・`results`）から外して `withheld` に回す。Tripo の確認にも渡さない。外した分は `errors` に出て、`status` は `partial`（完成画像が 1 枚も残らなければ `failed`）。採用しなかったやり直しの判定も `content_review` に残す。
- 合同の `--quick` は、作品・人物ごとの制限と許可を、識別の手がかり付きで検査する。描写の対象を識別できず判定できない場合は `unchecked` になる。
- Canva の書き出しは、元の清書の判定を引き継ぐ（`content_review` の `source` に元の清書）。
- コネクタは、完成画像のうち判定が `clear`・`no_policy` の画像だけを `OUTPUT_SINK` へ届け、GCS の実行の記録（`store_run`）にも完成画像として残すのはその画像だけ。Stage 3 のラフは内容の検査前なのでリンクを作らない。Stage 4 は内容の検査を通ったラフだけをリンクにする（`shapechange_get_run_logs` も同じ）。

項目の扱いは、禁止（`prohibited`）は常に描かない。許可が必要（`permit_required`）と、段階の記載が無く注釈で条件が決まる項目（`see_notes`）は、既定では禁止と同じに扱う。原著作者の許可を得た項目だけ、`--permit 項目名`（日本語か英語の項目名。繰り返して指定。コネクタは `permits`）で外す。許可を得た作品・キャラクターに限るときは `--permit 対象:項目名` と書く。対象は作品コード（`NTS`）、作品キー（`#Works_NumberTales`）、`作品コード-バッジ`（`NTS-78`。そのキャラクターだけ）。複数のレコードを指すバッジは、人物ごとの許可には使えない。対象の無い許可は、その項目が要許可の作品が 1 つなら従来どおりその作品の全員に効く。そのときは `作品コード:項目名` に書き直して `argv` に記録するので、改稿で引き継いでも、ポリシーの更新をまたいで別の作品へ移らない。作品をまたぐ合同で 2 つ以上の作品が要許可にしている項目は、どの作品の許可かが分からないので、対象を付けないとエラーになる。禁止の項目、その作品に無い項目、描く作品・キャラクターに無い対象を指定してもエラーになる。外した項目は `content_screening.permitted` に残る。作品ごとの一覧は `--dry-run`（コネクタは `dry_run` の `subjects[].content_restrictions`）に出る。

判定に使ったポリシーの版（配布データの生成日時、上流 DB のコミット、ガイドラインの更新日）は `content_screening.policy` と `content_review[].policy` に、当たった作品と項目は `content_review[].works`・`items` に残る。生成前の判定で止めた実行は実行フォルダーを作らないので、判定の記録（`status`・当たった項目・作品・版・聞き直しの回数。依頼の文面は残さない）を標準エラーの `[INFO] 生成前の内容判定:` と、コネクタのジョブの `result.content_screening` に残す。

「思想／政治／宗教への関与」は、特定の立場や信仰の宣伝・勧誘・強制など、描写に含まれる過剰な関与で判定する。趣味や娯楽としてのタロット占いは通常の創作場面として扱う。この判断基準を生成前の判定、描画指示、画像検査で共有する。

```sh
# 運命線狐の記録の衣装変更は「許可が必要」。原著作者の許可を得ていれば項目名で外す
python -m src.pipeline.shape_pipeline --badge <バッジ> --work DestinyFoxRecords --mode 4 --costume "浴衣" --permit "衣装／髪型などの変更" --dry-run
```

## 5 段階

| Stage | すること | 使うサービス |
| --- | --- | --- |
| 1 | キャラクターと形状の仕様からプロンプトを組む（同じ入力なら同じプロンプト） | なし |
| 2 | 公式設定画を観察して、見えている特徴を言葉にする。失敗時は続行／中止を確認し、無回答は中止 | OpenAI（`SHAPECHANGE_VISION_MODEL`） |
| 3 | ラフを生成する（単体 3 枚、合同は 1 体あたり 2 枚） | 画像モデル（既定は GPT Image。`mixed` では 1 体あたり 1 枚を Gemini、残りを GPT Image） |
| 4 | ラフを検査する。形状の指摘が 3 件以上なら作り直し、それ未満はラフを起点に修正する | OpenAI（`SHAPECHANGE_VISION_MODEL`）+ 画像モデル（`mixed` では作り直しも部分修正も GPT Image） |
| 5 | 検査を通ったラフを Stage 4 の並びで選び、作風を公式画像と比べて採点する（VisionReview の `beauty_review.style`。候補をまとめて 1 回。点は人物の描き方だけ）。3 点以上のラフは色付きで描き込みも渡し（3 点ちょうどは線と塗りを公式画像に合わせるよう念を押す）、2 点以下のラフは白黒にして形と構図だけを渡す。採点できなければ色付きで渡す。採点は `run_meta.json` の `stages.style_gate` に残す。公式画像の線と塗りで完成画像を清書し、Canva の連携があれば仕上げて書き出す。清書では、顔・耳・前髪・番号・収納した手足の模様をラフと同じ形の面に保たせる（場面に合わせて部位を別の面へ移したり、収納した手足を立体に戻したりさせない）。合同ではさらに、各キャラクターをラフの左右の向きのまま描かせる。合同では、完成画像で識別記号（番号・ラベル・タグなど）が持ち主以外に描かれていないかと、各キャラクターの検査を通ったラフを基準に、ほかのキャラクターの色が混ざっていないか（「配色: 〜」）を見て、指摘を `run_meta.json` の `stages.stage5.mixing`（コネクタの結果では `mixing`）に残す。清書した完成画像はラフと同じ観点で検査し、指摘を `stages.stage5.inspection`（コネクタの結果では `final_inspection`。合同はキャラクターごと）に残す。合同では 1 体ずつ検査し、別の呼び出しで設定を渡さず、画像に見える尾の先端・体数・番号を数える。採用した清書の `tail_counts` に個体の画像内の位置と見える先端数を残す。数えられなかった画像と理由は `tail_count_unverified` に記録する。両方を `run_meta.json` の `stages.stage5` にも残す。形状の指摘（「絵の描かれた板」・腕や脚の扱いなど）、赤入れの未反映・印の残り、尾の配置の指定違い、番号（重複・設定で隠れている番号）、ガイドラインの禁止事項が出た清書は描き直し、残る左右反転は部分修正し、人物ごとに形状・手足・番号・配色・禁止事項などの指摘が増えず、対象の総数が減ったときにやり直しを採用する（経過は `stages.stage5.retries`、コネクタの結果では `final_retries`）。合同の識別要素の取り違えは、誤って描かれた側と本来の持ち主を特定できれば、まず清書を起点に指摘部位だけを部分修正する。ほかに描き直しが必要な指摘が残れば、採用中の清書を基準に描き直しを判定する。物品化では番号をその物の正面から見た本人の側に置き、公式の相対的な大きさを維持する。着用物は明示された部位指定を優先し、面に沿う模様として描く。ほかの指摘は記録し、やり直し時の補足に使う。指摘が残った完成画像は、`status: ok_with_issues` で返し、指摘を `issues` と `message` に出す。禁止事項が残った清書と内容を検査できなかった清書は完成画像にしない（上の「ガイドラインの禁止事項」） | 画像モデル（`mixed` では Gemini。描き直しと部分修正も同じ）+ Canva（検査は OpenAI） |

Stage 4 と Stage 5 の検査では、尾の先端・体数・絵の中の数字を「設定を知らせない別の呼び出し」で位置つきで挙げさせ、設定との照合をコードで行う。尾は、髪の房・リボン・物の房飾りと分けて数えさせる。同じ数字が 2 か所以上にあれば「番号: 〜」として指摘する（場面に溶け込む構図では、場面の物の数字があるので数えない）。数え方には 1〜2 本の誤差がある。内容検査を通った完成画像で、数え上げだけが失敗したときは、造形上の「未確認: 〜」の指摘を残して `ok_with_issues` で返す。検査や数え上げに失敗した清書は、その失敗をきっかけにやり直さない。やり直しの絵で失敗したときは最初の清書を残す（検査できなかった分だけ指摘が少なく見えるため）。

合同の取り違えの部分修正（`method: mixing_edit`）は清書1枚につき1回まで。全員の再検査で指摘の総数が減り、人物別・項目別の指摘が増えないことを確かめたうえで、誤って写った要素だけが消え、持ち主の要素・ほかの部位・構図が保たれた候補を採用する。比較結果は `mixing_edit_check` に残す。後続の描き直しや左右修正でも、持ち主の要素が残り、解消した取り違えが再発しないことを確認する（`mixing_preservation_check`）。

合同清書で個別検査を完了できなかった場合、完成画像の `issues` に「キャラクター名: 未確認」を記録する。取り違え検査を完了できなかった場合も「未確認」とし、該当する完成画像を含む実行には `ok_with_issues` を返す。各検査のエラー詳細は `stages.stage5.inspection` と `stages.stage5.mixing` に残る。最初の清書で確認できた形状の指摘は、一部のキャラクターが未確認でもやり直しに使う。やり直した画像を採用するのは、全員の個別検査と取り違え検査が完了し、上記の条件を満たしたときだけ。最初の清書にも、実際に選んだ各ラフの再検査に残った指摘（未修正なら最初の検査結果）を参照番号付きで渡す。

## 形態の指定

ナンバーテールズのように、ひとりのキャラクターが複数の形態（ヒューマノイド姿 `humanoid`／コアフォルダ姿 `corefolder`）を持つ作品では、変形前の形態を選べる。GeneratorsAI の `form`・`forms` と同じ扱い。省くと `humanoid`。

| 指定の場所 | CLI | コネクタ |
| --- | --- | --- |
| 単体 | `--form corefolder` | `shapechange_generate_character` の `form` |
| 合同の全員 | `--form corefolder`（全員の既定） | `shapechange_generate_joint` の `form` |
| 合同の 1 体ずつ | `--subjects` の項目の `form`（全員の既定より優先） | `subjects[].form` |
| 自然文 | 「コアフォルダ姿の 42」「2 人ともコアフォルダ姿で」を 1 体ずつ読み取る | `shapechange_generate_from_natural` |
| 改稿 | — | `shapechange_iterate` の `form`（合同は `subjects[].form` に `index` を添える） |

```sh
python -m src.pipeline.shape_pipeline --subjects '[{"id": "58", "mode": 0, "form": "corefolder"}, {"id": "42", "mode": 0, "form": "corefolder"}]' --dry-run
python -m src.pipeline.shape_pipeline --joint 58:0,42:0 --form corefolder --dry-run
```

- 形態を選ぶと、外見の要約（`ai_hints.forms.<形態>`）・公式の参照画像・観察と検査が、その形態のものになる。
- 合同の全員の既定（`--form`）は、選べる形態を持つ子にだけ当てる。豹変前後などの状態だけで姿が決まる子に個別の `humanoid` を渡すと、その子の通常の姿（指定があれば `state` の姿）を使う。個別に `corefolder` を指定して対応する形態がなければエラーを返す。自然文で読み取った形態は、該当する形態を持つ子に当てる。
- 選べる形態は、コネクタの `shapechange_list_characters`（`forms`）と `dry_run`（`subjects[].form`・`selectable_forms`）に出る。
- 短い `--joint` は形態を運べないので、1 体ずつ形態を変えるときは `--subjects` に書く（コネクタは自動で切り替える）。

## 状態と衣装の指定

変形前の姿の状態と衣装を選べる（CLI は `--state`・`--costume`、合同は `--states`。コネクタは `state`・`costume`、合同は `subjects[].state`）。

| 指定 | 扱い |
| --- | --- |
| DB にある状態の名前（`afterChanged`、`beasted` など） | その状態の項目を描く。Stage 4 もその状態の特徴で検査する。その状態に尾の本数が無ければ、本数の照合を省く |
| DB にある衣装の名前（`miko`、`otaku`、`jacketless` など） | その衣装の項目を描く。省くと `usual` |
| 名前に当たらない文 | 自由な指定として受ける。変えてよいのは体型と衣装・着用物だけで、耳・尾・髪・瞳・番号は設定のまま。状態の文で外せる着用物は、DB で `Detachable` の印が付いた品目だけ |

- 選べる名前は、`--dry-run` の `[INFO] … の選べる状態 / 選べる衣装`、コネクタの `shapechange_list_characters`（`states`・`costumes`）と `dry_run`（`selectable_states`・`selectable_costumes`）に出る。
- 状態の文は、条件付きの値の選び方にも効く（67 の身長は、文に「筋装備」があれば 190 cm、無ければ 145 cm）。
- 公式の参照画像は通常の状態・通常衣装の姿なので、プロンプトと検査に「体型と衣装が指定と食い違うときは指定を採る」「指定で変えた体型と衣装は違反に数えない」と添える。衣装ごとの参照画像の選び分けは、上流の画像の区分（CreationsDB #63）が入ってから。
- 第三者がデザインした衣装（NumberTales 61 の `idol`）は選べない。
- 表情の切り替えは、これまでどおり `--scene` や `--extra` で指定する。

プロンプトの `[参照画像の扱い]` は、添付予定の画像の順にステージごとに組み立てる（修正では「参照1: 修正対象のラフ」、清書では「参照1: 検査を通ったラフ」から始まる）。読めない公式画像は選ぶ段階で次の候補に替える。`--ref` や改稿の起点を読めないときは入力エラーで止める。選んだ参照が送信直前に読めなくなった場合も、番号を維持するため画像 API を呼ぶ前に止める。

## 入力画像

依頼者の画像を、役割を付けて渡せる（CLI は `--images`、コネクタは各生成ツールの `images`）。役割ごとに、枚数の上限と渡すステージが決まっている。

| 役割 | 意味 | 枚数 | Stage 3（ラフ） | Stage 4（検査と修正） | Stage 5（清書） |
| --- | --- | --- | --- | --- | --- |
| `base` | 加筆の起点 | 1 | ○（先頭） | × | ○（赤入れがあれば×） |
| `markup` | `base` に赤で指示を描き込んだ画像（赤入れ）。`base` か `--iterate-from` が必要 | 1 | ○ | 検査だけ（直ったか、印が残っていないか。修正の生成には渡さない） | 検査だけ（清書の生成には渡さない） |
| `composition` | 構図参考。ポーズ・配置・画角だけを借りる。自動でグレースケールにする | 1 | ○ | × | × |
| `reference` | 生成画像と関係のない参考。`note`（何の参考にするか）が必須 | 3 | ○ | × | ○ |
| `object` | 物品化の変形先の参考（下の「物品化」）。物品化するキャラクターだけ。合同では `subject`（何体目か）を付け、1 体につき 1 枚 | 1 | ○ | ○（物として読めるか） | ○ |

- 赤入れを生成に渡すのはラフ（Stage 3）だけで、Stage 4 の修正と清書には、赤入れも加筆の起点も渡さない。どちらにも消したい物が絵として写っていて、渡すと描き戻す（Issue #14。2026-11-25 の 63 のソファでは、Stage 3 のラフ 3 枚で消えたブーツが、赤入れを渡した Stage 4 の修正と清書で戻った）。直した点は、検査を通ったラフが引き継ぐ。検査は Stage 4 でも清書でも赤入れを見て、直ったかを判定する。
- 合同は入力画像を清書でしか使わないので、赤入れは清書に渡す（加筆の起点は渡さない）。
- どの役割の画像よりも、公式画像と設定資料を優先する（プロンプトにそう書く）。`reference` は `note` の用途にだけ使わせる。作風を借りたいときは、画像ではなく `--style` の文で伝える。
- 出所（`provenance`）は 1 枚ごとに必須: `own_generated`（このパイプラインの生成結果）／`own_work`（依頼者自身の作品）／`own_photo`（依頼者自身が撮った写真）。第三者の作品は受け付けない（[AGENTS.md](../AGENTS.md) の「著作物の扱い」）。
- 役割 `object` の画像に限り、出所に `cc0`（CC0 の素材）と `public_domain`（パブリックドメインの素材）も使える。`source_url`（出典の URL）と `license`（ライセンスの表記。例 `CC0 1.0`）が必須で、`run_meta.json` に残す。
- 1 枚 10MB まで、PNG・JPEG・WebP（拡張子ではなく中身で判定する）。赤入れの画像は、加筆の起点と縦横比が 2% 以上違うと受け付けない。
- 置き場は、CLI では `references/` か `outputs/` の中（`path`）、コネクタでは GCS の自分の接頭辞の下（`object_key`）。base64・Drive のファイル ID・任意の URL は受け付けない。
- 入力画像は実行フォルダーの `inputs/` に写し（構図参考はグレースケールにしたもの）、役割・出所・SHA-256 を `run_meta.json` の `input_images` に残す。
- `--ref` は従来どおり使える。`outputs/` の中の画像は加筆の起点、`references/` の中の画像は手元の追加資料として、Stage 3 と Stage 5 に渡す（Stage 4 には渡さなくなった）。
- 合同生成（`--joint`）では、1 体ずつのラフを場面なしで描くため、入力画像は全員を描く清書（Stage 5）でだけ使う。赤入れが反映されたかの検査は行わない。

```sh
# references/ に置いた自分のラフを構図参考にする（先に --dry-run で確認）
python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --dry-run \
    --images references/images.json
```

`references/images.json` の例（PowerShell では JSON を引数に直接書くと引用符が崩れるので、ファイルにする）:

```json
[
  {"role": "composition", "path": "references/my-pose-sketch.png", "provenance": "own_work"},
  {"role": "reference", "path": "references/tile-floor.jpg", "provenance": "own_photo", "note": "床のタイルの質感"}
]
```

## 物品化

`--mode` の代わりに `--object "物の名前"` を渡すと、家具や道具などの物へ変わった姿を描く（コネクタは `object`）。形状番号の変形と違い、寸法を持たない。対応するのは 1 枚絵（`--layout single`、変形完了）だけで、`--amount`・`--size` とは組み合わせられない。合同でも、キャラクターごとに物を指定できる（下の「合同」）。

| 手がかり | 指定 | 既定 |
| --- | --- | --- |
| 配色と模様 | 髪・肌・衣装の色と柄を、物の表面へ移す。番号や紋章は、元の位置に当たる場所へ元の大きさのまま移す（手がかりに `number` を選ぶと、読める位置に描く。下の「構図と見分ける手がかり」） | 必須（選べない） |
| 顔 | `--face keep`（物の表面に顔を 1 つ描く）/ `none`（描かない） | `keep` |
| 腕と脚 | `--arms` / `--legs` の `keep`（物の外へ出す）/ `fold`（物の中へ収め、色だけが表面に見える）/ `hide`（描かない） | `fold` |
| 耳と尾 | `--appendages` の `keep`（元の形と本数で外へ出す）/ `integrate`（表面の絵柄にする） | `keep` |
| 部位の割り当て | `--part 部位=物の部分`（繰り返して指定。コネクタは `parts`）。部位は `head`（頭）・`face`（顔）・`chest`（胸）・`torso`（胴）・`waist`（腰）・`hips`（尻）・`arms`（腕）・`legs`（脚）・`ears`（耳）・`tail`（尾）。その部位が物の部分になり、色と柄をそこへ移す。物の外に人のその部位は描かない | なし |

- 部位の割り当ては `--arms`・`--legs`・`--appendages` より優先する（耳だけ・尾だけを割り当てたら、もう一方は `--appendages` のまま）。`face=…` は「顔をこの部分に描く」意味で、`--face none` とは同時に指定できない。`tail=…` は `--tail-layout` と同時に指定できない（尾が物の部分になるので、生える配置は無い）。尾を割り当てた絵では、尾の本数を数えない。
- 検査は、割り当てた部分のほかに人の腕・脚・手・靴・顔などが描かれていれば「部位: 〜」として挙げる。

例: 63(ムツミ) のソファで、肘掛けを腕、前脚を脚、背もたれを胴にする。

```sh
python -m src.pipeline.shape_pipeline --badge 63 --object ソファ --part arms=肘掛け --part legs=前脚 --part torso=背もたれ --dry-run
```

- 変形先の参考画像は、入力画像の役割 `object` で渡せる（任意、1 枚）。形・構造・素材感の参考としてだけ使い、画像の中のロゴ・文字・キャラクターの柄・配色は写さないようにプロンプトで指示する。配色と模様は、公式画像のキャラクターから取る。
- Stage 4 の検査は、名前（と参考画像）のとおりの物として読めるか、人の体の輪郭が残りすぎていないかを `shape_issues` に、配色・模様と顔の扱いの食い違い、参考画像からの写し込みを `violations` に挙げる。尾の本数の照合は `--appendages keep` のときだけ行い、体数は数えない。作り直しの線（`shape_issues` と `violations` の合計が 3 件以上）は形状の変形と同じ。
- 実行フォルダー名は `…_object_<キャラクター>`、`run_meta.json` の `subjects[].shape` は `kind: "object"` と `label`（`物品化「名前」`）を持つ。

```sh
python -m src.pipeline.shape_pipeline --badge 57 --object "シャチ型の浮き輪" --dry-run
python -m src.pipeline.shape_pipeline --badge 57 --object "花瓶" --face none --appendages integrate --dry-run
```

## 尾の配置と表情

- `--tail-layout "文"`（コネクタは `tail_layout`）で、尾をどこから何本出すかを指定できる（例: `背もたれの左右から 3 本ずつ`）。プロンプトの `[尾の配置]` と検査の両方に渡り、尾の本数が合わないときの指摘にも配置を添える。物品化で指定が無いときは、尾の構造（房ごとの本数）を物の面に置き換えて描かせる。2026-11-24 の 26 のベッドは、配置を書かずに生成した尾が 7〜10 本になり、設定の 6 本にならなかった（Issue #16）。
- `--expression "文"`（コネクタは `expression`）で表情を指定できる（例: `困り眉でおちょくりながら甘やかす`）。指定があると、[表現の約束] の「表情は穏やかか楽しげにする」を「[表情の指定] に従う」に置き換える。全年齢向け・痛みや損傷を描かない行はそのまま残す。検査は、指定と違う表情を「表情: 〜」として記録する（清書のやり直しのきっかけにはしない）。顔を描かない物品化（`--face none`）とは同時に指定できない。

## 合同

`--joint ID:形状,ID:形状` で 2〜4 体を 1 枚に描く。形状番号の代わりに物の名前を書くと、そのキャラクターは物品化になり、形状と物を混ぜられる（例: `--joint 26:ベッド,63:4`。物の名前に `,` と `:` は使えない）。キャラクターごとに顔・部位の割り当て・表情・尾の配置・状態・腕と脚を変えるときは、`--subjects` に JSON の配列で渡す（コネクタの `shapechange_generate_joint` は `subjects` の各項目に書く）。

作品をまたぐ合同は、CLI・コネクタ・自然文でキャラクターごとに作品コード付きバッジを指定できる。`--work`（コネクタの `work`）は、作品コードを省いた番号や名前の検索に使う。自然文で読み取ったキャラクターが同じバッジを持つ別のレコードと重なるとき（運命線探偵のカードとその持ち主の `FLI-D79` / `FLI-D80`）は、バッジではなく作品を添えた名前（単体は `--name` と `--work`、合同は `--subjects` の `id` と `--work`）で指す。そうしたキャラクターを別々の作品から合同で指定するとエラーになる。

```sh
python -m src.pipeline.shape_pipeline --joint NTS-78:4,SCG-NNE:4 --form corefolder --dry-run
python -m src.pipeline.shape_pipeline --subjects '[{"id": "26", "object": "ベッド", "tail_layout": "ヘッドボードの左右から 3 本ずつ"}, {"id": "63", "object": "ソファ", "parts": {"arms": "肘掛け"}, "expression": "余裕のある温かい微笑み"}]' --composition scene --scene "寝室。ベッドの足元にソファを置く" --dry-run
```

- `--subjects` の各項目に使えるのは `id`・`mode` か `object`・`form`・`state`・`face`・`arms`・`legs`・`appendages`・`parts`・`expression`・`tail_layout`。`--arms`・`--legs`・`--appendages` は全員の既定になり、項目に書いた値が優先する。
- 変形先の参考画像（役割 `object`）は、`subject` に何体目かを書いて、1 体につき 1 枚まで渡せる。その子のラフ・検査と、全員の清書に渡す。ほかの入力画像は、これまでどおり清書だけで使う。
- `--composition scene` も使える。置き方とキャラクターどうしの関係は `--scene` に書く。1 体ずつのラフは場面なしで描き、場面に置くのは全員の清書だけ。ほかの子の上に座る・載る子には、下の子の顔と耳と片側だけの特徴を覆わせない。片側だけの特徴が本人の左右どちらか一方にだけある子（DB の左右の指定。63 のリボンは本人の左）には、重なる子を特徴の無い側へ置くことを、側を名指しして書く。座る・載るなどの動作は形の置き方で表させ、収めた脚を前へ出した座り姿にはさせない。`--cues`・`--cue-note` は、合同ではまだ使えない。

## 構図と見分ける手がかり

構図は `--composition` で選ぶ（コネクタは `composition`）。対応するのは 1 体の生成だけで、`--joint` とは一緒に使えない。

| 値 | 描き方 | 使える範囲 |
| --- | --- | --- |
| `showcase`（既定） | 形が分かるように見せる。床に置き、接地影を付ける。寸法は変形前の身長に対する実寸（cm）で渡す | すべてのレイアウト |
| `scene` | `--scene` に書いた場面へ溶け込ませる。場面の物と重なる・挟まる・載る・浮かぶ。輪郭の 3 分の 1 くらいまでは隠れてよい | `--layout single`・変形完了だけ。`--scene` が必須 |

- `scene` では、寸法を「形の縦横比と厚み」だけで渡す（cm は渡さない）。場面の物との大きさの関係は `--scene` の文で指定する（「トランプと同じ大きさ」など）。固定の「床に置く・接地影」は使わない。
- 同じ種類の物が周りにある場面（カードの山など）では、周りの物をその物のふつうの柄で描き、キャラクターの配色・顔・番号を写さないように指示する。変わった姿は絵の中に 1 つだけ描かせる（表と裏を別の物として並べない）。
- 薄い形（コイン、人型平面、低い円盤、板、反物。最も短い辺が身長の 5% 以下）は、構図によらず「体そのものが薄い面になる。全身の絵を印刷したカード・ポスター・看板にしない」と伝える。Stage 4 の検査は、面の中に小さな全身像・余白・背景・枠があれば「絵の描かれた板: 〜」として挙げる。
- 自然文の入口（`--natural`）は、「混ざっている」「埋もれている」「浮かんでいる」のような言い方から `scene` を読み取る。1 体・1 枚絵で、場面が読み取れたときだけ `scene` にする。

見分ける手がかりは `--cues` で選ぶ（コネクタは `cues`。カンマ区切り）。「この絵で、どこを見ればその子だと分かるか」を、プロンプトと Stage 4 の検査の両方に同じ一覧で渡す。

| 語 | 手がかり |
| --- | --- |
| `face` | 顔（顔立ちと瞳の色） |
| `palette` | 配色（髪・肌・衣装の色と柄） |
| `number` | 番号・紋章 |
| `ears` / `tail` | 耳 / 尾（種類と本数） |
| `hair` | 髪のモチーフ（髪型の特徴・髪飾り） |
| `outfit` | 衣装の品目（目印になる服や小物） |

- 省いたときの既定: `palette` と、顔を描く形なら `face`、耳と尾の形を保つ指定（`--appendages keep`）なら `ears` と `tail`。`number` は既定に入れない。
- 番号と紋章: `number` を選んだときだけ、読める位置に設定の字形で描く。選ばないときは、設定の位置・大きさ・個数のまま扱う。設定で「隠れている・ふだん見えない」とされる番号と、「この形態では番号の印字なし」とされる子（29・58・85・92・333 のコアフォルダ）の番号は描かず、見えている番号は設定の位置に 1 つだけ描く。印字なしの子に `number` を選んだときは、手がかりから `number` を外し、外したことを事前確認の `warnings` に出す（検査も番号を求めない）。参照画像の題字（名前の横の大きな番号）は写さない。検査も、隠れている番号が見えないことは指摘せず、設定より大きい・目立つ場所へ移っている場合を「番号: 〜」として挙げる。
- `--cue-note` に、語で言えない手がかりを文で足せる（「前髪のハート」など）。
- 照合表（3fab336）は 2026-11-26 に外した。gpt-4o では全項目が「ok」で信号にならず、検査役を gpt-6.2-sol に替えると自由記述の指摘と同じ内容を二重に数え、ラフが全部作り直しになった（Issue #25）。設定で隠れている番号（58 の肩など）は、数え上げで見つかれば「番号: 〜」にする。
- 合同の 1 体ずつのラフは、場面と同じく `--style` も使わず、公式画像の線と塗りで描く（清書の外見の基準にするため）。画風は清書で付ける。
- Stage 4 の検査: 選んだ手がかりが見えない・隠れている・崩れているときは「手がかり: 〜」。`scene` では、手がかりが場面のほかの物にも描かれていれば「取り違え: 〜」。`scene` の尾の本数は `tail` を選んだときだけ照合し、体数は数え上げでは照合しない（周りの同じ種類の物まで数えられるため）。代わりに、変わった姿が 2 つ以上描かれていれば「体数: 〜」として挙げる。
- `run_meta.json` には、`composition` と、`subjects[].shape` の `composition`・`cues`・`cue_note` が残る。

```sh
python -m src.pipeline.shape_pipeline --badge 58 --mode 14 --composition scene --scene "机の上に崩れたトランプの山。その中の 1 枚として混ざっている。トランプと同じ大きさ" --dry-run
python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --cues face,palette,number --cue-note "前髪のハート" --dry-run
```

## 使い方

```sh
pip install -r requirements.txt

# 形状の一覧と寸法 / AI 利用が許可されたキャラクターの一覧
python -m src.pipeline.shape_pipeline --list-modes
python -m src.pipeline.shape_pipeline --list-characters --work NumberTales

# プロンプトと参照画像の確認（生成しない・課金なし）
python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --dry-run

# 5 段階で生成 / 1 回だけ生成して内容を検査
python -m src.pipeline.shape_pipeline --badge 57 --mode 4
python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --quick

# 複数キャラクターを 1 枚に（キャラクターごとに形状を指定）
python -m src.pipeline.shape_pipeline --joint 85:0,73:3 --scene "公園の芝生の上"

# 自然文の依頼（読み取ったキャラクターと形状を表示してから進む）
python -m src.pipeline.shape_pipeline --natural "85(ハッコ)が箱化している様子" --dry-run

# 改稿（以前の完成画像を起点に、変える点を指定してやり直す）
python -m src.pipeline.shape_pipeline --badge 57 --mode 4 \
    --iterate-from 20261118_130500_gemini_mode04_NumberTales-57 --revisions "尾を 7 本そろえる"

# 軽い加筆（起点の画像を 1 回編集し、出力前に内容を検査）
python -m src.pipeline.shape_pipeline --badge 57 --mode 4 --quick --skip-canva \
    --iterate-from 20261118_130500_gemini_mode04_NumberTales-57 --revisions "表情を笑顔にする"
```

改稿の実行フォルダーは、名前の末尾に `_iter1`、その改稿をさらに改稿すると `_iter2` が付く。`--quick` の改稿は、起点の実行が `run_meta.json` の `design_observations` に残した Stage 2 の観察を使い回す（観察をやり直さない）。変える点は `--revisions` の文か、赤入れの画像（役割 `markup`）で伝え、両方あれば両方使う。

生成は課金を伴う。先に `--dry-run` でプロンプト・参照画像・`max_generated_images` を確認する。画像生成の上限はラフとその修正に加え、清書1枚につき最大3枚（初回・描き直し・左右の部分修正）。合同は取り違えの部分修正を加え、清書1枚につき最大4枚。検査・再検査と部分修正の比較には Vision を使う。

PowerShell で `python` が Microsoft Store のエイリアスに当たって起動しない場合は、`python` を `py` に読み替える（例: `py -m src.pipeline.shape_pipeline --list-modes`）。

### 主なオプション

| オプション | 内容 |
| --- | --- |
| `--badge` / `--name` / `--work` | キャラクターの指定。`--badge` は CreationsDB のバッジ（`57`, `2B`, `EZ1`, `ENE`）。作品コード付き（`NTS-57`, `SAR-EZ1`）なら `--work` は要らない。番号と作品内の識別子（`2-alt`, `Mouse`）も使える。`--name` は名前の一部。バッジは `--list-characters` の 2 列目に出る |
| `--joint` / `--subjects` | `ID:形状番号` か `ID:物の名前` を 2〜4 件（例 `85:0,73:3` / `26:ベッド,63:4`）。ID はバッジ・番号・名前の一部。キャラクターごとの細かい指定は `--subjects` の JSON（上の「合同」） |
| `--natural` | 自然文の依頼。複数に読める形状語は代表の形状に決め打ちする（表は `pipeline/natural_parser.py`） |
| `--form` | 変形前の形態（`humanoid` / `corefolder`。形態を持つ作品のみ）。合同では全員の既定（上の「形態の指定」） |
| `--state` / `--costume` / `--states` | 変形前の姿の状態と衣装（上の「状態と衣装の指定」）。`--states` は `--joint` の各キャラクターの状態を `;` 区切りで並べる |
| `--mode` | 形状番号 0〜15 |
| `--object` / `--face` / `--part` | 物品化（上の「物品化」）。`--mode` の代わりに変形先の物の名前を渡す。`--face` は顔を残すか（`keep` / `none`）。`--part 部位=物の部分` は体の部位を物の部分に当てる |
| `--tail-layout` / `--expression` | 尾の配置と表情の指定（上の「尾の配置と表情」） |
| `--layout` | `single`（1 体）/ `sequence`（変形前→途中→完了）/ `five-view`（五方向図） |
| `--amount` | 変形量。1 未満で途中の姿（`single` のみ） |
| `--arms` / `--legs` | `keep` / `fold` / `hide`。形状 0〜8 と物品化で選べる |
| `--appendages` | 耳と尾を `keep`（形を保つ）/ `integrate`（形状へ統合）。形状 0〜8 と物品化で選べる |
| `--size` | 形状全体の大きさ（0.2〜2） |
| `--scene` / `--style` / `--extra` | 場面・画風・追加の作画指定 |
| `--composition` | `showcase`（形を見せる。既定）/ `scene`（`--scene` の場面に溶け込ませる）。上の「構図と見分ける手がかり」 |
| `--cues` / `--cue-note` | 見分ける手がかりの語（カンマ区切り）と、文での補足。1 体の生成だけ |
| `--ref` | 追加の参照画像。`references/` か `outputs/` の中のファイルに限る |
| `--images` | 役割を付けた入力画像（上の「入力画像」）。JSON の配列か、それを書いた `.json` ファイル |
| `--no-refs` | 公式画像を添付しない（Stage 2 の観察もできなくなる） |
| `--permit` | 原著作者のガイドラインで「許可が必要」な項目のうち、許可を得たもの（上の「ガイドラインの禁止事項」） |
| `--iterate-from` / `--revisions` | 改稿の起点（実行フォルダー名か `outputs/` の中の画像）と、変える点（`;` 区切り） |
| `--provider` | 画像モデルの提供元。`openai`（既定）/ `gemini` / `mixed`。`openai` は、ラフから清書までを GPT Image だけで描き、Gemini API を使わない（2026-12-31 に既定を `mixed` から変えた）。`gemini` と `mixed` には Gemini API が要る。`mixed` は、ラフ（Stage 3）の 1 体あたり 1 枚と清書とその描き直し・部分修正（Stage 5）を Gemini、残りのラフ・Stage 4 の作り直しと部分修正・加筆の起点の編集（`--quick` の改稿）を GPT Image が描く。GPT Image が失敗したら Gemini で描く。片方のラフが失敗しても、描けた分で続ける。2026-12-02 に同じ指示で描き比べて GPT で見比べたところ、形は GPT Image のほうが正確で、清書はラフの線と塗りを引き継いでいた。ラフを一律に白黒にした版では描き込みが消えたため（2026-12-03）、作風の採点で公式から離れたラフだけを白黒にする（Stage 5）。`run_meta.json` の `model` は清書のモデル、`rough_model` はラフのモデル。Stage 4 の `analysis_log.json` には、修正に使ったモデルを `model` として残す |
| `--count` / `--rough-count` | 完成画像の枚数（1〜4）/ ラフの枚数（1〜5） |
| `--from-pack` | チャットで確定した構図の prompt-pack（YAML）から、キャラクター・形状・場面・ラフの枚数を埋める（[docs/usage-prompt-pack.md](../docs/usage-prompt-pack.md)）。MCP は `pack` に YAML の本文を渡す |
| `--quick` | 1 回だけ生成し、出力前に画像ごとの禁止事項を検査する。加筆の起点があれば、その画像の編集 1 回になる。`--joint` では加筆の起点があるときだけ使える |
| `--skip-canva` | 通常は有効。HTTP 402・429の利用制限を受けたら残りの清書は元画像で返す。 Canva 仕上げを省く |
| `--tripo-check` / `--no-tripo-check` | 標準で有効。画像ごとに残高を照会し、利用可能な20クレジットに満たない場合や照会失敗時には省略する。MCP は `tripo_check: false` で無効。 完成画像を Tripo で 3D にし、収納・非表示の手足が形の外へ出ていないかを検査役に確かめさせる。結果は `run_meta.json` の `stages.stage5.structure` と `stage5_final/structure/` のプレビューに残すだけで、やり直しや状態の判定には使わない。5 段階の単体・合同が対象。合同は清書1枚を1回だけ3D化し、各対象の採用ラフを照合に使う。対象ごとの結果は `members` に記録し、融合・遮蔽などで見分けられなければ未確認とする。モデルは H3.1（`v3.1-20260211`）のテクスチャなしで、公表料金は 1 枚 $0.20（検査役の利用料は別）、所要時間は未測定（旧 `v2.5-20250123` は 2026-12-01 に廃止、#39）。3D 化が失敗・タイムアウトしても完成画像は残し、`skipped` として記録する。`TRIPO_API_KEY`（有料のクレジット）が要る。キャラクターの全身は 3D にしない |
| `--height-cm` | 身長を上書きする（DB に身長が無いキャラクター向け） |

Stage 4 は形状の指摘が3件以上なら、形状を優先してラフを描き直す。再検査で残った指摘は清書へ渡す。形状の指摘が2件以下で左右反転があれば、元のラフの該当部位を画面上の位置で部分修正する。

Stage 5 はやり直しの理由が左右反転だけなら、元の清書を部分修正する。手足の突出・番号の重複・配色などもやり直しの理由に含む場合は、すべての指摘を添えて描き直す。採用中の清書に左右反転が残れば、その画像だけを起点に左右を1回部分修正する。各段の採否を順に記録する。部分修正も清書と同じ画像モデルで描く（既定の openai では GPT Image、mixed では Gemini。mixed で完成画像を GPT Image で編集すると、線と塗りが Gemini の清書と揃わないため）。部分修正は通常の再検査と前後画像の比較を通った候補を採用する。単体の single 構図では、絵全体が鏡写しでも、指摘部位がすべて本人の正しい側にあり、番号・文字が正しく読め、顔立ち・衣装などほかの特徴が保たれていれば採用できる。合同・連続図・複数方向図では全体反転を棄却する。Stage 4 のラフにも同じ比較条件を使う。

### 環境変数

`.env`（[.env.example](../.env.example)）から読む。

- 画像モデル: `GEMINI_API_KEY` と `GEMINI_IMAGE_MODEL`（未設定なら `GEMINI_REFERENCE_MODEL`）、`OPENAI_API_KEY` と `OPENAI_IMAGE_MODEL`。既定の `openai` は OpenAI のキーだけを使う。`gemini` は画像の生成に Gemini のキーを使い、`mixed` は両方のキーを使う。
- 検査: `OPENAI_API_KEY` と `SHAPECHANGE_VISION_MODEL`（既定 `gpt-6.2-sol`）。GeneratorsAI の `GPT_MODEL` は読まない（2026-11-26 に gpt-4o から替えた。比較は Issue #25）。
- Canva: `CANVA_ACCESS_TOKEN`（GeneratorsAI と同じ連携。取得と更新は下の「Canva の連携」）。
- 参照画像の縮小: `SHAPECHANGE_REF_MAX_SIDE`（既定 1536、512〜4096）。生成 API へ送る参照画像の長辺をこの値まで縮め、画像入力トークンを減らす（#88）。

### Canva の連携

Stage 5 の Canva 仕上げは、GeneratorsAI と同じ 1 つの Canva の連携で行う（2026-12-07 User 決定）。環境変数と Secret Manager のシークレットは、どちらも `CANVA_*`（`CANVA_CLIENT_ID`・`CANVA_CLIENT_SECRET`・`CANVA_ACCESS_TOKEN`・`CANVA_REFRESH_TOKEN`）で、GeneratorsAI と同じ値を使う。

リフレッシュトークンは 1 回使うと新しいものに入れ替わる。更新する役が 2 つあると、古い方で更新した時点で鎖が切れるので、**Secret Manager のトークンを更新するのは GeneratorsAI の定期ワークフロー（`refresh-canva-token.yml`、3 時間おき）だけ**にする。

- Cloud Run の中では、Canva を使うたびに Secret Manager の最新版を読む（`src/canva/token_store.py`）。`CANVA_TOKEN_SOURCE=env` にすると Cloud Run でも環境変数だけを使う（読み直しもできなくなる。既定は空）。コネクタの `shapechange_refresh_canva_token` は Canva を呼ばず、最新版を読み直すだけ。
- Canva 仕上げが 401 で省かれたとき（理由は `run_meta.json` の Stage 5 の記録に残る）は、GeneratorsAI の Actions の「Refresh Canva token」を手動で実行してから生成し直す。
- PC で Canva 仕上げを試すときは、Secret Manager の最新の `CANVA_ACCESS_TOKEN` を `.env` に写して使う。ShapeChangerAI のコードは、PC でも Cloud Run でもリフレッシュトークンを使わない（使うと GeneratorsAI の鎖が切れる）。

鎖が切れたとき（GeneratorsAI のワークフローが「Canva が更新を受け付けませんでした」で失敗したとき）だけ、PC で取り直して Secret Manager へ入れ直す。

1. Canva の連携は Developer Portal にある（[Canva Connect](https://www.canva.dev/docs/connect/)）。Redirect URL は `http://127.0.0.1:3001/oauth/redirect`、スコープは `asset:read`・`asset:write`・`design:content:read`・`design:content:write`・`design:meta:read`。
2. `.env` の `CANVA_CLIENT_ID` と `CANVA_CLIENT_SECRET` に連携の値を入れ、引数なしで取得する。表示された URL をブラウザで開いて許可すると、`.env` の `CANVA_ACCESS_TOKEN` と `CANVA_REFRESH_TOKEN` が書き込まれる。トークンの値は画面に出ない。
3. `--push-secrets` で Secret Manager へ登録する（GeneratorsAI と共有のシークレットに新しい版が足される）。

```sh
python -m src.tools.refresh_canva_token                          # ブラウザで許可して取得する
python -m src.tools.refresh_canva_token --push-secrets <PROJECT> # .env の CANVA_* 4 件を Secret Manager へ登録する
```

## 出力

```text
outputs/{YYYYMMDD_HHMMSS}_{provider}_mode{NN}_{作品}-{識別子}/
├── prompt.txt                      実際に使ったプロンプト（Stage 2 の観察を足したもの）
├── run_meta.json                   日時・モデル・対象・形状と寸法・参照元・各 Stage の結果・元の引数
├── notes.md                        確認結果と再試行で見直す点（手書き用）
├── inputs/base_01.png など         入力画像の写し（指定したときだけ。構図参考はグレースケール）
├── stage2_reference/observation.json   観察結果、または失敗理由と回答
├── stage3_rough/rough_NN.png
├── stage4_correct/analysis_log.json    ラフごとの指摘・数えた本数・処置
├── stage4_correct/rough_NN_corrected_01.png / rough_NN_regen_01.png
├── stage5_final/mode04_….png       完成画像（Canva 仕上げは stage5_final/canva/）
└── manual_fix/                     自動修正の上限後も指摘が残った清書の写しと issues.json（あるときだけ）
```

改稿は実行フォルダー名の末尾に `_iterN` が付く。合同生成は `…_joint_{対象}_{対象}/` に、キャラクターごとの `char_{対象}/stage2〜4` と、全員を描いた `stage5_final/joint_01.png` を置く。`--quick` は実行フォルダー直下に画像を置く。3 つの記録は生成 API を呼ぶ前に作るので、失敗時もプロンプトと条件が残る。`outputs/` は Git の追跡対象外。

## API と手作業の分担（ハイブリッド運用）

崩れやすい変換を API で繰り返すと従量課金が膨らむので、成功率の安定した定型変換だけを API で自動化し、残りは定額枠の Gemini のチャットで仕上げる（#88）。

| 区分 | 対象 |
| --- | --- |
| API で自動化 | 形態（`--mode`）・物品化・状態の 5 段階生成と `--quick`。ラフの修正と清書のやり直しは、それぞれ上限の回数（Stage 5 は取り違え・描き直し・左右の各 1 回）まで |
| チャットで手作業 | 複雑なポーズ変更・衣装変換の検証と、上限まで直しても検査の指摘が残った清書の部分修正 |

- 指摘が残った清書は API に再投入せず、`manual_fix/` に写しと指摘一覧（`issues.json`）を置く（`run_meta.json` の `stages.stage5.manual_fix`）。Gemini のチャットで部分修正し、直した画像は依頼者自身の作品と同じく出所を確かめてから入力画像に戻す。原著作者のガイドラインの禁止事項が残った清書（withheld）は退避しない。
- 変換種別ごとの成功率とコストは、各実行の `run_meta.json`（`status`・`issues`・`stage5.retries`・`max_generated_images`）から集計する。
- Batch API（OpenAI・Gemini とも半額・24 時間以内）は、各段の結果を見て次の段を決める 5 段階には合わない。使うなら、急がない `--quick` の一括生成に限って検討する（未実装）。

## コネクタ（MCP サーバー）

```sh
pip install -r requirements-mcp.txt
python -m src.mcp_server            # ローカル（stdio）
```

Claude Desktop などに登録する例（パスは環境に合わせる）:

```json
{
  "mcpServers": {
    "shapechange": {
      "command": "py",
      "args": ["-m", "src.mcp_server"],
      "cwd": "C:\\Visual Studio Code UserFile\\100BeautiesLab_ShapeChangerAI",
      "env": { "MCP_TRANSPORT": "stdio", "OUTPUT_SINK": "local", "PYTHONUTF8": "1" }
    }
  }
}
```

| ツール | 内容 |
| --- | --- |
| `shapechange_generate_character` / `shapechange_generate_joint` | 単体・合同の生成。ジョブを登録して `job_id` を返す。`images` で入力画像を渡せる。`mode` の代わりに `object`（と `face`・`parts`）を渡すと物品化になる（合同は `subjects` の項目ごと）。`expression`・`tail_layout` も渡せる。`composition`（`scene` で場面に溶け込ませる）は単体と合同、`cues`・`cue_note`（見分ける手がかり）は単体だけ |
| `shapechange_generate_from_natural` | 自然文の依頼から生成。物品化・部位の割り当て・表情・尾の配置も読み取る。読み取り結果は結果の `interpretation` に入る。入力画像は渡せない |
| `shapechange_iterate` | 以前の実行と同じ指定で、その完成画像を起点に改稿する。変える点は `revisions`、赤入れの画像（`images` の `markup`）、描き方の指定の上書きで伝える。上書きできるのは `arms`・`legs`・`appendages`・`face`・`parts`・`tail_layout`・`expression`・`cues`・`cue_note`・`extra`・`scene`・`style`・`composition`・`form`・`state`・`costume`（合同は `subjects` に `index` を添えてキャラクターごと）。省くと前回の値を引き継ぎ、渡すと入れ替え、空（`""`・`[]`・`{}`）で消す。`permits` も同じで、省くと前回の許可（対象も含めて）をそのまま引き継ぎ、渡すと入れ替え、`[]` で前回の許可をすべて外す。キャラクター・形状・物・`layout` は変えられない。上書きは `dry_run` と `run_meta.json` の `overrides` に「前回 → 今回」で出る。`quick` は起点の画像の編集 1 回だけ。画像モデルは前回の指定を引き継ぐ。`mixed`（2026-12-31 までの既定）だけは `openai` に読み替え、`overrides` に出す |
| `shapechange_create_upload_slot` | 入力画像 1 枚の受け取り口。署名付き PUT URL（15 分有効）と `object_key` を返す |
| `shapechange_job_status` | 進捗と完成画像のリンク。`awaiting_confirmation` なら利用者に確認する |
| `shapechange_answer_reference_warning` | Stage 2 の観察失敗に対する続行／中止の回答（無回答は 30 分で中止） |
| `shapechange_list_runs` / `shapechange_get_run_logs` | 実行の一覧と、プロンプト・検査ログ・中間画像（内容の検査を通ったラフだけ） |
| `shapechange_list_gcs_logs` / `shapechange_get_gcs_image` | GCS に残っている中間画像の一覧（署名付き URL 付き）と、1 件の取得（base64） |
| `shapechange_refresh_canva_token` | Secret Manager の最新の Canva のアクセストークンを読み直す（更新はしない。上の「Canva の連携」） |
| `shapechange_list_modes` / `shapechange_list_characters` | 指定できる形状とキャラクター |

生成の 4 ツールは `dry_run: true` を受け付ける。ジョブを登録せず、プロンプト、役割の付いた画像の一覧（渡すステージ付き）、生成しうる画像の枚数の上限をその場で返す。画像の生成は呼ばない（自然文のツールだけは、依頼文の読み取りに OpenAI の API を使う）。

コネクタへ画像を渡す手順:

1. `shapechange_create_upload_slot` に形式（`image/png`・`image/jpeg`・`image/webp`）を渡す。
2. 返ってきた `upload_command` のとおりに、`headers` を付けて `upload_url` へ PUT する（`curl --upload-file`）。
3. `object_key` を、役割と出所と一緒に生成ツールの `images` に入れる。`shapechange_list_gcs_logs` が返す中間画像の `object_key` も、そのまま使える（出所は `own_generated`）。

受け取った画像は GCS の `<GCS_PREFIX>/uploads/<日付>/` に置く。読めるのは自分の接頭辞の下だけで、同じバケットのほかの用途の画像は読まない。7 日で消す設定は、バケットのライフサイクルで行う（[docs/deploy-cloud-run.md](../docs/deploy-cloud-run.md)）。

完成画像は `OUTPUT_SINK`（`local` / `drive` / `gcs`）へ届ける。Drive では `DRIVE_FOLDER_ID` の直下に `shapechange_{実行名}__…` の名前で置く。中間画像は Drive へ上げず、`GCS_BUCKET` があれば GCS、無ければサーバー内に残す。ジョブはメモリー上にあり、サーバーを再起動すると消える（実行の記録は `outputs/` に残る）。

`OUTPUT_SINK` が `local` 以外で `GCS_BUCKET` があれば、実行の `run_meta.json` と完成画像を GCS の `<GCS_PREFIX>/runs/<run_id>/` にも置く。Cloud Run のインスタンスが止まって `outputs/` が消えたあとも、`shapechange_list_runs` に `location: gcs` として並び、`shapechange_iterate` の起点にできる（そのときに手元へ戻す）。`shapechange_get_run_logs` は、戻せた `run_meta.json` だけを返す（プロンプトと検査ログは戻らない）。

GCS に置いた中間画像は、`shapechange_list_gcs_logs` で後から一覧できる。バケットを直接見るので、サーバーが再起動して `outputs/` が消えたあとも使える。GeneratorsAI の `numbertales_list_gcs_logs`・`numbertales_get_gcs_image` と同じ作りで、違いは 2 つ。取得できる画像を `GCS_PREFIX`（既定 `shapechange`）の下に限っていることと、一覧の既定の件数が 50 件であること（GeneratorsAI は 300 件）。

VM では、GeneratorsAI と同じく、使うときだけ起動して SSH 越しの stdio でつなぐ。配置と更新の手順は [docs/deploy-vm.md](../docs/deploy-vm.md)。

claude.ai のコネクタとして使う公開の配置は Cloud Run にある。設定・配置・登録の手順は [docs/deploy-cloud-run.md](../docs/deploy-cloud-run.md)。

HTTP で公開する場合は `MCP_TRANSPORT=streamable-http`・`MCP_ISSUER_URL`・`MCP_AUTH_PASSPHRASE` を設定する。認証は OAuth で、コネクタの接続のたびに合言葉の確認画面（`/consent`）を通す。合言葉が未設定なら接続をすべて断り、`MCP_ISSUER_URL` が無ければ起動を断る（手元の検証で認証なしにする場合だけ `MCP_ALLOW_UNAUTHENTICATED=1`）。合言葉を知っている人を同じ利用者として扱い、利用者ごとの本人確認はしない。VM に常駐させて公開する形は見送った。

VM は、公開用のシェーダーパッケージをサブモジュールとして取得する。Cloud Run のイメージには、次のコマンドが空のフォルダーへ書き出すシェーダーの 2 ファイルだけを入れ、`SHAPECHANGE_REPO_PATH` で置き場所を指す（[deploy/deploy_cloud_run.py](../deploy/deploy_cloud_run.py) が行う）。

```sh
python -m src.shape.vm_bundle outputs/vm-shape-data
```

## 構成

| ファイル | 役割 |
| --- | --- |
| `pipeline/shape_pipeline.py` | CLI と実行本体（計画 → 5 段階 → 記録） |
| `pipeline/prompt_builder.py` | プロンプトの組み立て（単体・合同）。参照画像の役割ごとの使い方 |
| `pipeline/input_images.py` | 入力画像の役割・検証・ステージへの振り分け・`inputs/` への書き出し |
| `pipeline/design_reference.py` | Stage 2: 公式設定画の観察と確認待ち |
| `pipeline/correction_generator.py` | Stage 4: 検査と修正 |
| `pipeline/final_generator.py` | Stage 5: 清書と Canva 仕上げ |
| `pipeline/natural_parser.py` | 自然文の依頼の読み取り |
| `shape/vrc_source.py` / `shape/modes.py` | シェーダーからの寸法の読み取り、形状仕様と体格の計算 |
| `shape/objects.py` | 物品化の仕様（顔・腕と脚・耳と尾の扱い。寸法は持たない） |
| `shape/cues.py` | 構図（`showcase` / `scene`）と、見分ける手がかりの語・既定 |
| `shape/vm_bundle.py` | Cloud Run のイメージへ渡すシェーダー 2 ファイルの書き出し |
| `utils/dataset.py` | manifest の読み込み、AI 利用ゲート、キャラクター検索、参照画像の選定 |
| `utils/content_policy.py` | ガイドラインの禁止事項（`policy.json` の `content_policy`）の作品ごとの引き当て・許可の対象・プロンプトと検査の行・生成前の判定・画像ごとの内容判定 |
| `gemini/generate.py` / `openai/generate.py` / `openai/vision.py` / `canva/generate.py` | 外部 API の呼び出し |
| `tools/refresh_canva_token.py` | Canva の連携のトークンの取得（ブラウザで許可）と読み直し、Secret Manager への登録 |
| `mcp_server/` | MCP サーバー。`tools.py` が中身、`server.py` が MCP への登録。`jobs.py` / `auth.py` / `output_sink.py` は GeneratorsAI から移したもの。`state_store.py` は、サインインの状態とジョブの記録を GCS にも置いて、インスタンスが入れ替わっても残す |
| `utils/run_log.py` / `utils/paths.py` / `utils/image_io.py` / `utils/provider.py` | 記録・実行フォルダー・画像の保存・共通の型 |

## テスト

```sh
python tests/test_shape_source.py    # シェーダーからの寸法の読み取り
python tests/test_dataset_gate.py    # キャラクター検索と AI 利用ゲート、衣装と画像の除外
python tests/test_pipeline.py        # 5 段階・合同・改稿・自然文・記録
python tests/test_input_images.py    # 入力画像の役割と検証、ステージへの振り分け、軽い加筆、受け取り口、GCS からの復元
python tests/test_providers.py       # 外部 API の呼び出し方（SDK は偽物に差し替え）
python tests/test_mcp_tools.py       # MCP ツールの中身（MCP SDK は不要）
python tests/test_content_policy.py  # ガイドラインの禁止事項の引き当て・生成前の判定・許可
python tests/test_content_output_gate.py  # 禁止事項・未検査の画像を清書・Canva・完成画像・MCP のリンクに渡さない、許可の対象と改稿の引き継ぎ
python tests/test_canva_token.py     # Canva の連携のトークンの取得と読み直し（Canva と GCP は偽物に差し替え）
python tests/test_paths.py           # 実行フォルダーの作成
```

生成 API は呼ばない。サブモジュールを更新した後はすべて実行する。
