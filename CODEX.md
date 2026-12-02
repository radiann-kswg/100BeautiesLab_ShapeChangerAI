# CODEX.md — Codex 向け

共通運用は [AGENTS.md](AGENTS.md) に従う。

- Claude から取り込んだチャットを開いたときは、移行元のパスを Codex で開いたローカルフォルダーと照合し、[AGENTS.md の作業開始と引き継ぎ](AGENTS.md#作業開始と引き継ぎ) に従う。
- Windows の PowerShell では、対象 checkout の仮想環境があれば `& ./.venv/Scripts/python.exe` で [テスト](src/README.md#テスト) や CLI を実行する。CLI 出力が文字コードエラーになるときは、同じ PowerShell 呼び出しで `$env:PYTHONUTF8 = '1'` を設定する。
- サブモジュールの Git メタデータを読めず `git status` が失敗したら、`git --no-optional-locks status --short --branch --ignore-submodules=all` と `git ls-files -s -- _creations-ai VRCShader_ShapeChange` で親リポジトリの状態と gitlink を確認する。内部の状態は読み取れた範囲を報告する。
- リポジトリの生成パイプラインを使う依頼、または生成環境を確認する依頼では、[パイプラインの使い方](src/README.md#使い方) を読む。
- Codex の画像生成ツールで制作する場合は、利用できる組み込みの `imagegen` スキルと画像生成ツールを確認する。参照画像は [著作物の扱い](AGENTS.md#著作物の扱い) に沿って選ぶ。
