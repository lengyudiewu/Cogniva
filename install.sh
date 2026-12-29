#!/usr/bin/env bash
# Public bootstrap. Only the terminal receives the initial login details.
set -Eeuo pipefail
case "${COGNIVA_LANG:-${LC_ALL:-${LANG:-}}}" in
    en|en_*) lang=en ;;
    *) lang=zh ;;
esac
export COGNIVA_LANG=$lang LC_ALL=C.UTF-8
version=v0.3.0-preview.17
checksum=2f4f441d9672f9873f29952fc3d39d5a79ed265a7a965f1416961c06fe9bb74f
repo=https://github.com/lengyudiewu/Cogniva
dir=/opt/cogniva
work= log= watcher= label= hint= failed=1
SECONDS=0

msg() {
    if [[ $lang == en ]]; then printf '%s' "$2"; else printf '%s' "$1"; fi
}
stop_view() {
    if [[ -n $watcher ]]; then
        kill -TERM "$watcher" 2>/dev/null || :
        if ! wait "$watcher" 2>/dev/null && [[ -t 1 && ${TERM:-} != dumb ]]; then
            printf '\033[?25h\n'
        fi
        watcher=
    fi
}
finish() {
    if [[ ${boot_tty:-0} == 1 && -z $watcher && $failed == 1 ]]; then printf '\033[?25h\n'; fi
    stop_view
    if [[ $failed == 1 ]]; then
        printf '  ✗ %s\n    %s\n' "$label" "$hint" >&2
        if [[ -n $log ]]; then printf '    %s  %s\n' "$(msg 安装日志 'Installation log')" "$log" >&2; fi
        printf '    %s\n' "$(msg '解决后重跑同一命令。' 'Fix the issue and rerun the same command.')" >&2
    fi
    if [[ -n $work && $work == /opt/.cogniva.???????? ]]; then
        rm -rf -- "$work"
    fi
}
die() { hint=$(msg "$1" "$2"); exit 1; }
# Before the package exists, match the column stops in install_view._parent.
bootstrap_line() {
    local i=$1 text=$2 done=$3 w=$4 size=20 col=20 gap='  ' bar status
    local tick=${5:-} pct=${6:-} phase=${7:-} extra=${8:-}
    local short=('' System Runtime Address Cogniva)
    [[ $lang != en ]] || col=28
    if ((w<64)); then
        gap=' '; size=8
        if ((w<38)); then size=5; fi
        if ((w<33)); then size=3; fi
        if ((col>w-size-11)); then col=$((w-size-11)); fi
    fi
    if [[ $lang == en ]] && ((3+${#text}>col)); then text=${short[i]}; fi
    local cells=${#text}
    [[ $lang == en ]] || cells=$((cells*2))
    if ((col<3+cells)); then
        if [[ $lang == en ]]; then text=${text:0:col-3}; cells=${#text}
        else text=${text:0:(col-3)/2}; cells=$((${#text}*2)); fi
    fi
    if ((done)); then bar='████████████████████'; status=$(msg 已完成 Done)
    else bar='····················'; status=$(msg 运行中 Running); fi
    if [[ $tick ]]; then
        local pos end=$((size-1)) fill room=$((w-col-size-2-2*${#gap}))
        if [[ $phase ]]; then status=$phase; fi
        if [[ $status == Download && $room -lt 8 ]]; then status=Pull; fi
        fill=0
        if [[ $pct ]]; then
            fill=$((size*pct/100))
            local solid='████████████████████'
            bar="${solid:0:fill}${bar:fill}"
            if ((room>=14)); then status+=" $pct%"; else status="$pct%"; fi
        fi
        if ((fill<end)); then
            end=$((end-fill))
            pos=$((tick%(2*end)))
            if ((pos>end)); then pos=$((2*end-pos)); fi
            pos=$((pos+fill))
            bar="${bar:0:pos}●${bar:pos+1}"
        fi
        if [[ $extra ]]; then
            local available=$((room-${#status}-2))
            if [[ $lang != en ]]; then available=$((available-3)); fi
            if ((available<${#extra})); then extra=${extra%%  *}; fi
            if ((available>=${#extra})); then status+="  $extra"; fi
        fi
    fi
    printf '%d. %s%*s%s[%s]%s%s' "$i" "$text" "$((col-3-cells))" '' "$gap" "${bar:0:size}" "$gap" "$status"
}
bootstrap_title() {
    local title
    title=$(msg '知衍 Cogniva · 正在安装' 'Cogniva · Installing')
    if ((boot_width<30)); then title=$(msg 正在安装 Installing); fi
    printf '%s  %02d:%02d' "$title" "$((SECONDS/60))" "$((SECONDS%60))"
}
begin() {
    boot_step=$1
    label=$(msg "$2" "$3")
    hint=$(msg "$4" "$5")
    [[ -z $log ]] || printf '\n[%s] %s\n' "$(date -u +%FT%TZ)" "$label" >>"$log"
    if (($1<=5)); then
        if (($1==1)); then
            boot_width=79
            boot_tty=0
            if [[ -t 1 && ${TERM:-} != dumb ]]; then
                boot_tty=1
                # With piped stdin, sudo-rs can stop stty before the first progress line.
                local cols
                cols=$(tput cols <&2 2>/dev/null || :)
                if [[ $cols =~ ^[0-9]+$ ]] && ((cols>24)); then
                    boot_width=$((cols-1))
                fi
                printf '\033[?25l'
            fi
            bootstrap_title
            printf '\n'
        elif ((boot_tty)); then
            local up=$(($1-1))
            printf '\r\033[%dA%s\033[K\r\033[%dB%s\033[K\r' "$up" "$(bootstrap_title)" "$up" \
                "$(bootstrap_line "$up" "$boot_label" 1 "$boot_width")"
            if (($1<5)); then printf '\n'; fi
        fi
        if (($1<=4)); then
            boot_label=$label
            bootstrap_line "$1" "$label" 0 "$boot_width"
            if ((!boot_tty)); then printf '\n'; fi
        fi
    fi
}
checkpoint() {
    python3 -IB -c 'import json,sys
data={"step":9,"note":sys.argv[1]}
if sys.argv[2]=="done": data["complete"]=True
print(json.dumps(data))' "$1" "${2:-}" >"$work/progress.tmp"
    mv -T "$work/progress.tmp" "$work/progress"
}
logged() {
    "$@" </dev/null 2>&1 | sed -u -E \
        -e '/(password|secret|token|cookie|authorization|api[_-]?key|credential|密码|私钥|密钥)/Id' \
        -e 's#(https?://)[^ /]+@#\1[hidden]@#g;s#\?[^ ]+#?[hidden]#g' >>"$log"
}
bootstrap_wait() {
    local tick=0 rc last=$SECONDS pct phase extra bytes total start=$SECONDS line kind value previous=
    # The command owns the write end until it exits. No background painter survives a prompt.
    while :; do
        if IFS= read -r -t 0.2 _; then continue; else rc=$?; fi
        if ((rc<=128)); then break; fi
        if ((SECONDS!=last)); then
            last=$SECONDS
            printf '\r\033[%dA%s\r\033[%dB' "$boot_step" "$(bootstrap_title)" "$boot_step"
        fi
        pct= phase=${boot_phase:-} extra=
        if [[ ${boot_source:-} == archive && -f $archive ]]; then
            bytes=$(stat -c %s "$archive" 2>/dev/null || echo 0)
            total=
            if [[ -f $work/length ]]; then read -r total <"$work/length" || :; fi
            extra="$((bytes/1048576)) MiB"
            if [[ $total =~ ^[1-9][0-9]{0,15}$ ]] && ((bytes<=total)); then
                pct=$((100*bytes/total))
                extra="$((bytes/1048576))/$((total/1048576)) MiB"
            fi
            if ((last>start)); then extra+="  $((bytes/1024/(last-start))) KiB/s"; fi
        elif [[ ${boot_source:-} == apt && -s $work/apt ]]; then
            line=$(tail -n 1 "$work/apt")
            IFS=: read -r kind _ value _ <<<"$line"
            if [[ $kind == dlstatus || $kind == pmstatus ]] && [[ $value =~ ^([0-9]{1,3})([.][0-9]+)?$ ]]; then
                value=$((10#${BASH_REMATCH[1]}))
                if ((value<=100)); then pct=$value; fi
                if [[ $kind == dlstatus ]]; then phase=$(msg 下载中 Download)
                else phase=$(msg 安装中 Install); fi
            fi
        fi
        line=$(bootstrap_line "$boot_step" "${boot_label:-}" 0 "$boot_width" "$tick" "$pct" "$phase" "$extra")
        if [[ $line != "$previous" ]]; then
            printf '\r%s\033[K\r' "$line"
            previous=$line
        fi
        tick=$((tick+1))
    done
}
boot_run() {
    if [[ ${boot_tty:-0} == 1 && $boot_step -le 4 ]]; then
        "$@" | bootstrap_wait
    else
        "$@"
    fi
}
docker_probe() {
    docker "$@" </dev/null >/dev/null 2>&1
}
docker_query() {
    docker "$@" </dev/null >"$work/query"
}
quiet() {
    boot_run logged "$@"
}
apt_run() {
    local boot_source=apt
    quiet apt-get -o APT::Status-Fd=3 "$@" 3>"$work/apt"
}
archive_download() {
    local code= field value
    # Keep only the final 200 response size. Redirect locations may contain signed URLs.
    curl -D - "$@" | while IFS=$' \t\r' read -r field value _; do
        case ${field,,} in
            http/*) code=$value; : >"$work/length" ;;
            content-length:)
                if [[ ${code:-} == 200 && $value =~ ^[1-9][0-9]{0,15}$ ]]; then
                    printf '%s\n' "$value" >"$work/length"
                fi ;;
        esac
    done
}
lookup_address() {
    curl -4fsS --max-time 8 --noproxy '*' "$1" 2>>"$log" | public_ip >"$work/ip"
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
    local protocol=$1 candidate=$2 other=$3 reserved=$4 rc name
    while :; do
        if valid_port "$candidate" && [[ $protocol != local || $candidate -ge 1024 ]] && [[ $candidate != "$other" && $candidate != "$reserved" ]]; then
            if port_free "$candidate" "$protocol"; then printf '%s\n' "$candidate"; return; else rc=$?; fi
            [[ $rc == 1 ]] || return 1
        fi
        name=$protocol
        if [[ $protocol == local ]]; then name=$(msg 内部 Local)
        elif [[ -n $prior ]]; then name=$(msg "$protocol 地址" "$protocol URL"); fi
        if valid_port "$candidate"; then name="$name $candidate"; fi
        if [[ ${boot_tty:-0} == 1 ]]; then printf '\n\033[?25h' >/dev/tty; fi
        if (( ${boot_width:-79} < 64 )); then
            printf '%s ' "$(msg "$name 改用端口：" "$name new port:")" >/dev/tty
        else
            printf '  %s ' "$(msg "$name 端口不可用，请输入其他端口：" "$name port unavailable. Choose another port:")" >/dev/tty
        fi
        IFS= read -r candidate </dev/tty || return 1
        if [[ ${boot_tty:-0} == 1 ]]; then printf '\033[?25l\033[1A\r\033[K\033[1A\r' >/dev/tty; fi
    done
}
resume_port() {
    local protocol=$1 candidate=$2 service=ingress inside host=0.0.0.0 id bindings rc
    if port_free "$candidate" "$protocol"; then printf '%s\n' "$candidate"; return; else rc=$?; fi
    [[ $rc == 1 ]] || return 1
    case "$protocol" in
        HTTP) inside=80 ;;
        HTTPS) inside=443 ;;
        local) service=web; inside=8080; host=127.0.0.1 ;;
    esac
    id=$(docker ps --filter label=com.docker.compose.project=cogniva \
        --filter "label=com.docker.compose.project.working_dir=$dir" \
        --filter "label=com.docker.compose.service=$service" --format '{{.ID}}') || return 1
    if [[ -n $id ]]; then
        bindings=$(docker port "$id" "$inside/tcp") || return 1
        if grep -Fxq "$host:$candidate" <<<"$bindings"; then printf '%s\n' "$candidate"; return; fi
    fi
    choose_port "$@"
}
access_ports() {
    local http=80 https=443 internal=18231 extra= saved=
    if [[ ! $prior ]]; then
        http=$(choose_port HTTP 80 443 18231) || die '无法选择 HTTP 端口' 'Cannot select HTTP port.'
        https=$(choose_port HTTPS 443 "$http" 18231) || die '无法选择 HTTPS 端口' 'Cannot select HTTPS port.'
        internal=$(choose_port local 18231 "$http" "$https") || die '无法选择内部端口' 'Cannot select local port.'
    elif [[ -e $dir/.access-ports || -L $dir/.access-ports ]]; then
        [[ -f $dir/.access-ports && ! -L $dir/.access-ports ]] || die '端口配置异常' 'Invalid port configuration.'
        read -r http https internal extra <"$dir/.access-ports" || die '端口配置不完整' 'Incomplete port configuration.'
    elif [[ -f $dir/.local/instance.json ]]; then
        saved=$(python3 -IB -c '
import json,sys
from urllib.parse import urlsplit
with open(sys.argv[1]) as f: state=json.load(f)
print(state.get("httpPort",80), state.get("httpsPort",urlsplit(state.get("origin","")).port or 443), state.get("port",18231))
' "$dir/.local/instance.json") || die '无法读取端口配置' 'Cannot read port configuration.'
        read -r http https internal extra <<<"$saved"
    fi
    valid_port "$http" && valid_port "$https" && valid_port "$internal" &&
        [[ -z $extra && $http != "$https" && $internal != "$http" && $internal != "$https" && $internal -ge 1024 ]] ||
        die '端口配置异常' 'Invalid port configuration.'
    if [[ -n $prior ]]; then
        http=$(resume_port HTTP "$http" "$https" "$internal") || die '请核对 HTTP 端口占用' 'Check the HTTP port binding.'
        https=$(resume_port HTTPS "$https" "$http" "$internal") || die '请核对 HTTPS 端口占用' 'Check the HTTPS port binding.'
        internal=$(resume_port local "$internal" "$http" "$https") || die '请核对内部端口占用' 'Check the local port binding.'
    fi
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
    docker compose -p cogniva -f compose.yaml -f edge.yaml logs --no-log-prefix --since "$issuance_start" --tail 80 ingress 2>/dev/null |
        python3 -IB -c '
import sys,json,re,datetime as dt
for line in reversed(sys.stdin.readlines()):
    try: entry=json.loads(line)
    except ValueError: continue
    if not isinstance(entry,dict) or entry.get("logger")!="tls.obtain": continue
    if not isinstance(entry.get("ts"),(int,float)) or entry["ts"]<float(sys.argv[2]): continue
    error=str(entry.get("error") or "")
    if entry.get("identifier")!=sys.argv[1] and not error.startswith("["+sys.argv[1]+"]"): continue
    if not error:
        if "obtained" in entry.get("msg",""): break
        continue
    if "rateLimited" not in error and not re.search(r"\bHTTP(?:/\d(?:\.\d)?)?\s+429\b",error):
        # Do not infer a refusal from a directory URL, timeout or unrelated number.
        if not re.search(r"\bchallenge (failed|rejected)\b|urn:ietf:params:acme:error:(unauthorized|rejectedIdentifier)\b",error,re.I): break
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
' "${public_host:-$domain}" "$issuance_start"
}
main() {
    local domain= prior= archive ip service i pending= step remaining
    [[ $EUID == 0 && $# == 0 ]] || { echo "$(msg '请使用 sudo bash' 'Use sudo bash')"; exit 1; }
    [[ -t 1 || -t 2 ]] || { echo "$(msg '请在服务器交互终端安装' 'Run in an interactive terminal.')"; exit 1; }
    trap finish EXIT
    trap 'exit 130' INT TERM HUP
    begin 1 检查系统环境 "Check system" '请使用 Ubuntu 22.04+ x86-64' 'Ubuntu x86-64 required.'
    [[ $(uname -m) == x86_64 && -r /etc/os-release ]] || exit 1
    . /etc/os-release
    [[ $ID == ubuntu && ${VERSION_ID%%.*} -ge 22 ]] || exit 1
    [[ ! -L /opt && ! -L $dir ]] || die '安装路径异常' 'Unexpected installation path.'
    exec 9>/run/lock/cogniva-install.lock
    flock -n 9 || die '已有安装在运行' 'Installation already running.'
    if [[ -e $dir ]]; then
        [[ -f $dir/.release && ! -L $dir/.release ]] || die '目录已占用，未覆盖' 'Existing installation left intact.'
        read -r prior domain <"$dir/.release"
        [[ $prior == "$version" || $prior == v0.3.0-preview.16 || $prior == v0.3.0-preview.15 || $prior == v0.3.0-preview.14 || $prior == v0.3.0-preview.13 || $prior == v0.3.0-preview.12 || $prior == v0.3.0-preview.11 || $prior == v0.3.0-preview.10-r2 || $prior == v0.3.0-preview.10 || $prior == v0.3.0-preview.[234567] ]] || die '版本不匹配' 'Check the installed version.'
    fi
    umask 077
    log=$(mktemp /var/log/cogniva-install.XXXXXXXX)
    work=$(mktemp -d /opt/.cogniva.XXXXXXXX)
    local package_ready=0
    if [[ $prior == "$version" && $(sed -n '2p' "$dir/.release") == "$checksum" ]]; then
        package_ready=1
    fi
    unset DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME
    if [[ -z $prior ]]; then
        pending=ip
    elif [[ -e $dir/.https-pending || -L $dir/.https-pending ]]; then
        [[ -f $dir/.https-pending && ! -L $dir/.https-pending ]] || die 'HTTPS 接续标记异常。' 'Invalid HTTPS resume marker.'
        pending=$(cat "$dir/.https-pending")
        case "$pending" in
            first-ip|ip|choose|auto|import) ;;
            *" "*) domain_ok "${pending% *}" && [[ ${pending#* } =~ ^(auto|import)$ ]] || die 'HTTPS 接续标记异常。' 'Invalid HTTPS resume marker.' ;;
            *) die '无法识别 HTTPS 接续标记。' 'Unknown HTTPS resume marker.' ;;
        esac
    fi
    umask 022
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l COMPOSE_DISABLE_ENV_FILE=1 COMPOSE_IGNORE_ORPHANS=1 DOCKER_BUILDKIT=1
    begin 2 准备运行环境 "Prepare runtime" '请检查软件源和 Docker 服务' 'Check apt and Docker.'
    if ! command -v python3 >/dev/null || ! command -v curl >/dev/null ||
       ! boot_run docker_probe compose version || ! boot_run docker_probe buildx version; then
        apt_run -o Acquire::Retries=3 -o Acquire::http::Timeout=60 update
        local packages=(ca-certificates curl python3)
        if ! command -v docker >/dev/null; then packages+=(docker.io); fi
        if ! boot_run docker_probe compose version; then
            if dpkg-query -W docker-ce-cli >/dev/null 2>&1; then packages+=(docker-compose-plugin)
            else packages+=(docker-compose-v2); fi
        fi
        if ! boot_run docker_probe buildx version; then
            if dpkg-query -W docker-ce-cli >/dev/null 2>&1; then packages+=(docker-buildx-plugin)
            else packages+=(docker-buildx); fi
        fi
        apt_run -o Acquire::Retries=3 -o Acquire::http::Timeout=60 --no-remove install -y "${packages[@]}"
    fi
    boot_run docker_probe info || quiet systemctl enable --now docker
    quiet docker compose version
    quiet docker buildx version
    export COGNIVA_EXISTING_EDGE=0
    if [[ -n $prior && -n $pending ]]; then
        # A live site must never be replaced by an unconfirmed setup.
        local status
        boot_run docker_query ps -a --filter label=com.docker.compose.project=cogniva --filter label=com.docker.compose.service=ingress --format '{{.State}}' ||
            die '无法核对 HTTPS 入口状态，请检查 Docker。' 'Cannot check HTTPS status. Check Docker.'
        status=$(<"$work/query")
        if [[ -n $status && $status != created ]]; then
            pending=
            export COGNIVA_EXISTING_EDGE=1
        elif [[ $pending == first-ip ]]; then
            # Even with no container, a previous ingress may have served TLS.
            local existing_tls
            boot_run docker_query volume ls -q --filter name='^cogniva_tls$' ||
                die '无法核对证书卷。' 'Cannot check the certificate volume.'
            existing_tls=$(<"$work/query")
            if [[ -n $existing_tls ]]; then
                pending=
                export COGNIVA_EXISTING_EDGE=1
            fi
        fi
    fi
    begin 3 识别访问地址 "Identify access address" '请检查公网 IPv4 和网络' 'Check public IPv4 connectivity.'
    if [[ -n $pending ]] && ! public_ip <<<"$domain" >/dev/null; then domain=; fi
    if [[ -z $domain ]]; then
        for service in https://api.ipify.org https://checkip.amazonaws.com; do
            if boot_run lookup_address "$service" && read -r ip <"$work/ip"; then
                domain=$ip; break
            fi
        done
    fi
    [[ -n $domain ]] || die '未能识别公网 IPv4，请检查网络后重试' 'Cannot detect public IPv4. Check connectivity and retry.'
    if public_ip <<<"$domain" >/dev/null; then
        export SITE_TYPE=ip
    elif [[ -z $pending ]] && domain_ok "$domain"; then
        export SITE_TYPE=dns
    else
        die '无效的公网地址' 'Invalid address.'
    fi
    access_ports
    begin 4 下载知衍 "Download Cogniva" '请检查 GitHub 连接与磁盘空间' 'Check GitHub access and disk space.'
    if [[ $package_ready == 0 ]]; then
        if [[ -z $prior ]]; then
            local volumes
            boot_run docker_query volume ls -q --filter name='^cogniva_' || die '无法核对已有数据卷。' 'Cannot check existing volumes.'
            volumes=$(<"$work/query")
            [[ -z $volumes ]] || die '检测到已有数据卷，请先恢复原目录' 'Restore the matching installation.'
        fi
        archive=$work/archive.tgz
        boot_source=archive boot_phase=$(msg 下载中 Download) quiet archive_download --connect-timeout 15 --max-time 900 --speed-limit 1024 --speed-time 60 --retry-max-time 1800 --proto '=https' --proto-redir '=https' -fsSL --retry 4 "$repo/releases/download/$version/cogniva-linux-amd64-r17.tar.gz" -o "$archive"
        printf '%s  %s\n' "$checksum" "$archive" >"$work/checksum"
        boot_phase=$(msg 校验中 Check) quiet sha256sum --check --status "$work/checksum" || die '安装包校验未通过' 'Checksum mismatch.'
        mkdir -m 700 "$work/app"
        boot_phase=$(msg 解压中 Unpack) quiet tar -xzf "$archive" -C "$work/app" --no-same-owner
        printf '%s %s\n%s\n' "$version" "$domain" "$checksum" >"$work/app/.release"
        if [[ -n $prior ]]; then
            hint="$(msg '请检查旧版文件或备份目录' 'Check the previous files or backup directory.')"
            quiet python3 -I -B "$work/app/ops/upgrade.py" "$dir"
        else
            printf '%s %s %s\n' "$COGNIVA_HTTP_PORT" "$COGNIVA_HTTPS_PORT" "$COGNIVA_PORT" >"$work/app/.access-ports"
            printf 'first-ip\n' >"$work/app/.https-pending"
            mv -T "$work/app" "$dir"
        fi
    fi
    cd "$dir"
    # Retain the proposed bindings for a retry. Commit them only after both probes.
    printf '%s %s %s\n' "$COGNIVA_HTTP_PORT" "$COGNIVA_HTTPS_PORT" "$COGNIVA_PORT" >"$work/ports-next"
    mv -T "$work/ports-next" .access-ports
    if [[ -n $pending ]]; then
        printf '%s %s\n%s\n' "$version" "$domain" "$checksum" >"$work/release"
        mv -T "$work/release" .release
    fi
    export SITE_DOMAIN="$domain" COGNIVA_SITE=1 COGNIVA_ORIGIN="https://$domain"
    if [[ $COGNIVA_HTTPS_PORT != 443 ]]; then export COGNIVA_ORIGIN="$COGNIVA_ORIGIN:$COGNIVA_HTTPS_PORT"; fi
    export COGNIVA_PAPERCLIP_ORIGIN="$COGNIVA_ORIGIN" COGNIVA_PROGRESS="$work/progress"
    begin 5 安装组件 "Install components" '检查网络、磁盘和服务日志' 'Check the log, disk space and registry access.'
    printf '{"step":5}\n' >"$work/progress"
    COGNIVA_BOOTSTRAP=$boot_tty python3 -IBu ops/install_view.py watch "$work/progress" "$SECONDS" "$lang" </dev/null 9>&- &
    watcher=$!
    if ! quiet python3 -I -B install.py; then
        step=$(python3 -IB -c 'import json,sys
with open(sys.argv[1]) as f: print(json.load(f)["step"])' "$work/progress" 2>/dev/null) || step=
        case "$step" in
            5) label=$(msg 下载组件 'Download components') ;;
            6) label=$(msg 部署组件 'Deploy components') ;;
            7) label=$(msg 初始化工作空间 'Initialize workspace') ;;
            8) label=$(msg 检查服务 'Check services') ;;
        esac
        if grep -qE '已有安装缺少数据卷|数据卷与原安装不匹配|无法核对 site、tls 数据卷' "$log"; then
            hint="$(msg '原安装数据卷缺失或不匹配，请先核对备份并恢复原卷。' 'Missing or mismatched volumes. Check backups and restore the original volumes.')"
        elif grep -qi "no space left on device" "$log"; then
            hint="$(msg '磁盘空间不足' 'Free up disk space.')"
        elif grep -qiE 'timeout|timed out|temporary failure in name resolution' "$log"; then
            hint="$(msg '下载或连接超时，请检查网络和 DNS' 'Check network and DNS.')"
        fi
        exit 1
    fi
    local -a edge=(docker compose -p cogniva -f compose.yaml -f edge.yaml)
    begin 9 配置访问地址 "Configure access address" "请检查公网 IP、DNS 和端口 $COGNIVA_HTTP_PORT/$COGNIVA_HTTPS_PORT" "Check IP, DNS and ports $COGNIVA_HTTP_PORT/$COGNIVA_HTTPS_PORT."
    local starting
    starting=$(msg 启动访问入口 'Starting ingress')
    if [[ $COGNIVA_HTTP_PORT != 80 ]]; then
        starting+=" · $(msg "自动签发与续期需将公网 TCP 80 转发到本机 $COGNIVA_HTTP_PORT" "Auto TLS needs public TCP 80 forwarded to $COGNIVA_HTTP_PORT.")"
        printf '%s\n' "$starting" >>"$log"
    fi
    checkpoint "$starting"
    local issuance_start retry_utc=
    # Bind-mounted code is read only at startup. Recreate both consumers on change.
    COGNIVA_EDGE_CODE=$(sha256sum Caddyfile ops/https_setup.py ops/tls_import.py | sha256sum | cut -d' ' -f1)
    export COGNIVA_EDGE_CODE
    issuance_start=$(date +%s.%N)
    quiet "${edge[@]}" up -d --no-deps ingress certificates ||
        die '入口启动失败，请检查容器状态和端口占用。' 'Cannot start ingress. Check containers and ports.'
    [[ ! -L .local/edge-established ]] || die '入口记录路径异常' 'Invalid ingress marker.'
    touch .local/edge-established
    local code timing result rc stage path marker target attempt current_url public_host public_port default_port
    local eligible=0 fallback=
    current_url=$(site_command origin) || die '无法读取当前访问地址' 'Cannot read site URL.'
    probe_address || die '访问地址与端口配置不一致' 'Check the site URL and ports.'
    if [[ $current_url == http://* ]]; then fallback=http; fi
    if [[ -n $pending && $current_url == "$COGNIVA_ORIGIN" && $SITE_TYPE == ip && -f .https-pending && $(cat .https-pending) == first-ip ]]; then
        eligible=1
    fi
    local -a probe=(curl -q --noproxy '*' -sS --max-time 6 -o "$work/probe" -w '%{http_code} %{time_appconnect}')
    local retry deadline=$((SECONDS+300))
    stage=1
    checkpoint "$(msg 检查访问地址和后端 'Checking site and backend')"
    for ((i=1; ;i++)); do
        remaining=$((deadline>SECONDS?deadline-SECONDS:0))
        attempt=$(msg "第 $i 次 · 最多再等 $remaining 秒" "Attempt $i · up to ${remaining}s left")
        if ((stage==1)); then
            path=/api/health; marker='"ok"'; target=$(msg 后端健康检查 'Backend check')
        else
            path=/; marker='Cogniva'; target=$(msg 首页检查 'Home page check')
        fi
        rc=0
        result=$("${probe[@]}" --connect-to "$public_host:$public_port:127.0.0.1:$public_port" "$current_url$path" 2>>"$log") || rc=$?
        read -r code timing <<<"$result"
        # A trust failure also proves a certificate was presented. Never downgrade after it.
        if ((eligible)) && [[ $rc == 60 || $code =~ ^[1-5][0-9][0-9]$ || $timing =~ [1-9] ]]; then
            mv -T .https-pending "$work/tls-negotiated"
            eligible=0
        fi
        printf '%s %s curl=%s HTTP=%s\n' "$attempt" "$path" "$rc" "$code" >>"$log"
        if ((rc)); then
            case $rc in
                7) hint=$(msg "本机 $public_port 未接通，请检查入口容器。" "Check ingress on port $public_port.") ;;
                35|60) hint=$(msg "等待证书或 TLS 校验，请检查入口日志。" "Waiting for TLS verification.") ;;
                28) hint=$(msg "$target 超时，请检查入口和后端状态。" "$target timed out. Check ingress and backend.") ;;
                *) hint=$(msg "$target 连接失败。" "$target could not connect.") ;;
            esac
            if [[ $stage == 1 && $current_url == https://* &&
                  ( $rc == 35 || $rc == 60 || ( $rc == 28 && $timing =~ ^0([.]0+)?$ ) ) ]]; then
                # Give a restarting HTTPS site a second handshake before reporting failure.
                if ((i==1 && !eligible)); then sleep 2; continue; fi
                retry=$(certificate_limit) || retry=
                if [[ -n $retry && $rc != 60 ]]; then
                    printf '%s\n' "$retry" >>"$log"
                    hint=$(msg 'HTTPS 暂不可用，请检查证书和入口日志。' 'HTTPS unavailable. Check the certificate and ingress logs.')
                    if ((!eligible)); then
                        hint=$(msg '已保留 HTTPS。请查看入口日志，证书恢复后重新运行安装命令。' 'HTTPS kept. Check ingress logs and rerun the installer once the certificate is ready.')
                        printf '%s\n' '  cd /opt/cogniva && sudo docker compose -p cogniva -f compose.yaml -f edge.yaml logs --tail 30 ingress' >&2
                        exit 1
                    fi
                    current_url=$(site_command initial-http) || die '无法切换 HTTP，请检查入口状态' 'HTTP switch failed.'
                    [[ $current_url == http://* ]] && probe_address || die 'HTTP 地址异常' 'Invalid HTTP URL.'
                    mv -T .https-pending "$work/http-selected"
                    eligible=0
                    fallback=initial
                    if [[ $retry == "ACME 429"* ]]; then
                        fallback=limit
                        if [[ $retry =~ ([0-9-]+\ [0-9:]+\ UTC) ]]; then retry_utc=${BASH_REMATCH[1]}; fi
                    fi
                    checkpoint "$(msg '正在验证 HTTP' 'Checking HTTP')"
                    deadline=$((SECONDS+120))
                    continue
                fi
            fi
            checkpoint "$hint · $attempt"
        elif [[ $code != 200 ]] || ! grep -Fq "$marker" "$work/probe"; then
            hint=$(msg "入口已通，$target 未通过。" "$target failed. Check service status.")
            checkpoint "$hint · $attempt"
        elif ((stage==1)); then
            stage=2
            checkpoint "$(msg 后端正常，正在检查首页 'Backend ready. Checking home page')"
            continue
        else
            if [[ -f .https-pending ]]; then mv -T .https-pending "$work/https-complete"; fi
            checkpoint "" done
            stop_view
            label=$(msg 登录 'Sign in')
            hint=$(msg '查看登录信息请运行 sudo python3 /opt/cogniva/install.py login-info' 'Run sudo python3 /opt/cogniva/install.py login-info')
            COGNIVA_CONFIRMED_URL=$current_url COGNIVA_ELAPSED=$SECONDS COGNIVA_RETRY_UTC=$retry_utc COGNIVA_REASON=$fallback COGNIVA_LANG=$lang \
                python3 -I -B install.py login-info >/dev/tty
            if [[ -f .access-ports ]]; then mv -T .access-ports "$work/ports-saved"; fi
            failed=0
            return
        fi
        printf '%s %s\n' "$attempt" "$hint" >>"$log"
        if ((SECONDS>=deadline)); then break; fi
        sleep 5
    done
    exit 1
}
# Wait for the closing brace before starting a piped installation.
{ main "$@"; }
