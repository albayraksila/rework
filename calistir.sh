#!/usr/bin/env bash
# Gelistirme kolayligi: SECRET_KEY tanimli degilse bu oturum icin rastgele uretir.
set -e
cd "$(dirname "$0")"
if [ -z "${SECRET_KEY:-}" ]; then
    SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
    export SECRET_KEY
fi
exec python3 -m flask --app app run "$@"
