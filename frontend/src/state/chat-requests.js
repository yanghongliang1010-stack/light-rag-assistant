/** A request belongs to one browser conversation and one signed-in identity. */
export function createConversationRequests(onChange = () => {}) {
  const requests = new Map();
  return {
    get: (sessionId) => requests.get(sessionId) || null,
    begin(sessionId, ownerId, turnId, ownerEpoch = 0) {
      if (requests.has(sessionId)) return null;
      const request = { sessionId, ownerId, ownerEpoch, turnId, controller: new AbortController(), cancelled: false };
      requests.set(sessionId, request);
      onChange();
      return request;
    },
    accepts(request, ownerId, ownerEpoch = 0) {
      return Boolean(request && !request.cancelled && request.ownerId === ownerId && request.ownerEpoch === ownerEpoch && requests.get(request.sessionId) === request);
    },
    finish(request) {
      if (requests.get(request.sessionId) !== request) return false;
      requests.delete(request.sessionId);
      onChange();
      return true;
    },
    cancel(sessionId) {
      const request = requests.get(sessionId);
      if (!request) return null;
      request.cancelled = true;
      requests.delete(sessionId);
      request.controller.abort();
      onChange();
      return request;
    },
    cancelAll() {
      for (const request of requests.values()) {
        request.cancelled = true;
        request.controller.abort();
      }
      requests.clear();
      onChange();
    },
  };
}

export function shouldSendQuestion(event) {
  return event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229;
}

export function isAtConversationBottom(element, threshold = 80) {
  return !element || element.scrollHeight - element.scrollTop - element.clientHeight <= threshold;
}
