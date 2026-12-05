# ORBIT Forge — Fresh-Machine Deployment Guide

## 1. Local Development / Hackathon Demo Deployment
```powershell
git clone <repo-url> orbit-forge
cd orbit-forge

# Backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -e backend
.\.venv\Scripts\pip.exe install harbor==0.25.0
copy .env.example .env
# Add GEMINI_API_KEY and/or GROQ_API_KEY (and optional ORBIT_API_AUTH_TOKEN) in .env

# Database migrations (additive 0001 -> 0002 -> 0003)
cd backend
..\.venv\Scripts\alembic.exe upgrade head
cd ..

# Frontend production build
cd frontend
npm ci
npm run build
cd ..

# Start servers
.\.venv\Scripts\uvicorn.exe orbit.api.main:app --host 127.0.0.1 --port 8000
# In a second terminal:
cd frontend && npm run start
```

## 2. Containerized Production-Style Deployment (PostgreSQL 16 + Redis 7)
```powershell
docker compose config -q
docker compose up -d --build
```
Set `ORBIT_ENCRYPTION_KEY`, `ORBIT_API_AUTH_TOKEN`, `DATABASE_URL=postgresql+psycopg://...`, and `CORS_ORIGINS` before exposing beyond localhost.
