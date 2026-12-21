import { useEffect, useState } from "react";

// True when the viewport is narrower than `breakpoint` px (reads innerWidth so it is easy to test).
export default function useNarrowScreen(breakpoint = 700) {
  const read = () => typeof window !== "undefined" && window.innerWidth < breakpoint;
  const [narrow, setNarrow] = useState(read);
  useEffect(() => {
    const onResize = () => setNarrow(read());
    window.addEventListener("resize", onResize);
    onResize();
    return () => window.removeEventListener("resize", onResize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [breakpoint]);
  return narrow;
}
