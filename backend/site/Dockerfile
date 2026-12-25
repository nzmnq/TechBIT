# Builds the site from website/ and serves it with the same engine as Cloudflare, see build.mjs
FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/* \
    && npm install -g --no-audit --no-fund wrangler@4.177.0 \
    && mkdir /work && chown node:node /work
ENV NEXT_TELEMETRY_DISABLED=1 WRANGLER_SEND_METRICS=false CI=1
COPY build.mjs /build.mjs
USER node
WORKDIR /work
CMD ["node", "/build.mjs"]
