export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export const ALLERGEN_OPTIONS = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
] as const;

export type AllergenTag = (typeof ALLERGEN_OPTIONS)[number];

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  rating: string | number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  allergen_metadata_note: string;
  price: number;
  prep_minutes: number;
  rating: string | number;
}

export interface CartItem {
  id: string;
  dish_id: string;
  dish_name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  allergens: string[];
  allergen_metadata_note: string;
  unit_price_inr: number;
  quantity: number;
  line_total_inr: number;
  customizations: Record<string, unknown>;
}

export interface CartData {
  cart_id: string | null;
  restaurant: Restaurant | null;
  items: CartItem[];
  item_count: number;
  item_subtotal_inr: number;
  version: number;
  saved_budget_inr: number | null;
  budget_exceeded: boolean;
  warnings: string[];
}

export interface ToolActivity {
  tool_name: string;
  arguments: Record<string, unknown>;
  status: "success" | "error" | "blocked";
  summary: string;
}

export interface PendingPreview {
  preview_id: string;
  session_id?: string;
  cart_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  items: Array<{
    dish_id: string;
    dish_name: string;
    quantity: number;
    unit_price_inr: number;
    line_total_inr: number;
    allergen_metadata_note: string;
  }>;
  item_subtotal_inr: number;
  delivery_fee_inr: number;
  platform_fee_inr: number;
  tax_inr: number;
  discount_inr: number;
  total_inr: number;
  eta_minutes: number;
  eta_is_approximate: boolean;
  eta_note: string;
  delivery_address: string | null;
  saved_budget_inr: number | null;
  budget_exceeded: boolean;
  requires_budget_approval: boolean;
  requires_high_value_approval: boolean;
  warnings: string[];
  expires_at: string;
}

export interface ChatResponse {
  session_id: string;
  reply: string;
  tool_activity: ToolActivity[];
  cart: CartData | null;
  pending_preview: PendingPreview | null;
  warnings: string[];
}

export interface OrderData {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  status: "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
  item_subtotal_inr: number;
  delivery_fee_inr: number;
  platform_fee_inr: number;
  tax_inr: number;
  discount_inr: number;
  total_inr: number;
  eta_minutes: number | null;
  eta_is_approximate: boolean;
  delivery_address: string | null;
  items: Array<{
    id: string;
    dish_id: string;
    dish_name: string;
    unit_price_inr: number;
    quantity: number;
    line_total_inr: number;
  }>;
  events: Array<{
    id: string;
    from_status: string | null;
    to_status: string;
    note: string | null;
    created_at: string;
  }>;
  created_at: string;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}
