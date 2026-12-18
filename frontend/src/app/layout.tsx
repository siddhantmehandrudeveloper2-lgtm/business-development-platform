import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Business Development Platform — Eaglytics & Dr. CAPI",
  description:
    "Outbound operations platform: Cloudflare domains & DNS, mailbox provisioning, Instantly warm-up, lead sourcing, verification, and campaigns.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap"
          rel="stylesheet"
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
