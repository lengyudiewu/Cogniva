#!/usr/bin/env bash
# Public bootstrap. Only the terminal receives the initial login details.
set -Eeuo pipefail
export LC_ALL=C.UTF-8
version=v0.3.0-preview.13
checksum=2228a1cad851b9167619be818e6339a597e6d4dd7e4c8ccddef343edf555262b
repo=https://github.com/lengyudiewu/Cogniva
dir=/opt/cogniva
work= log= spin= label= hint= failed=1
SECONDS=0

stop_spinner() {
    if [[ -n $spin ]]; then
        kill "$spin" 2>/dev/null || :
        wait "$spin" 2>/dev/null || :
        spin=
        printf '\r\033[J'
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
finished=()
meter() {
    local pct=$1 filled='################' empty='----------------'
    printf '[%s%s] %3d%%' "${filled:0:pct*16/100}" "${empty:pct*16/100}" "$pct"
}
checkpoint() {
    if [[ -n $work ]]; then printf '%s|%s\n' "$1" "${2:-}" >"$work/progress"; fi
}
display() {
    local current=$1 detail=$2 total i frame row
    local -a lines
    IFS='|' read -r -a lines <<<"$detail"
    total=$(((100*completed+current)/6))
    if [[ -t 1 && ${TERM:-xterm} != dumb ]]; then
        frame=$(printf '\r\033[K总进度 / Total                %s  %d/6' "$(meter "$total")" "$completed"
            for ((i=0;i<completed;i++)); do
                printf '\n\r\033[K%d. %s  %s ✓' "$((i+1))" "${finished[i]}" "$(meter 100)"
            done
            if ((completed<6)); then
                printf '\n\r\033[K%d. %s  %s  %02d:%02d\033[J' "$((completed+1))" "$label" "$(meter "$current")" "$((SECONDS/60))" "$((SECONDS%60))"
                for row in "${lines[@]}"; do printf '\n\r    %s' "$row"; done
                if ((${#lines[@]})); then printf '\r\033[%dA' "${#lines[@]}"; fi
            fi)
        printf '\033[%dA%s' "$((completed<6?completed+1:6))" "$frame"
    else
        printf '总进度 / Total                %s  %d/6\n' "$(meter "$total")" "$completed"
    fi
}
begin() {
    label=$1; hint=$2
    [[ -z $log ]] || printf '\n[%s] %s\n' "$(date -u +%FT%TZ)" "$label" >>"$log"
    if [[ -t 1 && ${TERM:-xterm} != dumb ]]; then
        printf '\n'
        (
            trap - EXIT INT TERM
            i=0; frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'; current=0; detail=
            while :; do
                if [[ -n $work && -s "$work/progress" ]] && IFS='|' read -r pct note <"$work/progress" && [[ $pct =~ ^[0-9]{1,2}$ ]]; then
                    current=$pct; detail=$note
                fi
                display "$current" "${frames:i++%10:1} ${detail}"
                sleep .3

            done
        ) </dev/null &
        spin=$!
    else
        display 0 ''
        printf '%d. %s  %s\n' "$((completed+1))" "$label" "$(meter 0)"
    fi
}
done_step() {
    stop_spinner
    if [[ -n $work ]]; then : >"$work/progress"; fi
    finished+=("$label")
    completed=$((completed+1))
    if [[ -t 1 && ${TERM:-xterm} != dumb ]]; then
        if ((completed==6)); then display 0 ''; printf '\n'; fi
    else
        printf '%d. %s  %s ✓\n' "$completed" "$label" "$(meter 100)"
        if ((completed==6)); then display 0 ''; fi
    fi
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
valid_port() {
    [[ $1 =~ ^[1-9][0-9]{0,4}$ ]] && (( $1 <= 65535 ))
}
port_free() {
    python3 -IB -c '
import errno,socket,sys
addresses=[(socket.AF_INET,"127.0.0.1")] if sys.argv[2]=="local" else [(socket.AF_INET,"0.0.0.0"),(socket.AF_INET6,"::")]
for family,addr in addresses:
    try:
        with socket.socket(family) as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            if family==socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,1)
            sock.bind((addr,int(sys.argv[1])))
    except OSError as exc:
        if exc.errno==errno.EADDRINUSE:sys.exit(1)
        if family==socket.AF_INET6 and exc.errno in (errno.EAFNOSUPPORT,errno.EADDRNOTAVAIL):continue
        sys.exit(2)
' "$1" "$2"
}
choose_port() {
    local protocol=$1 candidate=$2 other=$3 reserved=$4 rc
    while :; do
        if valid_port "$candidate" && [[ $protocol != local || $candidate -ge 1024 ]] && [[ $candidate != "$other" && $candidate != "$reserved" ]]; then
            if port_free "$candidate" "$protocol"; then printf '%s\n' "$candidate"; return; else rc=$?; fi
            [[ $rc == 1 ]] || return 1
        fi
        printf '  %s 端口 %s 已占用或不可用，请输入其他端口 / Choose another %s port: ' "$protocol" "$candidate" "$protocol" >/dev/tty
        IFS= read -r candidate </dev/tty || return 1
    done
}
access_ports() {
    local http=80 https=443 internal=18231 extra= saved=
    if [[ ! $prior ]]; then
        http=$(choose_port HTTP 80 443 18231) || die '无法选择 HTTP 端口 / Cannot select HTTP port.'
        https=$(choose_port HTTPS 443 "$http" 18231) || die '无法选择 HTTPS 端口 / Cannot select HTTPS port.'
        internal=$(choose_port local 18231 "$http" "$https") || die '无法选择内部端口 / Cannot select local port.'
    elif [[ -e $dir/.access-ports || -L $dir/.access-ports ]]; then
        [[ -f $dir/.access-ports && ! -L $dir/.access-ports ]] || die '端口配置异常 / Invalid port configuration.'
        read -r http https internal extra <"$dir/.access-ports" || die '端口配置不完整 / Incomplete port configuration.'
    elif [[ -f $dir/.local/instance.json ]]; then
        saved=$(python3 -IB -c '
import json,sys
from urllib.parse import urlsplit
with open(sys.argv[1]) as f: state=json.load(f)
print(state.get("httpPort",80), state.get("httpsPort",urlsplit(state.get("origin","")).port or 443), state.get("port",18231))
' "$dir/.local/instance.json") || die '无法读取端口配置 / Cannot read port configuration.'
        read -r http https internal extra <<<"$saved"
    fi
    valid_port "$http" && valid_port "$https" && valid_port "$internal" &&
        [[ -z $extra && $http != "$https" && $internal != "$http" && $internal != "$https" && $internal -ge 1024 ]] ||
        die '端口配置异常 / Invalid port configuration.'
    export COGNIVA_HTTP_PORT="$http" COGNIVA_HTTPS_PORT="$https" COGNIVA_PORT="$internal"
}
site_command() {
    docker compose -p cogniva -f compose.yaml exec -T web python -IB /app/ops/public_site.py "$1" </dev/null
}
probe_address() {
    local authority
    case "$current_url" in
        https://*) public_port=$COGNIVA_HTTPS_PORT; default_port=443 ;;
        http://*) public_port=$COGNIVA_HTTP_PORT; default_port=80 ;;
        *) return 1 ;;
    esac
    authority=${current_url#*://}
    public_host=${authority%%:*}
    [[ $public_host == "$domain" ]] || domain_ok "$public_host" || return 1
    if [[ $public_port == "$default_port" ]]; then
        [[ $authority == "$public_host" || $authority == "$public_host:$public_port" ]]
    else
        [[ $authority == "$public_host:$public_port" ]]
    fi
}
certificate_limit() {
    docker compose -p cogniva -f compose.yaml -f edge.yaml logs --no-log-prefix --tail 80 ingress 2>/dev/null |
        python3 -IB -c '
import sys,json,re,datetime as dt
for line in reversed(sys.stdin.readlines()):
    try: entry=json.loads(line)
    except ValueError: continue
    if not isinstance(entry,dict) or entry.get("logger")!="tls.obtain": continue
    error=str(entry.get("error") or "")
    if entry.get("identifier")!=sys.argv[1] and not error.startswith("["+sys.argv[1]+"]"): continue
    if not error:
        if "obtained" in entry.get("msg",""): break
        continue
    if "rateLimited" not in error and not re.search(r"\b429\b",error):
        print("ACME 签发失败 / Certificate issuance failed")
        break
    match=re.search(r"retry after (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC",error)
    if match:
        when=dt.datetime.fromisoformat(match[1]+"+00:00")
        if when>dt.datetime.now(dt.timezone.utc):
            print("ACME 429 · Retry after "+match[1]+" UTC / 北京时间 "+(when+dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S"))
        break
    print("ACME 429 · 签发限流，请稍后重试 / Rate limited, retry later")
    break
' "${public_host:-$domain}"
}
main() {
    local domain= prior= archive ip service i pending=
    [[ $EUID == 0 && $# == 0 ]] || { echo '请使用 / Use sudo bash'; exit 1; }
    [[ -t 1 || -t 2 ]] || { echo '请在服务器交互终端安装 / Run in an interactive terminal.'; exit 1; }
    trap finish EXIT
    trap 'exit 130' INT TERM
    printf '\n  知衍  Cogniva   %s\n\n' "$version"
    begin '检查系统 / System        ' '请使用 Ubuntu 22.04+ x86-64 / Ubuntu x86-64 required.'
    [[ $(uname -m) == x86_64 && -r /etc/os-release ]] || exit 1
    . /etc/os-release
    [[ $ID == ubuntu && ${VERSION_ID%%.*} -ge 22 ]] || exit 1
    [[ ! -L /opt && ! -L $dir ]] || die '安装路径异常 / Unexpected installation path.'
    exec 9>/run/lock/cogniva-install.lock
    flock -n 9 || die '已有安装在运行 / Installation already running.'
    if [[ -e $dir ]]; then
        [[ -f $dir/.release && ! -L $dir/.release ]] || die '目录已占用，未覆盖 / Existing installation left intact.'
        read -r prior domain <"$dir/.release"
        [[ $prior == "$version" || $prior == v0.3.0-preview.12 || $prior == v0.3.0-preview.11 || $prior == v0.3.0-preview.10-r2 || $prior == v0.3.0-preview.10 || $prior == v0.3.0-preview.[234567] ]] || die '版本不匹配 / Check the installed version.'
    fi
    umask 077
    log=$(mktemp /var/log/cogniva-install.XXXXXXXX)
    work=$(mktemp -d /opt/.cogniva.XXXXXXXX)
    done_step
    local package_ready=0
    if [[ $prior == "$version" && $(sed -n '2p' "$dir/.release") == "$checksum" ]]; then
        package_ready=1
    fi
    unset DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME
    if [[ -z $prior ]]; then
        pending=ip
    elif [[ -e $dir/.https-pending || -L $dir/.https-pending ]]; then
        [[ -f $dir/.https-pending && ! -L $dir/.https-pending ]] || die 'HTTPS 接续标记异常。'
        pending=$(cat "$dir/.https-pending")
        case "$pending" in
            first-ip|ip|choose|auto|import) ;;
            *" "*) domain_ok "${pending% *}" && [[ ${pending#* } =~ ^(auto|import)$ ]] || die 'HTTPS 接续标记异常。' ;;
            *) die '无法识别 HTTPS 接续标记。' ;;
        esac
    fi
    umask 022
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l COMPOSE_DISABLE_ENV_FILE=1 COMPOSE_IGNORE_ORPHANS=1 DOCKER_BUILDKIT=1
    begin '准备运行环境 / Docker    ' '请检查软件源和 Docker 服务 / Check apt and Docker.'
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
        checkpoint 35
        quiet apt-get -o Acquire::Retries=3 --no-remove install -y "${packages[@]}"
    fi
    checkpoint 75
    docker info >/dev/null 2>&1 || quiet systemctl enable --now docker
    quiet docker compose version
    checkpoint 90
    quiet docker buildx version
    if [[ -n $prior && -n $pending ]]; then
        # A live site must never be replaced by an unconfirmed setup.
        local status
        status=$(docker ps -a --filter label=com.docker.compose.project=cogniva --filter label=com.docker.compose.service=ingress --format '{{.State}}') ||
            die '无法核对 HTTPS 入口状态，请检查 Docker。'
        if [[ -n $status && $status != created ]]; then pending=; fi
    fi
    done_step
    begin '识别访问地址 / Network   ' '请检查公网 IPv4 和网络 / Check public IPv4 connectivity.'
    if [[ -n $pending ]] && ! public_ip <<<"$domain" >/dev/null; then domain=; fi
    if [[ -z $domain ]]; then
        for service in https://api.ipify.org https://checkip.amazonaws.com; do
            if ip=$(curl -4fsS --max-time 8 --noproxy '*' "$service" 2>>"$log" | public_ip); then
                domain=$ip; break
            fi
        done
    fi
    [[ -n $domain ]] || die '未能识别公网 IPv4，请检查网络后重试 / Cannot detect public IPv4. Check connectivity and retry.'
    checkpoint 70
    if public_ip <<<"$domain" >/dev/null; then
        export SITE_TYPE=ip
    elif [[ -z $pending ]] && domain_ok "$domain"; then
        export SITE_TYPE=dns
    else
        die '无效的公网地址 / Invalid address.'
    fi
    done_step
    access_ports
    begin '下载并校验知衍 / Package ' '请检查 GitHub 连接与磁盘空间 / Check GitHub access and disk space.'
    if [[ $package_ready == 0 ]]; then
        if [[ -z $prior ]]; then
            local volumes
            volumes=$(docker volume ls -q --filter name='^cogniva_') || die '无法核对已有数据卷。'
            [[ -z $volumes ]] || die '检测到已有数据卷，请先恢复原目录 / Restore the matching installation.'
        fi
        archive=$work/archive.tgz
        quiet curl --proto '=https' --proto-redir '=https' -fsSL --retry 4 "$repo/releases/download/$version/cogniva-linux-amd64-r13.tar.gz" -o "$archive"
        checkpoint 65
        printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check --status - || die '安装包校验未通过 / Checksum mismatch.'
        mkdir -m 700 "$work/app"
        checkpoint 75
        quiet tar -xzf "$archive" -C "$work/app" --no-same-owner
        printf '%s %s\n%s\n' "$version" "$domain" "$checksum" >"$work/app/.release"
        checkpoint 90
        if [[ -n $prior ]]; then
            hint='请检查旧版文件或备份目录 / Check the previous files or backup directory.'
            quiet python3 -I -B "$work/app/ops/upgrade.py" "$dir"
        else
            printf '%s %s %s\n' "$COGNIVA_HTTP_PORT" "$COGNIVA_HTTPS_PORT" "$COGNIVA_PORT" >"$work/app/.access-ports"
            printf 'first-ip\n' >"$work/app/.https-pending"
            mv -T "$work/app" "$dir"
        fi
    fi
    cd "$dir"
    done_step
    if [[ -n $pending ]]; then
        printf '%s %s\n%s\n' "$version" "$domain" "$checksum" >"$work/release"
        mv -T "$work/release" .release
    fi
    export SITE_DOMAIN="$domain" COGNIVA_SITE=1 COGNIVA_ORIGIN="https://$domain"
    if [[ $COGNIVA_HTTPS_PORT != 443 ]]; then export COGNIVA_ORIGIN="$COGNIVA_ORIGIN:$COGNIVA_HTTPS_PORT"; fi
    export COGNIVA_PAPERCLIP_ORIGIN="$COGNIVA_ORIGIN" COGNIVA_PROGRESS="$work/progress"
    begin '部署基础服务 / Services  ' '检查网络、磁盘和服务日志 / Check the log, disk space and registry access.'
    if ! quiet python3 -I -B install.py; then
        if [[ -s "$work/progress" ]]; then
            IFS='|' read -r _ service <"$work/progress" || :
            label="$label · ${service%%|*}"
        fi
        if grep -qi "no space left on device" "$log"; then
            hint='磁盘空间不足 / Free up disk space.'
        elif grep -qiE 'timeout|timed out|temporary failure in name resolution' "$log"; then
            hint='下载或连接超时，请检查网络和 DNS / Check network and DNS.'
        fi
        exit 1
    fi
    done_step
    local -a edge=(docker compose -p cogniva -f compose.yaml -f edge.yaml)
    begin '检查访问入口 / Access    ' "请检查公网 IP、DNS 和端口 $COGNIVA_HTTP_PORT/$COGNIVA_HTTPS_PORT / Check IP, DNS and mapped ports."
    if [[ -f .access-ports ]]; then mv -T .access-ports "$work/ports-saved"; fi
    checkpoint 10 '启动访问入口'
    quiet "${edge[@]}" up -d --no-deps ingress certificates ||
        die '入口启动失败，请检查容器状态和端口占用。'
    local code timing result rc stage path marker target attempt current_url public_host public_port default_port
    local eligible=0 tls_since=-1 fallback=
    current_url=$(site_command origin) || die '无法读取当前访问地址 / Cannot read site URL.'
    probe_address || die '访问地址与端口配置不一致 / Check the site URL and ports.'
    if [[ $current_url == "$COGNIVA_ORIGIN" && $SITE_TYPE == ip && -f .https-pending && $(cat .https-pending) == first-ip ]]; then
        eligible=1
    fi
    local -a probe=(curl -q --noproxy '*' -sS --max-time 6 -o "$work/probe" -w '%{http_code} %{time_appconnect}')
    local retry deadline=$((SECONDS+300))
    stage=1
    checkpoint 25 "检查访问地址和后端"
    for ((i=1; ;i++)); do
        attempt="第 $i 次 · 剩余等待 $((deadline-SECONDS>0?deadline-SECONDS:0)) 秒"
        if ((stage==1)); then
            path=/api/health; marker='"ok"'; target='后端健康检查'
        else
            path=/; marker='Cogniva'; target='首页检查'
        fi
        rc=0
        result=$("${probe[@]}" --connect-to "$public_host:$public_port:127.0.0.1:$public_port" "$current_url$path" 2>>"$log") || rc=$?
        read -r code timing <<<"$result"
        # A completed TLS handshake, even with a stalled backend, ends fallback eligibility.
        if ((eligible)) && [[ $code =~ ^[1-5][0-9][0-9]$ || $timing =~ [1-9] ]]; then
            mv -T .https-pending "$work/tls-negotiated"
            eligible=0
        fi
        if ((rc)); then
            case $rc in
                7) hint="本机 $public_port 未接通，请检查入口容器。" ;;
                35|60) hint="等待证书或 TLS 校验 (curl $rc)，请检查入口日志。" ;;
                28) hint="$target 超时 (curl 28)，请检查入口和后端状态。" ;;
                *) hint="$target 连接失败 (curl $rc)。" ;;
            esac
            if [[ $stage == 1 && $current_url == https://* &&
                  ( $rc == 35 || $rc == 60 || ( $rc == 28 && $timing =~ ^0([.]0+)?$ ) ) ]]; then
                # Give a restarting HTTPS site a second handshake before trusting old issuer logs.
                if ((i==1 && !eligible)); then sleep 2; continue; fi
                if ((tls_since<0 || rc==28)); then tls_since=$SECONDS; fi
                retry=$(certificate_limit) || retry=
                if [[ -n $retry ]] || ((rc!=28 && SECONDS-tls_since>=90)); then
                    hint=${retry:-'TLS 握手持续失败 / TLS handshake failed repeatedly.'}
                    printf '%s\n' "$hint" >>"$log"
                    ((eligible)) || exit 1
                    current_url=$(site_command initial-http) || die '无法切换 HTTP，请检查入口状态 / HTTP switch failed.'
                    [[ $current_url == http://* ]] && probe_address || die 'HTTP 地址异常 / Invalid HTTP URL.'
                    mv -T .https-pending "$work/http-selected"
                    eligible=0
                    fallback=$hint
                    checkpoint 25 'HTTPS 暂不可用，正在验证 HTTP / Checking HTTP'
                    deadline=$((SECONDS+120))
                    continue
                fi
            else
                tls_since=-1
            fi
            checkpoint "$((stage==1?25:85))" "$attempt|$hint"
        elif [[ $code != 200 ]] || ! grep -Fq "$marker" "$work/probe"; then
            hint="入口已通，$target 未通过 (HTTP $code)。"
            checkpoint "$((stage==1?60:85))" "$attempt · $hint"
        elif ((stage==1)); then
            stage=2
            checkpoint 85 '后端正常，正在检查首页'
            continue
        else
            done_step
            if [[ -f .https-pending ]]; then mv -T .https-pending "$work/https-complete"; fi
            if [[ -n $fallback ]]; then printf '\n  %s\n  已启用 HTTP，请在服务器设置中重试 HTTPS。 / HTTP enabled. Retry HTTPS in server settings.\n' "$fallback"; fi
            if [[ $COGNIVA_HTTP_PORT != 80 ]]; then printf '  自动签发与续期需将公网 TCP 80 转发到本机 %s / Forward public TCP 80 to this port for automatic certificates.\n' "$COGNIVA_HTTP_PORT"; fi
            label='登录 / Sign in'
            hint='查看登录信息 / Run sudo python3 /opt/cogniva/install.py login-info'
            printf '\n  知衍已就绪 / Ready     %02d:%02d\n\n' "$((SECONDS/60))" "$((SECONDS%60))"
            python3 -I -B install.py login-info >/dev/tty
            failed=0
            return
        fi
        printf '%s %s\n' "$attempt" "$hint" >>"$log"
        if ((SECONDS>=deadline)); then break; fi
        sleep 5
    done
    exit 1
}
main "$@"
