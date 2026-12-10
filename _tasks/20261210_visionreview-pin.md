# VisionReview の固定 SHA 更新 (20261210)

- 対象: `requirements.txt` の `beauty-review` を f897a76 → f4070bd（VisionReview `main`、PR #4 のマージコミット）
- 照合: f4070bd のツリー (575be02) は PR #4 の先頭 59f3f85 と同一。f897a76..f4070bd の差分は `beauty_review/measure.py`・`README.md`・`tests/test_review.py` だけ
- 採用範囲: 尾の計測の比較・計測用。自動で採否を決める用途は評価していない
- 呼び出し側の確認:
  - `measure()` の戻り値に `unclear_tails` が増える。SC は `tail_tips`・`figure_count`・`numbers` だけを読み、計測結果は辞書のまま記録に残すので壊れない。`unclear_tails` が配列でない応答は `error` になり、既存の「数えられなかった」扱いに乗る
  - 合同の個体別 `tail_tips` は全体の内訳になった。`joint_tail_counts` は変わっていない
  - 単体の尾の本数の記録（`tail_counts`）は `tail_tips` だけを数える。遮蔽で判別できない先端は `unclear_tails` に移るので、記録の「先端が見えているのは N 本」が以前より少なく出ることがある（記録だけで指摘にはしない）
  - 計測文から「物の房飾り」の除外と「無ければ空配列」が消えた。物品化で房飾りを尾に数える恐れがある
- テストの直し: 偽 Vision が旧計測文の「見えているとおりに数えて」で数え上げを見分けていたため、新しい計測文で 33 件落ちた。画像のラベル「数える対象の画像」で見分けるようにした。`test_issues_13_18` の計測文の検査を新しい文に合わせた
- テスト: 課金 API キー（TRIPO・OPENAI・GEMINI・GOOGLE・ANTHROPIC）と CANVA_* を空にし、OpenAI・Gemini・Anthropic・Tripo・Canva への名前解決を止めて記録する sitecustomize を入れて `python -m pytest tests -q` → 225 passed、記録 0 件。デプロイと同じ 1 ファイルずつのスクリプト実行（`OUTPUT_SINK=local`、18 ファイル）も全件成功。旧 SHA (f897a76) では同じ環境で 225 passed
- VisionReview はローカル clone からインストール（archive の URL は 403）
- 残り: 作業I（実画像での目視の補い）。333 の髪の編み束を尾として多く数える、フジの公式画で途中の節の誤りが残る

## VisionReview #5 の反映

固定先を VisionReview main の 3ca40d094b9686d7c07344ec79588ecef353b8e0 に更新。テスト済みのPR #5先頭 54be145 と内容が一致する。計測文に、物の房飾りを除外し、該当項目が無い場合は空配列で返す指示が復元された。物品化の回帰テストも房飾りの除外を確認する。
