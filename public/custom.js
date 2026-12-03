/* 回放自动跟随：点击历史会话/运行按钮后，把聊天滚动容器保持在底部。
 *
 * Chainlit 只会对普通消息做自动滚动，历史回放由大量 Step 组成，且按钮位于页面上方，
 * 新内容追加在下方时页面会停在顶部。这里只在用户点击历史按钮后临时跟随，
 * 用户主动滚动或按键时立即停止，避免影响正常阅读。
 */
(() => {
  const SCROLLER_SELECTOR = "div.flex.flex-col.flex-grow.overflow-y-auto";
  const FOLLOW_MS = 120000;
  let followUntil = 0;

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

  document.addEventListener("click", (event) => {
    const target = event.target;
    const button = target && target.closest ? target.closest("button") : null;
    const isReplay = Boolean(button) && /^(会话|运行|实测|模拟)/.test((button.textContent || "").trim());
    if (!isReplay) {
      // 回放期间用户点击步骤、下箭头等任何其他控件时停止跟随，避免打断阅读。
      stopFollowing();
      return;
    }
    followUntil = Date.now() + FOLLOW_MS;
    requestAnimationFrame(scrollToBottom);
  }, true);

  ["wheel", "touchstart"].forEach((name) => {
    window.addEventListener(name, stopFollowing, { passive: true });
  });
  window.addEventListener("keydown", (event) => {
    if (["PageUp", "PageDown", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) {
      stopFollowing();
    }
  });

  const observer = new MutationObserver(() => {
    if (Date.now() > followUntil) {
      return;
    }
    requestAnimationFrame(scrollToBottom);
  });

  const start = () => {
    if (document.body) {
      observer.observe(document.body, { childList: true, subtree: true });
    }
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
