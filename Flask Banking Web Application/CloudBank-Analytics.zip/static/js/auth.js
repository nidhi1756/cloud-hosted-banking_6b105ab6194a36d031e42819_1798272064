/* CloudBank Analytics — Auth Form Interactions */

document.addEventListener("DOMContentLoaded", () => {
  // Show / Hide Password Toggles
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = document.getElementById(targetId);
      if (!input) return;

      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      btn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
      btn.setAttribute("aria-pressed", String(isHidden));

      const eyeOpen = btn.querySelector("[data-eye-open]");
      const eyeClosed = btn.querySelector("[data-eye-closed]");
      if (eyeOpen && eyeClosed) {
        eyeOpen.classList.toggle("d-none", isHidden);
        eyeClosed.classList.toggle("d-none", !isHidden);
      }
    });
  });

  // Live password match helper on registration
  const regForm = document.getElementById("cbRegisterForm");
  if (regForm) {
    const pwd = document.getElementById("regPassword");
    const confirmPwd = document.getElementById("regConfirmPassword");
    const clientMatchMsg = document.getElementById("cbConfirmClientError");

    const checkMatch = () => {
      if (!pwd || !confirmPwd || !clientMatchMsg) return;
      if (confirmPwd.value && pwd.value !== confirmPwd.value) {
        confirmPwd.classList.add("is-invalid");
        clientMatchMsg.textContent = "Passwords do not match.";
        clientMatchMsg.classList.remove("d-none");
      } else {
        if (!clientMatchMsg.dataset.serverError) {
          confirmPwd.classList.remove("is-invalid");
        }
        clientMatchMsg.textContent = "";
        clientMatchMsg.classList.add("d-none");
      }
    };

    if (pwd && confirmPwd) {
      confirmPwd.addEventListener("input", checkMatch);
      pwd.addEventListener("input", checkMatch);
    }
  }
});
