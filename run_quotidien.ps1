# Run quotidien — sources sans session uniquement.
#
# Les posts LinkedIn ne sont VOLONTAIREMENT pas ici : ils ouvrent une fenêtre
# Chrome et nécessitent une session. Un scraping du fil déclenché sans
# surveillance, à heure fixe, est précisément le motif qu'il ne faut pas
# produire. Lance `main.py posts` à la main, quand tu es devant.

$ErrorActionPreference = "Continue"
$racine = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $racine ".venv\Scripts\python.exe"
$app = Join-Path $racine "main.py"

$env:PYTHONIOENCODING = "utf-8"

Write-Output "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm') — collecte quotidienne ==="

# Toutes les sources en parallèle. LBA est ignorée si LBA_API_KEY est absente.
& $py $app tout

& $py $app report --score-min 20

Write-Output "=== terminé — digest : $(Join-Path $racine 'digest.html') ==="
