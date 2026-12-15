// frontend/js/main.js

document.addEventListener('DOMContentLoaded', async () => {
  const isInnerPage = window.location.pathname.includes('/pages/');
  const esc = window.escapeHTML || ((v) => String(v ?? ''));
  const imgSafe = window.safeImageSrc || ((s) => s);

  // ==========================================
  // 0. 讀取後端商品資料庫
  // ==========================================
  let appProducts = [];
  let loadedFromServer = false;

  try {
    const response = await fetch(`${window.KCG_CONFIG.API_BASE}/api/products`);
    const data = await response.json();

    if (response.ok && data.status === 'success') {
      appProducts = data.data;
      loadedFromServer = true;
    }
  } catch (error) {
    console.warn('⚠️ 無法連線至後端伺服器，切換為本地備用資料...', error);
    if (localStorage.getItem('adminProducts')) {
      appProducts = JSON.parse(localStorage.getItem('adminProducts'));
    } else if (typeof productsData !== 'undefined') {
      appProducts = productsData;
    }
  }

  // ==========================================
  // 1. 首頁輪播圖
  // ==========================================
  const myCarousel = document.querySelector('#carouselExampleIndicators');
  if (myCarousel) {
    new bootstrap.Carousel(myCarousel, { interval: 3000, ride: 'carousel' });
  }

  // ==========================================
  // 2. 商品列表渲染與篩選
  // ==========================================
  const productsContainer = document.getElementById('products-container');
  const urlParams = new URLSearchParams(window.location.search);
  const currentCategory = urlParams.get('category');
  const searchQuery = urlParams.get('search');
  const directProductId = urlParams.get('product');

  if (productsContainer) {
    if (appProducts.length === 0) {
      productsContainer.innerHTML = loadedFromServer
        ? '<p class="text-white text-center py-5">目前尚未上架任何商品</p>'
        : '<p class="text-white text-center py-5">⚠️ 伺服器喚醒中或暫時無法連線，請稍後重新整理頁面</p>';
      return;
    }

    let filteredProducts = appProducts;
    let categoryTitle = '全部商品 ALL PRODUCTS';

    const categoryMap = {
      figure: '景品模型 FIGURE',
      card: '稀有卡片 CARD',
      clothes: '潮流服飾 APPAREL',
      music: '音樂周邊 MUSIC GEAR',
      other: '其他配件 OTHERS',
    };

    if (searchQuery) {
      const lowerKeyword = searchQuery.toLowerCase();
      filteredProducts = appProducts.filter((p) =>
        (p.name || '').toLowerCase().includes(lowerKeyword),
      );
      categoryTitle = '搜尋結果 SEARCH RESULTS';
    } else if (currentCategory && currentCategory !== 'all') {
      filteredProducts = appProducts.filter(
        (p) => p.category === currentCategory,
      );
      if (categoryMap[currentCategory]) {
        categoryTitle = categoryMap[currentCategory];
      }
    }

    const pageTitleElement = document.querySelector('.section-title');
    if (pageTitleElement) {
      if (searchQuery) {
        pageTitleElement.innerHTML = `搜尋結果 <span class="highlight">"${esc(searchQuery)}"</span>`;
      } else {
        const parts = categoryTitle.split(' ');
        if (parts.length >= 2) {
          pageTitleElement.innerHTML = `${esc(parts[0])} <span class="highlight">${esc(parts.slice(1).join(' '))}</span>`;
        } else {
          pageTitleElement.innerText = categoryTitle;
        }
      }
    }

    const itemsPerPage = 8;
    let currentPage = 1;

    function renderProducts(page) {
      productsContainer.innerHTML = '';
      const startIndex = (page - 1) * itemsPerPage;
      const endIndex = startIndex + itemsPerPage;
      const currentItems = filteredProducts.slice(startIndex, endIndex);

      if (currentItems.length === 0) {
        const emptyMessage = searchQuery
          ? `找不到包含「${esc(searchQuery)}」的商品`
          : '此分類目前沒有庫存';
        productsContainer.innerHTML = `
                    <div class="col-12 text-center" style="padding: 50px;">
                        <h3 class="text-muted" style="letter-spacing: 2px;">NO DATA FOUND</h3>
                        <p style="color: #64748b;">${emptyMessage}</p>
                        <a href="products.html" class="btn btn-outline-light mt-3">返回全部商品</a>
                    </div>`;
        const pagination = document.querySelector('.pagination-tech');
        if (pagination) pagination.style.display = 'none';
        return;
      } else {
        const pagination = document.querySelector('.pagination-tech');
        if (pagination) pagination.style.display = 'flex';
      }

      currentItems.forEach((product) => {
        const safeName = esc(product.name);
        const safeImg = esc(imgSafe(product.image, true));
        let stockHTML = '';
        let btnState = '';
        let btnText = '加入購物車';
        let btnClass = 'btn-primary';

        if (product.stock <= 0) {
          stockHTML = '<span class="stock-badge out-of-stock">庫存不足 OUT OF STOCK</span>';
          btnState = 'disabled';
          btnText = '補貨中...';
          btnClass = 'btn-secondary';
        } else if (product.stock <= 5) {
          stockHTML = `<span class="stock-badge low-stock">剩餘庫存: ${Number(product.stock)} (稀有!)</span>`;
        } else {
          stockHTML = `<span class="stock-badge normal-stock">庫存充足: ${Number(product.stock)}</span>`;
        }

        const productHTML = `
                    <div class="col-12 col-md-6 col-lg-3">
                        <div class="tech-card h-100 d-flex flex-column">
                            <div class="card-img-wrapper">
                                <img src="${safeImg}" class="card-img-top" alt="${safeName}" onerror="this.src='../assets/images/logo.png'">
                                <div class="img-overlay"></div>
                            </div>
                            <div class="card-body-tech d-flex flex-column flex-grow-1">
                                <h5 class="card-title mb-1" style="color: #fff; font-weight: 600;">${safeName}</h5>
                                <div class="price-tag mb-2" style="color: var(--accent);">NT$${Number(product.price)}</div>
                                <div class="mb-3">${stockHTML}</div>
                                <div class="mt-auto d-grid gap-2">
                                    <button class="btn btn-outline-light btn-sm view-details-btn" data-id="${Number(product.id)}" style="border-radius: 50px;">查看詳情</button>
                                    <button class="btn ${btnClass} btn-sm add-to-cart" ${btnState}
                                        data-id="${Number(product.id)}"
                                        style="border-radius: 50px; border:none;">${btnText}</button>
                                </div>
                            </div>
                        </div>
                    </div>
                `;
        productsContainer.insertAdjacentHTML('beforeend', productHTML);
      });
      updatePaginationButtons();
    }

    function updatePaginationButtons() {
      const prevBtn = document.getElementById('prev-page');
      const nextBtn = document.getElementById('next-page');
      const pageInfo = document.getElementById('page-info');

      if (prevBtn && nextBtn) {
        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled =
          currentPage * itemsPerPage >= filteredProducts.length;
        if (pageInfo) pageInfo.innerText = `PAGE 0${currentPage}`;
      }
    }

    document.getElementById('prev-page')?.addEventListener('click', () => {
      if (currentPage > 1) {
        currentPage--;
        renderProducts(currentPage);
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    });

    document.getElementById('next-page')?.addEventListener('click', () => {
      if (currentPage * itemsPerPage < filteredProducts.length) {
        currentPage++;
        renderProducts(currentPage);
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    });

    renderProducts(currentPage);
  }

  // ==========================================
  // 3. 購物車互動 (允許免登入先加入購物車，降低流失)
  // ==========================================
  const cartModalEl = document.getElementById('cartModal');
  if (cartModalEl) {
    const cartModal = new bootstrap.Modal(cartModalEl);
    let currentProduct = {};

    document.addEventListener('click', function (e) {
      const btn = e.target.closest('.add-to-cart');
      if (!btn || btn.disabled) return;

      const prodId = btn.getAttribute('data-id');
      const found = appProducts.find((p) => String(p.id) === String(prodId));
      if (!found) return;

      currentProduct = {
        id: String(found.id),
        name: found.name,
        price: Number(found.price),
        image: imgSafe(found.image, true),
        stock: Number(found.stock),
      };

      document.getElementById('modal-product-name').textContent = currentProduct.name;
      document.getElementById('modal-product-price').textContent = `NT$${currentProduct.price}`;
      document.getElementById('modal-product-img').src = currentProduct.image;
      document.getElementById('modal-quantity').value = 1;

      cartModal.show();
    });

    const btnMinus = document.getElementById('btn-minus');
    const btnPlus = document.getElementById('btn-plus');
    const inputQty = document.getElementById('modal-quantity');

    if (btnMinus && btnPlus && inputQty) {
      btnPlus.onclick = () => {
        if (parseInt(inputQty.value, 10) < currentProduct.stock) {
          inputQty.value = parseInt(inputQty.value, 10) + 1;
        } else {
          alert(`⚠️ 庫存不足：此商品目前僅剩 ${currentProduct.stock} 個！`);
        }
      };

      btnMinus.onclick = () => {
        if (parseInt(inputQty.value, 10) > 1) {
          inputQty.value = parseInt(inputQty.value, 10) - 1;
        }
      };

      inputQty.onchange = () => {
        const currentVal = parseInt(inputQty.value, 10);
        if (isNaN(currentVal) || currentVal < 1) {
          inputQty.value = 1;
        } else if (currentVal > currentProduct.stock) {
          alert(
            `⚠️ 庫存警報：您輸入的數量 (${currentVal}) 已超出目前庫存上限！系統將自動調整為最大可購買數量：${currentProduct.stock} 個。`,
          );
          inputQty.value = currentProduct.stock;
        }
      };
    }

    const confirmBtn = document.getElementById('confirm-add-cart');
    if (confirmBtn) {
      confirmBtn.onclick = () => {
        const quantity = parseInt(document.getElementById('modal-quantity').value, 10);
        if (isNaN(quantity) || quantity < 1) return;

        let cart = JSON.parse(localStorage.getItem('techCart')) || [];
        const existingItemIndex = cart.findIndex(
          (item) => String(item.id) === String(currentProduct.id),
        );

        if (existingItemIndex > -1) {
          const newQty = cart[existingItemIndex].quantity + quantity;
          if (newQty > currentProduct.stock) {
            alert(
              `⚠️ 商品庫存不足！您的購物車內已有 ${cart[existingItemIndex].quantity} 個，加上本次數量會超過庫存上限 (${currentProduct.stock})。`,
            );
            return;
          }
          cart[existingItemIndex].quantity = newQty;
        } else {
          cart.push({ ...currentProduct, quantity: quantity });
        }

        localStorage.setItem('techCart', JSON.stringify(cart));
        if (window.updateCartBadge) window.updateCartBadge();
        cartModal.hide();

        setTimeout(() => showToast(currentProduct.name, quantity), 250);
      };
    }
  }

  function showToast(productName, quantity) {
    const toast = document.getElementById('cart-toast');
    const msg = document.getElementById('toast-message');
    if (toast && msg) {
      msg.textContent = `已將 ${quantity} 個「${productName}」加入購物車`;
      toast.classList.add('show');
      setTimeout(() => toast.classList.remove('show'), 3000);
    }
  }

  // ==========================================
  // 4. 購物車頁面渲染邏輯
  // ==========================================
  const cartItemsContainer = document.getElementById('cart_items');
  const totalPriceElement = document.getElementById('total_price');

  if (cartItemsContainer && totalPriceElement) {
    function renderCart() {
      let cart = JSON.parse(localStorage.getItem('techCart')) || [];
      cartItemsContainer.innerHTML = '';
      let total = 0;

      if (cart.length === 0) {
        cartItemsContainer.innerHTML = `
                    <tr>
                        <td colspan="5" class="text-center empty-cart-msg">
                            <div class="py-5">
                                <div style="font-size: 3rem; color: rgba(6, 182, 212, 0.3); margin-bottom: 10px;">📦</div>
                                <p>您的購物車目前是空的</p>
                                <a href="products.html" class="btn btn-outline-tech mt-2">前往裝備庫</a>
                            </div>
                        </td>
                    </tr>
                `;
        totalPriceElement.innerText = 'NT$0';
        return;
      }

      cart.forEach((item, index) => {
        const subtotal = Number(item.price) * Number(item.quantity);
        total += subtotal;
        const safeName = esc(item.name);
        const safeImg = esc(imgSafe(item.image, true));

        const tr = document.createElement('tr');
        tr.className = 'cart-item-row';
        tr.innerHTML = `
                    <td>
                        <div class="d-flex align-items-center gap-3">
                            <div class="cart-img-box">
                                <img src="${safeImg}" alt="${safeName}" onerror="this.src='../assets/images/logo.png'">
                            </div>
                            <span class="fw-bold text-white">${safeName}</span>
                        </div>
                    </td>
                    <td class="tech-text">NT$${Number(item.price)}</td>
                    <td class="tech-text">${Number(item.quantity)}</td>
                    <td class="tech-text highlight-text">NT$${subtotal}</td>
                    <td>
                        <div class="d-flex gap-2">
                            <button class="btn btn-outline-secondary btn-sm minus-item-btn" data-index="${index}" style="width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; font-weight: bold;">-</button>
                            <button class="btn btn-outline-info btn-sm plus-item-btn" data-index="${index}" style="width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; font-weight: bold;">+</button>
                        </div>
                    </td>
                `;
        cartItemsContainer.appendChild(tr);
      });

      totalPriceElement.innerText = `NT$${total}`;

      document.querySelectorAll('.plus-item-btn').forEach((btn) => {
        btn.addEventListener('click', function () {
          updateCartQuantity(this.getAttribute('data-index'), 1);
        });
      });

      document.querySelectorAll('.minus-item-btn').forEach((btn) => {
        btn.addEventListener('click', function () {
          updateCartQuantity(this.getAttribute('data-index'), -1);
        });
      });
    }

    function updateCartQuantity(index, change) {
      let cart = JSON.parse(localStorage.getItem('techCart')) || [];
      if (cart[index]) {
        const newQty = cart[index].quantity + change;
        if (change > 0 && newQty > cart[index].stock) {
          alert(`⚠️ 資源不足：此商品的庫存上限為 ${cart[index].stock} 個！`);
          return;
        }
        cart[index].quantity = newQty;
        if (cart[index].quantity <= 0) {
          if (confirm('⚠️ 數量已為 0，是否將此商品從購物車移除？')) {
            cart.splice(index, 1);
          } else {
            cart[index].quantity = 1;
          }
        }
        localStorage.setItem('techCart', JSON.stringify(cart));
        if (window.updateCartBadge) window.updateCartBadge();
        renderCart();
      }
    }

    const checkoutBtn = document.getElementById('proceed-checkout-btn');
    if (checkoutBtn) {
      checkoutBtn.addEventListener('click', function (e) {
        const cart = JSON.parse(localStorage.getItem('techCart')) || [];
        if (cart.length === 0) {
          e.preventDefault();
          alert('您的購物車是空的，請先挑選商品！');
          return;
        }
        const hasToken =
          localStorage.getItem('isLoggedIn') === 'true' &&
          Boolean(localStorage.getItem('authToken'));
        if (!hasToken) {
          e.preventDefault();
          if (confirm('🔑 結帳前請先登入會員，以便追蹤您的訂單與 7-11 寄送資訊。\n\n是否立即前往登入？')) {
            window.location.href = 'login.html?next=checkout';
          }
        }
      });
    }

    renderCart();
  }

  // ==========================================
  // 5. 商品詳情 Modal (支援 ?product=id 直接分享連結)
  // ==========================================
  function openProductDetailById(productId) {
    const product = appProducts.find((p) => String(p.id) === String(productId));
    const detailModalEl = document.getElementById('productDetailModal');
    if (!product || !detailModalEl) return;

    document.getElementById('detail-modal-title').textContent = product.name;
    document.getElementById('detail-modal-price').textContent = `NT$${Number(product.price)}`;

    const stockBadge = document.getElementById('detail-modal-stock');
    if (stockBadge) {
      stockBadge.textContent = product.stock > 0 ? `庫存剩餘：${product.stock} 件` : '目前缺貨補貨中';
      stockBadge.className = product.stock > 0 ? 'badge bg-info text-dark' : 'badge bg-secondary';
    }

    const descEl = document.getElementById('detail-modal-description');
    if (descEl) {
      descEl.textContent = product.description || '暫無額外商品說明。';
    }

    const copyBtn = document.getElementById('copy-product-link-btn');
    if (copyBtn) {
      copyBtn.onclick = async () => {
        const shareUrl = `${window.location.origin}${window.location.pathname}?product=${product.id}`;
        try {
          await navigator.clipboard.writeText(shareUrl);
          copyBtn.textContent = '✅ 已複製連結';
          setTimeout(() => {
            copyBtn.textContent = '🔗 複製分享連結';
          }, 2000);
        } catch (_) {
          prompt('請複製下方商品連結：', shareUrl);
        }
      };
    }

    let images = [imgSafe(product.image, true)];
    if (Array.isArray(product.gallery) && product.gallery.length > 0) {
      images = images.concat(product.gallery.map((g) => imgSafe(g, true)));
    }

    const carouselContainer = document.getElementById('carousel-inner-container');
    carouselContainer.innerHTML = '';

    images.forEach((imgSrc, index) => {
      const activeClass = index === 0 ? 'active' : '';
      carouselContainer.innerHTML += `
                <div class="carousel-item ${activeClass}">
                    <div style="background: #000; display:flex; justify-content:center; align-items:center; height: 400px; border-radius: 8px; overflow: hidden;">
                        <img src="${esc(imgSrc)}" style="max-height: 100%; max-width: 100%; object-fit: contain;" alt="${esc(product.name)}" onerror="this.src='../assets/images/logo.png'">
                    </div>
                </div>
            `;
    });

    const prevBtn = document.querySelector('#productGalleryCarousel .carousel-control-prev');
    const nextBtn = document.querySelector('#productGalleryCarousel .carousel-control-next');
    if (prevBtn && nextBtn) {
      const displayStyle = images.length > 1 ? 'flex' : 'none';
      prevBtn.style.display = displayStyle;
      nextBtn.style.display = displayStyle;
    }

    const detailAddCartBtn = document.getElementById('detail-modal-add-cart');
    detailAddCartBtn.className = `btn ${product.stock === 0 ? 'btn-secondary' : 'btn-primary'} px-4 add-to-cart`;
    detailAddCartBtn.disabled = product.stock === 0;
    detailAddCartBtn.textContent = product.stock === 0 ? '補貨中...' : '加入購物車';
    detailAddCartBtn.setAttribute('data-id', product.id);

    detailAddCartBtn.onclick = function () {
      const detailModal = bootstrap.Modal.getInstance(detailModalEl);
      if (detailModal) detailModal.hide();
    };

    new bootstrap.Modal(detailModalEl).show();
  }

  document.addEventListener('click', function (e) {
    const btn = e.target.closest('.view-details-btn');
    if (btn) {
      openProductDetailById(btn.getAttribute('data-id'));
    }
  });

  if (directProductId && productsContainer) {
    openProductDetailById(directProductId);
  }

  // ==========================================
  // 6. 首頁動態儀表板
  // ==========================================
  const newArrivalsList = document.getElementById('new-arrivals-list');
  const highStockList = document.getElementById('high-stock-list');
  const rareItemsList = document.getElementById('rare-items-list');

  if (
    newArrivalsList &&
    highStockList &&
    rareItemsList &&
    appProducts.length > 0
  ) {
    const linkPrefix = isInnerPage ? 'products.html' : 'pages/products.html';

    function createMiniCard(product, extraInfo, isAlert = false) {
      const safeImgSrc = esc(imgSafe(product.image, isInnerPage));
      const fallbackImg = isInnerPage ? '../assets/images/logo.png' : './assets/images/logo.png';
      const targetLink = `${linkPrefix}?product=${encodeURIComponent(product.id)}`;
      const themeColor = isAlert ? '#ef4444' : 'var(--accent)';
      const hoverBg = isAlert
        ? 'rgba(239, 68, 68, 0.1)'
        : 'rgba(6, 182, 212, 0.1)';

      return `
                <div class="d-flex align-items-center p-2 rounded mini-dashboard-card" 
                     style="background: rgba(255,255,255,0.03); border: 1px solid transparent; cursor: pointer; transition: all 0.3s;"
                     onclick="window.location.href='${esc(targetLink)}'"
                     onmouseover="this.style.background='${hoverBg}'; this.style.borderColor='${themeColor}';"
                     onmouseout="this.style.background='rgba(255,255,255,0.03)'; this.style.borderColor='transparent';">
                    
                    <img src="${safeImgSrc}" style="width: 48px; height: 48px; object-fit: cover; border-radius: 6px; margin-right: 15px; border: 1px solid rgba(255,255,255,0.1);" onerror="this.src='${fallbackImg}'">
                    
                    <div class="flex-grow-1">
                        <h6 class="mb-1 text-white" style="font-size: 0.95rem; font-weight: 600;">${esc(product.name)}</h6>
                        <small style="color: ${themeColor}; font-size: 0.8rem;">${esc(extraInfo)}</small>
                    </div>
                    
                    <div style="font-weight: bold; font-family: var(--font-title); color: #f8fafc;">
                        NT$${Number(product.price)}
                    </div>
                </div>
            `;
    }

    const newestProducts = [...appProducts].reverse().slice(0, 3);
    newArrivalsList.innerHTML = newestProducts
      .map((p) => createMiniCard(p, `庫存: ${p.stock}`))
      .join('');

    const highStockProducts = [...appProducts]
      .sort((a, b) => b.stock - a.stock)
      .slice(0, 3);
    highStockList.innerHTML = highStockProducts
      .map((p) => createMiniCard(p, `補給充足: ${p.stock} 件`))
      .join('');

    const rareProducts = [...appProducts]
      .filter((p) => p.stock > 0 && p.stock <= 5)
      .sort((a, b) => a.stock - b.stock)
      .slice(0, 3);

    if (rareProducts.length > 0) {
      rareItemsList.innerHTML = rareProducts
        .map((p) => createMiniCard(p, `⚠ 存量告急：僅剩 ${p.stock} 件！`, true))
        .join('');
    } else {
      rareItemsList.innerHTML = `
                <div class="text-center p-3 mt-2" style="background: rgba(255,255,255,0.03); border-radius: 8px; border: 1px solid rgba(255,255,255,0.05);">
                    <span style="color: #22c55e; font-size: 1.2rem;">✅</span><br>
                    <span style="color: #94a3b8; font-size: 0.9rem;">目前全品項庫存充足</span>
                </div>
            `;
    }
  }

  // ==========================================
  // 7. 結帳頁面邏輯
  // ==========================================
  const checkoutForm = document.getElementById('checkout-form');
  if (checkoutForm) {
    const isUserLoggedIn =
      localStorage.getItem('isLoggedIn') === 'true' &&
      Boolean(localStorage.getItem('authToken'));
    const cart = JSON.parse(localStorage.getItem('techCart')) || [];

    if (!isUserLoggedIn) {
      window.location.replace('login.html?next=checkout');
      return;
    }

    if (cart.length === 0) {
      window.location.replace('products.html');
      return;
    }

    const currentUsername = localStorage.getItem('username');
    document.getElementById('checkout-name').value =
      localStorage.getItem('name') || currentUsername || '';
    document.getElementById('checkout-phone').value =
      localStorage.getItem('userPhone') || '';
    document.getElementById('checkout-email').value =
      localStorage.getItem('userEmail') || '';
    document.getElementById('checkout-email-status').textContent =
      localStorage.getItem('emailVerified') === 'true'
        ? '訂單通知將寄到此信箱。'
        : '若要收到訂單通知，請先點選上方會員名稱並驗證信箱。';
    const picker = window.createStorePicker('checkout-store', true);

    const checkoutItemsContainer = document.getElementById('checkout-items');
    const checkoutTotalElement = document.getElementById('checkout-total');
    let total = 0;

    if (checkoutItemsContainer) {
      checkoutItemsContainer.innerHTML = '';
      cart.forEach((item) => {
        const subtotal = Number(item.price) * Number(item.quantity);
        total += subtotal;
        checkoutItemsContainer.innerHTML += `
                    <div class="d-flex align-items-center mb-3 pb-3" style="border-bottom: 1px solid rgba(255,255,255,0.05);">
                        <img src="${esc(imgSafe(item.image, true))}" style="width: 60px; height: 60px; object-fit: cover; border-radius: 8px; border: 1px solid rgba(6, 182, 212, 0.3); margin-right: 15px;" onerror="this.src='../assets/images/logo.png'">
                        <div class="flex-grow-1">
                            <h6 style="color: #fff; margin: 0 0 5px 0; font-size: 0.95rem;">${esc(item.name)}</h6>
                            <small style="color: #94a3b8; font-family: var(--font-title);">NT$${Number(item.price)} x ${Number(item.quantity)}</small>
                        </div>
                        <div style="color: var(--accent); font-weight: bold; font-family: var(--font-title);">NT$${subtotal}</div>
                    </div>
                `;
      });
    }

    if (checkoutTotalElement) {
      checkoutTotalElement.innerText = `NT$${total}`;
    }

    checkoutForm.onsubmit = async function (e) {
      e.preventDefault();
      e.stopPropagation();

      const store = picker.value();
      if (!store) return false;
      const confirmOrder = confirm(
        `🛒 最終確認\n\n您即將送出這筆訂單，預估金額為：NT$${total}\n確定要結帳嗎？`,
      );
      if (!confirmOrder) return false;

      const orderItems = cart.map((item) => ({
        id: parseInt(item.id, 10),
        quantity: parseInt(item.quantity, 10),
      }));

      const paymentMethod = document.getElementById('checkout-payment').value;
      const orderNote = document.getElementById('checkout-note')?.value.trim() || '';

      const orderData = {
        shipping_name: document.getElementById('checkout-name').value.trim(),
        shipping_phone: document.getElementById('checkout-phone').value.trim(),
        shipping_store: store,
        payment_method: paymentMethod,
        note: orderNote,
        items: orderItems,
      };

      const submitBtn = checkoutForm.querySelector('button[type="submit"]');
      const originalText = submitBtn.innerText;
      submitBtn.disabled = true;
      submitBtn.innerText = '⏳ 訂單傳輸與核對庫存中...';

      try {
        const response = await window.authFetch('/api/orders', {
          method: 'POST',
          body: JSON.stringify(orderData),
        });

        const result = await response.json();

        if (response.ok && result.status === 'success') {
          const extraNote =
            paymentMethod === 'bank_transfer'
              ? '\n\n💳 匯款提醒：請將訂單編號記下，匯款後可透過聯絡我們告知帳號後五碼對帳。'
              : '\n\n📦 我們將安排 7-11 取貨付款出貨。';

          alert(
            `🎉 訂單發送成功！\n\n📄 訂單編號：${result.order_number}\n💰 確認總金額：NT$${result.total_amount}${extraNote}`,
          );

          localStorage.removeItem('techCart');
          if (window.updateCartBadge) window.updateCartBadge();
          window.location.replace('orders.html');
        } else {
          if (response.status === 401) {
            alert('⚠️ 登入憑證已過期，請重新登入後再結帳。');
            window.location.replace('login.html?next=checkout');
            return false;
          }
          alert('⛔ 結帳失敗：' + window.apiError(result, '伺服器發生錯誤'));
          if (response.status === 409) picker.refresh();
          submitBtn.disabled = false;
          submitBtn.innerText = originalText;
        }
      } catch (error) {
        console.error('API 錯誤:', error);
        alert('⚠️ 無法連線至伺服器，免費方案可能正在喚醒中，請稍後再試。');
        submitBtn.disabled = false;
        submitBtn.innerText = originalText;
      }

      return false;
    };
  }
});
