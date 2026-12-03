#!/usr/bin/env bash
# ==============================================================================
# Entrypoint Container Patroni
# Merender patroni.yml dari template, memastikan izin direktori data aman,
# lalu menjalankan Patroni sebagai user postgres.
# ==============================================================================
set -euo pipefail

export PATRONI_TTL="${PATRONI_TTL:-20}"
export PATRONI_LOOP_WAIT="${PATRONI_LOOP_WAIT:-5}"
export PATRONI_RETRY_TIMEOUT="${PATRONI_RETRY_TIMEOUT:-5}"

mkdir -p /var/lib/postgresql/data/pgdata /var/run/postgresql
chown -R postgres:postgres /var/lib/postgresql/data /var/run/postgresql /etc/patroni
chmod 700 /var/lib/postgresql/data /var/lib/postgresql/data/pgdata

envsubst < /etc/patroni/patroni.yml.tmpl > /etc/patroni/patroni.yml
chown postgres:postgres /etc/patroni/patroni.yml
chmod 600 /etc/patroni/patroni.yml

exec gosu postgres patroni /etc/patroni/patroni.yml
