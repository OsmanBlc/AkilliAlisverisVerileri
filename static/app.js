const state = {
  catalogProducts: [],
  products: [],
  categories: [],
  activeCategoryId: null,
  cart: [],
  widgetBusy: false,
  checkoutBusy: false,
  checkoutReceipt: null,
  sortMode: "featured",
};

const CART_STORAGE_KEY = "iyi-sepet-cart-v1";
const CHECKOUT_STORAGE_KEY = "iyi-sepet-checkout-v1";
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
const widget = document.querySelector("#recommendation-widget");
const widgetMessages = document.querySelector("#widget-messages");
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
  const products = state.activeCategoryId === null
    ? [...state.products]
    : state.products.filter((product) => (
      product.category.parent_id === state.activeCategoryId
      || product.category.id === state.activeCategoryId
    ));
  if (state.sortMode === "name") {
    products.sort((left, right) => left.name.localeCompare(right.name, "tr"));
  } else if (state.sortMode === "price-asc") {
    products.sort((left, right) => Number(left.price?.amount || Infinity) - Number(right.price?.amount || Infinity));
  } else if (state.sortMode === "price-desc") {
    products.sort((left, right) => Number(right.price?.amount || 0) - Number(left.price?.amount || 0));
  }
  return products;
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
  renderCheckoutReceipt();
  const confirmButton = document.querySelector("#cart-confirm");
  confirmButton.disabled = !state.cart.length || state.checkoutBusy;
  confirmButton.textContent = state.checkoutBusy ? "Sepet gönderiliyor…" : "Sepeti onayla";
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
  if (state.checkoutBusy) {
    showToast("Sepet onaylanırken değişiklik yapılamaz.");
    return;
  }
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
  state.checkoutReceipt = null;
  document.querySelector("#cart-receipt").hidden = true;
  setCartStatus("");
  setCheckoutRetryVisible(false);
  persistCart();
  renderCart();
  showToast(`${product.name} sepete eklendi.`);
}

function updateCartItem(sku, action) {
  if (state.checkoutBusy) {
    showToast("Sepet onaylanırken değişiklik yapılamaz.");
    return;
  }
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
  state.checkoutReceipt = null;
  document.querySelector("#cart-receipt").hidden = true;
  setCartStatus("");
  setCheckoutRetryVisible(false);
  persistCart();
  renderCart();
}

function renderCheckoutReceipt() {
  const receipt = document.querySelector("#cart-receipt");
  const confirmation = state.checkoutReceipt;
  receipt.hidden = !confirmation;
  if (!confirmation) {
    receipt.replaceChildren();
    return;
  }
  receipt.innerHTML = `
    <h3>Sepet onaylandı</h3>
    <p class="receipt-id">Onay numarası: ${escapeHtml(confirmation.id)}</p>
    <ul>${confirmation.items.map((item) => `
      <li><span>${escapeHtml(item.name)} × ${item.quantity}</span>
      <strong>${escapeHtml(formatPrice({ amount: item.subtotal, currency: "TRY" }))}</strong></li>
    `).join("")}</ul>
    <div class="receipt-total"><span>Onaylanan toplam</span>
    <strong>${escapeHtml(formatPrice({ amount: confirmation.total, currency: "TRY" }))}</strong></div>`;
}

function checkoutFingerprint() {
  return JSON.stringify(state.cart.map((item) => {
    const product = cartProduct(item.sku);
    return {
      sku: item.sku,
      quantity: item.quantity,
      expected_unit_price: product?.price?.amount ?? null,
    };
  }).sort((left, right) => left.sku.localeCompare(right.sku)));
}

function createCheckoutId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  const bytes = window.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function getCheckoutId(fingerprint) {
  const saved = localStorage.getItem(CHECKOUT_STORAGE_KEY);
  if (saved) {
    try {
      const checkout = JSON.parse(saved);
      if (checkout.fingerprint === fingerprint && checkout.id) return checkout.id;
    } catch (error) {
      showToast("Önceki onay anahtarı okunamadı; yeni bir anahtar oluşturulacak.");
    }
  }
  const id = createCheckoutId();
  localStorage.setItem(CHECKOUT_STORAGE_KEY, JSON.stringify({ id, fingerprint }));
  return id;
}

function setCartStatus(message, kind = "") {
  const status = document.querySelector("#cart-status");
  status.textContent = message;
  status.className = `cart-status ${kind}`.trim();
}

function setCheckoutRetryVisible(visible) {
  document.querySelector("#cart-retry").hidden = !visible;
}

function checkoutErrorMessage(detail) {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  return detail ? JSON.stringify(detail) : "Sepet onaylanamadı.";
}

function describeCheckoutConflict(detail) {
  if (!detail || typeof detail !== "object") {
    return { message: checkoutErrorMessage(detail), retry: false };
  }

  const priceChanges = detail.price_changes
    || (detail.sku && detail.current_price !== undefined ? [detail] : []);
  if (priceChanges.length) {
    const messages = priceChanges.map((change) => {
      const product = cartProduct(change.sku);
      if (product?.price) product.price.amount = change.current_price;
      const name = product?.name || change.sku;
      return `${name}: ${formatPrice({ amount: change.current_price, currency: product?.price?.currency || "TRY" })}`;
    });
    return {
      message: `Fiyat değişti. Güncel fiyat: ${messages.join(", ")}. Sepet toplamını kontrol edip tekrar deneyin.`,
      retry: true,
    };
  }

  if (detail.sku && Number.isInteger(detail.available)) {
    const product = cartProduct(detail.sku);
    if (product?.stock) product.stock.quantity = detail.available;
    const name = product?.name || detail.sku;
    return {
      message: `${name} için stok güncellendi: ${detail.available} adet mevcut, sepette ${detail.requested} adet isteniyor. Miktarı düzenleyip tekrar deneyin.`,
      retry: true,
    };
  }

  const message = checkoutErrorMessage(detail);
  if (message.includes("fiyat")) {
    return { message: `${message} Sepet fiyatlarını kontrol edip tekrar deneyin.`, retry: true };
  }
  if (message.includes("stok")) {
    return { message: `${message} Sepetteki miktarları kontrol edip tekrar deneyin.`, retry: true };
  }
  return { message, retry: false };
}

function isConfirmedCheckout(result, checkoutId, requestedItems) {
  if (
    !result
    || result.id !== checkoutId
    || result.status !== "confirmed"
    || !Array.isArray(result.items)
    || result.items.length !== requestedItems.length
  ) return false;
  const confirmedItems = new Map(result.items.map((item) => [item.sku, item.quantity]));
  return requestedItems.every((item) => confirmedItems.get(item.sku) === item.quantity);
}

async function confirmCart() {
  if (state.checkoutBusy || !state.cart.length) return;
  let checkoutId;
  let requestedItems;
  try {
    requestedItems = state.cart.map((item) => {
      const product = cartProduct(item.sku);
      if (!product?.price) throw new Error(`${item.sku} için fiyat bilgisi bulunamadı.`);
      return {
        sku: item.sku,
        quantity: item.quantity,
        expected_unit_price: product.price.amount,
      };
    });
    checkoutId = getCheckoutId(checkoutFingerprint());
  } catch (error) {
    setCartStatus(error.message || "Sepet onay için hazırlanamadı.", "error");
    return;
  }

  state.checkoutBusy = true;
  setCheckoutRetryVisible(false);
  setCartStatus("Sepet Host Backend'e gönderiliyor…");
  renderCart();
  try {
    const response = await fetch("/api/v1/host-carts/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ checkout_id: checkoutId, items: requestedItems }),
    });
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      const error = new Error(checkoutErrorMessage(result?.detail));
      error.status = response.status;
      error.detail = result?.detail;
      throw error;
    }
    if (!isConfirmedCheckout(result, checkoutId, requestedItems)) {
      const error = new Error("Host Backend yanıtı sepet onayını doğrulamıyor; sepet korunuyor.");
      error.retry = true;
      throw error;
    }

    for (const item of result.items) {
      const product = cartProduct(item.sku);
      if (product?.stock && Number.isInteger(item.stock)) {
        product.stock.quantity = item.stock;
      }
    }
    state.checkoutReceipt = {
      id: result.id,
      items: result.items.map((item) => ({
        ...item,
        name: item.name || cartProduct(item.sku)?.name || item.sku,
      })),
      total: result.total,
    };
    state.cart = [];
    try {
      localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(state.cart));
      localStorage.removeItem(CHECKOUT_STORAGE_KEY);
      setCartStatus("Sepet Host Backend'e aktarıldı ve onaylandı.", "success");
    } catch (error) {
      setCartStatus(
        "Sepet onaylandı; ancak tarayıcı sepeti temizleyemedi. Sayfayı yenileyip aynı sepeti tekrar onaylayarak güvenle doğrulayın.",
        "error",
      );
    }
    renderCart();
    renderProducts();
  } catch (error) {
    if (error.status === 409) {
      const conflict = describeCheckoutConflict(error.detail);
      renderCart();
      renderProducts();
      setCartStatus(conflict.message, "error");
      setCheckoutRetryVisible(conflict.retry);
    } else {
      const networkError = error instanceof TypeError;
      const retryable = networkError || error.status >= 500 || error.retry === true;
      const message = networkError
        ? "Host Backend'e bağlantı kurulamadı. Sepet korunuyor; yeniden deneyebilirsiniz."
        : retryable
          ? `${error.message} Sepet korunuyor; aynı onayı tekrar deneyebilirsiniz.`
          : error.message || "Sepet gönderilirken bir hata oluştu.";
      setCartStatus(message, "error");
      setCheckoutRetryVisible(retryable);
    }
  } finally {
    state.checkoutBusy = false;
    renderCart();
  }
}

function widgetProducts(payload) {
  const response = payload && typeof payload === "object" ? payload : {};
  const candidates = Array.isArray(response)
    ? response
    : response.recommendations || response.products || response.items || response.data?.recommendations || [];
  if (!Array.isArray(candidates)) return [];

  return candidates.map((candidate) => {
    if (!candidate || typeof candidate !== "object") return null;
    const sku = candidate.sku || candidate.product_sku || candidate.product?.sku;
    const name = candidate.name || candidate.title || candidate.product_name || candidate.product?.name;
    return state.catalogProducts.find((product) => (
      (sku && product.sku === sku)
      || (name && product.name.toLocaleLowerCase("tr-TR") === String(name).toLocaleLowerCase("tr-TR"))
    ));
  }).filter((product, index, products) => (
    product && products.findIndex((item) => item?.sku === product.sku) === index
  )).slice(0, 4);
}

function appendWidgetMessage(message, className) {
  const element = document.createElement("div");
  element.className = `widget-message ${className}`;
  const text = document.createElement("p");
  text.textContent = message;
  element.append(text);
  widgetMessages.append(element);
  return element;
}

function renderWidgetRecommendations(container, payload) {
  const products = widgetProducts(payload);
  if (!products.length) return;
  const list = document.createElement("div");
  list.className = "widget-product-list";
  list.innerHTML = products.map((product) => {
    const inStock = product.stock && product.stock.quantity > 0;
    return `
      <article class="widget-product">
        <span class="widget-product-icon" aria-hidden="true">${productIcon(product)}</span>
        <div class="widget-product-info">
          <strong>${escapeHtml(product.name)}</strong>
          <small>${escapeHtml(formatPrice(product.price))} · ${escapeHtml(product.unit)}</small>
        </div>
        <button class="widget-product-detail" type="button" data-widget-product="${escapeHtml(product.sku)}" aria-label="${escapeHtml(product.name)} ürününü incele">›</button>
        <button class="widget-product-add" type="button" data-widget-add="${escapeHtml(product.sku)}" aria-label="${escapeHtml(product.name)} sepete ekle" ${inStock ? "" : "disabled"}>+</button>
      </article>`;
  }).join("");
  container.append(list);
}

async function submitWidgetQuery(query) {
  if (state.widgetBusy) return;
  state.widgetBusy = true;
  const input = document.querySelector("#widget-input");
  const submitButton = document.querySelector("#widget-form button[type='submit']");
  appendWidgetMessage(query, "user-message");
  const pending = appendWidgetMessage("Sana uygun önerilere bakıyorum…", "assistant-message widget-pending");
  widgetMessages.scrollTop = widgetMessages.scrollHeight;
  input.disabled = true;
  submitButton.disabled = true;
  try {
    const response = await fetch("/api/v1/widget/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        locale: "tr-TR",
        context: {
          page: window.location.pathname + window.location.hash,
          category_id: state.activeCategoryId,
        },
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = result.detail || "Öneriler şu anda alınamıyor.";
      throw new Error(message);
    }

    pending.classList.remove("widget-pending");
    pending.querySelector("p").textContent = result.answer
      || result.message
      || result.response
      || result.text
      || "İşte sana uygun öneriler:";
    renderWidgetRecommendations(pending, result);
  } catch (error) {
    pending.classList.remove("widget-pending");
    pending.querySelector("p").textContent = error.message || "Öneriler yüklenirken bir sorun oluştu.";
  } finally {
    state.widgetBusy = false;
    input.disabled = false;
    submitButton.disabled = false;
    input.focus();
    widgetMessages.scrollTop = widgetMessages.scrollHeight;
  }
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
document.querySelector("#cart-confirm").addEventListener("click", confirmCart);
document.querySelector("#cart-retry").addEventListener("click", confirmCart);
document.querySelector("#sort-button").addEventListener("click", () => {
  const modes = [
    ["featured", "Öne çıkanlar"],
    ["name", "Ada göre"],
    ["price-asc", "Fiyat: düşükten yükseğe"],
    ["price-desc", "Fiyat: yüksekten düşüğe"],
  ];
  const currentIndex = modes.findIndex(([mode]) => mode === state.sortMode);
  const [nextMode, label] = modes[(currentIndex + 1) % modes.length];
  state.sortMode = nextMode;
  document.querySelector("#sort-button").innerHTML = `${label} <span aria-hidden="true">⌄</span>`;
  renderProducts();
});

const siteHeader = document.querySelector(".site-header");
const mobileNavToggle = document.querySelector("#mobile-nav-toggle");
function setMobileNavOpen(open) {
  siteHeader.classList.toggle("nav-open", open);
  mobileNavToggle.setAttribute("aria-expanded", String(open));
  mobileNavToggle.setAttribute("aria-label", open ? "Menüyü kapat" : "Menüyü aç");
}

mobileNavToggle.addEventListener("click", () => {
  setMobileNavOpen(mobileNavToggle.getAttribute("aria-expanded") !== "true");
});
siteHeader.querySelectorAll(".nav-link").forEach((link) => {
  link.addEventListener("click", () => setMobileNavOpen(false));
});
document.addEventListener("click", (event) => {
  if (siteHeader.classList.contains("nav-open") && !siteHeader.contains(event.target)) {
    setMobileNavOpen(false);
  }
});

const widgetLauncher = document.querySelector("#widget-launcher");
function setWidgetOpen(open) {
  widget.hidden = !open;
  widgetLauncher.setAttribute("aria-expanded", String(open));
  if (open) document.querySelector("#widget-input").focus();
  else widgetLauncher.focus();
}

widgetLauncher.addEventListener("click", () => setWidgetOpen(widget.hidden));
document.querySelector("#widget-close").addEventListener("click", () => setWidgetOpen(false));
document.querySelector("#widget-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = document.querySelector("#widget-input");
  const query = input.value.trim();
  if (!query) return;
  input.value = "";
  submitWidgetQuery(query);
});
widgetMessages.addEventListener("click", (event) => {
  const prompt = event.target.closest("[data-widget-prompt]");
  if (prompt) {
    submitWidgetQuery(prompt.dataset.widgetPrompt);
    return;
  }
  const addButton = event.target.closest("[data-widget-add]");
  if (addButton) {
    addToCart(addButton.dataset.widgetAdd);
    return;
  }
  const detailButton = event.target.closest("[data-widget-product]");
  if (detailButton) openProduct(detailButton.dataset.widgetProduct);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !widget.hidden) setWidgetOpen(false);
  if (event.key === "Escape" && siteHeader.classList.contains("nav-open")) {
    setMobileNavOpen(false);
    mobileNavToggle.focus();
  }
});

loadCatalog();
