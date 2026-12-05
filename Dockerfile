# TaskForge runner image: everything needed to validate AND generate tasks.
# Uses the host Docker daemon through its socket; mount the workspace at the same
# absolute path inside and outside the container (Harbor and the grader bind-mount
# trial directories, so the paths must match):
#
#   docker build -t taskforge .
#   # validate the shipped dataset (no API key needed)
#   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD":"$PWD" -w "$PWD" \
#       taskforge make validate
#   # generate new tasks end to end (needs ANTHROPIC_API_KEY)
#   docker run --rm -e ANTHROPIC_API_KEY -v /var/run/docker.sock:/var/run/docker.sock \
#       -v "$PWD":"$PWD" -w "$PWD" taskforge make smoke
#
FROM docker:29-cli
RUN apk add --no-cache python3 py3-pip git make bash nodejs npm curl ripgrep
RUN pip install --no-cache-dir --break-system-packages uv==0.9.7
# Coding agent used by the factory (ideation, implementation, spec writing, blind solvers).
# Alpine needs the system ripgrep instead of the bundled glibc build.
RUN npm install -g @anthropic-ai/claude-code@2.1.329
ENV USE_BUILTIN_RIPGREP=0
COPY pyproject.toml README.md /opt/taskforge/
COPY taskforge /opt/taskforge/taskforge
RUN uv venv /opt/venv --python python3 && uv pip install --python /opt/venv/bin/python /opt/taskforge
ENV PATH="/opt/venv/bin:$PATH" PY=/opt/venv/bin/python HARBOR=/opt/venv/bin/harbor PYTHONUTF8=1
# git refuses to work in a bind-mounted repository owned by another user without this
RUN git config --system --add safe.directory '*'
ENTRYPOINT []
CMD ["make", "validate"]
