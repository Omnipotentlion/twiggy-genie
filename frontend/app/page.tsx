"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Search,
  ShoppingBag,
  MessageSquare,
  Compass,
  Clock,
  Star,
  AlertTriangle,
  CheckCircle2,
  ArrowLeft,
  ChevronRight,
  Send,
  X,
} from "lucide-react";
import {
  ALLERGEN_OPTIONS,
  type AllergenTag,
  type CartData,
  type DietType,
  type Dish,
  type OrderData,
  type PendingPreview,
  type Restaurant,
  type ToolActivity,
} from "@/lib/types";
import {
  AgentApiError,
  addCartItem,
  cancelOrder,
  confirmOrder,
  createEvalToken,
  getMenu,
  previewOrder,
  searchRestaurants,
  sendChat,
  trackOrder,
  viewCart,
} from "@/lib/api";

type Tab = "discover" | "genie" | "cart" | "order";

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  tools?: ToolActivity[];
  warnings?: string[];
}

interface ReplaceConflict {
  dishId: string;
  cartRestaurantName: string;
  requestedRestaurantName: string;
  cartVersion: number;
  cartRestaurantId: string;
}

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS: { value: DietType; label: string }[] = [
  { value: "veg", label: "Veg" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Veg" },
];

export default function HomePage() {
  // Session bootstrap state (in-memory only — no localStorage secrets/tokens)
  const [token, setToken] = useState<string | null>(null);
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<AllergenTag[]>([]);
  const [budgetInput, setBudgetInput] = useState("500");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [authLoading, setAuthLoading] = useState(false);

  // Navigation & feedback
  const [tab, setTab] = useState<Tab>("discover");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Discovery state
  const [searchQuery, setSearchQuery] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [selectedRestaurant, setSelectedRestaurant] = useState<Restaurant | null>(null);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [vegOnlyMenu, setVegOnlyMenu] = useState(false);

  // Cart & replace guard state
  const [cart, setCart] = useState<CartData | null>(null);
  const [replaceConflict, setReplaceConflict] = useState<ReplaceConflict | null>(null);

  // Chat state
  const [chatInput, setChatInput] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  // Preview & explicit confirmation state
  const [pendingPreview, setPendingPreview] = useState<PendingPreview | null>(null);
  const [budgetApproved, setBudgetApproved] = useState(false);
  const [highValueApproved, setHighValueApproved] = useState(false);

  // Order tracking state
  const [activeOrder, setActiveOrder] = useState<OrderData | null>(null);

  const loadRestaurants = useCallback(
    async (authToken: string) => {
      try {
        const res = await searchRestaurants(authToken, {
          city,
          search: searchQuery.trim() || undefined,
          open_only: openOnly || undefined,
        });
        setRestaurants(res.items);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to load restaurants.");
      }
    },
    [city, searchQuery, openOnly]
  );

  const refreshCart = useCallback(async (authToken: string) => {
    try {
      const c = await viewCart(authToken);
      setCart(c);
    } catch {
      // Leave previous state if transient failure occurs
    }
  }, []);

  useEffect(() => {
    if (token) {
      void loadRestaurants(token);
      void refreshCart(token);
    }
  }, [token, loadRestaurants, refreshCart]);

  async function handleStartSession(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setAuthLoading(true);
    try {
      const parsedBudget =
        budgetInput.trim() === "" ? undefined : Math.max(0, Number.parseInt(budgetInput, 10));
      const { token: newToken } = await createEvalToken({
        diet,
        allergens,
        city,
        budget: Number.isNaN(parsedBudget as number) ? undefined : parsedBudget,
      });
      setToken(newToken);
      setMessages([
        {
          role: "assistant",
          text: `Welcome! You're browsing ${city} (${diet}). Ask me to find dishes, check menus, or prepare your order preview.`,
        },
      ]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not start session.");
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleOpenRestaurant(r: Restaurant) {
    if (!token) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await getMenu(token, r.id, vegOnlyMenu);
      setSelectedRestaurant(res.restaurant);
      setDishes(res.menu.items);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load menu.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAddDish(dish: Dish, replaceOpts?: ReplaceConflict) {
    if (!token) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const updated = await addCartItem(
        token,
        replaceOpts
          ? {
              dish_id: replaceOpts.dishId,
              quantity: 1,
              replace_cart: true,
              expected_cart_version: replaceOpts.cartVersion,
              expected_restaurant_id: replaceOpts.cartRestaurantId,
            }
          : { dish_id: dish.id, quantity: 1 }
      );
      setCart(updated);
      setReplaceConflict(null);
      setPendingPreview(null);
    } catch (err) {
      if (err instanceof AgentApiError && err.code === "CART_RESTAURANT_CONFLICT") {
        setReplaceConflict({
          dishId: dish.id,
          cartRestaurantName: String(err.details.cart_restaurant_name || "another restaurant"),
          requestedRestaurantName: String(err.details.requested_restaurant_name || "this restaurant"),
          cartVersion: Number(err.details.cart_version || 1),
          cartRestaurantId: String(err.details.cart_restaurant_id || ""),
        });
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Could not add dish.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleSendChat(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !chatInput.trim() || busy) return;
    const text = chatInput.trim();
    setChatInput("");
    setErrorMsg(null);
    setMessages((prev) => [...prev, { role: "user", text }]);
    setBusy(true);
    try {
      const res = await sendChat(token, { message: text, session_id: sessionId });
      setSessionId(res.session_id);
      if (res.cart) setCart(res.cart);
      if (res.pending_preview) {
        setPendingPreview({ ...res.pending_preview, session_id: res.session_id });
        setBudgetApproved(false);
        setHighValueApproved(false);
      }
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.reply,
          tools: res.tool_activity,
          warnings: res.warnings,
        },
      ]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Genie could not respond.";
      setErrorMsg(msg);
      setMessages((prev) => [...prev, { role: "assistant", text: `Error: ${msg}` }]);
    } finally {
      setBusy(false);
    }
  }

  async function handlePreviewOrder() {
    if (!token || busy) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const prev = await previewOrder(token, sessionId);
      if (prev.session_id) setSessionId(prev.session_id);
      setPendingPreview(prev);
      setBudgetApproved(false);
      setHighValueApproved(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not generate preview.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmAndPlace() {
    if (!token || !pendingPreview || busy) return;
    const sid = pendingPreview.session_id || sessionId;
    if (!sid) {
      setErrorMsg("Missing session for confirmation. Please preview again.");
      return;
    }
    setErrorMsg(null);
    setBusy(true);
    try {
      const order = await confirmOrder(token, {
        session_id: sid,
        preview_id: pendingPreview.preview_id,
        budget_approved: budgetApproved,
        high_value_approved: highValueApproved,
      });
      setActiveOrder(order);
      setPendingPreview(null);
      await refreshCart(token);
      setTab("order");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Order placement failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRefreshOrder() {
    if (!token || !activeOrder) return;
    setBusy(true);
    try {
      const updated = await trackOrder(token, activeOrder.id);
      setActiveOrder(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not refresh order.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelOrder() {
    if (!token || !activeOrder || busy) return;
    setBusy(true);
    try {
      const updated = await cancelOrder(token, activeOrder.id, "Cancelled by customer");
      setActiveOrder(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not cancel order.");
    } finally {
      setBusy(false);
    }
  }

  // Entry / Evaluation session screen
  if (!token) {
    return (
      <main className="px-4 py-8">
        <div className="mb-6">
          <h1 className="font-heading text-xl font-bold tracking-tight text-ink">
            Twiggy Genie
          </h1>
          <p className="mt-1 text-sm text-muted">
            Set your dining preferences to start browsing restaurants and ordering with Genie.
          </p>
        </div>

        <form
          onSubmit={handleStartSession}
          className="space-y-4 rounded-2xl border border-border bg-surface p-4"
        >
          <div>
            <label className="block text-xs font-medium text-muted mb-1">City</label>
            <select
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="h-11 w-full rounded-xl border border-border bg-surface px-3 text-sm text-ink"
            >
              {CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-muted mb-1">Dietary preference</label>
            <div className="grid grid-cols-2 gap-2">
              {DIETS.map((d) => (
                <button
                  key={d.value}
                  type="button"
                  onClick={() => setDiet(d.value)}
                  className={`h-10 rounded-xl border text-sm font-medium transition-transform active:scale-[0.98] ${
                    diet === d.value
                      ? "border-ink bg-ink text-white"
                      : "border-border bg-surface text-ink"
                  }`}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-muted mb-1">
              Allergens to avoid
            </label>
            <div className="flex flex-wrap gap-2">
              {ALLERGEN_OPTIONS.map((tag) => {
                const selected = allergens.includes(tag);
                return (
                  <button
                    key={tag}
                    type="button"
                    onClick={() =>
                      setAllergens((prev) =>
                        selected ? prev.filter((a) => a !== tag) : [...prev, tag]
                      )
                    }
                    className={`rounded-full border px-3 py-1.5 text-xs font-medium ${
                      selected
                        ? "border-accent bg-accent-soft text-accent"
                        : "border-border bg-surface text-muted"
                    }`}
                  >
                    {tag.replace("_", " ")}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-muted mb-1">
              Budget (₹, optional)
            </label>
            <input
              type="number"
              min={0}
              value={budgetInput}
              onChange={(e) => setBudgetInput(e.target.value)}
              placeholder="500"
              className="h-11 w-full rounded-xl border border-border bg-surface px-3 text-sm text-ink tabular-nums"
            />
          </div>

          {errorMsg && (
            <p className="rounded-xl border border-nonveg/30 bg-red-50 px-3 py-2 text-xs text-nonveg">
              {errorMsg}
            </p>
          )}

          <button
            type="submit"
            disabled={authLoading}
            className="h-12 w-full rounded-xl bg-accent text-sm font-semibold text-white transition-transform hover:bg-accent-hover active:scale-[0.98] disabled:opacity-60"
          >
            {authLoading ? "Starting session..." : "Start ordering"}
          </button>
        </form>
      </main>
    );
  }

  return (
    <div className="flex min-h-screen flex-col pb-24">
      {/* Compact sticky header */}
      <header className="sticky top-0 z-10 flex h-14 items-center justify-between border-b border-border bg-canvas px-4">
        <div>
          <h1 className="font-heading text-base font-bold leading-tight text-ink">
            {city}
          </h1>
          <p className="text-[11px] text-muted">
            {diet}
            {allergens.length > 0 ? ` · No ${allergens.join(", ")}` : ""}
          </p>
        </div>
        <button
          onClick={() => {
            setToken(null);
            setCart(null);
            setPendingPreview(null);
            setActiveOrder(null);
            setSelectedRestaurant(null);
          }}
          className="rounded-lg border border-border bg-surface px-2.5 py-1 text-xs font-medium text-muted"
        >
          Change
        </button>
      </header>

      {errorMsg && (
        <div className="mx-4 mt-3 flex items-start justify-between gap-2 rounded-xl border border-nonveg/30 bg-red-50 px-3 py-2 text-xs text-nonveg">
          <span>{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)} aria-label="Dismiss error">
            <X size={14} />
          </button>
        </div>
      )}

      {/* Main content */}
      <main className="flex-1 px-4 pt-3">
        {tab === "discover" && !selectedRestaurant && (
          <div className="space-y-3">
            <div className="relative">
              <Search
                size={18}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              />
              <input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && void loadRestaurants(token)}
                placeholder='Search "Biryani" or "Dosa"'
                className="h-11 w-full rounded-xl border border-border bg-surface pl-10 pr-3 text-sm text-ink"
              />
            </div>

            <div className="flex gap-2">
              <button
                onClick={() => setOpenOnly((v) => !v)}
                className={`rounded-full border px-3 py-1.5 text-xs font-medium ${
                  openOnly
                    ? "border-ink bg-ink text-white"
                    : "border-border bg-surface text-ink"
                }`}
              >
                Open now
              </button>
            </div>

            <div className="space-y-3 pt-1">
              {restaurants.map((r) => (
                <button
                  key={r.id}
                  onClick={() => void handleOpenRestaurant(r)}
                  className="w-full rounded-2xl border border-border bg-surface p-3.5 text-left transition-transform active:scale-[0.98]"
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <h2 className="font-heading text-[15px] font-semibold text-ink">
                      {r.name}
                    </h2>
                    <span className="flex items-center gap-1 text-xs font-medium text-ink tabular-nums">
                      <Star size={12} className="fill-star text-star" />
                      {r.rating}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-muted">
                    {r.cuisine} · {r.open_hours}
                  </p>
                  {!r.is_open && (
                    <span className="mt-1.5 inline-block rounded-md bg-red-50 px-2 py-0.5 text-[11px] font-medium text-nonveg">
                      Closed
                    </span>
                  )}
                </button>
              ))}
              {restaurants.length === 0 && (
                <p className="py-8 text-center text-sm text-muted">No restaurants found.</p>
              )}
            </div>
          </div>
        )}

        {tab === "discover" && selectedRestaurant && (
          <div className="space-y-3">
            <button
              onClick={() => setSelectedRestaurant(null)}
              className="flex items-center gap-1 text-xs font-medium text-muted"
            >
              <ArrowLeft size={16} /> Back to restaurants
            </button>
            <div className="rounded-2xl border border-border bg-surface p-3.5">
              <div className="flex items-baseline justify-between">
                <h2 className="font-heading text-lg font-bold text-ink">
                  {selectedRestaurant.name}
                </h2>
                <span className="flex items-center gap-1 text-xs font-medium tabular-nums">
                  <Star size={12} className="fill-star text-star" />
                  {selectedRestaurant.rating}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-muted">
                {selectedRestaurant.cuisine} · {selectedRestaurant.city}
              </p>
              <button
                onClick={() => {
                  const next = !vegOnlyMenu;
                  setVegOnlyMenu(next);
                  void getMenu(token, selectedRestaurant.id, next).then((res) =>
                    setDishes(res.menu.items)
                  );
                }}
                className={`mt-2 rounded-full border px-3 py-1 text-xs font-medium ${
                  vegOnlyMenu
                    ? "border-veg bg-veg-soft text-veg"
                    : "border-border bg-surface text-ink"
                }`}
              >
                Veg only
              </button>
            </div>

            <div className="space-y-2.5">
              {dishes.map((dish) => (
                <div
                  key={dish.id}
                  className="flex items-start justify-between gap-3 rounded-2xl border border-border bg-surface p-3.5"
                >
                  <div className="min-w-0 flex-1">
                    <span
                      className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        dish.veg_type === "veg"
                          ? "bg-veg-soft text-veg"
                          : "bg-red-50 text-nonveg"
                      }`}
                    >
                      {dish.veg_type === "veg"
                        ? dish.jain_friendly
                          ? "Veg · Jain"
                          : "Veg"
                        : dish.veg_type}
                    </span>
                    <h3 className="mt-1 text-[15px] font-semibold leading-snug text-ink">
                      {dish.name}
                    </h3>
                    <p className="mt-0.5 text-xs text-ink tabular-nums">
                      ₹{dish.price} · {dish.prep_minutes} mins prep
                    </p>
                    {dish.allergens.length > 0 ? (
                      <p className="mt-1 text-[11px] text-muted">
                        Listed allergens: {dish.allergens.join(", ")}
                      </p>
                    ) : (
                      <p className="mt-1 text-[11px] text-muted">
                        No allergens listed (cross-contact not guaranteed)
                      </p>
                    )}
                  </div>
                  <button
                    disabled={busy || !selectedRestaurant.is_open}
                    onClick={() => void handleAddDish(dish)}
                    className="h-9 shrink-0 rounded-xl border border-accent bg-accent-soft px-4 text-xs font-semibold text-accent transition-transform active:scale-[0.98] disabled:opacity-50"
                  >
                    ADD
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "genie" && (
          <div className="flex h-[calc(100vh-148px)] flex-col">
            <div className="flex-1 space-y-3 overflow-y-auto pb-3">
              {messages.map((m, idx) => (
                <div
                  key={idx}
                  className={`rounded-2xl border p-3 text-sm ${
                    m.role === "user"
                      ? "ml-8 border-ink bg-ink text-white"
                      : "mr-4 border-border bg-surface text-ink"
                  }`}
                >
                  <p className="whitespace-pre-wrap">{m.text}</p>
                  {m.tools && m.tools.length > 0 && (
                    <div className="mt-2 space-y-1 border-t border-border pt-2">
                      {m.tools.map((t, i) => (
                        <p key={i} className="text-[11px] text-muted">
                          <span className="font-medium">{t.tool_name}:</span> {t.summary}
                        </p>
                      ))}
                    </div>
                  )}
                  {m.warnings && m.warnings.length > 0 && (
                    <div className="mt-2 space-y-1">
                      {m.warnings.map((w, i) => (
                        <p key={i} className="text-[11px] text-accent">
                          {w}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>

            <form onSubmit={handleSendChat} className="flex gap-2 border-t border-border pt-3">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Ask Genie to find dishes or preview cart..."
                className="h-11 flex-1 rounded-xl border border-border bg-surface px-3 text-sm text-ink"
              />
              <button
                type="submit"
                disabled={busy || !chatInput.trim()}
                className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent text-white disabled:opacity-50"
                aria-label="Send message"
              >
                <Send size={18} />
              </button>
            </form>
          </div>
        )}

        {tab === "cart" && (
          <div className="space-y-3">
            <h2 className="font-heading text-base font-bold text-ink">Your Cart</h2>

            {!cart || cart.items.length === 0 ? (
              <div className="rounded-2xl border border-border bg-surface p-6 text-center">
                <p className="text-sm text-muted">Your cart is empty.</p>
                <button
                  onClick={() => setTab("discover")}
                  className="mt-3 rounded-xl bg-accent px-4 py-2 text-xs font-semibold text-white"
                >
                  Browse restaurants
                </button>
              </div>
            ) : (
              <>
                <div className="rounded-2xl border border-border bg-surface p-3.5">
                  {cart.restaurant && (
                    <p className="mb-2 text-xs font-semibold text-ink">
                      {cart.restaurant.name}
                    </p>
                  )}
                  <div className="space-y-2.5">
                    {cart.items.map((item) => (
                      <div key={item.id} className="flex items-start justify-between gap-2 text-sm">
                        <div>
                          <p className="font-medium text-ink">
                            {item.quantity} × {item.dish_name}
                          </p>
                          <p className="text-[11px] text-muted">{item.allergen_metadata_note}</p>
                        </div>
                        <span className="text-ink tabular-nums">₹{item.line_total_inr}</span>
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 flex items-center justify-between border-t border-border pt-2.5 text-sm font-semibold text-ink">
                    <span>Item subtotal</span>
                    <span className="tabular-nums">₹{cart.item_subtotal_inr}</span>
                  </div>
                </div>

                {cart.warnings.length > 0 && (
                  <div className="space-y-1 rounded-2xl border border-accent/30 bg-accent-soft p-3 text-xs text-ink">
                    {cart.warnings.map((w, i) => (
                      <p key={i} className="flex items-start gap-1.5">
                        <AlertTriangle size={14} className="mt-0.5 shrink-0 text-accent" />
                        <span>{w}</span>
                      </p>
                    ))}
                  </div>
                )}

                {!pendingPreview && (
                  <button
                    disabled={busy}
                    onClick={() => void handlePreviewOrder()}
                    className="h-12 w-full rounded-xl bg-accent text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-60"
                  >
                    {busy ? "Preparing preview..." : "Preview order"}
                  </button>
                )}
              </>
            )}

            {pendingPreview && (
              <div className="space-y-3 rounded-2xl border-2 border-accent bg-surface p-4">
                <div className="flex items-center justify-between">
                  <h3 className="font-heading text-base font-bold text-ink">
                    Confirm Order Preview
                  </h3>
                  <span className="text-[11px] text-muted tabular-nums">
                    v{pendingPreview.cart_version}
                  </span>
                </div>
                <div className="space-y-1 text-xs text-muted">
                  <div className="flex justify-between">
                    <span>Item subtotal</span>
                    <span className="tabular-nums">₹{pendingPreview.item_subtotal_inr}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Delivery fee</span>
                    <span className="tabular-nums">₹{pendingPreview.delivery_fee_inr}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Platform fee</span>
                    <span className="tabular-nums">₹{pendingPreview.platform_fee_inr}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Taxes</span>
                    <span className="tabular-nums">₹{pendingPreview.tax_inr}</span>
                  </div>
                  <div className="flex justify-between border-t border-border pt-1.5 text-sm font-semibold text-ink">
                    <span>To Pay</span>
                    <span className="tabular-nums">₹{pendingPreview.total_inr}</span>
                  </div>
                </div>
                <p className="flex items-center gap-1.5 text-xs text-muted">
                  <Clock size={14} />
                  <span>
                    ETA ~{pendingPreview.eta_minutes} mins
                    {pendingPreview.eta_is_approximate ? " (approximate)" : ""}
                  </span>
                </p>

                {pendingPreview.requires_budget_approval && (
                  <label className="flex items-start gap-2 text-xs text-ink">
                    <input
                      type="checkbox"
                      checked={budgetApproved}
                      onChange={(e) => setBudgetApproved(e.target.checked)}
                      className="mt-0.5"
                    />
                    <span>
                      I approve exceeding my saved budget (₹{pendingPreview.saved_budget_inr}).
                    </span>
                  </label>
                )}

                {pendingPreview.requires_high_value_approval && (
                  <label className="flex items-start gap-2 text-xs text-ink">
                    <input
                      type="checkbox"
                      checked={highValueApproved}
                      onChange={(e) => setHighValueApproved(e.target.checked)}
                      className="mt-0.5"
                    />
                    <span>I explicitly approve this high-value order.</span>
                  </label>
                )}

                <button
                  disabled={
                    busy ||
                    (pendingPreview.requires_budget_approval && !budgetApproved) ||
                    (pendingPreview.requires_high_value_approval && !highValueApproved)
                  }
                  onClick={() => void handleConfirmAndPlace()}
                  className="h-12 w-full rounded-xl bg-accent text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-50"
                >
                  {busy
                    ? "Placing order..."
                    : `Confirm and place order · ₹${pendingPreview.total_inr}`}
                </button>
              </div>
            )}
          </div>
        )}

        {tab === "order" && (
          <div className="space-y-3">
            <h2 className="font-heading text-base font-bold text-ink">Order Status</h2>
            {!activeOrder ? (
              <div className="rounded-2xl border border-border bg-surface p-6 text-center">
                <p className="text-sm text-muted">No active order yet.</p>
              </div>
            ) : (
              <div className="space-y-3 rounded-2xl border border-border bg-surface p-4">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 font-heading text-sm font-bold text-ink">
                    <CheckCircle2 size={16} className="text-veg" />
                    {activeOrder.status}
                  </span>
                  <span className="text-xs font-semibold text-ink tabular-nums">
                    ₹{activeOrder.total_inr}
                  </span>
                </div>
                <p className="text-xs text-muted">
                  {activeOrder.restaurant_name} · {activeOrder.restaurant_city}
                </p>
                {activeOrder.eta_minutes !== null && (
                  <p className="text-xs text-muted">
                    ETA ~{activeOrder.eta_minutes} mins
                    {activeOrder.eta_is_approximate ? " (approximate)" : ""}
                  </p>
                )}
                <div className="space-y-1 border-t border-border pt-2">
                  {activeOrder.events.map((ev) => (
                    <p key={ev.id} className="text-xs text-muted">
                      <span className="font-medium text-ink">{ev.to_status}</span>
                      {ev.note ? ` — ${ev.note}` : ""}
                    </p>
                  ))}
                </div>
                <div className="flex gap-2 pt-1">
                  <button
                    onClick={() => void handleRefreshOrder()}
                    disabled={busy}
                    className="h-10 flex-1 rounded-xl border border-border bg-surface text-xs font-semibold text-ink"
                  >
                    Refresh
                  </button>
                  {(activeOrder.status === "PLACED" || activeOrder.status === "ACCEPTED") && (
                    <button
                      onClick={() => void handleCancelOrder()}
                      disabled={busy}
                      className="h-10 flex-1 rounded-xl border border-nonveg/40 bg-red-50 text-xs font-semibold text-nonveg"
                    >
                      Cancel order
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </main>

      {/* Single-restaurant replace confirmation dialog */}
      {replaceConflict && (
        <div className="fixed inset-0 z-30 flex items-end justify-center bg-black/40 p-4">
          <div className="w-full max-w-[448px] rounded-2xl border border-border bg-surface p-4">
            <h3 className="font-heading text-base font-bold text-ink">Replace cart items?</h3>
            <p className="mt-1 text-xs text-muted">
              Your cart contains dishes from {replaceConflict.cartRestaurantName}. Replace them
              with {replaceConflict.requestedRestaurantName}?
            </p>
            <div className="mt-4 flex gap-2">
              <button
                onClick={() => setReplaceConflict(null)}
                className="h-10 flex-1 rounded-xl border border-border bg-surface text-xs font-semibold text-ink"
              >
                Keep current
              </button>
              <button
                onClick={() =>
                  void handleAddDish(
                    { id: replaceConflict.dishId } as Dish,
                    replaceConflict
                  )
                }
                className="h-10 flex-1 rounded-xl bg-accent text-xs font-semibold text-white"
              >
                Replace cart
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Sticky floating cart bar (when cart non-empty and not on cart tab) */}
      {tab !== "cart" && cart && cart.item_count > 0 && (
        <button
          onClick={() => setTab("cart")}
          className="fixed bottom-16 left-4 right-4 z-20 mx-auto flex h-12 max-w-[448px] items-center justify-between rounded-xl bg-accent px-4 text-sm font-semibold text-white shadow-sm"
        >
          <span className="tabular-nums">
            {cart.item_count} item{cart.item_count > 1 ? "s" : ""} · ₹{cart.item_subtotal_inr}
          </span>
          <span className="flex items-center gap-1">
            View Cart <ChevronRight size={16} />
          </span>
        </button>
      )}

      {/* Bottom navigation */}
      <nav className="fixed bottom-0 left-0 right-0 z-20 mx-auto flex h-14 max-w-[480px] border-t border-border bg-surface">
        {(
          [
            ["discover", "Discover", Compass],
            ["genie", "Genie", MessageSquare],
            ["cart", "Cart", ShoppingBag],
            ["order", "Order", Clock],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className={`flex flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium ${
              tab === id ? "text-accent" : "text-muted"
            }`}
          >
            <Icon size={18} strokeWidth={2} />
            <span>{label}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}
