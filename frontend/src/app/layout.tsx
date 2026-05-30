import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Private Assistant",
  description: "A streaming chat application powered by AI",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
