// frontend/js/layout.js

function loadHeader() {
  const isInnerPage = window.location.pathname.includes('/pages/');
  const imgPath = isInnerPage ? '../assets/images/' : './assets/images/';
  const productLink = isInnerPage ? 'products.html' : 'pages/products.html';

  const hasToken = Boolean(localStorage.getItem('authToken'));
  const isLoggedIn = localStorage.getItem('isLoggedIn') === 'true' && hasToken;
  const userRole = localStorage.getItem('userRole') || 'user';
  const rawDisplayName =
    localStorage.getItem('name') || localStorage.getItem('username') || 'User';
  const safeDisplayName = window.escapeHTML(rawDisplayName.toUpperCase());

  // If old session had isLoggedIn without JWT token, clear stale state cleanly
  if (localStorage.getItem('isLoggedIn') === 'true' && !hasToken) {
    window.clearAuthSession(false);
  }

  let authHTML = '';
  if (isLoggedIn) {
    const ordersHref = isInnerPage ? 'orders.html' : 'pages/orders.html';
    const adminLinkHTML =
      userRole === 'admin'
        ? `<li><a href="${isInnerPage ? 'admin.html' : 'pages/admin.html'}" style="color: #f59e0b; font-weight: bold;">賣家後台</a></li>`
        : '';

    authHTML = `
            ${adminLinkHTML}
            <li><a href="${ordersHref}">我的訂單</a></li>
            <li>
                <a href="#" id="profile-btn" class="auth-username" title="修改個人資料" style="color: #06b6d4; margin-right: 10px; font-weight: bold; letter-spacing: 1px; text-decoration: none; transition: all 0.3s;" onmouseover="this.style.color='#fff'; this.style.textShadow='0 0 10px rgba(6,182,212,0.8)';" onmouseout="this.style.color='#06b6d4'; this.style.textShadow='none';">
                    [ ${safeDisplayName} ]
                </a>
            </li>
            <li><a href="#" id="logout-btn" style="color: #ef4444; text-shadow: 0 0 5px rgba(239, 68, 68, 0.5);">登出</a></li>
        `;
  } else {
    authHTML = `<li><a href="${isInnerPage ? 'login.html' : 'pages/login.html'}">登入</a></li>`;
  }

  const headerHTML = `
    <header>
        <div class="logo">
            <a href="${isInnerPage ? '../index.html' : 'index.html'}">
                <img src="${imgPath}logo.png" alt="網站首頁">
            </a>
        </div>
        
        <button class="menu-toggle" aria-label="切換導航">☰</button>
        
        <nav class="nav-menu">
            <div class="nav-left">
                <ul>
                    <li><a href="${productLink}?category=figure">景品</a></li>
                    <li><a href="${productLink}?category=card">卡片</a></li>
                    <li><a href="${productLink}?category=clothes">衣服</a></li>
                    <li><a href="${productLink}?category=music">樂器</a></li>
                    <li><a href="${productLink}?category=other">其他</a></li>
                    <li class="search-wrapper">
                        <form id="search-form">
                            <input type="text" placeholder="搜尋商品...">
                        </form>
                    </li>
                </ul>
            </div>

            <div class="nav-right">
                <ul>
                    <li><a href="${isInnerPage ? 'cart.html' : 'pages/cart.html'}" id="nav-cart-link">購物車 <span id="nav-cart-count" style="color: var(--accent);"></span></a></li>
                    ${authHTML}
                    <li><a href="${isInnerPage ? 'contact_us.html' : 'pages/contact_us.html'}">聯絡我們</a></li>
                </ul>
            </div>
        </nav>
    </header>
    `;

  document.body.insertAdjacentHTML('afterbegin', headerHTML);
  window.updateCartBadge();

  if (isLoggedIn) {
    const profileModalHTML = `
        <div class="modal fade" id="profileModal" tabindex="-1" aria-hidden="true">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content tech-modal">
                    <div class="modal-header border-bottom-0">
                        <h5 class="modal-title tech-title">👤 個人資料設定 (PROFILE)</h5>
                        <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Close"></button>
                    </div>
                    <div class="modal-body">
                        <section class="mb-3 input-group-tech" aria-label="訂單通知信箱">
                            <div class="small text-info">訂單通知信箱</div>
                            <span id="profile-email" class="code-status"></span>
                            <div id="profile-verification" hidden>
                                <div class="input-group mt-2">
                                    <input id="profile-code" class="form-control" type="text" aria-label="信箱驗證碼"
                                        placeholder="6 位數驗證碼" inputmode="numeric" autocomplete="one-time-code"
                                        maxlength="6" pattern="[0-9]{6}" required>
                                    <button type="button" class="btn code-action" id="profile-send">寄送驗證碼</button>
                                </div>
                                <button type="button" class="btn btn-sm btn-outline-info mt-2" id="profile-verify">確認驗證</button>
                            </div>
                            <small id="profile-code-status" role="status" class="code-status"></small>
                        </section>
                        <form id="profile-update-form">
                            <div class="mb-3 input-group-tech">
                                <label>顯示名稱 (Name)</label>
                                <input type="text" class="form-control" id="edit-name" required>
                            </div>
                            <div class="mb-3 input-group-tech">
                                <label>連絡電話 (Phone)</label>
                                <input type="tel" class="form-control" id="edit-phone" required pattern="[0-9]{10}">
                            </div>

                            <div class="mb-3 input-group-tech">
                                <label>修改密碼 (Password)</label>
                                <div class="input-group">
                                    <input type="password" class="form-control" id="edit-password" placeholder="若不修改密碼請留白" minlength="6">
                                    <button class="btn" type="button" id="toggleEditPassword">👁️</button>
                                </div>
                            </div>
                            
                            <div class="mb-3 input-group-tech">
                                <label>確認新密碼 (Confirm Password)</label>
                                <div class="input-group">
                                    <input type="password" class="form-control" id="edit-password-confirm" placeholder="再次輸入新密碼" minlength="6">
                                    <button class="btn" type="button" id="toggleEditPasswordConfirm">👁️</button>
                                </div>
                            </div>

                            <div class="mb-4 input-group-tech">
                                <div class="d-flex justify-content-between align-items-center mb-1">
                                    <label for="edit-store-city" class="mb-0">預設 7-ELEVEN 取貨門市</label>
                                    <a href="https://emap.unipcsc.com.tw/" target="_blank" rel="noopener noreferrer" class="small text-info">門市地圖 ↗</a>
                                </div>
                                <div id="edit-store"></div>
                            </div>
                            <div class="d-grid">
                                <button type="submit" class="btn btn-login">💾 儲存變更 (SAVE)</button>
                            </div>
                        </form>
                    </div>
                </div>
            </div>
        </div>
        `;
    document.body.insertAdjacentHTML('beforeend', profileModalHTML);

    const bindPwdEye = (btnId, inputId) => {
      const btn = document.getElementById(btnId);
      const input = document.getElementById(inputId);
      if (btn && input) {
        btn.addEventListener('click', function () {
          const type = input.getAttribute('type') === 'password' ? 'text' : 'password';
          input.setAttribute('type', type);
          this.textContent = type === 'password' ? '👁️' : '🙈';
        });
      }
    };
    bindPwdEye('toggleEditPassword', 'edit-password');
    bindPwdEye('toggleEditPasswordConfirm', 'edit-password-confirm');

    const verification = document.getElementById('profile-verification');
    const send = document.getElementById('profile-send');
    const verify = document.getElementById('profile-verify');
    const code = document.getElementById('profile-code');
    const status = document.getElementById('profile-code-status');
    function showEmail(email, verified) {
      document.getElementById('profile-email').textContent = email
        ? email + (verified ? ' · 已驗證' : ' · 尚未驗證')
        : '尚無信箱，請聯絡管理員。';
      verification.hidden = !email || verified;
      localStorage.setItem('userEmail', email || '');
      localStorage.setItem('emailVerified', String(verified));
      const checkoutStatus = document.getElementById('checkout-email-status');
      if (checkoutStatus && verified) checkoutStatus.textContent = '訂單通知將寄到此信箱。';
    }
    showEmail(localStorage.getItem('userEmail'), localStorage.getItem('emailVerified') === 'true');
    send.addEventListener('click', async () => {
      const ok = await window.requestEmailCode(send, status, () =>
        window.authFetch('/api/me/email-code', { method: 'POST' }),
      );
      if (ok) {
        code.value = '';
        code.focus();
      }
    });
    verify.addEventListener('click', async () => {
      if (!code.reportValidity()) return;
      verify.disabled = true;
      try {
        const response = await window.authFetch('/api/me/verify-email', {
          method: 'POST', body: JSON.stringify({ code: code.value }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(window.apiError(result, '驗證失敗，請稍後再試。'));
        showEmail(localStorage.getItem('userEmail'), true);
        status.dataset.error = 'false';
        status.textContent = result.message;
      } catch (error) {
        status.dataset.error = 'true';
        status.textContent = error.message;
      } finally {
        verify.disabled = false;
      }
    });

    const profileBtn = document.getElementById('profile-btn');
    let picker;
    if (profileBtn) {
      profileBtn.addEventListener('click', function (e) {
        e.preventDefault();
        document.getElementById('edit-name').value =
          localStorage.getItem('name') || '';
        document.getElementById('edit-phone').value =
          localStorage.getItem('userPhone') || '';
        document.getElementById('edit-password').value = '';
        document.getElementById('edit-password-confirm').value = '';
        picker = window.createStorePicker('edit-store', true);

        const profileModal = new bootstrap.Modal(
          document.getElementById('profileModal'),
        );
        profileModal.show();
      });
    }

    const profileForm = document.getElementById('profile-update-form');
    if (profileForm) {
      profileForm.addEventListener('submit', async function (e) {
        e.preventDefault();

        const newName = document.getElementById('edit-name').value.trim();
        const newPhone = document.getElementById('edit-phone').value.trim();
        const newPassword = document.getElementById('edit-password').value;
        const confirmPassword = document.getElementById('edit-password-confirm').value;
        const newStore = picker.value();
        if (!newStore) return;

        if ((newPassword || confirmPassword) && newPassword !== confirmPassword) {
          alert('⚠️ 系統提示：兩次輸入的新密碼不一致，請重新確認！');
          document.getElementById('edit-password-confirm').focus();
          return;
        }

        const currentUsername = localStorage.getItem('username');
        const updateData = {
          name: newName,
          phone: newPhone,
          password: newPassword,
          store_711: newStore,
        };

        const submitBtn = document.querySelector('#profile-update-form button[type="submit"]');
        const originalText = submitBtn.innerText;
        submitBtn.disabled = true;
        submitBtn.innerText = '⏳ 寫入資料庫中...';

        try {
          const response = await window.authFetch(
            `/api/users/${encodeURIComponent(currentUsername)}`,
            {
              method: 'PUT',
              body: JSON.stringify(updateData),
            },
          );

          const result = await response.json();

          if (response.ok && result.status === 'success') {
            localStorage.setItem('name', result.data.name);
            localStorage.setItem('userPhone', result.data.phone);
            localStorage.setItem('userStore', result.data.store_711);
            localStorage.setItem('userStoreChoice', JSON.stringify(result.data.store_711_choice));

            if (newPassword) {
              window.clearAuthSession(false);
              alert('密碼已更新，請重新登入。');
              window.location.href = isInnerPage ? 'login.html' : 'pages/login.html';
              return;
            }
            alert('✅ 個人資料已成功更新！');
            window.location.reload();
          } else {
            alert('⛔ 更新失敗：' + window.apiError(result, '伺服器發生錯誤'));
            if (response.status === 409) picker.refresh();
          }
        } catch (error) {
          console.error('API 錯誤:', error);
          alert('⚠️ 無法連線至伺服器，可能正在喚醒中，請稍候 10~30 秒後重試。');
        } finally {
          submitBtn.disabled = false;
          submitBtn.innerText = originalText;
        }
      });
    }
  }

  const menuToggle = document.querySelector('.menu-toggle');
  const navMenu = document.querySelector('.nav-menu');
  if (menuToggle) {
    menuToggle.addEventListener('click', () => {
      if (navMenu) navMenu.classList.toggle('active');
    });
  }

  const logoutBtn = document.getElementById('logout-btn');
  if (logoutBtn) {
    logoutBtn.addEventListener('click', function (e) {
      e.preventDefault();
      const confirmLogout = confirm(
        '⚠️ 系統提示：確定要登出系統並清空目前的購物車嗎？',
      );
      if (confirmLogout) {
        window.clearAuthSession(true);
        alert('🚪 系統已安全登出，資料已從瀏覽器清除。');
        window.location.href = isInnerPage ? '../index.html' : 'index.html';
      }
    });
  }

  const searchForm = document.getElementById('search-form');
  if (searchForm) {
    searchForm.addEventListener('submit', function (e) {
      e.preventDefault();
      const searchInput = this.querySelector('input');
      const keyword = searchInput.value.trim();

      if (keyword) {
        const dest = isInnerPage ? 'products.html' : 'pages/products.html';
        window.location.href = `${dest}?search=${encodeURIComponent(keyword)}`;
      }
    });
  }
}

document.addEventListener('DOMContentLoaded', loadHeader);
