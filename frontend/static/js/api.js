(function () {
  "use strict";

  const state = { csrfToken: null };

  function buildUrl(path, query) {
    const base = (window.APP_CONFIG && window.APP_CONFIG.apiBase) || "";
    let url = base + path;
    if (query) {
      const params = new URLSearchParams();
      Object.keys(query).forEach(function (key) {
        const value = query[key];
        if (value !== undefined && value !== null && value !== "") {
          params.set(key, String(value));
        }
      });
      const qs = params.toString();
      if (qs) {
        url += "?" + qs;
      }
    }
    return url;
  }

  async function request(method, path, options) {
    const opts = options || {};
    const headers = { Accept: "application/json" };
    if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (method !== "GET" && state.csrfToken) {
      headers["X-CSRF-Token"] = state.csrfToken;
    }
    let resp;
    try {
      resp = await fetch(buildUrl(path, opts.query), {
        method: method,
        headers: headers,
        credentials: "same-origin",
        body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      });
    } catch (networkError) {
      const err = new Error("无法连接服务器，请检查后端是否已启动");
      err.code = 0;
      throw err;
    }
    let payload = null;
    try {
      payload = await resp.json();
    } catch (parseError) {
      payload = null;
    }
    if (!resp.ok || !payload || payload.code !== 0) {
      const message =
        payload && payload.message ? payload.message : "请求失败（HTTP " + resp.status + "）";
      const err = new Error(message);
      err.code = payload ? payload.code : resp.status;
      err.data = payload ? payload.data : null;
      if (
        resp.status === 401 &&
        path.indexOf("/api/auth/login") !== 0 &&
        window.location.pathname !== "/"
      ) {
        window.location.href = "/";
      }
      throw err;
    }
    return payload.data;
  }

  window.API = {
    state: state,
    setCsrf: function (token) {
      state.csrfToken = token || null;
    },
    get: function (path, query) {
      return request("GET", path, { query: query });
    },
    post: function (path, body, query) {
      return request("POST", path, { body: body === undefined ? {} : body, query: query });
    },
    patch: function (path, body) {
      return request("PATCH", path, { body: body === undefined ? {} : body });
    },
    del: function (path) {
      return request("DELETE", path, {});
    },
    loadSession: async function () {
      const me = await request("GET", "/api/auth/me", {});
      state.csrfToken = me.csrf_token;
      return me;
    },
    logout: async function () {
      try {
        await request("POST", "/api/auth/logout", { body: {} });
      } catch (e) {
        /* 会话已失效时直接回登录页 */
      }
      state.csrfToken = null;
      window.location.href = "/";
    },
  };

  window.DOM = {
    el: function (tag, attrs, children) {
      const node = document.createElement(tag);
      if (attrs) {
        Object.keys(attrs).forEach(function (key) {
          const value = attrs[key];
          if (value === undefined || value === null || value === false) {
            return;
          }
          if (key === "class") {
            node.className = value;
          } else if (key === "text") {
            node.textContent = value;
          } else if (key.indexOf("on") === 0 && typeof value === "function") {
            node.addEventListener(key.slice(2).toLowerCase(), value);
          } else if (key === "dataset") {
            Object.keys(value).forEach(function (dataKey) {
              node.dataset[dataKey] = value[dataKey];
            });
          } else {
            node.setAttribute(key, value === true ? "" : String(value));
          }
        });
      }
      const list = children === undefined ? [] : Array.isArray(children) ? children : [children];
      list.forEach(function (child) {
        if (child === undefined || child === null || child === false) {
          return;
        }
        node.appendChild(
          typeof child === "string" || typeof child === "number"
            ? document.createTextNode(String(child))
            : child
        );
      });
      return node;
    },
    clear: function (node) {
      while (node.firstChild) {
        node.removeChild(node.firstChild);
      }
      return node;
    },
    showMessage: function (node, text, kind) {
      node.textContent = text || "";
      node.className = "msg" + (kind ? " msg-" + kind : "");
    },
    fmtTime: function (value) {
      if (!value) {
        return "—";
      }
      const date = new Date(value);
      if (isNaN(date.getTime())) {
        return value;
      }
      const pad = function (n) {
        return n < 10 ? "0" + n : "" + n;
      };
      return (
        date.getFullYear() +
        "-" +
        pad(date.getMonth() + 1) +
        "-" +
        pad(date.getDate()) +
        " " +
        pad(date.getHours()) +
        ":" +
        pad(date.getMinutes()) +
        ":" +
        pad(date.getSeconds())
      );
    },
  };

  window.BADGES = {
    parcelStatus: function (status) {
      const map = {
        WAITING: ["待取件", "badge-waiting"],
        PICKED_UP: ["已取件", "badge-picked"],
        RETURNED: ["已退回", "badge-returned"],
      };
      return map[status] || [status, ""];
    },
    exceptionStatus: function (status) {
      const map = {
        OPEN: ["未解决", "badge-open"],
        RESOLVED: ["已解决", "badge-resolved"],
      };
      return map[status] || [status, ""];
    },
    exceptionType: function (type) {
      const map = {
        DAMAGED: "包装破损",
        INFO_ERROR: "信息有误",
        MISPLACED: "货位错放",
        OTHER: "其他",
      };
      return map[type] || type;
    },
    eventType: function (type) {
      const map = {
        INBOUND: "入库",
        PICKUP: "取件",
        RETURN: "退回",
        EXCEPTION_OPEN: "登记异常",
        EXCEPTION_RESOLVE: "解决异常",
      };
      return map[type] || type;
    },
    auditAction: function (action) {
      const map = {
        LOGIN: "登录",
        LOGOUT: "退出",
        PICKUP_VERIFY_FAIL: "取件核验失败",
        PERMISSION_DENIED: "越权拒绝",
        PICKUP: "取件",
        RETURN: "退回",
        EXCEPTION_RESOLVE: "解决异常",
      };
      return map[action] || action;
    },
    auditResult: function (result) {
      const map = { SUCCESS: "成功", DENIED: "拒绝", FAILED: "失败" };
      return map[result] || result;
    },
    role: function (role) {
      const map = { CUSTOMER: "普通用户", STAFF: "工作人员", ADMIN: "管理员" };
      return map[role] || role;
    },
  };
})();
