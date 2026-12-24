# サブモジュール同期ログ（2026-12-24）

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 64b13e6 | 527e0b3 | UPDATED |
| `_creations-ai/creations-db`（入れ子） | — | b9100fb | aaac80e | 親の記録に追従 |
| `VRCShader_ShapeChange` | origin/main | ed7d0a4 | ed7d0a4 | NO-CHANGE |

## 取り込み範囲

### _creations-ai (64b13e6..527e0b3)

```
527e0b3 chore: sync ai-dataset (creations-db@aaac80ee) — ai_training allowed: 206 [skip ci]
dace10a chore: sync ai-dataset (creations-db@30066456) — ai_training allowed: 206 [skip ci]
```

```
 ai-dataset/build-info.json                         |  10 +-
 ai-dataset/image-index.json                        |   4 +-
 ai-dataset/index.json                              |   8 +-
 ai-dataset/manifest-training.jsonl                 |   6 +-
 ai-dataset/manifest.jsonl                          |  67 ++-
 ai-dataset/policy.json                             |   4 +-
 ai-dataset/works/Works_CommonReferences.json       |   2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |   2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |   2 +-
 ai-dataset/works/Works_NumberTales.json            |   2 +-
 ai-dataset/works/Works_PastDivers.json             |   2 +-
 ai-dataset/works/Works_ShauErRiders.json           |   2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  |   2 +-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |   2 +-
 ai-dataset/works/Works_UnauthedLogica.json         | 633 ++++++++++++++++++++-
 ai-dataset/works/Works_UnibyteLive.json            |   2 +-
 ai-dataset/works/Works_VirtuesUs.json              |   2 +-
 17 files changed, 702 insertions(+), 50 deletions(-)
```

### _creations-ai/creations-db（入れ子, b9100fb..aaac80e）

```
aaac80ee Merge branch 'develop' into addon-ai-tag
bcd9ed64 DB仮進捗更新(アンオースドロジカ)
30066456 Merge branch 'develop' into addon-ai-tag
35111b5c DB情報仮追加(アンオースドロジカ)
7d7ea3cd VRMモデル仮追加(アンオースドロジカ)
dd971245 DB情報追加(アンオースドロジカ)
45e65483 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
c131dccc DB仮進捗更新(アンオースドロジカ)
a06ec1ca Merge pull request #144 from radiann-kswg/claude/project-thread-x8k6te
c514a60e アンオースドロジカの3Dモデル欄を通常姿と武装姿の2つに分ける
3d2598a5 3Dビューア: 値が .glb で終わる要素を glTF バイナリとして読めるようにする
9c5af37d アンオースドロジカに3Dモデルの欄を追加し、3Dビューアで変形アニメーションを再生できるようにする
d1ff772f DB情報追加(アンオースドロジカ)
497cc887 DB情報・識別子変更(アンオースドロジカ)
8fabb931 進捗ログ更新
773f47b2 DB進捗更新(アンオースドロジカ)
add7f0c3 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
0917397e JSON整形(アンオースドロジカ)
69db899c Merge pull request #143 from radiann-kswg/claude/project-thread-vyxcxx
9f88366b docs: VarsDef 分割の下流向け申し送りを補足し、12-21 点検レポートを訂正・追記
3f33b259 docs(wip): 2026-12-21 フォーク同期＆Pages 軽量化の定期点検レポート
```

画像・3D モデル（`.png`・`.vrm`・`.glb`）を除いた差分:

```
 CHANGELOG.md                                                      |   14 +
 _work_in_progress/2026-12-04_progress_ul-motif-topic.md           |   34 ++
 _work_in_progress/2026-12-17_progress_github-project-2-monitor.md |   18 +-
 _work_in_progress/2026-12-21_fork-sync-pages-check.md             |  151 +++++
 _work_in_progress/2026-12-23_progress_ul-vrm-animation.md         |   28 +
 _work_in_progress/README.md                                       |    1 +
 data/Works_UnauthedLogica/DataBases/db_PrimaryMobs.json           | 1459 ++++++++++++++++++++++++++++++++++++++++-----
 data/Works_UnauthedLogica/DataBases/db_meta.json                  |    4 +-
 data/Works_UnauthedLogica/DataBases/db_type.json                  |   39 +-
 data/Works_UnauthedLogica/Dictionaries/dict_LogicSeries.json      |   21 +-
 data/Works_UnauthedLogica/Dictionaries/dict_MobClass.json         |   41 +-
 data/Works_UnauthedLogica/VarsDef/dict_MotifTopic.json            |    5 +
 data/db_meta.json                                                 |    1 +
 docs/schema-meta-processing.md                                    |    2 +-
 docs/wrapper-summary-registry.md                                  |    3 +-
 lib/graph/graph-badge.js                                          |    6 +
 lib/section-renders/vrmViewer.js                                  |  193 +++++-
 pages/characters.css                                              |   62 ++
 pages/characters.css.map                                          |    2 +-
 pages/characters.html                                             |    2 +-
 pages/characters.js                                               |    2 +-
 pages/characters.sass                                             |   55 ++
 tests/enrich.index-alias-dict.test.js                             |    6 +-
 tests/graph.badge.test.js                                         |   11 +
 tests/pages.characters.ui-output.test.js                          |    8 +-
 tests/pages.characters.url-params.test.js                         |    8 +-
 tests/section-renders.vrmViewer.test.js                           |   69 +++
 27 files changed, 2046 insertions(+), 199 deletions(-)
```

## 最適化メモ

### 差分把握

- CreationsAI（`64b13e6..527e0b3`）は `ai-dataset/` の再生成 2 回だけ。原典の固定先は `b9100fb` → `aaac80e`。AI 利用許可のキャラクターは 206 件のまま（`build-info.json` の `allowed_characters`）。総数は 1523 → 1554 で、増えた 31 件はアンオースドロジカの `#DB_PrimaryMobs`（14 → 45 件、どれも許可外）。
- CreationsDB 側はアンオースドロジカの収録（汎用オートマトンのレコード・辞書・3D モデルと画像）、3D ビューア（`lib/section-renders/vrmViewer.js`）と `pages/`、番号バッジの組み立て（`lib/graph/graph-badge.js`）、テスト、文書。ナンバーテールズのデータと共通の `data/db_type.json` は変わっていない。

### 影響判定

- **番号バッジの宣言に `whenNotPrefixOf` が加わった（影響あり）。** `data/Works_UnauthedLogica/DataBases/db_type.json` の `$IndexDef_PrimaryMobs.$badge` が `keys: [{ key: "LogicSeries", whenNotPrefixOf: "Num" }, "Num"]` になり、番号が系統の値で始まるとき（系統 `40`・番号 `4001`）は系統を重ねない。`src/utils/dataset.py` の `record_badge()` はこの条件を読まないので、取り込んだだけでは 4000 系・4500 系の 21 件が `404001` や `454511` のように上流（`4001`・`4511`）と食い違うバッジになる。
- 該当レコードはどれも AI 利用の許可外で、いまの生成の対象には入らない。ただしバッジは上流と同じ規則で組み立てる決まりなので、宣言の追加に合わせた。
- `VRMs` 欄（`#VRMFilePath[]`）の追加、`dict_LogicSeries` の系統の分割（`K1` → `K155` / `K555` / `KM55`、`45` の追加）、`dict_MotifTopic` の 1 行追加、DB ラベルの変更は、本体が読む項目ではない（`src/` に VRM・これらの辞書を読む処理は無い）。追従は不要。
- `manifest-training.jsonl` の差分はヘッダーの生成日時・原典コミットと、アンオースドロジカの型定義 2 行だけ。許可済みレコードの増減は無い。

### 実施した変更

- `src/utils/dataset.py` の `record_badge()`: `whenNotPrefixOf` を上流の `buildBadgeBody()` と同じ条件で読む（相手の値がこの要素の値で始まるときは要素を省く。相手の値が無ければ省かない）。GeneratorsAI と同じ変更。
- `tests/test_dataset_gate.py`: 上流 `tests/graph.badge.test.js` と同じ 6 例を実際の宣言で確かめる回帰テストを追加。
- `VRCShader_ShapeChange` は更新なし（`ed7d0a4`）。形状の寸法の読み取りは変わらない。文書にバッジの組み立て規則の記述は無いので、文書の更新は無い。

### テスト結果

- 課金 API キーを空にして `python -m pytest tests -q`: **241 passed**（追加した 1 件を含む。適応前は 240 passed）。
- デプロイのワークフローと同じ 1 ファイルずつのスクリプト実行（`OUTPUT_SINK=local python tests/test_*.py`）: 19 ファイルすべて成功。
- 実データでの確認: `manifest.jsonl` のアンオースドロジカ `#DB_PrimaryMobs` 45 件のバッジは `74x00`〜`74x382`・`4001`〜`40106`・`4511`・`K155ID1` になり、重複は無い。
- 画像生成・VM・Cloud Run・課金 API を使う確認はしていない。
