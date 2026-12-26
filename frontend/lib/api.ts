import type {
  AllergenTag,
  ApiErrorPayload,
  CartData,
  ChatResponse,
  DietType,
  Dish,
  OrderData,
  PendingPreview,
  Restaurant,
} from "./types";

const AGENT_API_BASE = (
  process.env.NEXT_PUBLIC_AGENT_API_URL || "http://localhost:8002"
).replace(/\/$/, "");

export class AgentApiError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown>;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message || "Request failed.");
    this.status = status;
    this.code = payload.code || "ERROR";
    this.details = payload.details || {};
  }
}

async function request<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const resp = await fetch(`${AGENT_API_BASE}${path}`, {
    method: options.method || "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err =
      data && typeof data === "object" && "error" in data
        ? (data.error as ApiErrorPayload)
        : data && typeof data === "object" && "detail" in data && typeof data.detail === "object"
          ? (data.detail as ApiErrorPayload)
          : { code: "HTTP_ERROR", message: `Request failed (${resp.status}).` };
    throw new AgentApiError(resp.status, err);
  }
  return data as T;
}

export async function createEvalToken(input: {
  diet: DietType;
  allergens: AllergenTag[];
  city: string;
  budget?: number;
}): Promise<{ token: string }> {
  return request<{ token: string }>("/api/agent/eval-token", {
    method: "POST",
    body: input,
  });
}

export async function searchRestaurants(
  token: string,
  params: { city?: string; search?: string; open_only?: boolean }
): Promise<{ items: Restaurant[]; total: number }> {
  const qs = new URLSearchParams();
  if (params.city) qs.set("city", params.city);
  if (params.search) qs.set("search", params.search);
  if (params.open_only) qs.set("open_only", "true");
  qs.set("page_size", "30");
  return request<{ items: Restaurant[]; total: number }>(
    `/api/agent/restaurants?${qs.toString()}`,
    { token }
  );
}

export async function getMenu(
  token: string,
  restaurantId: string,
  vegOnly?: boolean
): Promise<{ restaurant: Restaurant; menu: { items: Dish[]; total: number } }> {
  const qs = new URLSearchParams();
  if (vegOnly) qs.set("veg_type", "veg");
  qs.set("page_size", "25");
  return request(`/api/agent/menu/${encodeURIComponent(restaurantId)}?${qs.toString()}`, {
    token,
  });
}

export async function viewCart(token: string): Promise<CartData> {
  return request<CartData>("/api/agent/cart", { token });
}

export async function addCartItem(
  token: string,
  input: {
    dish_id: string;
    quantity?: number;
    customizations?: Record<string, unknown>;
    replace_cart?: boolean;
    expected_cart_version?: number;
    expected_restaurant_id?: string;
  }
): Promise<CartData> {
  return request<CartData>("/api/agent/cart/items", {
    method: "POST",
    token,
    body: input,
  });
}

export async function sendChat(
  token: string,
  input: { message: string; session_id?: string | null }
): Promise<ChatResponse> {
  return request<ChatResponse>("/api/agent/chat", {
    method: "POST",
    token,
    body: input,
  });
}

export async function previewOrder(
  token: string,
  sessionId?: string | null
): Promise<PendingPreview> {
  const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return request<PendingPreview>(`/api/agent/preview-order${qs}`, {
    method: "POST",
    token,
  });
}

export async function confirmOrder(
  token: string,
  input: {
    session_id: string;
    preview_id: string;
    budget_approved: boolean;
    high_value_approved: boolean;
  }
): Promise<OrderData> {
  return request<OrderData>("/api/agent/confirm-order", {
    method: "POST",
    token,
    body: input,
  });
}

export async function trackOrder(token: string, orderId: string): Promise<OrderData> {
  return request<OrderData>(`/api/agent/orders/${encodeURIComponent(orderId)}`, {
    token,
  });
}

export async function cancelOrder(
  token: string,
  orderId: string,
  reason?: string
): Promise<OrderData> {
  return request<OrderData>(`/api/agent/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: "POST",
    token,
    body: reason ? { reason } : {},
  });
}
