# Agent environment: the repository at the recorded base commit, ready for development.
FROM ${base_image}
RUN apt-get update && apt-get install -y --no-install-recommends ${apt_packages} && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*' \
 && git config --system user.email dev@example.com && git config --system user.name developer
WORKDIR /app
# Shallow-fetch exactly the base commit: no newer upstream history is visible.
RUN git init -q . && git remote add origin ${repo_url} \
 && git fetch -q --depth 1 origin ${base_commit} && git checkout -q FETCH_HEAD \
 && git remote remove origin && git rev-parse HEAD > /opt/base_commit
RUN pip install --no-cache-dir ${dev_requirements} && ${install}
RUN useradd -m -u 1000 agent && chown -R agent:agent /app
