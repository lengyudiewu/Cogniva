# Third-party components

The personal license applies only to original Cogniva code. Provider accounts, credentials, model usage and third-party services remain subject to their own terms. Product names identify integrations.

## Included files

- The Hermes [Weixin](ops/plugins/weixin/LICENSE) and [Feishu](ops/plugins/feishu/LICENSE) plug-ins retain their MIT licenses. See each plug-in directory for the upstream metadata.
- Rust client sources and dependency versions are in [desktop](desktop). The release includes an x86-64 Windows build. [License notices](desktop/THIRD-PARTY.txt) accompany it. The Windows build does not target UEFI.
- The release includes the four unmodified Python wheels listed with their PyPI URLs and SHA-256 hashes in [wheels.json](wheels.json). Waitress 3.0.2 uses ZPL 2.1, qrcode 7.4.2 uses BSD, typing_extensions 4.15.0 uses PSF-2.0 and PyPNG 0.20220715.0 uses MIT. Notices are in the wheels, including the license in png.py.

## Acquired during installation

The following projects are fetched as separate upstream components. The release does not embed their container images, npm dependency tree or embedding model. Each package keeps its own terms and notices.

| Component | Upstream |
| --- | --- |
| Hermes Agent | [Nous Research](https://github.com/NousResearch/hermes-agent) |
| Paperclip and embedded PostgreSQL | [Paperclip](https://github.com/paperclipai/paperclip) and [npm lock file](paperclip/package-lock.json) |
| OpenViking | [Volcengine](https://github.com/volcengine/OpenViking) |
| OpenBao | [OpenBao](https://github.com/openbao/openbao) |
| Caddy | [Caddy](https://github.com/caddyserver/caddy) |
| llama.cpp | [ggml](https://github.com/ggml-org/llama.cpp) |
| BGE small zh v1.5 | [GGUF artifact](https://huggingface.co/CompendiumLabs/bge-small-zh-v1.5-gguf) and [original model card](https://huggingface.co/BAAI/bge-small-zh-v1.5) |
| Python and Node.js images | [Python](https://hub.docker.com/_/python), [Node](https://hub.docker.com/_/node) |
| Docker and Compose | Ubuntu packages when missing |

The Paperclip application is MIT licensed. Its dependencies have separate notices, including LGPL and package-specific terms. Review those if you redistribute images or dependencies.

The Weixin and Feishu plug-ins come from [hermes-official-plugins](https://github.com/NousResearch/hermes-official-plugins), revisions 29d4315d151fed9cd4c8c4e196f3dc5007ad4167 and 7828002508f90f974b9381c6c0dcc5a72e044526 respectively.
