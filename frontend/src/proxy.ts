import { NextResponse, type NextRequest } from "next/server";

export function proxy(request: NextRequest) {
  if (process.env.PERFORMANCE_LOGGING !== "true") {
    return NextResponse.next();
  }
  const id = crypto.randomUUID();
  const headers = new Headers(request.headers);
  headers.set("x-performance-id", id);
  headers.delete("x-performance-fetch-id");
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("x-performance-id", id);
  const path = request.nextUrl.pathname.replace(/\/+$/, "");
  const route = path === "/tracker/company" ? "/tracker/company/"
    : /^\/tracker\/company\/export\/\d+\/\d+$/.test(path) ? "/tracker/company/export/:year/:month/"
    : path === "/tracker/dashboard" ? "/tracker/dashboard/" : "other";
  console.info(JSON.stringify({
    event: "next_request",
    navigation_id: id,
    method: request.method,
    rsc: request.headers.get("rsc") === "1",
    server_action: request.headers.has("next-action"),
    route,
  }));
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
