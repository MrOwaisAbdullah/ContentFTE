// The short ID and address of a new site, from what the operator typed.

/** "Lion Up Digital!" -> "lion-up-digital"; without a usable name, "https://www.shop.pk/x" -> "shop-pk". */
export function siteIdFrom(name: string, url: string): string {
  const slug = (text: string) =>
    text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 63).replace(/^-+|-+$/g, "");
  return slug(name) || slug(url.trim().replace(/^[a-z]+:\/\//i, "").replace(/^www\./i, "").split(/[/?#]/)[0]);
}

/** Adds https:// to a bare address and drops the trailing slash. Leaves anything with a scheme alone. */
export function siteAddress(raw: string): string {
  const text = raw.trim();
  if (!text) return "";
  return (/^[a-z][a-z0-9+.-]*:/i.test(text) && !/^[^/]+:\d+/.test(text) ? text : `https://${text}`).replace(/\/+$/, "");
}
