import { useCallback, useState } from "react";

/** Tracks an element's rendered size, so the SVG can be drawn in real pixels instead of being stretched. */
export function useElementSize<T extends Element>(): [(node: T | null) => void, { width: number; height: number } | null] {
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);

  const ref = useCallback((node: T | null) => {
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize(prev => (prev && prev.width === width && prev.height === height ? prev : { width, height }));
    });
    observer.observe(node);
    // React 19: a cleanup returned from a ref callback runs when the element is removed.
    return () => observer.disconnect();
  }, []);

  return [ref, size];
}
