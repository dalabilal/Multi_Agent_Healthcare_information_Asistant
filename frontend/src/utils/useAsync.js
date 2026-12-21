import { useCallback, useEffect, useRef, useState } from "react";

// Loads data with explicit loading / error states. `fn` is re-run when deps change.
export default function useAsync(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const counter = useRef(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps);

  const load = useCallback(
    async ({ silent = false } = {}) => {
      const id = ++counter.current;
      if (!silent) setState((s) => ({ ...s, loading: true, error: null }));
      try {
        const data = await run();
        if (id === counter.current) setState({ data, error: null, loading: false });
      } catch (error) {
        if (id === counter.current) setState({ data: null, error, loading: false });
      }
    },
    [run],
  );

  useEffect(() => {
    load();
    return () => {
      counter.current += 1;
    };
  }, [load]);

  return { ...state, reload: load, setData: (data) => setState((s) => ({ ...s, data })) };
}
