// All navigation is ordinary links. Search and clipboard actions run locally.
(() => {
  const byId = (id) => document.getElementById(id);
  const root = document.documentElement;
  const theme = byId("theme");
  function updateTheme() {
    const label = root.dataset.theme === "dark" ? "Use light theme" : "Use dark theme";
    theme.setAttribute("aria-label", label);
    theme.title = label;
  }
  theme.onclick = () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem("easymcp-theme", root.dataset.theme);
    } catch {}
    updateTheme();
  };
  updateTheme();

  const chapters = byId("chapters");
  const drawer = byId("drawer");
  const main = byId("content");
  byId("menu").onclick = () => {
    drawer.append(chapters);
    byId("menu").setAttribute("aria-expanded", "true");
    drawer.showModal();
  };
  drawer.onclose = () => {
    main.before(chapters);
    byId("menu").setAttribute("aria-expanded", "false");
  };
  byId("close-menu").onclick = () => drawer.close();
  matchMedia("(min-width:861px)").addEventListener("change", (e) => {
    if (e.matches) drawer.close();
  });

  const finder = byId("finder");
  const query = byId("query");
  const matches = byId("matches");
  let current = 0;
  function select(index, moveFocus = false) {
    const links = matches.children;
    if (!links.length || links[0].tagName !== "A") return;
    current = (index + links.length) % links.length;
    for (const [i, item] of Array.from(links).entries()) {
      item.classList.toggle("active", i === current);
    }
    if (moveFocus) links[current].focus();
  }
  function results() {
    matches.replaceChildren();
    const terms = query.value.toLowerCase().split(/\s+/).filter(Boolean);
    const ranked = [];
    for (const entry of manualIndex) {
      const title = entry.title.toLowerCase();
      const heading = entry.heading.toLowerCase();
      const body = entry.body.toLowerCase();
      if (!terms.length && entry.href.includes("#")) continue;
      const scores = terms.map((t) =>
        heading === t ? 15 : heading.includes(t) ? 9 : title.includes(t) ? 5 : body.includes(t) ? 1 : 0,
      );
      if (!scores.includes(0)) {
        const weight = scores.reduce((a, b) => a + b, 0) + (entry.href.includes("#") ? 0 : 1);
        ranked.push({ entry, weight });
      }
    }
    ranked.sort((a, b) => b.weight - a.weight);
    for (const { entry } of ranked.slice(0, 24)) {
      const item = document.createElement("a");
      item.href = entry.href;
      const heading = document.createElement("strong");
      heading.textContent = entry.heading;
      const text = document.createElement("span");
      const pos = terms.length ? entry.body.toLowerCase().indexOf(terms[0]) : 0;
      const start = pos > 45 ? entry.body.lastIndexOf(" ", pos - 20) + 1 : 0;
      const excerpt = entry.body.slice(start, start + 100);
      text.textContent =
        (entry.href.includes("#") ? entry.title + (excerpt ? " · " : "") : "") +
        (start ? "…" : "") +
        excerpt +
        (entry.body.length > start + 100 ? "…" : "");
      item.append(heading, text);
      item.onclick = () => finder.close();
      item.onfocus = () => select([...matches.children].indexOf(item));
      matches.append(item);
    }
    if (!ranked.length) {
      const empty = document.createElement("p");
      empty.textContent = "No matches. Try a tool name, setting or error code.";
      matches.append(empty);
    }
    byId("summary").textContent = Math.min(24, ranked.length) + " results";
    matches.scrollTop = 0;
    select(0);
  }
  function openSearch() {
    query.value = "";
    results();
    finder.showModal();
    query.focus();
  }
  if (!/Mac|iPhone|iPad/.test(navigator.platform)) {
    document.querySelector("#search kbd").textContent = "Ctrl K";
  }
  byId("search").onclick = openSearch;
  byId("dismiss").onclick = () => finder.close();
  query.oninput = results;
  for (const panel of [finder, drawer]) {
    panel.addEventListener("click", (e) => {
      if (e.target !== panel) return;
      const box = panel.getBoundingClientRect();
      if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)
        panel.close();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      if (drawer.open) drawer.close();
      finder.open ? finder.close() : openSearch();
    } else if (finder.open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      const direction = e.key === "ArrowDown" ? 1 : -1;
      select(e.target === query && direction > 0 ? 0 : current + direction, true);
    } else if (finder.open && e.target === query && e.key === "Enter") {
      matches.querySelector(".active")?.click();
    }
  });

  document.querySelectorAll("[data-copy]").forEach((button) => {
    const label = button.querySelector("span");
    const original = label.textContent;
    const symbol = button.querySelector("use");
    let reset;
    button.onclick = async () => {
      const text =
        button.dataset.copy === "page"
          ? JSON.parse(byId("markdown").textContent)
          : button.closest(".snippet, .command").querySelector("code").textContent;
      try {
        await navigator.clipboard.writeText(text);
        label.textContent = "Copied";
        symbol.setAttribute("href", "assets/icons.svg#check");
      } catch {
        label.textContent = "Select and copy";
        const area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("aria-label", "Select and copy this text");
        area.className = "manual-copy";
        button.closest(".snippet, .command, aside, .mobile-toc").after(area);
        area.focus();
        area.select();
        area.onblur = () => area.remove();
      }
      byId("feedback").textContent = label.textContent;
      clearTimeout(reset);
      reset = setTimeout(() => {
        label.textContent = original;
        symbol.setAttribute("href", "assets/icons.svg#copy");
        byId("feedback").textContent = "";
      }, 1800);
    };
  });

  const headings = Array.from(document.querySelectorAll("article h2"));
  const pointers = document.querySelectorAll(".toc a");
  const mobileIndex = document.querySelector(".mobile-toc");
  mobileIndex.addEventListener("click", (e) => {
    if (e.target.closest("a")) mobileIndex.open = false;
  });
  let active;
  function track() {
    const last = Math.ceil(scrollY + innerHeight) >= root.scrollHeight;
    const threshold = document.querySelector(".mast").offsetHeight + 64;
    let destination = headings[0];
    for (const h of headings) {
      if (!last && h.getBoundingClientRect().top > threshold) break;
      destination = h;
    }
    if (!destination || destination === active) return;
    active = destination;
    for (const link of pointers) {
      if (link.hash === "#" + destination.id) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
  }
  track();
  addEventListener("scroll", track, { passive: true });
  addEventListener("resize", track);
  addEventListener("load", track);
})();
