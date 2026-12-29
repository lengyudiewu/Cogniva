# 知衍 · Cogniva

单人自托管的 AI 工作台。用浏览器配置助手、管理成员和继续对话。支持 Hermes、本地 Windows Codex、Dots 和 Grok Bot。当前为预览版。提供简体中文与英文界面。

A personal, self-hosted AI workspace. Install the services on your own server, then choose your assistant, model, channels and agents in the browser. This is a preview for personal evaluation.

## 从零安装 · Install

建议全新 Ubuntu 24.04 LTS x86-64，预留 30 GB 可用空间。安装器通过 HTTPS 查询 api.ipify.org，失败时尝试 checkip.amazonaws.com。需要能路由到本机的公网 IPv4 和可下载镜像、工具及索引模型的网络。默认使用 TCP 80 和 443，端口已占用时按提示输入可用端口，并在防火墙中放行。安装前可查看 [install.sh](install.sh)。

Use Ubuntu 24.04 x86-64 with 30 GB free. The installer detects the public IPv4 via api.ipify.org or checkip.amazonaws.com. It must route back to this server. Enter alternative ports if prompted and allow the chosen ports through your firewall. Review the script before running it as root.

```bash
curl -fsSL https://raw.githubusercontent.com/lengyudiewu/Cogniva/main/install.sh | sudo bash
```

新装和更新均使用这条命令。脚本下载完成后，会显示第 1 步「检查系统环境」。

Use the same command for installation and updates. After the script downloads, step 1 checks the system.

### 进入工作台 · First sign-in

1. 首次安装自动为公网 IP 申请 HTTPS 证书。首次签发失败时可以通过 HTTP 继续。按终端显示的完整地址访问，用临时密码登录并设置新密码。已有 HTTPS 站点不会因重跑安装或续期失败自动降级。
2. 确认时区。可以继续用 IP，也可以输入域名，先将域名的 A 记录指向这台服务器。两种地址均可选择是否开启 HTTPS。切换访问地址后需重新登录。
3. 开启 HTTPS 可选自动申请或导入。每次导入一套证书。把证书、私钥及中间证书拖到同一个区域，可分次补齐。也可以直接拖入 ZIP，浏览器在本地读取其中的证书文件，保存时只提交所选材料。加密 ZIP 请先解压。系统会识别文件类型并提示缺少的内容，也支持包含私钥的合并证书文件。支持 PEM、CRT、CER、DER、KEY 和 PFX/P12。原文件带密码时按提示输入。服务器设置可导出当前 IP 或域名证书。合并 PEM 含私钥，可直接用于同一地址重装，请妥善保管。手动证书需自行更换，到期前也可改用自动申请，验证成功后由 Caddy 管理新证书。
4. 选择助手或暂不启用，按需设置模型、通道和成员。自动学习在知识库内单独开启。开启后，网页对话、个人助手的微信、飞书和 Telegram 私聊、提交的资料及计划成果可交给提炼模型处理，可能产生模型费用。普通团队工单不会因标记完成而自动提炼，成员可主动提交。暂停不会删除已有经验，重新开启不会自动补扫历史。外部设备的历史同步需另外启用。

**HTTP 不加密密码、证书私钥、模型密钥或对话内容。** 仅在可信网络中使用，建议先启用 HTTPS 再传输敏感信息。依赖 HTTPS 的远程成员接入会暂时停用。限流解除后可从服务器设置再次启用 HTTPS。

自动申请和续期时，公网 TCP 80 要能到达知衍的 HTTP 入口。若 HTTP 改用 18080，可将公网 80 转发至本机 18080，或在原站点将 `/.well-known/acme-challenge/` 原路径转发至该入口并保留 Host。域名也可通过公网 TCP 443 直通知衍 HTTPS 端口进行 TLS-ALPN 验证。IP 自动验证使用 80。验证入口请保留供续期使用。日常访问可使用其他端口。无法提供验证入口时，可导入由其他方式取得的有效证书。

Open the printed address and change the temporary password. Only initial IP issuance failure allows automatic HTTP fallback. HTTP exposes passwords, keys and messages in transit. Use a trusted network and enable HTTPS before sending sensitive information or connecting remote members. IP addresses and domains both support HTTPS. Use automatic issuance or drop the certificate, key and intermediate certificates into the same import area. Add them together or as needed. A single bundle is also supported. Protect exported private keys. Replace manual certificates before expiry or switch to a new automatically managed certificate. Keep public TCP 80 forwarded to the HTTP port for validation and renewal. Domains can also use TCP 443 with TLS passthrough. Use the port in the printed URL when browsing.

Choose an assistant or skip it. Models, channels and members can be managed later. Automatic learning is optional in Knowledge. Web chats, direct messages to the personal assistant on WeChat, Feishu and Telegram, submitted materials and scheduled results may incur extraction charges. Completing a regular team task does not submit it for learning. Members can submit results explicitly. Desktop history sync remains a separate choice.

接入 Dots 或 Grok Bot 时，在目标账号完成原生授权，配对码只在本人的授权页面使用。Windows 客户端只连接你信任的工作台，接入后可访问本机项目并发起操作。请勿公开分享邀请、二维码、个人数据或密钥。

Switching addresses requires signing in again and restarts Paperclip. Some integrations may require reauthorization.

## 成员连接 · Member connections

Windows 上先登录本机 Codex。默认只连接当前项目，也可选择一个指定目录。先选只读或可写，再将指引交给本机 Codex 下载并核对程序，回到知衍确认电脑和授权范围。单项目可从网页直接交办。只有明确选择全部项目时才开放团队转派，跨会话记忆另行授权。旧版电脑升级前先等原有任务结束再断开重配。客户端未签名，无需配置开机启动。退出连接程序或电脑休眠会离线。

Dots 和 Grok Bot 在已登录的同一浏览器打开授权链接时，知衍可以匹配待接入的成员。检查客户端、回调地址、成员和权限后批准。也可以手动配对。Grok 例程另需填写 Webhook，保存后会发起唤醒测试。

Sign in to Codex on Windows. Select the current project or another directory, choose read-only or writable access and paste the instructions into Codex. Confirm the device and scope in Cogniva. All-project access is optional and is required for peer assignments. Archiving needs separate approval. The client is unsigned.

For Dots or Grok Bot, open the authorization link in your signed-in browser. Check the client, callback, member and permissions before approving. Manual pairing remains available. Saving a Grok routine also tests its webhook.

### 成员协作 · Delegation

知衍按成员类型在 Paperclip 建立独立的工具权限和网关。工具授权、工单、评论和运行记录由 Paperclip 管理。协作显示在 Agent 动态里。Hermes 通过内网 HTTPS 接收任务，使用独立的协作会话和主模型。个人对话与工作台助手保留各自的上下文。

新版 Windows 连接程序为知衍启动的 Codex 任务临时提供网关访问。其他成员派来的任务只在已接入全部项目的电脑上开独立只读会话。桌面独立会话不自动获得团队工具。Dots 和 Grok Bot 沿用原生接单和派单权限。本版 Grok Bot 接单时只能使用 Paperclip 自带的工具，新增外部工具仍受其客户端能力限制。

Paperclip manages tool access, issues, comments and runs. The private Hermes gateway uses a separate collaboration profile. The Windows connector grants tool access for a managed turn only. Peer requests require the updated all-projects connector and run in a new read-only session. Existing independent desktop sessions are unchanged. Dot can use assigned tools and Grok Bot uses the runner's built-in tools.

此次升级包含服务编排和初始化变更，需完整部署并更新 Windows 连接程序。请保留现有数据卷。仅替换网页文件无法完成升级。

## Hermes

个人助手负责消息通道，工作台助手负责网页浮窗。可以分别设置名称和头像。不绑定消息通道也可以直接使用网页对话。两者使用独立的 Hermes 配置目录和会话，共享同一工作空间的模型资源。可以分别设置默认模型，或在对话里单独选择。思考强度和速度按模型能力显示。

The personal assistant handles messaging channels. The floating assistant uses a separate Hermes profile. They share configured model resources. Set independent defaults or change models in a conversation. Reasoning and speed controls depend on the selected model.

在任务详情里点工作台助手，问“带我看看它的结果”，就能查看这条任务的成果。还可以问“知识提炼现在跟着哪个模型？”或“今天怎么没收到日报？”。助手会根据当前配置和执行记录回答。需要自己确认的操作仍由你完成。

在「设置 → 个人与助手 → 服务器助手 → 对话压缩与后台复盘」中，可以分别指定哪些助手自动压缩长对话、哪些助手在回复后复盘。保存后会重新连接 Hermes。复盘由 Hermes 根据会话条件触发，可能产生模型费用。知识库的自动学习开关单独管理。

Ask the workbench assistant about a task from its detail view, or ask which model is used for extraction and why a daily report is missing. Settings lets you adjust long-conversation compression and background review for each assistant. Saving reconnects Hermes. Reviews can incur model charges. Automatic learning is managed separately in the knowledge library.

在首次设置或工作台的模型设置中选择主模型。工作台助手和知识提炼可跟随兼容的主模型，也可单独指定。更改主模型时，单独指定的选项保持不变。按服务商要求使用 API 密钥或账号授权。验证新模型会发出测试请求。跳过助手也可选择本地或外部知识检索模型。

新绑定的微信、飞书和 Telegram 默认使用本人私聊作为该平台的 Hermes 主会话，接收定时结果和跨平台消息。已有绑定升级后可在「管理通道」中核对开关。「知衍主动通知」另行选择。微信试发前请先从手机向助手发一条消息。

Set your primary model in setup or from the workspace. The workbench and knowledge extraction can follow a compatible primary model or use separate selections. Verification sends a test request. Knowledge search remains available without an assistant.

New Weixin, Feishu and Telegram connections use your private chat on each platform as the Hermes home for scheduled results and cross-platform messages. Review existing connections under Manage channels after an upgrade. Cogniva notifications have a separate destination. Message the assistant from Weixin before testing delivery.

## 维护 · Maintenance

- 安装日志在服务器的 `/var/log/cogniva-install.*`，仅管理员可读。不要公开日志。 / Keep installer logs private.
- 支持从 preview.2 至 preview.7 R9、preview.10、preview.10-r2、preview.11 和 preview.12 更新。重跑安装命令会检查已安装文件，更新代码并重启相关服务。旧版本文件副本位于 `.local/preview.N-original`。 / Running the installer updates supported versions in place and restarts affected services.

- 在服务器终端重看仍有效的首次登录信息 / Initial login details — `sudo python3 /opt/cogniva/install.py login-info`
- 检查服务 / Status — `sudo python3 /opt/cogniva/install.py status`
- 重设密码 / Reset password — `sudo python3 /opt/cogniva/install.py reset-password`
- 安装命令始终指向最新发布包。安装中断可重跑，已是当前构建时会复用本地文件。请保留数据卷。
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

The release archive includes the Python wheels pinned in [wheels.json](wheels.json) and the Windows client. To build from a checkout, download the listed wheels into their specified paths, verify their hashes, run `python3 -IB ops/prepare_safe.py` to stage the Linux x64 credential transfer dependencies, then build the client on Windows x64 with Rust 2024 edition support using `cargo build --release --locked --manifest-path desktop/Cargo.toml`. Copy the resulting executable to `desktop/cogniva-codex.exe`. Keep build output and credentials out of Git. On a Linux Docker host run `python3 install.py` for a loopback-only instance. Without a public HTTPS address, remote cloud pairing is unavailable.

Run the tests with Python 3.13 and IANA timezone data using `python3 -m unittest discover -s tests`. The credential migration tests also require the packaged Linux dependencies or a matching cryptography installation with Argon2id support on the test host.

### 隔离验收 · Offline integration tests

在开发用源码目录运行 `python3 -IB tests/run_lab.py`。需要 Python 3.13、本机 Docker Compose、`compose.yaml` 中锁定的镜像、`wheels.json` 中的依赖和 `.local/models/bge-small-zh-v1.5-f16.gguf`。运行前会校验文件摘要。命令在两个空白环境依次验证成员协作和工作空间，使用真实的框架服务，推理和消息平台使用隔离测试端点。无需提供账号或密钥。工作空间测试会等待真实定时任务触发，并检查迁移后续聊、跨客户端同步和设备重新授权，建议预留 15 分钟。可在命令末尾加 `team` 或 `workspace` 单独复测。

Run this command from a prepared source checkout with Python 3.13 and local Docker Compose. Cache the pinned images, wheels and embedding model first. The runner uses two disposable projects with internal networks, no published ports and no downloads. It removes its own test containers, networks and volumes after each suite. Allow about 15 minutes for the workspace suite. It waits for the native scheduler and checks restored conversations, cross-client synchronization and device reauthorization. It does not test public HTTPS, real cloud logins or external deliveries.

升级 Hermes 或微信插件前请复测分段补发。当前固定版本的通用直发接口只返回成败，知衍对自动通知使用插件内部的文本发送和续发接口，沿用原生分段规则和消息编号。手动试发保留原生发送回执检查。

Re-run the workspace suite before upgrading Hermes or the Weixin plug-in. Automated notices use the pinned adapter’s internal text and resume methods to retain the partial delivery receipt. The generic one-shot interface reports success or failure only.

[个人使用许可 / Personal Use License](LICENSE) · [第三方组件 / Third-party notices](THIRD_PARTY.md)

允许个人非商业自托管与修改。商业使用需另行书面授权。The source is available for non-commercial personal self-hosting and modification. Commercial use requires separate written permission.

## 知识库与凭证

在「知识库」中阅读原文、查看引用、检索 OpenViking 内容，在「提炼管理」为自动记忆、Wiki、关系图和跨资料分析选择模型。首次生成关系图需要联网获取固定版本的 OpenViking 示例技能。提炼会将选定资料送给选择的模型，可能产生费用。个人助手和工作台助手分别保留自己的记忆。共享后，获准的成员可以检索或读取资料，撤回会阻止后续读取，无法收回已经发送的内容。

「知识库 → 成员手记」读取 OpenViking 中按网关身份分开的记录。成员可自行保存个性偏好、记忆、经验、反例和技能说明，再通过同一身份查回。手记只对本人和该身份开放。多个 Grok Bot 共用同一身份。个人助手与协作任务共用 Hermes 协作工具，个人助手和工作台助手的原生会话与私人记忆仍分开。请勿在协作工具中存放个人会话、凭证或机密。

电脑重装后，重新接入同一台知衍服务器并授权任务，Codex 可查回已保存的手记。手记不包含客户端的全部设置，不会自动安装或运行技能。云端成员能否调用这些工具取决于对应客户端。导出时选择「记忆、人物、技能和成员手记」可包含手记。重装服务器前请另外保存数据卷和恢复资料。

### Codex 跨会话记忆

在「Agent → 本机 Codex」配对或管理时可开启「跨会话记忆」，默认关闭。先配置知识提炼模型。Windows 需要 Node.js 22 或更高版本和支持插件的 Codex。连接器自带 OpenViking Context，安装后在 Codex 中信任该插件的钩子，再新建会话。

- 授权项目的对话与工具输入、结果由 OpenViking 官方插件处理，可能发送给提炼模型。工具内容也可能包含敏感信息。单项目按当前工作目录判断，共享同一人的知识库身份。团队转派的独立会话不加载该插件。
- 接入所有项目后，可选「导入已有历史会话」。首次授权时固定导入范围，包含本机已归档的会话。只导入用户和助手的可见文本，不补录旧工具调用。待处理的文件不影响其他正常文件。也可以在知识库手动导入选定的会话文件。
- 重装电脑前先确认需要的原文已在「知识库 → 对话档案」中。重装后重新配对同一站点并启用记忆，新会话可召回已提炼的经验。授权全部项目时，Codex 还可以通过 OpenViking 的只读工具查询会话原文。后台提炼需要时间，原文入库和记忆生成可能先后完成。
- 关闭记忆或断开设备会撤销该设备的访问权限。已保存的历史继续留在服务器。此功能不重建 Codex 侧栏、项目文件或本地设置。若同时重装服务器，先另做备份。

**Codex memory** is optional. Configure an extraction model, enable cross-session memory when pairing or managing the PC and trust the OpenViking Context hooks in Codex. Use Node.js 22+ and a plugin-capable Codex. Authorized conversations and tool data can reach the extraction model. All-project access also enables read-only history tools and an optional one-time import of saved conversation text. After a PC reinstall, pair with the same site and enable memory again. Saved history and extracted context remain on the server. Local threads, files and settings are not recreated.

本地索引使用随安装提供的 BGE 模型。长文优先取摘要，限制进入向量模型的片段长度。原文保留在 OpenViking，可打开阅读和查看版本。知识图谱展示原生输出的关系和方向，缺少关系数据时保留空态。

「凭证」使用 OpenBao 版本化保存。只有模型凭证能单独授权成员通过受限工具调用，成员不会收到密钥。其他凭证用于私人保管。请妥善保管恢复材料。

The knowledge library and credential vault use OpenViking and OpenBao. The bundled BGE embedder prefers summaries and limits the length of the text it indexes. The full document stays in OpenViking. The graph view uses the relationships emitted by its native compiler. Only compatible model entries can be granted to agents. The other entries remain private. Model-based extraction and computer sync require explicit setup. Selected text may reach the configured provider. Review the privacy scope and cost before enabling either option. Revoking future access cannot recall data already delivered.

## 工作总览与模型用量

首页和办公室按 Paperclip 的成员与任务展示工作进度。点击「老板」查看各成员的观察和本人的纠正记录。用量页汇集可用的模型回执，可设置汇率和共享订阅的分摊范围。缓存命中计入输入总量。Hermes 负责的协作任务优先使用其原生回执，避免与 Paperclip 重复汇总。按提供方单价估算的金额会单独标识。第三方没有提供的用量不会补算成真实账单。

## 调度与内容备份

- 启用 Hermes 后可在「调度」创建计划、查看助手创建的计划、调整时间或暂停。执行时间沿用工作空间时区。原生计划明确指定其他时区时保留它的设置。Agent 任务、内容备份与助手原生计划支持五字段 Cron。
- 「调度」也能查看和暂停知识提炼。知识任务由 OpenViking 自己触发，计划只登记一次。当前打包版本按 Asia/Shanghai 确定提炼时刻，页面换算为工作空间当地时间。修改工作空间时区不改变这项原生计划的触发时刻。
- 每日研究可选「多人协作研究报告」。周日加入周报，月末加入月报。作者提供的精华通过通知通道直接发送，全文默认存入私有知识库。在「执行记录」查看工单、刊物或备份详情。助手自己创建的原生任务可从各自计划查看触发记录及可用的原文。微信会话失效时，请先给助手发一条消息。分段投递中途明确失效时，收到新消息后只续发剩余部分。已送达或送达情况不明的内容不会自动重发。
- 「设置 → 备份与迁移」可手动导出，未启用助手也能使用。定时备份使用 Hermes 的无模型任务。两种方式都在本机服务的数据卷生成 ZIP，知识内容由 OpenViking 导出为 OVPack。下载时需要重新验证密码。
- **内容备份 ZIP 没有加密，可能包含私人资料和会话原文。** 备份文件和源资料在同一台服务器上，请另行安全保存到其他设备并留意磁盘容量。网页问答的敏感过滤不覆盖原生会话和文档。内容包不含凭证库、登录授权或运行环境。不能单靠它恢复整台服务器。

### 迁移到另一台知衍 · Moving to another workspace

在原站生成内容备份，按需选择资料、会话和归档进度、记忆与技能、提炼结果、资源库、设置。新站完成首次设置后，在「备份与迁移」选择内容包并预览。默认保留新站设置。相同条目跳过，冲突保留本地版本。中断后重新预览，继续导入剩余内容。恢复归档原文和匹配的断点时，请选择「会话和归档进度」并保持目标站归档暂停。旧包缺少断点时，重新开启归档可能从头处理。迁移不会自动恢复成员授权或启动提炼。团队技能以私人资料保存，确认内容后再决定是否注册。

勾选「会话和归档进度」可带走个人助手和工作台助手的网页问答。在新站配置好助手后，打开原对话直接发送下一条消息。知衍会先把备份中的问答导入对应的 Hermes 会话。旧工具操作不会重新执行。如果对话超出 Hermes 单次导入限制，原文仍可查看，需要新建对话继续。

凭证柜另用迁移口令生成加密文件。在新站预览后确认导入，重新分配使用权。保管好独立口令。运行环境、整机备份与程序版本回退单独处理。

Export a content ZIP on the source instance. In the destination's backup and migration settings, preview the selection before importing. A conflict keeps the local item. Export current cabinet records separately with a transfer passphrase. Reconnect agents and explicitly grant access on the new instance. To continue personal and workspace chats, select “Chats and archive progress”. Once the assistant is configured, your first follow-up restores the saved exchange in Hermes without replaying tool actions. If a chat exceeds the Hermes import limits, you can still read the transcript and start a new chat.

## 回收站 / Trash

资源库和凭证的回收站各自有一个齿轮入口。默认不自动清理，也可以设置保留 7、30 或 90 天。启用后每小时检查一次，从移入回收站起计算，包括过去移入的项目。恢复的项目不再参与清理。到期的凭证会连同历史版本一起从 OpenBao 永久删除。清理不会修改已有备份。

Resource and credential trash have separate settings. Automatic cleanup is off by default. Choose 7, 30 or 90 days to enable hourly checks based on the original removal time, including existing trash. Restored items are excluded. Expired credentials and their full version history are permanently removed from OpenBao. Existing backups are unchanged.

## 资源库 / Resource library

资源库管理图片和普通附件，按内容去重。证书通过服务器设置导入。上传文件不会加入知识库。手动备份和新建定时备份默认包含资源库，已有定时计划请在备份内容中勾选「资源库」。下载 ZIP 保存到服务器以外。迁移到新站时，图片、附件、分组、标签、归类规则、收藏和回收站会恢复到新站选用的存储位置。需要迁移助手头像时，导出和导入都应勾选「成员配置和工作空间偏好」。新站已有设置优先，外部成员需重新接入。做整机备份时请在停止写入后一并保存 accounts 卷（含 space.db 和 resources 目录）和 resources 卷（含 files 目录）。独立卷可以映射到其他磁盘，默认可能和数据卷共用磁盘。

The library manages platform images and attachments independently of the knowledge base. Import certificates through server settings. Manual backups and new schedules include the library by default. Select it explicitly in older schedules. Download the ZIP off the server. Files, groups, tags, rules, favorites and trash restore into the destination storage. To migrate assistant pictures, include workspace preferences in both export and import. Local settings win conflicts. Reconnect external members separately. For a consistent full backup, stop writes and preserve both the accounts volume (space.db and resources) and the resources volume (files). Separate volumes may share one disk.

## Overview, schedules and backups

The dashboard uses Paperclip activity and available usage receipts. Cached input is part of total input. A Hermes run mirrored by Paperclip is counted once. Price estimates and allocated subscriptions may differ from the provider's invoice. Hermes runs scheduled tasks in the workspace time zone unless a job has its own zone. Agent tasks, content backups and native assistant jobs support five-field Cron expressions. OpenViking schedules its own compilations using Asia/Shanghai in this release. The workspace converts the next run to your time zone. For collaborative research reports, the original brief goes to your notification channel and the full article stays private. If a Weixin session expires partway through a long message, the next inbound message lets Hermes resume the confirmed remainder. An uncertain delivery does not trigger another automatic send.

Manual backups work without an assistant. Scheduled backups use Hermes without a model call. Both create a ZIP in the server's data volume and use native OpenViking OVPack exports. **These files are unencrypted and can include private conversations.** Save a protected copy off the server. Review the export receipt for missing vectors or omitted messages. Content backups exclude the credential vault and sign-in secrets. They do not replace a full system backup.
