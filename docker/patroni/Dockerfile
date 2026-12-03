# ==============================================================================
# Dockerfile PostgreSQL 16 + Patroni (etcd3 + psycopg3)
# Semua versi base image dan paket Python di-pin (tanpa tag latest).
# ==============================================================================
ARG POSTGRES_IMAGE=postgres:16.8-bookworm
FROM ${POSTGRES_IMAGE}

# Pasang utilitas sistem yang diperlukan Patroni dan health check
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-venv \
    python3-pip \
    curl \
    gettext-base \
    && rm -rf /var/lib/apt/lists/*

# Pasang Patroni di virtual environment khusus agar bebas konflik PEP 668
ENV PATRONI_VENV=/opt/patroni-venv
RUN python3 -m venv "${PATRONI_VENV}" \
    && "${PATRONI_VENV}/bin/pip" install --no-cache-dir --upgrade pip==24.3.1 \
    && "${PATRONI_VENV}/bin/pip" install --no-cache-dir "patroni[etcd3,psycopg3]==4.1.5"

ENV PATH="${PATRONI_VENV}/bin:${PATH}"
ENV PATRONICTL_CONFIG_FILE=/etc/patroni/patroni.yml

RUN mkdir -p /etc/patroni && chown -R postgres:postgres /etc/patroni

COPY patroni.yml.tmpl /etc/patroni/patroni.yml.tmpl
COPY entrypoint.sh /usr/local/bin/patroni-entrypoint.sh
RUN chmod +x /usr/local/bin/patroni-entrypoint.sh

EXPOSE 5432 8008

ENTRYPOINT ["/usr/local/bin/patroni-entrypoint.sh"]
