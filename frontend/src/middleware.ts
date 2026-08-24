import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Session cookie do backend set (httpOnly) — cùng origin qua proxy nên middleware
// đọc được. Chỉ kiểm SỰ TỒN TẠI (chữ ký verify ở backend); cookie hỏng/hết hạn →
// API trả 401 → api-client tự đẩy về /login. Không bounce /login để tránh loop.
const SESSION_COOKIE = "ai_session";

export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (pathname === "/login") return NextResponse.next();

  if (!req.cookies.has(SESSION_COOKIE)) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(pathname + search)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

// Chỉ gate route trang; bỏ qua API (proxy), asset Next, SSE, health, unsubscribe,
// và file tĩnh trong /public + icon metadata (đuôi .png/.svg/… — cần cho logo/favicon
// hiển thị ở /login khi CHƯA đăng nhập, lúc đó không có cookie session).
export const config = {
  matcher: [
    "/((?!api|_next/static|_next/image|events|health|ready|compliance|favicon.ico|.*\\.(?:png|jpe?g|svg|ico|gif|webp|woff2?|txt|xml)).*)",
  ],
};
