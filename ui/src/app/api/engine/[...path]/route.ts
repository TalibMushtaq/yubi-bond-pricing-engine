import type { NextRequest } from "next/server";

const ENGINE_URL = process.env.ENGINE_URL ?? "http://127.0.0.1:8000";

const ALLOWED = new Set([
  "health",
  "conventions",
  "price",
  "yield",
  "risk",
  "curve",
  "schedule",
  "batch",
  "sample-portfolio",
]);

type Context = { params: Promise<{ path: string[] }> };

async function forward(request: NextRequest, context: Context): Promise<Response> {
  const { path } = await context.params;
  const endpoint = path.join("/");
  if (!ALLOWED.has(endpoint)) {
    return Response.json(
      {
        error: {
          code: "bad_request",
          message: "Unknown engine endpoint.",
          field: null,
        },
      },
      { status: 404 },
    );
  }

  const target = new URL(`${ENGINE_URL}/${endpoint}`);
  request.nextUrl.searchParams.forEach((value, key) => {
    target.searchParams.set(key, value);
  });

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType !== null) {
    headers.set("content-type", contentType);
  }

  const body =
    request.method === "GET" || request.method === "HEAD"
      ? undefined
      : await request.arrayBuffer();

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
    });
    const payload = await upstream.text();
    return new Response(payload, {
      status: upstream.status,
      headers: {
        "content-type": upstream.headers.get("content-type") ?? "application/json",
      },
    });
  } catch {
    return Response.json(
      {
        error: {
          code: "offline",
          message: "Can't reach the pricing engine. Retry",
          field: null,
        },
      },
      { status: 503 },
    );
  }
}

export async function GET(request: NextRequest, context: Context) {
  return forward(request, context);
}

export async function POST(request: NextRequest, context: Context) {
  return forward(request, context);
}

export const dynamic = "force-dynamic";
export const runtime = "nodejs";
