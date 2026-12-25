# Twiggy Genie — AI Food Ordering API & MCP Server

![Python](https://img.shields.io/badge/Python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![MCP](https://img.shields.io/badge/MCP-Streamable_HTTP-orange)
![Evals](https://img.shields.io/badge/Evals-30%2F30_Passed-brightgreen)

India AI Open (Round 2 — AI Engineer Build). A food ordering backend seeded with 120 restaurants and 3,000 dishes across 6 Indian cities, exposed via both a **FastAPI REST API** and an authenticated **Streamable HTTP MCP server** at `/mcp`.

> 📘 **Design & Security Decisions:** Read [ARCHITECTURE.md](./ARCHITECTURE.md) for how `confirmation_id`, cart-hash verification, prompt-injection sanitization, and order lifecycle guardrails work.

---

## Demo Preview

### Interactive Chat UI, Live Cart & Tool-Call Trace

**1. Search, Add to Cart & Budget Warning**
![Search and Live Cart](./docs/demo-search-cart.png)

**2. Confirmation & Order Placed (Cart Auto-Cleared)**
![Order Placed](./docs/demo-order-placed.png)


### Automated Tests & 30-Case Eval Results
![Tests and Eval Results](./docs/eval-results.png)

### FastAPI REST Endpoints (Swagger UI)
![FastAPI Swagger Docs](./docs/api-docs.png)

---

## Key Features

* **Auth & Per-User Isolation:** JWT Bearer authentication (`/api/auth/signup`, `/api/auth/login`, `/api/profile`) with isolated carts and orders per user.
* **Automated Test Contract:** `POST /api/eval/token` creates a fresh user profile and returns a Bearer token usable directly on `/mcp`.
* **8 Typed MCP Tools at `/mcp`:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
* **Hard Code-Level Guardrails:** Allergen blocks, diet enforcement (`jain`, `veg`, `eggetarian`, `nonveg`), closed-restaurant blocks, ₹2,000+ extra confirmation flag, single-use expiring `confirmation_id` with SHA-256 cart hash verification, and prompt-injection sanitization.
* **Genie Agent (`/api/chat`):** Powered by Gemini `gemini-3.5-flash-lite` with English & Hinglish support and visible tool-call traces.

---

## Local Setup

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m backend.seed
uvicorn backend.main:app --reload --port 8000
```

Once the server is running:
* **Frontend UI:** Open `frontend/index.html` in your browser.
* **Swagger API Docs:** Visit `http://127.0.0.1:8000/docs`
* **MCP Endpoint:** `http://127.0.0.1:8000/mcp`

*(Add your `GEMINI_API_KEY` to a local `.env` file based on `.env.example` to enable live AI chat.)*

---

## Verification & Evals

Run the unit tests and the 30-case automated evaluation suite:

```bash
python -m pytest -v
python -m evals.run_evals
```

Latest verified results: **4/4 pytest checks passed** and **30/30 eval cases passed** with **0 constraint violations** (avg 3.6 tool calls/task).
