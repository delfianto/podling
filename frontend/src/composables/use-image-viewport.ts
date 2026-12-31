import { computed, ref, watch, type Ref } from "vue";
import { useElementSize } from "@vueuse/core";
import {
  fitScale,
  moveView,
  type Point,
  type Size,
  type View,
} from "@/components/datasets/image-viewport";

export function useImageViewport(stage: Ref<HTMLElement | undefined>) {
  const { width, height } = useElementSize(stage);
  const frame = computed(() => ({ width: width.value, height: height.value }));
  const image = ref<Size>({ width: 0, height: 0 });
  const center = { x: 0, y: 0 };
  const view = ref<View>({ ...center, scale: 1 });
  const fit = computed(() => fitScale(image.value, frame.value));
  const atFit = computed(() => view.value.scale <= fit.value + 1e-6);
  const pointers = new Map<number, Point>();
  const dragging = ref(false);
  const style = computed(() => ({
    width: image.value.width * view.value.scale + "px",
    height: image.value.height * view.value.scale + "px",
    transform: `translate(${view.value.x}px,${view.value.y}px)`,
  }));

  function reset() {
    pointers.clear();
    dragging.value = false;
    view.value = { ...center, scale: fit.value };
  }
  watch([image, frame], reset, { flush: "sync" });

  function zoom(scale: number, point = center) {
    if (image.value.width)
      view.value = moveView(view.value, image.value, frame.value, scale, point);
  }
  function local(e: MouseEvent) {
    const rect = stage.value!.getBoundingClientRect();
    return { x: e.clientX - rect.left - rect.width / 2, y: e.clientY - rect.top - rect.height / 2 };
  }
  function wheel(e: WheelEvent) {
    const delta = e.deltaY * (e.deltaMode === 0 ? 1 : 16);
    zoom(view.value.scale * Math.exp(-Math.max(-300, Math.min(300, delta)) * 0.0025), local(e));
  }
  function doubleClick(e: MouseEvent) {
    if (atFit.value) zoom(fit.value < 1 ? 1 : 2, local(e));
    else reset();
  }
  function down(e: PointerEvent) {
    if (e.button !== 0 || pointers.size >= 2 || !image.value.width) return;
    stage.value?.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, local(e));
    dragging.value = true;
  }
  function up(e: PointerEvent) {
    pointers.delete(e.pointerId);
    dragging.value = pointers.size > 0;
  }
  function gesture() {
    const [a, b] = pointers.values();
    if (!b) return { point: a, distance: 1 };
    return {
      point: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 },
      distance: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)),
    };
  }
  function move(e: PointerEvent) {
    if (!pointers.has(e.pointerId)) return;
    const before = gesture();
    pointers.set(e.pointerId, local(e));
    const after = gesture();
    view.value = moveView(
      view.value,
      image.value,
      frame.value,
      (view.value.scale * after.distance) / before.distance,
      before.point,
      after.point,
    );
  }
  return { image, view, style, atFit, dragging, reset, zoom, wheel, doubleClick, down, move, up };
}
