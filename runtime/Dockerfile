FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
# This is a workload image. OpenShell supplies the runtime and supervisor.
RUN groupadd --gid 1000 sandbox && useradd --uid 1000 --gid 1000 --home-dir /sandbox --shell /bin/bash sandbox \
    && install -d -m 0700 -o sandbox -g sandbox /sandbox /agent \
    && install -d -m 0755 /opt/guardian
WORKDIR /sandbox
ENV PYTHONDONTWRITEBYTECODE=1
USER sandbox
CMD ["sleep", "infinity"]
