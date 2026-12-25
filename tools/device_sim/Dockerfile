# The sandbox for Docker: the firmware from firmware/ on a made-up truck. Built from the root of the repository,
# started by backend/compose.override.yaml. On a Mac without Docker use run.sh.
FROM python:3.13-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:5ceff62b9d773b9c7b6e4f5ff062433c38283a5cc902ebff31dcc8ff19d9d7b8 \
    https://codeload.github.com/lvgl/lvgl/tar.gz/refs/tags/v9.6.1 /tmp/lvgl.tgz
WORKDIR /repo/tools/device_sim
RUN mkdir -p .deps/lvgl && tar xzf /tmp/lvgl.tgz -C .deps/lvgl --strip-components=1 && rm /tmp/lvgl.tgz
COPY firmware/include /repo/firmware/include
COPY firmware/lib /repo/firmware/lib
COPY firmware/src /repo/firmware/src
COPY tools/device_sim/build.py ./
COPY tools/device_sim/core core
COPY tools/device_sim/shim shim
RUN python build.py
COPY tools/device_sim/tests tests

FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 app
WORKDIR /app/tools/device_sim
# Every made-up board loads a copy of its firmware, and the copies are written next to it.
RUN mkdir build && chown app build
COPY --from=build /repo/tools/device_sim/build/device_sim /repo/tools/device_sim/build/module.so \
    /repo/tools/device_sim/build/cab.so build/
COPY tools/device_sim/server.py ./
COPY tools/device_sim/web web
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER app
ENTRYPOINT ["python", "server.py", "--no-build", "--host", "0.0.0.0"]
