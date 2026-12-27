# Image Assets & Attribution

All cuisine and dish preview imagery under `frontend/public/images/` is stored locally inside the repository so the application loads reliably offline and in Docker without broken external hotlinks or tracking requests.

| Local Asset | Category / Fallback Scope | Source & Origin | Creator / Generator | License |
|---|---|---|---|---|
| `/images/cuisines/biryani.jpg` | `Biryani` restaurants & biryani dishes | Generated project asset for Twiggy Genie | Google Gemini Nano Banana (`image-generator`) | Project bespoke asset |
| `/images/cuisines/south-indian.jpg` | `South Indian` restaurants & dosa/idli/vada dishes | Generated project asset for Twiggy Genie | Google Gemini Nano Banana (`image-generator`) | Project bespoke asset |
| `/images/cuisines/north-indian.jpg` | `North Indian` restaurants & curry/naan/paneer dishes | Generated project asset for Twiggy Genie | Google Gemini Nano Banana (`image-generator`) | Project bespoke asset |
| `/images/cuisines/seafood.jpg` | `Seafood` restaurants & fish/prawn dishes | Generated project asset for Twiggy Genie | Google Gemini Nano Banana (`image-generator`) | Project bespoke asset |
| `/images/cuisines/street-food.jpg` | `Street Food` restaurants & chaat/pav bhaji/roll dishes | Generated project asset for Twiggy Genie | Google Gemini Nano Banana (`image-generator`) | Project bespoke asset |
| `/images/cuisines/healthy.jpg` | `Healthy` restaurants & salad/khichdi/bowl dishes | Generated project asset for Twiggy Genie | Google Gemini Nano Banana (`image-generator`) | Project bespoke asset |
| `/images/cuisines/chinese.jpg` | `Chinese` restaurants & noodles/manchurian/fried-rice dishes | [Wikimedia Commons](https://commons.wikimedia.org/w/index.php?curid=41315749) via Openverse | `jeffreyw` | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) |
| `/images/cuisines/desserts.jpg` | `Desserts` restaurants & gulab jamun/halwa/brownie/sweet dishes | [Flickr](https://www.flickr.com/photos/75455383@N00/5266114073) via Openverse | `philozopher` | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) |

Dish thumbnails map deterministically by dish-name keyword first (for example dosa, biryani, noodles, gulab jamun, prawn, chaat, salad) and fall back cleanly to the parent restaurant's cuisine image or `/images/cuisines/north-indian.jpg`.
