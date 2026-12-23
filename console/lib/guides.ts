// What the "how to" guides need besides their text: links built from the site's address, and the code a developer
// adds to a website that is not WordPress. Pure, so the tests can run the sample against a real signature.

/** The WordPress page that creates an application password for ContentFTE, or "" without a usable address. */
export function wpAuthorizeUrl(siteUrl: string): string {
  let url: URL;
  try {
    url = new URL(siteUrl.trim());
  } catch {
    return "";
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return "";
  const base = `${url.origin}${url.pathname}`.replace(/\/+$/, "").replace(/\/wp-admin$/, "");
  return `${base}/wp-admin/authorize-application.php?app_name=ContentFTE`;
}

/** A Next.js route that receives published posts. The signature check is the same in any language. */
export const RECEIVER_SAMPLE = `// app/api/contentfte/route.ts
import { createHmac, timingSafeEqual } from "node:crypto";

export async function POST(request: Request) {
  const body = await request.text();
  const header = request.headers.get("x-cfte-signature") ?? "";
  const { t = "", v1 = "" } = Object.fromEntries(header.split(",").map((part) => part.split("=")));

  // The message must be signed with your secret and be less than five minutes old.
  const expected = createHmac("sha256", process.env.CONTENTFTE_SECRET ?? "").update(\`\${t}.\${body}\`).digest();
  const given = Buffer.from(v1, "hex");
  const recent = Math.abs(Date.now() / 1000 - Number(t)) < 300;
  if (!recent || given.length !== expected.length || !timingSafeEqual(given, expected)) {
    return new Response("Wrong signature", { status: 401 });
  }

  const post = JSON.parse(body);
  if (post.event === "test") return new Response("Connected");

  // Save the post in your own site here. Use article_id to update a post you already have.
  // post.title, post.slug, post.excerpt, post.html, post.markdown, post.seo, post.article_id
  return new Response("Saved");
}
`;
