# Verifier environment: a pristine copy of the repository at the base commit.
# The agent's change arrives as a diff artifact and is applied by grade.py.
FROM python:3.12.16-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates less && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*'
WORKDIR /app
RUN git init -q . && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 && git checkout -q FETCH_HEAD \
 && git remote remove origin
RUN pip install --no-cache-dir pytest==9.0.2 iniconfig==2.3.0 pluggy==1.6.0 packaging==26.0 pygments==2.20.0 && pip install --no-cache-dir -e .
COPY . /tests/
