# 知衍 · Cogniva

单人自托管的 AI 工作台。用浏览器配置助手、管理成员和继续对话。支持 Hermes、本地 Windows Codex、Dots 和 Grok Bot。当前为预览版。提供简体中文与英文界面。

A personal, self-hosted AI workspace. Install the services on your own server, then choose your assistant, model, channels and agents in the browser. This is a preview for personal evaluation.

## 从零安装 · Install

建议全新 Ubuntu 24.04 LTS x86-64，预留 30 GB 可用空间，允许公网访问 TCP 80 和 443。首次安装联网下载镜像、工具和索引模型，需要直达本机的公网 IPv4。安装器通过 HTTPS 查询 api.ipify.org，失败时尝试 checkip.amazonaws.com。无法识别时可手动输入公网 IPv4 或已解析的域名。安装前可查看 [install.sh](install.sh)。

Use a clean Ubuntu 24.04 x86-64 server with 30 GB free and public TCP 80/443. The installer detects the outbound public IPv4 via api.ipify.org or checkip.amazonaws.com. It must route back to this server. Review the script before running it as root.

```bash
curl -fsSL https://raw.githubusercontent.com/lengyudiewu/Cogniva/main/install.sh | sudo bash
```

此命令用于新装和更新，默认安装最新发布的版本。

安装过程显示进度和耗时。Caddy 使用 Let’s Encrypt 的短期证书提供 IP 访问并自动续签。完成时，登录地址、账号和随机临时密码只在终端显示，请勿分享截图。登录前可切换语言，首次登录必须改密。

The terminal shows progress, then the HTTPS address and random temporary password. Keep these private. Select a language before signing in and change the temporary password before setup.

在初始化时选择时区并按需绑定域名，也可以稍后在设置的服务器页绑定。将域名的 A 记录直接指向登录所用的公网 IPv4，确保没有错误的 AAAA 记录。通过验证后请在新地址重新登录。变更域名会短暂重启 Paperclip，已有成员可能需要重新授权。可以跳过暂时不用的功能。接入 Dots 或 Grok Bot 时，在目标账号完成原生授权，配对码只在本人的授权页面使用。Windows 客户端只连接你信任的工作台，接入后可访问本机项目并发起操作。请勿公开分享邀请、二维码、个人数据或密钥。

Use the IP or enter a domain during setup or later in Settings → Server. Point the domain directly to the same public IPv4. Switching addresses requires signing in again and restarts Paperclip. Some integrations may require reauthorization.

## 成员连接 · Member connections

Windows 上复制知衍生成的命令，在 PowerShell 运行一次并回到知衍确认电脑。连接程序单独运行，可关闭 PowerShell。可选登录 Windows 后自动连接，取消时从 `shell:startup` 移除对应工作台的 Cogniva 快捷方式。退出连接程序或电脑休眠会离线。客户端未签名，请核对工作台地址与授权范围。

Dots 和 Grok Bot 在已登录的同一浏览器打开授权链接时，知衍可以匹配待接入的成员。检查客户端、回调地址、成员和权限后批准。也可以手动配对。Grok 例程另需填写 Webhook，保存后会发起唤醒测试。

On Windows, run the generated command once, then confirm the computer in Cogniva. PowerShell can close. To disable optional sign-in startup, remove the corresponding Cogniva shortcut from `shell:startup`. The client is unsigned. Review the workspace URL and project access first.

For Dots or Grok Bot, open the authorization link in your signed-in browser. Check the client, callback, member and permissions before approving. Manual pairing remains available. Saving a Grok routine also tests its webhook.

## Hermes

个人助手负责消息通道，工作台助手负责网页浮窗。可以分别设置名称和头像。不绑定消息通道也可以直接使用网页对话。两者使用独立的 Hermes 配置目录和会话，共享同一工作空间的模型资源。可以分别设置默认模型，或在对话里单独选择。思考强度和速度按模型能力显示。

The personal assistant handles messaging channels. The floating assistant uses a separate Hermes profile. They share configured model resources. Set independent defaults or change models in a conversation. Reasoning and speed controls depend on the selected model.

初始化或在 Agent → Hermes 中设置主模型。验证主模型后，在「备用与辅助模型」页面可为备用、视觉、会话标题等任务单独指定模型。按服务商要求使用 API 密钥或账号授权。填写新模型并验证时会发出测试请求。选择备用或辅助提供商前，请确认它可以处理相应内容。

新绑定的微信、飞书和 Telegram 默认使用本人私聊作为该平台的 Hermes 主会话，接收定时结果和跨平台消息。已有绑定升级后可在「管理通道」中核对开关。「知衍主动通知」另行选择。微信试发前请先从手机向助手发一条消息。

Use setup or Agent → Hermes to choose a primary model. After verifying your primary model, use Fallback and auxiliary models to assign providers to individual tasks. Verification sends a test request. Choose providers you trust with the corresponding data.

New Weixin, Feishu and Telegram connections use your private chat on each platform as the Hermes home for scheduled results and cross-platform messages. Review existing connections under Manage channels after an upgrade. Cogniva notifications have a separate destination. Message the assistant from Weixin before testing delivery.

## 维护 · Maintenance

- 安装日志在服务器的 `/var/log/cogniva-install.*`，仅管理员可读。不要公开日志。 / Keep installer logs private.
- 检测到 preview.2 至 preview.6 或 preview.7 的初版、R2 时先询问是否继续。确认后保留原访问地址及数据，替换前核对原文件，保留副本在 `.local/preview.N-original`。 / An installation from preview.2 through preview.7 R2 requires confirmation before the installer updates unmodified code and restarts services.

- 在服务器终端重看仍有效的首次登录信息 / Initial login details — `sudo python3 /opt/cogniva/install.py login-info`
- 检查服务 / Status — `sudo python3 /opt/cogniva/install.py status`
- 重设密码 / Reset password — `sudo python3 /opt/cogniva/install.py reset-password`
- 安装命令始终指向最新发布包。安装中断可重跑，已是当前构建时会复用本地文件。升级前会请求确认。请保留数据卷。
- If HTTPS fails, check DNS and port reachability, then inspect `sudo docker logs --tail 50 cogniva-ingress-1` locally. Rerun the same command to resume.
- Preserve `/opt/cogniva/.local` and all `cogniva_` volumes. These include user data, sessions, OpenBao storage, local unsealing material and TLS state. Host administrators have access to sensitive data. Protect backups accordingly.
- 此版本不自动导入历史数据。实际第三方授权、费用及通道可用性由各服务提供方和账号决定。

## 增量部署 · Code updates

用于已安装实例的小改动。以下命令由维护者在两份解包后的程序目录之间生成差异。只打包允许的程序文件，排除账号、对话、配对和 .local。外部依赖、数据库迁移、容器编排与客户端安装另行处理。含数据库变更的代码请勿通过此方式部署。

```bash
python3 -IB ops/increment.py ./previous ./candidate ./change.pyz
```

在服务器上仅运行来自可信构建并已单独核对 SHA-256 的包。先查看影响，再应用。第三条仅在需要回退时运行。原文件保存在安装目录的 `.local/updates` 内。

```bash
sudo python3 -IB ./change.pyz plan /opt/cogniva
sudo python3 -IB ./change.pyz apply /opt/cogniva
sudo python3 -IB ./change.pyz rollback /opt/cogniva
```

网页静态文件刷新即生效。旧版首次移除缓存需重建网页服务。后端和助手按实际变更分别重建，期间可能短暂中断。更新前检查基础服务，文件冲突时停下。更新后健康检查失败会恢复原程序再检查。断电和强制终止后需重新核对状态。回退仅恢复程序文件，请另行备份数据。

Build a code-only patch from two unpacked releases. Verify its provenance and checksum before running it. Only the affected services are recreated. Keep data backups separately. Do not use this workflow for schema or infrastructure changes.

## 下载与构建 · Downloads

安装器复用相同版本镜像，并行拉取缺少的镜像。首次部署会在各项依赖就绪后分别启动服务，完成前仍会检查全部基础服务。Paperclip 构建提速仅影响没有镜像的安装，升级会复用相同版本的本地镜像。索引模型分段下载，重试时复用已下载内容。下载源不支持分段时改用整包。文件通过 SHA-256 校验才会启用。

维护者可在 Linux AMD64 构建机运行 `python3 -IB ops/prebuild.py "$TAG" ./assets`。将生成的 `prebuilt.json` 放入待打包的 `paperclip/`，对应的 `paperclip-linux-amd64.tar.gz` 放在同一发布标签的附件中，或放入安装目录的 `offline/`。请先完成再分发许可和依赖检查。没有预构建清单时从锁定版本构建。预构建只包含程序镜像，不导出运行容器或数据卷。

## 源码 · Source

The release archive includes the Python wheels pinned in [wheels.json](wheels.json) and the Windows client. To build from a checkout, download the listed wheels into their specified paths, verify their hashes, then build the client on Windows x64 with Rust 2024 edition support using `cargo build --release --locked --manifest-path desktop/Cargo.toml`. Copy the resulting executable to `desktop/cogniva-codex.exe`. Keep build output and credentials out of Git. On a Linux Docker host run `python3 install.py` for a loopback-only instance. Without a public HTTPS address, remote cloud pairing is unavailable.

Run the tests with Python 3.13 and IANA timezone data using `python3 -m unittest discover -s tests`.

[个人使用许可 / Personal Use License](LICENSE) · [第三方组件 / Third-party notices](THIRD_PARTY.md)

允许个人非商业自托管与修改。商业使用需另行书面授权。The source is available for non-commercial personal self-hosting and modification. Commercial use requires separate written permission.
