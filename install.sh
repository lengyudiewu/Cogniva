#!/usr/bin/env bash
# Cogniva single-user preview. The shell never reads or prints an account password.
set -Eeuo pipefail
export LC_ALL=C.UTF-8
version=v0.3.0-preview.1
checksum=f82ee795058e22d33facf5e3220e5019fbf73e9eb1748968702d2831acca5cd6
repo=https://github.com/lengyudiewu/Cogniva
dir=/opt/cogniva

die() { printf '%s\n' "$*" >&2; exit 1; }
main() {
    local domain=${1:-} archive found
    [[ $EUID == 0 ]] || die "Run with sudo bash -s -- your.domain"
    [[ $# -le 1 ]] || die "Provide one DNS name, without https:// or a path."
    if [[ -z "$domain" ]]; then
        read -r -p "域名 / Domain (example.org): " domain </dev/tty || die "Pass your domain as an argument."
    fi
    domain=${domain,,}
    [[ ${#domain} -le 253 && "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || die "Invalid domain. Example: cogniva.example.org"
    [[ $(uname -m) == x86_64 && -r /etc/os-release ]] || die "Requires Ubuntu x86-64."
    . /etc/os-release
    [[ $ID == ubuntu && ${VERSION_ID%%.*} -ge 22 ]] || die "Requires Ubuntu 22.04 or newer."
    [[ ! -L /opt && ! -L $dir ]] || die "Unexpected installation path."
    if [[ -e $dir ]]; then
        [[ -f $dir/.release && $(cat "$dir/.release") == "$version $domain" ]] || die "An existing installation or another domain occupies $dir. No files replaced."
    fi
    found=$(getent ahostsv4 "$domain" | awk '{print $1}' | sort -u) || true
    [[ -n $found ]] || die "DNS not ready. Point the A record at this server and retry."
    printf 'DNS %s → %s\n' "$domain" "$found"
    if [[ ! -e $dir ]] && command -v ss >/dev/null && [[ -n $(ss -H -ltn '( sport = :80 or sport = :443 )') ]]; then
        die "Port 80 or 443 is in use. Existing services have been left running."
    fi
    exec 9>/run/lock/cogniva-install.lock
    flock -n 9 || die "Another Cogniva installation is running."
    umask 022
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
    if ! command -v python3 >/dev/null || ! docker compose version >/dev/null 2>&1 || ! docker buildx version >/dev/null 2>&1; then
        apt-get -o Acquire::Retries=3 update
        local packages=(ca-certificates curl python3)
        if ! command -v docker >/dev/null; then packages+=(docker.io); fi
        if ! docker compose version >/dev/null 2>&1; then
            if dpkg-query -W docker-ce-cli >/dev/null 2>&1; then packages+=(docker-compose-plugin)
            else packages+=(docker-compose-v2); fi
        fi
        if ! docker buildx version >/dev/null 2>&1; then
            if dpkg-query -W docker-ce-cli >/dev/null 2>&1; then packages+=(docker-buildx-plugin)
            else packages+=(docker-buildx); fi
        fi
        apt-get -o Acquire::Retries=3 --no-remove install -y "${packages[@]}"
    fi
    unset DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME
    export COMPOSE_DISABLE_ENV_FILE=1 COMPOSE_IGNORE_ORPHANS=1
    docker info >/dev/null 2>&1 || systemctl enable --now docker
    docker compose version
    docker buildx version
    export DOCKER_BUILDKIT=1
    if [[ ! -e $dir ]]; then
        [[ -z $(docker volume ls -q --filter name='^cogniva_') ]] || die "Found Cogniva data volumes. Restore the matching installation first."
        work=$(mktemp -d /opt/.cogniva.XXXXXXXX)
        trap 'rm -f -- "$work/archive.tgz"; rmdir -- "$work" 2>/dev/null || true' EXIT
        archive=$work/archive.tgz
        curl --proto '=https' --proto-redir '=https' -fsSL --retry 4 "$repo/releases/download/$version/cogniva-linux-amd64.tar.gz" -o "$archive"
        printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check -
        mkdir -m 700 "$work/app"
        tar -xzf "$archive" -C "$work/app" --no-same-owner
        printf '%s %s\n' "$version" "$domain" >"$work/app/.release"
        mv -T "$work/app" "$dir"
    fi
    cd "$dir"
    export SITE_DOMAIN="$domain" COGNIVA_ORIGIN="https://$domain" COGNIVA_PORT=18231
    export COGNIVA_PAPERCLIP_ORIGIN="$COGNIVA_ORIGIN"
    python3 -I -B install.py
    docker compose -p cogniva -f compose.yaml -f edge.yaml up -d --no-deps ingress
    printf '正在验证 HTTPS / Checking HTTPS…\n'
    local i
    for i in {1..48}; do
        if curl -fsS --max-time 5 --resolve "$domain:443:127.0.0.1" "$COGNIVA_ORIGIN/api/health" 2>/dev/null | grep -q '"ok"' &&
           curl -fsS --max-time 5 --resolve "$domain:443:127.0.0.1" "$COGNIVA_ORIGIN/" 2>/dev/null | grep -Fq 'Cogniva'; then
            printf '知衍已就绪 / Ready   %s\n' "$COGNIVA_ORIGIN"
            printf '查看首次登录信息 / Initial login   sudo cat %s/.local/cogniva/首次登录.txt\n' "$dir"
            return
        fi
        sleep 5
    done
    die "HTTPS not ready. Check DNS, TCP 80/443 and docker logs cogniva-ingress-1. Rerun this command to resume."
}
main "$@"
