# もしもバックテスト ビルド: エンジン exe → app/resources/engine → NSIS インストーラー
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

Push-Location "$root/engine"
& ./.venv/Scripts/python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'engine tests failed' }
& ./.venv/Scripts/python -m PyInstaller moshimo.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
Pop-Location

$dest = "$root/app/resources/engine"
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item -Recurse "$root/engine/dist/moshimo-engine" $dest

Push-Location "$root/app"
npm run test
if ($LASTEXITCODE -ne 0) { throw 'app tests failed' }
npx electron-vite build
npx electron-builder --win nsis --publish never
if ($LASTEXITCODE -ne 0) { throw 'electron-builder failed' }
Pop-Location
Write-Host "done: app/dist"
