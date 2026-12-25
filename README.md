# Twiggy Genie — AI Food Ordering API & MCP Server

India AI Open (Round 2 — AI Engineer Build). A food ordering backend seeded with 120 restaurants and 3,000 dishes across 6 Indian cities, exposed via both a **FastAPI REST API** and an authenticated **Streamable HTTP MCP server** at `/mcp`.

## Features
- **Auth & Per-User Isolation:** JWT Bearer authentication (`/api/auth/signup`, `/api/auth/login`, `/api/profile`) and isolated carts/orders per user.
- **Automated Test Contract:** `POST /api/eval/token` creates a fresh user profile and returns a Bearer token usable on `/mcp`.
- **8 Typed MCP Tools at `/mcp`:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Hard Code-Level Guardrails:** Allergen blocks, diet enforcement (`jain`, `veg`, `eggetarian`, `nonveg`), closed-restaurant blocks, ₹2,000+ extra confirmation flag, single-use expiring `confirmation_id` with cart hash verification, and prompt-injection sanitization.
- **Genie Agent (`/api/chat`):** English & Hinglish support with visible tool-call traces.

## Local Setup

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m backend.seed
uvicorn backend.main:app --reload --port 8000
