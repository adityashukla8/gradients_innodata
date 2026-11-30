# Verifier environment: a pristine copy of the repository at the base commit.
# The agent's change arrives as a diff artifact and is applied by grade.py.
FROM ${base_image}
RUN apt-get update && apt-get install -y --no-install-recommends ${apt_packages} && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*'
WORKDIR /app
RUN git init -q . && git remote add origin ${repo_url} \
 && git fetch -q --depth 1 origin ${base_commit} && git checkout -q FETCH_HEAD \
 && git remote remove origin
RUN pip install --no-cache-dir ${dev_requirements} && ${install}
COPY . /tests/
