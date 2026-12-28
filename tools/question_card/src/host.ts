// The card's side of its talk with the chat app around it: MCP Apps, 2026-01-26, in plain messages.
export type Mode = 'inline' | 'fullscreen' | 'pip';
export type Context = { theme?: string; displayMode?: Mode; availableDisplayModes?: Mode[]; containerDimensions?: { maxHeight?: number }; safeAreaInsets?: Partial<Record<'top' | 'right' | 'bottom' | 'left', number>> };
export type Result = { structuredContent?: Record<string, unknown>; _meta?: Record<string, unknown>; isError?: boolean };
type Hello = { hostCapabilities?: Record<string, unknown>; hostContext?: Context };

const waiting = new Map<number, { ok: (v: never) => void; no: (e: Error) => void }>();
let count = 0, can: Record<string, unknown> = {};
// The card cannot know the app's address. What it sends holds nothing the app has not handed it.
const post = (message: object) => parent.postMessage({ jsonrpc: '2.0', ...message }, '*');
export const notify = (method: string, params: object = {}) => post({ method, params });
export const request = <T>(method: string, params: object = {}) => new Promise<T>((ok, no) => { waiting.set(++count, { ok, no }); post({ id: count, method, params }); });
/** Whether the app lets a card do a thing: serverTools, updateModelContext. */
export const able = (what: string) => !!can[what];

/** Says hello. What the app sends afterwards comes to these two. */
export async function connect(on: { context: (c: Context) => void; result: (r: Result) => void }) {
  addEventListener('message', ({ source, data }) => {
    if (source !== parent || data?.jsonrpc !== '2.0') return;
    const { id, method, params, result, error } = data;
    if (!method) { const w = waiting.get(id); waiting.delete(id); if (error) w?.no(new Error('refused')); else w?.ok(result as never); }
    else if (method === 'ui/notifications/tool-result') on.result(params ?? {});
    else if (method === 'ui/notifications/host-context-changed') on.context(params ?? {});
    else if (id !== undefined) post(method === 'ping' || method === 'ui/resource-teardown' ? { id, result: {} } : { id, error: { code: -32601, message: 'Not known here' } });
  });
  const hello = await request<Hello>('ui/initialize', { appInfo: { name: 'Spotter', version: '1' }, appCapabilities: { availableDisplayModes: ['inline', 'fullscreen'] }, protocolVersion: '2026-01-26' });
  can = hello.hostCapabilities ?? {};
  on.context(hello.hostContext ?? {});
  notify('ui/notifications/initialized');
}
