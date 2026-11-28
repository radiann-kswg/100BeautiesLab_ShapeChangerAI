# サブモジュール更新ログ (20261128)

## 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 7404f01 | 9de1627 | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 56c0c82 | 6fc55c7 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

## 取り込み範囲

### `_creations-ai` 7404f01..9de1627

```
9de1627 chore: sync ai-dataset (creations-db@6fc55c78) — ai_training allowed: 187 [skip ci]
```

```
 ai-dataset/build-info.json                         |  4 ++--
 ai-dataset/image-index.json                        |  2 +-
 ai-dataset/index.json                              |  4 ++--
 ai-dataset/manifest-training.jsonl                 |  4 ++--
 ai-dataset/manifest.jsonl                          |  8 ++++----
 ai-dataset/policy.json                             |  2 +-
 ai-dataset/works/Works_CommonReferences.json       |  2 +-
 ai-dataset/works/Works_DestinyFoxRecords.json      |  2 +-
 ai-dataset/works/Works_FLInvestigator78.json       |  2 +-
 ai-dataset/works/Works_NumberTales.json            |  2 +-
 ai-dataset/works/Works_PastDivers.json             |  2 +-
 ai-dataset/works/Works_ShauErRiders.json           |  2 +-
 ai-dataset/works/Works_SinisterChangingGirls.json  | 14 +++++++-------
 ai-dataset/works/Works_StardustVsKaleidoscope.json |  2 +-
 ai-dataset/works/Works_UnauthedLogica.json         |  2 +-
 ai-dataset/works/Works_UnibyteLive.json            |  2 +-
 ai-dataset/works/Works_VirtuesUs.json              |  2 +-
 creations-db                                       |  2 +-
 18 files changed, 30 insertions(+), 30 deletions(-)
```

### `_creations-ai/creations-db` 56c0c82..6fc55c7

```
6fc55c78 Merge branch 'develop' into addon-ai-tag
4a0534ae DB構想追加(豹変系女子)
```

```
 data/Dictionaries/dict_RaceType.json               |  6 ++++
 .../DataBases/db_SemiPrimary.json                  | 40 ++++++++++++++++++++--
 2 files changed, 44 insertions(+), 2 deletions(-)
```

## 最適化メモ

- 差分把握: CreationsDB は「DB構想追加(豹変系女子)」で `dict_RaceType.json` に `Half-Humanoid`（basis: Human / Humanoid）を追加し、豹変系女子 `db_SemiPrimary.json` の 2 レコード（旧 id `2` / `7`）に名前を付与。CreationsAI はそれに合わせて ai-dataset を再生成（`ai_training allowed: 187` は据え置き）。
- 影響判定: `manifest-training.jsonl` の character は 187 件で旧版と同数・同じ id 集合（変わったのは header の生成時刻と `dict_RaceType` 辞書行だけ）。id が変わった豹変系女子 SemiPrimary の 2 件は `isPrivate: true` で `ai_training.allowed: false` のまま、学習・生成の対象外。RaceType は辞書駆動で読み、値の固定リストを持たないので、辞書への追加でコードの変更は要らない。スキーマ・フィールド名・API・参照パスの変更なし。
- 実施した変更: 最適化不要（gitlink の追従とこのログのみ）。
- テスト結果: 課金 API キーを空にして `python -m pytest tests -q` → 175 passed。`tests/test_*.py` を 1 ファイルずつスクリプト実行（`OUTPUT_SINK=local`）→ 失敗なし。

---

## 追加同期 (_creations-ai 9de1627..0deec4f)

上流でナンバーテールズの DB 構造が大きく変わったため、同日に追加で同期した。

### 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 9de1627 | 0deec4f | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 6fc55c7 | 92e9753 | UPDATED |
| `VRCShader_ShapeChange` | origin/main | 6598a3d | 6598a3d | NO-CHANGE |

### `_creations-ai` 9de1627..0deec4f

```
0deec4f chore: sync ai-dataset (creations-db@92e97536) — ai_training allowed: 187 [skip ci]
766eab9 chore: sync ai-dataset (creations-db@8f2a9770) — ai_training allowed: 187 [skip ci]
79e3a7f chore: sync ai-dataset (creations-db@9212b3d9) — ai_training allowed: 187 [skip ci]
ed06921 chore: sync ai-dataset (creations-db@14bd1dfb) — ai_training allowed: 187 [skip ci]
f798fe5 chore: sync ai-dataset (creations-db@ba600515) — ai_training allowed: 187 [skip ci]
b28073c chore: sync ai-dataset (creations-db@b659304e) — ai_training allowed: 187 [skip ci]
7a0f0d2 chore: sync ai-dataset (creations-db@93b179b5) — ai_training allowed: 187 [skip ci]
```

```
 ai-dataset/build-info.json                         |  18 +--
 ai-dataset/image-index.json                        |  99 ++++++++-------
 ai-dataset/index.json                              |   9 +-
 ai-dataset/manifest-training.jsonl                 |  62 +++++-----
 ai-dataset/manifest.jsonl                          |  89 ++++++-------
 ai-dataset/policy.json                             |   2 +-
 ai-dataset/works/Works_NumberTales.json            | 137 +++++++++++++--------
 ai-dataset/works/Works_SinisterChangingGirls.json  |  16 +--
 （ほか 9 作品の works/*.json は生成時刻のみ）
 creations-db                                       |   2 +-
 18 files changed, 254 insertions(+), 198 deletions(-)
```

### `_creations-ai/creations-db` 6fc55c7..92e9753

```
92e9753 data(addon): 80・333 の形態別 reference_images を補完
13914cb test(addon): AIHints の切れた参照画像 URL を全作品で検出し、777 系の 6 本を修正
483b1c5 DB情報更新＆構造変更(ナンバーテールズ) その３
65f3d7d DB構造変更(ナンバーテールズ) その２
861a9a5 DB構造変更(ナンバーテールズ) その１
0185679 DB進捗更新(ナンバーテールズ周辺)
6deee06 DB進捗更新(ナンバーテールズ)
5c89908 クレジット用文章更新
aa4bbe6 参考資料更新(ナンバーテールズ)
（マージコミット、AIHints の自動再同期、docs / CI の変更は省略。計 21 コミット、46 ファイル）
```

### 最適化メモ

- 差分把握: 種族が人間（コアフォルダを持たない）の 4 レコードが新しい DB へ移った。`Primary` の `0`・`00` → `#DB_PrimaryHuman`（`db_PrimaryHuman.json`）、`SemiPrimary` の `%`・`∞` → `#DB_SemiPrimaryHuman`。`000` は実体が `PortableHumanoid` のため `Primary` に残る。`PrimaryHuman` に `any`（乃木 希）が新規追加。画像 5 枚は `Images/DB_PrimaryHuman/`・`DB_SemiPrimaryHuman/` へ移動。作品別 typedef に `RelationTo_PrimaryHuman` が追加され、`0`・`00` 宛ての関係が付け替えられた。ほかに 777 系 4 レコードの `concept_variants` の URL 修正、80・333 の形態別 `reference_images` の補完、辞書 3 件の追加（`Human(genderless)`、第三県立朱音高等学校、`Ptn.StZ`）。
- 影響判定（manifest を新旧でレコード単位に突き合わせた結果）:
  - レコードは 1564 → 1567 行。許可されたキャラクターは 187 件で同数、作品と識別子で見た許可の集合も同じ。トップレベルのキー、`ai_hints`・`images`・`preferred_reference_images` の構造（キー名と型）に変更なし。
  - `0`・`00` は `db_key` が `#DB_PrimaryHuman` に変わっただけで、許可・形態（humanoid のみ）・バッジ（`NTS-0`・`NTS-00`）・スラッグ（`NumberTales-0`・`-00`）は変わらない。バッジは `db_type.json` の `$IndexDef_<DB名>` が無ければ `$IndexDef` を使う既存の読み方で解決する。参照画像は新しいフォルダーの設定画を指し、実ファイルがある。
  - `any`・`%`・`∞` は `Progress` が未完成扱い（`stillTentative`・`nowCreating`）で `ai_training.allowed: false`。番号でも名前でも、理由つきで生成の手前で止まる。
  - 80・333 の補完は `forms.<形態>.reference_images`。この欄は状態（`--state`）を選んだときと、形態を持たない作品の予備でしか読まないので、既定の参照画像は変わらない。80 のコアフォルダは従来どおり参照画像なし（設定画に人型しか描かれていないため渡さない）。
  - 豹変系女子 `N` の別案画像（`concept_alt`）のパスが `DB_PrimaryHuman` 側へ変わった。別キャラクターの差分は参照に使わないので影響なし。
  - `src/`・`tests/`・`docs/` に DB 名（`#DB_Primary` など）や移動したレコードを固定で持つ箇所は無い（コメントと、豹変系女子の `W` のテストだけ）。許可された全 138 キャラクターで、バッジの欠落、manifest の画像パスの欠落、バッジの重複は 0 件。
  - 表示だけの変化: `--list-characters` で `NTS-0`・`NTS-00` の並びが `NTS-000` の後ろへ移る（DB の並び順）。
- 実施した変更: 最適化不要（gitlink の追従とこのログのみ）。`ponytail-review` で `src/utils/dataset.py` の DB 読み取り部を点検し、削れる箇所は無いと判断した（バッジ宣言の `codeFrom`・`whenMissing`・`prefix`、`Height_cm`・`RaceType` の配列、画像種別の文字列と辞書の両形式は、どれも現行データに実例がある）。
- テスト結果: 課金 API キーを空にして `tests/test_*.py` を 1 ファイルずつ `.venv` の Python でスクリプト実行（`OUTPUT_SINK=local`）→ 15 ファイル 175 件すべて成功。`.venv` に pytest が無いため `pytest` では実行していない。
- ドライラン（生成なし・課金なし）: `--badge NTS-0 --mode 4`、`--badge 00 --mode 0`、`--joint 0:4,00:0`、`--badge 57 --mode 4`、`--badge 80 --mode 4`、`--badge 333 --mode 4`（humanoid / corefolder）、`--badge 777 --mode 5`、`--badge 000 --mode 4 --form corefolder`、`--badge SCG-N --mode 4` はプロンプトと参照画像の一覧まで出力。`--badge 0 --form corefolder` は「形態 'corefolder' のデータがありません」、`--badge any`・`--badge %` は AI 利用不可の理由を出して終了コード 2。実生成と Cloud Run の稼働版は未検証。

---

## 追加同期 2 (_creations-ai 0deec4f..f14a6fb)

上流の対応完了を受けて、同日にもう一度同期し、最終確認をした。

### 判定表

| サブモジュール | 追跡先 | 旧 | 新 | 判定 |
|---|---|---|---|---|
| `_creations-ai` | origin/master | 0deec4f | f14a6fb | UPDATED |
| `_creations-ai/creations-db`（ネスト） | CreationsAI の記録に追従 | 92e9753 | 70c4159 | UPDATED |

### 取り込み範囲

```
f14a6fb chore: sync ai-dataset (creations-db@70c4159b) — ai_training allowed: 187 [skip ci]
```

```
70c4159b docs(wip): 人間 DB 分離の addon 取り込みログを .completed へ退避
7db27b53 docs(wip): 人間 DB 分離の addon 取り込みログへ本番反映と関連 Issue の結果を追記
```

### 最適化メモ

- 差分把握: CreationsDB は作業ログ（`_work_in_progress/`）の整理だけで、`data/` の変更なし。CreationsAI は ai-dataset の生成時刻とコミット記録だけが変わった（18 ファイル、20 行）。
- 影響判定: manifest を 0deec4f と f14a6fb でレコード単位に突き合わせ、レコード 1567 件・許可 187 件とも同じで、追加・削除・内容の変更は 0 件。
- 実施した変更: 最適化不要（gitlink の追従とこのログのみ）。
- 同日の別コミット: Issue #33（獣化を選ぶと通常絵も参照と観察に渡る）を `11adb69` で修正した。状態を名前で選んだときは、`images` の項目に別の状態の印（`form`）が付いた画像を候補から外す。
- テスト結果（最終確認）: 課金 API キーを空にして `tests/test_*.py` を 1 ファイルずつスクリプト実行 → 15 ファイル 176 件すべて成功（#33 のテスト 1 件を含む）。
- ドライラン（生成なし・課金なし）: `NTS-0`・`00`・合同 `0:4,00:0`・57・`000`（corefolder）は前回と同じ参照画像。`SAR-EZ6` は指定なしと `--state normal` で A だけ、`--state beasted` で B だけ。`SCG-E --state afterChanged` は設定画 1 枚。`--badge any` は AI 利用不可で終了コード 2。実生成と Cloud Run の稼働版は未検証。
