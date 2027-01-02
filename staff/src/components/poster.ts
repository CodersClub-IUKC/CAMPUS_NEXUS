import { useState } from 'react';

/** What an event's poster needs on its img tag. Nothing when there is no poster or it can't be loaded, so the artwork shows. */
export function usePoster(src?: string | null) {
  const [broken, setBroken] = useState<string | null>(null);
  return src && src !== broken ? { src, onError: () => setBroken(src) } : null;
}
