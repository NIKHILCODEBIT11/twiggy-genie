# Twiggy Genie — Architecture

## Overview
Twiggy Genie exposes a single commerce backend across two interfaces:
1. **Remote MCP Server (`/mcp`)** using Streamable HTTP with per-user Bearer token authentication.
2. **Genie Agent & REST API (`/api/chat`, `/api/*`)** using Gemini function calling on top of the exact same commerce logic.

## Core Design Decisions (Walkthrough Notes)

### 1. Why `confirmation_id` lives in code (Database)
- Prompt-only confirmation can be bypassed by prompt injection or LLM hallucination.
- `preview_order` creates a single-use, expiring (`5 min TTL`), user-scoped `OrderConfirmation` record storing a SHA-256 `cart_hash`.
- `place_order` verifies:
  1. The `confirmation_id` exists and belongs to the authenticated user.
  2. It has not expired and has not already been used.
  3. The current cart's hash matches the previewed cart hash (prevents item swapping after confirmation).
  4. The restaurant is still open.

### 2. Code-Level Guardrails (`backend/services/guardrails.py`)
All safety rules are enforced deterministically in Python before mutating state:
- **Allergen blocking:** Intersection check between `user.allergens` and `dish.allergens` inside `add_to_cart`.
- **Diet compatibility:** Strict checks for `jain` (`jain_friendly=True`), `veg` (`veg_type='veg'`), `eggetarian` (`veg`/`egg`), and `nonveg`.
- **Closed restaurant rule:** Rejects `add_to_cart`, `preview_order`, and `place_order` when `restaurant.is_open` is `False`.
- **Budget & >₹2,000 warning:** Flags orders exceeding user budget and sets `requires_extra_confirmation=True` above ₹2,000.
- **Prompt injection defense:** Restaurant descriptions are sanitized via regex and wrapped in `<untrusted_restaurant_data>...</untrusted_restaurant_data>` tags so the agent treats them strictly as passive data.

### 3. Order Lifecycle Simulator
Orders follow `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` based on elapsed time since creation, with cancellation blocked once `OUT_FOR_DELIVERY` or `DELIVERED`.

### 4. Ask vs. Act (Genie Agent)
- If a request is ambiguous (missing cuisine, preference, or budget), the agent's system instructions direct it to ask **one** clarifying question before adding items.
- For explicit requests, the agent calls `search_restaurants` -> `get_menu` (`safe_only=True`) -> `add_to_cart` -> `preview_order` and waits for explicit user confirmation before calling `place_order`.
