#!/usr/bin/env bash
# Public bootstrap. Only the terminal receives the initial login details.
set -Eeuo pipefail
export LC_ALL=C.UTF-8
version=v0.3.0-preview.10-r2
checksum=d9382850509f87143f61a67c5289fb697c6f40124b29b8d23441d3ae50dfe473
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
certificate_limit() {
    docker compose -p cogniva -f compose.yaml -f edge.yaml logs --no-log-prefix --tail 80 ingress 2>/dev/null |
        python3 -IB -c '
import sys,json,re,datetime as dt
for line in reversed(sys.stdin.readlines()):
    try: entry=json.loads(line)
    except ValueError: continue
    if entry.get("identifier")!=sys.argv[1] or entry.get("logger")!="tls.obtain": continue
    error=entry.get("error","")
    if not error:
        if "obtained" in entry.get("msg",""): break
        continue
    if "rateLimited" not in error: break
    match=re.search(r"retry after (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC",error)
    if match:
        when=dt.datetime.fromisoformat(match[1]+"+00:00")
        if when>dt.datetime.now(dt.timezone.utc):
            print(match[1]+" UTC / 北京时间 "+(when+dt.timedelta(hours=8)).strftime("%F %T"))
    break
' "$domain"
}
# A single word is a legacy/unconfirmed marker. Only a confirmed DNS name
# and mode may bypass the HTTP setup on a retry.
setup_https() {
    local choice=$pending
    label='初始化 HTTPS / HTTPS setup'
    hint='请检查 80 端口和域名解析，重跑同一命令继续。'
    if [[ $choice != *" "* ]]; then
        choice=$(python3 -IB ops/https_setup.py --ip "$domain" </dev/tty)
    fi
    domain=${choice% *}
    mode=${choice##* }
    [[ $choice == "$domain $mode" && ( $mode == auto || $mode == import ) ]] && domain_ok "$domain" ||
        die '未获得已确认的域名和证书方式，入口未启动。'
    printf '%s\n' "$choice" >"$work/choice"
    mv -T "$work/choice" .https-pending
    printf '%s %s\n%s\n' "$version" "$domain" "$checksum" >"$work/release"
    mv -T "$work/release" .release
    export SITE_TYPE=dns
}
import_https() {
    local mp cid state
    hint='导入未完成。请检查证书和入口状态后重跑。'
    [[ $(docker context inspect --format '{{(index .Endpoints "docker").Host}}') == unix:///* ]] ||
        die '证书导入仅支持本机 Docker / Local Docker required.'
    cat >"$work/ingress.yaml" <<'YAML'
services:
  ingress:
    volumes:
      - type: volume
        source: tls
        target: /data
        volume:
          nocopy: true
YAML
    quiet "${edge[@]}" -f "$work/ingress.yaml" create --force-recreate --pull never --no-build ingress
    cid=$("${edge[@]}" ps -aq ingress)
    [[ $cid =~ ^[0-9a-f]{12,64}$ ]] || die '无法确认唯一 HTTPS 入口。'
    state=$(docker inspect --format '{{.State.Status}} {{.State.Pid}} {{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$cid")
    [[ $state == 'created 0 cogniva_tls' ]] || die '入口已启动或挂载异常，未导入。'
    mp=$(docker volume inspect --format '{{.Mountpoint}}' cogniva_tls)
    [[ $mp == /* && -d $mp && $(realpath -e -- "$mp") == "$mp" ]] || die 'TLS 卷路径异常。'
    python3 -IB ops/tls_import.py --root "$mp" --host "$domain" --directory /run/cogniva-tls </dev/null || {
        printf 'choose\n' >"$work/choice"
        mv -T "$work/choice" .https-pending
        die '导入未完成，入口未启动。重跑同一命令可重新选择。'
    }
    [[ -d $mp/caddy/certificates && ! -L $mp/caddy ]] || die '未找到导入的证书，入口未启动。'
    [[ $("${edge[@]}" ps -aq ingress) == "$cid" && $(docker volume inspect --format '{{.Mountpoint}}' cogniva_tls) == "$mp" ]] ||
        die '入口或 TLS 卷已变化，请复核。'
}
main() {
    local domain= prior= answer= archive ip service i pending= mode=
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
        [[ $prior == "$version" || $prior == v0.3.0-preview.10 || $prior == v0.3.0-preview.[234567] ]] || die '版本不匹配 / Check the installed version.'
    elif command -v ss >/dev/null && [[ -n $(ss -H -ltn '( sport = :80 or sport = :443 )') ]]; then
        die '端口 80 或 443 已占用 / Free TCP ports 80 and 443.'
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
        pending=choose
    elif [[ -e $dir/.https-pending || -L $dir/.https-pending ]]; then
        [[ -f $dir/.https-pending && ! -L $dir/.https-pending ]] || die 'HTTPS 接续标记异常。'
        pending=$(cat "$dir/.https-pending")
        case "$pending" in
            choose|auto|import) ;;
            *" "*) [[ $prior == "$version" ]] || die 'HTTPS 接续版本异常。' ;;
            *) die '无法识别 HTTPS 接续标记。' ;;
        esac
        # A live site must never be replaced by an unconfirmed setup.
        local status
        status=$(docker ps -a --filter label=com.docker.compose.project=cogniva --filter label=com.docker.compose.service=ingress --format '{{.State}}') ||
            die '无法核对 HTTPS 入口状态，请检查 Docker。'
        if [[ -n $status && $status != created ]]; then pending=; fi
    fi
    if [[ -n $prior && $package_ready == 0 && -z $pending ]]; then
        printf '\n'
        read -r -p "检测到旧版。保留数据和域名并更新？服务将短暂重启 / Update and restart? [y/N] " answer </dev/tty
        if [[ $answer != [yY] ]]; then failed=0; echo '  已取消 / Cancelled'; return; fi
        printf '\n'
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
    done_step
    begin '识别访问地址 / Network   ' '请检查公网 IPv4 和网络 / Check public IPv4 connectivity.'
    if [[ -n $pending && $pending != *" "* ]] && ! public_ip <<<"$domain" >/dev/null; then domain=; fi
    if [[ -z $domain ]]; then
        for service in https://api.ipify.org https://checkip.amazonaws.com; do
            if ip=$(curl -4fsS --max-time 8 --noproxy '*' "$service" 2>>"$log" | public_ip); then
                domain=$ip; break
            fi
        done
    fi
    if [[ -z $domain ]]; then
        stop_spinner
        read -r -p "请输入公网 IPv4 / Public IPv4  " domain </dev/tty
        printf '\n\n\n'
        domain=${domain,,}
    fi
    checkpoint 70
    if public_ip <<<"$domain" >/dev/null; then
        export SITE_TYPE=ip
    elif [[ -z $pending || $pending == *" "* ]] && domain_ok "$domain"; then
        export SITE_TYPE=dns
    else
        die '无效的公网地址 / Invalid address.'
    fi
    done_step
    begin '下载并校验知衍 / Package ' '请检查 GitHub 连接与磁盘空间 / Check GitHub access and disk space.'
    if [[ $package_ready == 0 ]]; then
        if [[ -z $prior ]]; then
            local volumes
            volumes=$(docker volume ls -q --filter name='^cogniva_') || die '无法核对已有数据卷。'
            [[ -z $volumes ]] || die '检测到已有数据卷，请先恢复原目录 / Restore the matching installation.'
        fi
        archive=$work/archive.tgz
        quiet curl --proto '=https' --proto-redir '=https' -fsSL --retry 4 "$repo/releases/download/$version/cogniva-linux-amd64-r10-2.tar.gz" -o "$archive"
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
            printf 'choose\n' >"$work/app/.https-pending"
            mv -T "$work/app" "$dir"
        fi
    fi
    cd "$dir"
    done_step
    if [[ -n $pending ]]; then setup_https; fi
    export SITE_DOMAIN="$domain" COGNIVA_ORIGIN="https://$domain" COGNIVA_PORT=18231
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
    begin '配置安全访问 / HTTPS     ' '检查公网 IP、DNS 及 80/443 入站规则 / Check public IP, DNS and TCP 80/443.'
    if [[ $mode == import ]]; then
        checkpoint 5 '导入域名证书'
        import_https
        checkpoint 10 '启动 HTTPS 入口'
        quiet "${edge[@]}" start ingress || die '入口启动失败。核对端口后重跑，使用相同材料继续导入。'
    else
        checkpoint 10 '启动 HTTPS 入口'
        local -a options=()
        if [[ $mode == auto ]]; then options+=(--force-recreate); fi
        quiet "${edge[@]}" up -d --no-deps "${options[@]}" ingress ||
            die '入口启动失败，请检查容器状态和端口占用。'
    fi
    if [[ -f .https-pending ]]; then mv -T .https-pending "$work/https-complete"; fi
    local code rc stage path marker target attempt
    local -a probe=(curl -q --noproxy '*' -sS --max-time 6 --connect-to "$domain:443:127.0.0.1:443" -o "$work/probe" -w '%{http_code}')
    local retry deadline=$((SECONDS+300))
    stage=1
    checkpoint 25 "等待证书并检查后端"
    for ((i=1; ;i++)); do
        attempt="第 $i 次 · 剩余等待 $((deadline-SECONDS>0?deadline-SECONDS:0)) 秒"
        if ((stage==1)); then
            path=/api/health; marker='"ok"'; target='后端健康检查'
        else
            path=/; marker='Cogniva'; target='首页检查'
        fi
        rc=0
        code=$("${probe[@]}" "$COGNIVA_ORIGIN$path" 2>>"$log") || rc=$?
        if ((rc)); then
            case $rc in
                7) hint='本机 443 未接通，请检查入口容器。' ;;
                35|60) hint="等待证书或 TLS 校验 (curl $rc)，请检查入口日志。" ;;
                28) hint="$target 超时 (curl 28)，请检查入口和后端状态。" ;;
                *) hint="$target 连接失败 (curl $rc)。" ;;
            esac
            if retry=$(certificate_limit) && [[ -n $retry ]]; then
                hint="证书签发限流 / ACME 429. 请保留安装，稍后重试 / Retry after $retry"
                printf '%s\n' "$hint" >>"$log"
                exit 1
            fi
            checkpoint "$((stage==1?25:85))" "$attempt|$hint"
        elif [[ $code != 200 ]] || ! grep -Fq "$marker" "$work/probe"; then
            hint="HTTPS 已通，$target 未通过 (HTTP $code)。"
            checkpoint "$((stage==1?60:85))" "$attempt · $hint"
        elif ((stage==1)); then
            stage=2
            checkpoint 85 '后端正常，正在检查首页'
            continue
        else
            done_step
            label='首次登录 / Sign in'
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
