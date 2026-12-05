# Agent environment: the repository at the recorded base commit, ready for development.
FROM python:3.12.16-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates less && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*' \
 && git config --system user.email dev@example.com && git config --system user.name developer
WORKDIR /app
# Shallow-fetch exactly the base commit: no newer upstream history is visible.
RUN git init -q . && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 && git checkout -q FETCH_HEAD \
 && git remote remove origin && git rev-parse HEAD > /opt/base_commit
RUN pip install --no-cache-dir pytest==9.0.2 iniconfig==2.3.0 pluggy==1.6.0 packaging==26.0 pygments==2.20.0 && pip install --no-cache-dir -e .
RUN (id -u agent >/dev/null 2>&1 || useradd -m agent) && chown -R agent:agent /app
