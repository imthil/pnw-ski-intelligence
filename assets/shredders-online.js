const counterId = "598858405";
const imageUrl = `https://www.stats4u.net/c/${counterId}-950.png?form=panel&pal=mint&el=4&t=Shredders%20Online`;
const heartbeatUrl = "https://www.stats4u.net/index.php?action=ping";
const minute = 60_000;

export function mountShreddersOnline(doc, page, visitor) {
  if (page.origin !== "https://imthil.github.io" || !page.pathname.startsWith("/pnw-ski-intelligence/")
      || visitor.globalPrivacyControl || visitor.doNotTrack === "1") return;
  const badge = doc.querySelector("#shredders-online");
  if (!badge) return;
  const image = badge.querySelector("img");
  let counted = false;
  let lastUpdate = -Infinity;
  let timer;

  image.addEventListener("load", () => {
    counted = true;
    badge.hidden = false;
  });
  image.addEventListener("error", () => { badge.hidden = true; });

  async function update() {
    const now = Date.now();
    if (doc.hidden || now - lastUpdate < minute) return;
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
    if (!doc.hidden) image.src = `${imageUrl}&rl=1&_=${now}`;
  }

  function updateWhileVisible() {
    clearInterval(timer);
    if (doc.hidden) return;
    void update();
    timer = setInterval(update, minute);
  }

  doc.addEventListener("visibilitychange", updateWhileVisible);
  updateWhileVisible();
}

if (typeof document !== "undefined") mountShreddersOnline(document, location, navigator);
