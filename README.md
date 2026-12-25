# 知衍 · Cogniva

单人自托管的 AI 工作台。用浏览器配置助手、管理成员和继续对话。支持 Hermes、本地 Windows Codex、Dots 和 Grok Bot。当前为预览版。提供简体中文与英文界面。

A personal, self-hosted AI workspace. Install the services on your own server, then choose your assistant, model, channels and agents in the browser. This is a preview for personal evaluation.

## 从零安装 · Install

建议使用全新的 Ubuntu 24.04 LTS x86-64，预留至少 30 GB 磁盘空间。域名的 A 记录指向这台主机。若有 AAAA 记录，IPv6 也要能连到它。允许公网访问 TCP 80 和 443。无需开放数据库或其他服务端口。首次安装需要联网下载容器、npm 包和本地索引模型。

Use a clean Ubuntu 24.04 LTS x86-64 server with at least 30 GB free. Point your DNS name to it, allow inbound TCP 80 and 443, and enter your domain when prompted. Review [install.sh](install.sh) before executing it as root.

```bash
curl -fsSL https://raw.githubusercontent.com/lengyudiewu/Cogniva/v0.3.0-preview.2/install.sh | sudo bash
```

在本人的服务器终端按提示输入域名，例如 `cogniva.example.org`。安装器按需安装 Docker 和 Compose，校验发行包，启动服务，通过 Caddy 申请 HTTPS 证书。安装成功后终端直接显示登录地址、账号和随机临时密码。首次登录必须设置新密码才能继续。请勿分享终端截图。

Enter the domain in your server terminal. The installer prepares Docker Compose, verifies the archive and sets up HTTPS with Caddy. The terminal displays the URL, account and a random temporary password. You must choose a new password before continuing. Keep the terminal output private.

登录后再选时区、助手、模型、消息通道和成员。可以跳过暂时不用的功能。接入 Dots 或 Grok Bot 时，在目标账号完成原生授权，配对码只在本人的授权页面使用。Windows 客户端只连接你信任的工作台，接入后可访问本机项目并发起操作。请勿公开分享邀请、二维码、个人数据或密钥。

## 维护 · Maintenance

- 在服务器终端重看仍有效的首次登录信息 / Initial login details — `sudo python3 /opt/cogniva/install.py login-info`
- 检查服务 / Status — `sudo python3 /opt/cogniva/install.py status`
- 重设密码 / Reset password — `sudo python3 /opt/cogniva/install.py reset-password`
- 安装中断可重跑同版本、同域名的安装命令。不要删除数据卷。重跑不会升级版本或重置账号。
- If HTTPS fails, check DNS and port reachability, then inspect `sudo docker logs --tail 50 cogniva-ingress-1` locally. Rerun the same command to resume.
- Preserve `/opt/cogniva/.local` and all `cogniva_` volumes. These include user data, sessions, OpenBao storage, local unsealing material and TLS state. Host administrators have access to sensitive data. Protect backups accordingly.
- 此版本不自动导入历史数据。实际第三方授权、费用及通道可用性由各服务提供方和账号决定。

## 源码 · Source

The release archive includes the Python wheels pinned in [wheels.json](wheels.json) and the Windows client. To build from a checkout, download the listed wheels into their specified paths, verify their hashes, then build the client on Windows x64 with Rust 2024 edition support using `cargo build --release --locked --manifest-path desktop/Cargo.toml`. Copy the resulting executable to `desktop/cogniva-codex.exe`. Keep build output and credentials out of Git. On a Linux Docker host run `python3 install.py` for a loopback-only instance. Without a public HTTPS address, remote cloud pairing is unavailable.

Run the tests with Python 3.13 and IANA timezone data using `python3 -m unittest discover -s tests`.

[个人使用许可 / Personal Use License](LICENSE) · [第三方组件 / Third-party notices](THIRD_PARTY.md)

允许个人非商业自托管与修改。商业使用需另行书面授权。The source is available for non-commercial personal self-hosting and modification. Commercial use requires separate written permission.
