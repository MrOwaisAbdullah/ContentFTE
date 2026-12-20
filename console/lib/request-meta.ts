import "server-only";
import { headers } from "next/headers";

export interface RequestMeta {
  ip: string;
  userAgent: string;
  baseUrl: string;
}

/** Client IP, user agent and the public console origin, for auth logging and email links. */
export async function requestMeta(): Promise<RequestMeta> {
  const h = await headers();
  const ip =
    (h.get("x-forwarded-for") || "").split(",")[0].trim() || h.get("x-real-ip") || "unknown";
  const userAgent = (h.get("user-agent") || "").slice(0, 300);
  const configured = (process.env.CONSOLE_PUBLIC_URL || "").trim().replace(/\/+$/, "");
  let baseUrl = configured;
  if (!baseUrl) {
    const host = (h.get("x-forwarded-host") || h.get("host") || "").split(",")[0].trim();
    const proto = (h.get("x-forwarded-proto") || (process.env.NODE_ENV === "production" ? "https" : "http"))
      .split(",")[0]
      .trim();
    if (host) baseUrl = `${proto}://${host}`;
  }
  return { ip, userAgent, baseUrl };
}
