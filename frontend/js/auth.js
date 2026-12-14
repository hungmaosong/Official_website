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
    registerForm.addEventListener('submit', async function (e) {
      e.preventDefault();

      const password = document.getElementById('reg-password').value;
      const confirmPassword = document.getElementById('reg-password-confirm').value;

      if (password !== confirmPassword) {
        alert('⚠️ 錯誤：兩次輸入的密碼不一致，請重新確認！');
        return;
      }

      const userData = {
        username: document.getElementById('reg-username').value.trim(),
        password: password,
        name: document.getElementById('reg-name').value.trim(),
        phone: document.getElementById('reg-phone').value.trim(),
        email: document.getElementById('reg-email').value.trim(),
        store_711: document.getElementById('reg-store').value.trim(),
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
          localStorage.setItem('userPhone', userData.phone || '');
          localStorage.setItem('userEmail', userData.email || '');

          const displayName = userData.name || userData.username;
          const urlParams = new URLSearchParams(window.location.search);
          const nextTarget = urlParams.get('next');

          if (userData.role === 'admin' && !nextTarget) {
            alert(
              `歡迎回來，指揮官 [ ${displayName} ]。\n系統已解除最高權限限制。`,
            );
            window.location.href = 'admin.html';
          } else {
            alert(`登入成功，歡迎 [ ${displayName} ] 加入 KCG 總部。`);
            window.location.href = nextTarget === 'checkout' ? 'checkout.html' : '../index.html';
          }
        } else {
          alert('⛔ 驗證失敗：' + (result.detail || '帳號或密碼錯誤'));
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

    let timer = null;

    sendCodeBtn.onclick = async function () {
      const userVal = forgotUsername.value.trim();
      const emailVal = forgotEmail.value.trim();

      if (!userVal || !emailVal) {
        alert('⚠️ 請先輸入帳號與註冊時的電子信箱！');
        return;
      }

      sendCodeBtn.disabled = true;
      sendCodeBtn.textContent = '發送中...';

      try {
        const res = await fetch(`${window.KCG_CONFIG.API_BASE}/api/forgot-password`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username: userVal, email: emailVal }),
        });
        const result = await res.json();

        if (!res.ok) {
          alert('⛔ ' + (result.detail || '無法發送驗證碼'));
          sendCodeBtn.disabled = false;
          sendCodeBtn.textContent = '發送驗證碼';
          return;
        }

        if (result.dev_code) {
          alert(`📧 【開發模式測試驗證碼】\n\n您的驗證碼為：${result.dev_code}`);
        } else {
          alert(`📧 ${result.message}`);
        }

        forgotCode.disabled = false;
        newPwd.disabled = false;
        confirmPwd.disabled = false;
        submitBtn.disabled = false;
        if (toggleNewBtn) toggleNewBtn.disabled = false;
        if (toggleConfirmBtn) toggleConfirmBtn.disabled = false;

        let countdown = 60;
        sendCodeBtn.textContent = `已發送 (${countdown}s)`;
        if (timer) clearInterval(timer);
        timer = setInterval(() => {
          countdown--;
          if (countdown > 0) {
            sendCodeBtn.textContent = `已發送 (${countdown}s)`;
          } else {
            clearInterval(timer);
            sendCodeBtn.disabled = false;
            sendCodeBtn.textContent = '重寄驗證碼';
          }
        }, 1000);
      } catch (err) {
        console.error(err);
        alert('⚠️ 無法連線至伺服器，請稍後再試。');
        sendCodeBtn.disabled = false;
        sendCodeBtn.textContent = '發送驗證碼';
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
