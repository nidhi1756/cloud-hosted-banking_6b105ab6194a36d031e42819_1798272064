/* CloudBank Analytics — Shared Frontend Interactions */

document.addEventListener("DOMContentLoaded", () => {
  const toggleBtn = document.getElementById("cbMobileNavToggle");
  const navCollapse = document.getElementById("cbMobileNavMenu");

  if (toggleBtn && navCollapse) {
    toggleBtn.addEventListener("click", () => {
      const isOpen = navCollapse.classList.toggle("is-open");
      toggleBtn.setAttribute("aria-expanded", String(isOpen));
    });

    navCollapse.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        navCollapse.classList.remove("is-open");
        toggleBtn.setAttribute("aria-expanded", "false");
      });
    });
  }
});
