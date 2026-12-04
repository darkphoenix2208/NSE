const currency = new Intl.NumberFormat("en-IN", {maximumFractionDigits: 2});
const dateTime = new Intl.DateTimeFormat("en-IN", {timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short"});
const dateOnly = new Intl.DateTimeFormat("en-IN", {timeZone: "Asia/Kolkata", month: "short", day: "numeric"});

export function chart(canvas, tooltip, getData, onZoom) {
  const context = canvas.getContext("2d");
  let pointer = null;
  function draw() {
    const {bars, overlay, visible} = getData();
    const data = bars.slice(-visible);
    const bounds = canvas.getBoundingClientRect();
    if (!bounds.width) return;
    const width = bounds.width, height = bounds.height;
    const scale = window.devicePixelRatio || 1;
    canvas.width = width * scale;
    canvas.height = height * scale;
    context.scale(scale, scale);
    const styles = getComputedStyle(document.documentElement);
    const theme = key => styles.getPropertyValue(key);
    const left = 8, right = 66, top = 13, bottom = 24;
    const wide = width - left - right, tall = height - top - bottom;
    const overlays = overlay === "bollinger" ? ["bb_upper", "bb_lower"] : overlay ? [overlay] : [];
    const lows = data.flatMap(bar => [bar.low, ...overlays.map(key => bar[key]).filter(Number.isFinite)]);
    const highs = data.flatMap(bar => [bar.high, ...overlays.map(key => bar[key]).filter(Number.isFinite)]);
    const low = data.length ? Math.min(...lows) : 0, high = data.length ? Math.max(...highs) : 1;
    const padding = (high - low) * .05 || high * .001 || .01;
    const min = low - padding, max = high + padding;
    const y = value => top + tall * (max - value) / (max - min);
    const step = wide / Math.max(1, data.length), x = index => left + (index + .5) * step;
    const line = (x1, y1, x2, y2, color) => {
      context.strokeStyle = color;
      context.beginPath(); context.moveTo(x1, y1); context.lineTo(x2, y2); context.stroke();
    };
    context.font = "10px ui-monospace, monospace";
    context.fillStyle = theme("--muted");
    for (let i = 0; i <= 5; i++) {
      const yy = top + i * tall / 5;
      line(left, yy, width-right, yy, theme("--grid"));
      if (data.length) context.fillText(currency.format(max-i*(max-min)/5), width-right+4, yy+3);
    }
    for (let i = 0; i < 6; i++) {
      const index = Math.round(i * (data.length - 1) / 5);
      const xx = data.length ? x(index) : left + i * wide / 5;
      line(xx, top, xx, height-bottom, theme("--grid"));
      if (data.length && width > 310 && (width > 520 || i % 2 === 0))
        context.fillText(dateOnly.format(new Date(data[index].timestamp)), Math.max(left, xx-17), height-7);
    }
    data.forEach((bar, index) => {
      const color = theme(bar.close >= bar.open ? "--accent" : "--red");
      line(x(index), y(bar.high), x(index), y(bar.low), color);
      context.fillStyle = color;
      const body = Math.min(13, Math.max(1, step*.62));
      context.fillRect(x(index)-body/2, Math.min(y(bar.open), y(bar.close)), body, Math.max(1, Math.abs(y(bar.open)-y(bar.close))));
    });
    for (const key of overlays) {
      for (let i = 1; i < data.length; i++) {
        if (Number.isFinite(data[i-1][key]) && Number.isFinite(data[i][key]))
          line(x(i-1), y(data[i-1][key]), x(i), y(data[i][key]), "#7da9f9");
      }
    }
    const index = pointer === null ? -1 : Math.floor((pointer-left)/step);
    const bar = data[index];
    tooltip.hidden = !bar;
    if (bar) {
      line(x(index), top, x(index), height-bottom, theme("--muted"));
      tooltip.textContent = dateTime.format(new Date(bar.timestamp)) + " · " +
        ["open", "high", "low", "close"].map(key => key[0].toUpperCase() + " " + currency.format(bar[key])).join("  ");
    }
  }
  new ResizeObserver(draw).observe(canvas);
  canvas.addEventListener("pointermove", event => { pointer = event.offsetX; draw(); });
  canvas.addEventListener("pointerleave", () => { pointer = null; draw(); });
  canvas.addEventListener("wheel", event => {
    if (!event.ctrlKey || !getData().bars.length) return;
    event.preventDefault();
    onZoom(Math.sign(event.deltaY)*10);
  }, {passive: false});
  return draw;
}
