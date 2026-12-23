import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import { headers } from "next/headers";
import { PageWaker } from "@/components/page-waker";
import "./globals.css";

// Design tokens in globals.css assume these CSS variables (plan §3).
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains", display: "swap" });
const jakarta = Plus_Jakarta_Sans({ subsets: ["latin"], variable: "--font-jakarta", display: "swap" });

export const metadata: Metadata = {
  title: "ContentFTE",
  description: "ContentFTE: content on autopilot for your sites",
  icons: {
    icon: [
      { url: "/icon.svg", type: "image/svg+xml" },
      { url: "/favicon.ico", sizes: "any" },
    ],
    apple: [{ url: "/apple-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Reading the request header makes every page dynamic, which a per-request CSP nonce requires (a prerendered page
  // cannot carry one), and gives the inline theme script below its nonce (SEC-15).
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" suppressHydrationWarning className={`dark ${inter.variable} ${jetbrains.variable} ${jakarta.variable}`}>
      <head>
        {/* Browsers hide the nonce attribute from the DOM after parsing, so the client reads "" where the server
            rendered the real nonce. The script is identical either way; only the attribute readback differs. */}
        <script
          nonce={nonce}
          suppressHydrationWarning
          dangerouslySetInnerHTML={{
            __html: `(function(){try{var t=localStorage.getItem("theme");var light=t==="light"||(t==="system"&&!window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",!light);}catch(e){}})();`,
          }}
        />
      </head>
      <body>
    <a
      href="#main-content"
      className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-card focus:px-3 focus:py-2 focus:text-sm focus:text-ink focus:shadow-lg"
    >
      Skip to main content
    </a>
    {children}
    <PageWaker />
  </body>
    </html>
  );
}
