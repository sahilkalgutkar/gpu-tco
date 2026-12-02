import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "What a GPU-hour costs · GPU TCO model",
  description:
    "A sourced, checked model of what it costs to own and run a data-center GPU, compared with what clouds charge.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
