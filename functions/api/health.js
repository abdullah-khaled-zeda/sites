export async function onRequestGet(context) {
  return new Response(JSON.stringify({ ok: true, hasKey: !!context.env.GEMINI_KEY, hasToken: !!context.env.GH_TOKEN }), {
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Access-Control-Allow-Origin': '*' },
  });
}
