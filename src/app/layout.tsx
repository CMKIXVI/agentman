import type { Metadata } from "next";
import "./globals.css";
import "./account.css";

export const metadata: Metadata = {
  title: "AgentMan — Company workspace",
  description: "Set up and operate your company AI workforce with AgentMan."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
