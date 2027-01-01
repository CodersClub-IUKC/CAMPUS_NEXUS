import type { AnchorHTMLAttributes, Ref } from 'react';
import { Link } from 'react-router-dom';

/** Paths inside this app, without the /staff prefix, or null for pages Django serves. */
export const inApp = (href: string) => (/^\/staff(\/|$|\?)/.test(href) ? href.slice(6) || '/' : null);

/** A link that stays in the app when it can. */
export function Go({ href = '', ref, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { ref?: Ref<HTMLAnchorElement> }) {
  const to = inApp(href);
  return to ? <Link ref={ref} to={to} {...rest} /> : <a ref={ref} href={href} {...rest} />;
}
