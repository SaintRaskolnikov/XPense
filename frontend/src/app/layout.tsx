import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "XPense",
  description: "Personal and company finance workspace",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">{children}</body>
    </html>
  );
}
