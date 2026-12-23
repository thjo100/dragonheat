#!/bin/sh
# Gör en ny Raspberry Pi klar: Docker, Tailscale och appen. Går att köra igen om något avbryts.
#
#   dragonheat/egen-app/installera.sh 192.168.1.50      pumpens IP-adress
#
# Skriver aldrig över en config.toml som redan finns.
set -eu
cd "$(dirname "$0")"
stopp() { echo "$1" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || stopp "Kör som din vanliga användare, utan sudo. Skriptet frågar själv när det behövs."
case "$(dpkg --print-architecture)" in
  arm64|amd64) ;;
  *) stopp "Appen kräver ett 64-bitars system. Skriv om minneskortet med Raspberry Pi OS Lite (64-bit).";;
esac

if [ ! -f config.toml ]; then
  ip="${1:-}"
  echo "$ip" | grep -Eq '^([0-9]{1,3}\.){3}[0-9]{1,3}$' || stopp "Ange pumpens IP-adress, till exempel: $0 192.168.1.50"
  sed "s/^host = \"[^\"]*\"/host = \"$ip\"/" config.example.toml > config.toml.ny
  grep -q "^host = \"$ip\"" config.toml.ny || stopp "Kunde inte skriva in IP-adressen i config.toml."
  chmod 644 config.toml.ny   # appen i containern måste kunna läsa filen
  mv config.toml.ny config.toml
  echo "Skapade config.toml med pumpen på $ip."
fi

hamta() { # adress: laddar ner hela skriptet först, så att en avbruten nedladdning aldrig körs
  tmp=$(mktemp)
  curl -fsSL "$1" -o "$tmp" || stopp "Kunde inte hämta $1. Kontrollera internet och kör igen."
  sh "$tmp"
  rm -f "$tmp"
}
command -v docker >/dev/null || { echo "Installerar Docker ..."; hamta https://get.docker.com; }
command -v tailscale >/dev/null || { echo "Installerar Tailscale ..."; hamta https://tailscale.com/install.sh; }
id -nG "$USER" | grep -qw docker || sudo usermod -aG docker "$USER"

# Gruppen docker gäller först vid nästa inloggning, så sg behövs den här gången
sg docker -c ./uppgradera.sh

if ! tailscale status >/dev/null 2>&1; then
  echo "Öppna länken nedan i en webbläsare och logga in med samma Tailscale-konto som i mobilen."
  sudo tailscale up
fi

echo
echo "Klart. Öppna appen här:"
echo "  hemma:       http://$(hostname).local:8080"
echo "  var som helst, med Tailscale på: http://$(hostname):8080"
echo "Kom ihåg: stäng av Key expiry för $(hostname) på https://login.tailscale.com/admin/machines"
