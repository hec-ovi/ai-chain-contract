import { NextRequest, NextResponse } from 'next/server';

const BACKEND = process.env.BACKEND_URL ?? 'http://localhost:8000';

type Params = {
  params: Promise<{ id: string }>;
};

export async function GET(_req: NextRequest, ctx: Params) {
  const { id } = await ctx.params;
  const upstream = await fetch(`${BACKEND}/api/contracts/${id}`, { cache: 'no-store' });
  const data = await upstream.json();
  return NextResponse.json(data, { status: upstream.status });
}

export async function DELETE(_req: NextRequest, ctx: Params) {
  const { id } = await ctx.params;
  const upstream = await fetch(`${BACKEND}/api/contracts/${id}`, {
    method: 'DELETE',
  });
  const data = await upstream.json();
  return NextResponse.json(data, { status: upstream.status });
}
