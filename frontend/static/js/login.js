(function () {
  "use strict";

  const form = document.getElementById("login-form");
  const msg = document.getElementById("login-msg");
  const btn = document.getElementById("login-btn");
  const usernameInput = document.getElementById("username");
  const passwordInput = document.getElementById("password");

  function targetFor(role) {
    return role === "CUSTOMER" ? "/customer.html" : "/staff.html";
  }

  API.loadSession()
    .then(function (me) {
      window.location.href = targetFor(me.role);
    })
    .catch(function () {
      /* 未登录时停留在登录页 */
    });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    DOM.showMessage(msg, "", "");
    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    if (!username || !password) {
      DOM.showMessage(msg, "请输入用户名和口令", "error");
      return;
    }
    btn.disabled = true;
    try {
      const data = await API.post("/api/auth/login", { username: username, password: password });
      API.setCsrf(data.csrf_token);
      window.location.href = targetFor(data.role);
    } catch (err) {
      DOM.showMessage(msg, err.message, "error");
      btn.disabled = false;
    }
  });
})();
