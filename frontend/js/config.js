// frontend/js/config.js
// 共用設定、XSS 防護、JWT 驗證請求與圖片 WebP 壓縮 / Cloudinary 圖床工具

(function () {
  const isLocalHost =
    window.location.hostname === 'localhost' ||
    window.location.hostname === '127.0.0.1';

  const defaultApiBase = isLocalHost
    ? 'http://127.0.0.1:8000'
    : 'https://kcg-api.onrender.com';

  window.KCG_CONFIG = {
    API_BASE: isLocalHost && window.location.port === '8000'
      ? window.location.origin
      : localStorage.getItem('kcgApiBaseOverride') || defaultApiBase,
    // 若已申請免費 Cloudinary 圖床，可填在此處或於管理員後台設定
    CLOUDINARY_CLOUD_NAME: '',
    CLOUDINARY_UPLOAD_PRESET: '',
  };

  window.escapeHTML = function (value) {
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  };

  window.safeImageSrc = function (src, isInnerPage) {
    const fallback = isInnerPage
      ? '../assets/images/logo.png'
      : './assets/images/logo.png';
    if (!src || typeof src !== 'string') return fallback;
    const trimmed = src.trim();
    if (
      trimmed.startsWith('http://') ||
      trimmed.startsWith('https://') ||
      trimmed.startsWith('data:image/')
    ) {
      return trimmed;
    }
    if (trimmed.startsWith('../') || trimmed.startsWith('./') || trimmed.startsWith('/')) {
      return isInnerPage ? trimmed : trimmed.replace(/^\.\.\//, './');
    }
    return fallback;
  };

  window.clearAuthSession = function (clearCart = false) {
    const keys = [
      'authToken',
      'isLoggedIn',
      'username',
      'userRole',
      'name',
      'userStore',
      'userStoreChoice',
      'userPhone',
      'userEmail',
      'emailVerified',
      'userRealName',
      'lastActiveAdminTab',
    ];
    if (clearCart) keys.push('techCart');
    keys.forEach((k) => localStorage.removeItem(k));
  };

  window.authFetch = async function (pathOrUrl, options = {}) {
    const url = pathOrUrl.startsWith('http')
      ? pathOrUrl
      : `${window.KCG_CONFIG.API_BASE}${pathOrUrl}`;
    const token = localStorage.getItem('authToken');
    const headers = Object.assign({}, options.headers || {});

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    if (
      options.body &&
      !(options.body instanceof FormData) &&
      !headers['Content-Type']
    ) {
      headers['Content-Type'] = 'application/json';
    }

    const response = await fetch(url, Object.assign({}, options, { headers }));
    if (response.status === 401 && token) {
      window.clearAuthSession(false);
    }
    return response;
  };

  window.apiError = function (result, fallback) {
    const detail = result?.detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg).join('、');
    return detail || fallback;
  };

  // Shared delivery feedback and retry timer. The server enforces its own limits.
  window.requestEmailCode = async function (button, status, request) {
    button.disabled = true;
    button.textContent = '寄送中…';
    status.dataset.error = 'false';
    status.textContent = '';
    try {
      const response = await request();
      const result = await response.json();
      if (!response.ok) {
        status.textContent = window.apiError(result, '無法寄出驗證碼，請稍後再試。');
        status.dataset.error = 'true';
        return false;
      }
      status.textContent = result.dev_code
        ? '本機測試碼 ' + result.dev_code
        : result.message + ' 若未收到，請查看垃圾郵件。';
      const until = Date.now() + 60000;
      const update = () => {
        const seconds = Math.ceil((until - Date.now()) / 1000);
        if (seconds > 0) {
          button.textContent = seconds + ' 秒後重寄';
          setTimeout(update, 1000);
        } else {
          button.disabled = false;
          button.textContent = '重寄驗證碼';
        }
      };
      update();
      return true;
    } catch {
      status.textContent = '無法連線至寄信服務，請稍後再試。';
      status.dataset.error = 'true';
      return false;
    } finally {
      if (status.dataset.error === 'true') {
        button.disabled = false;
        button.textContent = '寄送驗證碼';
      }
    }
  };

  window.updateCartBadge = function () {
    const badge = document.getElementById('nav-cart-count');
    if (!badge) return;
    let cart = [];
    try {
      cart = JSON.parse(localStorage.getItem('techCart')) || [];
    } catch (_) {
      cart = [];
    }
    const count = cart.reduce((sum, item) => sum + (parseInt(item.quantity, 10) || 0), 0);
    badge.textContent = count > 0 ? `(${count})` : '';
  };

  window.compressImageToWebP = function (file, maxWidth = 1000, quality = 0.82) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('讀取圖片失敗'));
      reader.onload = (ev) => {
        const img = new Image();
        img.onerror = () => reject(new Error('無效的圖片格式'));
        img.onload = () => {
          let width = img.width;
          let height = img.height;
          if (width > maxWidth) {
            height = Math.round((height * maxWidth) / width);
            width = maxWidth;
          }
          const canvas = document.createElement('canvas');
          canvas.width = width;
          canvas.height = height;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, width, height);

          const dataUrl = canvas.toDataURL('image/webp', quality);
          canvas.toBlob(
            (blob) => {
              resolve({ blob, dataUrl });
            },
            'image/webp',
            quality,
          );
        };
        img.src = ev.target.result;
      };
      reader.readAsDataURL(file);
    });
  };

  window.uploadProductImage = async function (file) {
    const { blob, dataUrl } = await window.compressImageToWebP(file);
    const cloudName =
      localStorage.getItem('kcgCloudinaryCloudName') ||
      window.KCG_CONFIG.CLOUDINARY_CLOUD_NAME;
    const preset =
      localStorage.getItem('kcgCloudinaryPreset') ||
      window.KCG_CONFIG.CLOUDINARY_UPLOAD_PRESET;

    if (cloudName && preset && blob) {
      const formData = new FormData();
      formData.append('file', blob, `${Date.now()}.webp`);
      formData.append('upload_preset', preset);
      const res = await fetch(
        `https://api.cloudinary.com/v1_1/${encodeURIComponent(cloudName)}/image/upload`,
        { method: 'POST', body: formData },
      );
      const result = await res.json();
      if (!res.ok || !result.secure_url) {
        throw new Error(result.error?.message || 'Cloudinary 上傳失敗');
      }
      return { url: result.secure_url, mode: 'cloudinary' };
    }

    return { url: dataUrl, mode: 'webp_inline' };
  };
})();
