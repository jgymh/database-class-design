(function () {
  "use strict";

  const el = DOM.el;
  const modalRoot = document.getElementById("modal-root");
  const globalMsg = document.getElementById("global-msg");
  const sidebar = document.getElementById("sidebar");
  const sections = Array.prototype.slice.call(document.querySelectorAll(".section"));
  const navButtons = Array.prototype.slice.call(sidebar.querySelectorAll(".nav-btn"));

  let me = null;
  let options = null;
  let selectedPickup = null;
  let pickupItems = [];
  let detailParcelId = null;
  const loaded = {};
  const auditState = { offset: 0, limit: 20, total: 0 };

  function byId(id) {
    return document.getElementById(id);
  }

  function setText(id, value) {
    byId(id).textContent = String(value);
  }

  function badge(text, cls) {
    return el("span", { class: "badge " + cls, text: text });
  }

  function parcelStatusBadge(status) {
    const info = BADGES.parcelStatus(status);
    return badge(info[0], info[1]);
  }

  function excStatusBadge(status) {
    const info = BADGES.exceptionStatus(status);
    return badge(info[0], info[1]);
  }

  function resultBadge(result) {
    const cls = result === "SUCCESS" ? "badge-picked" : result === "DENIED" ? "badge-open" : "badge-returned";
    return badge(BADGES.auditResult(result), cls);
  }

  function activeBadge(isActive) {
    return isActive ? badge("启用", "badge-picked") : badge("停用", "badge-returned");
  }

  function customerTypeLabel(type) {
    return type === "STUDENT" ? "学生" : type === "STAFF_MEMBER" ? "教职工" : type;
  }

  function fmtPercent(value) {
    return value === null || value === undefined ? "—" : String(value) + "%";
  }

  function td(content, cls) {
    return el(
      "td",
      { class: cls || null },
      content === null || content === undefined || content === "" ? "—" : content
    );
  }

  function buildTable(headers, rows, emptyText) {
    if (!rows.length) {
      return el("div", { class: "empty", text: emptyText || "暂无数据" });
    }
    const thead = el(
      "thead",
      null,
      el(
        "tr",
        null,
        headers.map(function (h) {
          return el("th", { text: h });
        })
      )
    );
    const tbody = el("tbody", null, rows);
    return el("div", { class: "table-wrap" }, el("table", { class: "data" }, [thead, tbody]));
  }

  function note(text) {
    return el("p", { class: "muted small mb-12", text: text });
  }

  /* ---------- 弹窗 ---------- */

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

  function field(labelText, control) {
    return el("div", { class: "field" }, [el("label", { text: labelText }), control]);
  }

  function formModal(title, bodyNodes, submitText, onSubmit) {
    const msg = el("div", { class: "msg", role: "alert" });
    const submit = el("button", { class: "btn btn-primary", type: "submit", text: submitText });
    const cancel = el("button", { class: "btn btn-ghost", type: "button", text: "取消", onclick: closeModal });
    const form = el(
      "form",
      { novalidate: true },
      bodyNodes.concat([msg, el("div", { class: "row-actions mt-12" }, [submit, cancel])])
    );
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      DOM.showMessage(msg, "", "");
      submit.disabled = true;
      try {
        await onSubmit();
        closeModal();
      } catch (err) {
        DOM.showMessage(msg, err.message, "error");
        submit.disabled = false;
      }
    });
    openModal(title, [form]);
    const first = form.querySelector("input, select, textarea");
    if (first) {
      first.focus();
    }
    return form;
  }

  function openConfirmModal(title, message, confirmText, onConfirm) {
    const msg = el("div", { class: "msg", role: "alert" });
    const okBtn = el("button", { class: "btn btn-danger", type: "button", text: confirmText });
    const cancel = el("button", { class: "btn btn-ghost", type: "button", text: "取消", onclick: closeModal });
    okBtn.addEventListener("click", async function () {
      DOM.showMessage(msg, "", "");
      okBtn.disabled = true;
      try {
        await onConfirm();
        closeModal();
      } catch (err) {
        DOM.showMessage(msg, err.message, "error");
        okBtn.disabled = false;
      }
    });
    openModal(title, [
      el("p", { text: message }),
      msg,
      el("div", { class: "row-actions mt-12" }, [okBtn, cancel]),
    ]);
  }

  function openExceptionModal(parcelId, onDone) {
    const typeSelect = el("select", { class: "select" }, [
      el("option", { value: "DAMAGED", text: "包装破损" }),
      el("option", { value: "INFO_ERROR", text: "信息有误" }),
      el("option", { value: "MISPLACED", text: "货位错放" }),
      el("option", { value: "OTHER", text: "其他" }),
    ]);
    const desc = el("textarea", {
      class: "textarea",
      rows: 4,
      maxlength: 500,
      placeholder: "请描述异常情况（必填，最多 500 字）",
    });
    formModal(
      "登记异常 · 包裹 #" + parcelId,
      [
        field("异常类型", typeSelect),
        field("异常说明", desc),
        el("p", { class: "muted small", text: "登记后该包裹处于异常处理中，未解决前不能办理取件。" }),
      ],
      "提交登记",
      async function () {
        const description = desc.value.trim();
        if (!description) {
          throw new Error("请填写异常说明");
        }
        await API.post("/api/parcels/" + parcelId + "/exceptions", {
          exception_type: typeSelect.value,
          description: description,
        });
        if (onDone) {
          onDone();
        }
      }
    );
  }

  function openReturnModal(parcelId, label, onDone) {
    const reason = el("textarea", {
      class: "textarea",
      rows: 3,
      maxlength: 200,
      placeholder: "请输入退回原因（必填，最多 200 字）",
    });
    formModal(
      "退回包裹 #" + parcelId + (label ? " · " + label : ""),
      [
        field("退回原因", reason),
        el("p", { class: "muted small", text: "退回后包裹状态变为已退回，占用的货位随之释放。" }),
      ],
      "确认退回",
      async function () {
        const text = reason.value.trim();
        if (!text) {
          throw new Error("请填写退回原因");
        }
        await API.post("/api/parcels/" + parcelId + "/return", { reason: text });
        if (onDone) {
          onDone();
        }
      }
    );
  }

  function openResolveModal(item, onDone) {
    const info = el("p", {
      class: "small",
      text:
        "包裹 #" +
        item.parcel_id +
        "（" +
        item.tracking_no +
        "）· " +
        BADGES.exceptionType(item.exception_type) +
        "：" +
        item.description,
    });
    const input = el("textarea", {
      class: "textarea",
      rows: 3,
      maxlength: 500,
      placeholder: "请输入处理说明（必填，最多 500 字）",
    });
    formModal("解决异常 #" + item.exception_id, [info, field("处理说明", input)], "确认解决", async function () {
      const resolution = input.value.trim();
      if (!resolution) {
        throw new Error("请填写处理说明");
      }
      const result = await API.post("/api/exceptions/" + item.exception_id + "/resolve", {
        resolution: resolution,
      });
      if (onDone) {
        onDone(result);
      }
    });
  }

  function openEditCompanyModal(company, onDone) {
    const nameInput = el("input", {
      class: "input",
      type: "text",
      maxlength: 64,
      value: company.company_name,
    });
    const phoneInput = el("input", {
      class: "input",
      type: "text",
      maxlength: 20,
      value: company.contact_phone || "",
    });
    formModal(
      "编辑快递公司 #" + company.company_id,
      [field("公司名称", nameInput), field("联系电话（可选）", phoneInput)],
      "保存",
      async function () {
        const name = nameInput.value.trim();
        if (!name) {
          throw new Error("请填写公司名称");
        }
        await API.patch("/api/admin/courier_companies/" + company.company_id, {
          company_name: name,
          contact_phone: phoneInput.value.trim() || null,
        });
        if (onDone) {
          onDone();
        }
      }
    );
  }

  function openEditCustomerModal(customer, onDone) {
    const nameInput = el("input", {
      class: "input",
      type: "text",
      maxlength: 64,
      value: customer.name,
    });
    const phoneInput = el("input", {
      class: "input",
      type: "text",
      maxlength: 11,
      placeholder: "留空表示不修改；填写则为 11 位手机号",
    });
    formModal(
      "编辑校园用户 · " + customer.username,
      [
        el("p", { class: "muted small", text: "当前手机号：" + (customer.masked_phone || "—") }),
        field("姓名", nameInput),
        field("手机号", phoneInput),
      ],
      "保存",
      async function () {
        const name = nameInput.value.trim();
        if (!name) {
          throw new Error("请填写姓名");
        }
        const body = { name: name };
        const phone = phoneInput.value.trim();
        if (phone) {
          body.phone = phone;
        }
        await API.patch("/api/admin/customers/" + customer.customer_id, body);
        if (onDone) {
          onDone();
        }
      }
    );
  }

  /* ---------- 下拉选项 ---------- */

  async function loadOptions(force) {
    if (!options || force) {
      options = await API.get("/api/reference/options");
    }
    return options;
  }

  function fillSelect(select, items, placeholder, valueKey, labelFn) {
    const prev = select.value;
    DOM.clear(select);
    if (placeholder !== null) {
      select.appendChild(el("option", { value: "", text: placeholder }));
    }
    items.forEach(function (item) {
      select.appendChild(el("option", { value: String(item[valueKey]), text: labelFn(item) }));
    });
    if (
      prev &&
      Array.prototype.some.call(select.options, function (o) {
        return o.value === prev;
      })
    ) {
      select.value = prev;
    }
  }

  /* ---------- 工作台 ---------- */

  async function loadDashboard() {
    DOM.showMessage(globalMsg, "", "");
    try {
      const o = await API.get("/api/statistics/overview");
      setText("ov-waiting", o.waiting_count);
      setText("ov-today", o.today_inbound);
      setText("ov-overdue", o.overdue_count);
      setText("ov-open-exc", o.open_exception_count);
      setText("ov-picked", o.picked_up_count);
      setText("ov-returned", o.returned_count);
      setText("ov-occupancy", o.occupancy_percent + "%");
      setText("ov-total", o.total_parcels);
    } catch (err) {
      DOM.showMessage(globalMsg, err.message, "error");
      return;
    }
    try {
      const results = await Promise.all([
        API.get("/api/exceptions", { status: "OPEN", limit: 10 }),
        API.get("/api/statistics/overdue"),
      ]);
      renderDashExceptions(results[0].items);
      renderDashOverdue(results[1]);
    } catch (err) {
      DOM.showMessage(globalMsg, err.message, "error");
    }
  }

  function renderDashExceptions(items) {
    const wrap = byId("dash-exceptions");
    DOM.clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无未解决异常" }));
      return;
    }
    const rows = items.map(function (item) {
      const actions = el("div", { class: "row-actions" }, [
        el("button", {
          class: "btn btn-primary btn-sm",
          type: "button",
          text: "解决",
          onclick: function () {
            openResolveModal(item, async function () {
              await loadDashboard();
              if (loaded["sec-exceptions"]) {
                await loadExceptions();
              }
              refreshDetailIfOpen(item.parcel_id);
            });
          },
        }),
        el("button", {
          class: "btn btn-ghost btn-sm",
          type: "button",
          text: "查看包裹",
          onclick: function () {
            goToParcel(item.parcel_id);
          },
        }),
      ]);
      return el("tr", null, [
        td("#" + item.parcel_id, "nowrap"),
        td(item.tracking_no, "nowrap"),
        td(item.company_name),
        td(BADGES.exceptionType(item.exception_type)),
        td(item.description),
        td(item.reported_by_name),
        td(DOM.fmtTime(item.reported_at), "nowrap"),
        td(actions),
      ]);
    });
    wrap.appendChild(
      buildTable(
        ["包裹", "运单号", "快递公司", "类型", "说明", "登记人", "登记时间", "操作"],
        rows
      )
    );
  }

  function renderDashOverdue(data) {
    const wrap = byId("dash-overdue");
    DOM.clear(wrap);
    const items = data.items || [];
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无滞留包裹" }));
      return;
    }
    const shown = items.slice(0, 10);
    wrap.appendChild(
      note("共 " + items.length + " 件滞留包裹" + (items.length > shown.length ? "，仅显示前 10 件" : ""))
    );
    const rows = shown.map(function (item) {
      return el("tr", null, [
        td("#" + item.parcel_id, "nowrap"),
        td(item.company_name),
        td(item.tracking_no, "nowrap"),
        td(item.customer_name),
        td(item.masked_phone, "nowrap"),
        td("区域 " + item.area_id + " · " + item.slot_no + " 号", "nowrap"),
        td(DOM.fmtTime(item.arrived_at), "nowrap"),
        td(String(item.overdue_days) + " 天", "nowrap"),
        td(item.has_open_exception ? badge("异常", "badge-open") : "—"),
        td(
          el("button", {
            class: "btn btn-ghost btn-sm",
            type: "button",
            text: "查看详情",
            onclick: function () {
              goToParcel(item.parcel_id);
            },
          })
        ),
      ]);
    });
    wrap.appendChild(
      buildTable(
        ["包裹", "快递公司", "运单号", "收件人", "手机号", "货位", "入库时间", "滞留", "标记", "操作"],
        rows
      )
    );
  }

  /* ---------- 包裹入库 ---------- */

  async function initInbound() {
    try {
      await loadOptions();
    } catch (err) {
      DOM.showMessage(byId("inbound-msg"), err.message, "error");
      return;
    }
    fillSelect(byId("in-company"), options.companies, "请选择快递公司", "company_id", function (c) {
      return c.company_name;
    });
    fillSelect(byId("in-customer"), options.customers, "请选择收件人", "customer_id", function (c) {
      return "#" + c.customer_id + " " + c.name + "（" + customerTypeLabel(c.customer_type) + "）";
    });
    fillSelect(byId("in-area"), options.areas, "请选择区域", "area_id", function (a) {
      return a.area_name + "（#" + a.area_id + "）";
    });
    fillInboundSlots();
  }

  function fillInboundSlots() {
    const areaSel = byId("in-area");
    const slotSel = byId("in-slot");
    const prev = slotSel.value;
    DOM.clear(slotSel);
    const areaValue = areaSel.value;
    if (!areaValue || !options) {
      slotSel.appendChild(el("option", { value: "", text: "请先选择区域" }));
      return;
    }
    const areaId = Number(areaValue);
    const free = options.slots.filter(function (s) {
      return s.area_id === areaId && s.is_enabled && !s.is_occupied;
    });
    slotSel.appendChild(el("option", { value: "", text: "请选择货位（空闲 " + free.length + " 个）" }));
    free.forEach(function (s) {
      slotSel.appendChild(el("option", { value: s.slot_no, text: s.slot_no + " 号" }));
    });
    if (
      prev &&
      free.some(function (s) {
        return s.slot_no === prev;
      })
    ) {
      slotSel.value = prev;
    }
  }

  function renderInboundResult(d) {
    const wrap = byId("inbound-result");
    DOM.clear(wrap);
    const rows = [
      ["包裹编号", "#" + d.parcel_id],
      ["快递公司", d.company_name],
      ["运单号", d.tracking_no],
      ["收件人", d.customer_name],
      ["货位", "区域 " + d.area_name + " · " + d.slot_no + " 号"],
      ["入库时间", DOM.fmtTime(d.arrived_at)],
    ];
    const kv = el(
      "dl",
      { class: "kv" },
      rows
        .map(function (pair) {
          return [el("dt", { text: pair[0] }), el("dd", { text: String(pair[1]) })];
        })
        .reduce(function (acc, cur) {
          return acc.concat(cur);
        }, [])
    );
    const box = el("div", { class: "pickup-box" }, [
      el("div", null, [
        el("div", { class: "small muted", text: "取件码（仅本次显示，请告知收件人）" }),
        el("div", { class: "pickup-code", text: d.pickup_code }),
      ]),
    ]);
    wrap.appendChild(
      el("div", { class: "stack mt-12" }, [
        el("h3", { text: "入库结果" }),
        kv,
        box,
        el("p", {
          class: "muted small",
          text: "系统仅保存取件码的 HMAC 哈希与 AES-GCM 密文，明文不会再次返回。",
        }),
      ])
    );
  }

  async function submitInbound(event) {
    event.preventDefault();
    const msgNode = byId("inbound-msg");
    const submitBtn = byId("inbound-submit");
    const tracking = byId("in-tracking").value.trim();
    const companyId = byId("in-company").value;
    const customerId = byId("in-customer").value;
    const areaId = byId("in-area").value;
    const slotNo = byId("in-slot").value;
    if (!tracking) {
      DOM.showMessage(msgNode, "请输入运单号", "error");
      return;
    }
    if (!companyId || !customerId || !areaId || !slotNo) {
      DOM.showMessage(msgNode, "请完整选择快递公司、收件人、货位区域与货位", "error");
      return;
    }
    DOM.showMessage(msgNode, "", "");
    submitBtn.disabled = true;
    try {
      const d = await API.post("/api/parcels", {
        company_id: Number(companyId),
        tracking_no: tracking,
        customer_id: Number(customerId),
        area_id: Number(areaId),
        slot_no: slotNo,
      });
      DOM.showMessage(
        msgNode,
        "入库成功：包裹 #" + d.parcel_id + "，取件码 " + d.pickup_code + "（仅本次显示）",
        "success"
      );
      renderInboundResult(d);
      byId("in-tracking").value = "";
      await loadOptions(true);
      await initInbound();
    } catch (err) {
      DOM.showMessage(msgNode, err.message, "error");
    } finally {
      submitBtn.disabled = false;
    }
  }

  /* ---------- 包裹管理 ---------- */

  async function initParcels() {
    try {
      await loadOptions();
    } catch (err) {
      DOM.showMessage(byId("search-msg"), err.message, "error");
    }
    fillSelect(byId("s-company"), options ? options.companies : [], "全部", "company_id", function (c) {
      return c.company_name;
    });
    await runSearch();
  }

  async function runSearch() {
    const msgNode = byId("search-msg");
    const wrap = byId("parcel-table-wrap");
    DOM.showMessage(msgNode, "", "");
    const query = { limit: 100 };
    const companyId = byId("s-company").value;
    const tracking = byId("s-tracking").value.trim();
    const customer = byId("s-customer").value.trim();
    const status = byId("s-status").value;
    if (companyId) {
      query.company_id = companyId;
    }
    if (tracking) {
      query.tracking_no = tracking;
    }
    if (customer) {
      query.customer = customer;
    }
    if (status !== "ALL") {
      query.status = status;
    }
    try {
      const data = await API.get("/api/parcels", query);
      renderParcelTable(wrap, data.items, query.limit);
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
    }
  }

  function renderParcelTable(wrap, items, limit) {
    DOM.clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无符合条件的包裹" }));
      return;
    }
    wrap.appendChild(
      note(
        "共 " +
          items.length +
          " 件" +
          (items.length >= limit ? "（仅显示前 " + limit + " 条，可使用筛选条件缩小范围）" : "")
      )
    );
    const rows = items.map(function (item) {
      const marks = [];
      if (item.has_open_exception) {
        marks.push(badge("异常处理中", "badge-open"));
      }
      if (item.is_overdue) {
        marks.push(badge("滞留", "badge-info"));
      }
      if (!marks.length) {
        marks.push(document.createTextNode("—"));
      }
      return el("tr", null, [
        td("#" + item.parcel_id, "nowrap"),
        td(item.company_name),
        td(item.tracking_no, "nowrap"),
        td(item.customer_name),
        td(item.masked_phone, "nowrap"),
        td("区域 " + item.area_id + " · " + item.slot_no + " 号", "nowrap"),
        td(parcelStatusBadge(item.status), "nowrap"),
        td(DOM.fmtTime(item.arrived_at), "nowrap"),
        td(el("span", null, marks), "nowrap"),
        td(
          el("button", {
            class: "btn btn-ghost btn-sm",
            type: "button",
            text: "查看详情",
            onclick: function () {
              openParcelDetail(item.parcel_id);
            },
          }),
          "nowrap"
        ),
      ]);
    });
    wrap.appendChild(
      buildTable(
        ["编号", "快递公司", "运单号", "收件人", "手机号", "货位", "状态", "入库时间", "标记", "操作"],
        rows
      )
    );
  }

  function openParcelDetail(parcelId, flashText, flashKind) {
    detailParcelId = parcelId;
    const card = byId("parcel-detail-card");
    card.classList.remove("hidden");
    const msgNode = byId("parcel-detail-msg");
    DOM.showMessage(msgNode, "", "");
    return API.get("/api/parcels/" + parcelId)
      .then(function (d) {
        if (detailParcelId !== parcelId) {
          return;
        }
        renderParcelDetail(d);
        if (flashText) {
          DOM.showMessage(msgNode, flashText, flashKind || "success");
        }
      })
      .catch(function (err) {
        DOM.clear(byId("parcel-detail-body"));
        DOM.clear(byId("parcel-detail-actions"));
        DOM.showMessage(msgNode, err.message, "error");
      });
  }

  function refreshDetailIfOpen(parcelId) {
    const card = byId("parcel-detail-card");
    if (detailParcelId === parcelId && !card.classList.contains("hidden")) {
      openParcelDetail(parcelId);
    }
  }

  function goToParcel(parcelId) {
    switchSection("sec-parcels");
    openParcelDetail(parcelId);
  }

  function afterParcelChange(parcelId, text, kind) {
    openParcelDetail(parcelId, text, kind);
    runSearch();
    if (loaded["sec-pickup"]) {
      loadPickupList();
    }
    if (loaded["sec-exceptions"]) {
      loadExceptions();
    }
    if (loaded["sec-returns"]) {
      loadReturns();
    }
  }

  function renderParcelDetail(d) {
    setText("parcel-detail-title", "包裹详情 #" + d.parcel_id);

    const actions = byId("parcel-detail-actions");
    DOM.clear(actions);
    if (d.status === "WAITING") {
      actions.appendChild(
        el("button", {
          class: "btn btn-primary btn-sm",
          type: "button",
          text: "去核验取件",
          onclick: function () {
            goToPickup(d.parcel_id);
          },
        })
      );
      actions.appendChild(
        el("button", {
          class: "btn btn-ghost btn-sm",
          type: "button",
          text: "登记异常",
          onclick: function () {
            openExceptionModal(d.parcel_id, function () {
              afterParcelChange(d.parcel_id, "异常已登记，未解决前不能办理取件", "success");
            });
          },
        })
      );
      actions.appendChild(
        el("button", {
          class: "btn btn-danger btn-sm",
          type: "button",
          text: "退回",
          onclick: function () {
            openReturnModal(d.parcel_id, d.tracking_no, function () {
              afterParcelChange(d.parcel_id, "包裹已退回，货位已释放", "success");
            });
          },
        })
      );
    }
    actions.appendChild(
      el("button", {
        class: "btn btn-ghost btn-sm",
        type: "button",
        text: "刷新",
        onclick: function () {
          openParcelDetail(d.parcel_id);
        },
      })
    );

    const kvRows = [
      ["快递公司", d.company_name],
      ["运单号", d.tracking_no],
      ["收件人", d.customer_name + "（" + customerTypeLabel(d.customer_type) + "）"],
      ["手机号", d.masked_phone],
      ["状态", BADGES.parcelStatus(d.status)[0]],
      ["入库时间", DOM.fmtTime(d.arrived_at)],
      ["货位", "区域 " + d.area_name + "（#" + d.area_id + "）· " + d.slot_no + " 号"],
      ["入库经办", d.received_by_name],
    ];
    if (d.has_open_exception) {
      kvRows.push(["异常提示", "存在未解决异常，暂不能取件"]);
    }
    if (d.is_overdue) {
      kvRows.push([
        "滞留提示",
        "已超过 " + (options ? options.overdue_days : 3) + " 天未取件",
      ]);
    }
    if (d.pickup_record) {
      kvRows.push(["取件时间", DOM.fmtTime(d.pickup_record.picked_up_at)]);
      kvRows.push(["取件经办", d.pickup_record.handled_by_name]);
    }
    const body = byId("parcel-detail-body");
    DOM.clear(body);
    body.appendChild(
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

    body.appendChild(el("h3", { text: "异常记录" }));
    if (d.exceptions.length) {
      const rows = d.exceptions.map(function (exc) {
        return el("tr", null, [
          td("#" + exc.exception_id, "nowrap"),
          td(BADGES.exceptionType(exc.exception_type)),
          td(exc.description),
          td(excStatusBadge(exc.status), "nowrap"),
          td(exc.reported_by_name),
          td(DOM.fmtTime(exc.reported_at), "nowrap"),
          td(exc.resolved_by_name || "—"),
          td(exc.resolved_at ? DOM.fmtTime(exc.resolved_at) : "—", "nowrap"),
          td(exc.resolution || "—"),
        ]);
      });
      body.appendChild(
        buildTable(
          ["编号", "类型", "说明", "状态", "登记人", "登记时间", "处理人", "处理时间", "处理结果"],
          rows
        )
      );
    } else {
      body.appendChild(el("p", { class: "muted", text: "无异常记录" }));
    }

    body.appendChild(el("h3", { text: "流转时间线" }));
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
            el("div", { class: "small muted", text: DOM.fmtTime(ev.occurred_at) + " · " + ev.operated_by_name }),
            ev.remark ? el("div", { class: "small", text: "备注：" + ev.remark }) : null,
          ])
        );
      });
      body.appendChild(list);
    } else {
      body.appendChild(el("p", { class: "muted", text: "暂无事件记录" }));
    }
  }

  /* ---------- 核验取件 ---------- */

  function pickupTargetText(item) {
    return (
      "已选择：包裹 #" +
      item.parcel_id +
      " · " +
      item.company_name +
      " · " +
      item.tracking_no +
      " · " +
      item.customer_name +
      " · 货位 " +
      item.area_name +
      " " +
      item.slot_no +
      " 号" +
      (item.has_open_exception ? "（存在未解决异常，暂不能取件）" : "")
    );
  }

  function resetPickupTarget() {
    DOM.showMessage(byId("pickup-target"), "请从左侧选择待取包裹", "info");
  }

  async function loadPickupList() {
    const listNode = byId("pickup-list");
    try {
      const data = await API.get("/api/parcels", { status: "WAITING", limit: 200 });
      pickupItems = data.items;
      DOM.clear(listNode);
      if (!pickupItems.length) {
        listNode.appendChild(el("div", { class: "empty", text: "暂无待取包裹" }));
      } else {
        pickupItems.forEach(function (item) {
          const children = [
            el("span", {
              text:
                "#" +
                item.parcel_id +
                " · " +
                item.tracking_no +
                " · " +
                item.company_name +
                " · " +
                item.customer_name +
                " · " +
                item.area_name +
                " " +
                item.slot_no +
                " 号",
            }),
          ];
          if (item.has_open_exception) {
            children.push(document.createTextNode(" "));
            children.push(badge("异常", "badge-open"));
          }
          if (item.is_overdue) {
            children.push(document.createTextNode(" "));
            children.push(badge("滞留", "badge-info"));
          }
          const btn = el(
            "button",
            {
              class: "select-item",
              type: "button",
              dataset: { parcelId: String(item.parcel_id) },
              onclick: function () {
                selectPickup(item.parcel_id);
              },
            },
            children
          );
          listNode.appendChild(btn);
        });
      }
      if (selectedPickup) {
        const still = pickupItems.filter(function (p) {
          return p.parcel_id === selectedPickup.parcel_id;
        })[0];
        if (still) {
          selectedPickup = still;
          Array.prototype.forEach.call(listNode.querySelectorAll(".select-item"), function (btn) {
            btn.classList.toggle("active", Number(btn.dataset.parcelId) === still.parcel_id);
          });
          DOM.showMessage(byId("pickup-target"), pickupTargetText(still), "info");
        } else {
          selectedPickup = null;
          resetPickupTarget();
        }
      }
    } catch (err) {
      DOM.showMessage(byId("pickup-msg"), err.message, "error");
    }
  }

  function selectPickup(parcelId) {
    const item = pickupItems.filter(function (p) {
      return p.parcel_id === parcelId;
    })[0];
    if (!item) {
      DOM.showMessage(byId("pickup-msg"), "该包裹当前不在待取列表中", "error");
      return;
    }
    selectedPickup = item;
    Array.prototype.forEach.call(byId("pickup-list").querySelectorAll(".select-item"), function (btn) {
      btn.classList.toggle("active", Number(btn.dataset.parcelId) === parcelId);
    });
    DOM.showMessage(byId("pickup-target"), pickupTargetText(item), "info");
    DOM.showMessage(byId("pickup-msg"), "", "");
    byId("pickup-code-input").focus();
  }

  async function goToPickup(parcelId) {
    switchSection("sec-pickup", true);
    loaded["sec-pickup"] = true;
    await loadPickupList();
    selectPickup(parcelId);
  }

  async function submitPickup(event) {
    event.preventDefault();
    const msgNode = byId("pickup-msg");
    const input = byId("pickup-code-input");
    const submitBtn = byId("pickup-submit");
    if (!selectedPickup) {
      DOM.showMessage(msgNode, "请先在左侧选择待取包裹", "error");
      return;
    }
    const code = input.value.trim();
    if (!/^\d{6}$/.test(code)) {
      DOM.showMessage(msgNode, "取件码应为 6 位数字，请重新输入", "error");
      input.focus();
      return;
    }
    DOM.showMessage(msgNode, "", "");
    submitBtn.disabled = true;
    try {
      const d = await API.post("/api/parcels/" + selectedPickup.parcel_id + "/pickup", {
        pickup_code: code,
      });
      DOM.showMessage(
        msgNode,
        "取件成功：包裹 #" +
          d.parcel_id +
          " 已于 " +
          DOM.fmtTime(d.picked_up_at) +
          " 完成取件，" +
          (d.slot_released ? "货位已释放" : "货位未释放"),
        "success"
      );
      input.value = "";
      selectedPickup = null;
      resetPickupTarget();
      await loadPickupList();
      if (detailParcelId === d.parcel_id) {
        refreshDetailIfOpen(d.parcel_id);
      }
      if (loaded["sec-exceptions"]) {
        loadExceptions();
      }
      if (loaded["sec-returns"]) {
        loadReturns();
      }
    } catch (err) {
      DOM.showMessage(msgNode, err.message, "error");
      input.value = "";
      input.focus();
      if (err.code === 409) {
        selectedPickup = null;
        resetPickupTarget();
        await loadPickupList();
      }
    } finally {
      submitBtn.disabled = false;
    }
  }

  /* ---------- 异常管理 ---------- */

  async function loadExceptions() {
    const msgNode = byId("exc-msg");
    const wrap = byId("exc-table-wrap");
    const filter = byId("exc-filter").value;
    const query = { limit: 100 };
    if (filter !== "ALL") {
      query.status = filter;
    }
    try {
      const data = await API.get("/api/exceptions", query);
      renderExceptionsTable(wrap, data.items);
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  function renderExceptionsTable(wrap, items) {
    DOM.clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无异常记录" }));
      return;
    }
    const rows = items.map(function (item) {
      const ops = el("div", { class: "row-actions" });
      if (item.status === "OPEN") {
        ops.appendChild(
          el("button", {
            class: "btn btn-primary btn-sm",
            type: "button",
            text: "解决",
            onclick: function () {
              openResolveModal(item, async function () {
                const ok = await loadExceptions();
                if (ok) {
                  DOM.showMessage(byId("exc-msg"), "异常 #" + item.exception_id + " 已解决", "success");
                }
                refreshDetailIfOpen(item.parcel_id);
                if (loaded["sec-pickup"]) {
                  loadPickupList();
                }
                if (loaded["sec-returns"]) {
                  loadReturns();
                }
              });
            },
          })
        );
      }
      ops.appendChild(
        el("button", {
          class: "btn btn-ghost btn-sm",
          type: "button",
          text: "查看包裹",
          onclick: function () {
            goToParcel(item.parcel_id);
          },
        })
      );
      return el("tr", null, [
        td("#" + item.exception_id, "nowrap"),
        td("#" + item.parcel_id + " " + item.tracking_no, "nowrap"),
        td(item.company_name),
        td(item.customer_name),
        td(BADGES.exceptionType(item.exception_type), "nowrap"),
        td(item.description),
        td(excStatusBadge(item.status), "nowrap"),
        td(item.reported_by_name, "nowrap"),
        td(DOM.fmtTime(item.reported_at), "nowrap"),
        td(
          item.status === "RESOLVED"
            ? (item.resolution || "—") +
                (item.resolved_by_name ? "（" + item.resolved_by_name + "）" : "")
            : "—"
        ),
        td(ops, "nowrap"),
      ]);
    });
    wrap.appendChild(
      buildTable(
        ["编号", "包裹", "公司", "收件人", "类型", "说明", "状态", "登记人", "登记时间", "处理结果", "操作"],
        rows
      )
    );
  }

  /* ---------- 退回登记 ---------- */

  async function loadReturns() {
    const wrap = byId("return-table-wrap");
    const msgNode = byId("return-msg");
    try {
      const data = await API.get("/api/parcels", { status: "WAITING", limit: 200 });
      renderReturnsTable(wrap, data.items);
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  function renderReturnsTable(wrap, items) {
    DOM.clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无待取包裹" }));
      return;
    }
    wrap.appendChild(note("共 " + items.length + " 件待取包裹，可在此办理退回并释放货位"));
    const rows = items.map(function (item) {
      const marks = [];
      if (item.has_open_exception) {
        marks.push(badge("异常处理中", "badge-open"));
      }
      if (item.is_overdue) {
        marks.push(badge("滞留", "badge-info"));
      }
      if (!marks.length) {
        marks.push(document.createTextNode("—"));
      }
      return el("tr", null, [
        td("#" + item.parcel_id, "nowrap"),
        td(item.company_name),
        td(item.tracking_no, "nowrap"),
        td(item.customer_name),
        td(item.masked_phone, "nowrap"),
        td("区域 " + item.area_id + " · " + item.slot_no + " 号", "nowrap"),
        td(DOM.fmtTime(item.arrived_at), "nowrap"),
        td(el("span", null, marks), "nowrap"),
        td(
          el("button", {
            class: "btn btn-danger btn-sm",
            type: "button",
            text: "退回",
            onclick: function () {
              openReturnModal(item.parcel_id, item.tracking_no, async function () {
                const ok = await loadReturns();
                if (ok) {
                  DOM.showMessage(byId("return-msg"), "包裹 #" + item.parcel_id + " 已退回，货位已释放", "success");
                }
                refreshDetailIfOpen(item.parcel_id);
                if (loaded["sec-pickup"]) {
                  loadPickupList();
                }
                if (loaded["sec-exceptions"]) {
                  loadExceptions();
                }
              });
            },
          }),
          "nowrap"
        ),
      ]);
    });
    wrap.appendChild(
      buildTable(["编号", "快递公司", "运单号", "收件人", "手机号", "货位", "入库时间", "标记", "操作"], rows)
    );
  }

  /* ---------- 统计分析 ---------- */

  async function loadStats() {
    DOM.showMessage(globalMsg, "", "");
    try {
      const results = await Promise.all([
        API.get("/api/statistics/overview"),
        API.get("/api/statistics/companies"),
        API.get("/api/statistics/monthly"),
        API.get("/api/statistics/occupancy"),
        API.get("/api/statistics/overdue"),
        API.get("/api/statistics/security"),
      ]);
      renderStatsOverview(results[0]);
      renderStatCompanies(results[1].items);
      renderStatMonthly(results[2].items);
      renderStatOccupancy(results[3].items);
      renderStatOverdue(results[4].items);
      renderStatSecurity(results[5]);
    } catch (err) {
      DOM.showMessage(globalMsg, err.message, "error");
    }
  }

  function renderStatsOverview(o) {
    const wrap = byId("stats-overview");
    DOM.clear(wrap);
    const pairs = [
      ["待取件包裹", o.waiting_count],
      ["已取件包裹", o.picked_up_count],
      ["已退回包裹", o.returned_count],
      ["包裹总数", o.total_parcels],
      ["今日入库", o.today_inbound],
      ["滞留超过 " + (options ? options.overdue_days : 3) + " 天", o.overdue_count],
      ["未解决异常", o.open_exception_count],
      ["异常记录总数", o.exception_count],
      ["启用货位", o.enabled_slot_count],
      ["占用货位", o.occupied_slot_count],
      ["启用货位占用率", o.occupancy_percent + "%"],
      ["校园用户数", o.customer_count],
    ];
    const rows = pairs.map(function (pair) {
      return el("tr", null, [td(pair[0]), td(String(pair[1]))]);
    });
    wrap.appendChild(buildTable(["指标", "数值"], rows));
  }

  function renderStatCompanies(items) {
    const wrap = byId("stat-companies");
    DOM.clear(wrap);
    const rows = items.map(function (row) {
      return el("tr", null, [
        td("#" + row.company_id, "nowrap"),
        td(row.company_name),
        td(String(row.inbound_count)),
        td(String(row.waiting_count)),
        td(String(row.picked_up_count)),
        td(String(row.returned_count)),
        td(String(row.overdue_count)),
      ]);
    });
    wrap.appendChild(
      buildTable(["编号", "快递公司", "入库总数", "待取件", "已取件", "已退回", "滞留未取"], rows)
    );
  }

  function renderStatMonthly(items) {
    const wrap = byId("stat-monthly");
    DOM.clear(wrap);
    const rows = items.map(function (row) {
      return el("tr", null, [
        td(row.month, "nowrap"),
        td(String(row.inbound_count)),
        td(String(row.pickup_count)),
      ]);
    });
    wrap.appendChild(buildTable(["月份", "入库数", "取件数"], rows));
  }

  function renderStatOccupancy(items) {
    const wrap = byId("stat-occupancy");
    DOM.clear(wrap);
    const rows = items.map(function (row) {
      return el("tr", null, [
        td("#" + row.area_id, "nowrap"),
        td(row.area_name),
        td(String(row.enabled_slots)),
        td(String(row.occupied_slots)),
        td(fmtPercent(row.occupancy_percent)),
      ]);
    });
    wrap.appendChild(buildTable(["编号", "区域", "启用货位", "占用货位", "占用率"], rows));
  }

  function renderStatOverdue(items) {
    const wrap = byId("stat-overdue");
    DOM.clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无滞留包裹" }));
      return;
    }
    wrap.appendChild(note("共 " + items.length + " 件滞留包裹"));
    const rows = items.map(function (item) {
      return el("tr", null, [
        td("#" + item.parcel_id, "nowrap"),
        td(item.company_name),
        td(item.tracking_no, "nowrap"),
        td(item.customer_name),
        td(item.masked_phone, "nowrap"),
        td("区域 " + item.area_id + " · " + item.slot_no + " 号", "nowrap"),
        td(DOM.fmtTime(item.arrived_at), "nowrap"),
        td(String(item.overdue_days) + " 天", "nowrap"),
        td(item.has_open_exception ? badge("异常", "badge-open") : "—"),
      ]);
    });
    wrap.appendChild(
      buildTable(
        ["包裹", "快递公司", "运单号", "收件人", "手机号", "货位", "入库时间", "滞留", "标记"],
        rows
      )
    );
  }

  function renderStatSecurity(data) {
    const wrap = byId("stat-security");
    DOM.clear(wrap);
    const week = data.last_7_days || {};
    const summaryRows = [
      el("tr", null, [td("登录失败"), td(String(week.login_failures || 0))]),
      el("tr", null, [td("取件核验失败"), td(String(week.pickup_verify_failures || 0))]),
      el("tr", null, [td("越权拒绝"), td(String(week.permission_denials || 0))]),
    ];
    wrap.appendChild(el("h3", { text: "近 7 天汇总（失败类事件）" }));
    wrap.appendChild(buildTable(["事件类型", "次数"], summaryRows));
    wrap.appendChild(el("h3", { class: "mt-12", text: "按日统计" }));
    const daily = data.daily || [];
    if (!daily.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无安全事件统计" }));
      return;
    }
    const rows = daily.map(function (row) {
      return el("tr", null, [
        td(String(row.event_date).slice(0, 10), "nowrap"),
        td(String(row.login_failures)),
        td(String(row.pickup_verify_failures)),
        td(String(row.permission_denials)),
      ]);
    });
    wrap.appendChild(buildTable(["日期", "登录失败", "取件核验失败", "越权拒绝"], rows));
  }

  /* ---------- 基础数据维护（ADMIN） ---------- */

  function activeSubtab(containerId) {
    const container = byId(containerId);
    const active = container.querySelector(".tab.active");
    return active ? active.dataset.subtab : null;
  }

  function bindSubTabs(containerId, onShow) {
    const container = byId(containerId);
    container.addEventListener("click", function (event) {
      const btn = event.target.closest(".tab");
      if (!btn || !container.contains(btn)) {
        return;
      }
      Array.prototype.forEach.call(container.querySelectorAll(".tab"), function (tab) {
        tab.classList.toggle("active", tab === btn);
      });
      const target = btn.dataset.subtab;
      Array.prototype.forEach.call(container.parentNode.querySelectorAll(".sub-panel"), function (panel) {
        panel.classList.toggle("hidden", panel.id !== target);
      });
      if (onShow) {
        onShow(target);
      }
    });
  }

  function showBasedataPanel(target) {
    if (target === "bd-companies") {
      loadCompanies();
    } else if (target === "bd-areas") {
      loadAreas();
      loadSlots();
    } else if (target === "bd-customers") {
      loadCustomers();
    } else if (target === "bd-employees") {
      loadEmployees();
    }
  }

  async function loadCompanies() {
    const wrap = byId("bd-company-table");
    const msgNode = byId("bd-company-msg");
    try {
      const data = await API.get("/api/admin/courier_companies");
      DOM.clear(wrap);
      const rows = data.items.map(function (c) {
        const ops = el("div", { class: "row-actions" }, [
          el("button", {
            class: "btn btn-ghost btn-sm",
            type: "button",
            text: "编辑",
            onclick: function () {
              openEditCompanyModal(c, async function () {
                if (await loadCompanies()) {
                  DOM.showMessage(msgNode, "快递公司已更新", "success");
                }
                await loadOptions(true).catch(function () {});
              });
            },
          }),
          el("button", {
            class: "btn btn-danger btn-sm",
            type: "button",
            text: "删除",
            onclick: function () {
              openConfirmModal(
                "删除快递公司",
                "确认删除「" + c.company_name + "」？已被包裹引用的公司无法删除。",
                "确认删除",
                async function () {
                  await API.del("/api/admin/courier_companies/" + c.company_id);
                  await loadCompanies();
                  DOM.showMessage(msgNode, "快递公司已删除", "success");
                  await loadOptions(true).catch(function () {});
                }
              );
            },
          }),
        ]);
        return el("tr", null, [
          td("#" + c.company_id, "nowrap"),
          td(c.company_name),
          td(c.contact_phone || "—"),
          td(ops, "nowrap"),
        ]);
      });
      wrap.appendChild(buildTable(["编号", "公司名称", "联系电话", "操作"], rows));
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  async function loadAreas() {
    const wrap = byId("bd-area-table");
    const msgNode = byId("bd-area-msg");
    try {
      const data = await API.get("/api/admin/storage_areas");
      DOM.clear(wrap);
      const rows = data.items.map(function (a) {
        return el("tr", null, [
          td("#" + a.area_id, "nowrap"),
          td(a.area_name),
          td(a.location_description || "—"),
        ]);
      });
      wrap.appendChild(buildTable(["编号", "区域名称", "位置说明"], rows));
      const slotAreaSelect = byId("bd-slot-area");
      fillSelect(slotAreaSelect, data.items, "请选择区域", "area_id", function (a) {
        return a.area_name + "（#" + a.area_id + "）";
      });
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  async function loadSlots() {
    const wrap = byId("bd-slot-table");
    const msgNode = byId("bd-slot-msg");
    try {
      const data = await API.get("/api/admin/storage_slots");
      DOM.clear(wrap);
      if (!data.items.length) {
        wrap.appendChild(el("div", { class: "empty", text: "暂无货位" }));
        return true;
      }
      wrap.appendChild(note("共 " + data.items.length + " 个货位"));
      const rows = data.items.map(function (s) {
        return el("tr", null, [
          td(s.area_name + "（#" + s.area_id + "）", "nowrap"),
          td(s.slot_no, "nowrap"),
          td(activeBadge(s.is_enabled), "nowrap"),
          td(s.is_occupied ? badge("占用中", "badge-waiting") : badge("空闲", "badge-info"), "nowrap"),
          td(
            el("button", {
              class: "btn btn-ghost btn-sm",
              type: "button",
              text: s.is_enabled ? "停用" : "启用",
              onclick: function () {
                toggleSlot(s);
              },
            }),
            "nowrap"
          ),
        ]);
      });
      wrap.appendChild(buildTable(["区域", "货位编号", "状态", "占用", "操作"], rows));
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  async function toggleSlot(slot) {
    const msgNode = byId("bd-slot-msg");
    try {
      await API.patch(
        "/api/admin/storage_slots/" + slot.area_id + "/" + encodeURIComponent(slot.slot_no),
        { is_enabled: !slot.is_enabled }
      );
      if (await loadSlots()) {
        DOM.showMessage(
          msgNode,
          "货位 " + slot.slot_no + " 已" + (slot.is_enabled ? "停用" : "启用"),
          "success"
        );
      }
      await loadOptions(true).catch(function () {});
    } catch (err) {
      DOM.showMessage(msgNode, err.message, "error");
    }
  }

  async function loadCustomers() {
    const wrap = byId("bd-customer-table");
    const msgNode = byId("bd-customer-msg");
    const keyword = byId("bd-customer-search").value.trim();
    const query = {};
    if (keyword) {
      query.keyword = keyword;
    }
    try {
      const data = await API.get("/api/admin/customers", query);
      DOM.clear(wrap);
      if (!data.items.length) {
        wrap.appendChild(el("div", { class: "empty", text: "暂无校园用户" }));
        return true;
      }
      wrap.appendChild(note("共 " + data.items.length + " 个校园用户（手机号已脱敏）"));
      const rows = data.items.map(function (c) {
        const ops = el("div", { class: "row-actions" }, [
          el("button", {
            class: "btn btn-ghost btn-sm",
            type: "button",
            text: "编辑",
            onclick: function () {
              openEditCustomerModal(c, async function () {
                if (await loadCustomers()) {
                  DOM.showMessage(msgNode, "用户 " + c.username + " 已更新", "success");
                }
              });
            },
          }),
          el("button", {
            class: "btn btn-ghost btn-sm",
            type: "button",
            text: c.is_active ? "停用" : "启用",
            onclick: function () {
              setAccountActive(
                c.account_id,
                !c.is_active,
                msgNode,
                loadCustomers,
                "用户 " + c.username
              );
            },
          }),
        ]);
        return el("tr", null, [
          td("#" + c.customer_id, "nowrap"),
          td(c.username, "nowrap"),
          td(c.name),
          td(c.masked_phone || "—", "nowrap"),
          td(customerTypeLabel(c.customer_type), "nowrap"),
          td(c.student_no || c.staff_no || "—", "nowrap"),
          td(c.major || c.department || "—"),
          td(String(c.parcel_count)),
          td(activeBadge(c.is_active), "nowrap"),
          td(ops, "nowrap"),
        ]);
      });
      wrap.appendChild(
        buildTable(
          ["编号", "用户名", "姓名", "手机号", "类型", "学号/工号", "专业/部门", "包裹数", "账号", "操作"],
          rows
        )
      );
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  async function submitCustomer(event) {
    event.preventDefault();
    const msgNode = byId("bd-customer-msg");
    const username = byId("bd-c-username").value.trim();
    const password = byId("bd-c-password").value;
    const name = byId("bd-c-name").value.trim();
    const phone = byId("bd-c-phone").value.trim();
    const customerType = byId("bd-c-type").value;
    if (!username || !password || !name || !phone) {
      DOM.showMessage(msgNode, "请完整填写用户名、初始口令、姓名与手机号", "error");
      return;
    }
    const body = {
      username: username,
      password: password,
      name: name,
      phone: phone,
      customer_type: customerType,
    };
    if (customerType === "STUDENT") {
      const studentNo = byId("bd-c-student-no").value.trim();
      if (!studentNo) {
        DOM.showMessage(msgNode, "请填写学号", "error");
        return;
      }
      body.student_no = studentNo;
      const major = byId("bd-c-major").value.trim();
      if (major) {
        body.major = major;
      }
    } else {
      const staffNo = byId("bd-c-staff-no").value.trim();
      if (!staffNo) {
        DOM.showMessage(msgNode, "请填写教职工工号", "error");
        return;
      }
      body.staff_no = staffNo;
      const department = byId("bd-c-department").value.trim();
      if (department) {
        body.department = department;
      }
    }
    DOM.showMessage(msgNode, "", "");
    try {
      const d = await API.post("/api/admin/customers", body);
      DOM.showMessage(
        msgNode,
        "用户已创建：" + d.username + "（用户编号 #" + d.customer_id + "，账号编号 #" + d.account_id + "）",
        "success"
      );
      ["bd-c-username", "bd-c-password", "bd-c-name", "bd-c-phone", "bd-c-student-no", "bd-c-major", "bd-c-staff-no", "bd-c-department"].forEach(
        function (id) {
          byId(id).value = "";
        }
      );
      await loadCustomers();
      await loadOptions(true).catch(function () {});
    } catch (err) {
      DOM.showMessage(msgNode, err.message, "error");
    }
  }

  async function loadEmployees() {
    const wrap = byId("bd-employee-table");
    const msgNode = byId("bd-employee-msg");
    try {
      const data = await API.get("/api/admin/employees");
      DOM.clear(wrap);
      const rows = data.items.map(function (e) {
        const roleBadge = e.role === "ADMIN" ? badge("管理员", "badge-open") : badge("工作人员", "badge-info");
        return el("tr", null, [
          td("#" + e.employee_id, "nowrap"),
          td(e.username, "nowrap"),
          td(e.name),
          td(roleBadge, "nowrap"),
          td(e.employee_no, "nowrap"),
          td(e.masked_phone || "—", "nowrap"),
          td(activeBadge(e.is_active), "nowrap"),
          td(
            el("button", {
              class: "btn btn-ghost btn-sm",
              type: "button",
              text: e.is_active ? "停用" : "启用",
              onclick: function () {
                setAccountActive(
                  e.account_id,
                  !e.is_active,
                  msgNode,
                  loadEmployees,
                  "员工 " + e.username
                );
              },
            }),
            "nowrap"
          ),
        ]);
      });
      wrap.appendChild(
        buildTable(["编号", "用户名", "姓名", "角色", "员工工号", "手机号", "账号", "操作"], rows)
      );
      return true;
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      return false;
    }
  }

  async function setAccountActive(accountId, isActive, msgNode, reload, label) {
    DOM.showMessage(msgNode, "", "");
    try {
      await API.post("/api/admin/accounts/" + accountId + "/status", { is_active: isActive });
      if (await reload()) {
        DOM.showMessage(msgNode, label + (isActive ? " 已启用" : " 已停用"), "success");
      }
    } catch (err) {
      DOM.showMessage(msgNode, err.message, "error");
    }
  }

  async function submitEmployee(event) {
    event.preventDefault();
    const msgNode = byId("bd-employee-msg");
    const username = byId("bd-e-username").value.trim();
    const password = byId("bd-e-password").value;
    const role = byId("bd-e-role").value;
    const employeeNo = byId("bd-e-no").value.trim();
    const name = byId("bd-e-name").value.trim();
    const phone = byId("bd-e-phone").value.trim();
    if (!username || !password || !employeeNo || !name) {
      DOM.showMessage(msgNode, "请完整填写用户名、初始口令、员工工号与姓名", "error");
      return;
    }
    const body = {
      username: username,
      password: password,
      role: role,
      employee_no: employeeNo,
      name: name,
    };
    if (phone) {
      body.phone = phone;
    }
    DOM.showMessage(msgNode, "", "");
    try {
      const d = await API.post("/api/admin/employees", body);
      DOM.showMessage(
        msgNode,
        "员工已创建：" + d.username + "（员工编号 #" + d.employee_id + "）",
        "success"
      );
      ["bd-e-username", "bd-e-password", "bd-e-no", "bd-e-name", "bd-e-phone"].forEach(function (id) {
        byId(id).value = "";
      });
      await loadEmployees();
    } catch (err) {
      DOM.showMessage(msgNode, err.message, "error");
    }
  }

  /* ---------- 审计查询（ADMIN） ---------- */

  function showAuditPanel(target) {
    if (target === "audit-logs-panel") {
      loadAuditLogs();
    } else if (target === "audit-attempts-panel") {
      loadAttempts();
    }
  }

  function actorText(row) {
    if (row.actor_username) {
      return row.actor_username + "（#" + row.actor_account_id + "）";
    }
    if (row.actor_account_id !== null && row.actor_account_id !== undefined) {
      return "#" + row.actor_account_id;
    }
    return "—";
  }

  async function loadAuditLogs() {
    const wrap = byId("audit-table-wrap");
    const msgNode = byId("audit-msg");
    const query = { limit: auditState.limit, offset: auditState.offset };
    const action = byId("au-action").value;
    const result = byId("au-result").value;
    const target = byId("au-target").value;
    const actor = byId("au-actor").value.trim();
    if (action !== "ALL") {
      query.action = action;
    }
    if (result !== "ALL") {
      query.result = result;
    }
    if (target !== "ALL") {
      query.target_type = target;
    }
    if (actor) {
      query.actor = actor;
    }
    DOM.showMessage(msgNode, "", "");
    try {
      const data = await API.get("/api/admin/audit_logs", query);
      auditState.total = data.total;
      renderAuditTable(wrap, data.items);
      renderAuditPager(data);
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
      byId("audit-page-info").textContent = "";
    }
  }

  function hashCell(value) {
    const full = String(value || "");
    return el("span", { class: "mono small", text: full ? full.slice(0, 10) + "…" : "—", title: full });
  }

  function renderAuditTable(wrap, items) {
    DOM.clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("div", { class: "empty", text: "暂无审计日志" }));
      return;
    }
    const rows = items.map(function (row) {
      return el("tr", null, [
        td(String(row.log_id), "nowrap"),
        td(DOM.fmtTime(row.occurred_at), "nowrap"),
        td(actorText(row)),
        td(BADGES.auditAction(row.action) + "（" + row.action + "）"),
        td(row.target_type + (row.target_id !== null && row.target_id !== undefined ? " #" + row.target_id : "")),
        td(resultBadge(row.result), "nowrap"),
        td(row.ip_address || "—", "nowrap"),
        td(row.detail || "—"),
        td(hashCell(row.prev_hash)),
        td(hashCell(row.row_hash)),
      ]);
    });
    wrap.appendChild(
      buildTable(
        ["日志号", "时间", "操作者", "动作", "目标", "结果", "IP", "详情", "前哈希", "本行哈希"],
        rows
      )
    );
  }

  function renderAuditPager(data) {
    const info = byId("audit-page-info");
    const prev = byId("audit-prev");
    const next = byId("audit-next");
    const items = data.items || [];
    auditState.total = data.total;
    if (!data.total) {
      info.textContent = "共 0 条";
    } else {
      info.textContent =
        "第 " + (auditState.offset + 1) + "-" + (auditState.offset + items.length) + " 条，共 " + data.total + " 条";
    }
    prev.disabled = auditState.offset <= 0;
    next.disabled = auditState.offset + auditState.limit >= data.total;
  }

  async function verifyAuditChain() {
    const btn = byId("audit-verify-btn");
    const resultNode = byId("audit-verify-result");
    btn.disabled = true;
    try {
      const d = await API.get("/api/admin/audit_logs/verify");
      if (d.valid) {
        DOM.showMessage(
          resultNode,
          "哈希链完整：共 " +
            d.total_logs +
            " 条日志，最后 log_id=" +
            d.last_log_id +
            "，链头哈希 " +
            String(d.last_row_hash || "").slice(0, 16) +
            "…",
          "success"
        );
      } else {
        DOM.showMessage(
          resultNode,
          "哈希链校验失败：log_id=" + d.bad_log_id + "，问题：" + d.problem,
          "error"
        );
      }
    } catch (err) {
      DOM.showMessage(resultNode, err.message, "error");
    } finally {
      btn.disabled = false;
    }
  }

  async function loadAttempts() {
    const wrap = byId("attempt-table-wrap");
    const msgNode = byId("attempt-msg");
    const query = { limit: 50 };
    const username = byId("att-username").value.trim();
    const result = byId("att-result").value;
    if (username) {
      query.username = username;
    }
    if (result !== "ALL") {
      query.result = result;
    }
    DOM.showMessage(msgNode, "", "");
    try {
      const data = await API.get("/api/admin/login_attempts", query);
      DOM.clear(wrap);
      if (!data.items.length) {
        wrap.appendChild(el("div", { class: "empty", text: "暂无登录尝试记录" }));
        return;
      }
      wrap.appendChild(note("共 " + data.total + " 条，仅显示前 " + data.items.length + " 条"));
      const rows = data.items.map(function (row) {
        const cls =
          row.result === "SUCCESS" ? "badge-picked" : row.result === "FAIL_LOCKED" ? "badge-open" : "badge-returned";
        return el("tr", null, [
          td(String(row.attempt_id), "nowrap"),
          td(DOM.fmtTime(row.attempted_at), "nowrap"),
          td(row.username_attempted, "nowrap"),
          td(row.account_username || "—", "nowrap"),
          td(row.ip_address || "—", "nowrap"),
          td(badge(row.result, cls), "nowrap"),
          td(row.reason || "—"),
        ]);
      });
      wrap.appendChild(
        buildTable(["编号", "时间", "尝试用户名", "关联账号", "IP", "结果", "原因"], rows)
      );
    } catch (err) {
      DOM.clear(wrap);
      DOM.showMessage(msgNode, err.message, "error");
    }
  }

  /* ---------- 导航与初始化 ---------- */

  const sectionLoaders = {
    "sec-dashboard": loadDashboard,
    "sec-inbound": initInbound,
    "sec-parcels": initParcels,
    "sec-pickup": loadPickupList,
    "sec-exceptions": loadExceptions,
    "sec-returns": loadReturns,
    "sec-stats": loadStats,
    "sec-basedata": function () {
      showBasedataPanel(activeSubtab("bd-subtabs"));
    },
    "sec-audit": function () {
      showAuditPanel(activeSubtab("audit-subtabs"));
    },
  };

  function switchSection(sectionId, skipLoad) {
    sections.forEach(function (sec) {
      sec.classList.toggle("hidden", sec.id !== sectionId);
    });
    navButtons.forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.section === sectionId);
    });
    DOM.showMessage(globalMsg, "", "");
    if (skipLoad) {
      return;
    }
    loaded[sectionId] = true;
    const loader = sectionLoaders[sectionId];
    if (loader) {
      Promise.resolve(loader()).catch(function (err) {
        DOM.showMessage(globalMsg, err.message, "error");
      });
    }
  }

  function bindEvents() {
    byId("logout-btn").addEventListener("click", function () {
      API.logout();
    });

    sidebar.addEventListener("click", function (event) {
      const btn = event.target.closest(".nav-btn");
      if (!btn || btn.classList.contains("hidden")) {
        return;
      }
      switchSection(btn.dataset.section);
    });

    byId("dash-refresh").addEventListener("click", function () {
      loadDashboard();
    });

    byId("inbound-form").addEventListener("submit", submitInbound);
    byId("in-area").addEventListener("change", fillInboundSlots);

    byId("search-form").addEventListener("submit", function (event) {
      event.preventDefault();
      runSearch();
    });
    byId("search-reset").addEventListener("click", function () {
      byId("s-company").value = "";
      byId("s-tracking").value = "";
      byId("s-customer").value = "";
      byId("s-status").value = "ALL";
      runSearch();
    });
    byId("parcel-detail-close").addEventListener("click", function () {
      byId("parcel-detail-card").classList.add("hidden");
      detailParcelId = null;
    });

    byId("pickup-refresh").addEventListener("click", function () {
      DOM.showMessage(byId("pickup-msg"), "", "");
      loadPickupList();
    });
    byId("pickup-form").addEventListener("submit", submitPickup);

    byId("exc-filter").addEventListener("change", function () {
      DOM.showMessage(byId("exc-msg"), "", "");
      loadExceptions();
    });
    byId("exc-refresh").addEventListener("click", function () {
      DOM.showMessage(byId("exc-msg"), "", "");
      loadExceptions();
    });

    byId("return-refresh").addEventListener("click", function () {
      DOM.showMessage(byId("return-msg"), "", "");
      loadReturns();
    });

    byId("stats-refresh").addEventListener("click", function () {
      loadStats();
    });

    // 基础数据维护
    bindSubTabs("bd-subtabs", showBasedataPanel);

    byId("bd-company-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      const msgNode = byId("bd-company-msg");
      const nameInput = byId("bd-company-name");
      const phoneInput = byId("bd-company-phone");
      const name = nameInput.value.trim();
      if (!name) {
        DOM.showMessage(msgNode, "请填写公司名称", "error");
        return;
      }
      DOM.showMessage(msgNode, "", "");
      try {
        const d = await API.post("/api/admin/courier_companies", {
          company_name: name,
          contact_phone: phoneInput.value.trim() || null,
        });
        DOM.showMessage(msgNode, "快递公司已创建：#" + d.company_id + " " + d.company_name, "success");
        nameInput.value = "";
        phoneInput.value = "";
        await loadCompanies();
        await loadOptions(true).catch(function () {});
      } catch (err) {
        DOM.showMessage(msgNode, err.message, "error");
      }
    });

    byId("bd-area-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      const msgNode = byId("bd-area-msg");
      const nameInput = byId("bd-area-name");
      const locInput = byId("bd-area-loc");
      const areaName = nameInput.value.trim();
      if (!areaName) {
        DOM.showMessage(msgNode, "请填写区域名称", "error");
        return;
      }
      DOM.showMessage(msgNode, "", "");
      try {
        const d = await API.post("/api/admin/storage_areas", {
          area_name: areaName,
          location_description: locInput.value.trim() || null,
        });
        DOM.showMessage(msgNode, "区域已创建：#" + d.area_id + " " + d.area_name, "success");
        nameInput.value = "";
        locInput.value = "";
        await loadAreas();
        await loadSlots();
        await loadOptions(true).catch(function () {});
      } catch (err) {
        DOM.showMessage(msgNode, err.message, "error");
      }
    });

    byId("bd-slot-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      const msgNode = byId("bd-slot-msg");
      const areaSel = byId("bd-slot-area");
      const slotInput = byId("bd-slot-no");
      const slotNo = slotInput.value.trim();
      if (!areaSel.value) {
        DOM.showMessage(msgNode, "请选择所属区域", "error");
        return;
      }
      if (!slotNo) {
        DOM.showMessage(msgNode, "请填写货位编号", "error");
        return;
      }
      DOM.showMessage(msgNode, "", "");
      try {
        const d = await API.post("/api/admin/storage_slots", {
          area_id: Number(areaSel.value),
          slot_no: slotNo,
        });
        DOM.showMessage(msgNode, "货位已创建：区域 #" + d.area_id + " · " + d.slot_no + " 号", "success");
        slotInput.value = "";
        await loadSlots();
        await loadOptions(true).catch(function () {});
      } catch (err) {
        DOM.showMessage(msgNode, err.message, "error");
      }
    });

    byId("bd-c-type").addEventListener("change", function () {
      const typeSelect = byId("bd-c-type");
      const isStudent = typeSelect.value === "STUDENT";
      byId("bd-student-fields").classList.toggle("hidden", !isStudent);
      byId("bd-staff-fields").classList.toggle("hidden", isStudent);
    });
    byId("bd-customer-form").addEventListener("submit", submitCustomer);
    byId("bd-customer-search-btn").addEventListener("click", function () {
      loadCustomers();
    });
    byId("bd-customer-search").addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        loadCustomers();
      }
    });

    byId("bd-employee-form").addEventListener("submit", submitEmployee);

    // 审计查询
    bindSubTabs("audit-subtabs", showAuditPanel);
    byId("audit-filter").addEventListener("submit", function (event) {
      event.preventDefault();
      auditState.offset = 0;
      loadAuditLogs();
    });
    byId("audit-prev").addEventListener("click", function () {
      if (auditState.offset > 0) {
        auditState.offset = Math.max(0, auditState.offset - auditState.limit);
        loadAuditLogs();
      }
    });
    byId("audit-next").addEventListener("click", function () {
      if (auditState.offset + auditState.limit < auditState.total) {
        auditState.offset += auditState.limit;
        loadAuditLogs();
      }
    });
    byId("audit-verify-btn").addEventListener("click", verifyAuditChain);
    byId("attempt-filter").addEventListener("submit", function (event) {
      event.preventDefault();
      loadAttempts();
    });
  }

  API.loadSession()
    .then(function (profile) {
      me = profile;
      if (me.role === "CUSTOMER") {
        window.location.href = "/customer.html";
        return;
      }
      byId("user-name").textContent = me.display_name + "（" + me.username + "）";
      byId("user-role").textContent = BADGES.role(me.role);
      if (me.role !== "ADMIN") {
        Array.prototype.forEach.call(document.querySelectorAll(".admin-only"), function (node) {
          node.classList.add("hidden");
        });
      }
      bindEvents();
      switchSection("sec-dashboard");
    })
    .catch(function () {
      /* 401 已在 api.js 中跳转登录页 */
    });
})();
