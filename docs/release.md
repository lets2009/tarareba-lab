# リリース手順

> 正本は Gitea（onawa/moshimo-backtest・private）。GitHub（lets2009/tarareba-lab・public）へは**リリース時に手動で push** する。
> **Gitea の push mirror は設定しない**（過去に Gitea→GitHub のミラーが履歴を force 上書きした事故があるため）。

1. バージョンを上げる: `app/package.json` と `engine/pyproject.toml`・`engine/moshimo/__init__.py` を同じ番号に。
2. ビルド: `pwsh scripts/build.ps1`（エンジン・画面のテストが通らないと止まる）
3. 通しテスト: `cd app && npx playwright test --trace off`
4. コミットしてタグ: `git tag v<version>` → `git push origin main --tags`（Gitea）
5. GitHub へ: `git push github main --tags`（初回のみ `git remote add github https://github.com/lets2009/tarareba-lab.git`）
6. GitHub Release を作成し、`app/dist/` の `tarareba-lab-Setup-<version>.exe`・`.blockmap`・`latest.yml` を添付する（自動更新は `latest.yml` を見る）。
   - 例: `gh release create v<version> app/dist/tarareba-lab-Setup-<version>.exe app/dist/tarareba-lab-Setup-<version>.exe.blockmap app/dist/latest.yml --repo lets2009/tarareba-lab --title "v<version>" --notes "<変更点>"`
7. インストール→起動→実データで 1 回検証→アンインストールを確認する。手順と記録の書式は [release-check.md](release-check.md)。

公開（初回の public 化・Release 作成）はオーナーの承認後に行う。
