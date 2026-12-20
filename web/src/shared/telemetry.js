/**
 * 页面级请求遥测：只记「发过几枚、成了几枚、最近一枚的码与时刻、最近一次认证被拒的时刻」，
 * 供页头状态条显示。不记录响应正文，也不记录任何凭据。
 */
const state = {
  total: 0,
  ok: 0,
  rejected: 0,
  lastPath: "",
  lastStatus: null,
  lastAt: 0,
  lastAuthDeniedAt: 0,
};

const listeners = new Set();

function notify() {
  listeners.forEach((fn) => {
    fn({ ...state });
  });
}

export function recordRequest(path, status) {
  state.total += 1;
  state.lastPath = path;
  state.lastStatus = status;
  state.lastAt = Date.now();
  if (status >= 200 && status < 300) state.ok += 1;
  if (status === 401 || status === 403) {
    state.rejected += 1;
    state.lastAuthDeniedAt = state.lastAt;
  }
  notify();
}

export function resetRequests() {
  Object.assign(state, { total: 0, ok: 0, rejected: 0, lastPath: "", lastStatus: null, lastAt: 0, lastAuthDeniedAt: 0 });
  notify();
}

export function requestStats() {
  return { ...state };
}

export function subscribeRequests(fn) {
  listeners.add(fn);
  fn({ ...state });
  return () => listeners.delete(fn);
}
