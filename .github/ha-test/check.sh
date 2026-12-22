#!/bin/sh
# Bygger en tillfällig config-mapp och låter Home Assistant själv kontrollera paketet.
# Användning: .github/ha-test/check.sh <home assistant-image>
set -eu
image="${1:-ghcr.io/home-assistant/home-assistant:stable}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
dir="$(mktemp -d)"
cp "$root/.github/ha-test/configuration.yaml" "$dir/"
cp -r "$root/homeassistant/packages" "$dir/packages"
echo 'healthchecks_nibe: https://example.com/ping' > "$dir/secrets.yaml"
docker run --rm -v "$dir:/config" "$image" \
  python -m homeassistant --script check_config --config /config --fail-on-warnings
