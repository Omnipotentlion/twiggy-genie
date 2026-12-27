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
  User as UserIcon,
  LogOut,
  Plus,
  Minus,
  Trash2,
  RefreshCw,
} from "lucide-react";
import {
  ALLERGEN_OPTIONS,
  type AllergenTag,
  type CartData,
  type DietType,
  type Dish,
  type OrderData,
  type OrderStatus,
  type PendingPreview,
  type Restaurant,
  type ToolActivity,
  type UserPublic,
} from "@/lib/types";
import {
  AgentApiError,
  addCartItem,
  cancelOrder,
  clearCart,
  confirmOrder,
  createEvalToken,
  getMenu,
  getProfile,
  listOrders,
  loginCustomer,
  logoutCustomer,
  previewOrder,
  removeCartItem,
  searchRestaurants,
  sendChat,
  signupCustomer,
  trackOrder,
  transitionOrderStatus,
  updateCartItemQuantity,
  updateProfile,
  viewCart,
} from "@/lib/api";
import { getCuisineImage, getDishImage } from "@/lib/images";
import { OrderTimeline } from "@/components/OrderTimeline";

type Tab = "discover" | "genie" | "cart" | "order";
type AuthMode = "login" | "signup" | "eval";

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
const CUISINES = [
  "All",
  "Biryani",
  "North Indian",
  "South Indian",
  "Chinese",
  "Street Food",
  "Seafood",
  "Healthy",
  "Desserts",
];
const DIETS: { value: DietType; label: string }[] = [
  { value: "veg", label: "Veg" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Veg" },
];

function priceBandLabel(band: number): string {
  return "₹".repeat(Math.max(1, Math.min(4, band || 1)));
}

export default function HomePage() {
  // In-memory auth session state (never persists tokens in localStorage)
  const [token, setToken] = useState<string | null>(null);
  const [userProfile, setUserProfile] = useState<UserPublic | null>(null);
  const [authMode, setAuthMode] = useState<AuthMode>("login");

  // Login / Signup / Profile form state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<AllergenTag[]>([]);
  const [budgetInput, setBudgetInput] = useState("500");
  const [authLoading, setAuthLoading] = useState(false);

  // Profile drawer state
  const [profileOpen, setProfileOpen] = useState(false);
  const [editCity, setEditCity] = useState("Bengaluru");
  const [editAddress, setEditAddress] = useState("");
  const [editDiet, setEditDiet] = useState<DietType>("veg");
  const [editAllergens, setEditAllergens] = useState<AllergenTag[]>([]);
  const [editBudget, setEditBudget] = useState("");

  // Navigation & feedback
  const [tab, setTab] = useState<Tab>("discover");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Discovery & menu state
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCuisine, setSelectedCuisine] = useState<string>("All");
  const [openOnly, setOpenOnly] = useState(false);
  const [minRating, setMinRating] = useState<number | undefined>(undefined);
  const [priceBand, setPriceBand] = useState<number | undefined>(undefined);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [restaurantsLoading, setRestaurantsLoading] = useState(false);

  const [selectedRestaurant, setSelectedRestaurant] = useState<Restaurant | null>(null);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [menuLoading, setMenuLoading] = useState(false);
  const [vegOnlyMenu, setVegOnlyMenu] = useState(false);
  const [hideMyAllergens, setHideMyAllergens] = useState(false);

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

  // Order history & active tracking state
  const [orders, setOrders] = useState<OrderData[]>([]);
  const [activeOrder, setActiveOrder] = useState<OrderData | null>(null);

  const clearClientSession = useCallback((notice?: string) => {
    setToken(null);
    setUserProfile(null);
    setSessionId(null);
    setCart(null);
    setPendingPreview(null);
    setOrders([]);
    setActiveOrder(null);
    setSelectedRestaurant(null);
    setDishes([]);
    setMessages([]);
    setProfileOpen(false);
    if (notice) setErrorMsg(notice);
  }, []);

  const handleApiError = useCallback(
    (err: unknown, fallback: string) => {
      if (err instanceof AgentApiError && err.status === 401) {
        clearClientSession("Your session expired or was logged out. Please sign in again.");
        return;
      }
      setErrorMsg(err instanceof Error ? err.message : fallback);
    },
    [clearClientSession]
  );

  const loadRestaurants = useCallback(
    async (authToken: string) => {
      setRestaurantsLoading(true);
      try {
        const res = await searchRestaurants(authToken, {
          city,
          search: searchQuery.trim() || undefined,
          cuisine: selectedCuisine === "All" ? undefined : selectedCuisine,
          open_only: openOnly || undefined,
          min_rating: minRating,
          price_band: priceBand,
        });
        setRestaurants(res.items);
      } catch (err) {
        handleApiError(err, "Failed to load restaurants.");
      } finally {
        setRestaurantsLoading(false);
      }
    },
    [city, searchQuery, selectedCuisine, openOnly, minRating, priceBand, handleApiError]
  );

  const refreshCart = useCallback(
    async (authToken: string) => {
      try {
        const c = await viewCart(authToken);
        setCart(c);
      } catch (err) {
        if (err instanceof AgentApiError && err.status === 401) {
          handleApiError(err, "Session expired.");
        }
      }
    },
    [handleApiError]
  );

  const refreshOrders = useCallback(
    async (authToken: string, selectId?: string) => {
      try {
        const list = await listOrders(authToken);
        setOrders(list);
        if (list.length > 0) {
          setActiveOrder((prev) => {
            const targetId = selectId || prev?.id;
            return (targetId ? list.find((o) => o.id === targetId) : undefined) || list[0];
          });
        } else {
          setActiveOrder(null);
        }
      } catch (err) {
        if (err instanceof AgentApiError && err.status === 401) {
          handleApiError(err, "Session expired.");
        }
      }
    },
    [handleApiError]
  );

  useEffect(() => {
    if (token) {
      void loadRestaurants(token);
      void refreshCart(token);
      void refreshOrders(token);
    }
  }, [token, loadRestaurants, refreshCart, refreshOrders]);

  function applyAuthenticatedUser(newToken: string, profile: UserPublic) {
    setToken(newToken);
    setUserProfile(profile);
    setCity(profile.city);
    setDiet(profile.diet);
    setAllergens((profile.allergens || []) as AllergenTag[]);
    setDeliveryAddress(profile.delivery_address || "");
    setBudgetInput(profile.default_budget !== null ? String(profile.default_budget) : "");
    setEditCity(profile.city);
    setEditAddress(profile.delivery_address || "");
    setEditDiet(profile.diet);
    setEditAllergens((profile.allergens || []) as AllergenTag[]);
    setEditBudget(profile.default_budget !== null ? String(profile.default_budget) : "");
    setSelectedRestaurant(null);
    setTab("discover");
    setMessages([
      {
        role: "assistant",
        text: `Welcome! You're browsing ${profile.city} (${profile.diet}${
          profile.allergens.length > 0 ? `, avoiding ${profile.allergens.join(", ")}` : ""
        }). Ask me to find dishes, check menus, or prepare an order preview.`,
      },
    ]);
  }

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setAuthLoading(true);
    try {
      const parsedBudget =
        budgetInput.trim() === "" ? undefined : Math.max(0, Number.parseInt(budgetInput, 10));
      const cleanBudget = Number.isNaN(parsedBudget as number) ? undefined : parsedBudget;

      if (authMode === "login") {
        const res = await loginCustomer({
          email: email.trim(),
          password,
        });
        applyAuthenticatedUser(res.access_token, res.user);
      } else if (authMode === "signup") {
        const res = await signupCustomer({
          email: email.trim(),
          password,
          city,
          diet,
          allergens,
          delivery_address: deliveryAddress.trim() || undefined,
          default_budget: cleanBudget,
        });
        applyAuthenticatedUser(res.access_token, res.user);
      } else {
        const { token: evalToken } = await createEvalToken({
          diet,
          allergens,
          city,
          budget: cleanBudget,
        });
        const profile = await getProfile(evalToken);
        applyAuthenticatedUser(evalToken, profile);
      }
      setPassword("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleLogout() {
    if (!token || busy) return;
    setBusy(true);
    try {
      await logoutCustomer(token);
    } catch {
      // Clear local session even if token was already expired/revoked
    } finally {
      setBusy(false);
      clearClientSession();
    }
  }

  async function handleSaveProfile(e: React.FormEvent) {
    e.preventDefault();
    if (!token || busy) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const parsedBudget =
        editBudget.trim() === "" ? null : Math.max(0, Number.parseInt(editBudget, 10));
      const updated = await updateProfile(token, {
        city: editCity,
        delivery_address: editAddress.trim() || null,
        diet: editDiet,
        allergens: editAllergens,
        default_budget: parsedBudget !== null && Number.isNaN(parsedBudget) ? null : parsedBudget,
      });
      setUserProfile(updated);
      setCity(updated.city);
      setDiet(updated.diet);
      setAllergens((updated.allergens || []) as AllergenTag[]);
      setDeliveryAddress(updated.delivery_address || "");
      setPendingPreview(null);
      setProfileOpen(false);
      await loadRestaurants(token);
      await refreshCart(token);
    } catch (err) {
      handleApiError(err, "Could not update profile.");
    } finally {
      setBusy(false);
    }
  }

  async function fetchRestaurantMenu(
    authToken: string,
    restaurantId: string,
    vegOnlyVal: boolean,
    hideAllergensVal: boolean
  ) {
    setMenuLoading(true);
    setErrorMsg(null);
    try {
      const firstAllergen = hideAllergensVal && allergens.length > 0 ? allergens[0] : "";
      const res = await getMenu(authToken, restaurantId, {
        vegOnly: vegOnlyVal,
        excludeAllergen: firstAllergen,
      });
      setSelectedRestaurant(res.restaurant);
      let loaded = res.menu.items;
      if (hideAllergensVal && allergens.length > 0) {
        loaded = loaded.filter(
          (d) =>
            d.allergens.length > 0 &&
            !d.allergens.some((a) => allergens.includes(a as AllergenTag))
        );
      }
      setDishes(loaded);
    } catch (err) {
      handleApiError(err, "Failed to load menu.");
    } finally {
      setMenuLoading(false);
    }
  }

  async function handleOpenRestaurant(r: Restaurant) {
    if (!token) return;
    setSelectedRestaurant(r);
    await fetchRestaurantMenu(token, r.id, vegOnlyMenu, hideMyAllergens);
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
        handleApiError(err, "Could not add dish.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleAdjustItemQty(itemId: string, nextQty: number) {
    if (!token || busy) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const updated =
        nextQty <= 0
          ? await removeCartItem(token, itemId)
          : await updateCartItemQuantity(token, itemId, nextQty);
      setCart(updated);
      setPendingPreview(null);
    } catch (err) {
      handleApiError(err, "Could not update cart item.");
    } finally {
      setBusy(false);
    }
  }

  async function handleClearCart() {
    if (!token || busy) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const updated = await clearCart(token);
      setCart(updated);
      setPendingPreview(null);
    } catch (err) {
      handleApiError(err, "Could not clear cart.");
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
      if (err instanceof AgentApiError && err.status === 401) {
        handleApiError(err, "Session expired.");
        return;
      }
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
      handleApiError(err, "Could not generate preview.");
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
      await refreshOrders(token, order.id);
      setTab("order");
    } catch (err) {
      handleApiError(err, "Order placement failed.");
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
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
    } catch (err) {
      handleApiError(err, "Could not refresh order.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelOrder() {
    if (!token || !activeOrder || busy) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const updated = await cancelOrder(token, activeOrder.id, "Cancelled by customer");
      setActiveOrder(updated);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
    } catch (err) {
      handleApiError(err, "Could not cancel order.");
    } finally {
      setBusy(false);
    }
  }

  async function handleOperatorTransition(nextStatus: OrderStatus) {
    if (!token || !activeOrder || busy) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const updated = await transitionOrderStatus(token, activeOrder.id, nextStatus);
      setActiveOrder(updated);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
    } catch (err) {
      handleApiError(err, "Could not advance order status.");
    } finally {
      setBusy(false);
    }
  }

  // =========================================================================
  // Unauthenticated Auth & Onboarding Screen
  // =========================================================================
  if (!token) {
    return (
      <main className="px-4 py-7">
        <div className="mb-5">
          <h1 className="font-heading text-2xl font-bold tracking-tight text-ink">
            Twiggy Genie
          </h1>
          <p className="mt-1 text-sm text-muted">
            Sign in or create an account to save your delivery city, dietary rules, and order history.
          </p>
        </div>

        {/* Auth mode tabs */}
        <div className="mb-4 grid grid-cols-3 gap-1 rounded-xl border border-border bg-surface p-1">
          {(
            [
              ["login", "Sign In"],
              ["signup", "Create Account"],
              ["eval", "Guest Demo"],
            ] as const
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              onClick={() => {
                setAuthMode(mode);
                setErrorMsg(null);
              }}
              className={`h-9 rounded-lg text-xs font-semibold transition-colors ${
                authMode === mode
                  ? "bg-ink text-white"
                  : "text-muted hover:text-ink"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <form
          onSubmit={handleAuthSubmit}
          className="space-y-4 rounded-2xl border border-border bg-surface p-4"
        >
          {authMode !== "eval" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">
                  Email address
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="h-11 w-full rounded-xl border border-border bg-surface px-3 text-sm text-ink"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-muted">
                  Password {authMode === "signup" ? "(min 8 characters)" : ""}
                </label>
                <input
                  type="password"
                  required
                  minLength={authMode === "signup" ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="h-11 w-full rounded-xl border border-border bg-surface px-3 text-sm text-ink"
                />
              </div>
            </>
          )}

          {authMode === "eval" && (
            <p className="rounded-xl border border-border bg-canvas px-3 py-2 text-xs text-muted">
              Guest Evaluation Mode creates an anonymous, temporary profile for testing only.
              Use Sign In or Create Account for real customer accounts.
            </p>
          )}

          {authMode !== "login" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">City</label>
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

              {authMode === "signup" && (
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">
                    Delivery address (optional)
                  </label>
                  <input
                    type="text"
                    value={deliveryAddress}
                    onChange={(e) => setDeliveryAddress(e.target.value)}
                    placeholder="100 Feet Road, Indiranagar"
                    className="h-11 w-full rounded-xl border border-border bg-surface px-3 text-sm text-ink"
                  />
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-medium text-muted">
                  Dietary preference
                </label>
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
                <label className="mb-1 block text-xs font-medium text-muted">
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
                <label className="mb-1 block text-xs font-medium text-muted">
                  Saved budget alert threshold (₹, optional)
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
            </>
          )}

          {errorMsg && (
            <div className="rounded-xl border border-nonveg/30 bg-red-50 px-3 py-2 text-xs text-nonveg">
              {errorMsg}
            </div>
          )}

          <button
            type="submit"
            disabled={authLoading}
            className="h-12 w-full rounded-xl bg-accent text-sm font-semibold text-white transition-transform hover:bg-accent-hover active:scale-[0.98] disabled:opacity-60"
          >
            {authLoading
              ? authMode === "login"
                ? "Signing in..."
                : authMode === "signup"
                  ? "Creating account..."
                  : "Starting guest session..."
              : authMode === "login"
                ? "Sign in"
                : authMode === "signup"
                  ? "Create account & browse"
                  : "Start guest evaluation"}
          </button>
        </form>
      </main>
    );
  }

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    selectedCuisine !== "All" ||
    openOnly ||
    minRating !== undefined ||
    priceBand !== undefined;

  // =========================================================================
  // Authenticated Ordering Shell
  // =========================================================================
  return (
    <div className="flex min-h-screen flex-col pb-24">
      {/* Compact sticky header */}
      <header className="sticky top-0 z-10 flex h-14 items-center justify-between border-b border-border bg-canvas px-4">
        <button
          type="button"
          onClick={() => setProfileOpen(true)}
          className="min-w-0 text-left"
        >
          <h1 className="truncate font-heading text-base font-bold leading-tight text-ink">
            {city}
            {userProfile?.delivery_address ? ` · ${userProfile.delivery_address}` : ""}
          </h1>
          <p className="truncate text-[11px] text-muted">
            {userProfile?.email || "Guest Eval Session"} · {diet}
            {allergens.length > 0 ? ` · No ${allergens.join(", ")}` : ""}
          </p>
        </button>

        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={() => setProfileOpen(true)}
            aria-label="Account and preferences"
            className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-surface text-ink"
          >
            <UserIcon size={15} />
          </button>
          <button
            type="button"
            onClick={() => void handleLogout()}
            disabled={busy}
            aria-label="Log out"
            className="flex h-8 items-center gap-1 rounded-lg border border-border bg-surface px-2 text-xs font-medium text-muted hover:text-ink"
          >
            <LogOut size={13} />
            <span>Log out</span>
          </button>
        </div>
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
        {/* DISCOVER FEED */}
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
                placeholder='Search "Biryani" or restaurant name'
                className="h-11 w-full rounded-xl border border-border bg-surface pl-10 pr-3 text-sm text-ink"
              />
            </div>

            {/* Cuisine chips */}
            <div className="flex gap-2 overflow-x-auto pb-1">
              {CUISINES.map((c) => {
                const active = selectedCuisine === c;
                return (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setSelectedCuisine(c)}
                    className={`shrink-0 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? "border-accent bg-accent text-white"
                        : "border-border bg-surface text-ink"
                    }`}
                  >
                    {c}
                  </button>
                );
              })}
            </div>

            {/* Supported rating, open status, and price filters */}
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setOpenOnly((v) => !v)}
                className={`rounded-full border px-3 py-1 text-xs font-medium ${
                  openOnly
                    ? "border-ink bg-ink text-white"
                    : "border-border bg-surface text-ink"
                }`}
              >
                Open now
              </button>
              <button
                type="button"
                onClick={() => setMinRating((v) => (v === 4.2 ? undefined : 4.2))}
                className={`rounded-full border px-3 py-1 text-xs font-medium ${
                  minRating === 4.2
                    ? "border-ink bg-ink text-white"
                    : "border-border bg-surface text-ink"
                }`}
              >
                Rating 4.2+
              </button>
              {[1, 2, 3].map((band) => (
                <button
                  key={band}
                  type="button"
                  onClick={() => setPriceBand((v) => (v === band ? undefined : band))}
                  className={`rounded-full border px-2.5 py-1 text-xs font-medium ${
                    priceBand === band
                      ? "border-ink bg-ink text-white"
                      : "border-border bg-surface text-ink"
                  }`}
                >
                  {priceBandLabel(band)}
                </button>
              ))}
              {hasActiveFilters && (
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery("");
                    setSelectedCuisine("All");
                    setOpenOnly(false);
                    setMinRating(undefined);
                    setPriceBand(undefined);
                  }}
                  className="text-xs font-medium text-accent"
                >
                  Clear
                </button>
              )}
            </div>

            {/* Restaurant feed */}
            {restaurantsLoading ? (
              <div className="space-y-3 pt-1">
                {[1, 2, 3].map((n) => (
                  <div
                    key={n}
                    className="overflow-hidden rounded-2xl border border-border bg-surface p-3"
                  >
                    <div className="aspect-[16/10] w-full rounded-xl bg-border/40" />
                    <div className="mt-3 h-4 w-2/3 rounded bg-border/50" />
                    <div className="mt-2 h-3 w-1/2 rounded bg-border/40" />
                  </div>
                ))}
              </div>
            ) : (
              <div className="space-y-3.5 pt-1">
                {restaurants.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => void handleOpenRestaurant(r)}
                    className="w-full overflow-hidden rounded-2xl border border-border bg-surface text-left transition-transform active:scale-[0.98]"
                  >
                    <div className="relative aspect-[16/10] w-full overflow-hidden bg-border/30">
                      <img
                        src={getCuisineImage(r.cuisine)}
                        alt={`${r.name} — ${r.cuisine}`}
                        className="h-full w-full object-cover"
                      />
                      {!r.is_open && (
                        <span className="absolute left-3 top-3 rounded-lg bg-ink/85 px-2.5 py-1 text-[11px] font-semibold text-white">
                          Currently Closed
                        </span>
                      )}
                    </div>
                    <div className="p-3.5">
                      <div className="flex items-baseline justify-between gap-2">
                        <h2 className="font-heading text-[16px] font-bold text-ink">
                          {r.name}
                        </h2>
                        <span className="flex shrink-0 items-center gap-1 text-xs font-semibold text-ink tabular-nums">
                          <Star size={13} className="fill-star text-star" />
                          {r.rating}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-muted">
                        {r.cuisine} · {priceBandLabel(r.price_band)} · {r.open_hours}
                      </p>
                      <p className="mt-1 line-clamp-1 text-xs text-muted">
                        {r.description}
                      </p>
                    </div>
                  </button>
                ))}
                {restaurants.length === 0 && (
                  <div className="rounded-2xl border border-border bg-surface p-8 text-center">
                    <p className="text-sm font-medium text-ink">
                      No matching restaurants in {city}.
                    </p>
                    <p className="mt-1 text-xs text-muted">
                      Try clearing your cuisine or rating filters.
                    </p>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* MENU VIEW */}
        {tab === "discover" && selectedRestaurant && (
          <div className="space-y-3">
            <button
              type="button"
              onClick={() => setSelectedRestaurant(null)}
              className="flex items-center gap-1 text-xs font-medium text-muted hover:text-ink"
            >
              <ArrowLeft size={16} /> Back to restaurants
            </button>

            <div className="overflow-hidden rounded-2xl border border-border bg-surface">
              <div className="aspect-[16/9] w-full overflow-hidden bg-border/30">
                <img
                  src={getCuisineImage(selectedRestaurant.cuisine)}
                  alt={selectedRestaurant.name}
                  className="h-full w-full object-cover"
                />
              </div>
              <div className="p-3.5">
                <div className="flex items-baseline justify-between gap-2">
                  <h2 className="font-heading text-xl font-bold text-ink">
                    {selectedRestaurant.name}
                  </h2>
                  <span className="flex items-center gap-1 text-xs font-semibold tabular-nums">
                    <Star size={13} className="fill-star text-star" />
                    {selectedRestaurant.rating}
                  </span>
                </div>
                <p className="mt-0.5 text-xs text-muted">
                  {selectedRestaurant.cuisine} · {selectedRestaurant.city} ·{" "}
                  {selectedRestaurant.open_hours}
                </p>
                {!selectedRestaurant.is_open && (
                  <p className="mt-2 rounded-xl border border-nonveg/30 bg-red-50 px-3 py-1.5 text-xs font-medium text-nonveg">
                    This restaurant is currently closed and cannot accept new orders.
                  </p>
                )}

                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      const next = !vegOnlyMenu;
                      setVegOnlyMenu(next);
                      void fetchRestaurantMenu(
                        token,
                        selectedRestaurant.id,
                        next,
                        hideMyAllergens
                      );
                    }}
                    className={`rounded-full border px-3 py-1 text-xs font-medium ${
                      vegOnlyMenu
                        ? "border-veg bg-veg-soft text-veg"
                        : "border-border bg-surface text-ink"
                    }`}
                  >
                    Veg only
                  </button>
                  {allergens.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        const next = !hideMyAllergens;
                        setHideMyAllergens(next);
                        void fetchRestaurantMenu(
                          token,
                          selectedRestaurant.id,
                          vegOnlyMenu,
                          next
                        );
                      }}
                      className={`rounded-full border px-3 py-1 text-xs font-medium ${
                        hideMyAllergens
                          ? "border-ink bg-ink text-white"
                          : "border-border bg-surface text-ink"
                      }`}
                    >
                      Verified safe for my allergens
                    </button>
                  )}
                </div>
              </div>
            </div>

            {menuLoading ? (
              <div className="space-y-2.5">
                {[1, 2, 3].map((n) => (
                  <div
                    key={n}
                    className="h-28 rounded-2xl border border-border bg-surface p-3.5"
                  />
                ))}
              </div>
            ) : (
              <div className="space-y-2.5">
                {dishes.map((dish) => {
                  const cartLine = cart?.items.find((ci) => ci.dish_id === dish.id);
                  return (
                    <div
                      key={dish.id}
                      className="flex items-start justify-between gap-3 rounded-2xl border border-border bg-surface p-3.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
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
                              : dish.veg_type === "egg"
                                ? "Egg"
                                : "Non-Veg"}
                          </span>
                          <span className="flex items-center gap-0.5 text-[11px] font-medium text-ink tabular-nums">
                            <Star size={11} className="fill-star text-star" />
                            {dish.rating}
                          </span>
                          <span className="text-[11px] text-muted">
                            · Spice {dish.spice_level}/5
                          </span>
                        </div>

                        <h3 className="mt-1 text-[15px] font-semibold leading-snug text-ink">
                          {dish.name}
                        </h3>

                        <p className="mt-0.5 text-xs font-medium text-ink tabular-nums">
                          ₹{dish.price}{" "}
                          <span className="font-normal text-muted">
                            · ~{dish.prep_minutes} mins prep
                          </span>
                        </p>

                        {dish.allergens.length > 0 ? (
                          <p className="mt-1 text-[11px] text-muted">
                            Listed allergens: {dish.allergens.join(", ")}
                          </p>
                        ) : (
                          <p className="mt-1 text-[11px] text-accent">
                            No allergens listed (cross-contact safety not guaranteed)
                          </p>
                        )}
                      </div>

                      <div className="relative h-[112px] w-[112px] shrink-0">
                        <img
                          src={getDishImage(dish.name, selectedRestaurant.cuisine)}
                          alt={dish.name}
                          className="h-[112px] w-[112px] rounded-2xl border border-border object-cover"
                        />
                        {cartLine ? (
                          <div className="absolute -bottom-2 left-1/2 flex h-9 -translate-x-1/2 items-center gap-1.5 rounded-xl border border-accent bg-surface px-2 text-xs font-bold text-accent shadow-sm">
                            <button
                              type="button"
                              disabled={busy}
                              aria-label={`Decrease ${dish.name}`}
                              onClick={() =>
                                void handleAdjustItemQty(cartLine.id, cartLine.quantity - 1)
                              }
                              className="p-1"
                            >
                              <Minus size={13} />
                            </button>
                            <span className="min-w-[16px] text-center tabular-nums">
                              {cartLine.quantity}
                            </span>
                            <button
                              type="button"
                              disabled={busy || !selectedRestaurant.is_open}
                              aria-label={`Increase ${dish.name}`}
                              onClick={() =>
                                void handleAdjustItemQty(cartLine.id, cartLine.quantity + 1)
                              }
                              className="p-1"
                            >
                              <Plus size={13} />
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            disabled={busy || !selectedRestaurant.is_open}
                            onClick={() => void handleAddDish(dish)}
                            className="absolute -bottom-2 left-1/2 h-9 -translate-x-1/2 rounded-xl border border-accent bg-accent-soft px-4 text-xs font-bold text-accent shadow-sm transition-transform active:scale-[0.98] disabled:border-border disabled:bg-surface disabled:text-muted"
                          >
                            ADD
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
                {dishes.length === 0 && (
                  <p className="rounded-2xl border border-border bg-surface p-6 text-center text-sm text-muted">
                    No dishes match the selected filters at {selectedRestaurant.name}.
                  </p>
                )}
              </div>
            )}
          </div>
        )}

        {/* GENIE CHAT */}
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

        {/* CART & EXPLICIT CHECKOUT PREVIEW */}
        {tab === "cart" && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-heading text-base font-bold text-ink">Your Cart</h2>
              {cart && cart.items.length > 0 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleClearCart()}
                  className="text-xs font-medium text-nonveg"
                >
                  Clear cart
                </button>
              )}
            </div>

            {!cart || cart.items.length === 0 ? (
              <div className="rounded-2xl border border-border bg-surface p-6 text-center">
                <p className="text-sm text-muted">Your cart is empty.</p>
                <button
                  type="button"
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
                    <div className="mb-3 flex items-center justify-between border-b border-border pb-2">
                      <div>
                        <p className="font-heading text-sm font-bold text-ink">
                          {cart.restaurant.name}
                        </p>
                        <p className="text-[11px] text-muted">
                          {cart.restaurant.cuisine} · {cart.restaurant.city}
                        </p>
                      </div>
                      <span className="text-[11px] text-muted tabular-nums">
                        Cart v{cart.version}
                      </span>
                    </div>
                  )}

                  <div className="space-y-3">
                    {cart.items.map((item) => (
                      <div key={item.id} className="flex items-start justify-between gap-2.5">
                        <img
                          src={getDishImage(item.dish_name, cart.restaurant?.cuisine)}
                          alt={item.dish_name}
                          className="h-12 w-12 shrink-0 rounded-xl border border-border object-cover"
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-semibold text-ink">{item.dish_name}</p>
                          <p className="text-[11px] text-muted tabular-nums">
                            ₹{item.unit_price_inr} each
                          </p>
                          <p className="mt-0.5 text-[11px] text-muted">
                            {item.allergen_metadata_note}
                          </p>
                        </div>
                        <div className="flex flex-col items-end gap-1.5">
                          <div className="flex items-center gap-1 rounded-xl border border-border bg-canvas px-1.5 py-0.5">
                            <button
                              type="button"
                              disabled={busy}
                              aria-label={`Decrease quantity of ${item.dish_name}`}
                              onClick={() =>
                                void handleAdjustItemQty(item.id, item.quantity - 1)
                              }
                              className="p-1 text-ink"
                            >
                              {item.quantity === 1 ? (
                                <Trash2 size={13} className="text-nonveg" />
                              ) : (
                                <Minus size={13} />
                              )}
                            </button>
                            <span className="min-w-[18px] text-center text-xs font-semibold tabular-nums">
                              {item.quantity}
                            </span>
                            <button
                              type="button"
                              disabled={busy}
                              aria-label={`Increase quantity of ${item.dish_name}`}
                              onClick={() =>
                                void handleAdjustItemQty(item.id, item.quantity + 1)
                              }
                              className="p-1 text-ink"
                            >
                              <Plus size={13} />
                            </button>
                          </div>
                          <span className="text-xs font-semibold text-ink tabular-nums">
                            ₹{item.line_total_inr}
                          </span>
                        </div>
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
                    type="button"
                    disabled={busy}
                    onClick={() => void handlePreviewOrder()}
                    className="h-12 w-full rounded-xl bg-accent text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-60"
                  >
                    {busy ? "Preparing preview..." : "Preview order & delivery"}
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
                    Cart v{pendingPreview.cart_version}
                  </span>
                </div>

                <div className="space-y-1 text-xs text-muted">
                  <div className="flex justify-between">
                    <span>Item subtotal ({pendingPreview.item_count} items)</span>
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
                  {pendingPreview.discount_inr > 0 && (
                    <div className="flex justify-between text-veg">
                      <span>Discount</span>
                      <span className="tabular-nums">-₹{pendingPreview.discount_inr}</span>
                    </div>
                  )}
                  <div className="flex justify-between border-t border-border pt-1.5 text-sm font-semibold text-ink">
                    <span>Total Payable</span>
                    <span className="tabular-nums">₹{pendingPreview.total_inr}</span>
                  </div>
                </div>

                <div className="space-y-1 rounded-xl bg-canvas p-2.5 text-xs text-muted">
                  <p className="flex items-center gap-1.5 font-medium text-ink">
                    <Clock size={14} />
                    <span>
                      ETA ~{pendingPreview.eta_minutes} mins
                      {pendingPreview.eta_is_approximate ? " (approximate)" : ""}
                    </span>
                  </p>
                  <p>{pendingPreview.eta_note}</p>
                  <p>
                    Deliver to:{" "}
                    <span className="text-ink">
                      {pendingPreview.delivery_address || `${pendingPreview.restaurant_city} (city center estimate)`}
                    </span>
                  </p>
                </div>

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
                    <span>
                      I explicitly confirm placing this high-value order (exceeds ₹2,000).
                    </span>
                  </label>
                )}

                <button
                  type="button"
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

        {/* ORDER TRACKING & LIFECYCLE TIMELINE */}
        {tab === "order" && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-heading text-base font-bold text-ink">Order Lifecycle</h2>
              <button
                type="button"
                disabled={busy}
                onClick={() => void refreshOrders(token)}
                className="flex items-center gap-1 text-xs font-medium text-muted hover:text-ink"
              >
                <RefreshCw size={13} /> Refresh
              </button>
            </div>

            {orders.length > 1 && (
              <div className="flex gap-2 overflow-x-auto pb-1">
                {orders.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => setActiveOrder(o)}
                    className={`shrink-0 rounded-full border px-3 py-1 text-xs font-medium ${
                      activeOrder?.id === o.id
                        ? "border-ink bg-ink text-white"
                        : "border-border bg-surface text-ink"
                    }`}
                  >
                    {o.restaurant_name} · ₹{o.total_inr}
                  </button>
                ))}
              </div>
            )}

            {!activeOrder ? (
              <div className="rounded-2xl border border-border bg-surface p-6 text-center">
                <p className="text-sm text-muted">You have not placed an order yet.</p>
                <button
                  type="button"
                  onClick={() => setTab("discover")}
                  className="mt-3 rounded-xl bg-accent px-4 py-2 text-xs font-semibold text-white"
                >
                  Discover restaurants
                </button>
              </div>
            ) : (
              <div className="space-y-4 rounded-2xl border border-border bg-surface p-4">
                <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
                  <div>
                    <div className="flex items-center gap-1.5 font-heading text-base font-bold text-ink">
                      <CheckCircle2 size={16} className="text-veg" />
                      <span>{activeOrder.restaurant_name}</span>
                    </div>
                    <p className="mt-0.5 text-xs text-muted">
                      {activeOrder.restaurant_city} · Status: {activeOrder.status}
                    </p>
                    {activeOrder.eta_minutes !== null && (
                      <p className="mt-1 text-xs text-muted">
                        Backend ETA: ~{activeOrder.eta_minutes} mins
                        {activeOrder.eta_is_approximate ? " (approximate)" : ""}
                      </p>
                    )}
                  </div>
                  <span className="font-heading text-sm font-bold text-ink tabular-nums">
                    ₹{activeOrder.total_inr}
                  </span>
                </div>

                {/* Full post-order stage timeline with actual timestamps */}
                <OrderTimeline
                  order={activeOrder}
                  busy={busy}
                  onTransition={(st) => void handleOperatorTransition(st)}
                />

                {/* Ordered items snapshot */}
                <div className="space-y-1.5 border-t border-border pt-3">
                  <p className="text-xs font-semibold text-ink">Ordered items</p>
                  {activeOrder.items.map((item) => (
                    <div key={item.id} className="flex justify-between text-xs text-muted">
                      <span>
                        {item.quantity} × {item.dish_name}
                      </span>
                      <span className="tabular-nums text-ink">₹{item.line_total_inr}</span>
                    </div>
                  ))}
                </div>

                <div className="flex gap-2 border-t border-border pt-3">
                  <button
                    type="button"
                    onClick={() => void handleRefreshOrder()}
                    disabled={busy}
                    className="h-10 flex-1 rounded-xl border border-border bg-surface text-xs font-semibold text-ink"
                  >
                    Sync status
                  </button>
                  {(activeOrder.status === "PLACED" ||
                    activeOrder.status === "ORDER_PLACED" ||
                    activeOrder.status === "ACCEPTED" ||
                    activeOrder.status === "ORDER_ACCEPTED") && (
                    <button
                      type="button"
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

      {/* Profile / Preferences Modal Sheet */}
      {profileOpen && (
        <div className="fixed inset-0 z-30 flex items-end justify-center bg-black/40 p-4">
          <form
            onSubmit={handleSaveProfile}
            className="w-full max-w-[448px] space-y-3 rounded-2xl border border-border bg-surface p-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-heading text-base font-bold text-ink">
                Profile & Dining Preferences
              </h3>
              <button
                type="button"
                onClick={() => setProfileOpen(false)}
                aria-label="Close profile"
              >
                <X size={18} />
              </button>
            </div>
            <p className="text-xs text-muted">
              Updating preferences bumps your cart version cleanly so stale checkouts cannot proceed.
            </p>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">City</label>
                <select
                  value={editCity}
                  onChange={(e) => setEditCity(e.target.value)}
                  className="h-10 w-full rounded-xl border border-border bg-surface px-2.5 text-xs text-ink"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">Diet</label>
                <select
                  value={editDiet}
                  onChange={(e) => setEditDiet(e.target.value as DietType)}
                  className="h-10 w-full rounded-xl border border-border bg-surface px-2.5 text-xs text-ink"
                >
                  {DIETS.map((d) => (
                    <option key={d.value} value={d.value}>
                      {d.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">
                Delivery address
              </label>
              <input
                type="text"
                value={editAddress}
                onChange={(e) => setEditAddress(e.target.value)}
                placeholder="Street, area, landmark"
                className="h-10 w-full rounded-xl border border-border bg-surface px-3 text-xs text-ink"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">Allergens</label>
              <div className="flex flex-wrap gap-1.5">
                {ALLERGEN_OPTIONS.map((tag) => {
                  const selected = editAllergens.includes(tag);
                  return (
                    <button
                      key={tag}
                      type="button"
                      onClick={() =>
                        setEditAllergens((prev) =>
                          selected ? prev.filter((a) => a !== tag) : [...prev, tag]
                        )
                      }
                      className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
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
              <label className="mb-1 block text-xs font-medium text-muted">
                Saved budget alert (₹)
              </label>
              <input
                type="number"
                min={0}
                value={editBudget}
                onChange={(e) => setEditBudget(e.target.value)}
                placeholder="Optional"
                className="h-10 w-full rounded-xl border border-border bg-surface px-3 text-xs text-ink tabular-nums"
              />
            </div>
            <div className="flex gap-2 pt-1">
              <button
                type="submit"
                disabled={busy}
                className="h-10 flex-1 rounded-xl bg-accent text-xs font-semibold text-white"
              >
                {busy ? "Saving..." : "Save preferences"}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleLogout()}
                className="h-10 rounded-xl border border-nonveg/40 bg-red-50 px-4 text-xs font-semibold text-nonveg"
              >
                Log out
              </button>
            </div>
          </form>
        </div>
      )}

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
                type="button"
                onClick={() => setReplaceConflict(null)}
                className="h-10 flex-1 rounded-xl border border-border bg-surface text-xs font-semibold text-ink"
              >
                Keep current
              </button>
              <button
                type="button"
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
          type="button"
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
            ["order", "Orders", Clock],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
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
