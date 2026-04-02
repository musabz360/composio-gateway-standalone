# Composio Gateway Standalone

This folder is a self-contained FastAPI service that exposes the Composio routes copied from the existing gateway:

- `POST /composio/auth`
- `POST /composio/status`
- `GET /composio/accounts/{account_id}`
- `POST /composio/remove_auth`
- `POST /composio/tools`

It does not import anything from `agent-layer/gateway` or the wider workspace, so it can run in its own virtual environment or container.

## Project Layout

```text
composio-gateway-standalone/
├── .env
├── .env.example
├── Dockerfile
├── compose.yaml
├── pyproject.toml
└── src/composio_gateway_standalone/
    ├── __init__.py
    ├── __main__.py
    ├── app.py
    ├── models.py
    ├── services.py
    └── settings.py
```

## Environment Variables

The service reads configuration from `.env`.

Required:

- `COMPOSIO_API_KEY`

Optional:

- `APP_ENV` default `development`
- `HOST` default `0.0.0.0`
- `PORT` default `8082`
- `LOG_LEVEL` default `INFO`

## Local Run

1. Create a virtual environment and install dependencies:

```bash
cd /home/musab/Z360-Projects/composio-gateway-standalone
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

2. Update `.env` with a real `COMPOSIO_API_KEY`.

3. Start the API:

```bash
composio-gateway
```

You can also run it with uvicorn directly:

```bash
uvicorn composio_gateway_standalone.app:app --host 0.0.0.0 --port 8082
```

OpenAPI docs are available at `http://localhost:8082/docs`.

## Docker Run

```bash
cd /home/musab/Z360-Projects/composio-gateway-standalone
docker compose up --build
```

## Publish To Your GitHub

This folder is intended to live as its own repository.

Initialize and push it from inside the folder:

```bash
cd /home/musab/Z360-Projects/composio-gateway-standalone
git init -b main
git config user.email "musab@z360.biz"
git config user.name "Musab"
git add .
git commit -m "Initial standalone Composio gateway"
git remote add origin git@github.com:<your-username>/<your-repo-name>.git
git push -u origin main
```

If you prefer HTTPS:

```bash
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```

## Notes

- `allow_multiple` is supported on `POST /composio/auth`. If omitted, this standalone service defaults it to `true`, which matches the current gateway behavior.
- `connected_account_id` is supported on `POST /composio/remove_auth`.
- The account details route is served as `GET /composio/accounts/{account_id}`. Internally it maps to the same Composio connected account lookup used by the gateway.
