"use client";

import { useEffect, useRef, type ReactNode } from "react";

export function ResultHeading({ id, children }: { id?: string; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const title = heading.current;
    if (!title) return;
    title.focus({ preventScroll: true });
    // Leave the controls in view unless the result would start below the fold.
    if (title.getBoundingClientRect().top > window.innerHeight * 0.42) {
      title.scrollIntoView({ block: "start" });
    }
  }, []);
  return (
    <h2 id={id} ref={heading} tabIndex={-1}>
      {children}
    </h2>
  );
}
