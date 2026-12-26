/* CloudBank Analytics — Financial Analytics Chart.js Controller */

document.addEventListener("DOMContentLoaded", () => {
  const periodSelect = document.getElementById("cbAnalyticsPeriod");
  const customRangeWrap = document.getElementById("cbCustomRangeFields");
  const filterForm = document.getElementById("cbAnalyticsFilterForm");

  if (periodSelect && customRangeWrap) {
    const syncCustomFields = () => {
      const isCustom = periodSelect.value === "custom";
      customRangeWrap.classList.toggle("d-none", !isCustom);
    };
    periodSelect.addEventListener("change", () => {
      syncCustomFields();
      if (periodSelect.value !== "custom" && filterForm) {
        filterForm.submit();
      }
    });
    syncCustomFields();
  }

  const dataEl = document.getElementById("cbAnalyticsChartData");
  if (!dataEl || typeof Chart === "undefined") return;

  let payload = {};
  try {
    payload = JSON.parse(dataEl.textContent || "{}");
  } catch (err) {
    console.error("Invalid analytics chart payload:", err);
    return;
  }

  const labels = payload.labels || [];
  const commonTooltip = {
    backgroundColor: "#102B50",
    titleColor: "#CBD5E1",
    bodyColor: "#FFFFFF",
    padding: 10,
    cornerRadius: 10,
  };

  // 1. Transaction Trends (Line Chart)
  const trendsCanvas = document.getElementById("cbTrendsLineChart");
  if (trendsCanvas) {
    new Chart(trendsCanvas.getContext("2d"), {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Deposits",
            data: payload.deposits || [],
            borderColor: "#16A36A",
            backgroundColor: "rgba(22, 163, 106, 0.12)",
            borderWidth: 2.5,
            tension: 0.32,
            fill: false,
            pointRadius: 3.5,
          },
          {
            label: "Withdrawals",
            data: payload.withdrawals || [],
            borderColor: "#E11D48",
            backgroundColor: "rgba(225, 29, 72, 0.12)",
            borderWidth: 2.5,
            tension: 0.32,
            fill: false,
            pointRadius: 3.5,
          },
          {
            label: "Transfers",
            data: payload.transfers || [],
            borderColor: "#1769E0",
            backgroundColor: "rgba(23, 105, 224, 0.12)",
            borderWidth: 2.5,
            tension: 0.32,
            fill: false,
            pointRadius: 3.5,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: { boxWidth: 10, usePointStyle: true, font: { family: "Inter", size: 11 } },
          },
          tooltip: {
            ...commonTooltip,
            callbacks: {
              label: (item) => `${item.dataset.label}: ₹ ${Number(item.raw || 0).toLocaleString("en-IN")}`,
            },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: "#718096", font: { size: 11 } } },
          y: {
            beginAtZero: true,
            grid: { color: "#EDF2F7" },
            ticks: {
              color: "#718096",
              font: { size: 11 },
              callback: (v) => "₹" + Number(v).toLocaleString("en-IN"),
            },
          },
        },
      },
    });
  }

  // 2. Spending & Activity Breakdown (Doughnut Chart)
  const doughnutCanvas = document.getElementById("cbBreakdownDoughnutChart");
  if (doughnutCanvas) {
    const rawValues = payload.breakdown_values || [0, 0, 0];
    const hasData = Boolean(payload.has_data);

    new Chart(doughnutCanvas.getContext("2d"), {
      type: "doughnut",
      data: {
        labels: hasData ? payload.breakdown_labels || [] : ["No Activity"],
        datasets: [
          {
            data: hasData ? rawValues : [1],
            backgroundColor: hasData ? payload.breakdown_colors || [] : ["#E2E8F0"],
            borderWidth: 0,
            hoverOffset: hasData ? 5 : 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "68%",
        plugins: {
          legend: { display: false },
          tooltip: {
            ...commonTooltip,
            enabled: hasData,
            callbacks: {
              label: (item) => `${item.label}: ₹ ${Number(item.raw || 0).toLocaleString("en-IN")}`,
            },
          },
        },
      },
    });
  }

  // 3. Monthly Summary (Bar Chart: Deposits, Withdrawals, Transaction Count)
  const barCanvas = document.getElementById("cbMonthlySummaryBarChart");
  if (barCanvas) {
    new Chart(barCanvas.getContext("2d"), {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Deposits (₹)",
            data: payload.deposits || [],
            backgroundColor: "#1769E0",
            borderRadius: 6,
            yAxisID: "y",
          },
          {
            label: "Withdrawals (₹)",
            data: payload.withdrawals || [],
            backgroundColor: "#93C5FD",
            borderRadius: 6,
            yAxisID: "y",
          },
          {
            label: "Tx Count",
            data: payload.counts || [],
            backgroundColor: "#102B50",
            borderRadius: 6,
            yAxisID: "y1",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: { boxWidth: 10, usePointStyle: true, font: { family: "Inter", size: 11 } },
          },
          tooltip: {
            ...commonTooltip,
            callbacks: {
              label: (item) => {
                const v = Number(item.raw || 0);
                if (item.dataset.yAxisID === "y1") {
                  return `${item.dataset.label}: ${v}`;
                }
                return `${item.dataset.label}: ₹ ${v.toLocaleString("en-IN")}`;
              },
            },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: "#718096", font: { size: 11 } } },
          y: {
            type: "linear",
            position: "left",
            beginAtZero: true,
            grid: { color: "#EDF2F7" },
            ticks: {
              color: "#718096",
              font: { size: 11 },
              callback: (v) => "₹" + Number(v).toLocaleString("en-IN"),
            },
          },
          y1: {
            type: "linear",
            position: "right",
            beginAtZero: true,
            grid: { drawOnChartArea: false },
            ticks: {
              stepSize: 1,
              precision: 0,
              color: "#102B50",
              font: { size: 11 },
            },
          },
        },
      },
    });
  }
});
