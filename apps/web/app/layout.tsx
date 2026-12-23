import type { Metadata, Viewport } from "next";
import { Bricolage_Grotesque, Libre_Caslon_Text } from "next/font/google";
import "./globals.css";

// Display and UI. The width axis is used for the expressive hero type.
const bricolage = Bricolage_Grotesque({
  variable: "--font-bricolage",
  subsets: ["latin"],
  axes: ["opsz", "wdth"],
  display: "swap",
});

// Reserved for people's own words: chat quotes, notes, captions.
const caslon = Libre_Caslon_Text({
  variable: "--font-caslon",
  subsets: ["latin"],
  weight: ["400", "700"],
  style: ["normal", "italic"],
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "Wayfare: the travel agent in your group chat", template: "%s · Wayfare" },
  description: "Chat with a team of travel agents that plan timed, budget-checked itineraries you can edit together.",
};

export const viewport: Viewport = { themeColor: "#0b4f3c" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${bricolage.variable} ${caslon.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col bg-paper text-ink">{children}</body>
    </html>
  );
}
