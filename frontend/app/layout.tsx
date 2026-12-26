import type { Metadata } from "next";
import { Inter, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-plus-jakarta",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Twiggy Genie",
  description: "Food-first ordering marketplace with the Twiggy Genie companion.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${inter.variable} ${plusJakarta.variable}`}>
      <body className="font-sans bg-canvas text-ink antialiased">
        <div className="mx-auto min-h-screen w-full max-w-[480px] bg-canvas border-x border-border/60">
          {children}
        </div>
      </body>
    </html>
  );
}
