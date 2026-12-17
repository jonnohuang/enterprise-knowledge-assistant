FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS dependencies
COPY --from=uv /uv /bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY wheels/ /wheels/
RUN uv export --locked --offline --no-dev --no-emit-project --output-file requirements.txt && \
    uv venv --python /usr/local/bin/python /opt/eka && \
    uv pip sync --python /opt/eka/bin/python --require-hashes --no-index --find-links /wheels requirements.txt

FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 EKA_DATABASE=/var/lib/eka/corpus.db
WORKDIR /app
COPY --from=dependencies /opt/eka /opt/eka
COPY src/eka/ src/eka/
COPY data/corrective/profiles.lock.json data/corrective/profiles.lock.json
RUN chmod -R a+rX /app/src && install -d -m 0700 -o 10001 -g 10001 /var/lib/eka && mkdir /corpus && \
    mkdir /opt/eka-data && \
    /opt/eka/bin/python -m src.eka.demo build-portfolio-snapshot /opt/eka-data/portfolio.db && \
    chmod 0444 /opt/eka-data/portfolio.db
VOLUME ["/var/lib/eka"]
USER 10001:10001
ENTRYPOINT ["/opt/eka/bin/python", "-m", "src.eka.demo"]
CMD ["serve"]
