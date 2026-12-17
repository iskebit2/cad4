# D:\Program\cad4\sync_to_drive.ps1

$SOURCE    = "D:\Program\cad4"
$FOLDER_ID = "1QSsWEhLtSO81rIXODLdeZtvllTl4r_GL"
$RCLONE    = "D:\Program\tools\rclone\rclone.exe"

Write-Host "[Sync] $SOURCE -> Google Drive (cad4) baslatiliyor..." -ForegroundColor Cyan

# Rclone kontrolu
if (-not (Test-Path $RCLONE)) {
    throw "rclone.exe bulunamadi: $RCLONE"
}

# Senkronizasyon
& $RCLONE sync $SOURCE "gdrive:" `
    --drive-root-folder-id $FOLDER_ID `
    --exclude ".git/**" `
    --exclude ".venv/**" `
    --exclude "venv/**" `
    --exclude "**/__pycache__/**" `
    --exclude "*.pyc" `
    --exclude "logs/**" `
    --exclude "*.save_tmp*" `
    --transfers 8 `
    --fast-list `
    --stats-one-line `
    -v

$EXIT_CODE = $LASTEXITCODE

if ($EXIT_CODE -eq 0) {
    Write-Host "[Sync] Tamamlandi!" -ForegroundColor Green
} else {
    Write-Host "[Sync] Hata olustu (Kod: $EXIT_CODE)" -ForegroundColor Red
    exit $EXIT_CODE
}