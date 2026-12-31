# サブモジュール同期ログ（2027-01-01）

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 320fa41 | bdc9461 | UPDATED |
| `_creations-ai/creations-db`（入れ子） | — | 3be221a | 9ded4d3 | 親の記録に追従 |
| `VRCShader_ShapeChange` | origin/main | ed7d0a4 | ed7d0a4 | NO-CHANGE |

## 取り込み範囲

### _creations-ai (320fa41..bdc9461)

```
bdc9461 chore: sync ai-dataset (creations-db@9ded4d37) — ai_training allowed: 206 [skip ci]
```

```
 ai-dataset/build-info.json                         |  14 +-
 ai-dataset/image-index.json                        |  11 +-
 ai-dataset/index.json                              |   8 +-
 ai-dataset/manifest-training.jsonl                 |  17 +-
 ai-dataset/manifest.jsonl                          | 184 ++--
 ai-dataset/policy.json                             |   4 +-
 ai-dataset/works/Works_CommonReferences.json       |   2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |   2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |   2 +-
 ai-dataset/works/Works_NumberTales.json            |   2 +-
 ai-dataset/works/Works_PastDivers.json             |   2 +-
 ai-dataset/works/Works_ShauErRiders.json           |   2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  |   2 +-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |   2 +-
 ai-dataset/works/Works_UnauthedLogica.json         | 942 ++++++---------------
 ai-dataset/works/Works_UnibyteLive.json            |   2 +-
 ai-dataset/works/Works_VirtuesUs.json              |   2 +-
 creations-db                                       |   2 +-
 18 files changed, 418 insertions(+), 784 deletions(-)
```

### _creations-ai/creations-db（入れ子, 3be221a..9ded4d3）

```
9ded4d37 Merge branch 'develop' into addon-ai-tag
96b21abc DB進捗更新(アンオースドロジカ/新構想) その４
695d94f2 DB情報追加(アンオースドロジカ) その10
7d5afc11 DB進捗更新(アンオースドロジカ/新構想) その3-2
98587122 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
5eef4a11 DB進捗更新(アンオースドロジカ/新構想) その3-1
6e00a18b DB構想変更(アンオースドロジカ)
aee290e9 DB進捗更新(アンオースドロジカ/新構想) その３
7fc0cc37 DB進捗更新(アンオースドロジカ/新構想) その２
9d01e3c6 DB情報追加(アンオースドロジカ) その９
ab0b5575 DB情報追加(アンオースドロジカ) その８
5603e4b2 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
6a4355e2 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
64fb4405 辞書情報追加(エリア・陣営)
f4685cca Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
11d98963 ロールプレイプロンプト更新(ナンバーテールズ)
2b267d4e DB情報追加(アンオースドロジカ) その７
14a02a5e DB情報追加(アンオースドロジカ) その６
bc2c0948 DB進捗更新(アンオースドロジカ/新構想) その１
a9a4adc9 DB情報追加(アンオースドロジカ) その５
40e5534f Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
36e77e08 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
a15471ff DB仕様追加(Index周り)
a090a09a Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
6f50e297 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
ffcd93ca DB情報追加(アンオースドロジカ) その４
61456f4d DB構想追加(アンオースドロジカ)
1cb24dd8 DB情報追加(アンオースドロジカ) その４
970a6e6f DB進捗更新(アンオースドロジカ)
2a8e9a57 DB情報追加(アンオースドロジカ) その３
c461a7e5 DB情報追加(アンオースドロジカ) その２
99ae441d DB情報追加(アンオースドロジカ) その１
fc3f0560 VRM軽量化(アンオースドロジカ) その２
7f18baac VRM軽量化(アンオースドロジカ) その１
7ab8da29 Merge pull request #147 from radiann-kswg/claude/fervent-babbage-bhh4ml
357aeb68 Merge branch 'develop' into claude/fervent-babbage-bhh4ml
0be5724b Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
00a1ddcb DB進捗更新(アンオースドロジカ)
5e045a96 DB進捗更新(アンオースドロジカ)
bdf57326 docs(wip): 12-28 点検レポートに User の回答への対応と再検証の結果を追記
db19b161 test: 作品の実データを読む検査を data.schema-declarations へ分け、下流への影響を追記
4f373ebe Merge remote-tracking branch 'origin/develop' into claude/fervent-babbage-bhh4ml
271f8320 docs(wip): 2026-12-28 フォーク同期＆Pages 軽量化の定期点検レポート
```

`git diff --stat` は 541 ファイルに及ぶため、ディレクトリ別の集計（`--dirstat=files,3`）と合計行、`lib/`・`tools/`・`docs/` の一覧を載せる。

```
  25.1% data/Works_UnauthedLogica/Images/DB_Mobs7274/mecha/
   5.1% data/Works_UnauthedLogica/Images/
  12.7% data/Works_UnauthedLogica/MP4s/DB_Mobs7274/armoredMotion/
   6.2% data/Works_UnauthedLogica/MP4s/DB_Mobs7274/transform/
   4.6% data/Works_UnauthedLogica/MP4s/
  17.0% data/Works_UnauthedLogica/VRMs/DB_Mobs7274/armoredBody/
  12.5% data/Works_UnauthedLogica/VRMs/DB_Mobs7274/normalBody/
   6.0% data/Works_UnauthedLogica/VRMs/
 541 files changed, 14046 insertions(+), 1958 deletions(-)
```

```
 data/Dictionaries/dict_Area.json    |  5 +++++
 data/Dictionaries/dict_Faction.json | 13 ++++++++++++-
 docs/api-sw-spec.md                 |  2 +-
 docs/fork-sync.md                   |  2 ++
 docs/pkg-client-libraries.md        |  2 +-
 docs/schema-meta-processing.md      |  7 ++++---
 lib/data-common.js                  | 14 +++++++++++---
 lib/graph/graph-model.js            | 10 +++++++---
 8 files changed, 43 insertions(+), 12 deletions(-)
```

## 最適化メモ

- 差分把握: 上流はアンオースドロジカの DB 追加・再構成（汎用オートマトンの DB 群）と、共通辞書の追加（`dict_Area.json` に 1 件、`dict_Faction.json` に 1 件と `Faction_JP` の項目）、ナンバーテールズ 72 番のロールプレイ用項目の更新（`ConversationPattern.DialogueExamples` の追加など）、それを受けた `ai-dataset` の再ビルド。`total_characters` は 1587 → 1596（増えた分はアンオースドロジカで学習不許可側）、`ai_training allowed` は 206 のまま。
- 差分把握（スキーマ）: 上流コミット `a15471ff`（DB仕様追加(Index周り)）で、作品別 `db_type.json` の DB ごとの索引宣言に、末尾 `*` の接頭辞指定（`$IndexDef_<接頭辞>*`）が加わった。アンオースドロジカの `db_type.json` は `$IndexDef_Mobs7274`・`$IndexDef_Mobs72TS`・`$IndexDef_Mobs755` の 3 宣言を `$IndexDef_Mobs*` の 1 宣言にまとめている。選ぶ順は、DB 名の完全一致 → 一致する接頭辞のうち最長のもの → 作品既定の `$IndexDef`（上流 `lib/graph/graph-model.js` の `resolveIndexDef()`、`docs/schema-meta-processing.md`）。
- 影響判定: `manifest-training.jsonl` の character レコードの `id` 集合とキー構成は変わっていない（差分は 72 番の内容、辞書 2 件、アンオースドロジカの `work_type_definitions` が 4 行 → 5 行）。一方、`src/utils/dataset.py` の `record_badge()` は `$IndexDef_<DB 名>` の完全一致しか見ておらず、`#DB_Mobs7274` のレコードが作品既定（`Model` 系）の宣言に落ちてバッジが空になった。更新直後のテストで `test_badge_omits_a_series_already_in_the_number` が 1 件失敗（ほかは成功）。
- 実施した変更: `src/utils/dataset.py` に `resolve_index_def()` を足し、`record_badge()` の宣言の選び方を上流と同じ順（完全一致 → 最長の接頭辞 `*` → 作品既定。`*` 単独は作品既定の代わりにしない）にした。選ぶ順を確かめるテストを 1 件追加。
- 文書: `docs/`・`README.md` に索引宣言の選び方の記述は無く、更新不要。
- テスト結果: `python -m pytest tests -q`（課金 API キーは空）で 250 passed。`tests/test_*.py` を 1 ファイルずつスクリプトとして実行しても全ファイル成功（デプロイのワークフローと同じ実行方法）。
