const state = {
  catalogProducts: [],
  products: [],
  categories: [],
  activeCategoryId: null,
  cart: [],
};

const CART_STORAGE_KEY = "iyi-sepet-cart-v1";
const categoryIcons = ["🥛", "🥦", "🍞", "🥫", "🍫", "🥣", "🍎", "🍗", "🧺"];
const productIcons = {
  süt: "🥛",
  yoğurt: "🥣",
  peynir: "🧀",
  yumurta: "🥚",
  ekmek: "🍞",
  makarna: "🍝",
  pirinç: "🍚",
  mercimek: "🫘",
  nohut: "🫘",
  yağ: "🫒",
  salça: "🍅",
  çikolata: "🍫",
  gofret: "🍪",
  yulaf: "🥣",
  gevreği: "🥣",
  elma: "🍎",
  muz: "🍌",
  domates: "🍅",
  salatalık: "🥒",
  tavuk: "🍗",
  ton: "🐟",
};

const grid = document.querySelector("#product-grid");
const categoryList = document.querySelector("#category-list");
const emptyState = document.querySelector("#empty-state");
const dialog = document.querySelector("#product-dialog");
const detail = document.querySelector("#product-detail");
let searchController;
let searchTimeoutId;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function formatPrice(price) {
  if (!price) return "Fiyat bilgisi yok";
  return new Intl.NumberFormat("tr-TR", {
    style: "currency",
    currency: price.currency || "TRY",
  }).format(Number(price.amount));
}

function productIcon(product) {
  const name = product.name.toLocaleLowerCase("tr-TR");
  const match = Object.keys(productIcons).find((key) => name.includes(key));
  return match ? productIcons[match] : "🛍️";
}

function categoryName(product) {
  const parent = state.categories.find((category) => category.id === product.category.parent_id);
  return parent?.name || product.category.name;
}

function visibleProducts() {
  if (state.activeCategoryId === null) return state.products;
  return state.products.filter((product) => (
    product.category.parent_id === state.activeCategoryId
    || product.category.id === state.activeCategoryId
  ));
}

function renderCategories() {
  const parents = state.categories.filter((category) => category.parent_id === null);
  const allButton = `
    <button class="category-card ${state.activeCategoryId === null ? "active" : ""}" type="button" data-category-id="">
      <span class="category-name">Hepsi burada</span>
      <span class="category-total">${state.catalogProducts.length} ürün</span>
      <span class="category-emoji" aria-hidden="true">🧺</span>
    </button>`;
  const buttons = parents.map((category, index) => {
    const count = state.catalogProducts.filter((product) => product.category.parent_id === category.id).length;
    return `
      <button class="category-card ${state.activeCategoryId === category.id ? "active" : ""}" type="button" data-category-id="${category.id}">
        <span class="category-name">${escapeHtml(category.name)}</span>
        <span class="category-total">${count} ürün</span>
        <span class="category-emoji" aria-hidden="true">${categoryIcons[index % categoryIcons.length]}</span>
      </button>`;
  }).join("");
  categoryList.innerHTML = `${allButton}${buttons}`;
}

function renderProducts() {
  const products = visibleProducts();
  document.querySelector("#product-count").textContent = `${products.length} ürün`;
  emptyState.hidden = products.length !== 0;
  document.querySelector("#empty-title").textContent = products.length
    ? ""
    : "Aradığın ürünü bulamadık";
  document.querySelector("#empty-description").textContent = products.length
    ? ""
    : "Arama kelimeni veya seçtiğin kategoriyi değiştirebilirsin.";
  grid.hidden = products.length === 0;
  if (!products.length) {
    grid.innerHTML = "";
    return;
  }
  grid.innerHTML = products.map((product) => {
    const inStock = product.stock && product.stock.quantity > 0;
    return `
      <article class="product-card">
        <div class="product-visual">
          <span class="product-badge ${inStock ? "" : "out-of-stock"}">${inStock ? "Taze geldi" : "Tükendi"}</span>
          <span class="product-emoji" role="img" aria-label="${escapeHtml(product.name)}">${productIcon(product)}</span>
        </div>
        <div class="product-info">
          <span class="product-category">${escapeHtml(categoryName(product))}</span>
          <h3 class="product-name">${escapeHtml(product.name)}</h3>
          <span class="product-unit">${escapeHtml(product.unit)}</span>
          <span class="product-stock-note">${inStock ? `Stokta ${product.stock.quantity} adet` : "Stokta yok"}</span>
          <div class="product-bottom">
            <span class="product-price">${escapeHtml(formatPrice(product.price))}</span>
            <div class="product-actions">
              <button class="detail-button" type="button" data-product-sku="${escapeHtml(product.sku)}">İncele</button>
              <button class="add-button" type="button" data-add-to-cart="${escapeHtml(product.sku)}" aria-label="${escapeHtml(product.name)} sepete ekle" ${inStock ? "" : "disabled"}>+</button>
            </div>
          </div>
        </div>
      </article>`;
  }).join("");
}

async function loadCatalog() {
  try {
    const [productsResponse, categoriesResponse] = await Promise.all([
      fetch("/api/v1/products?limit=100"),
      fetch("/api/v1/categories"),
    ]);
    if (!productsResponse.ok || !categoriesResponse.ok) {
      throw new Error("Katalog şu anda yüklenemiyor.");
    }
    state.catalogProducts = await productsResponse.json();
    state.products = state.catalogProducts;
    state.categories = await categoriesResponse.json();
    loadCart();
    renderCategories();
    renderProducts();
    renderCart();
  } catch (error) {
    grid.innerHTML = `<p class="loading-note">${escapeHtml(error.message)} Lütfen biraz sonra yeniden deneyin.</p>`;
    categoryList.innerHTML = `<p class="loading-note">Kategoriler şu anda yüklenemiyor.</p>`;
  }
}

async function openProduct(sku) {
  try {
    const response = await fetch(`/api/v1/products/${encodeURIComponent(sku)}`);
    if (!response.ok) throw new Error("Ürün detayları yüklenemedi.");
    const product = await response.json();
    const tags = [
      ...product.allergens.map((item) => `Alerjen: ${item.name}`),
      ...product.diet_labels.map((item) => item.name),
    ];
    const inStock = product.stock && product.stock.quantity > 0;
    detail.innerHTML = `
      <div class="detail-visual" role="img" aria-label="${escapeHtml(product.name)}">${productIcon(product)}</div>
      <span class="detail-kicker">${escapeHtml(categoryName(product))}</span>
      <h2 class="detail-title" id="dialog-title">${escapeHtml(product.name)}</h2>
      <span class="detail-meta">${escapeHtml(product.brand.name)} · ${escapeHtml(product.unit)}</span>
      <p class="detail-price">${escapeHtml(formatPrice(product.price))} <small>/ ${escapeHtml(product.unit)}</small></p>
      <div class="detail-stock">${inStock ? `${product.stock.quantity} adet stokta` : "Şu anda stokta yok"}</div>
      <div class="detail-tags">${tags.map((tag) => `<span class="detail-tag">${escapeHtml(tag)}</span>`).join("")}</div>
      <button class="primary-button detail-add-button" type="button" data-add-to-cart="${escapeHtml(product.sku)}" ${inStock ? "" : "disabled"}>Sepete ekle <span aria-hidden="true">+</span></button>`;
    dialog.showModal();
  } catch (error) {
    showToast(error.message);
  }
}

async function refreshProducts() {
  searchController?.abort();
  const controller = new AbortController();
  searchController = controller;
  const search = document.querySelector("#product-search").value.trim();
  const endpoint = search ? "/api/v1/products/search" : "/api/v1/products";
  const params = new URLSearchParams({ limit: "100" });
  if (search) params.set("q", search);
  if (state.activeCategoryId !== null) {
    params.set("category_id", String(state.activeCategoryId));
  }
  try {
    const response = await fetch(`${endpoint}?${params}`, { signal: controller.signal });
    if (!response.ok) throw new Error("Arama sonuçları yüklenemedi.");
    const products = await response.json();
    if (controller.signal.aborted) return;
    state.products = products;
    renderProducts();
  } catch (error) {
    if (error.name === "AbortError") return;
    showToast(error.message);
  }
}

function loadCart() {
  let saved;
  try {
    saved = localStorage.getItem(CART_STORAGE_KEY);
  } catch (error) {
    showToast("Tarayıcıdaki sepet bilgisine erişilemedi.");
    return;
  }
  if (!saved) return;

  let parsed;
  try {
    parsed = JSON.parse(saved);
    if (!Array.isArray(parsed)) throw new TypeError("Sepet verisi beklenen biçimde değil.");
  } catch (error) {
    try {
      localStorage.removeItem(CART_STORAGE_KEY);
    } catch (storageError) {
      showToast("Bozuk sepet verisi tarayıcıdan silinemedi.");
      return;
    }
    showToast("Kayıtlı sepet okunamadı; yeni bir sepet açtık.");
    return;
  }

  const restoredItems = new Map();
  let changed = false;
  for (const item of parsed) {
    if (!item || typeof item.sku !== "string" || !Number.isInteger(item.quantity) || item.quantity < 1) {
      changed = true;
      continue;
    }
    const product = cartProduct(item.sku);
    const available = product?.stock?.quantity ?? 0;
    if (available < 1) {
      changed = true;
      continue;
    }
    const quantity = Math.min(item.quantity, available);
    if (quantity !== item.quantity || restoredItems.has(item.sku)) changed = true;
    restoredItems.set(
      item.sku,
      Math.min((restoredItems.get(item.sku) || 0) + quantity, available),
    );
  }
  state.cart = Array.from(restoredItems, ([sku, quantity]) => ({ sku, quantity }));
  if (changed) {
    persistCart();
    showToast("Sepet, güncel stok bilgisine göre düzenlendi.");
  }
}

function persistCart() {
  try {
    localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(state.cart));
  } catch (error) {
    showToast("Sepet bu tarayıcıda saklanamadı.");
  }
}

function cartProduct(sku) {
  return state.catalogProducts.find((product) => product.sku === sku);
}

function renderCart() {
  const itemCount = state.cart.reduce((total, item) => total + item.quantity, 0);
  document.querySelector("#cart-count").textContent = String(itemCount);
  document.querySelector("#cart-trigger").setAttribute("aria-label", `Sepet, ${itemCount} ürün`);
  document.querySelector("#cart-item-count").textContent = itemCount ? `(${itemCount})` : "";
  const total = state.cart.reduce((sum, item) => {
    const product = cartProduct(item.sku);
    return sum + (product?.price ? Number(product.price.amount) * item.quantity : 0);
  }, 0);
  document.querySelector("#cart-total").textContent = new Intl.NumberFormat("tr-TR", {
    style: "currency",
    currency: "TRY",
  }).format(total);

  const cartItems = document.querySelector("#cart-items");
  if (!state.cart.length) {
    cartItems.innerHTML = `<div class="cart-empty"><span aria-hidden="true">🧺</span><p>Sepetin henüz boş.</p><small>İyi gelen bir şeyler ekleyelim.</small></div>`;
    return;
  }
  cartItems.innerHTML = state.cart.map((item) => {
    const product = cartProduct(item.sku);
    if (!product) return "";
    return `
      <article class="cart-line">
        <span class="cart-line-icon" aria-hidden="true">${productIcon(product)}</span>
        <div class="cart-line-info">
          <strong>${escapeHtml(product.name)}</strong>
          <small>${escapeHtml(formatPrice(product.price))} · ${escapeHtml(product.unit)}</small>
          <div class="quantity-control">
            <button type="button" data-cart-action="decrease" data-sku="${escapeHtml(item.sku)}" aria-label="Miktarı azalt">−</button>
            <span>${item.quantity}</span>
            <button type="button" data-cart-action="increase" data-sku="${escapeHtml(item.sku)}" aria-label="Miktarı artır">+</button>
          </div>
        </div>
        <button class="remove-item" type="button" data-cart-action="remove" data-sku="${escapeHtml(item.sku)}" aria-label="${escapeHtml(product.name)} ürününü sil">×</button>
      </article>`;
  }).join("");
}

function addToCart(sku) {
  const product = cartProduct(sku);
  if (!product?.stock || product.stock.quantity < 1) {
    showToast("Bu ürün şu anda stokta yok.");
    return;
  }
  const item = state.cart.find((entry) => entry.sku === sku);
  if (item) {
    if (item.quantity >= product.stock.quantity) {
      showToast("Stoktaki ürün adedine ulaştın.");
      return;
    }
    item.quantity += 1;
  } else {
    state.cart.push({ sku, quantity: 1 });
  }
  persistCart();
  renderCart();
  showToast(`${product.name} sepete eklendi.`);
}

function updateCartItem(sku, action) {
  const item = state.cart.find((entry) => entry.sku === sku);
  if (!item) return;
  if (action === "remove") {
    state.cart = state.cart.filter((entry) => entry.sku !== sku);
  } else if (action === "decrease") {
    item.quantity -= 1;
    if (item.quantity < 1) state.cart = state.cart.filter((entry) => entry.sku !== sku);
  } else if (action === "increase") {
    const product = cartProduct(sku);
    if (product?.stock && item.quantity < product.stock.quantity) {
      item.quantity += 1;
    } else {
      showToast("Stoktaki ürün adedine ulaştın.");
    }
  }
  persistCart();
  renderCart();
}

let toastTimeout;
function showToast(message) {
  const toast = document.querySelector("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  window.clearTimeout(toastTimeout);
  toastTimeout = window.setTimeout(() => toast.classList.remove("visible"), 2400);
}

categoryList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-category-id]");
  if (!button) return;
  state.activeCategoryId = button.dataset.categoryId ? Number(button.dataset.categoryId) : null;
  renderCategories();
  refreshProducts();
  document.querySelector("#urunler").scrollIntoView({ behavior: "smooth", block: "start" });
});

grid.addEventListener("click", (event) => {
  const addButton = event.target.closest("[data-add-to-cart]");
  if (addButton) {
    addToCart(addButton.dataset.addToCart);
    return;
  }
  const button = event.target.closest("[data-product-sku]");
  if (button) openProduct(button.dataset.productSku);
});

detail.addEventListener("click", (event) => {
  const button = event.target.closest("[data-add-to-cart]");
  if (button) addToCart(button.dataset.addToCart);
});

document.querySelector("#cart-items").addEventListener("click", (event) => {
  const button = event.target.closest("[data-cart-action]");
  if (button) updateCartItem(button.dataset.sku, button.dataset.cartAction);
});

document.querySelector("#product-search").addEventListener("input", () => {
  window.clearTimeout(searchTimeoutId);
  searchTimeoutId = window.setTimeout(refreshProducts, 250);
});

document.querySelector("#dialog-close").addEventListener("click", () => dialog.close());
dialog.addEventListener("click", (event) => {
  if (event.target === dialog) dialog.close();
});
const cartDialog = document.querySelector("#cart-dialog");
document.querySelector("#cart-trigger").addEventListener("click", () => {
  cartDialog.showModal();
});
document.querySelector("#cart-close").addEventListener("click", () => cartDialog.close());
cartDialog.addEventListener("click", (event) => {
  if (event.target === cartDialog) cartDialog.close();
});
document.querySelector("#sort-button").addEventListener("click", () => {
  showToast("Sıralama seçenekleri yakında burada.");
});

loadCatalog();
