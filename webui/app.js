"use strict";
(() => {
  const el = (id) => document.getElementById(id);
  // Keep the detached welcome DOM node for later reset/logout restoration.
  const welcomeNode = el("welcome");
  const history = [];
  const modelCapabilities = new Map();
  let pendingImage = null;
  let searchEnabled = false;
  let busy = false;
  let noticeTimer;
  let currentAbort = null;
  const originAPI = "/webui/api/";
  const sidebarDialog = el("sidebarDialog");
  const sidebarToggle = el("sidebarToggle");

  function setSidebarExpanded() {
    sidebarToggle.setAttribute("aria-expanded", String(sidebarDialog.open));
  }

  function toggleSidebar() {
    if (sidebarDialog.open) sidebarDialog.close();
    else sidebarDialog.showModal();
    setSidebarExpanded();
  }


  function notify(message) {
    el("appNotice").textContent = message;
    el("appNotice").classList.add("visible");
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => el("appNotice").classList.remove("visible"), 4500);
  }

  function setLogin(authorized) {
    el("loginView").hidden = authorized;
    el("chatView").hidden = !authorized;
    el("logoutBtn").hidden = !authorized;
    el("connectionStatus").textContent = authorized ? "已安全连接" : "未连接";
    if (!authorized) {
      history.length = 0;
      el("messages").replaceChildren(welcomeNode);
      el("modelSelect").replaceChildren();
      modelCapabilities.clear();
      clearImage();
    }
  }

  async function jsonApi(path, options = {}) {
    const response = await fetch(originAPI + path, {
      credentials: "same-origin",
      cache: "no-store",
      ...options
    });
    let data;
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) {
      if (response.status === 401 || response.status === 403) {
        if (path !== "login") setLogin(false);
      }
      throw new Error(data.error || ("HTTP " + response.status));
    }
    return data;
  }

  function addMessage(role, value) {
    welcomeNode.remove();
    const wrapper = document.createElement("div");
    wrapper.className = "message " + role;
    const label = document.createElement("span");
    label.className = "role";
    label.textContent = role === "user" ? "你" : "S3-Voice";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = value;
    wrapper.append(label, bubble);
    el("messages").appendChild(wrapper);
    scrollToBottom(true);
    return bubble;
  }

  function scrollToBottom(force = false) {
    const view = el("messages");
    const distance = view.scrollHeight - view.scrollTop - view.clientHeight;
    // Respect readers scrolling through an earlier answer.
    if (force || distance <= 130) view.scrollTop = view.scrollHeight;
  }

  function addReplyCopy(bubble) {
    const parent = bubble.parentElement;
    if (!parent) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-reply";
    button.textContent = "复制回复";
    button.setAttribute("aria-label", "复制 AI 回复");
    button.addEventListener("click", async () => {
      if (!navigator.clipboard?.writeText) {
        notify("当前浏览器无法直接复制，请长按选择文字。");
        return;
      }
      try {
        await navigator.clipboard.writeText(bubble.textContent);
        button.textContent = "已复制";
        notify("已复制回复");
        setTimeout(() => { if (button.isConnected) button.textContent = "复制回复"; }, 1800);
      } catch {
        notify("复制失败，请长按选择文字。");
      }
    });
    parent.appendChild(button);
  }

  function clearImage() {
    pendingImage = null;
    const picker = el("imageFileInput");
    if (picker) picker.value = "";
    const preview = el("imagePreview");
    if (preview) preview.hidden = true;
    const thumb = el("imagePreviewThumb");
    if (thumb) thumb.removeAttribute("src");
  }

  function refreshModelTools() {
    const capability = modelCapabilities.get(el("modelSelect").value) || {};
    const web = el("searchButton");
    const image = el("imageButton");
    if (web) {
      web.disabled = !capability.web_search;
      web.title = capability.web_search ? "联网搜索（点击可关闭）" : "当前模型尚未启用官方联网工具";
      searchEnabled = Boolean(capability.web_search);
      web.setAttribute("aria-pressed", String(searchEnabled));
    }
    if (image) {
      image.disabled = !capability.vision;
      image.title = capability.vision ? "添加图片" : "当前模型尚未启用视觉输入";
    }
    if (!capability.vision) clearImage();
  }

  function displaySources(bubble, sources, googleSuggestions = null) {
    const valid = sources.filter((item) => {
      if (!item || typeof item.url !== "string") return false;
      try {
        const url = new URL(item.url);
        return url.protocol === "https:" && !url.username && !url.password;
      } catch { return false; }
    }).slice(0, 8);
    if ((!valid.length && !googleSuggestions) || !bubble.parentElement) return;
    const group = document.createElement("div");
    group.className = "web-citations";
    for (const source of valid) {
      const link = document.createElement("a");
      link.href = source.url;
      link.rel = "noopener noreferrer";
      link.target = "_blank";
      link.textContent = typeof source.title === "string"
        ? source.title.slice(0, 150) : source.url;
      group.appendChild(link);
    }
    bubble.parentElement.appendChild(group);
    if (typeof googleSuggestions === "string" && googleSuggestions.length <= 12288) {
      // A separately served same-origin document has its own CSP. srcdoc
      // inherits the parent's strict style-src and breaks Google's chips.
      // The sandbox has NO allow-same-origin; only a SHA256-pinned receiver
      // executes in the child. Google CSS never enters WebChat's DOM.
      const frame = document.createElement("iframe");
      frame.className = "google-search-suggestions";
      frame.title = "Google Search 搜索建议";
      frame.setAttribute("sandbox", "allow-scripts allow-popups allow-popups-to-escape-sandbox");
      frame.setAttribute("referrerpolicy", "no-referrer");
      frame.setAttribute("loading", "eager");
      let delivered = false;
      frame.addEventListener("load", () => {
        if (delivered) return;
        delivered = true;
        frame.contentWindow?.postMessage(
          {kind:"s3-google-grounding", html:googleSuggestions}, "*");
      });
      frame.src = "/webui/grounding-frame.html";
      bubble.parentElement.appendChild(frame);
    }
  }

  async function prepareImage(file) {
    if (!file) return;
    if (file.size > 15 * 1024 * 1024) {
      notify("图片文件不能超过 15MB");
      clearImage();
      return;
    }
    const readUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("无法读取图片"));
      reader.readAsDataURL(file);
    });
    const picture = await new Promise((resolve, reject) => {
      const item = new Image();
      item.onload = () => resolve(item);
      item.onerror = () => reject(new Error("无法解码图片，请使用 JPEG/PNG/WebP"));
      item.src = readUrl;
    });
    const side = Math.max(picture.naturalWidth, picture.naturalHeight);
    if (!side) throw new Error("图片尺寸无效");
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 1500 / side);
    canvas.width = Math.max(1, Math.round(picture.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(picture.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("浏览器无法处理此图片");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(picture, 0, 0, canvas.width, canvas.height);
    let image = canvas.toDataURL("image/jpeg", 0.8);
    if (image.length > 2 * 1024 * 1024 * 4 / 3 + 64) {
      canvas.width = Math.max(1, Math.round(canvas.width * 0.68));
      canvas.height = Math.max(1, Math.round(canvas.height * 0.68));
      const smaller = canvas.getContext("2d");
      smaller.fillStyle = "white";
      smaller.fillRect(0, 0, canvas.width, canvas.height);
      smaller.drawImage(picture, 0, 0, canvas.width, canvas.height);
      image = canvas.toDataURL("image/jpeg", 0.68);
    }
    if (image.length > 2 * 1024 * 1024 * 4 / 3 + 64)
      throw new Error("图片压缩后仍超过 2MB，请换一张图片");
    pendingImage = image;
    el("imagePreviewThumb").src = image;
    el("imagePreviewName").textContent = file.name || "已选择图片";
    el("imagePreview").hidden = false;
  }

  function resetChat() {
    if (currentAbort) currentAbort.abort();
    currentAbort = null;
    history.length = 0;
    el("messages").replaceChildren(welcomeNode);
    clearImage();
    busy = false;
    el("sendBtn").disabled = el("modelSelect").options.length === 0;
    el("messageInput").disabled = false;
    el("messageInput").focus();
  }

  async function fetchModels() {
    const data = await jsonApi("models");
    const select = el("modelSelect");
    select.replaceChildren();
    for (const model of data.models || []) {
      if (!model || typeof model.id !== "string" || typeof model.label !== "string") continue;
      const option = document.createElement("option");
      option.value = model.id;
      option.textContent = model.label;
      modelCapabilities.set(model.id, {web_search: model.web_search === true, vision: model.vision === true});
      select.appendChild(option);
    }
    el("sendBtn").disabled = select.options.length === 0;
    refreshModelTools();
    if (!select.options.length) notify("服务器尚未配置文字模型，请先设置 GPT / DeepSeek。");
  }

  async function readStream(response, bubble) {
    if (!response.body) throw new Error("当前浏览器不支持流式聊天");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let received = "";
    let answer = "";
    let completed = false;
    let sources = [];
    let googleSuggestions = null;
    const process = (line) => {
      if (!line.startsWith("data: ")) return;
      const raw = line.slice(6);
      if (raw === "[DONE]") { completed = true; return; }
      let part;
      try { part = JSON.parse(raw); } catch { throw new Error("服务器返回了无效的响应数据"); }
      if (part.error) throw new Error("模型服务不可用，请稍后重试");
      if (Array.isArray(part.sources)) sources = part.sources;
      if (typeof part.google_suggestions === "string") googleSuggestions = part.google_suggestions;
      if (typeof part.delta === "string") {
        answer += part.delta;
        bubble.textContent = answer;
        scrollToBottom();
      }
    };
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        received += decoder.decode(value, {stream:true});
        let pos;
        while ((pos = received.indexOf("\n")) !== -1) {
          const line = received.slice(0, pos).trimEnd();
          received = received.slice(pos + 1);
          process(line);
        }
      }
      if (received) process(received.trimEnd());
      if (!completed || !answer.trim()) throw new Error("模型回复中断或为空");
      displaySources(bubble, sources, googleSuggestions);
      return answer;
    } finally {
      reader.releaseLock();
    }
  }

  async function submitChat(message, imageData = null) {
    if (busy || !message || !el("modelSelect").value) return;
    busy = true;
    el("sendBtn").disabled = true;
    el("messageInput").disabled = true;
    addMessage("user", message + (imageData ? "\n[已附图片]" : ""));
    const assistant = addMessage("assistant", "正在思考…");
    const turn = {role:"user", content:message};
    const toSend = [...history.slice(-18), turn];
    const controller = new AbortController();
    currentAbort = controller;

    try {
      const response = await fetch(originAPI + "chat", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: {"Content-Type":"application/json", "Accept":"text/event-stream"},
        body: JSON.stringify({
          model: el("modelSelect").value, messages: toSend, search: searchEnabled,
          ...(imageData ? {image_data: imageData} : {})
        }),
        signal: controller.signal
      });
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) setLogin(false);
        throw new Error("HTTP " + response.status);
      }
      const answer = await readStream(response, assistant);
      addReplyCopy(assistant);
      history.push(turn, {role:"assistant", content:answer});
      if (history.length > 20) history.splice(0, history.length - 20);
    } catch (err) {
      if (err.name === "AbortError") assistant.textContent = "本次回答已取消";
      else {
        assistant.textContent = "回复失败，请重试。";
        notify("文字聊天失败：" + (err.message || "网络错误"));
      }
    } finally {
      if (currentAbort === controller) currentAbort = null;
      busy = false;
      el("sendBtn").disabled = !el("modelSelect").value;
      el("messageInput").disabled = false;
      el("messageInput").focus();
    }
  }


  sidebarToggle.addEventListener("click", toggleSidebar);
  el("sidebarClose").addEventListener("click", () => sidebarDialog.close());
  sidebarDialog.addEventListener("close", setSidebarExpanded);
  sidebarDialog.addEventListener("click", (event) => {
    if (event.target !== sidebarDialog) return;
    const rect = sidebarDialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX >= rect.right ||
        event.clientY < rect.top || event.clientY >= rect.bottom) {
      sidebarDialog.close();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key?.toLowerCase() !== "k" || event.ctrlKey || event.altKey ||
        event.metaKey || event.shiftKey || event.isComposing || event.repeat) return;
    if (event.target?.closest?.('input, textarea, select, [contenteditable], [role="textbox"]')) return;
    event.preventDefault();
    toggleSidebar();
  });

  el("loginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const password = el("ownerPassword").value;
    el("loginBtn").disabled = true;
    el("loginError").textContent = "";
    try {
      await jsonApi("login", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({secret:password})
      });
      el("ownerPassword").value = "";
      setLogin(true);
      await fetchModels();
    } catch {
      el("loginError").textContent = "登录失败，请核对密码或稍后重试。";
    } finally {
      el("loginBtn").disabled = false;
    }
  });

  el("logoutBtn").addEventListener("click", async () => {
    if (currentAbort) currentAbort.abort();
    try { await jsonApi("logout",{method:"POST"}); } catch {}
    setLogin(false);
  });

  el("newChatBtn").addEventListener("click", resetChat);
  el("modelSelect").addEventListener("change", () => {
    resetChat();
    refreshModelTools();
    notify("已切换模型，开始新对话。");
  });
  el("chatForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const input = el("messageInput");
    const text = input.value.trim();
    const imageData = pendingImage;
    if (!text && !imageData) return;
    input.value = "";
    input.style.height = "";
    clearImage();
    submitChat(text || "请分析这张图片。", imageData);
  });
  el("searchButton").addEventListener("click", () => {
    const cap = modelCapabilities.get(el("modelSelect").value) || {};
    if (!cap.web_search) return;
    searchEnabled = !searchEnabled;
    el("searchButton").setAttribute("aria-pressed", String(searchEnabled));
  });
  el("imageButton").addEventListener("click", () => el("imageFileInput").click());
  el("imageRemoveBtn").addEventListener("click", clearImage);
  el("imageFileInput").addEventListener("change", async () => {
    try { await prepareImage(el("imageFileInput").files[0]); }
    catch (error) { clearImage(); notify(error.message || "无法添加图片"); }
  });
  el("messageInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      // On touch devices, keep the virtual keyboard's Enter as newline.
      // The visible Send button submits without changing server behavior.
      if (window.matchMedia?.("(pointer: coarse)")?.matches) return;
      event.preventDefault();
      el("chatForm").requestSubmit();
    }
  });
  el("messageInput").addEventListener("input", () => {
    const input = el("messageInput");
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 145) + "px";
  });

  async function init() {
    try {
      const session = await jsonApi("session");
      setLogin(session.authenticated === true);
      if (session.authenticated) await fetchModels();
    } catch {
      setLogin(false);
      notify("无法连接 WebUI 服务，请检查网络。");
    }
  }
  init();
})();
