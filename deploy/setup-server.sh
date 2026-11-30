#!/usr/bin/env bash
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
#
# Build (or rebuild) the archive's web server from the two public repositories.
# Governed by docs/architecture.md ("Serving").
#
# Ubuntu 24.04. Run as a user with sudo:
#
#   curl -fsSL https://raw.githubusercontent.com/psychosophonis/fcjarchive/main/deploy/setup-server.sh | bash -s test
#   … verify every redirect against this server's IP, move DNS, then:
#   bash /srv/fcjarchive/deploy/setup-server.sh live
#
# `test` serves plain HTTP on port 80 and asks for no certificates. Caddy
# requests one per host at start-up; before DNS points here every request
# fails, and repeated failures hit Let's Encrypt's rate limits (5 failed
# validations per host per hour). So verify first, then go `live`.
#
# Idempotent: running it again pulls both repositories, rebuilds the site,
# regenerates the config and reloads Caddy. Nothing on the server is
# hand-edited, so nothing is lost by rebuilding it from nothing.
set -euo pipefail

MODE="${1:-test}"
[[ "$MODE" == test || "$MODE" == live ]] || { echo "usage: $0 test|live" >&2; exit 2; }
ARCHIVE=/srv/fcjarchive
HISTORY=/srv/fibreculture-history

say() { printf '\n== %s\n' "$*"; }

say "swap"
# The smallest Lightsail plan has ~410 MB of memory and no swap. Serving needs
# little, but a security upgrade that installs a kernel rebuilds the boot image,
# runs out, and is killed mid-way — which happened on the first day, leaving
# dpkg "interrupted" and every later upgrade, and deploy, refused. 1 GB of swap
# gives the daily updates room; it costs disk (19 GB free), not money.
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap -q /swapfile && sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
# An upgrade interrupted before this existed leaves dpkg refusing everything.
sudo DEBIAN_FRONTEND=noninteractive dpkg --configure -a

say "packages"
if ! command -v caddy >/dev/null; then
  # Caddy's own repository: Ubuntu's package lags by several releases.
  sudo apt-get update -qq
  sudo apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https curl gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -qq
fi
sudo apt-get install -y -qq caddy git python3 unattended-upgrades
# Security updates apply themselves: the one maintenance task a static server has.
echo 'APT::Periodic::Update-Package-Lists "1"; APT::Periodic::Unattended-Upgrade "1";' \
  | sudo tee /etc/apt/apt.conf.d/20auto-upgrades >/dev/null

say "repositories"
sudo mkdir -p /srv && sudo chown "$(id -u):$(id -g)" /srv
for pair in "psychosophonis/fcjarchive $ARCHIVE" "psychosophonis/fibreculture-history $HISTORY"; do
  set -- $pair
  if [[ -d "$2/.git" ]]; then git -C "$2" pull -q --ff-only
  else git clone -q --depth 1 "https://github.com/$1.git" "$2"; fi
done

say "site"
python3 "$ARCHIVE/build/generate.py"

say "search"
# Pagefind, pinned: one static binary that writes the search indexes as plain
# files. Checked against the release's published sha256 before it is used; a
# copy is kept in source/tools/ in case the release ever disappears. If this
# step fails the sites still serve; only search is missing.
PAGEFIND_VERSION=1.6.0
PAGEFIND_SHA256=20a992fd64af2ee4fbf39b99245a1135303b6813f79af7ac72a5e27247919b07
PAGEFIND=/usr/local/bin/pagefind
if ! "$PAGEFIND" --version 2>/dev/null | grep -q "$PAGEFIND_VERSION"; then
  tgz=/tmp/pagefind.tgz
  curl -fsSL -o "$tgz" "https://github.com/CloudCannon/pagefind/releases/download/v$PAGEFIND_VERSION/pagefind_extended-v$PAGEFIND_VERSION-x86_64-unknown-linux-musl.tar.gz"
  echo "$PAGEFIND_SHA256  $tgz" | sha256sum -c --quiet
  sudo tar -xzf "$tgz" -C /usr/local/bin pagefind_extended
  sudo mv /usr/local/bin/pagefind_extended "$PAGEFIND"
fi
export PAGEFIND
python3 "$ARCHIVE/build/search.py" || echo "journal search index NOT built" >&2
# The lists' index is committed in fibreculture-history (built where memory
# allows): Pagefind needs more than this server's 412 MB for 5,635 pages and
# was killed by the kernel (2026-11-30). Built here only if it is missing.
if [[ -d "$HISTORY/lists" && ! -f "$HISTORY/lists/pagefind/pagefind-entry.json" ]]; then
  python3 "$ARCHIVE/build/search.py" --site "$HISTORY/lists" --glob '**/*.html' \
    --out "$HISTORY/lists/pagefind" || echo "lists search index NOT built" >&2
fi

say "config ($MODE)"
args=(--site-root "$ARCHIVE/site" --legacy-dir "$HISTORY/fibreculture.org")
[[ "$MODE" == test ]] && args+=(--local 80)
python3 "$ARCHIVE/build/serve.py" "${args[@]}" > /tmp/Caddyfile.new
caddy validate --config /tmp/Caddyfile.new --adapter caddyfile >/dev/null
sudo install -m 0644 /tmp/Caddyfile.new /etc/caddy/Caddyfile

# The caddy user only needs to READ the two trees.
for d in "$ARCHIVE/site" "$HISTORY/fibreculture.org" "$HISTORY/lists"; do
  sudo -u caddy test -r "$d/index.html" -o -r "$d/about.html" \
    || { echo "caddy cannot read $d" >&2; exit 1; }
done

say "caddy"
sudo systemctl enable -q caddy
sudo systemctl reload caddy 2>/dev/null || sudo systemctl restart caddy
sleep 2
systemctl is-active --quiet caddy && echo "caddy is running ($MODE)"
