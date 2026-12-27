// Column charts, drawn as SVG from the data table that sits beside them.
//
// The table is the source of truth: without JavaScript it is simply shown.
// With it, each <figure data-chart="columns"> gets a chart and the table
// becomes the "Table" view. Colours come from CSS, so the chart follows the
// light and dark themes.
(function () {
  "use strict";

  var SVG = "http://www.w3.org/2000/svg";
  var PLOT_HEIGHT = 190;
  var TOP = 14;
  var AXIS_HEIGHT = 26;
  var MAX_BAR = 24;

  function el(name, attrs, parent) {
    var node = document.createElementNS(SVG, name);
    for (var key in attrs) node.setAttribute(key, attrs[key]);
    if (parent) parent.appendChild(node);
    return node;
  }

  // Round the top of the axis up to a tidy number, then cut it into ticks.
  function niceScale(max) {
    if (max <= 0) return { top: 1, step: 1 };
    var rough = max / 4;
    var magnitude = Math.pow(10, Math.floor(Math.log10(rough)));
    var fraction = rough / magnitude;
    var step = (fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10) * magnitude;
    return { top: Math.ceil(max / step) * step, step: step };
  }

  // Axis labels: in full below ten thousand, compact above (10K, 1.5L, 2M).
  function tickFormatter(top, indian) {
    var grouped = new Intl.NumberFormat(indian ? "en-IN" : "en-US", { maximumFractionDigits: 2 });
    if (top < 10000) return function (value) { return grouped.format(value); };
    var units = indian
      ? [[1e7, "Cr"], [1e5, "L"], [1e3, "K"]]
      : [[1e9, "B"], [1e6, "M"], [1e3, "K"]];
    return function (value) {
      for (var i = 0; i < units.length; i++) {
        if (value >= units[i][0]) return grouped.format(value / units[i][0]) + units[i][1];
      }
      return grouped.format(value);
    };
  }

  function readRows(figure) {
    return Array.prototype.map.call(figure.querySelectorAll("tbody tr"), function (row) {
      return {
        label: row.getAttribute("data-label"),
        title: row.getAttribute("data-title"),
        value: Number(row.getAttribute("data-value")) || 0,
        display: row.getAttribute("data-display"),
        note: row.getAttribute("data-note"),
        href: row.getAttribute("data-href"),
        future: row.hasAttribute("data-future"),
      };
    });
  }

  function draw(figure) {
    var plot = figure.querySelector(".chart-plot");
    var rows = readRows(figure);
    if (!rows.length) return;

    var symbol = figure.getAttribute("data-symbol") || "";
    var indian = figure.getAttribute("data-indian") === "true";
    var reference = Number(figure.getAttribute("data-reference")) || 0;
    var referenceLabel = figure.getAttribute("data-reference-label");
    var labelEvery = Number(figure.getAttribute("data-label-every")) || 1;

    var tip = document.createElement("div");
    tip.className = "chart-tip";
    tip.setAttribute("role", "status");
    var active = -1;
    var bars = [];
    var bands = [];
    var layout = null;

    function render() {
      var width = plot.clientWidth;
      if (!width) return;
      plot.textContent = "";
      bars = [];
      bands = [];

      var max = Math.max.apply(null, rows.map(function (row) { return row.value; }));
      var scale = niceScale(Math.max(max, reference));
      var format = tickFormatter(scale.top, indian);
      var height = TOP + PLOT_HEIGHT + AXIS_HEIGHT;
      var svg = el("svg", { height: height, viewBox: "0 0 " + width + " " + height, role: "presentation" }, plot);

      // Measure the widest tick label to size the left gutter.
      var ticks = [];
      for (var value = 0; value <= scale.top + scale.step / 2; value += scale.step) ticks.push(value);
      var tickNodes = ticks.map(function (value) {
        var text = el("text", { class: "chart-tick", "text-anchor": "end" }, svg);
        text.textContent = value === 0 ? "0" : symbol + format(value);
        return text;
      });
      var gutter = Math.ceil(Math.max.apply(null, tickNodes.map(function (node) {
        return node.getComputedTextLength();
      }))) + 10;

      var left = gutter;
      var plotWidth = width - left;
      var slot = plotWidth / rows.length;
      var barWidth = Math.max(2, Math.min(MAX_BAR, Math.floor(slot * 0.62)));
      var y = function (value) { return TOP + PLOT_HEIGHT - (value / scale.top) * PLOT_HEIGHT; };
      layout = { left: left, slot: slot, y: y };

      ticks.forEach(function (value, index) {
        var position = Math.round(y(value)) + 0.5;
        el("line", {
          class: value === 0 ? "chart-baseline" : "chart-grid",
          x1: left, x2: width, y1: position, y2: position,
        }, svg);
        tickNodes[index].setAttribute("x", left - 10);
        tickNodes[index].setAttribute("y", position + 4);
      });

      // Hover bands sit behind the bars and span the full slot, so the
      // pointer only has to be in the right column, not on the bar.
      var bandLayer = el("g", {}, svg);
      var barLayer = el("g", {}, svg);

      // Thin out the x labels until neighbours no longer collide.
      var stride = labelEvery;
      while (slot * stride < 30) stride += labelEvery;

      rows.forEach(function (row, index) {
        var centre = left + slot * (index + 0.5);
        var band = el("rect", {
          class: "chart-band", x: left + slot * index, y: TOP - 6, width: slot, height: PLOT_HEIGHT + 6, rx: 6,
        }, bandLayer);
        if (row.href) band.setAttribute("data-href", row.href);
        bands.push(band);

        var barHeight = row.value > 0 ? Math.max(2, TOP + PLOT_HEIGHT - y(row.value)) : 0;
        var radius = Math.min(4, barWidth / 2, barHeight);
        var x0 = centre - barWidth / 2;
        var y0 = TOP + PLOT_HEIGHT - barHeight;
        // Rounded at the data end, square on the baseline.
        var bar = el("path", {
          class: "chart-bar",
          d: barHeight
            ? "M" + x0 + "," + (TOP + PLOT_HEIGHT) +
              "V" + (y0 + radius) + "Q" + x0 + "," + y0 + " " + (x0 + radius) + "," + y0 +
              "H" + (x0 + barWidth - radius) +
              "Q" + (x0 + barWidth) + "," + y0 + " " + (x0 + barWidth) + "," + (y0 + radius) +
              "V" + (TOP + PLOT_HEIGHT) + "Z"
            : "",
        }, barLayer);
        bar.style.animationDelay = Math.min(index * 14, 420) + "ms";
        bars.push(bar);

        var showLabel = labelEvery === 1 ? index % stride === 0 : (Number(row.label) === 1 || Number(row.label) % stride === 0);
        if (showLabel) {
          var text = el("text", { class: "chart-tick", x: centre, y: TOP + PLOT_HEIGHT + 18, "text-anchor": "middle" }, svg);
          text.textContent = row.label;
        }
      });

      if (reference > 0 && referenceLabel) {
        var ry = Math.round(y(reference)) + 0.5;
        el("line", { class: "chart-reference", x1: left, x2: width, y1: ry, y2: ry }, svg);
        // The line ends in a tag naming it, opaque so it reads over a bar.
        var tag = el("rect", { class: "chart-reference-tag", height: 22, rx: 7 }, svg);
        var label = el("text", { class: "chart-reference-label", "text-anchor": "end" }, svg);
        label.textContent = referenceLabel;
        var tagWidth = Math.ceil(label.getComputedTextLength()) + 16;
        var tagY = Math.max(0, Math.min(TOP + PLOT_HEIGHT - 23, ry - 11));
        // It sits at the right end, or at the left if a bar would be hidden
        // behind it there and the left end is clear.
        var hidesBar = function (from, to) {
          return rows.some(function (row, index) {
            var centre = left + slot * (index + 0.5);
            return row.value > 0 && y(row.value) < tagY + 22 &&
              centre + barWidth / 2 > from && centre - barWidth / 2 < to;
          });
        };
        var tagX = width - tagWidth - 0.5;
        if (hidesBar(tagX, width) && !hidesBar(left, left + tagWidth)) tagX = left + 0.5;
        tag.setAttribute("x", tagX);
        tag.setAttribute("y", tagY + 0.5);
        tag.setAttribute("width", tagWidth);
        label.setAttribute("x", tagX + tagWidth - 8);
        label.setAttribute("y", tagY + 15.5);
      }

      plot.appendChild(tip);
      if (active >= 0) highlight(active);
    }

    function highlight(index) {
      if (active >= 0 && bars[active]) {
        bars[active].classList.remove("is-active");
        bands[active].classList.remove("is-active");
      }
      active = index;
      if (index < 0 || !layout) {
        tip.classList.remove("is-visible");
        return;
      }
      var row = rows[index];
      bars[index].classList.add("is-active");
      bands[index].classList.add("is-active");

      // Values lead, labels follow. textContent only: labels are data.
      tip.textContent = "";
      var strong = document.createElement("strong");
      strong.textContent = row.future ? "\u2014" : row.display;
      var caption = document.createElement("span");
      caption.textContent = row.title + (row.note ? " \u00b7 " + row.note : "");
      tip.appendChild(strong);
      tip.appendChild(caption);
      tip.classList.add("is-visible");

      var centre = layout.left + layout.slot * (index + 0.5);
      var half = tip.offsetWidth / 2;
      var x = Math.max(half, Math.min(plot.clientWidth - half, centre));
      var top = Math.max(0, layout.y(row.value) - tip.offsetHeight - 10);
      tip.style.transform = "translate(" + Math.round(x - half) + "px," + Math.round(top) + "px)";
    }

    function indexAt(clientX) {
      if (!layout) return -1;
      var x = clientX - plot.getBoundingClientRect().left - layout.left;
      if (x < 0) return -1;
      return Math.min(rows.length - 1, Math.floor(x / layout.slot));
    }

    function open(index) {
      if (index >= 0 && rows[index].href) window.location.assign(rows[index].href);
    }

    // A mouse highlights on hover and opens on click. A finger has no hover,
    // so the first tap shows the value and a second tap on the same bar opens it.
    var activeBeforePress = -1;
    plot.addEventListener("pointermove", function (event) {
      var index = indexAt(event.clientX);
      if (index !== active) highlight(index);
    });
    plot.addEventListener("pointerdown", function (event) {
      activeBeforePress = active;
      highlight(indexAt(event.clientX));
    });
    plot.addEventListener("pointerleave", function (event) {
      if (event.pointerType === "mouse") highlight(-1);
    });
    document.addEventListener("pointerdown", function (event) {
      if (!plot.contains(event.target)) highlight(-1);
    });
    plot.addEventListener("click", function (event) {
      var index = indexAt(event.clientX);
      if (index === activeBeforePress) open(index);
    });

    // Keyboard: one tab stop, arrow keys walk the bars.
    plot.tabIndex = 0;
    plot.removeAttribute("aria-hidden");
    plot.setAttribute("role", "group");
    plot.setAttribute("aria-label", "Chart. Use the arrow keys to read each bar, or switch to the table.");
    plot.addEventListener("keydown", function (event) {
      var last = rows.length - 1;
      var next = active;
      if (event.key === "ArrowRight") next = active < 0 ? 0 : Math.min(last, active + 1);
      else if (event.key === "ArrowLeft") next = active < 0 ? last : Math.max(0, active - 1);
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = last;
      else if (event.key === "Enter") return open(active);
      else if (event.key === "Escape") next = -1;
      else return;
      event.preventDefault();
      highlight(next);
    });
    plot.addEventListener("blur", function () { highlight(-1); });

    figure.classList.add("is-enhanced");
    render();

    var frame = 0;
    var lastWidth = plot.clientWidth;
    new ResizeObserver(function () {
      if (plot.clientWidth === lastWidth) return;
      lastWidth = plot.clientWidth;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(function () {
        // Redraws after a resize should not replay the entrance animation.
        figure.classList.add("is-settled");
        render();
      });
    }).observe(plot);
  }

  document.querySelectorAll('figure[data-chart="columns"]').forEach(draw);

  document.querySelectorAll("[data-chart-toggle]").forEach(function (button) {
    var figure = document.getElementById(button.getAttribute("data-chart-toggle"));
    if (!figure || !figure.classList.contains("is-enhanced")) return;
    button.hidden = false;
    button.addEventListener("click", function () {
      var showTable = figure.classList.toggle("show-table");
      button.setAttribute("aria-pressed", String(showTable));
    });
  });
})();
