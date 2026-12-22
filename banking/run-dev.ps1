# Local development server (SQLite, http://127.0.0.1:8000)
$env:LOCAL_DEV = "1"
$env:SESSION_SECRET = "dev-local-secret-change-me"
$env:DEBUG = "True"
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue

Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$venvConfig = Join-Path $PSScriptRoot ".venv\pyvenv.cfg"

if (-not (Test-Path $venvPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create the local Python virtual environment."
    }
}

if (-not (Test-Path $venvConfig)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0 -and -not (Test-Path $venvConfig)) {
        throw "Could not create the local Python virtual environment."
    }
}

& $venvPython -c "import django; import django.contrib.sessions.serializers" *> $null
$venvNeedsRepair = ($LASTEXITCODE -ne 0)

if ($venvNeedsRepair) {
    python -m pip --python $venvPython install --force-reinstall -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        throw "Could not install the banking project requirements."
    }
}

& $venvPython -c "import django; import django.contrib.sessions.serializers"
if ($LASTEXITCODE -ne 0) {
    throw "Django is not fully installed in .venv. Check the Python and pip output above."
}

& $venvPython manage.py migrate
if ($LASTEXITCODE -ne 0) {
    throw "Database migrations failed; the development server was not started."
}

& $venvPython manage.py runserver 127.0.0.1:8000
