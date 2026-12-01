COMPOSE = docker compose --env-file .env

.PHONY: up down logs ps build restart api-logs api-shell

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

api-logs:
	$(COMPOSE) logs -f api-service

api-shell:
	$(COMPOSE) exec api-service /bin/sh
