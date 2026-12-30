# importerr.com: business model, pricing mechanics and catalogue sample (researched 2026-12-21)

Method note: importerr.com is a JavaScript app. Pages were read in the built-in browser. Catalogue data came from the site's own public read-only JSON endpoints, which its search and collection pages call: `api.importerr.com/api/admin/search-products/combined-search?keyword=...` and `api.importerr.com/api/admin/featuredCategory/<id>`. Bulk tier prices were read from rendered product pages. No login, cart or form was used. Product URLs take the form `https://www.importerr.com/product/<offerId>/<skuId>/x`. The site redirects that form to the full slug URL, which was checked on several items. Prices are as displayed on 2026-12-21 and change with the yuan rate and supplier prices.

## 1. Business model, and what the ₹ price includes

### Takeaway
Importerr (Boundless Trends Pvt Ltd) resells 1688/Alibaba (Chinese domestic wholesale) listings to Indian buyers. Its ₹ price is an all-in landed, door-delivered price by air, not an ex-factory price. That price includes a 15% importerr markup, freight, a flat 22% customs duty, 18% GST and an 8% platform fee. Single-piece prices are inflated by fixed per-order charges, so the per-unit price falls sharply at 10–100+ units. Orders are non-returnable. The policy pages say delivery takes 15–60 days. Product pages show about 2 weeks by air.

### Cited Findings
- The homepage claims "No MOQ … Order as low as 1 piece", "No Middlemen", "No Hidden Costs: All-inclusive transparent pricing" and "Quality Checked before shipping to India". It also claims 45,000+ businesses, 160M+ products, 6 lakh+ suppliers and 7000+ SMEs registered (marketing claims, not verified). — [importerr home](https://www.importerr.com/)
- Product cards carry the note "Above prices are for reference only". — [importerr home](https://www.importerr.com/)
- The How-it-works page says Importerr "takes care of customs, shipping, and clearance". Goods go to the buyer's warehouse or straight to end customers in dropship style. The page also mentions sync to Shopify and Amazon. — [How Importerr Works](https://www.importerr.com/how-importerr-works)
- The shipping policy calls Importerr a "facilitator (not as a logistics provider or seller)". It says delivery "may require a delivery period ranging between 15 to 60 days". It says customs duty and GST "(if not included in Importerr's invoice)" must be paid by the buyer, and that the buyer may need to provide PAN, Aadhaar, KYC or IEC. It also says the buyer is responsible for ensuring goods are legal to import. — [Shipping Policy](https://www.importerr.com/shipping-policy)
- The return policy treats all orders as "custom procurement orders" that are final and non-cancellable once paid. There are no returns, replacements or exchanges. Importerr "is not responsible for product quality, defects". There is no refund if customs seizes goods or on IP or brand infringement. Refunds are given only if the supplier refuses, the import is legally impossible, or importerr cancels. — [Return & Refund Policy](https://www.importerr.com/return-refund-policy)
- Product pages show estimated delivery by air. Example: "Get it between 4 Jan 2027 – 7 Jan 2027 By Air", seen on 21 Dec 2026, which is about 14–17 days. — [EC800N product page](https://www.importerr.com/product/833191399111/5582633577687/move-away-ec800n-internet-of-things-ec800ncnla-n05-snnsa-netcom-cat1-small-size)
- Upsell: a "Business Launch Package" costs ₹9,999 (MRP shown ₹19,999). It includes Shopify setup, Amazon setup help, 20 AI credits and "₹9,999 IM Cash" wallet credit. — [Business Launch Package](https://www.importerr.com/business-launch-package)
- **Price breakdown exposed in the site's search API.** For a Quectel 4G module listed at ¥39, the fields were AP_RMB 39, AP_INR 643.5, MP 96.5, CP 740.0, LS 82.5, CD 180.96, IF 8.8, LMD 70, LC 1073.49, PF 85.88, GST_PR 180.63, GST_FR 14.18, GST_PF 15.46, FBP ₹1,379 at a chargeable weight of 0.011 kg. A Bluetooth earphone at ¥28.65 showed AP_INR 472.73, CD 137.75, IF 88 at 0.11 kg, LMD 70, PF 66.71 and FBP ₹1,174. A ¥0.06 hair clip showed AP_INR 0.99, LS 82.5, CD 18.4, LMD 70 and FBP ₹221. — [importerr search API, keyword 4g module](https://api.importerr.com/api/admin/search-products/combined-search?keyword=4g+module&page=1&pageSize=10&forceAlibaba=false&sortBy=recommended); [keyword wireless earbuds](https://api.importerr.com/api/admin/search-products/combined-search?keyword=wireless+earbuds&page=1&pageSize=10&forceAlibaba=false&sortBy=recommended)
- Bulk tiers on product pages show a much lower per-unit price at volume. The same hair clip is ₹5/pc at 100+ and ₹3–4/pc at 1k+. The EC800N is ₹838 at 2+, ₹717 at 20+ and ₹704 at 500+. — [hair clip page](https://www.importerr.com/product/985517373495/6139828481263/x); [EC800N page](https://www.importerr.com/product/833191399111/5582633577687/move-away-ec800n-internet-of-things-ec800ncnla-n05-snnsa-netcom-cat1-small-size)
- The help centre lists FAQs, including "Are there hidden charges?", "Can I import small quantities?" and "What payment methods are accepted?". The answers did not render in the browser. — [Help Center](https://www.importerr.com/help-center)
- Listings carry 1688 seller scores (tradeMedalLevel, logistics score, dispute score, repeat-purchase %) and a `monthSoldOut` figure. The monthly sales figure appears to be the Chinese supplier's 1688 sales, not importerr sales. — search API (above)

### Inferences
- **Decoded pricing formula** (my reconstruction, which matches the 4G-module breakdown to the rupee):
  - FX = ₹16.5 per ¥1.
  - MP = 15% markup on the supplier price.
  - LS = ₹82.5 (¥5) fixed China-side logistics per order.
  - CD = 22% of (product + LS). This is a flat rate whatever the HS code. Real Indian duty varies by product, so actual clearance may differ. **Assumption to verify**: whether importerr absorbs that difference.
  - IF = international air freight at ₹800 per chargeable kg.
  - LMD = ₹70 fixed last-mile charge.
  - PF = 8% platform fee on landed cost.
  - GST = 18% on product+duty, on freight and on the fee.
  - FBP = the total, rounded up.
- Rule of thumb for bulk per-unit landed cost (inference): about **1.8 × (¥ price × 16.5) + about ₹950 per kg** of chargeable weight. This checks against the tiers seen: ESP32-C6 ¥15.2 → ₹450 at 500+, smart plug ¥13.9 at 0.066 kg → ₹484, thermos ¥9.9 at 0.55 kg → ₹946, backpack ¥8.5 at 0.5 kg → ₹841.
- The pricing therefore **heavily penalises weight**. Light, high-value-density items (cosmetics, hair accessories, small electronics, jewellery, phone cases, IoT modules) land at about 2× the China price. Bulky or heavy items (bags, bottles, shoes, storage, yoga mats, kitchen tools) land at 5–8× and are poor candidates through importerr. They are better bought by sea or LCL via an agent (assumption).
- The single-piece "FBP" shown on search cards includes ₹152 of fixed per-order charges plus GST. Search-card prices therefore greatly overstate unit cost for cheap items. Always read the tiered price on the product page.
- Since GST is charged on the invoice, a GST-registered buyer may be able to claim input tax credit. **Unverified**: the site did not say whether the invoice is in the buyer's name as importer or a B2B tax invoice.
- Some API prices are clearly broken. Examples: an "ESP32-S3 module" at ¥1 → ₹58,669, a ¥3.5 earphone → ₹6,025 at 5.28 kg, and a ¥30 Lenovo earbud → ₹96,972. Weight data from 1688 is sometimes wrong, so check every product page before ordering.

### Gaps
- The FAQ answers (payment methods, hidden charges, small quantities) did not render. The accordion did not expand.
- No explicit statement was found on whether importerr is importer-of-record, whether GST invoices allow ITC, or whether sea freight is offered. Every product page showed "By Air".
- The "Quality Checked" claim conflicts with the refund policy, which disclaims quality and defects. The scope of the QC was not found.

## 2. Categories, and what importerr features as trending

### Takeaway
The top nav features trend collections: TikTok Trends, AliExpress Trends, Alibaba Trends, Temu Trends, Canton Fair Finds and Baby & Maternity. These are dominated by cheap, light, novelty and household-gadget items (¥0.25–¥15). The homepage's "Categories We Support" are Fashion Jewelry, Bags & Travel, Apparel, Mobile Accessories, Home & Kitchen, Car Accessories, Beauty & Grooming and Pet Products.

### Cited Findings
- Featured collections returned by the site's featuredCategory API: new-arrival, high-profit, blow-out-sale, trending-world-wide, daily-specials, must-buy-store, exclusively-handpicked, home-products, lightning-deals, unbeatable-deals, jewellery, mobile-accessories, beauty-grooming-tools, pet-supplies, kitchen-appliances, travel-accessories, shapewear, health-wellness, automotive, watches, sunglasses, men-bracelet, home-decor, construction-material, trending-worldwide (TikTok Trends), aliexpress-trends, alibaba-trends, temu-trends, canton-fair-finds and baby-maternity. The "high-profit" and "daily-specials" collections returned 0 products. — [featuredCategory API](https://api.importerr.com/api/admin/featuredCategory?lightweight=1)
- TikTok Trends items, single-piece FBP: folding outdoor bowl ¥0.8 → ₹297; magic sponge cup brush ¥0.85 → ₹265; Z-shaped hair comb ¥0.13 → ₹421; baby nasal cleaner ¥12 → ₹599; bed-sheet fixing clips ¥1.6 → ₹529; magnetic CPL phone lens filter ¥11 → ₹543; silicone eyeliner brush ¥7.2 → ₹474; 1-to-6 car charger ¥14.86 → ₹722; visual ear-cleaning endoscope ¥21 → ₹887; Type-C phone mic ¥13.2 → ₹821. — [TikTok Trends](https://www.importerr.com/fc/trending-worldwide)
- Temu Trends items: wasp catcher ¥0.3 → ₹297; balloon knotter ¥0.25 → ₹241; 3D-printed fidget spinner ¥5 → ₹387; Stanley straw cover ¥1.1 → ₹260; 140W smart charge cut-off charger ¥13.5 → ₹674 (149 sold/month); dumpling mould ¥11.88 → ₹874. — [Temu Trends](https://www.importerr.com/fc/temu-trends)
- AliExpress Trends items: laundry bag set ¥1.08 → ₹268; 5 ml refillable perfume atomiser ¥0.75 → ₹251; magnetic curtain buckle ¥1.15 → ₹318; baby bath thermometer ¥7.88 → ₹539; vacuum compression bag pump ¥6.9 → ₹572. — [AliExpress Trends](https://www.importerr.com/fc/aliexpress-trends)
- Alibaba Trends items: car tint film cutter ¥1.95 → ₹291; anti-snoring mouth guard ¥6 → ₹433; car wiring-harness pry tool ¥5.8 → ₹477 (494 sold/month); Q7 action camera ¥89 → ₹3,120. — [Alibaba Trends](https://www.importerr.com/fc/alibaba-trends)
- Canton Fair Finds lean towards higher-ticket items: 3-in-1 magnetic wireless charger ¥68 → ₹2,479; EMS foot massager ¥136 → ₹4,651; AI owl 1080p camera ¥85 → ₹3,540; USB desktop air purifier ¥20 → ₹1,367; nail-printer machine ¥6,980 → ₹2,13,882. — [Canton Fair Finds](https://www.importerr.com/fc/canton-fair-finds)
- Site search handles Indian-specific terms poorly. "rakhi" returned Pokémon bracelets, "holi" returned Stranger Things costumes, "led diya" returned card holders and wristbands, and "kurti" returned Western dresses and an elf costume. — search API queries on 2026-12-21

### Inferences
- The "trending" collections are copied from global Western marketplace trends (TikTok Shop, Temu, AliExpress), not from Indian demand. Indian festive and ethnic goods (rakhi, diyas, kurtis, sarees) are thin or not indexed. The catalogue mirrors 1688, so a sharper Chinese-language or exact-model search may find more (assumption).

### Gaps
- No importerr-specific sales or popularity data for Indian buyers was found. The "sold/month" figures are the 1688 supplier's domestic China sales.

## 3. Concrete product examples (52 items)

Column key:
- **China ¥**: the supplier price for the variant used in the importerr price breakdown.
- **1-pc / low tier**: the first tier shown on the product page, all-in landed price by air.
- **Bulk tier**: the price at the highest tier shown, usually 500+.
- **Sold/mo**: the 1688 supplier's monthly sales.

Tier prices were read from the product page for the first variant shown. All are ₹ per unit including GST, duty and freight.

### Cited Findings (each row's source is its URL)

**Electronics, gadgets and IoT**
| Item | China ¥ | MOQ | Low tier | Bulk tier | Sold/mo | URL |
|---|---|---|---|---|---|---|
| Quectel EC800N Cat-1 4G module | 23.8 | 2 | ₹838 (2+) | ₹704 (500+) | – | https://www.importerr.com/product/833191399111/5582633577687/x |
| Quectel EC200U-CN 4G module (EC200UCNAA-N05-SGNSA), GNSS+BT | 53.5 | 1 | card ₹1,807 | not read | – | https://www.importerr.com/product/833780016307/5582604361011/x |
| Quectel EC200U-EU Cat-1 module | 50 | 2 | card ₹1,694 | not read | – | https://www.importerr.com/product/1038983045853/6221597446322/x |
| EC200S/EC200U Cat-1 module (other seller) | 25 | 2 | card ₹1,288 | not read | – | https://www.importerr.com/product/1061938219785/6110302477650/x |
| ESP32-C6 SuperMini dev board | 15.2 | 1 | ₹641 (1+) | ₹450 (500+) | 264 | https://www.importerr.com/product/845674346812/5625570340224/x |
| ESP32-CAM WiFi/BT board | 35 | 1 | card ₹1,251 | – | 50 | https://www.importerr.com/product/728877506169/5222655406809/x |
| TTP223 touch-sensor module | 0.67 | 1 | card ₹241 | – | 694 | https://www.importerr.com/product/620234067446/5834760203841/x |
| WiFi smart plug (US std, Alexa) | 13.9 | 1 | ₹695 (1+) | ₹484 (500+) | 5,573 | https://www.importerr.com/product/1059490855287/6115246369041/x |
| Zigbee smart bulb (Alexa/Google) | 18.3 | 3 | card ₹877 | – | 2,192 | https://www.importerr.com/product/746507722304/5145734732434/x |
| GPS locator tag (Google/Apple Find My) | 14 | 1 | ₹647 (1+) | ₹432 (500+) | 94 | https://www.importerr.com/product/1052453085518/6252173651503/x |
| T2Pro Bluetooth-calling smartwatch | 27.6 | 1 | ₹1,166 (1+) | ₹984 (500+) | 1,020 | https://www.importerr.com/product/1038016742395/6306179974750/x |
| Clip-on Bluetooth earphones | 28.65 | 1 | ₹1,002 (2+) | ₹966 (500+) | 26 | https://www.importerr.com/product/1065374587625/6279608818612/x |
| Transparent TWS earbuds | 9.9 | 1 | ₹745 (1+) | ₹664 (500+) | 3 | https://www.importerr.com/product/1000667263522/5989659548727/x |
| 20000 mAh power bank with cable | 15 | 1 | ₹787 (2+) | ₹744 (500+) | 3,381 | https://www.importerr.com/product/698865245905/6221420714637/x |
| 20000 mAh 3C mini power bank 120W | 29 | 1 | ₹1,391 (2+) | ₹1,363 (500+) | 8,505 | https://www.importerr.com/product/1090204419546/6312063103289/x |
| 140W smart auto-cut-off charger | 13.5 | 1 | ₹701 (1+) | ₹463 (500+) | 149 | https://www.importerr.com/product/1045178567351/6102306080626/x |
| 3-in-1 magnetic wireless charger | 68 | 1 | ₹2,482 (1+) | ₹2,309 (500+) | – | https://www.importerr.com/product/1053371690395/6103097324972/x |
| USB desktop mini air purifier | 20 | 1 | ₹1,322 (1+) | ₹1,234 (500+) | – | https://www.importerr.com/product/951905171732/6037748446922/x |
| X688 mini handheld USB fan | 5.7 | 1 | ₹335 (2+) | ₹272 (500+) | 1,988 | https://www.importerr.com/product/1044292431541/6069130324069/x |
| 220V COB LED strip (per metre) | 2.77 | 5 m | ₹260 (5+) | ₹210 (500+) | 2,500 | https://www.importerr.com/product/40853188765/6285418298371/x |
| LED mood-light bulb | 5.5 | 1 | ₹279 (2+) | ₹207 (500+) | 2,237 | https://www.importerr.com/product/692669355403/6116334269011/x |
| Kitchen countdown timer | 2.1 | 1 | ₹228 (2+) | ₹163 (500+) | 2,201 | https://www.importerr.com/product/1072719326708/6135386648471/x |

**Phone and car accessories**
| Item | China ¥ | MOQ | Low tier | Bulk tier | Sold/mo | URL |
|---|---|---|---|---|---|---|
| iPhone 17/18 Pro Max liquid-silicone case | 6.5 | 1 | ₹448 (1+) | ₹232 (500+) | 1,126 | https://www.importerr.com/product/975608020164/6289251539212/x |
| Car air-vent gravity phone holder | 3.5 | 1 | ₹370 (2+) | ₹284 (500+) | 1,255 | https://www.importerr.com/product/655456974794/4855327849380/x |
| Sun-visor car phone holder | 8 | 2 | ₹708 (2+) | ₹611 (500+) | 9,021 | https://www.importerr.com/product/870387543306/5703070513481/x |
| Car 1-to-6 fast-charging adapter | 14.86 | 1 | ₹595 (1+) | ₹511 (500+) | – | https://www.importerr.com/product/970967792704/5918227244963/x |
| Printed car headrest cover | 3.45 | 1 | ₹221 (2+) | ₹140 (500+) | 3,931 | https://www.importerr.com/product/1076909554291/6129717873670/x |
| Car wiring-harness pry/clip tool | 5.8 | 1 | ₹338 (2+) | ₹273 (500+) | 494 | https://www.importerr.com/product/974940019612/6094957854224/x |

**Apparel, fabric and footwear**
| Item | China ¥ | MOQ | Low tier | Bulk tier | Sold/mo | URL |
|---|---|---|---|---|---|---|
| Women's ribbed short-sleeve T-shirt | 7.9 | 1 | ₹486 (2+) | ₹398 (500+) | 29 | https://www.importerr.com/product/940737251526/5839621780709/x |
| Street zip hoodie | 26.5 | 1 | ₹1,601 (1+) | ₹1,388 (500+) | 651 | https://www.importerr.com/product/1053632767325/6260069926079/x |
| Pleated strap dress | 6.98 | 5 | ₹622 (5+) | ₹582 (500+) | 89 | https://www.importerr.com/product/886662890153/5939214042331/x |
| Black cotton cloth (per metre) | 5.6 | 1 | ₹581 (1+) | ₹415 (500+) | 529 | https://www.importerr.com/product/997851939656/5984070493780/x |
| Cotton herringbone twill (per unit "code") | 9.7 | 2 | ₹332 (2+) | ₹288 (500+) | 407 | https://www.importerr.com/product/617492254890/5017521270164/x |
| Stretch denim fabric | 13 | 1 | card ₹1,100 | – | 2,987 | https://www.importerr.com/product/748668423426/5333701823459/x |
| 3 cm milk-silk lace trim | 0.38 | 1 | card ₹235 | – | 21,826 | https://www.importerr.com/product/1048959169755/6100044452082/x |
| Women's two-strap running shoes (pair) | 11.8 | 1 | ₹979 (2+) | ₹928 (500+) | 604 | https://www.importerr.com/product/1026088228699/6265302267563/x |
| Home/salon sandals (pair) | 2.9 | 1 | ₹476 (1+) | ₹353 (500+) | 328 | https://www.importerr.com/product/982375707764/5945082141554/x |

**Bags, accessories and jewellery-adjacent**
| Item | China ¥ | MOQ | Low tier | Bulk tier | Sold/mo | URL |
|---|---|---|---|---|---|---|
| Men's large travel/charging backpack | 8.5 | 1 | ₹914 (2+) | ₹841 (500+) | 65,384 | https://www.importerr.com/product/755699211804/6147522956015/x |
| Women's Korean commuter backpack | 5.2 | 1 | ₹491 (1+) | ₹315 (500+) | 711 | https://www.importerr.com/product/1002420333861/6156875847925/x |
| Baguette underarm bag | 9 | 1 | ₹626 (1+) | ₹472 (500+) | 527 | https://www.importerr.com/product/998857550682/5984875593742/x |
| Women's short wallet | 4.2 | 3 | card ₹430 | – | 7,591 | https://www.importerr.com/product/651077261463/4721912317888/x |
| Polarized night-vision sunglasses | 5.96 | 1 | ₹291 (2+) | ₹218 (500+) | 257 | https://www.importerr.com/product/965608988819/6072000723887/x |
| Steel student watch | 23 | 1 | ₹891 (2+) | ₹732 (500+) | 101 | https://www.importerr.com/product/735581896004/5082889204219/x |

**Beauty and personal care**
| Item | China ¥ | MOQ | Low tier | Bulk tier | Sold/mo | URL |
|---|---|---|---|---|---|---|
| Brazilian lip oil / lip gloss | 3.3 | 1 | ₹291 (1+) | ₹125 (500+) | 4,484 | https://www.importerr.com/product/1063633436410/6277705223378/x |
| Tao Yao makeup brush set | 7.8 | 1 | ₹496 (1+) | ₹357 (500+) | 5,706 | https://www.importerr.com/product/1012061564585/6016484957015/x |
| Silicone no-skip eyeliner brush | 7.2 | 1 | ₹500 (1+) | ₹261 (500+) | – | https://www.importerr.com/product/733380689164/5592865404815/x |
| Emoji-cat duckbill hair clip | 0.59 | 2 | ₹105 (2+) | ₹23 (500+) | 15,452 | https://www.importerr.com/product/1024887907118/6036156252549/x |
| Y2K star BB hair clip | 0.06 | 100 | ₹5 (100+) | ₹3–4 (1k+) | 285,011 | https://www.importerr.com/product/985517373495/6139828481263/x |
| Hair straightener/curler 2-in-1 | 11 | 1 | card ₹808 | – | 2,589 | https://www.importerr.com/product/1046779005995/6071669129142/x |
| Rechargeable electric toothbrush | 4.5 | 1 | card ₹683 | – | 1,122 | https://www.importerr.com/product/1080068529239/6144413868890/x |

**Toys, home, kitchen, pet, festive**
| Item | China ¥ | MOQ | Low tier | Bulk tier | Sold/mo | URL |
|---|---|---|---|---|---|---|
| 26-key mini keyboard fidget keychain | 0.8 | 2 | ₹159 (2+) | ₹68 (500+) | 34,298 | https://www.importerr.com/product/1080409169727/6132953129485/x |
| DIY squishy ball kit | 0.63 | 2 | ₹205 (2+) | ₹79 (500+) | 61,661 | https://www.importerr.com/product/1048774160028/6073957868012/x |
| Golden-retriever plush (boxed) | 16.5 | 1 | ₹956 (2+) | ₹843 (500+) | 61,196 | https://www.importerr.com/product/1096246309596/6316778322720/x |
| Baby sensory plush ball | 7.02 | 1 | ₹437 (2+) | ₹370 (500+) | 1,600 | https://www.importerr.com/product/1090834583474/6322041326522/x |
| Roly-poly feather cat toy | 1.7 | 1 | ₹446 (2+) | ₹381 (500+) | 16,937 | https://www.importerr.com/product/1051974377202/6084664505190/x |
| 316 steel pocket thermos | 9.9 | 1 | ₹1,025 (2+) | ₹946 (500+) | 4,265 | https://www.importerr.com/product/963771904701/5898248132992/x |
| Houndstooth wardrobe storage box | 1.5 | 1 | ₹373 (1+) | ₹260 (500+) | 1,980 | https://www.importerr.com/product/1089086212170/6142850477948/x |
| Magic sponge cup/bottle brush | 0.85 | 1 | ₹265 (1+) | ₹49 (500+) | – | https://www.importerr.com/product/1039079606035/6057974592197/x |
| Bed-sheet anti-slip clips (set) | 1.4 | 1 | ₹277 (1+) | ₹194 (500+) | – | https://www.importerr.com/product/989495998293/5958054925678/x |
| Christmas hat, non-woven | 0.38 | 2 | ₹128 (2+) | ₹49 (500+) | 45,176 | https://www.importerr.com/product/849835910652/5809442387689/x |
| Felt reindeer Christmas pendant | 1.15 | 1 | ₹288 (1+) | ₹47 (500+) | 18,807 | https://www.importerr.com/product/621528341431/4821174129117/x |
| Artificial mini hyacinth flower string | 0.32 | 2 | ₹117 (2+) | ₹22 (500+) | 4,661 | https://www.importerr.com/product/1065424339649/6296222186118/x |

### Inferences
- **Landed multiple, bulk tier ÷ (¥ × 16.5)**. This is a measure of how much of the price is logistics and tax:
  - **About 1.8–2.3×** for light items: ESP32-C6 1.8×, smart plug 2.1×, GPS tag 1.9×, lip oil 2.3×, phone case 2.2×, eyeliner brush 2.2×, 140W charger 2.1×.
  - **About 3–4×** for mid-weight items: T-shirt 3.1×, hoodie 3.2×, car vent holder 4.9×.
  - **About 5–8×** for bulky items: thermos 5.8×, men's backpack 6.0×, sandals 7.4×, cat toy (0.3 kg chargeable) 13.6×.
  - The best fit for importerr's air-landed model is light, compact goods.
- **Items that look cheap against typical Indian retail.** This is my assumption from general knowledge of Amazon.in, Meesho and Flipkart price bands, not checked in this session. The report writer should check against other researchers' Indian retail data.
  - Lip oil at ₹125 landed (Indian online retail typically ₹299–599).
  - Makeup brush set at ₹357 (typical ₹499–999).
  - Find-My GPS tag at ₹432 (typical ₹999–1,999 for Find-My-compatible tags).
  - ESP32-C6 SuperMini at ₹450 (Indian electronics shops often list about ₹400–700, so the margin is thin).
  - Hair clips at ₹3–23 (Meesho sells sets at ₹99–199).
  - Christmas hat and felt ornaments at about ₹47–49 (seasonal retail typically ₹99–199).
  - Fidget keychain at ₹68 (typical ₹199–299).
  - Phone cases at ₹232 (typical ₹299–799, but Indian wholesale for silicone cases is very competitive).
  - Smartwatch, power banks, earbuds and thermos land at ₹700–1,400 each, close to or above Indian street and online prices for similar no-brand goods. They look **unattractive** via importerr.
- **EC800N and EC200U.** The EC800N lands at about ₹704–717 at 20+ units. The EC200U-CN card price is ₹1,807 for a single piece, with an EC200S/U alternative at ₹1,288. These are close to Indian distributor pricing (the user cited ₹700 for EC800N and ₹2,700 for EC200U-CN on IndiaMART). The margin is thin for EC800N and better for EC200U, if the listing is genuine Quectel. Several titles say "Move away" (a mistranslation of 移远, Quectel), which suggests grey-market or distributor stock. **Assumption**: authenticity is unverified.
- Power banks, chargers, smartwatches and smart plugs may need BIS CRS registration for legal sale in India, and wireless devices may need WPC/ETA approval. **Assumption from general regulatory knowledge, not from importerr.** Importerr's policy puts all compliance risk on the buyer, so these categories carry seizure risk with no refund.

### Gaps
- Bulk tiers for EC200U, denim, lace, wallet, toothbrush and straightener were not read. Their card prices are single-piece landed prices.
- Indian retail prices were not collected in this task, so the "cheap vs India" view above is an unverified assumption.
- It is unknown whether importerr offers sea freight or consolidated-shipment pricing for larger orders. A "Request Quotation" button exists on every product for bulk deals.
