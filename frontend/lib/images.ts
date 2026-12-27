/**
 * Deterministic local culinary image selection backed by bundled assets under /public/images/cuisines/.
 * No external hotlinks; all attribution is documented in /public/images/ATTRIBUTION.md.
 */

const CUISINE_IMAGE_MAP: Record<string, string> = {
  biryani: "/images/cuisines/biryani.jpg",
  chinese: "/images/cuisines/chinese.jpg",
  desserts: "/images/cuisines/desserts.jpg",
  dessert: "/images/cuisines/desserts.jpg",
  healthy: "/images/cuisines/healthy.jpg",
  "north indian": "/images/cuisines/north-indian.jpg",
  seafood: "/images/cuisines/seafood.jpg",
  "south indian": "/images/cuisines/south-indian.jpg",
  "street food": "/images/cuisines/street-food.jpg",
};

const DEFAULT_FOOD_IMAGE = "/images/cuisines/north-indian.jpg";

export function getCuisineImage(cuisine?: string | null): string {
  const key = (cuisine || "").trim().toLowerCase();
  return CUISINE_IMAGE_MAP[key] || DEFAULT_FOOD_IMAGE;
}

const DISH_KEYWORDS: Array<[string[], string]> = [
  [["biryani", "pulao", "kebab", "haleem"], "/images/cuisines/biryani.jpg"],
  [["dosa", "idli", "vada", "upma", "uttapam", "pongal", "chettinad", "sambar", "lemon rice"], "/images/cuisines/south-indian.jpg"],
  [["noodle", "manchurian", "schezwan", "fried rice", "chilli", "chow", "momos", "hakka"], "/images/cuisines/chinese.jpg"],
  [["gulab", "jamun", "halwa", "brownie", "cake", "ice cream", "kheer", "payasam", "rasmalai", "jalebi", "dessert"], "/images/cuisines/desserts.jpg"],
  [["prawn", "fish", "crab", "pomfret", "surmai", "seafood", "shrimp"], "/images/cuisines/seafood.jpg"],
  [["chaat", "puri", "bhaji", "samosa", "kachori", "vada pav", "roll", "frankie", "tikki"], "/images/cuisines/street-food.jpg"],
  [["salad", "quinoa", "sprout", "khichdi", "oats", "bowl", "millet", "smoothie"], "/images/cuisines/healthy.jpg"],
  [["paneer", "naan", "dal", "butter", "masala", "roti", "paratha", "kulcha", "kofta", "chole"], "/images/cuisines/north-indian.jpg"],
];

export function getDishImage(dishName: string, restaurantCuisine?: string | null): string {
  const lower = dishName.trim().toLowerCase();
  for (const [keywords, path] of DISH_KEYWORDS) {
    if (keywords.some((kw) => lower.includes(kw))) {
      return path;
    }
  }
  return getCuisineImage(restaurantCuisine);
}
