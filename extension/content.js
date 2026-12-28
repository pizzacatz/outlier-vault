// Injected on demand by popup.js to extract either:
// 1. All visible LinkedIn Saved Posts (when on linkedin.com/my-items/saved-posts)
// 2. A single post/video/article on LinkedIn, X, YouTube, or any web page.

(() => {
  function cleanText(el) {
    return (el?.innerText || el?.textContent || "").replace(/\s+\n/g, "\n").trim();
  }

  function extractCount(text) {
    if (!text) return 0;
    const match = text.replace(/,/g, "").match(/(\d+(?:\.\d+)?)\s*([kKmM])?/);
    if (!match) return 0;
    let num = parseFloat(match[1]);
    const suffix = (match[2] || "").toLowerCase();
    if (suffix === "k") num *= 1000;
    if (suffix === "m") num *= 1000000;
    return Math.round(num);
  }

  function extractLinkedInSavedPosts() {
    const cards = Array.from(
      document.querySelectorAll(
        "li.reusable-search__result-container, div.entity-result, li.artdeco-list__item"
      )
    );

    const seen = new Set();
    const items = [];

    for (const card of cards) {
      // Find canonical post link
      const links = Array.from(card.querySelectorAll("a[href]"));
      const postLinkEl = links.find((a) =>
        /linkedin\.com\/(feed\/update|posts\/)/i.test(a.href)
      );
      const authorLinkEl = links.find(
        (a) =>
          /linkedin\.com\/(in|company)\//i.test(a.href) &&
          cleanText(a).length > 1
      );

      const postUrl = postLinkEl ? postLinkEl.href.split("?")[0] : "";
      const authorName =
        cleanText(
          card.querySelector(
            ".entity-result__title-text span[aria-hidden='true'], .update-components-actor__name span[aria-hidden='true'], .entity-result__title-text a"
          )
        ) ||
        cleanText(authorLinkEl) ||
        "Unknown";

      const summaryEl =
        card.querySelector(
          ".entity-result__content-summary, .entity-result__summary, .update-components-text, p"
        ) || card;
      const text = cleanText(summaryEl);

      if (!text || text.length < 15) continue;
      const dedupKey = postUrl || `${authorName}:${text.slice(0, 60)}`;
      if (seen.has(dedupKey)) continue;
      seen.add(dedupKey);

      items.push({
        platform: "linkedin",
        author: authorName.split("\n")[0].trim(),
        author_url: authorLinkEl ? authorLinkEl.href.split("?")[0] : "",
        url: postUrl || window.location.href,
        text,
        source_context: "Imported from LinkedIn Saved Posts",
        metrics: { likes: 0, comments: 0, reposts: 0 },
      });
    }

    return {
      mode: "linkedin_saved_posts",
      page_url: window.location.href,
      items,
    };
  }

  function extractLinkedInSingle() {
    const selected = window.getSelection()?.toString()?.trim() || "";
    const container =
      document.querySelector(".feed-shared-update-v2, [data-urn*='activity']") ||
      document.body;

    const author =
      cleanText(
        container.querySelector(
          ".update-components-actor__name span[aria-hidden='true'], .feed-shared-actor__name"
        )
      ) || "LinkedIn Author";

    const authorLink =
      container.querySelector("a.update-components-actor__meta-link, a[href*='/in/']")?.href || "";

    const bodyText =
      selected ||
      cleanText(
        container.querySelector(
          ".feed-shared-update-v2__description, .update-components-text, .break-words"
        )
      );

    const likes = extractCount(
      cleanText(container.querySelector(".social-details-social-counts__reactions-count"))
    );
    const comments = extractCount(
      cleanText(container.querySelector(".social-details-social-counts__comments"))
    );
    const reposts = extractCount(
      cleanText(container.querySelector(".social-details-social-counts__item--right-aligned"))
    );

    const urn = container.getAttribute?.("data-urn") || "";
    const canonicalUrl =
      urn.startsWith("urn:li:")
        ? `https://www.linkedin.com/feed/update/${urn}/`
        : window.location.href;

    return {
      mode: "single",
      item: {
        platform: "linkedin",
        author: author.split("\n")[0].trim(),
        author_url: authorLink.split("?")[0],
        url: canonicalUrl,
        title: "",
        text: bodyText,
        metrics: { likes, comments, reposts, views: 0 },
      },
    };
  }

  function extractXSingle() {
    const selected = window.getSelection()?.toString()?.trim() || "";
    const tweet = document.querySelector("article[data-testid='tweet']") || document.body;
    const author =
      cleanText(tweet.querySelector("div[data-testid='User-Name']"))?.split("\n")[0] ||
      "X Author";
    const text = selected || cleanText(tweet.querySelector("div[data-testid='tweetText']"));
    const likes = extractCount(
      tweet.querySelector("button[data-testid='like'], button[data-testid='unlike']")?.getAttribute("aria-label") || ""
    );
    const reposts = extractCount(
      tweet.querySelector("button[data-testid='retweet'], button[data-testid='unretweet']")?.getAttribute("aria-label") || ""
    );
    const comments = extractCount(
      tweet.querySelector("button[data-testid='reply']")?.getAttribute("aria-label") || ""
    );

    return {
      mode: "single",
      item: {
        platform: "x",
        author,
        url: window.location.href,
        title: "",
        text,
        metrics: { likes, comments, reposts, views: 0 },
      },
    };
  }

  function extractYouTubeSingle() {
    const title =
      cleanText(document.querySelector("h1.ytd-watch-metadata yt-formatted-string, h1.title")) ||
      document.title.replace(" - YouTube", "");
    const author =
      cleanText(document.querySelector("#owner #channel-name a, ytd-channel-name a")) ||
      "YouTube Channel";
    const views = extractCount(
      cleanText(document.querySelector("#info-strings, ytd-video-view-count-renderer, #description-inline-expander"))
    );
    const selected = window.getSelection()?.toString()?.trim() || "";
    const desc =
      selected ||
      cleanText(document.querySelector("#description-inline-expander"))?.slice(0, 2000) ||
      title;

    return {
      mode: "single",
      item: {
        platform: "youtube",
        author,
        url: window.location.href,
        title,
        text: desc,
        metrics: { likes: 0, comments: 0, reposts: 0, views },
      },
    };
  }

  function extractGeneric() {
    const selected = window.getSelection()?.toString()?.trim() || "";
    const articleText =
      selected ||
      cleanText(document.querySelector("article, main"))?.slice(0, 4000) ||
      cleanText(document.body)?.slice(0, 2000);
    const host = window.location.hostname.replace(/^www\./, "");
    let platform = "web";
    if (host.includes("substack.com")) platform = "substack";
    else if (host.includes("reddit.com")) platform = "reddit";

    return {
      mode: "single",
      item: {
        platform,
        author: host,
        url: window.location.href,
        title: document.title,
        text: articleText,
        metrics: { likes: 0, comments: 0, reposts: 0, views: 0 },
      },
    };
  }

  const host = window.location.hostname;
  const path = window.location.pathname;

  if (host.includes("linkedin.com") && path.includes("/my-items/saved-posts")) {
    return extractLinkedInSavedPosts();
  }
  if (host.includes("linkedin.com")) {
    return extractLinkedInSingle();
  }
  if (host.includes("x.com") || host.includes("twitter.com")) {
    return extractXSingle();
  }
  if (host.includes("youtube.com")) {
    return extractYouTubeSingle();
  }
  return extractGeneric();
})();
