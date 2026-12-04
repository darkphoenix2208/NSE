import {chart} from "./chart.js";

const $ = id => document.getElementById(id);
const intervals = {"1m":"1m","5m":"5m","15m":"15m","30m":"30m","1h":"1H","1d":"1D","1w":"1W","1mo":"1M"};
const labels = {threshold:"Price crossing",percent:"Percentage move",percent_up:"Percentage increase",percent_down:"Percentage decrease",volatility:"Return anomaly",
  signal:"Paper signal",regime:"Regime change",trend:"Trend change",failure:"Provider failure",stale:"Stale data"};
const number = new Intl.NumberFormat("en-IN",{maximumFractionDigits: 2});
const asDate = new Intl.DateTimeFormat("en-IN",{timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"short"});
let token = sessionStorage.getItem("nifty-key") || "";
let snapshot = {intervals:{},failures:{}}, config = {}, device = {rules:[],history:[]}, install = null;
let interval = new URLSearchParams(location.search).get("interval") || "1d";
if (!(interval in intervals)) interval = "1d";
const randomId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,"0")).join("");
const deviceId = localStorage.getItem("nifty-device") || randomId();
localStorage.setItem("nifty-device",deviceId);
const freshPortfolio = starting => ({starting,cash:starting,units:0,trades:[]});
let portfolio = JSON.parse(localStorage.getItem("nifty-portfolio") || "null") || freshPortfolio(100000);
const getInterval = () => snapshot.intervals[interval] || {status:"unavailable",bars:[]};
const text = (id,value) => { $(id).textContent = value; };
const format = x => x == null ? "—" : typeof x === "number" ? number.format(x) : typeof x === "object" ? JSON.stringify(x) : String(x);
const percent = x => x == null ? "—" : (x*100).toFixed(1) + "%";
const when = x => x ? asDate.format(new Date(x)) + " IST" : "—";
const title = key => key.replaceAll("_"," ").replace(/^./, first => first.toUpperCase());
const elem = (tag, value, className) => {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
};

function blank(id, message) { $(id).replaceChildren(elem("p",message,"message")); }
function metrics(id, values, message = "Awaiting sufficient observations.") {
  if (!Object.keys(values).length) return blank(id,message);
  $(id).replaceChildren(...Object.entries(values).map(([key,value]) => {
    const row = elem("div",null,"metric");
    row.append(elem("span",title(key)),elem("strong",format(value)));
    return row;
  }));
}
function table(id, columns, rows, message = "No records available.") {
  if (!rows.length) return blank(id,message);
  const wrap = elem("div",null,"table-wrap"), grid = elem("table");
  const head = grid.createTHead().insertRow();
  columns.forEach(column => head.append(elem("th",column)));
  const body = grid.createTBody();
  rows.forEach(row => {
    const tr = body.insertRow();
    row.forEach(value => tr.append(elem("td",format(value))));
  });
  wrap.append(grid); $(id).replaceChildren(wrap);
}
async function api(path, options = {}) {
  const headers = {...options.headers, ...(token ? {"Authorization":"Bearer "+token} : {})};
  const response = await fetch(path,{...options, headers, cache:"no-store"});
  if (response.status === 401) {
    $("access").hidden = false;
    throw Error("The private dashboard requires a valid access key.");
  }
  if (!response.ok) throw Error((await response.json().catch(() => ({}))).detail || "Request failed ("+response.status+").");
  return response.json();
}
function notice(message) { text("notice",message); $("notice").hidden = !message; }
function setIntervalChoice(value) {
  interval = value;
  const url = new URL(location.href);
  url.searchParams.set("interval",interval);
  history.replaceState(null,"",url);
  $("alert-interval").value = interval;
  render();
}
for (const [key,label] of Object.entries(intervals)) {
  const button = elem("button",label);
  button.dataset.interval = key;
  button.addEventListener("click",() => setIntervalChoice(key));
  $("intervals").append(button);
  $("alert-interval").add(new Option(label,key));
}
$("alert-interval").value = interval;
const draw = chart($("chart"),$("hover"),() => ({bars:getInterval().bars,overlay:$("overlay").value,
  visible:Number($("window-size").value)}), difference => {
  $("window-size").value = Number($("window-size").value)+difference; draw();
});
$("overlay").addEventListener("change",draw);
$("window-size").addEventListener("input",draw);

function lastExpectedRun(now) {
  // A weekday run is considered missing once it is four hours past its scheduled time.
  const cutoff = new Date(now - 4*60*60*1000);
  for (let day = 0; day < 4; day++) {
    if (cutoff.getUTCDay() >= 1 && cutoff.getUTCDay() <= 5) {
      for (const hour of [12,10]) {
        const scheduled = Date.UTC(cutoff.getUTCFullYear(),cutoff.getUTCMonth(),cutoff.getUTCDate(),hour,17);
        if (scheduled <= cutoff.getTime()) return scheduled;
      }
    }
    cutoff.setUTCHours(23,59,59,999);
    cutoff.setUTCDate(cutoff.getUTCDate()-1);
  }
  return 0;
}

function render() {
  const data = getInterval(), signal = data.signal, model = data.model || {};
  const bars = data.bars, last = bars.at(-1);
  const oldSnapshot = config.mode === "cloud" && !!snapshot.generated_at &&
    Date.parse(snapshot.generated_at) < lastExpectedRun(Date.now());
  const source = oldSnapshot && last ? "stale snapshot" : data.status;
  text("freshness",source);
  text("index-value",format(last?.close));
  text("market-time",last ? when(last.timestamp) : "No observation available");
  text("signal-summary",oldSnapshot ? "Insufficient evidence" : signal?.state || "Insufficient evidence");
  text("regime-summary",signal ? title(signal.quantitative.regime) : "Unclassified");
  text("probability-summary",oldSnapshot ? "—" : percent(model.probability_up));
  text("chart-source",data.source || "No source connected");
  $("chart-empty").hidden = !!bars.length;
  $("overlay").disabled = !bars.length;
  $("window-size").disabled = bars.length < 11;
  $("window-size").max = Math.max(10,bars.length);
  $("intervals").querySelectorAll("button").forEach(button => button.setAttribute("aria-pressed",button.dataset.interval===interval));
  metrics("technical",signal?.technical || {});
  metrics("quantitative",signal?.quantitative || {});
  const comparison = Object.entries(intervals).map(([key,label]) => [
    label, snapshot.timeframe_states?.[key] || "INSUFFICIENT EVIDENCE", snapshot.intervals[key]?.status || "unavailable"]);
  table("comparison",["Interval","Last recorded paper state","Freshness"],comparison);
  if (snapshot.timeframe_disagreement) $("comparison").prepend(elem("p","Directional states disagree across timeframes."));
  const signalHistory = data.history || [];
  table("signal-history",["Observation","Simulated state","Freshness","Next return","Direction correct","Explanation"],
    signalHistory.map(s => [when(s.timestamp),s.state,s.freshness,percent(s.outcome?.return),
      s.outcome?.direction_correct,s.explanation]));
  metrics("model-evidence",{
    status:model.status || "No evidence", candidate:model.candidate, up_probability:percent(model.probability_up),
    uncertainty:percent(model.uncertainty), test_samples:model.test_samples, test_brier:model.test_brier,
    baseline_brier:model.baseline_brier, brier_improvement_interval:model.brier_improvement_interval,
    precision:percent(model.precision), recall:percent(model.recall), accuracy:percent(model.accuracy),
    mean_probability_shift:percent(model.drift_probability_shift), model_version:model.version,
  });
  if (oldSnapshot) $("model-evidence").prepend(elem("p","Scheduled update overdue. Results below are from the last published snapshot."));
  for (const [name,value] of [["Up probability",model.probability_up],["Uncertainty",model.uncertainty]]) {
    if (value == null) continue;
    const bar = elem("progress",null,"bar"); bar.value = value; bar.max = 1;
    bar.setAttribute("aria-label",name); $("model-evidence").append(bar);
  }
  for (const [key,value] of Object.entries({candidate_brier:model.candidate_brier,feature_importance:model.feature_importance,
    member_probabilities:model.member_probabilities_uncalibrated})) {
    if (!value) continue;
    const details = elem("details"), summary = elem("summary",title(key)), body = elem("p",format(value));
    details.append(summary,body); $("model-evidence").append(details);
  }
  metrics("diagnostics",data.diagnostics || {});
  const backtests = data.backtests || {};
  table("strategy-table",["Strategy","Return","Annualized","Sharpe","Drawdown"],
    Object.entries(backtests).map(([name,{metrics:m}]) => [title(name),percent(m.total_return),percent(m.annualized_return),m.sharpe,percent(m.max_drawdown)]),
    "At least 80 observations are required.");
  const chosen = $("strategy").value;
  $("strategy").replaceChildren(...Object.keys(backtests).map(name => new Option(title(name),name)));
  if (backtests[chosen]) $("strategy").value = chosen;
  $("strategy").disabled = !Object.keys(backtests).length;
  strategyDetail();
  table("coverage",["Interval","Freshness","Cached bars","Source","Latest observation"],
    Object.entries(intervals).map(([key,label]) => {
      const result = snapshot.intervals[key];
      return [label,result?.status || "unavailable",result?.sample_size || 0,result?.source,when(result?.bars.at(-1)?.timestamp)];
    }));
  metrics("health-metrics",{
    mode:config.mode || "Unavailable", generated:when(snapshot.generated_at),
    snapshot_health:oldSnapshot ? "Scheduled update overdue" : undefined,
    calendar_year:snapshot.calendar_year, failed_intervals:Object.keys(snapshot.failures || {}).join(", ") || "None in last snapshot",
    scheduler:config.mode==="cloud" ? "Best effort · 15:47 and 17:47 IST weekdays" : "Local import",
  });
  draw(); renderPortfolio(); renderAlerts();
}
function strategyDetail() {
  const selected = getInterval().backtests?.[$("strategy").value];
  metrics("strategy-detail",selected ? {...selected.metrics,cost_bps_per_side:selected.cost_bps_per_side,
    ending_value:selected.value, simulated_trades:selected.total_trades} : {});
}
$("strategy").addEventListener("change",strategyDetail);

function route() {
  const linkedInterval = new URLSearchParams(location.search).get("interval");
  if (linkedInterval in intervals && linkedInterval !== interval) setIntervalChoice(linkedInterval);
  const target = location.hash.slice(1);
  const pages = [...document.querySelectorAll(".page")];
  const destination = pages.some(page => page.id === target) ? target : "overview";
  pages.forEach(page => { page.hidden = page.id !== destination; });
  document.querySelectorAll("nav a").forEach(link => {
    if (link.hash === "#"+destination) {
      link.setAttribute("aria-current","page"); text("route-label",link.textContent.trim().split(/\s+/).at(-1));
    } else link.removeAttribute("aria-current");
  });
  window.scrollTo(0,0);
  if (destination === "overview") draw();
}
window.addEventListener("hashchange",route);

async function refresh() {
  $("refresh").disabled = true;
  try {
    [config,snapshot] = await Promise.all([api("/api/config"),api("/api/snapshot")]);
    $("access").hidden = config.mode !== "cloud";
    if (config.mode === "cloud") device = await api("/api/device/"+deviceId);
    notice("");
    render();
  } catch (error) {
    snapshot = {intervals:{},failures:{}};
    device = {rules:[],history:[]};
    render(); notice(error.message);
    if (!$("access").hidden && !token && !$("login").open) $("login").showModal();
  } finally { $("refresh").disabled = false; }
}
$("refresh").addEventListener("click",refresh);
$("access").addEventListener("click",() => $("login").showModal());
$("close-login").addEventListener("click",() => $("login").close());
$("login-form").addEventListener("submit",event => {
  event.preventDefault();
  token = $("token").value.trim(); sessionStorage.setItem("nifty-key",token);
  $("token").value = ""; $("login").close(); refresh();
});
document.documentElement.dataset.theme = localStorage.getItem("nifty-theme") || "dark";
$("theme").addEventListener("click",() => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme; localStorage.setItem("nifty-theme",theme); draw();
});

function persistPortfolio() { localStorage.setItem("nifty-portfolio",JSON.stringify(portfolio)); renderPortfolio(); }
function renderPortfolio() {
  const data = getInterval(), mark = data.bars.at(-1);
  metrics("valuation",{fictional_starting_capital:portfolio.starting,cash:portfolio.cash,index_units:portfolio.units,
    marked_value:mark || !portfolio.units ? portfolio.cash+portfolio.units*(mark?.close || 0) : null,
    mark:mark ? when(mark.timestamp) : null});
  table("transactions",["Observation","Side","Index points","Units","Mode"],
    portfolio.trades.slice().reverse().map(t => [when(t.timestamp),t.side,t.price,t.units,t.mode]));
  $("buy").disabled = !mark || portfolio.cash <= 0 || portfolio.trades.length >= 500;
  $("sell").disabled = !mark || !portfolio.units || portfolio.trades.length >= 500;
  $("replay").disabled = !data.history?.some(s => ["PAPER BUY","PAPER SELL"].includes(s.state));
}
function fill(book, side, price, timestamp, mode) {
  if (side === "PAPER BUY" && book.cash > 0 && !book.units) {
    book.units = book.cash/(price*1.001); book.cash = 0;
    book.trades.push({side,price,timestamp,units:book.units,mode});
  } else if (side === "PAPER SELL" && book.units) {
    book.cash = book.units*price*.999;
    book.trades.push({side,price,timestamp,units:book.units,mode});
    book.units = 0;
  }
}
$("capital-form").addEventListener("submit",event => {
  event.preventDefault();
  if (portfolio.trades.length && !confirm("Reset this device’s fictional portfolio and history?")) return;
  portfolio = freshPortfolio(Number($("capital").value)); persistPortfolio();
  text("portfolio-message","Fictional starting balance set.");
});
for (const [button,side] of [["buy","PAPER BUY"],["sell","PAPER SELL"]]) {
  $(button).addEventListener("click",() => {
    const mark = getInterval().bars.at(-1);
    if (!mark) return;
    fill(portfolio,side,mark.close,mark.timestamp,"Manual historical mark"); persistPortfolio();
    text("portfolio-message","Simulated fill recorded at the displayed historical mark with 10 bps cost.");
  });
}
$("replay").addEventListener("click",() => {
  if (portfolio.trades.length && !confirm("Replace the paper portfolio with this historical replay?")) return;
  const data = getInterval(), replay = freshPortfolio(portfolio.starting);
  const seen = new Set();
  const history = data.history.filter(s => {
    if (seen.has(s.timestamp)) return false;
    seen.add(s.timestamp); return true;
  }).reverse();
  for (const signal of history) {
    const next = data.bars.find(bar => Date.parse(bar.timestamp) > Date.parse(signal.timestamp));
    if (next) fill(replay,signal.state,next.open,next.timestamp,"Archived signal replay");
  }
  if (!replay.trades.length) {
    text("portfolio-message","No archived signals have a replayable next bar in this snapshot."); return;
  }
  portfolio = replay; persistPortfolio();
  text("portfolio-message","Replay finished using completed next-bar opens.");
});

async function activeSubscription() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return registration ? registration.pushManager.getSubscription() : null;
}
async function saveDevice(rules, subscription) {
  await api("/api/device/"+deviceId,{method:"PUT",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({rules,subscription})});
  device = {...device,rules,enabled:!!subscription};
  renderAlerts();
}
function renderAlerts() {
  const online = config.mode === "cloud";
  $("push-enable").disabled = !online || !config.vapidPublicKey || device.enabled;
  $("push-disable").disabled = !online || !device.enabled;
  $("alert-form").querySelector("button").disabled = !online;
  if (!online) text("alert-message","Hosted alerts require a configured deployment.");
  if (!device.rules.length) blank("rules","No alert rules configured.");
  else $("rules").replaceChildren(...device.rules.map(rule => {
    const row = elem("div",null,"entry");
    const remove = elem("button","Remove");
    remove.addEventListener("click",async () => {
      try { await saveDevice(device.rules.filter(r => r.id !== rule.id),await activeSubscription()); }
      catch (error) { text("alert-message",error.message); }
    });
    row.append(elem("strong",labels[rule.kind]+" · "+intervals[rule.interval]+" "),remove,
      elem("small",(rule.value ?? "—")+" · "+rule.cooldown+" min cooldown"));
    return row;
  }));
  if (!device.history.length) blank("events","No notifications recorded.");
  else $("events").replaceChildren(...device.history.map(event => {
    const row = elem("div",null,"entry"), link = elem("a",event.body);
    link.href = event.url.startsWith("/?interval=") ? event.url : "#overview";
    row.append(link,elem("small",when(event.time)+" · "+event.delivery + (event.observation ? " · Bar "+when(event.observation) : ""))); return row;
  }));
}
function alertThreshold() {
  const needsValue = ["threshold","percent","percent_up","percent_down","volatility"].includes($("alert-kind").value);
  $("threshold-label").hidden = !needsValue;
  $("alert-value").required = needsValue;
}
$("alert-kind").addEventListener("change",alertThreshold);
alertThreshold();
$("alert-form").addEventListener("submit",async event => {
  event.preventDefault();
  const rule = {id:randomId(),kind:$("alert-kind").value,interval:$("alert-interval").value,
    value:$("alert-value").required ? Number($("alert-value").value) : null,cooldown:Number($("cooldown").value)};
  try {
    await saveDevice([...device.rules, rule],await activeSubscription());
    text("alert-message","Alert rule saved.");
  } catch (error) { text("alert-message",error.message); }
});
$("push-enable").addEventListener("click",async () => {
  try {
    if (!("Notification" in window) || !("PushManager" in window)) throw Error("Browser push is unavailable. On iOS, install to the Home Screen and open the installed app.");
    if (await Notification.requestPermission() !== "granted") throw Error("Notification permission was not granted.");
    const registration = await navigator.serviceWorker.ready;
    const key = config.vapidPublicKey.replaceAll("-","+").replaceAll("_","/");
    const subscription = await registration.pushManager.getSubscription() ||
      await registration.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:Uint8Array.from(atob(key),c => c.charCodeAt(0))});
    await saveDevice(device.rules,subscription);
    text("alert-message","Browser push enabled.");
  } catch (error) { text("alert-message",error.message); }
});
$("push-disable").addEventListener("click",async () => {
  try {
    const subscription = await activeSubscription();
    await saveDevice(device.rules,null);
    if (subscription) await subscription.unsubscribe();
    text("alert-message","Browser push disabled. Rules still appear in the notification centre.");
  } catch (error) { text("alert-message",error.message); }
});
window.addEventListener("beforeinstallprompt", event => { event.preventDefault(); install = event; $("install").hidden = false; });
$("install").addEventListener("click",async () => {
  if (!install) return;
  await install.prompt(); install = null; $("install").hidden = true;
});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
route(); render(); refresh();
window.setInterval(() => {
  if (!document.hidden && config.mode === "cloud" && !$("refresh").disabled) refresh();
}, 5*60*1000);
