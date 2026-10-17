/** 延迟解释：只用于图标与不明确的操作；保留原控件点击行为。 */
let nextId = 0;
const instances = new WeakMap();
export const explainDirective = {
  mounted(element, binding) {
    let text = binding.value, timer, bubble;
    const originalDescription = element.getAttribute('aria-describedby');
    function hide() {
      clearTimeout(timer); bubble?.remove(); bubble = null;
      if (originalDescription) element.setAttribute('aria-describedby', originalDescription);
      else element.removeAttribute('aria-describedby');
    }
    function show() {
      if (!text || !element.isConnected || bubble) return;
      bubble = document.createElement('div');
      bubble.className = 'workbench-explanation'; bubble.id = `workbench-explanation-${++nextId}`;
      bubble.role = 'tooltip'; bubble.textContent = String(text); document.body.append(bubble);
      element.setAttribute('aria-describedby', [originalDescription, bubble.id].filter(Boolean).join(' '));
      const target = element.getBoundingClientRect(), box = bubble.getBoundingClientRect();
      bubble.style.left = `${Math.max(12, Math.min(innerWidth - box.width - 12, target.left))}px`;
      bubble.style.top = `${Math.max(12, target.bottom + box.height + 8 < innerHeight ? target.bottom + 8 : target.top - box.height - 8)}px`;
    }
    const enter = () => { clearTimeout(timer); timer = setTimeout(show, 500); };
    const keydown = event => { if (event.key === 'Escape') hide(); };
    const listeners = {pointerenter: enter, pointerleave: hide, focusin: enter, focusout: hide, pointerdown: hide, keydown};
    for (const [event, listener] of Object.entries(listeners)) element.addEventListener(event, listener);
    window.addEventListener('scroll', hide, true); window.addEventListener('resize', hide);
    instances.set(element, { update(value) { text = value; hide(); }, dispose() {
      hide(); for (const [event, listener] of Object.entries(listeners)) element.removeEventListener(event, listener);
      window.removeEventListener('scroll', hide, true); window.removeEventListener('resize', hide);
    }});
  },
  updated(element, binding) { if (binding.value !== binding.oldValue) instances.get(element)?.update(binding.value); },
  unmounted(element) { instances.get(element)?.dispose(); instances.delete(element); },
};
