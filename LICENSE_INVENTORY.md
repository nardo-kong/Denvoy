# Licence inventory — P0

Verified against installed artefacts on 2026-12-11. Versions come from
`backend/requirements.txt` (pip freeze) and `frontend/package-lock.json`.

Application code and design assets are proprietary (see `LICENSE`). No runtime
dependency in this list requires a paid licence, seat or API key.

## Backend (Python, installed via pip)

| Package | Version | SPDX / licence | Notes |
|---|---|---|---|
| fastapi | 0.167.0 | MIT | |
| uvicorn | 0.56.0 | BSD-3-Clause | |
| sqlalchemy | 2.1.10 | MIT | |
| psycopg | 3.3.10 | **LGPL-3.0-only** | Copyleft library; dynamically imported, unmodified. Requires product-owner sign-off or replacement (e.g. pg8000/asyncpg, permissive) before closed-source distribution review. |
| psycopg-binary | 3.3.10 | LGPL-3.0-only | Same as above. |
| pydantic | 2.14.4 | MIT | |
| pydantic-core | 2.50.5 | MIT | |
| pydantic-settings | 2.16.4 | MIT | |
| alembic | 1.20.1 | MIT | |
| argon2-cffi | 25.1.0 | MIT | |
| argon2-cffi-bindings | 26.2.0 | MIT | |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | Used for Web Push encryption and VAPID, replacing pywebpush/py-vapid (MPL-2.0). |
| httpx | 0.29.0 | BSD-3-Clause | |
| email-validator | 2.4.0 | Unlicense | |
| starlette | 1.10.0 | BSD-3-Clause | |
| anyio | 4.16.0 | MIT | |
| h11 | 0.16.0 | MIT | |
| httptools | 0.9.0 | MIT | |
| uvloop | 0.24.0 | MIT (also Apache-2.0 classifier) | |
| websockets | 17.4 | BSD-3-Clause | |
| watchfiles | 1.3.0 | MIT | |
| Mako | 1.4.3 | MIT | |
| MarkupSafe | 3.0.4 | BSD-3-Clause | |
| python-dotenv | 1.2.4 | BSD-3-Clause | |
| annotated-types / annotated-doc / typing_extensions / typing-inspection | see lock | MIT / PSF-2.0 | |
| certifi | 2026.11.20 | MPL-2.0 | CA bundle; MPL permits use in closed products. |
| cffi / pycparser | 2.1.1 / 3.12 | MIT / BSD-3-Clause | |
| idna | 3.22 | BSD-3-Clause | |
| opentelemetry-api | 1.46.1 | Apache-2.0 | Transitive via Alembic; not enabled. |
| PyYAML | 6.0.4 | MIT | |

## Frontend (npm, direct dependencies)

| Package | Version | Licence |
|---|---|---|
| react | 18.3.1 | MIT |
| react-dom | 18.3.1 | MIT |
| vite | 5.4.21 | MIT |
| typescript | 5.9.3 | Apache-2.0 |
| @vitejs/plugin-react | 4.7.0 | MIT |
| @types/react | 18.3.32 | MIT |
| @types/react-dom | 18.3.7 | MIT |

Transitive npm packages are recorded in `frontend/package-lock.json`; all are
permissive (MIT/ISC/Apache-2.0/BSD) as of install time. A full SBOM can be
generated with `npm sbom` / `pip-audit` in CI.

## Platform components

| Component | Licence | Notes |
|---|---|---|
| PostgreSQL 17 | PostgreSQL License | Permissive, self-hosted. |
| Nginx 1.27 (Alpine image) | BSD-2-Clause | |
| Docker Engine / Compose | Apache-2.0 | Free Community edition only. |
| Python 3.12 / Node 22 images | PSF-2.0 / MIT | Build and runtime images. |
| Noto Sans HK / PingFang / system UI fonts | System / OFL | No font files are bundled; the UI uses fonts already on the device. |

## Explicitly avoided

- pywebpush, py-vapid, web-push (MPL-2.0) — replaced by a ~120-line RFC 8291
  implementation on `cryptography`.
- Paid chat SDKs, hosted push services, SSO providers, Redis or managed queues.
- Icon sets and brand assets: the Denvoy mark is generated in-repo
  (`backend/scripts/make_icons.py`), no third-party artwork.
