@echo off
rem Gelistirme kolayligi: SECRET_KEY tanimli degilse bu oturum icin rastgele uretir.
if "%SECRET_KEY%"=="" (
    for /f %%i in ('python -c "import secrets; print(secrets.token_hex(32))"') do set SECRET_KEY=%%i
)
python -m flask --app app run
