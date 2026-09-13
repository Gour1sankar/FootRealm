COMPOSE = docker compose --env-file .env -f infra/docker-compose.yml

.PHONY: up down logs ps build restart auth-logs auth-shell

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

ps:
	$(COMPOSE) ps

build:
	$(COMPOSE) build

restart:
	$(COMPOSE) restart

auth-logs:
	$(COMPOSE) logs -f auth-service

auth-shell:
	$(COMPOSE) exec auth-service /bin/sh
