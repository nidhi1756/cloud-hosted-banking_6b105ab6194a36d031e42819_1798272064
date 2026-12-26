/* CloudBank Analytics — Dashboard Sidebar & Chart.js Controller */

document.addEventListener("DOMContentLoaded", () => {
  const sidebar = document.getElementById("cbSidebar");
  const backdrop = document.getElementById("cbSidebarBackdrop");
  const toggleBtn = document.getElementById("cbSidebarToggle");
  const closeBtn = document.getElementById("cbSidebarClose");

  const setDrawerOpen = (open) => {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    if (backdrop) backdrop.classList.toggle("is-open", open);
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", String(open));
  };

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const nextState = !sidebar?.classList.contains("is-open");
      setDrawerOpen(nextState);
    });
  }

  if (closeBtn) {
    closeBtn.addEventListener("click", () => setDrawerOpen(false));
  }

  if (backdrop) {
    backdrop.addEventListener("click", () => setDrawerOpen(false));
  }

  // Monthly Transaction Line Chart
  const chartCanvas = document.getElementById("cbMonthlyTransactionsChart");
  const chartDataEl = document.getElementById("cbDashboardChartData");

  if (chartCanvas && chartDataEl && typeof Chart !== "undefined") {
    try {
      const payload = JSON.parse(chartDataEl.textContent || "{}");
      const ctx = chartCanvas.getContext("2d");
      const gradient = ctx.createLinearGradient(0, 0, 0, 240);
      gradient.addColorStop(0, "rgba(23, 105, 224, 0.22)");
      gradient.addColorStop(1, "rgba(23, 105, 224, 0.01)");

      new Chart(ctx, {
        type: "line",
        data: {
          labels: payload.labels || [],
          datasets: [
            {
              label: "Transaction Volume (₹)",
              data: payload.volume || [],
              borderColor: "#1769E0",
              backgroundColor: gradient,
              borderWidth: 3,
              fill: true,
              tension: 0.36,
              pointRadius: 4,
              pointHoverRadius: 6,
              pointBackgroundColor: "#FFFFFF",
              pointBorderColor: "#1769E0",
              pointBorderWidth: 2.5,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: "#102B50",
              titleColor: "#CBD5E1",
              bodyColor: "#FFFFFF",
              padding: 10,
              cornerRadius: 10,
              displayColors: false,
              callbacks: {
                label: (item) => {
                  const val = Number(item.raw || 0);
                  return "₹ " + val.toLocaleString("en-IN");
                },
              },
            },
          },
          scales: {
            x: {
              grid: { display: false },
              ticks: { color: "#718096", font: { family: "Inter", size: 12 } },
            },
            y: {
              beginAtZero: true,
              grid: { color: "#EDF2F7" },
              ticks: {
                color: "#718096",
                font: { family: "Inter", size: 12 },
                callback: (value) => "₹" + Number(value).toLocaleString("en-IN"),
              },
            },
          },
        },
      });
    } catch (err) {
      console.error("Failed to initialize dashboard chart:", err);
    }
  }
});
