import type {
  AllergenTag,
  ApiErrorPayload,
  AuthTokenResponse,
  CartData,
  ChatResponse,
  DietType,
  Dish,
  OrderData,
  OrderStatus,
  PendingPreview,
  Restaurant,
  UserPublic,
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
    let err: ApiErrorPayload = {
      code: resp.status === 401 ? "AUTH_REQUIRED" : "HTTP_ERROR",
      message: `Request failed (${resp.status}).`,
    };
    if (data && typeof data === "object") {
      if ("error" in data && data.error && typeof data.error === "object") {
        err = data.error as ApiErrorPayload;
      } else if ("detail" in data) {
        if (typeof data.detail === "string") {
          err = { code: resp.status === 401 ? "AUTH_REQUIRED" : "HTTP_ERROR", message: data.detail };
        } else if (data.detail && typeof data.detail === "object") {
          err = data.detail as ApiErrorPayload;
        }
      }
    }
    throw new AgentApiError(resp.status, err);
  }
  return data as T;
}

export async function signupCustomer(input: {
  email: string;
  password: string;
  city: string;
  diet: DietType;
  allergens: AllergenTag[];
  delivery_address?: string;
  default_budget?: number;
}): Promise<AuthTokenResponse> {
  return request<AuthTokenResponse>("/api/agent/auth/signup", {
    method: "POST",
    body: input,
  });
}

export async function loginCustomer(input: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  return request<AuthTokenResponse>("/api/agent/auth/login", {
    method: "POST",
    body: input,
  });
}

export async function logoutCustomer(token: string): Promise<{ status: string }> {
  return request<{ status: string }>("/api/agent/auth/logout", {
    method: "POST",
    token,
  });
}

export async function getProfile(token: string): Promise<UserPublic> {
  return request<UserPublic>("/api/agent/me", { token });
}

export async function updateProfile(
  token: string,
  input: {
    city?: string;
    delivery_address?: string | null;
    diet?: DietType;
    allergens?: AllergenTag[];
    default_budget?: number | null;
  }
): Promise<UserPublic> {
  return request<UserPublic>("/api/agent/me", {
    method: "PATCH",
    token,
    body: input,
  });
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
  params: {
    city?: string;
    search?: string;
    cuisine?: string;
    open_only?: boolean;
    min_rating?: number;
    price_band?: number;
  }
): Promise<{ items: Restaurant[]; total: number }> {
  const qs = new URLSearchParams();
  if (params.city) qs.set("city", params.city);
  if (params.search) qs.set("search", params.search);
  if (params.cuisine) qs.set("cuisine", params.cuisine);
  if (params.open_only) qs.set("open_only", "true");
  if (params.min_rating !== undefined) qs.set("min_rating", String(params.min_rating));
  if (params.price_band !== undefined) qs.set("price_band", String(params.price_band));
  qs.set("page_size", "40");
  return request<{ items: Restaurant[]; total: number }>(
    `/api/agent/restaurants?${qs.toString()}`,
    { token }
  );
}

export async function getMenu(
  token: string,
  restaurantId: string,
  opts?: { vegOnly?: boolean; excludeAllergen?: AllergenTag | "" }
): Promise<{ restaurant: Restaurant; menu: { items: Dish[]; total: number } }> {
  const qs = new URLSearchParams();
  if (opts?.vegOnly) qs.set("veg_type", "veg");
  if (opts?.excludeAllergen) qs.set("exclude_allergen", opts.excludeAllergen);
  qs.set("page_size", "50");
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

export async function updateCartItemQuantity(
  token: string,
  itemId: string,
  quantity: number
): Promise<CartData> {
  return request<CartData>(`/api/agent/cart/items/${encodeURIComponent(itemId)}`, {
    method: "PATCH",
    token,
    body: { quantity },
  });
}

export async function removeCartItem(token: string, itemId: string): Promise<CartData> {
  return request<CartData>(`/api/agent/cart/items/${encodeURIComponent(itemId)}`, {
    method: "DELETE",
    token,
  });
}

export async function clearCart(token: string): Promise<CartData> {
  return request<CartData>("/api/agent/cart", {
    method: "DELETE",
    token,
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

export async function listOrders(token: string): Promise<OrderData[]> {
  return request<OrderData[]>("/api/agent/orders", { token });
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

export async function transitionOrderStatus(
  token: string,
  orderId: string,
  status: OrderStatus,
  note?: string
): Promise<OrderData> {
  return request<OrderData>(
    `/api/agent/operator/orders/${encodeURIComponent(orderId)}/status`,
    {
      method: "POST",
      token,
      body: note ? { status, note } : { status },
    }
  );
}
