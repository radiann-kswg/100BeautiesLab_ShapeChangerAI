# サブモジュール同期ログ（2026-12-28）

> 実機（halvan）での手動同期。毎朝の整合性点検で見つかった gitlink の未記録を解消した。

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 527e0b3 | b9912ee | UPDATED |
| `_creations-ai/creations-db`（入れ子） | — | aaac80e | e088cac | 親の記録に追従 |
| `VRCShader_ShapeChange` | origin/main | ed7d0a4 | ed7d0a4 | NO-CHANGE |

## 取り込み範囲

### _creations-ai (527e0b3..b9912ee)

```
b9912ee chore: sync ai-dataset (creations-db@e088cac1) — ai_training allowed: 206 [skip ci]
8262a46 chore: sync ai-dataset (creations-db@1d758a4e) — ai_training allowed: 206 [skip ci]
5786b59 chore: sync ai-dataset (creations-db@888f17d6) — ai_training allowed: 206 [skip ci]
ce6b5be chore: sync ai-dataset (creations-db@6a511aad) — ai_training allowed: 206 [skip ci]
308ff24 chore: sync ai-dataset (creations-db@ce82298d) — ai_training allowed: 206 [skip ci]
46ee101 chore: sync ai-dataset (creations-db@cfe814f9) — ai_training allowed: 206 [skip ci]
7954d44 chore: sync ai-dataset (creations-db@254627f6) — ai_training allowed: 206 [skip ci]
```

```
 ai-dataset/build-info.json                         |  12 +-
 ai-dataset/image-index.json                        |  16 +-
 ai-dataset/index.json                              |   8 +-
 ai-dataset/manifest-training.jsonl                 |  50 +--
 ai-dataset/manifest.jsonl                          | 149 +++----
 ai-dataset/policy.json                             |   4 +-
 ai-dataset/works/Works_CommonReferences.json       |   2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |   2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |   2 +-
 ai-dataset/works/Works_NumberTales.json            |   3 +-
 ai-dataset/works/Works_PastDivers.json             |   2 +-
 ai-dataset/works/Works_ShauErRiders.json           |   2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  |   2 +-
 ai-dataset/works/Works_StardustVsKaleidoscope.json |   2 +-
 ai-dataset/works/Works_UnauthedLogica.json         | 465 +++++++++++++--------
 ai-dataset/works/Works_UnibyteLive.json            |   2 +-
 ai-dataset/works/Works_VirtuesUs.json              |   2 +-
 creations-db                                       |   2 +-
 18 files changed, 425 insertions(+), 302 deletions(-)
```

### _creations-ai/creations-db（入れ子, aaac80e..e088cac）

```
e088cac1 Merge branch 'develop' into addon-ai-tag
4580c0cd AIオプトアウト設定変更(アンオースドロジカ)
e48085bb DB情報更新(アンオースドロジカ) その９
718326ee Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
13ea910d 進捗ログ更新
c3660102 Merge pull request #148 from radiann-kswg/claude/project-thread-g9rkqy
fc9d555f feat(roleplay): 写しの同期に非公開の対応表を足せるようにする
1d758a4e Merge branch 'develop' into addon-ai-tag
687c99a9 進捗ログ更新
888f17d6 軽量化処理(AIヒント周り)
e7880b63 Merge branch 'develop' into addon-ai-tag
c60c2fe5 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
6bcf8f90 DB情報更新(アンオースドロジカ) その８
d80f2b7a 軽量化処理(メインブランチ) 続き
ee3bc5b8 軽量化処理(メインブランチ)
6a511aad Merge branch 'develop' into addon-ai-tag
73029316 DB情報更新(アンオースドロジカ) その７
b3c83701 DB識別子変更(アンオースドロジカ)
3345f6d3 DB情報更新(アンオースドロジカ) その６
176e0a9b Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
d6cc38cb DB情報更新(アンオースドロジカ) その５
442f19e5 VRMビュアー改善
1f6311ff Merge pull request #146 from radiann-kswg/dependabot/npm_and_yarn/dev-minor-patch-6e823cbe7c
f17042e6 DB情報更新(アンオースドロジカ) その４
09514fd3 chore(deps-dev): bump glob
aed233a2 DB情報更新(アンオースドロジカ) その３
ce82298d Merge branch 'develop' into addon-ai-tag
44b93b61 MP4プレーヤー更新
a2eead16 進捗ログ更新
73d92937 DB分割(アンオースドロジカ)など
b7d3e656 VRM・動画を公開サイトから外してR2配信に一本化
01946d85 DB・API機能改善(大容量メディア向け)
71e3b884 DB情報更新(アンオースドロジカ) その２
d35c44ff DB進捗・情報更新(アンオースドロジカ)
5674a607 DB情報更新(アンオースドロジカ)＆進捗ログ更新
002e5a0d DB情報更新(ナンバーテールズ)＆手順書導入
d451e6cf DB進捗・情報更新(アンオースドロジカ)
cfe814f9 Merge branch 'develop' into addon-ai-tag
af2bdb01 DB構造整備(ナンバーテールズ＆アンオースドロジカ)
678f32a9 DB表記順変更
0d55ff7c MP4・VRM更新・圧縮(ナンバーテールズ＆アンオースドロジカ)
ed80e2c5 DB情報推敲・訂正(アンオースドロジカ)
376900d2 DB内部設定更新
a61aa2ae DB進捗更新(アンオースドロジカ)
04cd48b8 DB情報更新(アンオースドロジカ)
58c16255 DB情報追加(アンオースドロジカ) 続き
328cc068 DB情報追加(アンオースドロジカ)
3f609994 DB機能拡張＆ページ構成変更(メディア周り)
25460430 DB仮進捗更新(アンオースドロジカ)
254627f6 Merge branch 'develop' into addon-ai-tag
56969184 DB情報追加(アンオースドロジカ)
92b9071d DB進捗更新(アンオースドロジカ)
75c10460 DB仮進捗更新(アンオースドロジカ)
360802ba Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
5e935531 DB仮進捗更新(アンオースドロジカ)
102e2695 Merge branch 'develop' of https://github.com/radiann-kswg/100BeautiesLab_CreationsDB into develop
a31db48b DB進捗更新(ナンバーテールズ)
5972e962 Merge pull request #141 from radiann-kswg/dependabot/npm_and_yarn/dev-minor-patch-d7b03aa09d
a0da236e chore(deps-dev): bump the dev-minor-patch group with 3 updates
```

```
 673 files changed, 12142 insertions(+), 3644 deletions(-)
```

## 最適化メモ

- 差分把握: 上流でアンオースドロジカのモブ DB が `#DB_PrimaryMobs` から `#DB_Mobs7274`・`#DB_Mobs72TS`・`#DB_Mobs755` の 3 つに分かれ、改名された。`ai_training allowed` は 206 のまま。
- 影響判定: `src/` に旧 DB 名へ依存する処理は無い（`src/utils/dataset.py` のコメントに名前が残るだけ）。バッジの組み立ては `db_type.json` の `$badge` 宣言を DB キーで引くため、旧キーを直接渡していたテスト 1 件だけが落ちた。
- 実施した変更: `tests/test_dataset_gate.py` の `test_badge_omits_a_series_already_in_the_number` で、レコードの `db_key` を `#DB_Mobs7274` に変えた（3 つの DB は同じ `$badge` 宣言を持つ）。
- テスト結果: `python -m pytest` 246 passed。`tests/test_dataset_gate.py` のスクリプト実行も 21/21 passed。
