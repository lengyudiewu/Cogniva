# 知衍 · Cogniva

单人自托管的 AI 工作台。用浏览器配置助手、管理成员和继续对话。支持 Hermes、本地 Windows Codex、Dots 和 Grok Bot。当前为预览版。提供简体中文与英文界面。

A personal, self-hosted AI workspace. Install the services on your own server, then choose your assistant, model, channels and agents in the browser. This is a preview for personal evaluation.

## 从零安装 · Install

建议全新 Ubuntu 24.04 LTS x86-64，预留 30 GB 可用空间，允许公网访问 TCP 80 和 443。首次安装联网下载镜像、工具和索引模型，需要直达本机的公网 IPv4。安装器通过 HTTPS 查询 api.ipify.org，失败时尝试 checkip.amazonaws.com。无法识别时可手动输入公网 IPv4 或已解析的域名。安装前可查看 [install.sh](install.sh)。

Use a clean Ubuntu 24.04 x86-64 server with 30 GB free and public TCP 80/443. The installer detects the outbound public IPv4 via api.ipify.org or checkip.amazonaws.com. It must route back to this server. Review the script before running it as root.

```bash
curl -fsSL https://raw.githubusercontent.com/lengyudiewu/Cogniva/v0.3.0-preview.5/install.sh | sudo bash
```

安装过程显示进度和耗时。Caddy 使用 Let’s Encrypt 的短期证书提供 IP 访问并自动续签。完成时，登录地址、账号和随机临时密码只在终端显示，请勿分享截图。登录前可切换语言，首次登录必须改密。

The terminal shows progress, then the HTTPS address and random temporary password. Keep these private. Select a language before signing in and change the temporary password before setup.

在初始化时选择时区并按需绑定域名，也可以稍后在设置的服务器页绑定。将域名的 A 记录直接指向登录所用的公网 IPv4，确保没有错误的 AAAA 记录。通过验证后请在新地址重新登录。变更域名会短暂重启 Paperclip，已有成员可能需要重新授权。可以跳过暂时不用的功能。接入 Dots 或 Grok Bot 时，在目标账号完成原生授权，配对码只在本人的授权页面使用。Windows 客户端只连接你信任的工作台，接入后可访问本机项目并发起操作。请勿公开分享邀请、二维码、个人数据或密钥。

Use the IP or enter a domain during setup or later in Settings → Server. Point the domain directly to the same public IPv4. Switching addresses requires signing in again and restarts Paperclip. Some integrations may require reauthorization.

## Hermes

初始化或在 Agent → Hermes 中设置主模型。验证主模型后，在「备用与辅助模型」页面可为备用、视觉、会话标题等任务单独指定模型。按服务商要求使用 API 密钥或账号授权。填写新模型并验证时会发出测试请求。选择备用或辅助提供商前，请确认它可以处理相应内容。

新绑定的微信、飞书和 Telegram 默认使用本人私聊作为该平台的 Hermes 主会话，接收定时结果和跨平台消息。已有绑定升级后可在「管理通道」中核对开关。「知衍主动通知」另行选择。微信试发前请先从手机向助手发一条消息。

Use setup or Agent → Hermes to choose a primary model. After verifying your primary model, use Fallback and auxiliary models to assign providers to individual tasks. Verification sends a test request. Choose providers you trust with the corresponding data.

New Weixin, Feishu and Telegram connections use your private chat on each platform as the Hermes home for scheduled results and cross-platform messages. Review existing connections under Manage channels after an upgrade. Cogniva notifications have a separate destination. Message the assistant from Weixin before testing delivery.

## 维护 · Maintenance

- 安装日志在服务器的 `/var/log/cogniva-install.*`，仅管理员可读。不要公开日志。 / Keep installer logs private.
- 检测到 preview.2、preview.3 或 preview.4 时先询问是否继续。确认后保留原访问地址及数据，替换前核对原文件，保留副本在 `.local/preview.N-original`。 / A preview.2, preview.3 or preview.4 installation requires confirmation before the installer updates unmodified code and restarts services.

- 在服务器终端重看仍有效的首次登录信息 / Initial login details — `sudo python3 /opt/cogniva/install.py login-info`
- 检查服务 / Status — `sudo python3 /opt/cogniva/install.py status`
- 重设密码 / Reset password — `sudo python3 /opt/cogniva/install.py reset-password`
- 安装中断可重跑同版本安装命令。不要删除数据卷。重跑不会升级版本或重置账号。
- If HTTPS fails, check DNS and port reachability, then inspect `sudo docker logs --tail 50 cogniva-ingress-1` locally. Rerun the same command to resume.
- Preserve `/opt/cogniva/.local` and all `cogniva_` volumes. These include user data, sessions, OpenBao storage, local unsealing material and TLS state. Host administrators have access to sensitive data. Protect backups accordingly.
- 此版本不自动导入历史数据。实际第三方授权、费用及通道可用性由各服务提供方和账号决定。

## 源码 · Source

The release archive includes the Python wheels pinned in [wheels.json](wheels.json) and the Windows client. To build from a checkout, download the listed wheels into their specified paths, verify their hashes, then build the client on Windows x64 with Rust 2024 edition support using `cargo build --release --locked --manifest-path desktop/Cargo.toml`. Copy the resulting executable to `desktop/cogniva-codex.exe`. Keep build output and credentials out of Git. On a Linux Docker host run `python3 install.py` for a loopback-only instance. Without a public HTTPS address, remote cloud pairing is unavailable.

Run the tests with Python 3.13 and IANA timezone data using `python3 -m unittest discover -s tests`.

[个人使用许可 / Personal Use License](LICENSE) · [第三方组件 / Third-party notices](THIRD_PARTY.md)

允许个人非商业自托管与修改。商业使用需另行书面授权。The source is available for non-commercial personal self-hosting and modification. Commercial use requires separate written permission.
