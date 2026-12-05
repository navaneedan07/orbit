import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  subsets: ["latin"],
  variable: "--font-geist-sans",
  display: "swap",
});

const geistMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-geist-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "ORBIT Forge — Coding Benchmark Factory & Outcome Intelligence",
  description:
    "Autonomous Coding Benchmark Factory (Harbor v0.25.0) and Outcome-Driven AI Engineering Optimization Platform",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable}`}>
      <body className="min-h-screen bg-[var(--bg-app)] font-sans text-[var(--text-primary)] antialiased selection:bg-[#3157D5]/15 selection:text-[#171A21]">
        {children}
      </body>
    </html>
  );
}
