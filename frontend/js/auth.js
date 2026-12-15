// frontend/js/auth.js

let currentCaptcha = '';

function generateCaptcha() {
  const chars = '0123456789';
  let captcha = '';
  for (let i = 0; i < 4; i++) {
    captcha += chars[Math.floor(Math.random() * chars.length)];
  }
  return captcha;
}

function refreshCaptcha() {
  const captchaDisplay = document.getElementById('captcha-code');
  if (captchaDisplay) {
    currentCaptcha = generateCaptcha();
    captchaDisplay.innerText = currentCaptcha;
  }
}

function bindEyeToggle(btnId, inputId) {
  const btn = document.getElementById(btnId);
  const input = document.getElementById(inputId);
  if (btn && input) {
    btn.addEventListener('click', function () {
      if (input.type === 'password') {
        input.type = 'text';
        this.innerText = '🙈';
      } else {
        input.type = 'password';
        this.innerText = '👁️';
      }
    });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  bindEyeToggle('togglePassword', 'password');
  bindEyeToggle('toggleRegPassword', 'reg-password');
  bindEyeToggle('toggleRegPasswordConfirm', 'reg-password-confirm');
  bindEyeToggle('toggleForgotNewPwd', 'forgot-new-password');
  bindEyeToggle('toggleForgotConfirmPwd', 'forgot-confirm-password');

  const captchaRefreshBtn = document.getElementById('refresh-captcha');
  if (captchaRefreshBtn) {
    refreshCaptcha();
    captchaRefreshBtn.addEventListener('click', refreshCaptcha);
  }

  // ==========================================
  // 註冊邏輯
  // ==========================================
  const registerForm = document.getElementById('register-form');
  if (registerForm) {
    const picker = window.createStorePicker('reg-store');
    const email = document.getElementById('reg-email');
    const code = document.getElementById('reg-code');
    const send = document.getElementById('reg-send-code');
    const status = document.getElementById('reg-code-status');
    const retry = document.getElementById('reg-retry');
    const submit = registerForm.querySelector('button[type="submit"]');
    async function loadVerification() {
      retry.hidden = true;
      status.dataset.error = 'false';
      status.textContent = '正在確認信箱服務…';
      try {
        const response = await fetch(window.KCG_CONFIG.API_BASE + '/api/config/public');
        const result = await response.json();
        if (response.status === 404) {
          status.textContent = '註冊服務正在更新，請稍後重新連線。舊會員仍可登入。';
          status.dataset.error = 'true';
          retry.hidden = false;
          return;
        }
        if (!response.ok || typeof result.email_verification_enabled !== 'boolean') throw new Error();
        const required = result.email_verification_enabled;
        if (required && !result.email_available) {
          status.textContent = '驗證信服務尚未啟用，暫時無法註冊。既有會員仍可登入。';
          status.dataset.error = 'true';
          retry.hidden = false;
          return;
        }
        document.getElementById('reg-verification').hidden = !required;
        code.disabled = !required;
        code.required = required;
        status.textContent = required ? '請先寄送驗證碼，再輸入信中 6 位數字。' : '';
        submit.disabled = false;
      } catch {
        status.textContent = '暫時無法確認信箱服務，請稍後重新連線。';
        status.dataset.error = 'true';
        retry.hidden = false;
      }
    }
    retry.addEventListener('click', loadVerification);
    loadVerification();
    email.addEventListener('input', () => { code.value = ''; });
    send.addEventListener('click', async () => {
      if (!email.reportValidity()) return;
      email.readOnly = true;
      const ok = await window.requestEmailCode(send, status, () =>
        fetch(window.KCG_CONFIG.API_BASE + '/api/send-register-code', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: email.value.trim() }),
        }),
      );
      email.readOnly = false;
      if (ok) {
        code.value = '';
        code.focus();
      }
    });
    registerForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      if (submit.disabled) return;

      const password = document.getElementById('reg-password').value;
      const confirmPassword = document.getElementById('reg-password-confirm').value;

      if (password !== confirmPassword) {
        alert('⚠️ 錯誤：兩次輸入的密碼不一致，請重新確認！');
        return;
      }

      const store = picker.value();
      if (!store) return;
      const userData = {
        username: document.getElementById('reg-username').value.trim(),
        password: password,
        name: document.getElementById('reg-name').value.trim(),
        phone: document.getElementById('reg-phone').value.trim(),
        email: email.value.trim(),
        email_code: code.value.trim(),
        store_711: store,
      };

      const submitBtn = document.querySelector('#register-form button[type="submit"]');
      const originalText = submitBtn.innerText;
      submitBtn.disabled = true;
      submitBtn.innerText = '⏳ 伺服器連線中...';

      try {
        const response = await fetch(`${window.KCG_CONFIG.API_BASE}/api/register`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(userData),
        });

        const result = await response.json();

        if (response.ok && result.status === 'success') {
          alert(result.message + '\n\n系統即將引導您前往登入畫面...');
          window.location.href = 'login.html';
        } else {
          const detail = Array.isArray(result.detail)
            ? result.detail.map((d) => d.msg).join('\n')
            : result.detail;
          alert('⛔ 註冊失敗：' + (detail || '伺服器發生錯誤'));
          if (response.status === 409 && detail?.includes('門市')) picker.refresh();
        }
      } catch (error) {
        console.error('API 錯誤:', error);
        alert('⚠️ 無法連線至伺服器，免費方案可能正在喚醒中，請稍後再試。');
      } finally {
        submitBtn.disabled = false;
        submitBtn.innerText = originalText;
      }
    });
  }

  // ==========================================
  // 登入邏輯 (取得 JWT Token)
  // ==========================================
  const loginForm = document.getElementById('login-form');
  if (loginForm) {
    const nextTarget = new URLSearchParams(window.location.search).get('next');
    if (nextTarget === 'admin') {
      document.getElementById('login-title').textContent = '請使用賣家帳號登入商品與庫存管理';
    }
    loginForm.addEventListener('submit', async function (e) {
      e.preventDefault();

      const captchaInput = document.getElementById('captcha-input');
      if (captchaInput && captchaInput.value !== currentCaptcha) {
        alert('⚠️ 驗證碼輸入錯誤，請重新輸入！');
        captchaInput.value = '';
        refreshCaptcha();
        return;
      }

      const loginData = {
        username: document.getElementById('username').value.trim(),
        password: document.getElementById('password').value,
      };

      const submitBtn = document.querySelector('#login-form button[type="submit"]');
      const originalText = submitBtn.innerText;
      submitBtn.disabled = true;
      submitBtn.innerText = '⏳ 身份核對中...';

      try {
        const response = await fetch(`${window.KCG_CONFIG.API_BASE}/api/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(loginData),
        });

        const result = await response.json();

        if (response.ok && result.status === 'success' && result.token) {
          const userData = result.data;

          localStorage.setItem('authToken', result.token);
          localStorage.setItem('isLoggedIn', 'true');
          localStorage.setItem('username', userData.username);
          localStorage.setItem('userRole', userData.role || 'user');
          localStorage.setItem('name', userData.name || '');
          localStorage.setItem('userStore', userData.store_711 || '');
          localStorage.setItem('userStoreChoice', JSON.stringify(userData.store_711_choice || null));
          localStorage.setItem('userPhone', userData.phone || '');
          localStorage.setItem('userEmail', userData.email || '');
          localStorage.setItem('emailVerified', String(userData.email_verified === true));

          const displayName = userData.name || userData.username;
          if (userData.role === 'admin' && nextTarget !== 'checkout') {
            window.location.href = 'admin.html';
          } else if (nextTarget === 'admin') {
            window.clearAuthSession(false);
            alert('此帳號沒有後台權限，請使用賣家帳號登入。');
            document.getElementById('password').value = '';
            captchaInput.value = '';
            refreshCaptcha();
          } else {
            alert(`登入成功，歡迎 [ ${displayName} ] 加入 KCG 總部。`);
            window.location.href = nextTarget === 'checkout' ? 'checkout.html' : '../index.html';
          }
        } else {
          alert('⛔ 登入失敗：' + window.apiError(result, '帳號或密碼錯誤'));
          document.getElementById('password').value = '';

          if (captchaInput) {
            captchaInput.value = '';
            refreshCaptcha();
          }
        }
      } catch (error) {
        console.error('API 錯誤:', error);
        alert('⚠️ 無法連線至伺服器，免費方案可能正在喚醒中，請稍候再試。');
      } finally {
        submitBtn.disabled = false;
        submitBtn.innerText = originalText;
      }
    });
  }

  // ==========================================
  // 忘記密碼系統 (後端驗證碼 API)
  // ==========================================
  const forgotPwdForm = document.getElementById('forgot-password-form');
  if (forgotPwdForm) {
    const sendCodeBtn = document.getElementById('send-code-btn');
    const forgotUsername = document.getElementById('forgot-username');
    const forgotEmail = document.getElementById('forgot-email');
    const forgotCode = document.getElementById('forgot-code');
    const newPwd = document.getElementById('forgot-new-password');
    const confirmPwd = document.getElementById('forgot-confirm-password');
    const submitBtn = document.getElementById('reset-password-submit');
    const toggleNewBtn = document.getElementById('toggleForgotNewPwd');
    const toggleConfirmBtn = document.getElementById('toggleForgotConfirmPwd');

    const status = document.getElementById('forgot-code-status');
    sendCodeBtn.onclick = async function () {
      if (!forgotUsername.reportValidity() || !forgotEmail.reportValidity()) return;
      const ok = await window.requestEmailCode(sendCodeBtn, status, () =>
        fetch(window.KCG_CONFIG.API_BASE + '/api/forgot-password', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            username: forgotUsername.value.trim(),
            email: forgotEmail.value.trim(),
          }),
        }),
      );
      if (ok) {
        [forgotCode, newPwd, confirmPwd, submitBtn, toggleNewBtn, toggleConfirmBtn]
          .forEach((el) => { el.disabled = false; });
        forgotCode.value = '';
        forgotCode.focus();
      }
    };

    forgotPwdForm.onsubmit = async function (e) {
      e.preventDefault();

      if (newPwd.value !== confirmPwd.value) {
        alert('⚠️ 兩次輸入的新密碼不一致，請重新確認！');
        confirmPwd.focus();
        return;
      }

      submitBtn.disabled = true;
      const origText = submitBtn.innerText;
      submitBtn.innerText = '⏳ 驗證並重設中...';

      try {
        const res = await fetch(`${window.KCG_CONFIG.API_BASE}/api/reset-password`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            username: forgotUsername.value.trim(),
            code: forgotCode.value.trim(),
            new_password: newPwd.value,
          }),
        });
        const result = await res.json();

        if (res.ok && result.status === 'success') {
          window.clearAuthSession(false);
          alert('🎉 ' + result.message);
          const modal = bootstrap.Modal.getInstance(
            document.getElementById('forgotPasswordModal'),
          );
          if (modal) modal.hide();
          window.location.reload();
        } else {
          alert('⛔ 重設失敗：' + (result.detail || '驗證碼無效'));
        }
      } catch (err) {
        console.error(err);
        alert('⚠️ 無法連線至伺服器，請稍後再試。');
      } finally {
        submitBtn.disabled = false;
        submitBtn.innerText = origText;
      }
    };
  }
});
