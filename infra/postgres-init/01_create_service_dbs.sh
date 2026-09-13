#!/usr/bin/env bash
# Runs once, on first init of the postgres container's data volume
# (docker-entrypoint-initdb.d convention). Creates one role + one database
# per service, per CLAUDE.md §9: "one logical database per service ... each
# with its own DB role/credentials". pgvector is enabled on chatbotdb only,
# since only chatbot-service uses embeddings.
set -euo pipefail

create_service_db() {
  local db_name="$1"
  local db_user="$2"
  local db_password="$3"

  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-SQL
    DO \$\$
    BEGIN
      IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${db_user}') THEN
        CREATE ROLE ${db_user} LOGIN PASSWORD '${db_password}';
      END IF;
    END
    \$\$;

    SELECT 'CREATE DATABASE ${db_name} OWNER ${db_user}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${db_name}')\gexec
SQL
}

create_service_db "${AUTH_DB_NAME}" "${AUTH_DB_USER}" "${AUTH_DB_PASSWORD}"
create_service_db "${INGESTION_DB_NAME}" "${INGESTION_DB_USER}" "${INGESTION_DB_PASSWORD}"
create_service_db "${MATCH_DB_NAME}" "${MATCH_DB_USER}" "${MATCH_DB_PASSWORD}"
create_service_db "${WINPROB_DB_NAME}" "${WINPROB_DB_USER}" "${WINPROB_DB_PASSWORD}"
create_service_db "${CHATBOT_DB_NAME}" "${CHATBOT_DB_USER}" "${CHATBOT_DB_PASSWORD}"
create_service_db "${SOCIAL_DB_NAME}" "${SOCIAL_DB_USER}" "${SOCIAL_DB_PASSWORD}"
create_service_db "${CLUB_DB_NAME}" "${CLUB_DB_USER}" "${CLUB_DB_PASSWORD}"
create_service_db "${NOTIF_DB_NAME}" "${NOTIF_DB_USER}" "${NOTIF_DB_PASSWORD}"

# chatbot-service needs pgvector — enable it as the superuser inside its own DB.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "${CHATBOT_DB_NAME}" \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"
