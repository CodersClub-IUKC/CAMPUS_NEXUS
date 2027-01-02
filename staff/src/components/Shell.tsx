import { Autocomplete, Drawer, Menu, MenuItem } from '@mui/material';
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { useDispatch } from 'react-redux';
import { notify, useAttentionQuery, useSearchQuery, useSignOutMutation } from '../api';
import mark from '../assets/nexus-mark.png';
import type { NavItem, Session } from '../types';
import { useLocation, useNavigate } from 'react-router-dom';
import { number, tidy } from '../format';
import { Go, inApp } from './Go';
import { Icon } from './Icon';
import { ModeButton } from './ModeButton';
import { initials } from './ui';

function Brand({ session }: { session: Session }) {
  const { association } = session;
  return (
    <Go className="brand" href="/staff/">
      {association?.logo
        ? <img className="logo" src={association.logo} alt="" />
        : <img src={mark} alt="" />}
      <span>{association ? <>{association.name}<small>on Campus Nexus</small></> : 'Campus Nexus'}</span>
    </Go>
  );
}

function NavLink({ item }: { item: NavItem }) {
  const { pathname } = useLocation();
  const to = inApp(item.url)?.replace(/\/$/, '');
  const here = Boolean(to) && (pathname === to || pathname.startsWith(`${to}/`));
  return (
    <Go href={item.url} aria-current={here ? 'page' : undefined}>
      <Icon name={item.icon} />{item.label}
      {item.badge > 0 && <b aria-label={`${item.badge} waiting`}>{item.badge}</b>}
    </Go>
  );
}

function Navigation({ session }: { session: Session }) {
  const { pathname } = useLocation();
  return (
    <nav aria-label="Main">
      <Go href="/staff/" aria-current={pathname === '/' ? 'page' : undefined}><Icon name="layout-dashboard" />Dashboard</Go>
      {session.navigation.map((group) => (
        <div key={group.label} role="group" aria-label={group.label}>
          <h2>{group.label}</h2>
          {group.items.map((item) => <NavLink key={item.url} item={item} />)}
          {group.more.length > 0 && (
            <details open={group.more.some((item) => inApp(item.url) && pathname.startsWith(inApp(item.url)!.replace(/\/$/, '')))}>
              <summary>More</summary>
              {group.more.map((item) => <NavLink key={item.url} item={item} />)}
            </details>
          )}
        </div>
      ))}
    </nav>
  );
}

interface Hit { text: string; url: string; group: string }

function SearchBox() {
  const navigate = useNavigate();
  const [text, setText] = useState('');
  const [term, setTerm] = useState('');
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);
  const { pathname } = useLocation();
  useEffect(() => { setText(''); setTerm(''); }, [pathname]);
  const ready = term.length >= 2;
  const { currentData, isFetching, isError } = useSearchQuery(term, { skip: !ready });
  const hits: Hit[] = (currentData?.groups ?? []).flatMap((group) => [
    ...group.items.map((item) => ({ ...item, group: group.label })),
    ...(group.has_more
      ? [{ text: `See all in ${group.label.toLowerCase()}`, url: `${group.list_url}?q=${encodeURIComponent(term)}`, group: group.label }]
      : []),
  ]);
  return (
    <Autocomplete<Hit, false, false, true>
      className="search"
      freeSolo
      open={open && ready && text !== ''}
      onOpen={() => setOpen(true)}
      onClose={() => setOpen(false)}
      options={hits}
      loading={isFetching}
      loadingText="Searching"
      filterOptions={(options) => options}
      groupBy={(hit) => hit.group}
      getOptionLabel={(hit) => (typeof hit === 'string' ? hit : tidy(hit.text))}
      getOptionKey={(hit) => (typeof hit === 'string' ? hit : hit.url)}
      inputValue={text}
      onInputChange={(_event, value) => { setText(value); setOpen(value !== ''); }}
      onChange={(_event, hit) => { if (hit && typeof hit !== 'string') { setText(''); navigate(inApp(hit.url) ?? '/'); } }}
      renderInput={(params) => (
        <div ref={params.slotProps.input.ref} className="search-box">
          <Icon name="search" />
          <input {...params.slotProps.htmlInput} type="search" aria-label="Search" placeholder="Search anything" />
          {ready && !isFetching && (isError || (currentData && hits.length === 0)) && (
            <span role="status">{isError ? 'Search failed' : 'No matches'}</span>
          )}
        </div>
      )}
    />
  );
}

/** Work waiting for this person. An item goes away once it is done. */
function Bell() {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const { data } = useAttentionQuery(undefined, { pollingInterval: 180_000, skipPollingIfUnfocused: true });
  const items = data?.items ?? [];
  return (
    <>
      <button
        type="button" className="bell" aria-haspopup="menu" aria-expanded={Boolean(anchor)} onClick={(event) => setAnchor(event.currentTarget)}
        aria-label={items.length ? `Notifications, ${items.length} waiting` : 'Notifications'}
      >
        <Icon name="bell" />{items.length > 0 && <b aria-hidden="true">{items.length}</b>}
      </button>
      <Menu
        anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} slotProps={{ paper: { className: 'bell-menu' } }}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}
      >
        {items.length === 0 && <MenuItem disabled>Nothing is waiting for you.</MenuItem>}
        {items.map((item) => (
          <MenuItem key={item.url} component={Go} href={item.url} onClick={() => setAnchor(null)}>
            <Icon name={item.icon} /><span><strong>{number(item.count)}</strong> {item.text}</span>
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

function AccountMenu({ session }: { session: Session }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const dispatch = useDispatch();
  const [signOut, { isLoading }] = useSignOutMutation();
  const leave = async () => {
    const result = await signOut();
    if (result.error) {
      setAnchor(null);
      dispatch(notify([{ kind: 'error', text: "You're still signed in. Check your connection and try again." }]));
    } else window.location.assign('/staff/'); // A fresh page, so nothing of theirs stays in memory.
  };
  return (
    <>
      <button
        type="button" className="account" aria-haspopup="menu" aria-expanded={Boolean(anchor)}
        aria-label={`Account menu for ${session.user.name}`} onClick={(event) => setAnchor(event.currentTarget)}
      >
        <span className="initials" aria-hidden="true">{initials(session.user.name)}</span>
        <span className="who">{session.user.name}<small>{session.role_label}</small></span>
      </button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
        {session.classic_admin && <MenuItem component="a" href={session.classic_admin}>Open the classic admin</MenuItem>}
        <MenuItem component={Go} href="/staff/password" onClick={() => setAnchor(null)}>Change password</MenuItem>
        <MenuItem onClick={leave} disabled={isLoading}>{isLoading ? 'Signing out' : 'Sign out'}</MenuItem>
      </Menu>
    </>
  );
}

const BarHost = createContext<HTMLElement | null>(null);

/** Draws the top bar once for the whole app. Each page's frame then holds it, so an open menu or a half-typed search survives a page change. */
export function Bar({ session, children }: { session: Session; children: ReactNode }) {
  const [host] = useState(() => Object.assign(document.createElement('div'), { className: 'bar-host' }));
  return (
    <BarHost.Provider value={host}>
      {children}
      {createPortal(<header className="bar"><SearchBox /><ModeButton /><Bell /><AccountMenu session={session} /></header>, host)}
    </BarHost.Provider>
  );
}

let focused: HTMLElement | null = null;
function BarSlot() {
  const host = useContext(BarHost)!;
  const slot = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    slot.current!.append(host);
    focused?.focus();
    focused = null;
    return () => { if (host.contains(document.activeElement)) focused = document.activeElement as HTMLElement; };
  }, [host]);
  return <div className="bar-slot" ref={slot} />;
}

/** The frame every page sits in. `hero` is drawn on the dark frame, above the white sheet. */
export function Shell({ session, hero, children }: { session: Session; hero?: ReactNode; children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => { setMenuOpen(false); window.scrollTo({ top: 0 }); }, [pathname]);
  const bar = <BarSlot />;
  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <aside>
        <div className="aside-head">
          <Brand session={session} />
          <button type="button" className="menu-button" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Icon name="menu" size={22} /></button>
        </div>
        <div className="aside-nav"><Navigation session={session} /></div>
      </aside>
      <Drawer open={menuOpen} onClose={() => setMenuOpen(false)} slotProps={{ paper: { className: 'drawer', 'aria-label': 'Menu' } }}>
        <Brand session={session} /><Navigation session={session} />
      </Drawer>
      <main id="main" tabIndex={-1}>
        {hero && <div className="hero">{bar}{hero}</div>}
        <div className={hero ? 'sheet' : 'sheet plain'}>{!hero && bar}{children}</div>
      </main>
    </div>
  );
}
