# Third-party components

The personal license applies only to original Cogniva code. Provider accounts, credentials, model usage and third-party services remain subject to their own terms. Product names identify integrations.

## Included files

- The [OpenViking memory provider](ops/plugins/openviking/LICENSE) for Hermes is included from [OpenViking examples/hermes-plugin](https://github.com/volcengine/OpenViking/tree/69cfdc1d3f2d37791df9051e500a64a8beae72ee/examples/hermes-plugin), under its MIT license. Its [@openviking/hermes-plugin runtime](ops/plugins/openviking/node_modules/@openviking/hermes-plugin/LICENSE) is version 3.0.2 from npm, under Apache-2.0. Both original notices are included. Cogniva modifies the bundled runtime's shared/flow/capture.mjs and shared/pending-queue.mjs to scope conversation memory extraction separately from task learning.

- The Hermes [Weixin](ops/plugins/weixin/LICENSE) and [Feishu](ops/plugins/feishu/LICENSE) plug-ins retain their MIT licenses. See each plug-in directory for the upstream metadata.
- Rust client sources and dependency versions are in [desktop](desktop). The release includes an x86-64 Windows build. [License notices](desktop/THIRD-PARTY.txt) accompany it. The Windows build does not target UEFI.
- The release includes the seven unmodified Python wheels listed with their PyPI URLs and SHA-256 hashes in [wheels.json](wheels.json). Waitress 3.0.2 uses ZPL 2.1, qrcode 7.4.2 uses BSD, typing_extensions 4.15.0 uses PSF-2.0 and PyPNG 0.20220715.0 uses MIT. Encrypted credential migration uses cryptography 51.0.1 (Apache-2.0 or BSD-3-Clause), cffi 2.1.1 (MIT-0) and pycparser 3.12 (BSD-3-Clause). Notices are in the wheels, including the license in png.py. The offline staging step also preserves the wheels' license directories in ops/_safe.

## Optional download on first use

- Creating a graph workflow requires the official [OpenViking example graph skill](https://github.com/volcengine/OpenViking/blob/v0.5.10/examples/compile/ov-compile-skills/knowledge-graph/SKILL.md). Only the pinned text is fetched, verified and registered with the local OpenViking service. Its upstream license applies.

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

The optional Paperclip archive contains the same locked dependencies and the Node Debian base specified in `paperclip/Dockerfile`. Keep the image notices and complete any required source distribution before publishing the archive. The Paperclip application is MIT licensed. Its dependencies have separate notices, including LGPL and package-specific terms. Review those if you redistribute images or dependencies.

The Weixin and Feishu plug-ins come from [hermes-official-plugins](https://github.com/NousResearch/hermes-official-plugins), revisions 29d4315d151fed9cd4c8c4e196f3dc5007ad4167 and 7828002508f90f974b9381c6c0dcc5a72e044526 respectively.

## Product identification

Hermes Agent (Nous Research) and Codex (OpenAI) use the respective desktop app icons for identification. Dots uses its ChatGPT host's OpenAI mark. OpenAI and Grok SVGs are from [Lobe Icons](https://github.com/lobehub/lobe-icons). All marks belong to their owners. No endorsement is implied.

MIT License

Copyright (c) 2023 LobeHub

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## ZIP certificate import

[JSZip 3.10.1](https://github.com/Stuk/jszip/tree/v3.10.1) is distributed locally as web/jszip.js using the unmodified dist/jszip.min.js browser build under its MIT license.

```text
Copyright (c) 2009-2016 Stuart Knightley, David Duponchel, Franz Buchinger, António Afonso

pako — Copyright (C) 2014-2017 by Vitaly Puzrin and Andrei Tuputcyn
lie — Copyright (c) 2014-2018 Calvin Metcalf, Jordan Harband
immediate / setImmediate — Copyright (c) 2012 Barnesandnoble.com, llc, Donavon West, Domenic Denicola, Brian Cavalier
readable-stream — Copyright Node.js contributors. All rights reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

### OpenViking Context for Codex

The Windows client embeds the [OpenViking agent hook plugin](https://github.com/volcengine/OpenViking/tree/v0.5.10/examples/agent-hook-plugin) 1.0.6 from v0.5.10, Apache-2.0. The original license is included in the plugin. Cogniva packages the Codex runtime only, adapts the manifests and launches the upstream hooks and MCP proxy through `desktop/cogniva.mjs`. Usage-report hooks are omitted. Rebuild `desktop/openviking.json` with `python desktop/pack_openviking.py <OpenViking checkout>` before recompiling the client if the launcher changes.
