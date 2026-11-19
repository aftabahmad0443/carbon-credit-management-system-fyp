# AI-Powered Blockchain-Based Carbon Credit Management System

Final-year project (FYP) — full-stack prototype.

- **AI** is the intelligence layer (off-chain models exposed as backend services).
- **Blockchain** is the supporting verification layer (credits, rewards, penalties, certificates).
- **PostgreSQL/Supabase** is the primary off-chain data store.
- **FastAPI** is the orchestration layer.
- **React** provides the dashboard.

> The repository's existing technology choices and existing database are the source of truth.
> This project **extends** the existing system — it is not a rebuild.

---

## 1. Repository layout

```
FYP/
├── backend/                    # FastAPI backend (existing)
│   ├── app/
│   │   ├── main.py             # Application entry point, middleware, routers
│   │   ├── dependencies.py     # authentication / authorization dependencies
│   │   ├── core/               # config, security, errors, logging, middleware, sessions
│   │   ├── routes/             # health, auth, users, farmers
│   │   ├── schemas/            # request/response models
│   │   ├── services/           # Supabase client + auth service
│   │   ├── config/             # Supabase configuration (import path preserved)
│   │   └── database/           # Database access (import path preserved)
│   ├── tests/                  # pytest suite
│   ├── requirements.txt
│   ├── pytest.ini
│   └── .env                    # secrets (never committed)
├── frontend/                   # React + Vite dashboard
│   └── src/
│       ├── services/api.js     # single API client (no DB access from the browser)
│       ├── context/            # AuthContext
│       ├── components/         # Layout, ProtectedRoute
│       └── pages/              # Login, Register, Dashboard, Profile
└── ai/                         # AI models: datasets, notebooks, training, saved models
```

---

## 2. Current status

### Implemented and verified

| Area | Status |
|---|---|
| Application configuration from environment | Done |
| Database connectivity + health checks | Done |
| Registration (Supabase Auth, hashed passwords) | Done |
| Login + session tokens | Done |
| Protected endpoints (Bearer header **and** HttpOnly cookie) | Done |
| Authorization hook (role dependency) | Done |
| Profile read/update, change password | Done |
| Consistent success/error envelopes, logging, CORS | Done |
| Backend automated tests (18 passing) | Done |
| React login / register / dashboard / profile | Done |
| Frontend ↔ backend integration | Done |
| Authenticated dashboard access | Done |

### Deliberately deferred

| Area | Reason |
|---|---|
| Emission management | Next milestone after authentication |
| AI prediction / anomaly detection / risk scoring | Requires the emission data model |
| Challenge, reward, penalty engines | Depend on risk score |
| Blockchain, carbon credits, marketplace, certificates | Depend on credit decisions |
| Reports, chatbot | Depend on the modules above |
| `farmers` endpoint | **Blocked** — see section 6 |

---

## 3. Getting started

### Backend

```powershell
cd backend
.\venv\Scripts\Activate.ps1          # optional
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Required `.env` values:

| Key | Purpose |
|---|---|
| `SUPABASE_URL` | Existing Supabase project URL |
| `SUPABASE_KEY` | Existing anon/publishable key |
| `JWT_SECRET` | Signing key for backend session tokens (generated locally) |
| `ACCESS_TOKEN_MINUTES` | Session lifetime (default 30) |
| `REFRESH_TOKEN_DAYS` | Refresh lifetime (default 14) |
| `COOKIE_SECURE` | `true` behind HTTPS in production |
| `CORS_ORIGINS` | Allowed dashboard origins, comma separated |

Health checks (public, read-only):

- `GET /health` — liveness + configuration presence
- `GET /health/database` — read-only connectivity probe against the existing database

Interactive API docs: `http://127.0.0.1:8000/docs`

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Dashboard: `http://localhost:5173`
Set `VITE_API_BASE_URL` if the backend is not on `http://127.0.0.1:8000`.

### Tests

```powershell
cd backend
python -m pytest -q
```

Tests never call the real Supabase project. `tests/conftest.py` replaces the
Supabase client with an in-memory fake.

---

## 4. API reference

All successful responses: `{"success": true, "data": {...}}`
All errors: `{"success": false, "error": {"code": "...", "message": "...", "details": ...}}`

| Method | Path | Auth | Description |
|---|---|
| `GET` | `/` | No | Service banner |
| `GET` | `/health` | No | Liveness + configuration check |
| `GET` | `/health/database` | No | Read-only database connectivity |
| `POST` | `/auth/signup` | No | Register (`email`, `password`, `full_name`) |
| `POST` | `/auth/login` | No | Sign in, returns an access token |
| `POST` | `/auth/refresh` | Cookie/body | Rotate the session |
| `POST` | `/auth/logout` | Yes | Sign out and revoke the session |
| `GET` | `/auth/me` | Yes | Current user (protected) |
| `GET` | `/users/profile` | Yes | Read profile |
| `PATCH` | `/users/profile` | Yes | Update profile |
| `POST` | `/users/change-password` | Yes | Change password |

Authentication accepts **either** `Authorization: Bearer <token>` **or** the
HttpOnly session cookie. Cookie-authenticated state changes are rejected when
they come from an unlisted origin.

---

## 5. Security notes

- Passwords are hashed and stored by **Supabase Auth**. The backend never stores
  or logs a password.
- Each authenticated request creates its **own** Supabase client. The previous
  implementation used one shared client, which stored the signed-in session and
  rewrote its `Authorization` header — one user's session could leak into
  another request.
- Session cookies are `HttpOnly` + `SameSite=Lax`, and `Secure` when
  `COOKIE_SECURE=true`.
- Session tokens are signed with HMAC-SHA256 (`JWT_SECRET`) and are validated
  against Supabase on every request, so revoked sessions stop working.
- Secrets live only in `.env`, which is git-ignored. Never commit real values.

---

## 6. Outstanding: `farmers` endpoint blocked on policy review

The existing `farmers` table is reachable (a read-only probe returns HTTP 206),
but the endpoint is **not registered** in `main.py`, so `/farmers` returns 404.

Before it can be exposed, the table's shape and Row Level Security policies must
be confirmed, because the current key cannot read schema metadata:

```sql
-- Run in the Supabase SQL editor (read-only inspection)
select table_name, column_name, data_type
from information_schema.columns
where table_schema = 'public'
order by table_name, ordinal_position;

select tablename, rowsecurity from pg_tables where schemaname = 'public';

select tablename, policyname, cmd, roles, qual from pg_policies where schemaname = 'public';
```

`app/routes/farmers.py` now requires authentication and returns an explicit
`pending_policy_review` payload instead of dumping all rows. **No database
change was made.**

---

## 7. Roadmap

| Phase | Module |
|---|---|
| Done | Backend foundation, authentication, protected API, authenticated frontend |
| Next | Emission management (create, bulk upload, history, summaries) |
| Then | AI emission prediction (Random Forest / XGBoost / LSTM, selected by evaluation) |
| Then | Fraud & anomaly detection (Isolation Forest / Autoencoders) |
| Then | Combined behaviour + compliance risk score (0–100) with SHAP explanations |
| Then | Behaviour challenge engine |
| Then | Reward & penalty engine (carbon credits, not points) |
| Then | Blockchain integration (mint, burn, transfer, tracking) |
| Then | Carbon credit system and marketplace |
| Then | NFT / digital certificates |
| Then | Report generation (monthly, yearly, PDF) |
| Then | System-aware chatbot (authorized data only) |

**Definition of done:** a module is complete only when the full workflow works —
Frontend → Backend API → Database → (AI/Blockchain service) → result stored →
Frontend displays the result.
#   c a r b o n - c r e d i t - m a n a g e m e n t - s y s t e m  
 #   c a r b o n - c r e d i t - m a n a g e m e n t - s y s t e m  
 #   c a r b o n - c r e d i t - m a n a g e m e n t - s y s t e m  
 