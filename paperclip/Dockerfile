ARG NODE_IMAGE=node:24.24.0-trixie-slim@sha256:dba4ec110a0d6a2f5c030319586a231e634325e344b80577e25f9cbf303aa6f7
FROM ${NODE_IMAGE} AS installed
WORKDIR /home/node
COPY --chown=node:node package.json package-lock.json ./
USER node
# Use the remote runner and embedded DB. Local vendor CLIs are not needed.
# Only the PostgreSQL package needs its symlinks hydrated for this server.
RUN --mount=type=cache,target=/home/node/.npm,uid=1000,gid=1000,id=cogniva-npm \
    npm ci --prefer-offline --maxsockets=32 --omit=dev --omit=optional --ignore-scripts --no-audit --no-fund --loglevel=http \
    && npm rebuild @embedded-postgres/linux-x64 --no-audit --no-fund

# Keep npm's verified layer instead of copying the entire dependency tree
# into a second layer. The npm cache is mounted outside the image.
FROM installed AS runtime
USER root
RUN mkdir /paperclip && chown node:node /paperclip
USER node
RUN node -e "const v=require('./package.json').dependencies.paperclipai; for (const name of ['paperclipai','@paperclipai/server']) if (require('./node_modules/'+name+'/package.json').version!==v) throw Error(name); require('fs').accessSync('node_modules/@paperclipai/server/dist/index.js')"
LABEL org.opencontainers.image.version="2026.1221.0" io.cogniva.paperclip.release="2026.1221.0-r1"
CMD ["node","node_modules/@paperclipai/server/dist/index.js"]
