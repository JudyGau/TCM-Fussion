/* 左侧历史会话栏 + 会话查看页自动跟随。
 *
 * 会话选择使用 cookie（tcm_session）：点击侧栏后整页打开对应会话，
 * 后端在 on_chat_start 读取 cookie 并直接渲染该会话。
 */
(() => {
  const SIDEBAR_ID = "tcm-sessions-sidebar";
  const COOKIE = "tcm_session";
  const FOLLOW_MS = 30 * 60 * 1000;
  const SCROLLER_SELECTOR = "div.flex.flex-col.flex-grow.overflow-y-auto";

  const readCookie = () => {
    const prefix = `${COOKIE}=`;
    for (const part of (document.cookie || "").split(";")) {
      const item = part.trim();
      if (item.startsWith(prefix)) {
        return decodeURIComponent(item.slice(prefix.length));
      }
    }
    return "";
  };
  const writeCookie = (value) => {
    document.cookie = `${COOKIE}=${encodeURIComponent(value)}; path=/; max-age=2592000; SameSite=Lax`;
  };
  const clearCookie = () => {
    document.cookie = `${COOKIE}=; path=/; max-age=0; SameSite=Lax`;
  };

  /* 自动跟随：会话查看页会持续追加步骤，滚动容器保持底部。 */
  let followUntil = readCookie() ? Date.now() + FOLLOW_MS : 0;
  const findScroller = () => {
    const nodes = Array.from(document.querySelectorAll(SCROLLER_SELECTOR));
    return nodes.find((el) => el.scrollHeight > el.clientHeight + 8) || nodes[0] || null;
  };
  const scrollToBottom = () => {
    const el = findScroller();
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  };
  const stopFollowing = () => {
    followUntil = 0;
  };
  ["wheel", "touchstart"].forEach((name) => {
    window.addEventListener(name, stopFollowing, { passive: true });
  });
  window.addEventListener("keydown", (event) => {
    if (["PageUp", "PageDown", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) {
      stopFollowing();
    }
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest || !event.target.closest(`#${SIDEBAR_ID}`)) {
      stopFollowing();
    }
  }, true);

  /* 右侧运行导航：会话里的每个“运行 N”标题对应一个点，悬浮显示标题。 */
  const RUN_RAIL_ID = "tcm-run-rail";
  const RUN_HEADING_PATTERN = /^运行\s*\d+\s*·/;
  let railTimer = 0;

  const ensureRunRail = () => {
    let rail = document.getElementById(RUN_RAIL_ID);
    if (rail) {
      return rail;
    }
    rail = document.createElement("nav");
    rail.id = RUN_RAIL_ID;
    rail.setAttribute("aria-label", "运行导航");
    document.body.appendChild(rail);
    return rail;
  };

  const findRunHeadings = () => {
    const scroller = findScroller();
    if (!scroller) {
      return { scroller: null, headings: [] };
    }
    const headings = Array.from(scroller.querySelectorAll("h1, h2, h3, h4"))
      .filter((el) => RUN_HEADING_PATTERN.test((el.textContent || "").trim()));
    return { scroller, headings };
  };

  const scrollToRun = (index) => {
    const { scroller, headings } = findRunHeadings();
    const heading = headings[index];
    if (!scroller || !heading) {
      return;
    }
    stopFollowing();
    const top = scroller.scrollTop
      + heading.getBoundingClientRect().top
      - scroller.getBoundingClientRect().top
      - 16;
    scroller.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  };

  const updateActiveRun = () => {
    const rail = document.getElementById(RUN_RAIL_ID);
    if (!rail) {
      return;
    }
    const { scroller, headings } = findRunHeadings();
    if (!scroller || !headings.length) {
      return;
    }
    const viewTop = scroller.getBoundingClientRect().top;
    let active = 0;
    headings.forEach((heading, index) => {
      if (heading.getBoundingClientRect().top - viewTop <= 24) {
        active = index;
      }
    });
    Array.from(rail.children).forEach((dot, index) => {
      dot.classList.toggle("active", index === active);
    });
  };

  const refreshRunRail = () => {
    const rail = ensureRunRail();
    const { scroller, headings } = findRunHeadings();
    const titles = headings.map((el) => (el.textContent || "").trim());
    const signature = titles.join("\u0001");
    if (rail.dataset.signature !== signature) {
      rail.dataset.signature = signature;
      rail.innerHTML = "";
      titles.forEach((title, index) => {
        const dot = document.createElement("button");
        dot.type = "button";
        dot.className = "tcm-run-dot";
        dot.dataset.title = title;
        dot.setAttribute("aria-label", title);
        dot.addEventListener("click", () => scrollToRun(index));
        rail.appendChild(dot);
      });
    }
    rail.classList.toggle("visible", headings.length > 0);
    if (scroller && !scroller.dataset.tcmRunSpy) {
      scroller.dataset.tcmRunSpy = "1";
      scroller.addEventListener("scroll", () => requestAnimationFrame(updateActiveRun), { passive: true });
    }
    updateActiveRun();
  };

  const scheduleRunRail = () => {
    if (railTimer) {
      return;
    }
    railTimer = setTimeout(() => {
      railTimer = 0;
      refreshRunRail();
    }, 150);
  };

  const observer = new MutationObserver(() => {
    scheduleRunRail();
    if (Date.now() > followUntil) {
      return;
    }
    requestAnimationFrame(scrollToBottom);
  });

  /* 侧栏 */
  const ensureSidebar = () => {
    if (document.getElementById(SIDEBAR_ID)) {
      return;
    }
    const aside = document.createElement("aside");
    aside.id = SIDEBAR_ID;
    aside.innerHTML = `
      <div class="tcm-sidebar-head">
        <div class="tcm-sidebar-brand">中药材显微鉴别</div>
        <div class="tcm-sidebar-sub">历史会话</div>
        <button type="button" class="tcm-new-chat" data-tcm-new-chat>新建对话</button>
      </div>
      <div class="tcm-session-list" id="tcm-session-list">
        <div class="tcm-session-empty">正在加载会话…</div>
      </div>
    `;
    document.body.appendChild(aside);
    document.body.classList.add("tcm-sidebar-open");
    aside.querySelector("[data-tcm-new-chat]").addEventListener("click", () => {
      clearCookie();
      window.location.href = "/";
    });
  };

  const statusClass = (status) => {
    if (status === "running") return "running";
    if (status === "completed") return "completed";
    if (status === "failed") return "failed";
    if (status === "cancelled" || status === "interrupted") return "cancelled";
    return "waiting";
  };

  const render = (sessions) => {
    const list = document.getElementById("tcm-session-list");
    if (!list) return;
    const active = readCookie();
    list.innerHTML = "";
    if (!sessions.length) {
      const empty = document.createElement("div");
      empty.className = "tcm-session-empty";
      empty.textContent = "暂无历史会话";
      list.appendChild(empty);
      return;
    }
    for (const session of sessions) {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "tcm-session-item" + (session.id === active ? " active" : "");
      item.dataset.sessionId = session.id;

      const dot = document.createElement("span");
      dot.className = `tcm-session-dot ${statusClass(session.status)}`;

      const main = document.createElement("span");
      main.className = "tcm-session-main";
      const title = document.createElement("span");
      title.className = "tcm-session-title";
      title.textContent = session.title || "未命名会话";
      const meta = document.createElement("span");
      meta.className = "tcm-session-meta";
      meta.textContent = [session.display_time, session.status_label].filter(Boolean).join(" · ");
      main.appendChild(title);
      main.appendChild(meta);
      item.appendChild(dot);
      item.appendChild(main);
      item.addEventListener("click", () => {
        writeCookie(session.id);
        window.location.href = "/";
      });
      list.appendChild(item);
    }
  };

  const loadSessions = async () => {
    try {
      const response = await fetch(`/public/sessions.json?t=${Date.now()}`, { cache: "no-store" });
      if (!response.ok) {
        render([]);
        return;
      }
      const payload = await response.json();
      render(Array.isArray(payload.sessions) ? payload.sessions : []);
    } catch (error) {
      render([]);
    }
  };

  const start = () => {
    ensureSidebar();
    loadSessions();
    setInterval(loadSessions, 5000);
    refreshRunRail();
    if (readCookie()) {
      requestAnimationFrame(scrollToBottom);
    }
  };

  // Chainlit 自带的新建对话按钮会保留页面，只清 cookie；侧栏按钮则整页重开。
  document.addEventListener("click", (event) => {
    if (event.target.closest && event.target.closest("#new-chat-button")) {
      clearCookie();
    }
  }, true);

  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
