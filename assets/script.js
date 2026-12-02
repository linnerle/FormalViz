document.addEventListener("DOMContentLoaded", function () {
  const schemaContainer = document.getElementById("schema-container");

  if (schemaContainer) {
    const schemaSummary = schemaContainer.querySelector("summary");

    schemaSummary.addEventListener("click", function () {
      schemaContainer.open = !schemaContainer.open;
    });
  }
});

window.dash_clientside = Object.assign({}, window.dash_clientside, {
  clientside: {
    togglePaginationButtons: function (rowCount) {
      const prevButton = document.getElementById("prev-page-btn");
      const nextButton = document.getElementById("next-page-btn");

      if (rowCount > 8) {
        prevButton.style.display = "inline-block";
        nextButton.style.display = "inline-block";
      } else {
        prevButton.style.display = "none";
        nextButton.style.display = "none";
      }
      return null;
    },
  },
});

// Function to center and fit the datalog graph
function centerDatalogGraph() {
  const cyElement = document.getElementById("datalog-graph");
  if (cyElement && cyElement._cyreg && cyElement._cyreg.cy) {
    const cy = cyElement._cyreg.cy;
    // Use a short timeout to ensure elements are rendered
    setTimeout(() => {
      cy.resize();
      cy.fit();
      cy.center();
    }, 100);
  }
}

// Make the function globally available for Dash callbacks
window.centerDatalogGraph = centerDatalogGraph;

window.initializeWorkspaceDividers = function () {
  const workspace = document.querySelector(".tool-workspace");
  if (!workspace) return;
  const graph = workspace.querySelector(".workspace-graph");
  const container = workspace.querySelector(".workspace-layout");
  if (!graph || !container) return;

  function resizeGraph() {
    const cy = graph._cyreg?.cy;
    if (cy) {
      cy.resize();
      cy.fit(undefined, 30);
    }
  }

  function bindDivider(divider, left, right, minimumLeft, minimumRight) {
    if (!divider || !left || !right || divider.dataset.resizeBound) return;
    divider.dataset.resizeBound = "true";
    divider.setAttribute("role", "separator");
    divider.setAttribute("aria-orientation", "vertical");
    divider.tabIndex = 0;
    let startX = 0;
    let startWidth = 0;
    let previousCursor = "";

    function limits() {
      const available = left.getBoundingClientRect().width + right.getBoundingClientRect().width;
      return {
        available,
        min: Math.min(minimumLeft, available / 2),
        max: available - Math.min(minimumRight, available / 2),
      };
    }

    function updateValue() {
      const { available, min, max } = limits();
      if (!available) return;
      divider.setAttribute("aria-valuemin", Math.round(100 * min / available));
      divider.setAttribute("aria-valuemax", Math.round(100 * max / available));
      divider.setAttribute("aria-valuenow", Math.round(100 * left.getBoundingClientRect().width / available));
    }

    function resize(width) {
      const { available, min, max } = limits();
      const fraction = Math.max(min, Math.min(width, max)) / available;
      left.style.setProperty("flex",
        `0 0 calc(${100 * fraction}% - var(--resize-gutter) * ${fraction})`, "important");
      right.style.setProperty("flex", "1 1 0", "important");
      left.style.minWidth = "0";
      right.style.minWidth = "0";
      updateValue();
      resizeGraph();
    }

    divider.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      startX = event.clientX;
      startWidth = left.getBoundingClientRect().width;
      previousCursor = document.body.style.cursor;
      divider.setPointerCapture(event.pointerId);
      divider.classList.add("is-resizing");
      document.body.style.cursor = "ew-resize";
      event.preventDefault();
    });
    divider.addEventListener("pointermove", (event) => {
      if (!divider.hasPointerCapture(event.pointerId)) return;
      resize(startWidth + event.clientX - startX);
    });
    divider.addEventListener("pointerup", (event) => {
      if (divider.hasPointerCapture(event.pointerId)) divider.releasePointerCapture(event.pointerId);
    });
    divider.addEventListener("lostpointercapture", () => {
      divider.classList.remove("is-resizing");
      document.body.style.cursor = previousCursor;
      resizeGraph();
    });
    divider.addEventListener("keydown", (event) => {
      const width = left.getBoundingClientRect().width;
      const step = event.shiftKey ? 80 : 24;
      const { min, max } = limits();
      const widths = { ArrowLeft: width - step, ArrowRight: width + step, Home: min, End: max };
      if (!(event.key in widths)) return;
      event.preventDefault();
      resize(widths[event.key]);
    });
    updateValue();
  }

  bindDivider(container.querySelector(":scope > .divider"),
    container.querySelector(".left-section"), container.querySelector(".right-section"), 280, 160);
  const treeContainer = graph.closest(".tree-table-container");
  if (treeContainer) {
    bindDivider(treeContainer.querySelector(":scope > .divider"),
      graph, treeContainer.querySelector(".table-and-pagination"), 120, 160);
  }
  if (!graph.dataset.workspaceResize) {
    graph.dataset.workspaceResize = "true";
    new ResizeObserver(resizeGraph).observe(graph);
  }
};

document.addEventListener("DOMContentLoaded", () => {
  new MutationObserver(window.initializeWorkspaceDividers).observe(document.body, {
    childList: true,
    subtree: true,
  });
  window.initializeWorkspaceDividers();
});
