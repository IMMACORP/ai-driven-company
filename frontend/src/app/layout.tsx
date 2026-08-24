import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/layout/AppShell";
import { ToastProvider } from "@/components/ui/Toast";
import { LoadingOverlay } from "@/components/ui/LoadingOverlay";
import { I18nProvider } from "@/lib/i18n";
import { APP_NAME, APP_ORG } from "@/lib/appConfig";

export const metadata: Metadata = {
  title: `${APP_NAME} — ${APP_ORG}`,
  description: "Unified control plane: pipeline monitor, HITL approvals, knowledge base",
};

/** Set theme + language before paint to avoid a flash of the wrong value. */
const noFlashTheme = `(function(){try{var t=localStorage.getItem('theme');if(t==='light'||t==='dark'){document.documentElement.setAttribute('data-theme',t);}var l=localStorage.getItem('locale');if(l==='vi'||l==='ja'){document.documentElement.lang=l;}}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: noFlashTheme }} />
      </head>
      <body>
        <I18nProvider>
          <ToastProvider>
            <AppShell>{children}</AppShell>
            <LoadingOverlay />
          </ToastProvider>
        </I18nProvider>
      </body>
    </html>
  );
}
