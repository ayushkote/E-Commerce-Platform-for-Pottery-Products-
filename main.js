document.addEventListener("DOMContentLoaded", () => {
  const languageSelect = document.getElementById("languageSelect");
  const translationStatus = document.getElementById("translationStatus");
  let translateScriptRequested = false;
  let selectedLanguage = window.localStorage.getItem("prathmeshLanguage") || "";

  if (languageSelect && selectedLanguage) languageSelect.value = selectedLanguage;

  function requestTranslation() {
    if (!selectedLanguage) return;
    if (translationStatus) translationStatus.textContent = "Loading translator...";
    if (window.google?.translate) {
      applySelectedLanguage();
      return;
    }
    if (translateScriptRequested) return;
    translateScriptRequested = true;
    const script = document.createElement("script");
    script.src = "https://translate.google.com/translate_a/element.js?cb=googleTranslateElementInit";
    script.onerror = () => {
      if (translationStatus) translationStatus.textContent = "Translator is unavailable. Check your internet connection.";
    };
    document.head.appendChild(script);
  }

  function applySelectedLanguage(attempt = 0) {
    const translateSelect = document.querySelector("#google_translate_element select.goog-te-combo");
    if (translateSelect) {
      translateSelect.value = selectedLanguage === "en" ? "" : selectedLanguage;
      translateSelect.dispatchEvent(new Event("change", {bubbles: true}));
      if (translationStatus) translationStatus.textContent = selectedLanguage === "en" ? "Showing original language." : "Translating page...";
      return;
    }
    if (attempt < 40) window.setTimeout(() => applySelectedLanguage(attempt + 1), 150);
    else if (translationStatus) translationStatus.textContent = "Translator is unavailable. Check your internet connection.";
  }

  window.googleTranslateElementInit = () => {
    new google.translate.TranslateElement({
      pageLanguage: "en",
      includedLanguages: "en,hi,mr,ur,ta,te,kn,ml,gu,pa,bn,or,as,ne,sa,sd,ks,kok,mai,mni",
      autoDisplay: false
    }, "google_translate_element");
    applySelectedLanguage();
  };

  languageSelect?.addEventListener("change", () => {
    selectedLanguage = languageSelect.value;
    if (!selectedLanguage) return;
    window.localStorage.setItem("prathmeshLanguage", selectedLanguage);
    document.documentElement.lang = selectedLanguage;
    document.documentElement.dir = selectedLanguage === "ur" ? "rtl" : "ltr";
    requestTranslation();
  });

  if (selectedLanguage) {
    document.documentElement.lang = selectedLanguage;
    document.documentElement.dir = selectedLanguage === "ur" ? "rtl" : "ltr";
    requestTranslation();
  }

  const revealItems = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    const revealObserver = new IntersectionObserver((entries, observer) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, {threshold: 0.14});
    revealItems.forEach(item => revealObserver.observe(item));
  } else {
    revealItems.forEach(item => item.classList.add("is-visible"));
  }

  const menuBtn = document.getElementById("menuBtn");
  const nav = document.getElementById("mainNav");
  if (menuBtn && nav) menuBtn.addEventListener("click", () => nav.classList.toggle("open"));

  document.querySelectorAll("#mainNav a").forEach(a => a.addEventListener("click", () => nav?.classList.remove("open")));

  const search = document.getElementById("searchBox");
  const items = [...document.querySelectorAll(".product-item")];
  const buttons = [...document.querySelectorAll("#filters button")];
  let filter = "All";

  function apply() {
    const term = (search?.value || "").toLowerCase().trim();
    items.forEach(item => {
      const okFilter = filter === "All" || item.dataset.category === filter;
      const okSearch = !term || item.dataset.name.includes(term);
      item.style.display = okFilter && okSearch ? "" : "none";
    });
  }
  buttons.forEach(btn => btn.addEventListener("click", () => {
    buttons.forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    filter = btn.dataset.filter;
    apply();
  }));
  search?.addEventListener("input", apply);

  const form = document.getElementById("enquiryForm");
  const status = document.getElementById("formStatus");
  form?.addEventListener("submit", async e => {
    e.preventDefault();
    status.textContent = "Sending...";
    try {
      const res = await fetch(form.action, {method:"POST", body:new FormData(form)});
      const data = await res.json();
      status.textContent = data.message;
      if (data.ok) form.reset();
    } catch {
      status.textContent = "Please try again or contact us on WhatsApp.";
    }
  });

  const year = document.getElementById("year");
  if (year) year.textContent = new Date().getFullYear();
});
