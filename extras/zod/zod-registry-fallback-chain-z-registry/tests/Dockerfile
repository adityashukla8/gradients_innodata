# Verifier environment: a pristine copy of the repository at the base commit.
# The agent's change arrives as a diff artifact and is applied by grade.py.
FROM node:22.23.5-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates python3 && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*'
WORKDIR /app
RUN git init -q . && git remote add origin https://github.com/colinhacks/zod.git \
 && git fetch -q --depth 1 origin e8e206fa33ac5fe7ce20a2beb12d57b1cb3df653 && git checkout -q FETCH_HEAD \
 && git remote remove origin
RUN npm install -g pnpm@10.12.1 && pnpm install --frozen-lockfile --ignore-scripts
COPY . /tests/
