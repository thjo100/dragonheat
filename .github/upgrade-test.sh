#!/usr/bin/env bash
# Provar uppgradera.sh på riktigt mot ett lokalt register: uppgradera, gå tillbaka, och en trasig version.
# Väntar sig att imagen dragonheat:test redan är byggd.
set -euo pipefail
cd "$(dirname "$0")/../egen-app"
work=$(mktemp -d)
export NIBE_IMAGE=localhost:5000/dragonheat
cleanup() { (cd "$work" && docker compose down -t 1 >/dev/null 2>&1) || true; docker rm -f registry >/dev/null 2>&1 || true; }
trap cleanup EXIT
fail() { echo "FEL: $1" >&2; exit 1; }

docker run -d --name registry -p 5000:5000 registry:2 >/dev/null
for _ in $(seq 20); do curl -fs localhost:5000/v2/ >/dev/null && break; sleep 0.5; done
for v in 9.0.1 9.0.2; do
  printf 'FROM dragonheat:test\nRUN echo "__version__ = \\"%s\\"" > app/__init__.py\n' "$v" | docker build -q -t "$NIBE_IMAGE:$v" - >/dev/null
done
printf 'FROM dragonheat:test\nRUN echo "raise SystemExit(1)" > app/main.py\n' | docker build -q -t "$NIBE_IMAGE:9.0.3" - >/dev/null
docker tag "$NIBE_IMAGE:9.0.2" "$NIBE_IMAGE:latest"
for v in 9.0.1 9.0.2 9.0.3 latest; do docker push -q "$NIBE_IMAGE:$v" >/dev/null; done

cp compose.yml uppgradera.sh "$work"
printf '[pump]\nhost = "127.0.0.1"\nport = 5020\npoll_seconds = 2\n' > "$work/config.toml"
cd "$work"
running() { curl -fs localhost:8080/api/version | grep -o '[0-9.]*[0-9]' | head -1; }

./uppgradera.sh 9.0.1
[ "$(running)" = 9.0.1 ] || fail "9.0.1 kör inte"
./uppgradera.sh
[ "$(running)" = 9.0.2 ] || fail "senaste versionen kör inte"
grep -q 'från 9.0.1 till 9.0.2' <<< "$(curl -fs localhost:8080/api/events)" || fail "historiken följde inte med"
ls data/backup/nibe-*-v9.0.1.db >/dev/null || fail "säkerhetskopian saknas"
if ./uppgradera.sh 9.0.3; then fail "den trasiga versionen borde ge fel"; fi
[ "$(running)" = 9.0.2 ] || fail "gick inte tillbaka efter den trasiga versionen"
grep -qx 'NIBE_VERSION=latest' .env || fail ".env ändrades av den trasiga versionen"
if ./uppgradera.sh 9.9.9; then fail "en version som inte finns borde ge fel"; fi
[ "$(running)" = 9.0.2 ] || fail "appen stannade av en version som inte finns"
./uppgradera.sh 9.0.1
[ "$(running)" = 9.0.1 ] || fail "gick inte tillbaka till 9.0.1"
grep -qx 'NIBE_VERSION=9.0.1' .env || fail "vald version sparades inte"
echo "Uppgradering, återgång och trasig version fungerar."
