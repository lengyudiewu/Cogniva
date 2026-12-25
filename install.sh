#!/usr/bin/env bash
# Public bootstrap. Only the terminal receives the initial login details.
set -Eeuo pipefail
export LC_ALL=C.UTF-8
version=v0.3.0-preview.4
checksum=26d3cc5d98caa79f2f76fd21e4e7ceed948a788b60d0a25b06fb47f231fe3a9e
repo=https://github.com/lengyudiewu/Cogniva
dir=/opt/cogniva
work= log= spin= label= hint= failed=1
SECONDS=0

stop_spinner() {
    if [[ -n $spin ]]; then
        kill "$spin" 2>/dev/null || :
        wait "$spin" 2>/dev/null || :
        spin=
        printf '\r\033[K'
    fi
}
finish() {
    stop_spinner
    if [[ $failed == 1 ]]; then
        printf '  ✗ %s\n    %s\n' "$label" "$hint" >&2
        if [[ -n $log ]]; then printf '    安装日志 / Log   %s\n' "$log" >&2; fi
        printf '    解决后重跑同一命令 / Fix the issue and rerun the same command.\n' >&2
    fi
    if [[ -n $work && $work == /opt/.cogniva.???????? ]]; then
        rm -rf -- "$work"
    fi
}
die() { hint=$1; exit 1; }
completed=0
meter() {
    local filled='##################' empty='------------------'
    printf '[%s%s] %3d%%' "${filled:0:completed*3}" "${empty:completed*3}" "$((completed*100/6))"
}
begin() {
    label=$1; hint=$2; bar=$(meter)
    [[ -z $log ]] || printf '\n[%s] %s\n' "$(date -u +%FT%TZ)" "$label" >>"$log"
    if [[ -t 1 && ${TERM:-xterm} != dumb ]]; then
        (
            trap - EXIT INT TERM
            i=0; frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
            while :; do
                detail=
                if [[ -n $work && -s "$work/progress" ]]; then
                    read -r detail <"$work/progress" || :
                fi
                printf '\r\033[K%s %s %s  %s  %02d:%02d' "$bar" "${frames:i++%10:1}" "$label" "$detail" "$((SECONDS/60))" "$((SECONDS%60))"
                sleep .2
            done
        ) </dev/null &
        spin=$!
    else
        printf '%s  %s\n' "$bar" "$label"
    fi
}
done_step() {
    stop_spinner
    if [[ -n $work ]]; then : >"$work/progress"; fi
    completed=$((completed+1))
    printf '%s ✓ %s\n' "$(meter)" "$label"
}
quiet() {
    "$@" </dev/null 2>&1 | sed -u -E \
        -e '/(password|secret|token|cookie|authorization|api[_-]?key|credential|密码|私钥|密钥)/Id' \
        -e 's#(https?://)[^ /]+@#\1[hidden]@#g;s#\?[^ ]+#?[hidden]#g' >>"$log"
}
public_ip() {
    python3 -I -B -c 'import ipaddress,sys
try: ip=ipaddress.IPv4Address(sys.stdin.read(65).strip())
except ValueError: sys.exit(1)
if not ip.is_global or ip.is_multicast: sys.exit(1)
print(ip)'
}
domain_ok() {
    [[ ${#1} -le 253 && $1 =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]]
}
main() {
    local domain= prior= answer= archive ip service i
    [[ $EUID == 0 && $# == 0 ]] || { echo '请使用 / Use sudo bash'; exit 1; }
    [[ -t 1 || -t 2 ]] || { echo '请在服务器交互终端安装 / Run in an interactive terminal.'; exit 1; }
    trap finish EXIT
    trap 'exit 130' INT TERM
    printf '\n  知衍  Cogniva   %s\n\n' "$version"
    begin '检查系统 / System' '请使用 Ubuntu 22.04+ x86-64 / Ubuntu x86-64 required.'
    [[ $(uname -m) == x86_64 && -r /etc/os-release ]] || exit 1
    . /etc/os-release
    [[ $ID == ubuntu && ${VERSION_ID%%.*} -ge 22 ]] || exit 1
    [[ ! -L /opt && ! -L $dir ]] || die '安装路径异常 / Unexpected installation path.'
    exec 9>/run/lock/cogniva-install.lock
    flock -n 9 || die '已有安装在运行 / Installation already running.'
    if [[ -e $dir ]]; then
        [[ -f $dir/.release && ! -L $dir/.release ]] || die '目录已占用，未覆盖 / Existing installation left intact.'
        read -r prior domain <"$dir/.release"
        [[ $prior == "$version" || $prior == v0.3.0-preview.[23] ]] || die '版本不匹配 / Check the installed version.'
    elif command -v ss >/dev/null && [[ -n $(ss -H -ltn '( sport = :80 or sport = :443 )') ]]; then
        die '端口 80 或 443 已占用 / Free TCP ports 80 and 443.'
    fi
    umask 077
    log=$(mktemp /var/log/cogniva-install.XXXXXXXX)
    work=$(mktemp -d /opt/.cogniva.XXXXXXXX)
    done_step
    if [[ $prior == v0.3.0-preview.[23] ]]; then
        read -r -p "检测到旧版。保留数据和域名并更新？服务将短暂重启 / Update and restart? [y/N] " answer </dev/tty
        if [[ $answer != [yY] ]]; then failed=0; echo '  已取消 / Cancelled'; return; fi
    fi
    umask 022
    unset DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l COMPOSE_DISABLE_ENV_FILE=1 COMPOSE_IGNORE_ORPHANS=1 DOCKER_BUILDKIT=1
    begin '准备运行环境 / Docker' '请检查软件源和 Docker 服务 / Check apt and Docker.'
    if ! command -v python3 >/dev/null || ! docker compose version >/dev/null 2>&1 || ! docker buildx version >/dev/null 2>&1; then
        quiet apt-get -o Acquire::Retries=3 update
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
        quiet apt-get -o Acquire::Retries=3 --no-remove install -y "${packages[@]}"
    fi
    docker info >/dev/null 2>&1 || quiet systemctl enable --now docker
    quiet docker compose version
    quiet docker buildx version
    done_step
    begin '识别访问地址 / Network' '请检查公网 IPv4 和网络 / Check public IPv4 connectivity.'
    if [[ -z $domain ]]; then
        for service in https://api.ipify.org https://checkip.amazonaws.com; do
            if ip=$(curl -4fsS --max-time 8 --noproxy '*' "$service" 2>>"$log" | public_ip); then
                domain=$ip; break
            fi
        done
    fi
    if [[ -z $domain ]]; then
        stop_spinner
        read -r -p "无法识别公网 IP，请输入公网 IPv4 或已解析的域名 / Public IPv4 or DNS name  " domain </dev/tty
        domain=${domain,,}
    fi
    if public_ip <<<"$domain" >/dev/null; then
        export SITE_TYPE=ip
    elif domain_ok "$domain"; then
        export SITE_TYPE=dns
    else
        die '无效的公网地址 / Invalid address.'
    fi
    done_step
    begin '下载并校验知衍 / Package' '请检查 GitHub 连接与磁盘空间 / Check GitHub access and disk space.'
    if [[ $prior != "$version" ]]; then
        if [[ -z $prior ]]; then
            [[ -z $(docker volume ls -q --filter name='^cogniva_') ]] || die '检测到已有数据卷，请先恢复原目录 / Restore the matching installation.'
        fi
        archive=$work/archive.tgz
        quiet curl --proto '=https' --proto-redir '=https' -fsSL --retry 4 "$repo/releases/download/$version/cogniva-linux-amd64.tar.gz" -o "$archive"
        printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check --status - || die '安装包校验未通过 / Checksum mismatch.'
        mkdir -m 700 "$work/app"
        quiet tar -xzf "$archive" -C "$work/app" --no-same-owner
        printf '%s %s\n' "$version" "$domain" >"$work/app/.release"
        if [[ -n $prior ]]; then
            hint='请检查旧版文件或备份目录 / Check the previous files or backup directory.'
            quiet python3 -I -B "$work/app/ops/upgrade.py" "$dir"
        else
            mv -T "$work/app" "$dir"
        fi
    fi
    cd "$dir"
    done_step
    export SITE_DOMAIN="$domain" COGNIVA_ORIGIN="https://$domain" COGNIVA_PORT=18231
    export COGNIVA_PAPERCLIP_ORIGIN="$COGNIVA_ORIGIN" COGNIVA_PROGRESS="$work/progress"
    begin '部署基础服务 / Services' '检查网络、磁盘和服务日志 / Check the log, disk space and registry access.'
    if ! quiet python3 -I -B install.py; then
        if [[ -s "$work/progress" ]]; then
            read -r service <"$work/progress" || :
            label="$label · $service"
        fi
        if grep -qi "no space left on device" "$log"; then
            hint='磁盘空间不足 / Free up disk space.'
        elif grep -qiE 'timeout|timed out|temporary failure in name resolution' "$log"; then
            hint='下载或连接超时，请检查网络和 DNS / Check network and DNS.'
        fi
        exit 1
    fi
    done_step
    begin '配置安全访问 / HTTPS' '检查公网 IP、DNS 及 80/443 入站规则 / Check public IP, DNS and TCP 80/443.'
    quiet docker compose -p cogniva -f compose.yaml -f edge.yaml up -d --no-deps ingress
    for i in {1..48}; do
        if curl --noproxy '*' -fsS --max-time 5 --connect-to "$domain:443:127.0.0.1:443" "$COGNIVA_ORIGIN/api/health" 2>>"$log" | grep -q '"ok"' &&
           curl --noproxy '*' -fsS --max-time 5 --connect-to "$domain:443:127.0.0.1:443" "$COGNIVA_ORIGIN/" 2>>"$log" | grep -Fq 'Cogniva'; then
            done_step
            label='首次登录 / Sign in'
            hint='查看登录信息 / Run sudo python3 /opt/cogniva/install.py login-info'
            printf '\n  知衍已就绪 / Ready     %02d:%02d\n\n' "$((SECONDS/60))" "$((SECONDS%60))"
            python3 -I -B install.py login-info >/dev/tty
            failed=0
            return
        fi
        sleep 5
    done
    exit 1
}
main "$@"
