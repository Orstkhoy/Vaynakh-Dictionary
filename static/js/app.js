(() => {
  const THEME_KEY = "vaynakh_theme";
  const colorSchemeMeta = document.querySelector('meta[name="color-scheme"]');
  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  const state = {
    mode: "idle", // idle | search | category
    query: "",
    lang: "all",
    category: "",
    offset: 0,
    limit: 20,
    total: 0,
    hasMore: false,
    showScripts: false,
    lastEntries: [],
    lastSpotlight: null,
    lastSpotlightKind: "Word of the Day",
  };

  const el = {
    statsPill: document.getElementById("stats-pill"),
    themeBtn: document.getElementById("theme-btn"),
    randomBtn: document.getElementById("random-btn"),
    wotdBtn: document.getElementById("wotd-btn"),
    searchForm: document.getElementById("search-form"),
    searchInput: document.getElementById("search-input"),
    showScripts: document.getElementById("show-scripts"),
    spotlightLabel: document.getElementById("spotlight-label"),
    spotlightBody: document.getElementById("spotlight-body"),
    translitInput: document.getElementById("translit-input"),
    translitLatin: document.getElementById("translit-latin"),
    translitAscii: document.getElementById("translit-ascii"),
    copyTranslit: document.getElementById("copy-translit"),
    resultsTitle: document.getElementById("results-title"),
    resultsList: document.getElementById("results-list"),
    clearBtn: document.getElementById("clear-btn"),
    loadMoreWrap: document.getElementById("load-more-wrap"),
    loadMoreBtn: document.getElementById("load-more-btn"),
    catList: document.getElementById("cat-list"),
  };

  // --- Color scheme management (2-state override reverting to system default) ---

  function getStoredTheme() {
    try {
      const value = localStorage.getItem(THEME_KEY);
      return value === "light" || value === "dark" ? value : null;
    } catch (_) {
      return null;
    }
  }

  function getEffectiveTheme() {
    return getStoredTheme() ?? (darkQuery.matches ? "dark" : "light");
  }

  function applyTheme(stored) {
    if (colorSchemeMeta) {
      colorSchemeMeta.content = stored ?? "light dark";
    }
    const effective = stored ?? (darkQuery.matches ? "dark" : "light");
    el.themeBtn.textContent = effective === "dark" ? "Light mode" : "Dark mode";
  }

  el.themeBtn.addEventListener("click", () => {
    const systemTheme = darkQuery.matches ? "dark" : "light";
    const target = getEffectiveTheme() === "dark" ? "light" : "dark";
    const nextStored = target === systemTheme ? null : target;
    try {
      if (nextStored) {
        localStorage.setItem(THEME_KEY, nextStored);
      } else {
        localStorage.removeItem(THEME_KEY);
      }
    } catch (_) {}
    applyTheme(nextStored);
  });

  window.addEventListener("storage", (event) => {
    if (event.key === THEME_KEY) {
      applyTheme(getStoredTheme());
    }
  });

  darkQuery.addEventListener("change", () => {
    if (!getStoredTheme()) {
      applyTheme(null);
    }
  });

  applyTheme(getStoredTheme());

  // --- API & cancellation helpers ---

  let activeListController = null;
  let activeTranslitController = null;

  async function getJson(url, signal) {
    const resp = await fetch(url, {
      headers: { Accept: "application/json" },
      signal,
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.json();
  }

  function primaryWord(item) {
    return item.chechen_latin || item.chechen_word || "—";
  }

  function primaryMeaning(item) {
    if (item.english_translation && item.english_translation !== item.russian_translation) {
      return item.english_translation;
    }
    return item.russian_latin || item.english_translation || "—";
  }

  // --- Rendering ---

  function renderSpotlight(item, label) {
    state.lastSpotlight = item;
    state.lastSpotlightKind = label;
    el.spotlightLabel.textContent = label + (item.date ? ` · ${item.date}` : "");
    el.spotlightBody.textContent = "";

    const wordEl = document.createElement("div");
    wordEl.className = "featured-word";
    wordEl.textContent = primaryWord(item);
    el.spotlightBody.appendChild(wordEl);

    const meaningEl = document.createElement("p");
    meaningEl.className = "featured-meaning";
    meaningEl.textContent = primaryMeaning(item);
    el.spotlightBody.appendChild(meaningEl);

    const meta = document.createElement("div");
    meta.className = "meta-row";

    if (item.part_of_speech) {
      const pos = document.createElement("span");
      pos.className = "tag";
      pos.textContent = item.part_of_speech;
      meta.appendChild(pos);
    }
    if (item.category) {
      const cat = document.createElement("span");
      cat.className = "tag";
      cat.textContent = item.category;
      meta.appendChild(cat);
    }
    if (item.pronunciation) {
      const pron = document.createElement("span");
      pron.textContent = `/${item.pronunciation}/`;
      meta.appendChild(pron);
    }
    if (state.showScripts && item.chechen_word && item.chechen_word !== item.chechen_latin) {
      const orig = document.createElement("span");
      orig.textContent = item.chechen_word;
      meta.appendChild(orig);
    }
    el.spotlightBody.appendChild(meta);
  }

  function buildEntryCard(item) {
    const card = document.createElement("article");
    card.className = "entry";

    const top = document.createElement("div");
    top.className = "entry-top";

    const head = document.createElement("div");
    head.className = "entry-head";
    head.textContent = primaryWord(item);
    top.appendChild(head);

    const badges = document.createElement("div");
    badges.className = "meta-row";
    if (item.part_of_speech) {
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = item.part_of_speech;
      badges.appendChild(tag);
    }
    if (item.category) {
      const cat = document.createElement("span");
      cat.className = "tag";
      cat.textContent = item.category;
      badges.appendChild(cat);
    }
    top.appendChild(badges);
    card.appendChild(top);

    const meaning = document.createElement("div");
    meaning.className = "entry-meaning";
    meaning.textContent = primaryMeaning(item);
    card.appendChild(meaning);

    const secondaryParts = [];
    if (item.pronunciation) secondaryParts.push(`/${item.pronunciation}/`);
    if (item.russian_latin && item.russian_latin !== primaryMeaning(item)) {
      secondaryParts.push(`Gloss: ${item.russian_latin}`);
    }
    if (state.showScripts) {
      if (item.chechen_word) secondaryParts.push(`Original: ${item.chechen_word}`);
      if (item.russian_translation && item.russian_translation !== item.english_translation) {
        secondaryParts.push(`Ref: ${item.russian_translation}`);
      }
    }
    if (secondaryParts.length) {
      const sec = document.createElement("div");
      sec.className = "entry-secondary";
      sec.textContent = secondaryParts.join(" · ");
      card.appendChild(sec);
    }

    if (item.example_chechen_latin || item.example_english) {
      const ex = document.createElement("div");
      ex.className = "entry-example";
      const line1 = document.createElement("div");
      line1.textContent = item.example_chechen_latin || item.example_chechen || "";
      ex.appendChild(line1);
      if (item.example_english) {
        const line2 = document.createElement("div");
        line2.className = "entry-secondary";
        line2.textContent = item.example_english;
        ex.appendChild(line2);
      }
      card.appendChild(ex);
    }

    return card;
  }

  function renderEntries(entries, append) {
    if (!append) {
      el.resultsList.textContent = "";
      state.lastEntries = [];
    }
    state.lastEntries.push(...entries);

    if (state.lastEntries.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "No matching entries found. Try simpler Latin spelling (diacritics are optional).";
      el.resultsList.appendChild(empty);
    } else {
      const frag = document.createDocumentFragment();
      for (const item of entries) {
        frag.appendChild(buildEntryCard(item));
      }
      el.resultsList.appendChild(frag);
    }

    el.loadMoreWrap.classList.toggle("hidden", !state.hasMore);
    el.clearBtn.classList.toggle("hidden", state.mode === "idle");
  }

  // --- Actions ---

  async function runSearch(append = false) {
    const q = el.searchInput.value.trim();
    if (!q) {
      clearResults();
      return;
    }

    if (activeListController) activeListController.abort();
    activeListController = new AbortController();
    const { signal } = activeListController;

    const requestOffset = append ? state.offset : 0;
    state.mode = "search";
    state.query = q;

    el.resultsTitle.textContent = "Searching…";
    try {
      const params = new URLSearchParams({
        q,
        lang: state.lang,
        limit: String(state.limit),
        offset: String(requestOffset),
      });
      const data = await getJson(`/search?${params.toString()}`, signal);
      const results = data.results || [];
      state.total = data.total || 0;
      state.hasMore = Boolean(data.has_more);
      state.offset = requestOffset + results.length;
      el.resultsTitle.textContent = `Found ${state.total.toLocaleString()} result${state.total === 1 ? "" : "s"} for "${q}"`;
      renderEntries(results, append);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      el.resultsTitle.textContent = "Search failed. Check API connection.";
    }
  }

  async function runCategory(name, append = false) {
    if (activeListController) activeListController.abort();
    activeListController = new AbortController();
    const { signal } = activeListController;

    const requestOffset = append ? state.offset : 0;
    state.mode = "category";
    state.category = name;

    el.resultsTitle.textContent = `Loading category "${name}"…`;
    try {
      const params = new URLSearchParams({
        limit: String(state.limit),
        offset: String(requestOffset),
      });
      const data = await getJson(`/category/${encodeURIComponent(name)}?${params.toString()}`, signal);
      const words = data.words || [];
      state.total = data.count || words.length;
      state.hasMore = Boolean(data.has_more);
      state.offset = requestOffset + words.length;
      el.resultsTitle.textContent = `Category "${name}" · ${state.total.toLocaleString()} entries`;
      renderEntries(words, append);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      el.resultsTitle.textContent = "Could not load category.";
    }
  }

  function clearResults() {
    if (activeListController) activeListController.abort();
    state.mode = "idle";
    state.query = "";
    state.category = "";
    state.offset = 0;
    state.hasMore = false;
    state.lastEntries = [];
    el.searchInput.value = "";
    el.resultsList.textContent = "";
    el.resultsTitle.textContent = "Type a word above or pick a category below.";
    el.loadMoreWrap.classList.add("hidden");
    el.clearBtn.classList.add("hidden");
  }

  async function loadStats() {
    try {
      const data = await getJson("/stats");
      el.statsPill.textContent = "";
      const strong = document.createElement("strong");
      strong.textContent = Number(data.total_words || 0).toLocaleString();
      el.statsPill.appendChild(strong);
      el.statsPill.appendChild(document.createTextNode(" words"));
    } catch (_) {
      el.statsPill.textContent = "API offline";
    }
  }

  async function loadWordOfDay() {
    try {
      const data = await getJson("/word-of-day");
      renderSpotlight(data, "Word of the Day");
    } catch (_) {
      el.spotlightBody.textContent = "Dataset not loaded yet.";
    }
  }

  async function loadRandomWord() {
    try {
      const data = await getJson("/random");
      renderSpotlight(data, "Random Entry");
    } catch (_) {}
  }

  async function loadCategories() {
    try {
      const data = await getJson("/categories");
      const cats = Object.entries(data.categories || {}).slice(0, 24);
      el.catList.textContent = "";
      for (const [name, count] of cats) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cat-btn";
        btn.appendChild(document.createTextNode(name));
        const span = document.createElement("span");
        span.className = "cat-count";
        span.textContent = Number(count).toLocaleString();
        btn.appendChild(span);
        btn.addEventListener("click", () => {
          runCategory(name, false);
          el.resultsTitle.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });
        el.catList.appendChild(btn);
      }
    } catch (_) {}
  }

  // --- Event wiring ---

  let searchTimer = null;
  el.searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (el.searchInput.value.trim().length >= 2) {
        runSearch(false);
      } else if (!el.searchInput.value.trim()) {
        clearResults();
      }
    }, 220);
  });

  el.searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(searchTimer);
    runSearch(false);
  });

  document.querySelectorAll(".chip[data-lang]").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.lang = chip.dataset.lang;
      document.querySelectorAll(".chip[data-lang]").forEach((other) => {
        other.setAttribute("aria-pressed", String(other === chip));
      });
      if (el.searchInput.value.trim()) runSearch(false);
    });
  });

  el.showScripts.addEventListener("change", () => {
    state.showScripts = el.showScripts.checked;
    if (state.lastSpotlight) {
      renderSpotlight(state.lastSpotlight, state.lastSpotlightKind);
    }
    if (state.lastEntries.length) {
      const snapshot = [...state.lastEntries];
      renderEntries(snapshot, false);
    }
  });

  el.loadMoreBtn.addEventListener("click", () => {
    if (state.mode === "search") runSearch(true);
    else if (state.mode === "category") runCategory(state.category, true);
  });

  el.clearBtn.addEventListener("click", clearResults);
  el.randomBtn.addEventListener("click", loadRandomWord);
  el.wotdBtn.addEventListener("click", loadWordOfDay);

  let translitTimer = null;
  el.translitInput.addEventListener("input", () => {
    clearTimeout(translitTimer);
    if (activeTranslitController) activeTranslitController.abort();
    const text = el.translitInput.value.trim();
    if (!text) {
      el.translitLatin.textContent = "—";
      el.translitAscii.textContent = "ASCII fallback appears here";
      return;
    }
    translitTimer = setTimeout(async () => {
      activeTranslitController = new AbortController();
      try {
        const data = await getJson(
          `/transliterate?text=${encodeURIComponent(text)}`,
          activeTranslitController.signal
        );
        el.translitLatin.textContent = data.latin || "—";
        el.translitAscii.textContent = `ASCII: ${data.latin_ascii_fallback || "—"}`;
      } catch (err) {
        if (err && err.name === "AbortError") return;
        el.translitLatin.textContent = "Error";
      }
    }, 160);
  });

  el.copyTranslit.addEventListener("click", async () => {
    const text = el.translitLatin.textContent.trim();
    if (!text || text === "—") return;
    try {
      await navigator.clipboard.writeText(text);
      el.copyTranslit.textContent = "Copied";
      setTimeout(() => {
        el.copyTranslit.textContent = "Copy";
      }, 1200);
    } catch (_) {}
  });

  document.addEventListener("keydown", (event) => {
    if (
      event.key === "/" &&
      document.activeElement !== el.searchInput &&
      document.activeElement !== el.translitInput
    ) {
      event.preventDefault();
      el.searchInput.focus();
    }
  });

  loadStats();
  loadWordOfDay();
  loadCategories();
})();
