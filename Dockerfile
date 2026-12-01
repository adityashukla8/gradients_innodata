# TaskForge runner image: everything needed to validate (and optionally generate) tasks.
# Uses the host Docker daemon through its socket; mount the workspace at the same
# absolute path inside and outside the container (Harbor bind-mounts trial dirs):
#
#   docker build -t taskforge .
#   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD":"$PWD" -w "$PWD" \
#       taskforge make validate
#
FROM docker:29-cli
RUN apk add --no-cache python3 py3-pip git make bash nodejs npm curl
RUN pip install --no-cache-dir --break-system-packages uv==0.9.7
COPY pyproject.toml README.md /opt/taskforge/
COPY taskforge /opt/taskforge/taskforge
RUN uv venv /opt/venv --python python3 && uv pip install --python /opt/venv/bin/python /opt/taskforge
ENV PATH="/opt/venv/bin:$PATH" PY=/opt/venv/bin/python HARBOR=/opt/venv/bin/harbor
# Generation additionally needs the Claude Code CLI and credentials (ANTHROPIC_API_KEY):
#   npm install -g @anthropic-ai/claude-code
ENTRYPOINT []
CMD ["make", "validate"]
