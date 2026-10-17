/** Keep Studio requests scoped to their panel and discard invalidated results. */
export function createResourceLoader(fetchers, { result, error, pending } = {}) {
  const entries = new Map();
  let disposed = false;

  function entryFor(name) {
    if (!Object.hasOwn(fetchers, name)) throw new Error(`Unknown Studio resource: ${name}`);
    if (!entries.has(name)) entries.set(name, { revision: 0, request: null, followUp: null });
    return entries.get(name);
  }

  function load(name, { afterPending = false } = {}) {
    if (disposed) return Promise.resolve(false);
    const entry = entryFor(name);
    if (entry.request) {
      if (!afterPending) return entry.request;
      // A mutation invalidates the in-flight snapshot and queues one fresh read.
      if (!entry.followUp) {
        entry.revision += 1;
        entry.followUp = entry.request.then(() => {
          entry.followUp = null;
          return load(name);
        });
      }
      return entry.followUp;
    }
    const revision = ++entry.revision;
    pending?.(name, true);
    entry.request = Promise.resolve().then(fetchers[name]).then((value) => {
      if (disposed || revision !== entry.revision) return false;
      result?.(name, value);
      return true;
    }).catch((cause) => {
      if (disposed || revision !== entry.revision) return false;
      error?.(name, cause);
      return false;
    }).finally(() => {
      entry.request = null;
      if (!disposed) pending?.(name, false);
    });
    return entry.request;
  }

  return {
    load,
    dispose() {
      disposed = true;
      for (const entry of entries.values()) entry.revision += 1;
    },
  };
}

/** Selection identity alone cannot protect A → B → A navigation. */
export function createRequestRevision() {
  let revision = 0;
  return {
    next: () => ++revision,
    current: (candidate) => candidate === revision,
    invalidate: () => { revision += 1; },
  };
}

export function sameDraft(left, right) {
  return ["source_version", "version", "display_name", "description"].every(
    (key) => left?.[key] === right?.[key],
  );
}

export function prepareDraft(form) {
  const body = Object.fromEntries(["source_version", "version", "display_name", "description"].map(
    (key) => [key, String(form?.[key] || "").trim()],
  ));
  if (!/^v[1-9][0-9]*$/.test(body.version) || body.version.length > 16) {
    return { error: "版本格式为 v 加正整数，最多 16 个字符，例如 v2。" };
  }
  if (!body.display_name || !body.description) return { error: "填写显示名称与说明。" };
  if (body.display_name.length > 128 || body.description.length > 512) return { error: "名称最多 128 字，说明最多 512 字。" };
  if (body.version === body.source_version) return { error: "新版本必须与来源版本不同。" };
  return { body };
}

/** Ignore mutation notifications after logout, even when the same user signs in again. */
export function createInteractionGuard(authenticationRevision) {
  let disposed = false;
  return {
    capture() {
      const revision = authenticationRevision();
      return () => !disposed && revision === authenticationRevision();
    },
    dispose() { disposed = true; },
  };
}
