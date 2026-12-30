import "@fontsource-variable/source-sans-3";
import "@fontsource-variable/source-code-pro";
import "./globals.css";
import type { Metadata } from "next";
import { Decisions } from "@/components/decisions";

export const metadata: Metadata = {
  title: "Bedside Copilot",
  description: "Hospital note drafts with a source for every sentence. Sample patients only.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Decisions>{children}</Decisions>
        <footer>
          Independent portfolio project by Akila Lourdes Miriyala Francis. Sample data only. Not affiliated with any
          company.
        </footer>
      </body>
    </html>
  );
}
