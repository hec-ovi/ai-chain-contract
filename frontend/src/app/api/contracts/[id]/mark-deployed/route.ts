import { NextRequest, NextResponse } from 'next/server';

const BACKEND = process.env.BACKEND_URL ?? 'http://localhost:8000';

type Params = {
  params: Promise<{ id: string }>;
};

export async function POST(req: NextRequest, ctx: Params) {
  const { id } = await ctx.params;
  const body = await req.json();
  const upstream = await fetch(`${BACKEND}/api/contracts/${id}/mark-deployed`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });

  const data = await upstream.json();
  return NextResponse.json(data, { status: upstream.status });
}
