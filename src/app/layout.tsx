import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AgentMan — Agent workspace",
  description: "Create, test, and operate intelligent agents."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
