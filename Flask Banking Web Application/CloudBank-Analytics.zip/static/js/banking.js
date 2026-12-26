/* CloudBank Analytics — Deposit, Withdrawal, and Transfer Interactions */

document.addEventListener("DOMContentLoaded", () => {
  // Quick amount chips
  document.querySelectorAll("[data-quick-amount]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-target-input");
      const input = document.getElementById(targetId);
      if (!input) return;
      input.value = btn.getAttribute("data-quick-amount") || "";
      input.focus();
    });
  });

  // Prevent accidental double form submission in the UI
  document.querySelectorAll("form[data-single-submit]").forEach((form) => {
    form.addEventListener("submit", () => {
      const submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn && !submitBtn.disabled) {
        submitBtn.disabled = true;
        const loadingLabel = submitBtn.getAttribute("data-loading-text");
        if (loadingLabel) {
          submitBtn.textContent = loadingLabel;
        }
      }
    });
  });

  // Recipient Account Verification on Transfer Page
  const verifyBtn = document.getElementById("cbVerifyRecipientBtn");
  const recipientInput = document.getElementById("recipientAccount");
  const previewBox = document.getElementById("cbRecipientPreview");

  if (verifyBtn && recipientInput && previewBox) {
    const verifyRecipient = async () => {
      const accountNumber = (recipientInput.value || "").trim();
      if (!accountNumber) {
        previewBox.classList.add("d-none");
        return;
      }

      const lookupUrl = verifyBtn.getAttribute("data-lookup-url");
      try {
        const res = await fetch(`${lookupUrl}?account_number=${encodeURIComponent(accountNumber)}`, {
          headers: { Accept: "application/json" },
        });
        const data = await res.json();
        previewBox.classList.remove("d-none", "cb-recipient-preview--valid", "cb-recipient-preview--invalid");
        if (res.ok && data.found) {
          previewBox.classList.add("cb-recipient-preview--valid");
          previewBox.textContent = `Verified Recipient: ${data.recipient.owner_name} (${data.recipient.account_number}) • ${data.recipient.status}`;
        } else {
          previewBox.classList.add("cb-recipient-preview--invalid");
          previewBox.textContent = data.error || "Recipient account not found.";
        }
      } catch (_err) {
        previewBox.classList.remove("d-none", "cb-recipient-preview--valid");
        previewBox.classList.add("cb-recipient-preview--invalid");
        previewBox.textContent = "Unable to verify recipient right now.";
      }
    };

    verifyBtn.addEventListener("click", verifyRecipient);
    recipientInput.addEventListener("blur", () => {
      if ((recipientInput.value || "").trim().length >= 6) {
        verifyRecipient();
      }
    });
  }
});
