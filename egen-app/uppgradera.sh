#!/bin/sh
# Uppgraderar appen, eller går tillbaka till en äldre version. Kan köras på plats eller via ssh.
#
#   ./uppgradera.sh           senaste versionen
#   ./uppgradera.sh 0.3.0     just den versionen, och stanna där
#
# Inställningarna (config.toml) och historiken (data/) ligger utanför containern och rörs inte.
# Startar den nya versionen inte går skriptet tillbaka till den som kördes innan.
set -eu
cd "$(dirname "$0")"
version="${1:-latest}"
case "$version" in *[!A-Za-z0-9._-]*) echo "Ogiltigt versionsnummer: $version" >&2; exit 2;; esac
[ -f config.toml ] || { echo "config.toml saknas. Kopiera config.example.toml och fyll i den först." >&2; exit 2; }

visa() { docker compose exec -T nibe python -c "import app; print(app.__version__)" 2>/dev/null || echo "okänd"; }

echo "Hämtar version $version ..."
NIBE_VERSION="$version" docker compose pull

innan=$(docker compose ps -q nibe)
if [ -n "$innan" ]; then
  echo "Kör nu: $(visa)"
  echo "Säkerhetskopierar historiken ..."
  # Svarar inte den gamla versionen görs kopian av den nya i stället
  docker compose exec -T nibe python -m app.backup ||
    NIBE_VERSION="$version" docker compose run --rm -T nibe python -m app.backup ||
    { echo "Säkerhetskopian misslyckades, så jag avbryter. Inget är ändrat." >&2; exit 1; }
  docker tag "$(docker inspect -f '{{.Image}}' "$innan")" dragonheat:foregaende
fi

if NIBE_VERSION="$version" docker compose up -d --wait --wait-timeout 120; then
  # Spara valet först när det fungerar
  touch .env
  { grep -v '^NIBE_VERSION=' .env || true; echo "NIBE_VERSION=$version"; } > .env.ny
  mv .env.ny .env
  echo "Klart. Appen kör version $(visa)."
  exit 0
fi

echo "Den nya versionen startade inte. Så här skrev den:" >&2
docker compose logs --tail 20 nibe >&2
if [ -n "$innan" ]; then
  echo "Går tillbaka till den förra ..." >&2
  NIBE_IMAGE=dragonheat NIBE_VERSION=foregaende docker compose up -d --wait --wait-timeout 120
  echo "Appen kör version $(visa) igen." >&2
fi
exit 1
