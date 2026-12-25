ARG NODE_IMAGE=node:24.24.0-trixie-slim@sha256:dba4ec110a0d6a2f5c030319586a231e634325e344b80577e25f9cbf303aa6f7
ARG DEPS=installed
FROM ${NODE_IMAGE} AS installed
WORKDIR /home/node
COPY --chown=node:node package.json package-lock.json ./
USER node
RUN npm ci --omit=dev --no-audit --no-fund

FROM ${DEPS} AS packages
FROM ${NODE_IMAGE} AS runtime
WORKDIR /home/node
RUN mkdir /paperclip && chown node:node /paperclip
COPY --chown=node:node package.json package-lock.json ./
COPY --from=packages --chown=node:node /home/node/node_modules ./node_modules
USER node
RUN node -e "const v=require('./package.json').dependencies.paperclipai; for (const name of ['paperclipai','@paperclipai/server']) if (require('./node_modules/'+name+'/package.json').version!==v) throw Error(name); require('fs').accessSync('node_modules/@paperclipai/server/dist/index.js')"
LABEL org.opencontainers.image.version="2026.1221.0" io.cogniva.paperclip.release="2026.1221.0-r1"
CMD ["node","node_modules/@paperclipai/server/dist/index.js"]
