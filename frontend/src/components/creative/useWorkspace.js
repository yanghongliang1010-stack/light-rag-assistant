/** 各业务页面共用加载/身份边界/写后刷新；错误不替换数据源。 */
import { ref, onMounted, onBeforeUnmount, watch } from "vue";
import { appState, notify } from "../../state/app.js";
import { getCreativeService } from "../../services/creative/index.js";
export function useWorkspace() {
  const data = ref({
      assets: [],
      categories: [],
      templates: [],
      workflows: [],
      products: [],
      plugins: [],
      models: [],
    }),
    loading = ref(false),
    busy = ref(false),
    error = ref(""),
    service = ref(null);
  let sequence = 0,
    disposed = false;
  async function refresh() {
    const token = ++sequence,
      epoch = appState.authEpoch;
    loading.value = true;
    error.value = "";
    try {
      const s = await getCreativeService(),
        result = await s.snapshot();
      if (disposed || token !== sequence || epoch !== appState.authEpoch)
        return;
      service.value = s;
      data.value = result;
    } catch (e) {
      if (!disposed && token === sequence) error.value = e.message;
    } finally {
      if (token === sequence) loading.value = false;
    }
  }
  async function action(operation, message = "已保存。") {
    if (busy.value) return;
    busy.value = true;
    const epoch = appState.authEpoch;
    error.value = "";
    try {
      const s = await getCreativeService(),
        result = await operation(s);
      if (epoch !== appState.authEpoch || disposed) return;
      await refresh();
      if (message) notify(message, "success");
      return result;
    } catch (e) {
      if (epoch === appState.authEpoch && !disposed) {
        error.value = e.message;
        notify(e.message, "error");
      }
      return null;
    } finally {
      busy.value = false;
    }
  }
  onMounted(refresh);
  watch(
    () => appState.authEpoch,
    () => {
      sequence++;
      data.value = {
        assets: [],
        categories: [],
        templates: [],
        workflows: [],
        products: [],
        plugins: [],
        models: [],
      };
      service.value = null;
    },
  );
  onBeforeUnmount(() => {
    disposed = true;
    sequence++;
  });
  return { data, loading, busy, error, service, refresh, action };
}
