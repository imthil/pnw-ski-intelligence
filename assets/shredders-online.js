const counterId = "598858405";
const imageUrl = `https://www.stats4u.net/c/${counterId}-950.png?form=panel&el=4&lang=en`;
const readOnlyUrl = `${imageUrl}&rl=1`;
const heartbeatUrl = "https://www.stats4u.net/index.php?action=ping";
const minute = 60_000;

export function mountShreddersOnline(doc, page, visitor) {
  if (page.origin !== "https://imthil.github.io" || !page.pathname.startsWith("/pnw-ski-intelligence/")
      || visitor.globalPrivacyControl || visitor.doNotTrack === "1") return;
  const badge = doc.querySelector("#shredders-online");
  if (!badge) return;
  const label = badge.querySelector(".shredders-online-label");
  const count = badge.querySelector(".shredders-online-count");
  const fallback = badge.querySelector(".shredders-online-empty");
  const image = count.querySelector("img");
  let counted = false;
  let failed = false;
  let lastUpdate = -Infinity;
  let timer;

  function showCount(available) {
    count.hidden = !available;
    fallback.hidden = available;
    badge.classList.toggle("count-available", available);
    badge.title = available ? "" : "Live count unavailable";
  }

  image.addEventListener("load", () => {
    counted = true;
    showCount(true);
  });
  image.addEventListener("error", () => {
    failed = true;
    clearInterval(timer);
    showCount(false);
    label.href = readOnlyUrl;
    label.title = "Open the live count at Stats4U in a new tab";
    label.setAttribute("aria-label", `${label.textContent.trim()}. ${label.title}`);
  });

  async function update() {
    const now = Date.now();
    if (failed || doc.hidden || now - lastUpdate < minute) return;
    lastUpdate = now;
    if (!counted) {
      image.src = `${imageUrl}&_=${now}`;
      return;
    }
    // The heartbeat keeps an existing visit active. The image refresh does not add a view.
    try {
      await fetch(heartbeatUrl, {
        method: "POST", mode: "no-cors", credentials: "omit", referrerPolicy: "no-referrer",
        body: new URLSearchParams({ "s4uid[]": counterId }),
        signal: AbortSignal.timeout(5000),
      });
    } catch { /* The number can still be displayed if the heartbeat fails. */ }
    if (!failed && !doc.hidden) image.src = `${readOnlyUrl}&_=${now}`;
  }

  function updateWhileVisible() {
    clearInterval(timer);
    if (failed || doc.hidden) return;
    void update();
    timer = setInterval(update, minute);
  }

  doc.addEventListener("visibilitychange", updateWhileVisible);
  updateWhileVisible();
}

if (typeof document !== "undefined") mountShreddersOnline(document, location, navigator);
