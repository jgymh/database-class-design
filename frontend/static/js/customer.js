(function () {
  "use strict";

  const el = DOM.el;
  const listNode = document.getElementById("parcel-list");
  const pageMsg = document.getElementById("page-msg");
  const listNote = document.getElementById("list-note");
  const tabNode = document.getElementById("status-tabs");
  const modalRoot = document.getElementById("modal-root");
  let currentStatus = "ALL";

  function statusBadge(status) {
    const info = BADGES.parcelStatus(status);
    return el("span", { class: "badge " + info[1], text: info[0] });
  }

  function renderStats(items) {
    const count = function (status) {
      return items.filter(function (item) {
        return item.status === status;
      }).length;
    };
    document.getElementById("stat-waiting").textContent = String(count("WAITING"));
    document.getElementById("stat-picked").textContent = String(count("PICKED_UP"));
    document.getElementById("stat-returned").textContent = String(count("RETURNED"));
    document.getElementById("stat-total").textContent = String(items.length);
  }

  function renderCard(item) {
    const top = el("div", { class: "parcel-card-top" }, [
      el("div", null, [
        el("div", { class: "muted small", text: item.company_name }),
        el("div", { class: "tracking", text: item.tracking_no }),
      ]),
      el("div", null, [
        statusBadge(item.status),
        item.has_open_exception
          ? el("span", { class: "badge badge-open", text: "异常处理中" })
          : null,
      ]),
    ]);

    const rows = [
      ["入库时间", DOM.fmtTime(item.arrived_at)],
      ["货位", "区域 " + item.area_id + " · " + item.slot_no + " 号"],
    ];
    if (item.picked_up_at) {
      rows.push(["取件时间", DOM.fmtTime(item.picked_up_at)]);
    }
    const kv = el(
      "dl",
      { class: "kv" },
      rows
        .map(function (pair) {
          return [el("dt", { text: pair[0] }), el("dd", { text: pair[1] })];
        })
        .reduce(function (acc, cur) {
          return acc.concat(cur);
        }, [])
    );

    const children = [top, kv];

    if (item.status === "WAITING" && item.pickup_code) {
      children.push(
        el("div", { class: "pickup-box" }, [
          el("div", null, [
            el("div", { class: "small muted", text: "取件码（到驿站报出此码）" }),
            el("div", { class: "pickup-code", text: item.pickup_code }),
          ]),
          item.has_open_exception
            ? el("span", { class: "badge badge-open", text: "暂不能取件" })
            : null,
        ])
      );
    } else if (item.status === "PICKED_UP") {
      children.push(el("div", { class: "msg msg-success", text: "包裹已取件，感谢使用。" }));
    } else if (item.status === "RETURNED") {
      children.push(el("div", { class: "msg msg-warning", text: "包裹已退回快递公司。" }));
    }

    children.push(
      el(
        "div",
        { class: "row-actions" },
        el("button", {
          class: "btn btn-ghost btn-sm",
          type: "button",
          text: "查看详情",
          onclick: function () {
            openDetail(item.parcel_id);
          },
        })
      )
    );

    return el("article", { class: "parcel-card" }, children);
  }

  function renderList(items) {
    DOM.clear(listNode);
    listNote.textContent = "共 " + items.length + " 件";
    if (!items.length) {
      listNode.appendChild(el("div", { class: "empty", text: "暂无符合条件的包裹" }));
      return;
    }
    items.forEach(function (item) {
      listNode.appendChild(renderCard(item));
    });
  }

  async function loadList() {
    DOM.showMessage(pageMsg, "", "");
    try {
      const query = currentStatus === "ALL" ? {} : { status: currentStatus };
      const data = await API.get("/api/me/parcels", query);
      renderList(data.items);
    } catch (err) {
      DOM.showMessage(pageMsg, err.message, "error");
      renderList([]);
    }
  }

  async function refreshAll() {
    try {
      const data = await API.get("/api/me/parcels");
      renderStats(data.items);
    } catch (err) {
      DOM.showMessage(pageMsg, err.message, "error");
    }
    await loadList();
  }

  function closeModal() {
    DOM.clear(modalRoot);
  }

  function openModal(title, bodyNodes) {
    const box = el("div", { class: "modal-box" }, [
      el("div", { class: "modal-head" }, [
        el("h2", { text: title }),
        el("button", {
          class: "btn btn-ghost btn-sm",
          type: "button",
          text: "关闭",
          onclick: closeModal,
        }),
      ]),
    ]);
    bodyNodes.forEach(function (node) {
      box.appendChild(node);
    });
    const backdrop = el("div", { class: "modal-backdrop" }, box);
    backdrop.addEventListener("click", function (event) {
      if (event.target === backdrop) {
        closeModal();
      }
    });
    DOM.clear(modalRoot);
    modalRoot.appendChild(backdrop);
  }

  async function openDetail(parcelId) {
    try {
      const d = await API.get("/api/me/parcels/" + parcelId);
      const kvRows = [
        ["快递公司", d.company_name],
        ["运单号", d.tracking_no],
        ["收件人", d.customer_name],
        ["手机号", d.masked_phone],
        ["状态", BADGES.parcelStatus(d.status)[0]],
        ["入库时间", DOM.fmtTime(d.arrived_at)],
        ["货位", "区域 " + d.area_id + " · " + d.slot_no + " 号"],
      ];
      if (d.pickup_code) {
        kvRows.push(["取件码", d.pickup_code]);
      }
      if (d.picked_up_at) {
        kvRows.push(["取件时间", DOM.fmtTime(d.picked_up_at)]);
        if (d.handled_by_name) {
          kvRows.push(["经办人员", d.handled_by_name]);
        }
      }
      const nodes = [];
      nodes.push(
        el(
          "dl",
          { class: "kv" },
          kvRows
            .map(function (pair) {
              return [el("dt", { text: pair[0] }), el("dd", { text: String(pair[1]) })];
            })
            .reduce(function (acc, cur) {
              return acc.concat(cur);
            }, [])
        )
      );

      nodes.push(el("h3", { text: "异常记录" }));
      if (d.exceptions.length) {
        const excTable = el("table", { class: "data" }, [
          el("thead", null, el("tr", null, [
            el("th", { text: "类型" }),
            el("th", { text: "说明" }),
            el("th", { text: "状态" }),
            el("th", { text: "登记时间" }),
            el("th", { text: "处理结果" }),
          ])),
        ]);
        const tbody = el("tbody");
        d.exceptions.forEach(function (exc) {
          const st = BADGES.exceptionStatus(exc.status);
          tbody.appendChild(
            el("tr", null, [
              el("td", { text: BADGES.exceptionType(exc.exception_type) }),
              el("td", { text: exc.description }),
              el("td", null, el("span", { class: "badge " + st[1], text: st[0] })),
              el("td", { class: "nowrap", text: DOM.fmtTime(exc.reported_at) }),
              el("td", { text: exc.resolution || "—" }),
            ])
          );
        });
        excTable.appendChild(tbody);
        nodes.push(el("div", { class: "table-wrap" }, excTable));
      } else {
        nodes.push(el("p", { class: "muted", text: "无异常记录" }));
      }

      nodes.push(el("h3", { text: "流转时间线" }));
      if (d.events.length) {
        const list = el("ul", { class: "timeline" });
        d.events.forEach(function (ev) {
          const parts = [BADGES.eventType(ev.event_type)];
          if (ev.before_status || ev.after_status) {
            const before = ev.before_status ? BADGES.parcelStatus(ev.before_status)[0] : "—";
            const after = ev.after_status ? BADGES.parcelStatus(ev.after_status)[0] : "—";
            parts.push(before + " → " + after);
          }
          list.appendChild(
            el("li", null, [
              el("div", { text: parts.join(" · ") }),
              el("div", { class: "small muted", text: DOM.fmtTime(ev.occurred_at) }),
              ev.remark ? el("div", { class: "small", text: "备注：" + ev.remark }) : null,
            ])
          );
        });
        nodes.push(list);
      } else {
        nodes.push(el("p", { class: "muted", text: "暂无事件记录" }));
      }

      openModal("包裹详情 #" + d.parcel_id, nodes);
    } catch (err) {
      DOM.showMessage(pageMsg, err.message, "error");
    }
  }

  tabNode.addEventListener("click", function (event) {
    const btn = event.target.closest(".tab");
    if (!btn) {
      return;
    }
    Array.prototype.forEach.call(tabNode.querySelectorAll(".tab"), function (node) {
      node.classList.toggle("active", node === btn);
    });
    currentStatus = btn.dataset.status;
    loadList();
  });

  document.getElementById("logout-btn").addEventListener("click", function () {
    API.logout();
  });

  API.loadSession()
    .then(function (me) {
      if (me.role !== "CUSTOMER") {
        window.location.href = "/staff.html";
        return;
      }
      document.getElementById("user-name").textContent = me.display_name + "（" + me.username + "）";
      document.getElementById("user-role").textContent = BADGES.role(me.role);
      refreshAll();
    })
    .catch(function () {
      /* 401 已在 api.js 中跳转登录页 */
    });
})();
