# One image: the Python server plus the three Rust services (see backend/run.py).
# Both stages use the same Debian release, so the programs find the OpenSSL they were built with.
FROM rust:1.100-bookworm AS services
WORKDIR /src
COPY services/ .
# LTO needs more memory than a small build machine has, for a gain we can't notice.
ENV CARGO_PROFILE_RELEASE_LTO=off
RUN cargo build --release --locked --bins && mkdir /out && cp target/release/knowledge target/release/work target/release/assistant /out/

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libssl3 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY --from=services /out/ /usr/local/bin/biz/
# Fail the build, not the live server, if a program can't find its libraries.
RUN for p in knowledge work assistant; do ! ldd /usr/local/bin/biz/$p | grep "not found" || exit 1; done
COPY backend/ .
ENV DB_PATH=/var/data/real_estate_data.db \
    CHECKPOINT_DB=/var/data/checkpoints.db \
    MEMORY_DIR=/var/data/memory \
    SVC_DATA_DIR=/var/data/services
RUN mkdir -p /var/data && useradd --create-home appuser && chown -R appuser /app /var/data
USER appuser
EXPOSE 8000
CMD ["python", "run.py"]
