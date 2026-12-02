# Agent environment: the repository at the recorded base commit, ready for development.
FROM node:22.23.5-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates python3 && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*' \
 && git config --system user.email dev@example.com && git config --system user.name developer
WORKDIR /app
# Shallow-fetch exactly the base commit: no newer upstream history is visible.
RUN git init -q . && git remote add origin https://github.com/colinhacks/zod.git \
 && git fetch -q --depth 1 origin e8e206fa33ac5fe7ce20a2beb12d57b1cb3df653 && git checkout -q FETCH_HEAD \
 && git remote remove origin && git rev-parse HEAD > /opt/base_commit
RUN npm install -g pnpm@10.12.1 && pnpm install --frozen-lockfile --ignore-scripts
RUN (id -u agent >/dev/null 2>&1 || useradd -m agent) && chown -R agent:agent /app
