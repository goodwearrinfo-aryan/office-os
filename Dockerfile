# Office OS: dashboard, HTTP API and MCP server over an office brain.
# Standard library only, so the image is Python and this package, nothing else.
#   docker build -t office-os .
#   docker run --rm -p 4747:4747 -v /srv/office:/office:ro -v office-os-state:/state \
#     -e OFFICE_OS_SSO=proxy -e OFFICE_OS_SSO_SECRET_FILE=/run/secrets/sso office-os
FROM python:3.12-slim

LABEL org.opencontainers.image.title="office-os" \
      org.opencontainers.image.description="Dashboard, HTTP API and MCP server for the office agent system"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OFFICE_OS_HOST=0.0.0.0 \
    OFFICE_OS_PORT=4747 \
    OFFICE_TREE=/office \
    OFFICE_OS_STATE=/state \
    MINI_OFFICE_ROOT=/mini

RUN groupadd --system --gid 10001 office \
 && useradd --system --uid 10001 --gid office --home-dir /state --shell /usr/sbin/nologin office \
 && mkdir -p /state /office /mini \
 && chown office:office /state && chmod 700 /state

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY office_os ./office_os
RUN pip install --no-cache-dir --no-deps . && rm -rf /app/office_os /root/.cache

USER office
EXPOSE 4747
VOLUME ["/state"]
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:4747/healthz', timeout=4).status == 200 else 1)"

ENTRYPOINT ["office-os"]
CMD ["serve"]
