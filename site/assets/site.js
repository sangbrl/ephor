/* Shared Language (EN / PT-BR) and Theme (Light / Dark) controller for Ephor GitHub Pages */
(() => {
  const savedLang = localStorage.getItem("ephor_lang") || "en";
  const savedTheme = localStorage.getItem("ephor_theme") || "dark";

  if (savedTheme === "dark") {
    document.documentElement.classList.add("dark");
  }

  window.EphorSite = {
    lang: savedLang,
    setLang(next) {
      this.lang = next;
      localStorage.setItem("ephor_lang", next);
      document.documentElement.lang = next === "pt" ? "pt-BR" : "en";
      document.querySelectorAll("[data-en]").forEach((el) => {
        el.textContent = next === "pt" ? (el.dataset.pt || el.dataset.en) : el.dataset.en;
      });
      document.querySelectorAll("[data-en-html]").forEach((el) => {
        el.innerHTML = next === "pt" ? (el.dataset.ptHtml || el.dataset.enHtml) : el.dataset.enHtml;
      });
      const langBtn = document.getElementById("langToggle");
      if (langBtn) langBtn.textContent = next === "pt" ? "EN" : "PT-BR";
      window.dispatchEvent(new CustomEvent("ephor:langchange", { detail: { lang: next } }));
    },
    toggleTheme() {
      const isDark = document.documentElement.classList.toggle("dark");
      localStorage.setItem("ephor_theme", isDark ? "dark" : "light");
      const btn = document.getElementById("themeToggle");
      if (btn) btn.textContent = isDark ? "Light" : "Dark";
    },
    initChrome() {
      const langBtn = document.getElementById("langToggle");
      if (langBtn) {
        langBtn.addEventListener("click", () => this.setLang(this.lang === "en" ? "pt" : "en"));
      }
      const themeBtn = document.getElementById("themeToggle");
      if (themeBtn) {
        themeBtn.textContent = document.documentElement.classList.contains("dark") ? "Light" : "Dark";
        themeBtn.addEventListener("click", () => this.toggleTheme());
      }
      this.setLang(this.lang);
    },
  };
})();
